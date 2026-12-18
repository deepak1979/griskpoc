# "Oasis E2E" demo data for the GRisk Simulation Wizard

Unlike `oasis-poc/piwind_demo_data/` (which starts from PiWind's own
bundled 10-location fixture's reference loss output), this scenario starts
one step further upstream: a **synthetic exposure book**
(`oasis-poc/synthetic_locations/generate_piwind_locations.py`) built to
live genuinely inside PiWind's own real modeled coverage area (real
`area_peril_id` grid, real occupancy codes) - not PiWind's own fixture, and
not Chubb's data either. The whole point is to demonstrate the full chain
- RAW exposure -> Oasis's real engine -> this project's own engine - with
one run_id shared across both, not just a coincidence of event numbering.

| File | Rows | Source |
|---|---|---|
| `piwind_e2e_elt.csv` | 478 events | `event_id` = real PiWind catalogue IDs with non-zero loss against the **synthetic** 25-location exposure (`oasis-poc/synthetic_locations/output/SourceLocOEDPiWind_E2E.csv`, seed=42). `annual_rate` = 1/1000 (same ASSUMPTION as piwind_elt.csv - PiWind's real `occurrence_lt.csv` is a 1,000-year set, each event occurs once). `mean_loss`/`max_exposure` = this exposure's own real computed GUL (`gul_S1_melt.csv`, SampleType 1) from running Oasis's real engine against it on SPCS (job run `e2e-seed-run-01`, `AUDIT.OASIS_E2E_RUNS`). `std_indep` floored at 15% of mean_loss (same ASSUMPTION as piwind_elt.csv). `peril`="WW1" (PiWind's OED group-peril code for windstorm+surge), `region`="UK". |
| `piwind_e2e_loading_factors.csv` | — | Same 4-level fallback structure as `piwind_loading_factors.csv`, peril relabelled WW1. |
| `piwind_e2e_glob_fractions.csv` | 1 row | Single-BU book (Property) -> fraction 1.00 for WW1/UK. |
| `piwind_e2e_treaties.csv` | 6 treaties | 2x QS / 2x XL / 2x AGG, GBP, sized to this exposure's real loss scale (per-event mean loss GBP 5,661-12,183,687 - roughly 3x piwind_demo_data's scale, matching this book's larger total TIV). |
| `piwind_e2e_fx_rates.csv` | 365 days | Reused from `piwind_demo_data/` unchanged - same USD/GBP/EUR rates, treaty currency is GBP in both scenarios. |

Real numbers from the seed run (`AUDIT.OASIS_E2E_RUNS`, run_id
`e2e-seed-run-01`): GUL (ground-up) = **552,058,025**, IL (insured, post
policy) = **105,780,200**, RI (net, post Oasis-FM-treaty) =
**105,780,200** (ceded ≈ 0 for this particular book/layer combination -
these account.csv layers happen not to bite materially at this exposure's
loss scale; a genuine result, not an error).

## How to use

In the GRisk Simulation Wizard, at Step 1 choose **Upload file**, treaty
currency = **GBP**, upload `piwind_e2e_elt.csv`; repeat "Upload file" at
Steps 2/5/6 with the matching `piwind_e2e_*` CSVs above. Submit the run as
normal at Step 8 - this project's own QS/XL/AGG engine runs over these
event IDs under **your new run_id**. Then, still on Step 8, scroll to
"Oasis E2E demo" and click its button: it launches
`oasis-poc/Dockerfile.piwind_e2e` (keys lookup -> `gulcalc` -> Oasis's own
FM module) against the same synthetic exposure book, **passing your
run_id through as `OASIS_RUN_ID`** - so `AUDIT.OASIS_E2E_RUNS` /
`PRODUCTION.OASIS_E2E_EVENT_LOSSES` land under the exact same run_id as
`LANDING.ELT_RAW`, `AUDIT.RUN_LOG` and `PRODUCTION.RECOVERIES`.

## What this is NOT

This is **not** Chubb's data, and it is **not** a hazard/vulnerability
model that would let Oasis simulate *arbitrary* uploaded exposure - it only
works because this specific 25-location book was deliberately generated to
sit inside PiWind's own tiny modeled footprint (see
`oasis-poc/synthetic_locations/generate_piwind_locations.py`'s docstring
for the real lat/long boundary and valid occupancy codes). Swap in exposure
from anywhere else and Oasis's keys lookup would find no match at all.

## Tables this scenario touches (naming convention: `OASIS_E2E_` prefix)

- `LANDING.OASIS_E2E_EXPOSURE_RAW` - the synthetic exposure book itself, for
  traceability in Snowflake (reference data, not per-run - `RUN_ID` is NULL;
  the same 25-location book is reused across every wizard run of this
  scenario).
- `LANDING.ELT_RAW`, `AUDIT.RUN_LOG`, `PRODUCTION.RECOVERIES` - this
  project's own pipeline, keyed by the wizard's own run_id (unchanged
  schema/tables - just a new scenario's data).
- `AUDIT.OASIS_E2E_RUNS`, `PRODUCTION.OASIS_E2E_EVENT_LOSSES` - Oasis's
  real engine's output for this scenario, keyed by **the same run_id**
  (see `oasis-poc/write_results_e2e.py` - this is the one genuine
  difference from the `OASIS_REAL_RUNS` / piwind_elt.csv scenario, which
  only shares event numbering, not run_id).
