# GRisk PoC — Deployment Guide

This repo is a prototype reinsurance-simulation pipeline for Chubb's
G-Risk → Snowflake migration (see [CLAUDE.md](CLAUDE.md) for the full brief,
glossary and open questions). It uses **synthetic data only** and is a proof
of approach for an RFP response, not production code.

This guide gets the whole thing running on a **brand-new Snowflake account**,
starting from nothing.

## What you get at the end

- A Snowflake database (`GRISK_POC`) with the full zone model (LANDING →
  STAGING → SIMULATION → PRODUCTION, plus AUDIT/REPORTING/APPS).
- A deployed **Streamlit-in-Snowflake app** — the GRisk Simulation Wizard —
  an 8-step guided UI that uploads exposure/reference data and runs the full
  pipeline (loading factors → FX → simulation → post-sim adjustment → GLOB
  allocation → QS/XL/AGG treaties) natively inside Snowflake, writing every
  stage to real tables with full audit lineage.
- Optionally, a separate local read-only dashboard (Angular + FastAPI) and an
  Oasis LMF proof-of-concept on Snowpark Container Services (SPCS).

## Repo layout

```
CLAUDE.md                  Project brief, glossary, build plan, open questions
DEPLOYMENT.md               This file
config.yaml                 Pipeline config (connection name, schema names, seeds, synth sizes)
sql/
  00_bootstrap_full_schema.sql   Run this FIRST — creates every schema/table/stage this repo needs
  ddl_step2.sql, ddl_physical_demo.sql, ddl_ui_app.sql   Historical, incremental DDL (superseded by 00_bootstrap; kept for reference)
src/                         Pure Python/NumPy reference pipeline (the "golden" engine) + Snowflake backends
  synth/                     Synthetic data generators (ELT, loading factors, GLOB fractions, treaties, FX, exposure)
  ingest/, loading/, fx/, simulate/, adjust/, glob/, treaty/, audit/, physical/, orchestrate/, reporting/
scripts/
  generate_upload_templates.py   Generates the 4 upload-ready Excel files the wizard expects
uploads/                     Those 4 generated Excel files (regenerate any time with the script above)
ui/streamlit_app/            The deployable Streamlit-in-Snowflake wizard (see below)
ui/backend/, ui/frontend/    Optional local read-only dashboard (FastAPI + Angular)
oasis-poc/                   Oasis LMF on SPCS proof-of-concept (see "Oasis on SPCS" section — has real limitations, read it)
dags/grisk_pipeline_dag.py   Reference Airflow DAG structure (Step 11) — illustrative, not deployed anywhere by default
tests/                       pytest suite for the pure-Python engine and Snowflake variants
```

## Prerequisites

- A Snowflake account (any edition that supports Streamlit-in-Snowflake and,
  optionally, Snowpark Container Services for the Oasis PoC).
