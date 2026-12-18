"""
Generates synthetic OED location.csv / account.csv files whose coordinates
fall deliberately inside PiWind's real modeled coverage area, so Oasis's
real keys lookup (rtree point-in-polygon against areaperil_dict.parquet)
finds a genuine areaperil_id/vulnerability_id for every row - as opposed to
feeding it a pre-aggregated ELT, which has no location detail left to look
up (see docs/decisions.md for why that path doesn't work).

PiWind's own coverage area (read from keys_data/PiWind/areaperil_dict.csv,
all 4 corners of all 200 area_peril_id cells):
    latitude  52.7339933 .. 52.7946584
    longitude -0.9176515 .. -0.8569864
(a ~6km x 4km patch near Melton Mowbray, Leicestershire, UK - PiWind's
bundled demo exposure sits inside this same box).

Outside this box, PiWind's rtree lookup returns no match at all (no
areaperil_id covers it) - gulcalc would skip or error on that row. This is
the hard boundary: it's not a config knob, it's the literal extent of
PiWind's hazard footprint grid.

Usage:
    python generate_piwind_locations.py --n 25 --seed 42 --out ./output
"""
import argparse
import csv
import random

# From keys_data/PiWind/areaperil_dict.csv - PiWind's real modeled extent.
LAT_MIN, LAT_MAX = 52.7339933, 52.7946584
LON_MIN, LON_MAX = -0.9176515, -0.8569864

# Occupancy codes PiWind's vulnerability_dict.csv actually has a curve for.
# 1050 = the code PiWind's own bundled demo locations use (masonry/timber
# residential); a few more residential/commercial codes thrown in for variety.
VALID_OCCUPANCY_CODES = [1050, 1051, 1052, 1100, 1101, 1150, 1200, 2050, 2100]

CONSTRUCTION_CODE = 5000  # matches PiWind's own demo locations
LOC_PERILS_COVERED = "WW1"  # OED code PiWind's lookup splits into WTC + WSS


def gen_locations(n: int, seed: int, port_number: int = 1, acc_number: str = "SYN0001"):
    """Matches oasis-poc/piwind_model/tests/inputs/SourceLocOEDPiWind10.csv's
    own column set exactly (the raw OED source file oasislmf.json's
    oed_location_csv points at) - no extra columns, so this can drop straight
    in as a same-shaped replacement.
    """
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        lat = rng.uniform(LAT_MIN, LAT_MAX)
        lon = rng.uniform(LON_MIN, LON_MAX)
        tiv = round(rng.uniform(50_000, 1_000_000), 2)
        rows.append({
            "PortNumber": port_number,
            "AccNumber": acc_number,
            "LocNumber": 90000000 + i,
            "IsTenant": 1,
            "BuildingID": 1,
            "CountryCode": "GB",
            "Latitude": round(lat, 8),
            "Longitude": round(lon, 8),
            "StreetAddress": f"{i + 1} Synthetic Row",
            "PostalCode": "LE13 0HL",
            "OccupancyCode": rng.choice(VALID_OCCUPANCY_CODES),
            "ConstructionCode": CONSTRUCTION_CODE,
            "LocPerilsCovered": LOC_PERILS_COVERED,
            "BuildingTIV": tiv,
            "OtherTIV": 0.0,
            "ContentsTIV": 0.0,
            "BITIV": 0.0,
            "LocCurrency": "GBP",
            "OEDVersion": "latest version",
        })
    return rows


def write_location_csv(rows, path):
    fieldnames = list(rows[0].keys())
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def write_account_csv(path, port_number: int = 1, acc_number: str = "SYN0001"):
    """Matches SourceAccOEDPiWind.csv's exact column set/order - two simple
    layers, same shape as PiWind's own bundled demo account."""
    common = {
        "PortNumber": port_number,
        "AccNumber": acc_number,
        "AccCurrency": "GBP",
        "PolPerilsCovered": LOC_PERILS_COVERED,
        "PolInceptionDate": "2026-01-01",
        "PolExpiryDate": "2026-12-31",
        "PolPeril": LOC_PERILS_COVERED,
        "OEDVersion": "latest version",
    }
    rows = [
        {**common, "PolNumber": "Layer1", "LayerNumber": 1,
         "LayerParticipation": 0.3, "LayerLimit": 5_000_000.0, "LayerAttachment": 500_000.0},
        {**common, "PolNumber": "Layer2", "LayerNumber": 2,
         "LayerParticipation": 0.3, "LayerLimit": 100_000_000.0, "LayerAttachment": 5_500_000.0},
    ]
    fieldnames = ["PortNumber", "AccNumber", "AccCurrency", "PolNumber", "PolPerilsCovered",
                  "PolInceptionDate", "PolExpiryDate", "PolPeril", "LayerNumber",
                  "LayerParticipation", "LayerLimit", "LayerAttachment", "OEDVersion"]
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=25)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="./output")
    args = ap.parse_args()

    import os
    os.makedirs(args.out, exist_ok=True)

    rows = gen_locations(args.n, args.seed)
    loc_path = os.path.join(args.out, "SourceLocOEDPiWind_E2E.csv")
    acc_path = os.path.join(args.out, "SourceAccOEDPiWind_E2E.csv")
    write_location_csv(rows, loc_path)
    write_account_csv(acc_path)

    print(f"Wrote {len(rows)} synthetic locations to {loc_path}")
    print(f"lat range used:  {min(r['Latitude'] for r in rows)} .. {max(r['Latitude'] for r in rows)}")
    print(f"lon range used:  {min(r['Longitude'] for r in rows)} .. {max(r['Longitude'] for r in rows)}")
    print("Sample row:", rows[0])
