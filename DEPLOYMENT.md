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
- Optionally, the same wizard deployed instead as a **container service on
  Snowpark Container Services (SPCS)**, running as one shared service
  identity rather than the viewer's own login.
- Optionally, a separate local read-only dashboard (Angular + FastAPI), a
  local Airflow/Astronomer orchestration proof-of-concept, and the real
  Oasis LMF engine running on SPCS against PiWind's own hazard data.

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
ui/streamlit_spcs/           Same wizard, deployed as an SPCS container service instead (service-identity model — see its own README.md)
ui/backend/, ui/frontend/    Optional local read-only dashboard (FastAPI + Angular)
oasis-poc/                   Oasis LMF on SPCS: an illustrative warmup fixture AND a real engine run against PiWind's own hazard data (see "Oasis on SPCS" section — has real limitations, read it)
dags/grisk_pipeline_dag.py   Reference Airflow DAG structure (Step 11) — illustrative, not deployed anywhere by default
airflow/                     A real, runnable Astronomer/Airflow project orchestrating the same pipeline locally (Step 11 proof of concept — see airflow/README.md)
sql/ddl_oasis_real_results.sql, sql/ddl_oasis_e2e_results.sql   Tables the real-Oasis-engine job writes to (not in 00_bootstrap — run only if you exercise that path)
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

## 3. Optional: deploy the SPCS variant (service-identity model)

`ui/streamlit_spcs/` is the exact same wizard — `app.py`/`pipeline_snowpark.py`/
`engine/` are the same business logic as `ui/streamlit_app/`, only the first ~20
lines of `app.py` differ (how it gets a Snowpark session) — running as a **Docker
container on an SPCS compute pool** instead of Streamlit-in-Snowflake's managed
runtime. The point: every query this version runs executes as **one shared
service role** (`GRISK_APP_ROLE`), not the viewer's own login — compare to
`ui/streamlit_app/`, where every tester needs direct grants on `GRISK_POC`. Full
rationale and open questions are in
[`ui/streamlit_spcs/README.md`](ui/streamlit_spcs/README.md) — read it before
running this on a real account. This has already been run end-to-end once on
this PoC's own account (service `GRISK_WIZARD_SPCS`, confirmed `READY`); the
commands below are exactly what to re-run on a fresh one.

```sql
-- as ACCOUNTADMIN or an equivalent role with rights to grant on GRISK_POC
USE ROLE ACCOUNTADMIN;
CREATE ROLE IF NOT EXISTS GRISK_APP_ROLE;
GRANT USAGE ON WAREHOUSE COMPUTE_WH TO ROLE GRISK_APP_ROLE;
GRANT USAGE ON DATABASE GRISK_POC TO ROLE GRISK_APP_ROLE;
GRANT USAGE ON ALL SCHEMAS IN DATABASE GRISK_POC TO ROLE GRISK_APP_ROLE;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA GRISK_POC.LANDING TO ROLE GRISK_APP_ROLE;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA GRISK_POC.STAGING TO ROLE GRISK_APP_ROLE;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA GRISK_POC.SIMULATION TO ROLE GRISK_APP_ROLE;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA GRISK_POC.PRODUCTION TO ROLE GRISK_APP_ROLE;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA GRISK_POC.AUDIT TO ROLE GRISK_APP_ROLE;
GRANT CREATE FUNCTION ON SCHEMA GRISK_POC.APPS TO ROLE GRISK_APP_ROLE;   -- the XL-treaty UDTF registers here
GRANT CREATE SERVICE ON SCHEMA GRISK_POC.APPS TO ROLE GRISK_APP_ROLE;
GRANT CREATE IMAGE REPOSITORY ON SCHEMA GRISK_POC.APPS TO ROLE GRISK_APP_ROLE;
GRANT READ, WRITE ON STAGE GRISK_POC.APPS.UPLOADS_STAGE TO ROLE GRISK_APP_ROLE;
GRANT ROLE GRISK_APP_ROLE TO ROLE <your own admin role, so you can inspect/drop things>;

CREATE COMPUTE POOL IF NOT EXISTS GRISK_POC_POOL
  MIN_NODES = 1 MAX_NODES = 1 INSTANCE_FAMILY = CPU_X64_XS
  AUTO_SUSPEND_SECS = 60 AUTO_RESUME = TRUE;
GRANT USAGE ON COMPUTE POOL GRISK_POC_POOL TO ROLE GRISK_APP_ROLE;

USE ROLE GRISK_APP_ROLE;
CREATE IMAGE REPOSITORY IF NOT EXISTS GRISK_POC.APPS.SPCS_REPO;
SHOW IMAGE REPOSITORIES IN SCHEMA GRISK_POC.APPS;  -- note repository_url
```

