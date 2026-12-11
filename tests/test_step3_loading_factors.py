import pandas as pd
import pytest

from src.config import load_config
from src.synth.elt import generate_elt
from src.synth.loading_factors import generate_loading_factor_matrix
from src.loading.engine import resolve_loading_factors, apply_loading_factors, UnmatchedLoadingFactorError
from src.loading.sql_engine import run_sql_loading_factors

FALLBACK_LEVELS = ["bu_region_peril", "bu_peril", "region_peril", "peril_default"]


def _matrix():
    return pd.DataFrame([
        {"bu": None, "region": None, "peril": "Wind", "factor": 1.0},
        {"bu": None, "region": None, "peril": "Flood", "factor": 2.0},
        {"bu": None, "region": "NA_East", "peril": "Wind", "factor": 1.5},
    ])


def _elt_row(event_id, peril, region, mean_loss=10.0):
    return {
        "event_id": event_id, "annual_rate": 0.1, "mean_loss": mean_loss,
        "std_indep": 1.0, "std_corr": 0.5, "max_exposure": 50.0,
        "peril": peril, "region": region,
    }


def test_resolves_region_peril_level_when_present():
    elt = pd.DataFrame([_elt_row(1, "Wind", "NA_East")])
    resolved = resolve_loading_factors(elt, _matrix(), FALLBACK_LEVELS)
    assert resolved.loc[0, "factor"] == 1.5
    assert resolved.loc[0, "loading_fallback_level"] == "region_peril"


def test_falls_back_to_peril_default_when_region_peril_missing():
    elt = pd.DataFrame([_elt_row(2, "Wind", "NA_West")])
    resolved = resolve_loading_factors(elt, _matrix(), FALLBACK_LEVELS)
    assert resolved.loc[0, "factor"] == 1.0
    assert resolved.loc[0, "loading_fallback_level"] == "peril_default"


def test_expected_factor_chosen_per_fallback_level_mixed_batch():
    elt = pd.DataFrame([
        _elt_row(1, "Wind", "NA_East"),   # region_peril -> 1.5
        _elt_row(2, "Wind", "NA_West"),   # peril_default -> 1.0
        _elt_row(3, "Flood", "NA_East"),  # peril_default -> 2.0
    ])
    resolved = resolve_loading_factors(elt, _matrix(), FALLBACK_LEVELS)
    levels = resolved.set_index("event_id")["loading_fallback_level"].to_dict()
    factors = resolved.set_index("event_id")["factor"].to_dict()
    assert levels == {1: "region_peril", 2: "peril_default", 3: "peril_default"}
    assert factors == {1: 1.5, 2: 1.0, 3: 2.0}


def test_unmatched_event_raises_clear_error():
    elt = pd.DataFrame([_elt_row(99, "Quake", "NA_East")])  # Quake has no entry at all
    with pytest.raises(UnmatchedLoadingFactorError, match="99"):
        resolve_loading_factors(elt, _matrix(), FALLBACK_LEVELS)


def test_output_row_count_equals_input():
    elt = generate_elt(seed=1, num_events=200, perils=["Wind", "Flood", "Quake"],
                        regions=["NA_East", "NA_West", "NA_Gulf"])
    matrix = generate_loading_factor_matrix(seed=1, business_units=["Property", "Casualty", "Marine"],
                                             regions=["NA_East", "NA_West", "NA_Gulf"],
                                             perils=["Wind", "Flood", "Quake"])
    resolved = apply_loading_factors(elt, matrix, FALLBACK_LEVELS)
    assert len(resolved) == len(elt)
    assert set(resolved["event_id"]) == set(elt["event_id"])


def test_total_reconciles_to_expected_multiplier_effect():
    elt = pd.DataFrame([_elt_row(1, "Wind", "NA_East", mean_loss=100.0),
                         _elt_row(2, "Flood", "NA_East", mean_loss=50.0)])
    loaded = apply_loading_factors(elt, _matrix(), FALLBACK_LEVELS)
    # event 1: region_peril factor 1.5 -> 150; event 2: peril_default factor 2.0 -> 100
    assert loaded.set_index("event_id")["mean_loss"].to_dict() == {1: 150.0, 2: 100.0}
    assert loaded["mean_loss"].sum() == pytest.approx(100.0 * 1.5 + 50.0 * 2.0)


def test_sql_implementation_matches_python_reference():
    elt = generate_elt(seed=3, num_events=150, perils=["Wind", "Flood", "Quake"],
                        regions=["NA_East", "NA_West", "NA_Gulf"])
    matrix = generate_loading_factor_matrix(seed=3, business_units=["Property", "Casualty", "Marine"],
                                             regions=["NA_East", "NA_West", "NA_Gulf"],
                                             perils=["Wind", "Flood", "Quake"])

    py_result = apply_loading_factors(elt, matrix, FALLBACK_LEVELS).sort_values("event_id").reset_index(drop=True)
    sql_result = run_sql_loading_factors(elt, matrix, FALLBACK_LEVELS).sort_values("event_id").reset_index(drop=True)

    pd.testing.assert_series_equal(py_result["factor"], sql_result["factor"], check_names=False)
    pd.testing.assert_series_equal(py_result["mean_loss"], sql_result["mean_loss"], check_names=False)
    assert py_result["loading_fallback_level"].astype(str).tolist() == \
        sql_result["loading_fallback_level"].astype(str).tolist()
