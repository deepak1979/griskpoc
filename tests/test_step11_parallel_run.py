import pandas as pd
import pytest

from src.orchestrate.parallel_run import (
    generate_synthetic_legacy_grisk_output, reconcile_parallel_run, reconcile_or_fail,
    ParallelRunMismatchError,
)


def _new_recoveries():
    return pd.DataFrame([
        {"year_id": 1, "event_id": 1, "event_seq": 1, "recovery": 100.0},
        {"year_id": 1, "event_id": 2, "event_seq": 2, "recovery": 200.0},
        {"year_id": 2, "event_id": 3, "event_seq": 1, "recovery": 50.0},
    ])


def test_identical_outputs_are_all_within_tolerance():
    new = _new_recoveries()
    legacy = new.copy()
    report = reconcile_parallel_run(legacy, new, tolerance=0.01)
    assert report["within_tolerance"].all()
    assert (report["present_in"] == "both").all()


def test_small_perturbation_within_tolerance():
    new = _new_recoveries()
    legacy = generate_synthetic_legacy_grisk_output(new, seed=1, noise_scale=0.001)
    report = reconcile_parallel_run(legacy, new, tolerance=0.05)
    assert report["within_tolerance"].all()


def test_large_difference_flagged_outside_tolerance():
    new = _new_recoveries()
    legacy = new.copy()
    legacy.loc[0, "recovery"] = 500.0  # way off from 100.0
    report = reconcile_parallel_run(legacy, new, tolerance=0.01)
    bad = report[~report["within_tolerance"]]
    assert len(bad) == 1
    assert bad.iloc[0]["event_id"] == 1


def test_row_missing_from_one_side_is_reported_not_silently_dropped():
    new = _new_recoveries()
    legacy = new.iloc[:2].copy()  # drop the third row entirely
    report = reconcile_parallel_run(legacy, new, tolerance=0.01)
    missing_row = report[report["present_in"] == "new_only"]
    assert len(missing_row) == 1
    assert missing_row.iloc[0]["event_id"] == 3
    assert not missing_row.iloc[0]["within_tolerance"]  # legacy=0 vs new=50 is a real mismatch


def test_reconcile_or_fail_raises_naming_offending_rows():
    new = _new_recoveries()
    legacy = new.copy()
    legacy.loc[1, "recovery"] = 9999.0
    with pytest.raises(ParallelRunMismatchError, match="event_id"):
        reconcile_or_fail(legacy, new, tolerance=0.01)


def test_reconcile_or_fail_passes_silently_when_within_tolerance():
    new = _new_recoveries()
    legacy = new.copy()
    report = reconcile_or_fail(legacy, new, tolerance=0.01)
    assert report["within_tolerance"].all()