```powershell
cd ui/streamlit_spcs
docker build -t grisk-wizard-spcs:latest .
snow spcs image-registry login -c chubb_grisk
docker tag grisk-wizard-spcs:latest <repository_url>/grisk-wizard-spcs:latest
docker push <repository_url>/grisk-wizard-spcs:latest
```

Update `service_spec.yaml`'s `image:` line with your real `<repository_url>`
(lowercase, as Snowflake reports it), then:

```sql
USE ROLE GRISK_APP_ROLE;
ALTER COMPUTE POOL GRISK_POC_POOL RESUME IF SUSPENDED;

CREATE SERVICE GRISK_POC.APPS.GRISK_WIZARD_SPCS
  IN COMPUTE POOL GRISK_POC_POOL
  FROM SPECIFICATION_FILE = 'service_spec.yaml';

CALL SYSTEM$GET_SERVICE_STATUS('GRISK_POC.APPS.GRISK_WIZARD_SPCS');
SHOW ENDPOINTS IN SERVICE GRISK_POC.APPS.GRISK_WIZARD_SPCS;  -- gives you the ingress_url to open
```

To push a code change after that: rebuild and re-push the image, then run
`ui/streamlit_spcs/refresh_service_spec.sql` (or
`ALTER SERVICE ... FROM SPECIFICATION_FILE = 'service_spec.yaml'` directly) and
poll `SYSTEM$GET_SERVICE_STATUS` until it reports `READY` again.

## 4. Generate test data and run it through the wizard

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

## 5. Optional: the local read-only dashboard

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

## 6. Optional: local Airflow/Astronomer orchestration (Step 11)

`airflow/` is a full Astronomer (`astro` CLI) project orchestrating the same
`pipeline_snowpark.run_pipeline()` the wizard calls, as a real Airflow DAG
(`make_run_id -> prepare_inputs -> validate_glob_gate -> run_pipeline_task ->
reconciliation_check`) — the CLAUDE.md Step 11 proof of concept, runnable
entirely on your own machine against the real `GRISK_POC` database. Needs
Docker Desktop and the free `astro` CLI
(`winget install -e --id Astronomer.Astro` or see astronomer.io). Full
instructions, including how to re-sync `airflow/include/` after a pipeline
change in `src/` or `ui/streamlit_app/`, are in
[`airflow/README.md`](airflow/README.md).

```powershell
cd airflow
# fill in airflow_settings.yaml's conn_login / conn_password first (your own Snowflake creds)
astro dev start
# open http://localhost:8080 (admin/admin), trigger grisk_simulation_pipeline
astro dev stop   # astro dev kill to also remove the containers/volumes
```

## 7. Optional: Oasis LMF on Snowpark Container Services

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

### Real Oasis LMF engine on SPCS (PiWind's own hazard data, wired into the wizard)

