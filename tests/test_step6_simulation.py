import numpy as np
import pandas as pd
import pytest

from src.synth.elt import generate_elt
from src.simulate.engine import (
    simulate_elt_to_plt, simulate_event_plt, simulate_event_plt_raw,
    combine_and_sequence, SimulationConfigError,
)
from src.audit.seed_registry import SeedRegistry, SeedConflictError


def _single_event(annual_rate=0.3, mean_loss=1_000_000.0, std_indep=100_000.0,
                   std_corr=50_000.0, max_exposure=5_000_000.0):
    return pd.Series({
        "event_id": 1, "annual_rate": annual_rate, "mean_loss": mean_loss,
        "std_indep": std_indep, "std_corr": std_corr, "max_exposure": max_exposure,
        "peril": "Wind", "region": "NA_East",
    })


def _sort_plt(plt: pd.DataFrame) -> pd.DataFrame:
    return plt.sort_values(["year_id", "event_id", "event_seq"]).reset_index(drop=True)


def test_reproducibility_with_same_seed():
    elt = generate_elt(seed=1, num_events=30, perils=["Wind", "Flood"], regions=["NA_East", "NA_West"])
    a = simulate_elt_to_plt(elt, seed=42, num_years=10)
    b = simulate_elt_to_plt(elt, seed=42, num_years=10)
    pd.testing.assert_frame_equal(_sort_plt(a), _sort_plt(b))


def test_different_seeds_differ():
    elt = generate_elt(seed=1, num_events=30, perils=["Wind", "Flood"], regions=["NA_East", "NA_West"])
    a = simulate_elt_to_plt(elt, seed=42, num_years=10)
    b = simulate_elt_to_plt(elt, seed=43, num_years=10)
    assert not a["loss_amount"].tolist() == b["loss_amount"].tolist()


def test_simulated_mean_annual_loss_approximates_elt_expectation():
    event = _single_event(annual_rate=0.4, mean_loss=1_000_000.0, std_indep=150_000.0, std_corr=50_000.0)
    num_years = 20_000
    plt = simulate_event_plt(event, seed=7, num_years=num_years, severity_distribution="gamma")

    expected_annual_loss = event["annual_rate"] * event["mean_loss"]
    simulated_mean_annual_loss = plt["loss_amount"].sum() / num_years

    assert simulated_mean_annual_loss == pytest.approx(expected_annual_loss, rel=0.1)


def test_parallel_partitioned_run_equals_serial_run():
    # The expensive per-event simulation draws (simulate_event_plt_raw) can
    # be computed for any subset of events, in any order, independently -
    # the only step that needs every event in the year together is the
    # final combine_and_sequence() cross-event ordering pass (analogous to
    # a distributed engine's parallel map stage followed by one windowed
    # ORDER BY). This proves that split: splitting the raw simulation work
    # into two partitions and combining once at the end gives the exact
    # same PLT as doing everything serially.
    elt = generate_elt(seed=2, num_events=40, perils=["Wind", "Flood", "Quake"],
                        regions=["NA_East", "NA_West", "NA_Gulf"])
    serial = simulate_elt_to_plt(elt, seed=99, num_years=15)

    half = len(elt) // 2
    raw_a = [simulate_event_plt_raw(row, seed=99, num_years=15) for _, row in elt.iloc[:half].iterrows()]
    raw_b = [simulate_event_plt_raw(row, seed=99, num_years=15) for _, row in elt.iloc[half:].iterrows()]
    partitioned = combine_and_sequence(raw_a + raw_b)

    pd.testing.assert_frame_equal(_sort_plt(serial), _sort_plt(partitioned))


def test_event_seq_is_a_single_global_ordering_across_all_events_in_a_year():
    # regression test: event_seq must be unique per year ACROSS every event
    # that occurred that year, not just within one event's own occurrences -
    # Step 9's treaty logic needs one combined chronological order.
    elt = generate_elt(seed=3, num_events=25, perils=["Wind", "Flood", "Quake"],
                        regions=["NA_East", "NA_West", "NA_Gulf"])
    plt = simulate_elt_to_plt(elt, seed=11, num_years=10)
    for year_id, group in plt.groupby("year_id"):
        assert sorted(group["event_seq"].tolist()) == list(range(1, len(group) + 1))
        assert group["event_seq"].is_unique


def test_event_with_zero_rate_produces_no_rows():
    event = _single_event(annual_rate=1e-9)  # effectively never occurs
    plt = simulate_event_plt(event, seed=1, num_years=5)
    assert len(plt) == 0
    assert list(plt.columns) == ["year_id", "event_id", "loss_amount", "event_seq"]


def test_unknown_distribution_raises():
    event = _single_event()
    with pytest.raises(SimulationConfigError, match="unknown"):
        simulate_event_plt(event, seed=1, num_years=5, severity_distribution="lognormal")


def test_beta_distribution_is_bounded_by_max_exposure():
    event = _single_event(annual_rate=5.0, mean_loss=1_000_000.0, std_indep=100_000.0,
                           std_corr=50_000.0, max_exposure=5_000_000.0)
    plt = simulate_event_plt(event, seed=3, num_years=50, severity_distribution="beta")
    assert len(plt) > 0
    assert (plt["loss_amount"] >= 0).all()
    assert (plt["loss_amount"] <= event["max_exposure"]).all()


def test_event_seq_is_a_valid_ordering_within_year():
    event = _single_event(annual_rate=5.0)  # high rate so years have multiple occurrences
    plt = simulate_event_plt(event, seed=1, num_years=20)
    for _, group in plt.groupby("year_id"):
        assert sorted(group["event_seq"].tolist()) == list(range(1, len(group) + 1))


# --- Seed registry ---

def test_seed_registry_round_trip():
    registry = SeedRegistry()
    registry.register("run1", 42)
    assert registry.get_seed("run1") == 42
    assert registry.get_seed("unknown_run") is None


def test_seed_registry_conflicting_reregistration_raises():
    registry = SeedRegistry()
    registry.register("run1", 42)
    with pytest.raises(SeedConflictError):
        registry.register("run1", 99)


def test_seed_registry_same_seed_reregistration_is_idempotent():
    registry = SeedRegistry()
    registry.register("run1", 42)
    registry.register("run1", 42)  # should not raise
    assert registry.get_seed("run1") == 42
