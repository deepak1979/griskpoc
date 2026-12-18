import numpy as np
import pandas as pd


def generate_glob_fractions(
    seed: int, perils: list[str], regions: list[str], business_units: list[str]
) -> pd.DataFrame:
    """GLOB fractions per peril/region, summing to 1.00 across business units."""
    rng = np.random.default_rng(seed)
    rows = []
    for peril in perils:
        for region in regions:
            fractions = rng.dirichlet(np.ones(len(business_units)))
            for bu, fraction in zip(business_units, fractions):
                rows.append({"peril": peril, "region": region, "bu": bu,
                              "fraction": float(fraction)})
    return pd.DataFrame(rows, columns=["peril", "region", "bu", "fraction"])


def generate_broken_glob_fractions(
    seed: int, perils: list[str], regions: list[str], business_units: list[str]
) -> pd.DataFrame:
    """Same as generate_glob_fractions but one peril/region group is deliberately
    broken (does not sum to 1.00), to exercise the step-4 validation failure path."""
    df = generate_glob_fractions(seed, perils, regions, business_units).copy()
    first_group_mask = (df["peril"] == perils[0]) & (df["region"] == regions[0])
    df.loc[df[first_group_mask].index[0], "fraction"] *= 1.2
    return df
