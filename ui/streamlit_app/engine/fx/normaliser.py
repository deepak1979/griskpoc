import pandas as pd

LOSS_COLUMNS = ["mean_loss", "std_indep", "std_corr", "max_exposure"]


class MissingFxRateError(Exception):
    pass


def normalise_to_treaty_currency(
    df: pd.DataFrame,
    region_currency: dict,
    fx_rates: pd.DataFrame,
    as_of_date: str,
    treaty_currency: str = "USD",
    loss_columns: list[str] = LOSS_COLUMNS,
) -> pd.DataFrame:
    """Convert loss amounts to the treaty currency using the FX table.

    ASSUMPTION: ELT rows carry no per-event date, so a single as_of_date's
    rate is used for every row (see config.yaml `fx.as_of_date`); a region's
    native currency comes from the `region_currency` config mapping.
    """
    out = df.copy()
    out["currency"] = out["region"].map(region_currency)

    missing_currency = out["currency"].isna()
    if missing_currency.any():
        bad_regions = sorted(out.loc[missing_currency, "region"].unique().tolist())
        raise MissingFxRateError(f"no currency mapping for region(s): {bad_regions}")

    rates_on_date = fx_rates[fx_rates["date"] == pd.Timestamp(as_of_date)]
    rate_lookup = rates_on_date.set_index("currency")["rate_to_treaty_currency"].to_dict()

    unknown_currencies = sorted(set(out["currency"].unique()) - set(rate_lookup))
    if unknown_currencies:
        raise MissingFxRateError(
            f"no FX rate found for currency(ies) {unknown_currencies} on {as_of_date}"
        )

    out["fx_rate"] = out["currency"].map(rate_lookup)
    for col in loss_columns:
        out[col] = out[col] * out["fx_rate"]
    out["treaty_currency"] = treaty_currency
    return out
