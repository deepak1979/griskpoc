GRisk Orchestration PoC (Astro / Airflow)
==========================================

Local Airflow, via Astronomer's free `astro` CLI, orchestrating the same
`pipeline_snowpark.run_pipeline()` the Streamlit wizard calls — this is the
CLAUDE.md Step 11 "express the steps as an Airflow DAG" proof of concept,
runnable entirely on your own laptop against the real GRISK_POC Snowflake
database. See [`dags/grisk_pipeline_dag.py`](dags/grisk_pipeline_dag.py)
for the task-by-task design rationale.

What's here, beyond the standard `astro dev init` scaffold
------------------------------------------------------------

- `dags/grisk_pipeline_dag.py` — the DAG: `make_run_id -> prepare_inputs ->
  validate_glob_gate -> run_pipeline_task -> reconciliation_check`.
- `include/grisk_engine/` — a **copy** of `ui/streamlit_app/engine/` and
  `pipeline_snowpark.py`. A copy, not a symlink or shared package, because
  Docker's build context for this image is this `airflow/` folder alone —
  keep this in sync by re-copying after a real pipeline change:
  ```
  rm -rf include/grisk_engine/engine && cp -r ../ui/streamlit_app/engine include/grisk_engine/
  cp ../ui/streamlit_app/pipeline_snowpark.py include/grisk_engine/
  ```
- `include/synth/` — a copy of `src/synth/` (the exposure/loading-factor/
  GLOB/treaty generators), same copy-not-symlink reasoning. Re-sync with
  `cp ../src/synth/*.py include/synth/` after a real change there.
- `requirements.txt` — adds `apache-airflow-providers-snowflake` and
  `snowflake-snowpark-python` to the stock Astro Runtime image.
- `airflow_settings.yaml` — pre-declares a `snowflake_default` connection
  (account/warehouse/database already filled in, since those aren't
  secrets) — **you still need to fill in your own `conn_login` /
  `conn_password`** before `astro dev start` (never commit real values
  here; the file is already `.gitignore`d).

Running it
----------

1. **Docker Desktop must be running** (the Astro CLI uses it to run
   Postgres + the Airflow scheduler/webserver/dag-processor locally).
2. Fill in `airflow_settings.yaml`'s `conn_login` / `conn_password` with
   your own Snowflake credentials (or switch to key-pair auth by adding
   `private_key_file` / `private_key_file_pwd` under `conn_extra` instead
   of a password — same fields Snowpark's connector itself accepts).
3. From this `airflow/` directory:
   ```
   astro dev start
   ```
   First run pulls the Astro Runtime image and installs the two extra
   providers — can take a few minutes. Subsequent starts are fast.
4. Open http://localhost:8080 (user/pass: `admin` / `admin`), find
   **grisk_simulation_pipeline**, and trigger it. Default config generates
   30 synthetic events over 2000 simulated years — small on purpose, for a
   fast local test, not the 100K-year benchmark.
5. To re-run an **existing** run's reference data instead of generating
   new synthetic data (the "re-upload only what changed" idea, orchestration-side):
   trigger with config
   ```json
   {"source_run_id": "wizard-b7fe4f0c-5", "num_years": 2000}
   ```
6. `astro dev stop` when done (`astro dev kill` to also remove the
   containers/volumes).

Every completed run shows up in the Streamlit app's own Reporting
Dashboard too (pick `airflow-xxxxxxxxxx` from the run selector) — same
`AUDIT.RUN_LOG`/`AUDIT.CONTROL_TOTALS`/etc. tables either way.

Original `astro dev init` scaffold notes
=========================================

Your Astro project contains the following files and folders:

- dags: This folder contains the Python files for your Airflow Dags.
- Dockerfile: This file contains a versioned Astro Runtime Docker image that provides a differentiated Airflow experience. If you want to execute other commands or overrides at runtime, specify them here.
- include: This folder contains any additional files that you want to include as part of your project.
- packages.txt: Install OS-level packages needed for your project by adding them to this file.
- requirements.txt: Install Python packages needed for your project by adding them to this file.
- plugins: Add custom or community plugins for your project to this file. It is empty by default.
- airflow_settings.yaml: Use this local-only file to specify Airflow Connections, Variables, and Pools instead of entering them in the Airflow UI as you develop Dags in this project.

Deploy Your Project Locally
===========================

Start Airflow on your local machine by running 'astro dev start'.

This command will spin up five Docker containers on your machine, each for a different Airflow component:

- Postgres: Airflow's Metadata Database
- Scheduler: The Airflow component responsible for monitoring and triggering tasks
- Dag Processor: The Airflow component responsible for parsing Dags
- API Server: The Airflow component responsible for serving the Airflow UI and API
- Triggerer: The Airflow component responsible for triggering deferred tasks

When all five containers are ready the command will open the browser to the Airflow UI at http://localhost:8080/. You should also be able to access your Postgres Database at 'localhost:5432/postgres' with username 'postgres' and password 'postgres'.

Note: If you already have either of the above ports allocated, you can either [stop your existing Docker containers or change the port](https://www.astronomer.io/docs/astro/cli/troubleshoot-locally#ports-are-not-available-for-my-local-airflow-webserver).

Deploy Your Project to Astronomer
=================================

If you have an Astronomer account, pushing code to a Deployment on Astronomer is simple. For deploying instructions, refer to Astronomer documentation: https://www.astronomer.io/docs/astro/deploy-code/

Contact
=======

The Astronomer CLI is maintained with love by the Astronomer team. To report a bug or suggest a change, reach out to our support.
