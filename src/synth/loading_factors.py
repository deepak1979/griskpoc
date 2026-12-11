import numpy as np
import pandas as pd


def generate_loading_factor_matrix(
    seed: int,
    business_units: list[str],
    regions: list[str],
    perils: list[str],
    specific_prob: float = 0.4,
    bu_peril_prob: float = 0.5,
    region_peril_prob: float = 0.5,
) -> pd.DataFrame:
    """Deliberately incomplete BU x Region x Peril factor matrix.

    Every peril always gets a peril-only default row, so step 3's
    4-level fallback (bu+region+peril -> bu+peril -> region+peril -> peril)
    always has somewhere to land. The more specific levels are populated
    only probabilistically, to exercise that fallback in tests.
    """
    rng = np.random.default_rng(seed)
    rows = []

    for peril in perils:
        rows.append({"bu": None, "region": None, "peril": peril,
                     "factor": round(float(rng.uniform(0.9, 1.1)), 4)})

        for region in regions:
            if rng.random() < region_peril_prob:
                rows.append({"bu": None, "region": region, "peril": peril,
                             "factor": round(float(rng.uniform(0.85, 1.2)), 4)})

        for bu in business_units:
            if rng.random() < bu_peril_prob:
                rows.append({"bu": bu, "region": None, "peril": peril,
                             "factor": round(float(rng.uniform(0.85, 1.2)), 4)})

            for region in regions:
                if rng.random() < specific_prob:
                    rows.append({"bu": bu, "region": region, "peril": peril,
                                 "factor": round(float(rng.uniform(0.8, 1.3)), 4)})

    return pd.DataFrame(rows, columns=["bu", "region", "peril", "factor"])
