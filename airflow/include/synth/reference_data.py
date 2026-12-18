"""Reference/dimension data so every id in the pipeline (peril, region, BU,
treaty, event) has a meaningful, human-readable value to look up - not just
a bare code. These are static, hand-authored catalogs (not seeded random
generators like the rest of src/synth/), since a reference table's whole
point is to be a fixed, agreed vocabulary.

ASSUMPTION: this is a representative, not authoritative, catalog of North
American P&C catastrophe perils/regions for Wave 1 - needs client
confirmation on exact scope (ties to the guide's open question #4, which
treaty/peril structures are actually in Wave 1).
"""
import pandas as pd

# 10 widely-recognized North American P&C catastrophe perils (guide asks
# for "at least 10 kinds of perils").
PERILS = [
    {"peril_id": 1, "peril_code": "WIND_HU", "peril_name": "Hurricane Wind",
     "peril_category": "Wind", "description": "Sustained wind damage from a tropical cyclone making landfall."},
    {"peril_id": 2, "peril_code": "SURGE", "peril_name": "Storm Surge",
     "peril_category": "Flood", "description": "Coastal flooding driven by hurricane/tropical storm wind setup."},
    {"peril_id": 3, "peril_code": "SCS_HAIL", "peril_name": "Severe Convective Storm (Hail)",
     "peril_category": "Convective", "description": "Hail damage from severe thunderstorms."},
    {"peril_id": 4, "peril_code": "TORNADO", "peril_name": "Tornado",
     "peril_category": "Convective", "description": "Localized, high-intensity wind damage from tornadoes."},
    {"peril_id": 5, "peril_code": "WINTER_STORM", "peril_name": "Winter Storm / Freeze",
     "peril_category": "Winter", "description": "Snow, ice and freeze damage, including pipe-burst losses."},
    {"peril_id": 6, "peril_code": "WILDFIRE", "peril_name": "Wildfire",
     "peril_category": "Fire", "description": "Wildland fire spreading into insured structures."},
    {"peril_id": 7, "peril_code": "EQ", "peril_name": "Earthquake",
     "peril_category": "Geophysical", "description": "Ground shaking and related earthquake damage."},
    {"peril_id": 8, "peril_code": "FLOOD_FLUVIAL", "peril_name": "Flood - Fluvial (River)",
     "peril_category": "Flood", "description": "River/waterway overflow flooding."},
    {"peril_id": 9, "peril_code": "FLOOD_PLUVIAL", "peril_name": "Flood - Pluvial (Flash/Surface)",
     "peril_category": "Flood", "description": "Flash/surface-water flooding from intense rainfall."},
    {"peril_id": 10, "peril_code": "VOLCANIC", "peril_name": "Volcanic Activity",
     "peril_category": "Geophysical", "description": "Ashfall, lava and related volcanic damage (Pacific Northwest)."},
]

# 5 North American regions - a modest, realistic expansion of Wave 1's
# original 3-region config (NA_East/NA_West/NA_Gulf), kept compatible with
# earlier steps' region codes.
REGIONS = [
    {"region_id": 1, "region_code": "NA_Northeast", "region_name": "US Northeast",
     "country": "USA", "description": "New England through Mid-Atlantic coastal states."},
    {"region_id": 2, "region_code": "NA_Southeast", "region_name": "US Southeast",
     "country": "USA", "description": "Carolinas through Georgia, inland from the Gulf."},
    {"region_id": 3, "region_code": "NA_Gulf", "region_name": "US Gulf Coast",
     "country": "USA", "description": "Texas through Florida panhandle, Gulf of Mexico coastline."},
    {"region_id": 4, "region_code": "NA_Midwest", "region_name": "US Midwest",
     "country": "USA", "description": "Great Plains and Great Lakes states."},
    {"region_id": 5, "region_code": "NA_West", "region_name": "US West Coast",
     "country": "USA", "description": "California, Oregon, Washington, Pacific Northwest."},
]

