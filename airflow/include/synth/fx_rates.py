import numpy as np
import pandas as pd


def generate_fx_rates(
    seed: int,
    currencies: list[str],
    start_date: str,
    num_days: int,
    treaty_currency: str = "USD",
) -> pd.DataFrame:
    """Daily FX rates to the treaty currency. The treaty currency itself
    always has an identity rate of 1.0."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range(start_date, periods=num_days, freq="D")

    rows = []
    for currency in currencies:
        if currency == treaty_currency:
            rates = np.ones(num_days)
        else:
            base = rng.uniform(0.7, 1.5)
            walk = rng.normal(0, 0.01, size=num_days).cumsum()
            rates = base + walk

        for date, rate in zip(dates, rates):
            rows.append({"date": date, "currency": currency,
                         "rate_to_treaty_currency": float(rate)})

    return pd.DataFrame(rows, columns=["date", "currency", "rate_to_treaty_currency"])
