import numpy as np
import pandas as pd


class ParallelRunMismatchError(Exception):
    pass


def generate_synthetic_legacy_grisk_output(new_recoveries: pd.DataFrame, seed: int, noise_scale: float = 0.0) -> pd.DataFrame:
    """ASSUMPTION: there is no real legacy G-Risk system to compare against
    in this POC, so a synthetic stand-in is produced by perturbing the new
    pipeline's own recoveries by a small configurable noise (noise_scale as
    a fraction of each value) - this exercises the comparison mechanism
    itself without claiming to model G-Risk's actual internals, which are
    one of the guide's open questions (#5)."""
    rng = np.random.default_rng(seed)
    legacy = new_recoveries.copy()
    noise = rng.normal(loc=0.0, scale=noise_scale, size=len(legacy))
    legacy["recovery"] = legacy["recovery"] * (1 + noise)
    return legacy


def reconcile_parallel_run(
    legacy: pd.DataFrame,
    new: pd.DataFrame,
    tolerance: float,
    key_cols: list[str] = None,
    value_col: str = "recovery",
) -> pd.DataFrame:
    """Compares legacy G-Risk output (or its synthetic stand-in) against the
    new pipeline's output, row by row on `key_cols`, and reports the
    difference against a configurable tolerance - the guide's Step 11
    parallel-run check. Returns a diff report with one row per key; does
    NOT raise by itself (see reconcile_or_fail for the fail-fast variant) -
    "reports differences", per the guide, rather than silently passing or
    failing the whole comparison on one bad row.
    """
    key_cols = key_cols or ["year_id", "event_id", "event_seq"]

    merged = legacy[key_cols + [value_col]].merge(
        new[key_cols + [value_col]], on=key_cols, how="outer", suffixes=("_legacy", "_new"), indicator=True
    )
    merged[f"{value_col}_legacy"] = merged[f"{value_col}_legacy"].fillna(0.0)
    merged[f"{value_col}_new"] = merged[f"{value_col}_new"].fillna(0.0)

    merged["abs_diff"] = (merged[f"{value_col}_legacy"] - merged[f"{value_col}_new"]).abs()
    denom = merged[[f"{value_col}_legacy", f"{value_col}_new"]].abs().max(axis=1).replace(0, np.nan)
    merged["rel_diff"] = (merged["abs_diff"] / denom).fillna(0.0)

    merged["within_tolerance"] = merged["rel_diff"] <= tolerance
    merged["present_in"] = merged["_merge"].map({
        "both": "both", "left_only": "legacy_only", "right_only": "new_only",
    })
    return merged.drop(columns=["_merge"])


def reconcile_or_fail(legacy: pd.DataFrame, new: pd.DataFrame, tolerance: float, key_cols: list[str] = None) -> pd.DataFrame:
    """Fail-fast variant for orchestration (guide: 'Fail-fast on any
    assertion'): runs reconcile_parallel_run() and raises
    ParallelRunMismatchError, naming the offending rows, if anything is
    outside tolerance or missing from either side."""
    report = reconcile_parallel_run(legacy, new, tolerance, key_cols)
    bad = report[~report["within_tolerance"]]
    if not bad.empty:
        raise ParallelRunMismatchError(
            f"{len(bad)} row(s) outside tolerance {tolerance}: "
            f"{bad.head(5).to_dict(orient='records')}"
        )
    return report
