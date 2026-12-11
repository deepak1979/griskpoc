"""Derives an ELT from ground-up EXPOSURE data (see exposure.py), instead
of generating ELT statistics directly out of thin air - answers the
guide's open question #2 for this prototype by actually building the
Exposure -> ELT path, not just asserting it.

ASSUMPTION (needs client/actuarial confirmation, same spirit as the
guide's other flagged items): per-peril annual occurrence rate and damage
ratio (mean loss as a fraction of total insured value) are illustrative,
not calibrated to any real catastrophe model. Each peril/region combination
present in the exposure data gets several synthetic "severity bands"
(rarer events cost more, per the classic cat-model shape of an ELT), via a
simple geometric rate decay - a real build would replace this whole
module with an actual vendor/in-house cat model's event set.
"""
import numpy as np
import pandas as pd

# peril_code -> (base_annual_rate for the most frequent/mildest band,
#                rate_decay per increasing severity band,
#                damage ratio - mean loss as a fraction of total TIV - per band)
PERIL_SEVERITY_ASSUMPTIONS = {
    "WIND_HU":        {"base_annual_rate": 0.08,  "rate_decay": 0.30, "damage_ratios": [0.02, 0.08, 0.20]},
    "SURGE":          {"base_annual_rate": 0.04,  "rate_decay": 0.30, "damage_ratios": [0.03, 0.10, 0.25]},
    "SCS_HAIL":       {"base_annual_rate": 0.50,  "rate_decay": 0.25, "damage_ratios": [0.01, 0.04, 0.10]},
    "TORNADO":        {"base_annual_rate": 0.15,  "rate_decay": 0.25, "damage_ratios": [0.05, 0.15, 0.35]},
    "WINTER_STORM":   {"base_annual_rate": 0.30,  "rate_decay": 0.30, "damage_ratios": [0.01, 0.03, 0.08]},
    "WILDFIRE":       {"base_annual_rate": 0.05,  "rate_decay": 0.25, "damage_ratios": [0.05, 0.20, 0.50]},
    "EQ":             {"base_annual_rate": 0.02,  "rate_decay": 0.20, "damage_ratios": [0.05, 0.20, 0.45]},
    "FLOOD_FLUVIAL":  {"base_annual_rate": 0.10,  "rate_decay": 0.30, "damage_ratios": [0.03, 0.10, 0.25]},
    "FLOOD_PLUVIAL":  {"base_annual_rate": 0.20,  "rate_decay": 0.30, "damage_ratios": [0.02, 0.06, 0.15]},
    "VOLCANIC":       {"base_annual_rate": 0.005, "rate_decay": 0.20, "damage_ratios": [0.10, 0.30, 0.60]},
}

SEVERITY_BAND_COUNT = 3

ELT_COLUMNS = ["event_id", "annual_rate", "mean_loss", "std_indep", "std_corr", "max_exposure", "peril", "region"]


def derive_elt_from_exposure(exposure: pd.DataFrame, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)

    totals = exposure.groupby(["peril_code", "region_code"])["tiv"].sum().reset_index()
    totals = totals.rename(columns={"peril_code": "peril", "region_code": "region", "tiv": "total_tiv"})

    rows = []
    event_id = 1
    for _, grp in totals.iterrows():
        assumption = PERIL_SEVERITY_ASSUMPTIONS[grp["peril"]]
        for band in range(SEVERITY_BAND_COUNT):
            annual_rate = assumption["base_annual_rate"] * (assumption["rate_decay"] ** band)
            mean_loss = grp["total_tiv"] * assumption["damage_ratios"][band]
            std_indep = mean_loss * float(rng.uniform(0.15, 0.30))
            std_corr = mean_loss * float(rng.uniform(0.05, 0.15))
            rows.append({
                "event_id": event_id,
                "annual_rate": round(float(annual_rate), 6),
                "mean_loss": round(float(mean_loss), 2),
                "std_indep": round(float(std_indep), 2),
                "std_corr": round(float(std_corr), 2),
                "max_exposure": round(float(grp["total_tiv"]), 2),
                "peril": grp["peril"],
                "region": grp["region"],
            })
            event_id += 1

    return pd.DataFrame(rows, columns=ELT_COLUMNS)