# Which perils are actually plausible in which region - used to generate
# realistic exposure data (a Gulf Coast location isn't exposed to volcanic
# risk; a Northeast location isn't exposed to wildfire at any real scale).
PERIL_REGION_RELEVANCE = {
    "NA_Northeast": ["WIND_HU", "SURGE", "WINTER_STORM", "SCS_HAIL", "FLOOD_FLUVIAL", "FLOOD_PLUVIAL"],
    "NA_Southeast": ["WIND_HU", "SURGE", "TORNADO", "SCS_HAIL", "FLOOD_FLUVIAL", "FLOOD_PLUVIAL"],
    "NA_Gulf": ["WIND_HU", "SURGE", "TORNADO", "SCS_HAIL", "FLOOD_FLUVIAL", "FLOOD_PLUVIAL"],
    "NA_Midwest": ["TORNADO", "SCS_HAIL", "WINTER_STORM", "FLOOD_FLUVIAL", "FLOOD_PLUVIAL"],
    "NA_West": ["EQ", "WILDFIRE", "VOLCANIC", "WINTER_STORM", "FLOOD_PLUVIAL"],
}

BUSINESS_UNITS = [
    {"bu_id": 1, "bu_code": "Property", "bu_name": "Commercial Property", "division": "P&C Commercial"},
    {"bu_id": 2, "bu_code": "Casualty", "bu_name": "General Casualty", "division": "P&C Commercial"},
    {"bu_id": 3, "bu_code": "Marine", "bu_name": "Marine & Cargo", "division": "Specialty"},
]


def peril_reference() -> pd.DataFrame:
    return pd.DataFrame(PERILS)


def region_reference() -> pd.DataFrame:
    return pd.DataFrame(REGIONS)


def business_unit_reference() -> pd.DataFrame:
    return pd.DataFrame(BUSINESS_UNITS)


def peril_codes() -> list[str]:
    return [p["peril_code"] for p in PERILS]


def region_codes() -> list[str]:
    return [r["region_code"] for r in REGIONS]


def business_unit_codes() -> list[str]:
    return [b["bu_code"] for b in BUSINESS_UNITS]


_CEDANT_NAMES = [
    "Atlantic Coastal Mutual", "Great Plains Farmers Assurance", "Pacific Rim Property & Casualty",
    "Lakeshore Mutual Insurance", "Summit Ridge Insurance Group", "Gulfstream Underwriters",
    "Heritage Commercial Insurance", "Continental Crossroads Insurance", "Evergreen State Mutual",
    "Blue Harbor Insurance Company", "Red River Underwriting Agency", "Keystone Alliance Insurance",
    "Cascade Mutual Group", "Liberty Grove Insurance", "Northstar Commercial Underwriters",
]


def treaty_reference(treaty_ids: list[int], seed: int) -> pd.DataFrame:
    """Gives every treaty_id a meaningful name and cedant - a separate
    lookup table, so the numeric treaty definitions in
    generate_treaties() (src/synth/treaties.py) don't need to change."""
    import numpy as np
    rng = np.random.default_rng(seed)
    rows = []
    for tid in treaty_ids:
        cedant = _CEDANT_NAMES[(tid - 1) % len(_CEDANT_NAMES)]
        rows.append({
            "treaty_id": tid,
            "treaty_name": f"{cedant} - Treaty {tid:03d}",
            "cedant_name": cedant,
            "inception_date": "2026-01-01",
            "expiry_date": "2026-12-31",
        })
    return pd.DataFrame(rows)


_EVENT_ADJECTIVES = ["Minor", "Moderate", "Significant", "Severe", "Extreme"]


def event_reference(elt: pd.DataFrame) -> pd.DataFrame:
    """Gives every event_id a descriptive name built from its peril/region
    and relative severity band (ranked by mean_loss within its own
    peril+region group) - purely cosmetic/contextual, not a modelling input."""
    df = elt[["event_id", "peril", "region"]].copy()
    rank = elt.groupby(["peril", "region"])["mean_loss"].rank(method="first").astype(int)
    group_size = elt.groupby(["peril", "region"])["mean_loss"].transform("count")
    band_idx = ((rank - 1) * len(_EVENT_ADJECTIVES) / group_size).astype(int).clip(upper=len(_EVENT_ADJECTIVES) - 1)
    df["severity_band"] = [_EVENT_ADJECTIVES[i] for i in band_idx]
    df["event_name"] = (
        df["severity_band"] + " " + df["peril"].astype(str) + " Event - " + df["region"].astype(str)
        + " (#" + df["event_id"].astype(str) + ")"
    )
    return df[["event_id", "peril", "region", "severity_band", "event_name"]]
