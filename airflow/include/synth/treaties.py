import numpy as np
import pandas as pd

TREATY_TYPES = ["QS", "XL", "AGG"]


def generate_treaties(seed: int, num_treaties: int, currency: str = "USD") -> pd.DataFrame:
    rng = np.random.default_rng(seed)

    # cycle through types then shuffle, so all three types are always
    # represented regardless of num_treaties (as long as >= 3)
    reps = (num_treaties + len(TREATY_TYPES) - 1) // len(TREATY_TYPES)
    types = np.array((TREATY_TYPES * reps)[:num_treaties])
    rng.shuffle(types)

    rows = []
    for i, treaty_type in enumerate(types, start=1):
        row = {
            "treaty_id": i,
            "type": treaty_type,
            "currency": currency,
            "premium": round(float(rng.uniform(50_000, 2_000_000)), 2),
            "share": np.nan,
            "per_occ_cap": np.nan,
            "retention": np.nan,
            "limit": np.nan,
            "num_reinstatements": np.nan,
            "reinstatement_rate": np.nan,
            "annual_retention": np.nan,
            "annual_limit": np.nan,
        }
        if treaty_type == "QS":
            row["share"] = round(float(rng.uniform(0.1, 0.5)), 4)
            # per_occ_cap is explicitly optional (guide step 9) - only ~half
            # of synthetic QS treaties carry one, to exercise both paths.
            if rng.random() < 0.5:
                row["per_occ_cap"] = round(float(rng.uniform(5e6, 20e6)), 2)
        elif treaty_type == "XL":
            retention = round(float(rng.uniform(10e6, 30e6)), 2)
            limit = round(float(rng.uniform(20e6, 60e6)), 2)
            row["retention"] = retention
            row["limit"] = limit
            row["num_reinstatements"] = int(rng.integers(0, 4))
            row["reinstatement_rate"] = round(float(rng.uniform(0.5, 1.0)), 4)
        elif treaty_type == "AGG":
            annual_retention = round(float(rng.uniform(20e6, 50e6)), 2)
            annual_limit = round(float(rng.uniform(60e6, 150e6)), 2)
            row["annual_retention"] = annual_retention
            row["annual_limit"] = annual_limit
        rows.append(row)

    return pd.DataFrame(rows)
