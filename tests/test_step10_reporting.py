import pandas as pd
import pytest

from src.synth.elt import generate_elt
from src.synth.glob_fractions import generate_glob_fractions
from src.simulate.engine import simulate_elt_to_plt
from src.glob.allocator import allocate_glob_on_plt
from src.treaty.xl import apply_xl_with_reinstatements
from src.reporting.metrics import (
    compute_annual_totals, compute_aal, compute_aep_curve, compute_oep_curve,
    compute_tvar, reallocate_recovery_to_bu, tvar_by_bu_and_treaty,
    gross_ceded_net_reconciliation,
)

PERILS = ["Wind", "Flood"]
REGIONS = ["NA_East", "NA_West"]
BUS = ["Property", "Casualty"]
NUM_YEARS = 2000


@pytest.fixture(scope="module")
def plt():
    elt = generate_elt(seed=1, num_events=30, perils=PERILS, regions=REGIONS)
    return simulate_elt_to_plt(elt, seed=1, num_years=NUM_YEARS)


def test_aal_matches_mean_of_annual_totals(plt):
    annual = compute_annual_totals(plt, NUM_YEARS)
    assert len(annual) == NUM_YEARS
    assert compute_aal(annual) == pytest.approx(annual.mean())


def test_aep_curve_is_monotonically_decreasing(plt):
    curve = compute_aep_curve(plt, NUM_YEARS)
    assert (curve["loss"].diff().dropna() <= 0).all()
    assert (curve["exceedance_probability"].diff().dropna() >= 0).all()
    assert curve["exceedance_probability"].max() == pytest.approx(1.0)


def test_oep_curve_uses_annual_max_not_annual_total(plt):
    oep = compute_oep_curve(plt, NUM_YEARS)
    aep = compute_aep_curve(plt, NUM_YEARS)
    # OEP (single biggest occurrence) can never exceed AEP (whole year's total)
    # at the same exceedance probability rank
    assert (oep["loss"].to_numpy() <= aep["loss"].to_numpy() + 1e-6).all()


def test_tvar_is_at_least_aal():
    annual = pd.Series([10.0, 20.0, 30.0, 40.0, 100.0])
    aal = compute_aal(annual)
    tvar = compute_tvar(annual, percentile=0.8)
    assert tvar >= aal
    assert tvar == pytest.approx(100.0)  # only the single worst year is >= 80th percentile here


def test_gross_ceded_net_reconciliation_balances(plt):
    recoveries = apply_xl_with_reinstatements(
        plt, retention=10e6, limit=40e6, num_reinstatements=2, reinstatement_rate=1.0, premium=1e6
    )
    recon = gross_ceded_net_reconciliation(plt, recoveries, NUM_YEARS)
    assert (recon["net"] + recon["ceded"] - recon["gross"]).abs().max() < 1e-6
    assert (recon["net"] >= -1e-6).all()  # treaty never cedes more than the gross loss


def test_gross_ceded_net_reconciliation_zero_recoveries_means_net_equals_gross(plt):
    empty_recoveries = pd.DataFrame(columns=["year_id", "event_id", "event_seq", "recovery"])
    recon = gross_ceded_net_reconciliation(plt, empty_recoveries, NUM_YEARS)
    assert (recon["ceded"] == 0).all()
    assert (recon["net"] == recon["gross"]).all()


def test_reallocate_recovery_to_bu_preserves_total():
    glob_split = pd.DataFrame([
        {"year_id": 1, "event_id": 1, "event_seq": 1, "bu": "Property", "loss_amount": 60.0},
        {"year_id": 1, "event_id": 1, "event_seq": 1, "bu": "Casualty", "loss_amount": 40.0},
    ])
    recoveries = pd.DataFrame([{"year_id": 1, "event_id": 1, "event_seq": 1, "recovery": 50.0}])
    bu_recoveries = reallocate_recovery_to_bu(recoveries, glob_split)
    assert bu_recoveries.set_index("bu")["recovery"].to_dict() == pytest.approx({"Property": 30.0, "Casualty": 20.0})
    assert bu_recoveries["recovery"].sum() == pytest.approx(50.0)


def test_tvar_by_bu_and_treaty_on_simulated_data(plt):
    elt_meta = generate_elt(seed=1, num_events=30, perils=PERILS, regions=REGIONS)[["event_id", "peril", "region"]]
    glob_fractions = generate_glob_fractions(seed=1, perils=PERILS, regions=REGIONS, business_units=BUS)
    glob_split = allocate_glob_on_plt(plt, elt_meta, glob_fractions)

    recoveries = apply_xl_with_reinstatements(
        plt, retention=10e6, limit=40e6, num_reinstatements=2, reinstatement_rate=1.0, premium=1e6
    ).assign(treaty_id=1)

    bu_recoveries = reallocate_recovery_to_bu(recoveries, glob_split).assign(treaty_id=1)
    result = tvar_by_bu_and_treaty(bu_recoveries, NUM_YEARS, percentile=0.95)

    assert set(result["bu"]) == set(BUS)
    assert (result["tvar"] >= result["aal"] - 1e-6).all()
