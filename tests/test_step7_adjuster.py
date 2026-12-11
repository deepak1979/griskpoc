import pandas as pd
import pytest

from src.adjust.engine import apply_post_sim_adjustment, AdjustmentError


def _plt():
    return pd.DataFrame([
        {"year_id": 1, "event_id": 1, "loss_amount": 100.0, "event_seq": 1},
        {"year_id": 1, "event_id": 2, "loss_amount": 200.0, "event_seq": 1},
        {"year_id": 2, "event_id": 1, "loss_amount": 50.0, "event_seq": 1},
    ])


def _hash(df: pd.DataFrame) -> int:
    return int(pd.util.hash_pandas_object(df, index=True).sum())


def test_original_plt_unchanged_after_global_multiplier():
    plt = _plt()
    before = _hash(plt)
    apply_post_sim_adjustment(plt, 1.05, reason_code="TREND_2026", approver="jdoe", run_id="run1")
    assert _hash(plt) == before


def test_global_multiplier_applied_to_every_row():
    plt = _plt()
    adjusted, _ = apply_post_sim_adjustment(plt, 1.05, reason_code="TREND_2026", approver="jdoe", run_id="run1")
    expected = (plt["loss_amount"] * 1.05).tolist()
    assert adjusted["loss_amount"].tolist() == pytest.approx(expected)


def test_per_event_multiplier_only_affects_named_events():
    plt = _plt()
    adjusted, _ = apply_post_sim_adjustment(
        plt, {1: 1.2}, reason_code="REMODEL_WIND", approver="jdoe", run_id="run2"
    )
    # event_id 1 rows scaled by 1.2, event_id 2 unchanged (defaults to 1.0)
    assert adjusted.loc[adjusted["event_id"] == 1, "loss_amount"].tolist() == pytest.approx([120.0, 60.0])
    assert adjusted.loc[adjusted["event_id"] == 2, "loss_amount"].tolist() == pytest.approx([200.0])


def test_audit_rows_present_with_reason_code_approver_timestamp():
    plt = _plt()
    _, audit_log = apply_post_sim_adjustment(plt, 1.1, reason_code="TREND_2026", approver="jdoe", run_id="run3")
    assert len(audit_log) == len(plt)
    assert (audit_log["reason_code"] == "TREND_2026").all()
    assert (audit_log["approver"] == "jdoe").all()
    assert audit_log["timestamp"].notna().all()
    assert audit_log["adjusted_loss_amount"].tolist() == pytest.approx(
        (audit_log["original_loss_amount"] * audit_log["multiplier"]).tolist()
    )


def test_missing_reason_code_or_approver_raises():
    plt = _plt()
    with pytest.raises(AdjustmentError):
        apply_post_sim_adjustment(plt, 1.1, reason_code="", approver="jdoe", run_id="run4")
    with pytest.raises(AdjustmentError):
        apply_post_sim_adjustment(plt, 1.1, reason_code="TREND_2026", approver="", run_id="run4")


def test_adjusted_is_a_separate_object_from_original():
    plt = _plt()
    adjusted, _ = apply_post_sim_adjustment(plt, 1.1, reason_code="TREND_2026", approver="jdoe", run_id="run5")
    assert adjusted is not plt
    assert not adjusted["loss_amount"].equals(plt["loss_amount"])
