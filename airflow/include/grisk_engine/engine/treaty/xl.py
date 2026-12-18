import numpy as np
import pandas as pd


def apply_xl_single_occurrence(plt: pd.DataFrame, retention: float, limit: float) -> pd.DataFrame:
    """Plain XL, single layer, no reinstatement cap: recovery = min(max(loss
    - retention, 0), limit) per occurrence, independent of all others
    (unlimited occurrences per year). Stateless - needs no ordering."""
    out = plt.copy()
    out["recovery"] = (out["loss_amount"] - float(retention)).clip(lower=0).clip(upper=float(limit))
    return out[["year_id", "event_id", "event_seq", "recovery"]]


def apply_xl_with_reinstatements(
    plt: pd.DataFrame,
    retention: float,
    limit: float,
    num_reinstatements: int,
    reinstatement_rate: float,
    premium: float,
) -> pd.DataFrame:
    """XL with a finite number of reinstatements - order-dependent within a
    year (needs event_seq, per the guide). Total recoverable in a year is
    capped at limit * (1 + num_reinstatements); within that, each
    occurrence is still individually capped at `limit`.

    DESIGN DECISION (worked example in docs/decisions.md): implemented as a
    closed-form vectorised computation using the cumulative sum of each
    occurrence's per-occurrence-capped amount, ordered by event_seq within
    year - this is mathematically equivalent to a sequential stateful walk
    (processing occurrences one at a time, tracking remaining pool) because
    the running pool is monotonically decreasing against a fixed cap. No
    per-row Python loop, and it mirrors exactly what the SQL window-function
    version computes.
    """
    # coerce explicitly: a row pulled from a mixed-dtype DataFrame via
    # .iterrows() carries object-dtype scalars, which can silently degrade
    # downstream pandas numeric ops (e.g. .clip()) to object dtype too.
    retention = float(retention)
    limit = float(limit)
    num_reinstatements = int(num_reinstatements)
    reinstatement_rate = float(reinstatement_rate)
    premium = float(premium)

    total_year_cap = limit * (1 + num_reinstatements)

    out = plt.sort_values(["year_id", "event_seq"]).reset_index(drop=True).copy()
    out["loss_amount"] = out["loss_amount"].astype("float64")
    per_occ_capped = (out["loss_amount"] - retention).clip(lower=0).clip(upper=limit)

    cum_total = per_occ_capped.groupby(out["year_id"]).cumsum()
    cum_before = cum_total - per_occ_capped

    remaining = (total_year_cap - cum_before).clip(lower=0)
    recovery = np.minimum(per_occ_capped, remaining)
    cum_after = cum_before + recovery

    # DESIGN DECISION: the reinstatement premium is charged only on the
    # portion of each occurrence's recovery that comes from BEYOND the
    # original limit (i.e. required a reinstatement), pro-rated when a
    # single occurrence's recovery straddles that boundary - computed as
    # the overlap of [cum_before, cum_after] with [limit, total_year_cap].
    reinstated_amount = (
        np.minimum(cum_after, total_year_cap) - np.maximum(cum_before, limit)
    ).clip(lower=0)
    reinstatement_premium = premium * reinstated_amount / limit * reinstatement_rate

    out["recovery"] = recovery
    out["reinstated_amount"] = reinstated_amount
    out["reinstatement_premium"] = reinstatement_premium
    return out[
        ["year_id", "event_id", "event_seq", "recovery", "reinstated_amount", "reinstatement_premium"]
    ]
