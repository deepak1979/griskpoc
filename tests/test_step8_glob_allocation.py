import pandas as pd
import pytest

from src.glob.allocator import allocate_glob_on_plt, GlobAllocationError
from src.glob.validator import GlobValidationError


def _plt():
    return pd.DataFrame([
        {"year_id": 1, "event_id": 1, "loss_amount": 100.0, "event_seq": 1},
        {"year_id": 1, "event_id": 2, "loss_amount": 200.0, "event_seq": 1},
        {"year_id": 2, "event_id": 1, "loss_amount": 50.0, "event_seq": 1},
    ])


def _elt_meta():
    return pd.DataFrame([
        {"event_id": 1, "peril": "Wind", "region": "NA_East"},
        {"event_id": 2, "peril": "Flood", "region": "NA_West"},
    ])


def _glob_fractions():
    return pd.DataFrame([
        {"peril": "Wind", "region": "NA_East", "bu": "Property", "fraction": 0.6},
        {"peril": "Wind", "region": "NA_East", "bu": "Casualty", "fraction": 0.4},
        {"peril": "Flood", "region": "NA_West", "bu": "Property", "fraction": 0.3},
        {"peril": "Flood", "region": "NA_West", "bu": "Casualty", "fraction": 0.7},
    ])


def test_split_control_total_matches_original_per_row_and_overall():
    plt = _plt()
    split = allocate_glob_on_plt(plt, _elt_meta(), _glob_fractions())

    per_row = split.groupby(["year_id", "event_id", "event_seq"])["loss_amount"].sum()
    original = plt.set_index(["year_id", "event_id", "event_seq"])["loss_amount"]
    assert per_row.reindex(original.index).tolist() == pytest.approx(original.tolist())
    assert split["loss_amount"].sum() == pytest.approx(plt["loss_amount"].sum())


def test_fractions_applied_by_peril_region():
    plt = _plt()
    split = allocate_glob_on_plt(plt, _elt_meta(), _glob_fractions())

    event1_year1 = split[(split["event_id"] == 1) & (split["year_id"] == 1)]
    assert event1_year1.set_index("bu")["loss_amount"].to_dict() == {"Property": 60.0, "Casualty": 40.0}

    event2_year1 = split[(split["event_id"] == 2) & (split["year_id"] == 1)]
    assert event2_year1.set_index("bu")["loss_amount"].to_dict() == pytest.approx(
        {"Property": 60.0, "Casualty": 140.0}
    )


def test_output_row_count_is_input_times_number_of_bus_per_peril_region():
    plt = _plt()
    split = allocate_glob_on_plt(plt, _elt_meta(), _glob_fractions())
    assert len(split) == len(plt) * 2  # 2 BUs per peril/region in the fixture


def test_missing_elt_metadata_raises():
    plt = pd.DataFrame([{"year_id": 1, "event_id": 99, "loss_amount": 10.0, "event_seq": 1}])
    with pytest.raises(GlobAllocationError, match="99"):
        allocate_glob_on_plt(plt, _elt_meta(), _glob_fractions())


def test_missing_fraction_for_peril_region_raises():
    plt = pd.DataFrame([{"year_id": 1, "event_id": 3, "loss_amount": 10.0, "event_seq": 1}])
    elt_meta = pd.DataFrame([{"event_id": 3, "peril": "Quake", "region": "NA_Gulf"}])
    with pytest.raises(GlobAllocationError, match="Quake"):
        allocate_glob_on_plt(plt, elt_meta, _glob_fractions())


def test_invalid_fraction_table_is_rejected_before_splitting():
    plt = _plt()
    broken = _glob_fractions().copy()
    broken.loc[0, "fraction"] = 0.9  # now Wind/NA_East sums to 1.3
    with pytest.raises(GlobValidationError):
        allocate_glob_on_plt(plt, _elt_meta(), broken)
