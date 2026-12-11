import numpy as np
import pandas as pd


def generate_elt(seed: int, num_events: int, perils: list[str], regions: list[str]) -> pd.DataFrame:
    rng = np.random.default_rng(seed)

    peril = rng.choice(perils, size=num_events)
    region = rng.choice(regions, size=num_events)
    annual_rate = rng.uniform(0.01, 0.5, size=num_events)
    mean_loss = rng.uniform(1e6, 1e8, size=num_events)
    std_indep = mean_loss * rng.uniform(0.1, 0.3, size=num_events)
    std_corr = mean_loss * rng.uniform(0.05, 0.2, size=num_events)
    max_exposure = mean_loss * rng.uniform(2.0, 5.0, size=num_events)

    return pd.DataFrame({
        "event_id": np.arange(1, num_events + 1),
        "annual_rate": annual_rate,
        "mean_loss": mean_loss,
        "std_indep": std_indep,
        "std_corr": std_corr,
        "max_exposure": max_exposure,
        "peril": peril,
        "region": region,
    })