- Python 3.11, `pip install -r requirements.txt`.
- [Snowflake CLI](https://docs.snowflake.com/en/developer-guide/snowflake-cli/index) (`snow`), version 3.x+.
- A named Snowflake CLI connection — **never commit `connections.toml`**, it
  holds credentials:

  ```powershell
  snow connection add
  ```

  Give it a name (this guide assumes `chubb_grisk`, matching `config.yaml`'s
  `connection.name` — change one or the other to match). Needs a role with
  rights to create databases/schemas/warehouses (e.g. `ACCOUNTADMIN` for a
  fresh PoC account, or a scoped role your Snowflake admin grants).

## 1. Bootstrap the schema

```powershell
snow sql -c chubb_grisk -f sql/00_bootstrap_full_schema.sql
```

This single idempotent script creates the `GRISK_POC` database, the
`COMPUTE_WH` warehouse, all 8 custom schemas, every table the pipeline and
wizard write to, and the `APPS.UPLOADS_STAGE` stage. Safe to re-run.

If your account/database/warehouse names differ from `GRISK_POC`/`COMPUTE_WH`,
update `config.yaml`'s `connection:` block and `ui/streamlit_app/snowflake.yml`
to match before continuing.

## 2. Deploy the Streamlit wizard

```powershell
cd ui/streamlit_app
snow streamlit deploy -c chubb_grisk --database GRISK_POC --schema APPS --replace
```

The command prints the app's URL on success
(`https://app.snowflake.com/<org>/<account>/#/streamlit-apps/GRISK_POC.APPS.GRISK_SIMULATION_WIZARD`).
**Use that printed URL, not `snow streamlit get-url`** — on some CLI versions
the latter reconstructs the URL from the local entity key (`grisk_wizard`)
rather than the real object name (`GRISK_SIMULATION_WIZARD`) and points to
the wrong place. Cross-check with
`SHOW STREAMLITS IN SCHEMA GRISK_POC.APPS` if in doubt.

`ui/streamlit_app/` is fully self-contained — `pipeline_snowpark.py` (the
orchestration) and `engine/` (vendored copies of the pure pipeline logic from
`src/`) are deployed alongside `streamlit_app.py`, because Streamlit-in-
Snowflake's deploy bundle can only include files inside the app's own project
directory, not the repo's top-level `src/`. See
`ui/streamlit_app/engine/README.md` — if you change `src/`'s pipeline logic,
re-copy the matching files into `engine/` by hand; there's no automated sync.

**Known platform quirk**: Streamlit-in-Snowflake's execution sandbox rejects
`CREATE TEMPORARY FUNCTION`. The XL-treaty reinstatement UDTF is registered as
a **permanent** function instead (`is_permanent=True`, backed by
`APPS.UPLOADS_STAGE`), recreated idempotently on every run. If you ever see
`Unsupported statement type 'temporary FUNCTION'`, check that
`pipeline_snowpark.py`'s `register_xl_reinstatement_udtf(...)` call still
passes `is_permanent=True`.

**If a code change doesn't seem to take effect** after redeploying: the
app's backend container can stay warm and keep the old Python modules loaded
in memory (`sys.modules` caching). Close the browser tab fully and reopen the
URL — if it still looks stale, suspend/resume the warehouse
(`ALTER WAREHOUSE COMPUTE_WH SUSPEND; ALTER WAREHOUSE COMPUTE_WH RESUME;`) to
force a fresh container.

## 3. Generate test data and run it through the wizard

```powershell
python scripts/generate_upload_templates.py
```

Writes 4 files to `uploads/` (also already included in this repo):

| File | Wizard step |
|---|---|
| `GRisk_01_RawExposure_ELT_v1.xlsx` | Step 1 — Upload & Run Info |
| `GRisk_02_LoadingFactors_v1.xlsx` | Step 2 — Loading Factors |
| `GRisk_03_GLOBFractions_v1.xlsx` | Step 5 — GLOB Allocation |
| `GRisk_04_TreatyDefinitions_v1.xlsx` | Step 6 — Treaty Selection |

Open the app, upload all four at their matching steps, pick treaty types and
report outputs, and click **Submit Run** on Step 8. It writes every stage's
output into the real Snowflake tables (LANDING/STAGING/SIMULATION/PRODUCTION/
AUDIT) in-process, using the pure engine logic in `engine/` — the same
functions `src/physical/run_demo.py` uses locally, just run from inside the
app's own Snowpark session instead of an external connection.

To verify a run landed correctly:

```sql
SELECT COUNT(*) FROM GRISK_POC.PRODUCTION.RECOVERIES WHERE RUN_ID = '<your run id>';
SELECT * FROM GRISK_POC.AUDIT.RUN_LOG WHERE RUN_ID = '<your run id>';
```

## 4. Optional: the local read-only dashboard

`ui/backend` (FastAPI, port 8010) + `ui/frontend` (Angular, port 4210) is a
separate, already-built app that visualises the same Snowflake data with 6
tabs (Business Process, Data Explorer, Final Output, Audit & Lineage, Lineage
Map, Admin) and can also trigger a full local run via
`src/physical/run_demo.py`. It runs **outside** Snowflake, from your own
machine, using the same named connection.

```powershell
pip install fastapi uvicorn pydantic
cd ui/backend
uvicorn main:app --reload --port 8010

cd ui/frontend
npm install
npm start   # serves on :4210
```

See [ui/README.md](ui/README.md) for details.

## 5. Optional: Oasis LMF on Snowpark Container Services

`oasis-poc/` proves the real Oasis LMF engines (`evepy` → `modelpy` →
`gulmc`) run correctly and performantly as a Snowflake-native container job.
**Read this before relying on it**: it currently runs only against
`oasislmf`'s own bundled demo/fixture model with hardcoded tiny event lists —
there's no hazard+vulnerability model mapping this project's own synthetic
peril/region taxonomy to Oasis's `areaperil_id` scheme, so it **cannot yet
simulate this repo's own uploaded exposure data**. The wizard's Step 8 "Run
Oasis LMF job on SPCS" button exercises it as a real, separate step, clearly
labelled as illustrative — it does not feed the run's actual PLT/recoveries.

To stand it up on a fresh account:

```sql
-- uncomment and run the CONTAINERS section at the bottom of
-- sql/00_bootstrap_full_schema.sql first, then:
```

```powershell
cd oasis-poc
docker build --platform linux/amd64 -t oasis-warmup-spcs:latest .
# tag and push to the image repository's URL, e.g.:
docker tag oasis-warmup-spcs:latest <account>.registry.snowflakecomputing.com/grisk_poc/containers/warmup_repo/oasis-warmup-spcs:latest
docker push <account>.registry.snowflakecomputing.com/grisk_poc/containers/warmup_repo/oasis-warmup-spcs:latest

python warmup_spcs/run_spcs_job.py
```

Building a genuine Oasis bridge to this project's own data would mean
constructing a synthetic hazard+vulnerability model (`footprint.bin`,
`vulnerability.bin`, `items.bin`, `coverages.bin`) — a separate, substantial
piece of engineering not yet started.

## 6. Tearing it down

```sql
DROP COMPUTE POOL IF EXISTS GRISK_POC_POOL;   -- if the Oasis section was ever run
DROP DATABASE IF EXISTS GRISK_POC;            -- drops everything else in one statement
```

## Known open questions / limitations (see also CLAUDE.md §7)

- No hazard/vulnerability model for Oasis (above) — simulation uses the
  project's own gamma/beta engine (`src/simulate/engine.py`), not Oasis.
- GLOB's exact business semantics (pre- vs post-simulation, gross vs net
  fraction tables) are still unconfirmed with Chubb.
- Pipeline writes are append-only and **not idempotent** per run_id — re-
  running the same run_id twice duplicates rows rather than overwriting. Use
  a fresh run_id per attempt, or clean up manually
  (`DELETE ... WHERE RUN_ID = '...'`) before retrying a failed run.
- There is no "Airflow inside Snowpark" product. Orchestration here is
  Snowflake-native (a Python function running inside the Streamlit app's own
  Snowpark session); `dags/grisk_pipeline_dag.py` is a reference DAG
  structure for a real Astronomer/Airflow deployment, not something this
  repo runs.
- Reconciliation tolerance and sign-off criteria for a legacy G-Risk
  parallel run are not yet confirmed (CLAUDE.md open question #6).
