import pandas as pd


def compute_annual_totals(plt: pd.DataFrame, num_years: int, value_col: str = "loss_amount") -> pd.Series:
    """Per-year total, reindexed over the FULL simulated horizon (1..num_years)
    so years with zero occurrences still count as 0, not missing - needed
    for AAL to divide by the right denominator."""
    totals = plt.groupby("year_id")[value_col].sum()
    return totals.reindex(range(1, num_years + 1), fill_value=0.0)


def compute_annual_max(plt: pd.DataFrame, num_years: int, value_col: str = "loss_amount") -> pd.Series:
    maxima = plt.groupby("year_id")[value_col].max()
    return maxima.reindex(range(1, num_years + 1), fill_value=0.0)


def compute_aal(annual_totals: pd.Series) -> float:
    """Average Annual Loss."""
    return float(annual_totals.mean())


def _empirical_exceedance_curve(values: pd.Series) -> pd.DataFrame:
    sorted_desc = values.sort_values(ascending=False).reset_index(drop=True)
    n = len(sorted_desc)
    exceedance_probability = (sorted_desc.index + 1) / n
    return pd.DataFrame({"loss": sorted_desc.to_numpy(), "exceedance_probability": exceedance_probability})


def compute_aep_curve(plt: pd.DataFrame, num_years: int, value_col: str = "loss_amount") -> pd.DataFrame:
    """Aggregate Exceedance Probability curve: P(annual total loss >= x),
    built empirically from the simulated years."""
    return _empirical_exceedance_curve(compute_annual_totals(plt, num_years, value_col))


def compute_oep_curve(plt: pd.DataFrame, num_years: int, value_col: str = "loss_amount") -> pd.DataFrame:
    """Occurrence Exceedance Probability curve: P(largest single occurrence
    in a year >= x), built empirically from the simulated years."""
    return _empirical_exceedance_curve(compute_annual_max(plt, num_years, value_col))


def compute_tvar(annual_totals: pd.Series, percentile: float) -> float:
    """Tail Value at Risk: mean of annual totals at or beyond the given
    percentile (e.g. percentile=0.99 for the 1-in-100 tail)."""
    threshold = annual_totals.quantile(percentile)
    tail = annual_totals[annual_totals >= threshold]
    return float(tail.mean())


def reallocate_recovery_to_bu(recoveries: pd.DataFrame, glob_split: pd.DataFrame) -> pd.DataFrame:
    """ASSUMPTION (not specified by the guide): a treaty recovery is a
    whole-book figure (no BU dimension - treaties attach to the ceding
    company's total loss, not a BU). To report ceded/net 'by BU', each
    recovery is allocated back down to BUs using the SAME proportions as
    the gross loss's own GLOB split for that (year_id, event_id, event_seq)
    - i.e. ceded follows the same BU mix as the gross loss it came from.
    Needs client confirmation if a different allocation is intended.
    """
    gross_by_row = glob_split.groupby(["year_id", "event_id", "event_seq"])["loss_amount"].sum().rename("row_gross")
    merged = glob_split.merge(gross_by_row, on=["year_id", "event_id", "event_seq"])
    merged["bu_share"] = merged["loss_amount"] / merged["row_gross"]

    out = merged.merge(recoveries, on=["year_id", "event_id", "event_seq"], how="inner")
    out["recovery"] = out["recovery"] * out["bu_share"]
    return out[["year_id", "event_id", "event_seq", "bu", "recovery"]]


def tvar_by_bu_and_treaty(
    bu_recoveries: pd.DataFrame, num_years: int, percentile: float
) -> pd.DataFrame:
    """bu_recoveries must carry columns year_id, bu, treaty_id, recovery."""
    rows = []
    for (bu, treaty_id), group in bu_recoveries.groupby(["bu", "treaty_id"]):
        annual = group.groupby("year_id")["recovery"].sum().reindex(range(1, num_years + 1), fill_value=0.0)
        rows.append({
            "bu": bu, "treaty_id": treaty_id,
            "aal": compute_aal(annual), "tvar": compute_tvar(annual, percentile),
        })
    return pd.DataFrame(rows, columns=["bu", "treaty_id", "aal", "tvar"])


def gross_ceded_net_reconciliation(
    plt: pd.DataFrame, recoveries: pd.DataFrame, num_years: int
) -> pd.DataFrame:
    """Per-year gross/ceded/net view. 'ceded' here is the total recovery
    across whichever treaty/treaties are passed in `recoveries` - the
    guide's acceptance test is that this always balances exactly
    (gross = ceded + net), by definition of net."""
    gross = compute_annual_totals(plt, num_years)
    ceded = recoveries.groupby("year_id")["recovery"].sum().reindex(range(1, num_years + 1), fill_value=0.0)
    net = gross - ceded
    return pd.DataFrame({
        "year_id": gross.index,
        "gross": gross.to_numpy(),
        "ceded": ceded.to_numpy(),
        "net": net.to_numpy(),
    })
