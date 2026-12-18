import pandas as pd


def apply_agg(plt: pd.DataFrame, annual_retention: float, annual_limit: float) -> pd.DataFrame:
    """Aggregate treaty: apply the annual aggregate retention/limit to the
    year's total loss - one recovery figure per year, not per occurrence."""
    year_totals = plt.groupby("year_id")["loss_amount"].sum().rename("year_total_loss")
    recovery = (year_totals - float(annual_retention)).clip(lower=0).clip(upper=float(annual_limit))
    return pd.DataFrame({
        "year_id": year_totals.index,
        "year_total_loss": year_totals.to_numpy(),
        "recovery": recovery.to_numpy(),
    })
