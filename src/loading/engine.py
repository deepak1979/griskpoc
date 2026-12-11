import numpy as np
import pandas as pd

# ASSUMPTION (guide step 3): fallback runs most to least specific. ELT rows
# carry peril/region but no BU, so the bu_region_peril / bu_peril levels are
# only reachable when a `bu` context is supplied explicitly (they never match
# for a plain ELT row) - this keeps Step 3's output row count == input row
# count, as the guide's acceptance criteria requires. Needs client
# confirmation (see docs/decisions.md and the guide's open question #3).
FALLBACK_LEVEL_KEYS = {
    "bu_region_peril": ["bu", "region", "peril"],
    "bu_peril": ["bu", "peril"],
    "region_peril": ["region", "peril"],
    "peril_default": ["peril"],
}

# Design decision: a loading factor scales the whole loss distribution
# (mean and its dispersion) and the exposure ceiling together, not just the
# mean - annual_rate (frequency) is left untouched since loading factors are
# a severity/exposure adjustment, not a frequency one.
LOSS_COLUMNS_SCALED_BY_FACTOR = ["mean_loss", "std_indep", "std_corr", "max_exposure"]


class UnmatchedLoadingFactorError(Exception):
    pass


def resolve_loading_factors(
    elt: pd.DataFrame, matrix: pd.DataFrame, fallback_levels: list[str], bu: str | None = None
) -> pd.DataFrame:
    """Resolve one factor per ELT row via the configured fallback level order.
    Single set-based operation per level (a constant number of merges, not a
    per-row loop) - mirrors how the SQL version is a COALESCE of LEFT JOINs."""
    df = elt.copy()
    if bu is not None:
        df["bu"] = bu
    df["factor"] = np.nan
    df["loading_fallback_level"] = pd.Series([None] * len(df), dtype=object)

    for level in fallback_levels:
        keys = FALLBACK_LEVEL_KEYS[level]
        if "bu" in keys and "bu" not in df.columns:
            continue  # bu-specific level unreachable without a bu context

        still_missing = df["factor"].isna()
        if not still_missing.any():
            break

        lookup = matrix
        for col in ("bu", "region", "peril"):
            lookup = lookup[lookup[col].notna()] if col in keys else lookup[lookup[col].isna()]
        lookup = (
            lookup[keys + ["factor"]]
            .rename(columns={"factor": "_factor"})
            .drop_duplicates(subset=keys)
        )

        merged = df.loc[still_missing, keys].merge(lookup, on=keys, how="left")
        found_mask = merged["_factor"].notna().to_numpy()
        matched_idx = df.loc[still_missing].index[found_mask]
        df.loc[matched_idx, "factor"] = merged.loc[found_mask, "_factor"].to_numpy()
        df.loc[matched_idx, "loading_fallback_level"] = level

    if df["factor"].isna().any():
        bad_events = df.loc[df["factor"].isna(), "event_id"].tolist()
        raise UnmatchedLoadingFactorError(
            f"no loading factor found (not even at peril-default level) for "
            f"event_id(s): {bad_events}"
        )
    return df


def apply_loading_factors(
    elt: pd.DataFrame, matrix: pd.DataFrame, fallback_levels: list[str], bu: str | None = None
) -> pd.DataFrame:
    resolved = resolve_loading_factors(elt, matrix, fallback_levels, bu=bu)
    for col in LOSS_COLUMNS_SCALED_BY_FACTOR:
        resolved[col] = resolved[col] * resolved["factor"]
    return resolved
