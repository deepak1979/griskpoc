"""Generates the 4 upload-ready Excel files for the GRisk Simulation Wizard,
using the project's own synthetic generators (src/synth/*) and reference
catalogs (src/synth/reference_data.py) - so their shape exactly matches what
the wizard (and pipeline_snowpark.py) expect. Run from the repo root:

    python scripts/generate_upload_templates.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.synth.elt import generate_elt
from src.synth.loading_factors import generate_loading_factor_matrix
from src.synth.glob_fractions import generate_glob_fractions
from src.synth.treaties import generate_treaties
from src.synth.reference_data import peril_codes, region_codes, business_unit_codes

OUT_DIR = Path(__file__).resolve().parents[1] / "uploads"
OUT_DIR.mkdir(exist_ok=True)

SEED = 42
PERILS = peril_codes()
REGIONS = region_codes()
BUS = business_unit_codes()

elt = generate_elt(seed=SEED, num_events=500, perils=PERILS, regions=REGIONS)
loading_matrix = generate_loading_factor_matrix(seed=SEED, business_units=BUS, regions=REGIONS, perils=PERILS)
glob_fractions = generate_glob_fractions(seed=SEED, perils=PERILS, regions=REGIONS, business_units=BUS)
treaties = generate_treaties(seed=SEED, num_treaties=50)

files = {
    "GRisk_01_RawExposure_ELT_v1.xlsx": (elt, "ELT"),
    "GRisk_02_LoadingFactors_v1.xlsx": (loading_matrix, "LOADING_FACTORS"),
    "GRisk_03_GLOBFractions_v1.xlsx": (glob_fractions, "GLOB_FRACTIONS"),
    "GRisk_04_TreatyDefinitions_v1.xlsx": (treaties, "TREATY_DEFINITIONS"),
}

for filename, (df, sheet) in files.items():
    path = OUT_DIR / filename
    df.to_excel(path, sheet_name=sheet, index=False)
    print(f"wrote {path}  ({len(df)} rows, sheet={sheet})")

print("\nDone. These 4 files are the wizard's upload inputs for:")
print("  Step 1 (Upload & Run Info)      -> GRisk_01_RawExposure_ELT_v1.xlsx")
print("  Step 2 (Loading Factors)        -> GRisk_02_LoadingFactors_v1.xlsx")
print("  Step 5 (GLOB Allocation)        -> GRisk_03_GLOBFractions_v1.xlsx")
print("  Step 6 (Treaty Selection)       -> GRisk_04_TreatyDefinitions_v1.xlsx")
