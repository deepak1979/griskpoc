import pandas as pd
import pytest

from src.synth.elt import generate_elt
from src.synth.treaties import generate_treaties
from src.simulate.engine import simulate_elt_to_plt
from src.treaty.qs import apply_qs
from src.treaty.xl import apply_xl_single_occurrence, apply_xl_with_reinstatements
from src.treaty.agg import apply_agg
from src.treaty.dispatch import apply_treaty, UnknownTreatyTypeError


def _worked_example_plt():
    # guide step 9's worked example: one year, three occurrences in order
    return pd.DataFrame([
        {"year_id": 1, "event_id": 1, "loss_amount": 30e6, "event_seq": 1},
        {"year_id": 1, "event_id": 2, "loss_amount": 80e6, "event_seq": 2},
        {"year_id": 1, "event_id": 3, "loss_amount": 60e6, "event_seq": 3},
    ])


# --- QS ---

def test_qs_ceded_equals_share_times_loss_no_cap():
    plt = pd.DataFrame([{"year_id": 1, "event_id": 1, "loss_amount": 100.0, "event_seq": 1}])
    out = apply_qs(plt, share=0.3)
    assert out.loc[0, "recovery"] == pytest.approx(30.0)


def test_qs_per_occurrence_cap_applies_when_exceeded():
    plt = pd.DataFrame([{"year_id": 1, "event_id": 1, "loss_amount": 100.0, "event_seq": 1}])
    out = apply_qs(plt, share=0.5, per_occ_cap=40.0)
    assert out.loc[0, "recovery"] == pytest.approx(40.0)  # share*loss=50, capped to 40


def test_qs_cap_not_applied_when_below():
    plt = pd.DataFrame([{"year_id": 1, "event_id": 1, "loss_amount": 100.0, "event_seq": 1}])
    out = apply_qs(plt, share=0.3, per_occ_cap=40.0)
    assert out.loc[0, "recovery"] == pytest.approx(30.0)


def test_qs_needs_no_ordering():
    plt = pd.DataFrame([
        {"year_id": 1, "event_id": 1, "loss_amount": 100.0, "event_seq": 2},
        {"year_id": 1, "event_id": 2, "loss_amount": 50.0, "event_seq": 1},
    ])
    shuffled = plt.iloc[::-1].reset_index(drop=True)
    out1 = apply_qs(plt, share=0.4).set_index("event_id")["recovery"]
    out2 = apply_qs(shuffled, share=0.4).set_index("event_id")["recovery"]
    assert out1.to_dict() == pytest.approx(out2.to_dict())


# --- XL single occurrence (no reinstatement cap) ---

def test_xl_single_occurrence_formula():
    plt = pd.DataFrame([
        {"year_id": 1, "event_id": 1, "loss_amount": 15e6, "event_seq": 1},  # below retention
        {"year_id": 1, "event_id": 2, "loss_amount": 70e6, "event_seq": 2},  # exactly at limit after retention
        {"year_id": 1, "event_id": 3, "loss_amount": 90e6, "event_seq": 3},  # above limit
    ])
    out = apply_xl_single_occurrence(plt, retention=20e6, limit=50e6).set_index("event_id")["recovery"]
    assert out[1] == pytest.approx(0.0)
    assert out[2] == pytest.approx(50e6)
    assert out[3] == pytest.approx(50e6)


def test_xl_single_occurrence_is_unlimited_across_occurrences():
    # no reinstatement cap at all -> every occurrence capped only at `limit`,
    # regardless of how many occur in the same year
    plt = pd.DataFrame([
        {"year_id": 1, "event_id": 1, "loss_amount": 70e6, "event_seq": 1},
        {"year_id": 1, "event_id": 2, "loss_amount": 70e6, "event_seq": 2},
        {"year_id": 1, "event_id": 3, "loss_amount": 70e6, "event_seq": 3},
    ])
    out = apply_xl_single_occurrence(plt, retention=20e6, limit=50e6)
    assert out["recovery"].tolist() == pytest.approx([50e6, 50e6, 50e6])


# --- XL with reinstatements (the worked example) ---

def test_xl_reinstatement_worked_example_recoveries():
    plt = _worked_example_plt()
    out = apply_xl_with_reinstatements(
        plt, retention=20e6, limit=50e6, num_reinstatements=1, reinstatement_rate=1.0, premium=1_000_000.0
    )
    assert out["recovery"].tolist() == pytest.approx([10e6, 50e6, 40e6])
    assert out["recovery"].sum() == pytest.approx(100e6)  # == aggregate limit (1+1)*50M


def test_xl_reinstatement_worked_example_reinstated_amounts():
    plt = _worked_example_plt()
    out = apply_xl_with_reinstatements(
        plt, retention=20e6, limit=50e6, num_reinstatements=1, reinstatement_rate=1.0, premium=1_000_000.0
    )
    # first 10M stays within the original 50M limit (no reinstatement used);
    # occurrence 2 straddles the 50M boundary (40M original + 10M reinstated);
    # occurrence 3 is entirely reinstated capacity.
    assert out["reinstated_amount"].tolist() == pytest.approx([0.0, 10e6, 40e6])
    assert out["reinstated_amount"].sum() == pytest.approx(50e6)  # == num_reinstatements * limit


