import pandas as pd

PLT_COLUMNS = ["year_id", "event_id", "loss_amount", "event_seq"]


class AdjustmentError(Exception):
    pass


def apply_post_sim_adjustment(
    plt: pd.DataFrame,
    multipliers: float | dict,
    reason_code: str,
    approver: str,
    run_id: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Apply correction multipliers to PLT rows.

    `multipliers` is either a single float applied to every row, or a dict
    keyed by event_id (events not present default to 1.0 - unchanged).

    The input `plt` is never mutated - a defensive copy is adjusted and
    returned as a separate frame, per the guide's "original PLT stays
    immutable; adjusted PLT is a new table". Every adjusted row is logged
    with reason_code, approver and a timestamp.
    """
    if not reason_code or not approver:
        raise AdjustmentError("reason_code and approver are required for every adjustment")

    adjusted = plt.copy(deep=True)
    if isinstance(multipliers, dict):
        multiplier_series = adjusted["event_id"].map(multipliers).fillna(1.0)
    else:
        multiplier_series = pd.Series(float(multipliers), index=adjusted.index)

    adjusted["loss_amount"] = adjusted["loss_amount"] * multiplier_series

    audit_log = pd.DataFrame({
        "run_id": run_id,
        "year_id": plt["year_id"].to_numpy(),
        "event_id": plt["event_id"].to_numpy(),
        "event_seq": plt["event_seq"].to_numpy(),
        "original_loss_amount": plt["loss_amount"].to_numpy(),
        "adjusted_loss_amount": adjusted["loss_amount"].to_numpy(),
        "multiplier": multiplier_series.to_numpy(),
        "reason_code": reason_code,
        "approver": approver,
        "timestamp": pd.Timestamp.now("UTC"),
    })

    return adjusted[PLT_COLUMNS], audit_log
