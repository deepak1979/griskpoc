"""Synthetic ground-up EXPOSURE data (guide glossary: "Exposure data" - the
input a cat model actually ingests; the ELT is *derived* from it, not a
replacement for it). Building this closes the guide's open question #2
("Is the simulation input an ELT, or exposure data?") for this prototype:
here, exposure data is the true input, and the ELT becomes a derived
aggregate - see elt_from_exposure.py.
"""
import numpy as np
import pandas as pd

from .reference_data import PERIL_REGION_RELEVANCE, region_codes, business_unit_codes

CONSTRUCTION_TYPES = ["Frame", "Masonry", "Steel", "Reinforced Concrete", "Fire-Resistive"]
OCCUPANCIES = ["Office", "Retail", "Warehouse", "Manufacturing", "Residential", "Hospitality"]
LINES_OF_BUSINESS = ["Commercial Property", "Habitational", "Industrial", "Builders Risk"]

# Approximate representative lat/long per region, for lightweight
# geospatial flavour - not real locations, just plausible jitter anchors.
_REGION_ANCHOR = {
    "NA_Northeast": (41.5, -73.5), "NA_Southeast": (33.0, -81.0), "NA_Gulf": (29.5, -94.0),
    "NA_Midwest": (41.0, -89.0), "NA_West": (38.0, -121.5),
}


def generate_exposure_data(
    seed: int, num_locations: int, max_perils_per_location: int = 3,
) -> pd.DataFrame:
    """One row per (location, peril it is actually exposed to) - the same
    building's TIV repeated across each peril a catastrophe model would
    run it through, not split across perils (a building's full value is at
    risk from wind OR earthquake OR fire, not divided between them)."""
    rng = np.random.default_rng(seed)
    regions = region_codes()
    bus = business_unit_codes()

    rows = []
    policy_id_counter = 1
    for location_id in range(1, num_locations + 1):
        region = rng.choice(regions)
        bu = rng.choice(bus)
        lob = rng.choice(LINES_OF_BUSINESS)
        construction = rng.choice(CONSTRUCTION_TYPES)
        occupancy = rng.choice(OCCUPANCIES)
        year_built = int(rng.integers(1960, 2024))
        tiv = round(float(rng.uniform(500_000, 50_000_000)), 2)
        limit = round(tiv * float(rng.uniform(0.8, 1.0)), 2)
        deductible = round(tiv * float(rng.uniform(0.005, 0.03)), 2)

        lat_anchor, lon_anchor = _REGION_ANCHOR[region]
        latitude = round(lat_anchor + float(rng.uniform(-2.5, 2.5)), 4)
        longitude = round(lon_anchor + float(rng.uniform(-2.5, 2.5)), 4)

        relevant_perils = PERIL_REGION_RELEVANCE[region]
        n_perils = int(rng.integers(1, min(max_perils_per_location, len(relevant_perils)) + 1))
        location_perils = rng.choice(relevant_perils, size=n_perils, replace=False)

        for peril_code in location_perils:
            rows.append({
                "location_id": location_id,
                "policy_id": policy_id_counter,
                "bu_code": bu,
                "region_code": region,
                "peril_code": peril_code,
                "line_of_business": lob,
                "construction_type": construction,
                "occupancy": occupancy,
                "year_built": year_built,
                "latitude": latitude,
                "longitude": longitude,
                "tiv": tiv,
                "policy_limit": limit,
                "policy_deductible": deductible,
            })
        policy_id_counter += 1

    return pd.DataFrame(rows)