Beyond the illustrative warmup fixture above, `oasis-poc/Dockerfile.piwind_real`
runs the **actual** `oasislmf` engine (`gulcalc` + Oasis's own FM treaty module)
against PiWind's real bundled 10-location demo exposure and 1,447-event hazard
catalogue — confirmed working end-to-end (keys lookup, `gulcalc`, and both IL/RI
treaty-layer FM structures), with real GUL/IL/RI/Ceded totals. Full narrative,
including an earlier Windows-only stall and a later resource-contention stall
(both diagnosed and resolved), is in `docs/step12_benchmarks_and_pocs.md`
("UPDATE 2" and "UPDATE 3").

This needs a **dedicated, bigger** compute pool than the warmup step's
`GRISK_POC_POOL` — a 1,447-event `gulcalc` run under-provisions on `CPU_X64_XS`:

```sql
USE ROLE ACCOUNTADMIN;  -- GRISK_APP_ROLE deliberately has no account-level CREATE COMPUTE POOL
CREATE COMPUTE POOL IF NOT EXISTS GRISK_POC_POOL_M
  INSTANCE_FAMILY = CPU_X64_M MIN_NODES = 1 MAX_NODES = 1
  AUTO_SUSPEND_SECS = 120 AUTO_RESUME = TRUE
  COMMENT = 'Dedicated bigger pool for the real PiWind gulcalc + FM job';
GRANT USAGE, OPERATE, MONITOR ON COMPUTE POOL GRISK_POC_POOL_M TO ROLE GRISK_APP_ROLE;
```

Then, as `GRISK_APP_ROLE`: run `sql/ddl_oasis_real_results.sql` (and, for the
"Oasis E2E" scenario below, `sql/ddl_oasis_e2e_results.sql`) to create the
tables the job writes to; build/tag/push `oasis-poc/Dockerfile.piwind_real` the
same way as the SPCS wizard image in section 3 above; then use the wizard's own
"Run real Oasis LMF + FM" button on Step 8 (calls `run_oasis_real_spcs_job()` in
`pipeline_snowpark.py`), or run `oasis-poc/write_results.py` directly for a
one-off job.

**Known limitation**: because `GRISK_APP_ROLE` has no account-level `CREATE
COMPUTE POOL`, if `GRISK_POC_POOL_M` is ever dropped it must be recreated with
the SQL above (by a role that has that privilege) before this button works
again.

Two demo exposure scenarios ship with the repo, both derived from PiWind's
**own** real event catalogue/hazard grid — not Chubb's data (see
`docs/decisions.md`'s "PiWind-grounded demo scenario" section for every
assumption made building them):

- `oasis-poc/piwind_demo_data/` — an ELT/loading-factor/GLOB/treaty CSV set
  for *this project's own* pipeline (upload at the wizard's normal steps,
  same as the synthetic data in `uploads/`).
- `oasis-poc/piwind_e2e_demo_data/` + `oasis-poc/synthetic_locations/` — a
  synthetic 25-location exposure book placed genuinely inside PiWind's
  modeled coverage area, run through this project's pipeline **and**
  Oasis's real engine under one shared `run_id`
  (`oasis-poc/write_results_e2e.py` → `AUDIT.OASIS_E2E_RUNS`).

Either scenario only works because its exposure was deliberately placed
inside PiWind's tiny modeled footprint — this is still **not** a route to
simulating Chubb's own arbitrary uploaded exposure without a real
hazard+vulnerability model (cat-model-vendor-scale work, out of scope here).

## 8. Tearing it down

```sql
DROP SERVICE IF EXISTS GRISK_POC.APPS.GRISK_WIZARD_SPCS;      -- if the SPCS wizard (section 3) was deployed
DROP COMPUTE POOL IF EXISTS GRISK_POC_POOL;                    -- shared by the Oasis warmup step and the SPCS wizard
DROP COMPUTE POOL IF EXISTS GRISK_POC_POOL_M;                  -- if the real Oasis engine path was run
DROP ROLE IF EXISTS GRISK_APP_ROLE;
DROP DATABASE IF EXISTS GRISK_POC;                             -- drops every schema/table/image repo in one statement
```

```powershell
cd airflow && astro dev kill   # if the Airflow PoC (section 6) was ever started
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
- There is no "Airflow inside Snowpark" product. Day-to-day orchestration is
  Snowflake-native (a Python function running inside the Streamlit app's own
  Snowpark session); `airflow/` (section 6) is a real, locally-runnable
  Astronomer/Airflow project that calls the same pipeline from outside
  Snowflake, proving the Step 11 orchestration pattern — it is a proof of
  concept, not deployed to a managed Astronomer environment or triggered on
  a schedule anywhere.
- Reconciliation tolerance and sign-off criteria for a legacy G-Risk
  parallel run are not yet confirmed (CLAUDE.md open question #6).