def test_xl_reinstatement_order_dependent():
    # three equal-sized occurrences whose per-occurrence-capped total (150M)
    # exceeds the year's cap (100M) - whichever occurrence is LAST to be
    # processed is the one that gets squeezed out, so the result genuinely
    # depends on event_seq order (unlike the worked example, where the sum
    # exactly equals the cap and order happens not to matter).
    plt = pd.DataFrame([
        {"year_id": 1, "event_id": 1, "loss_amount": 90e6, "event_seq": 1},
        {"year_id": 1, "event_id": 2, "loss_amount": 90e6, "event_seq": 2},
        {"year_id": 1, "event_id": 3, "loss_amount": 90e6, "event_seq": 3},
    ])
    reordered = plt.copy()
    reordered["event_seq"] = [3, 2, 1]  # event 1 now processed last instead of first

    out_original = apply_xl_with_reinstatements(
        plt, retention=20e6, limit=50e6, num_reinstatements=1, reinstatement_rate=1.0, premium=1e6
    ).set_index("event_id")["recovery"]
    out_reordered = apply_xl_with_reinstatements(
        reordered, retention=20e6, limit=50e6, num_reinstatements=1, reinstatement_rate=1.0, premium=1e6
    ).set_index("event_id")["recovery"]

    assert out_original[1] == pytest.approx(50e6)   # processed first -> fully paid
    assert out_reordered[1] == pytest.approx(0.0)    # processed last -> pool exhausted


def test_xl_reinstatement_zero_reinstatements_caps_at_single_limit():
    plt = _worked_example_plt()
    out = apply_xl_with_reinstatements(
        plt, retention=20e6, limit=50e6, num_reinstatements=0, reinstatement_rate=1.0, premium=1e6
    )
    assert out["recovery"].sum() == pytest.approx(50e6)  # total cap == limit*(1+0)


def test_xl_reinstatement_resets_per_year():
    plt = pd.concat([
        _worked_example_plt(),
        _worked_example_plt().assign(year_id=2),
    ], ignore_index=True)
    out = apply_xl_with_reinstatements(
        plt, retention=20e6, limit=50e6, num_reinstatements=1, reinstatement_rate=1.0, premium=1e6
    )
    for year_id, group in out.groupby("year_id"):
        assert group.sort_values("event_seq")["recovery"].tolist() == pytest.approx([10e6, 50e6, 40e6])


# --- Multiple layers are independent ---

def test_multiple_xl_layers_are_independent():
    plt = pd.DataFrame([{"year_id": 1, "event_id": 1, "loss_amount": 100e6, "event_seq": 1}])
    low_layer = apply_xl_single_occurrence(plt, retention=10e6, limit=20e6)
    high_layer = apply_xl_single_occurrence(plt, retention=60e6, limit=70e6)
    assert low_layer.loc[0, "recovery"] == pytest.approx(20e6)
    assert high_layer.loc[0, "recovery"] == pytest.approx(40e6)  # min(max(100-60,0),70)


# --- AGG ---

def test_agg_below_retention_is_zero():
    plt = pd.DataFrame([
        {"year_id": 1, "event_id": 1, "loss_amount": 5e6, "event_seq": 1},
        {"year_id": 1, "event_id": 2, "loss_amount": 3e6, "event_seq": 1},
    ])
    out = apply_agg(plt, annual_retention=20e6, annual_limit=50e6)
    assert out.loc[0, "recovery"] == pytest.approx(0.0)


def test_agg_between_retention_and_limit():
    plt = pd.DataFrame([
        {"year_id": 1, "event_id": 1, "loss_amount": 25e6, "event_seq": 1},
        {"year_id": 1, "event_id": 2, "loss_amount": 15e6, "event_seq": 1},
    ])
    out = apply_agg(plt, annual_retention=20e6, annual_limit=50e6)
    assert out.loc[0, "year_total_loss"] == pytest.approx(40e6)
    assert out.loc[0, "recovery"] == pytest.approx(20e6)  # 40M - 20M retention


def test_agg_capped_at_annual_limit():
    plt = pd.DataFrame([{"year_id": 1, "event_id": 1, "loss_amount": 200e6, "event_seq": 1}])
    out = apply_agg(plt, annual_retention=20e6, annual_limit=50e6)
    assert out.loc[0, "recovery"] == pytest.approx(50e6)


# --- Dispatch + 50-treaty smoke test ---

def test_dispatch_unknown_type_raises():
    plt = _worked_example_plt()
    with pytest.raises(UnknownTreatyTypeError):
        apply_treaty(plt, pd.Series({"type": "SURPLUS"}))


def test_dispatch_routes_each_type_correctly():
    plt = _worked_example_plt()
    qs_result = apply_treaty(plt, pd.Series({"type": "QS", "share": 0.2, "per_occ_cap": None}))
    assert "recovery" in qs_result.columns

    xl_result = apply_treaty(plt, pd.Series({
        "type": "XL", "retention": 20e6, "limit": 50e6,
        "num_reinstatements": 1, "reinstatement_rate": 1.0, "premium": 1e6,
    }))
    assert xl_result["recovery"].tolist() == pytest.approx([10e6, 50e6, 40e6])

    agg_result = apply_treaty(plt, pd.Series({"type": "AGG", "annual_retention": 20e6, "annual_limit": 50e6}))
    assert "year_total_loss" in agg_result.columns


def test_run_for_fifty_treaties_on_simulated_data():
    elt = generate_elt(seed=1, num_events=30, perils=["Wind", "Flood"], regions=["NA_East", "NA_West"])
    plt = simulate_elt_to_plt(elt, seed=1, num_years=20)
    treaties = generate_treaties(seed=1, num_treaties=50)

    assert len(treaties) == 50
    for _, treaty in treaties.iterrows():
        result = apply_treaty(plt, treaty)
        assert len(result) > 0
        assert "recovery" in result.columns
        assert (result["recovery"] >= -1e-6).all()  # never negative (tiny float slack)
