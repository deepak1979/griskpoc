import numpy as np
import pandas as pd

from .validator import validate_glob_fractions, GlobValidationError

PLT_SPLIT_COLUMNS = ["year_id", "event_id", "event_seq", "bu", "loss_amount"]


class GlobAllocationError(Exception):
    pass


def allocate_glob_on_plt(
    plt: pd.DataFrame,
    elt_meta: pd.DataFrame,
    glob_fractions: pd.DataFrame,
    tolerance: float = 1e-9,
) -> pd.DataFrame:
    """Split each PLT loss by peril/region GLOB fractions into BU rows.

    `elt_meta` only needs event_id/peril/region (PLT itself carries no
    peril/region after simulation, so this re-joins back to the ELT that
    produced it). Reuses Step 4's validate_glob_fractions() as a guard, so a
    broken fraction table is rejected here too, not just at Step 4.
    """
    validate_glob_fractions(glob_fractions, tolerance=tolerance)

    merged = plt.merge(elt_meta[["event_id", "peril", "region"]], on="event_id", how="left")
    missing_meta = merged["peril"].isna()
    if missing_meta.any():
        bad_events = sorted(merged.loc[missing_meta, "event_id"].unique().tolist())
        raise GlobAllocationError(f"no peril/region metadata for event_id(s): {bad_events}")

    merged = merged.merge(
        glob_fractions[["peril", "region", "bu", "fraction"]], on=["peril", "region"], how="left"
    )
    missing_fraction = merged["fraction"].isna()
    if missing_fraction.any():
        bad = merged.loc[missing_fraction, ["peril", "region"]].drop_duplicates().values.tolist()
        raise GlobAllocationError(f"no GLOB fractions for peril/region: {bad}")

    merged["loss_amount"] = merged["loss_amount"] * merged["fraction"]

    _check_control_totals(plt, merged, tolerance)

    return merged[PLT_SPLIT_COLUMNS].reset_index(drop=True)


def _check_control_totals(plt: pd.DataFrame, split: pd.DataFrame, tolerance: float) -> None:
    per_row_original = plt.set_index(["year_id", "event_id", "event_seq"])["loss_amount"]
    per_row_split = split.groupby(["year_id", "event_id", "event_seq"])["loss_amount"].sum()

    aligned_original, aligned_split = per_row_original.align(per_row_split)
    row_mismatch = ~np.isclose(aligned_original, aligned_split, rtol=tolerance, atol=0)
    if row_mismatch.any():
        bad_rows = aligned_original.index[row_mismatch].tolist()
        raise GlobAllocationError(f"GLOB split control total mismatch for PLT row(s): {bad_rows}")

    original_total = plt["loss_amount"].sum()
    split_total = split["loss_amount"].sum()
    if not np.isclose(original_total, split_total, rtol=tolerance, atol=0):
        raise GlobAllocationError(
            f"GLOB split overall control total mismatch: original={original_total}, split={split_total}"
        )
