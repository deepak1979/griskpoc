"""Orchestrates the GRisk Snowflake simulation pipeline from Airflow.

Per CLAUDE.md Step 11 ("Express the steps as an Airflow DAG (Astronomer-
compatible). Fail-fast on any assertion... Parallel-run reconciliation
check."). This DAG does NOT reimplement the pipeline's business logic — it
orchestrates the SAME, already-built and already-tested
pipeline_snowpark.run_pipeline() that the Streamlit wizard calls (copied
into include/grisk_engine/ — see airflow/README.md for why it's a copy,
not a symlink/shared package, in this PoC). The orchestration-level value
Airflow actually adds is layered around that call:

  make_run_id        - a fresh run_id per DAG run
  prepare_inputs      - generates small synthetic reference data (or reuses
                        an existing run's STAGING tables, if source_run_id
                        is passed in the DAG run's config — same idea as
                        the wizard's "re-run this configuration" button)
  validate_glob_gate  - a fail-fast gate BEFORE the expensive simulation
                        step, exactly as CLAUDE.md Step 4 specifies
  run_pipeline_task   - the real pipeline call. run_pipeline() wraps every
                        write in one Snowflake transaction (BEGIN at the
                        top, COMMIT only on full success — see
                        pipeline_snowpark.py's RunCancelled docstring), so
                        a failure here rolls back cleanly on its own; this
                        task's own failure handling just re-raises with
                        context, it doesn't need to clean up manually
  reconciliation_check - a lightweight post-run sanity gate (PoC-scoped
                        stand-in for the deck's full parallel-run check
                        against legacy G-Risk output)

Needs a Snowflake connection named snowflake_default (Admin → Connections
in the local Airflow UI, or declared in airflow_settings.yaml before
`astro dev start`) — see airflow/README.md for exact setup steps.

Trigger with config to reuse an existing run instead of generating
synthetic data, e.g.:
    {"source_run_id": "wizard-b7fe4f0c-5", "num_years": 2000}
"""
import sys
import uuid
from pathlib import Path

import pendulum
from airflow.exceptions import AirflowFailException
from airflow.providers.snowflake.hooks.snowflake import SnowflakeHook
from airflow.sdk import Param, dag, get_current_context, task

# include/grisk_engine holds a copy of ui/streamlit_app/engine/ +
# pipeline_snowpark.py; include/ itself holds a copy of src/synth/. Putting
# grisk_engine (not include) on sys.path is what makes pipeline_snowpark.py's
# own `from engine.xxx import ...` imports resolve — engine is a top-level
# package from that directory's point of view.
INCLUDE_DIR = Path(__file__).parent.parent / "include"
sys.path.insert(0, str(INCLUDE_DIR / "grisk_engine"))
sys.path.insert(0, str(INCLUDE_DIR))

SNOWFLAKE_CONN_ID = "snowflake_default"


@task
def make_run_id() -> str:
    return f"airflow-{uuid.uuid4().hex[:10]}"


@task
def prepare_inputs(run_id: str) -> dict:
    import pandas as pd

    context = get_current_context()
    p = context["params"]
    source_run_id = p.get("source_run_id")
    num_events, seed = int(p["num_events"]), int(p["seed"])

    hook = SnowflakeHook(snowflake_conn_id=SNOWFLAKE_CONN_ID)

    if source_run_id:
        conn = hook.get_conn()

        def _pull(table):
            df = pd.read_sql(
                f"SELECT * FROM GRISK_POC.STAGING.{table} WHERE RUN_ID = %(run_id)s",
                conn, params={"run_id": source_run_id},
            )
            df.columns = [c.lower() for c in df.columns]
            return df.drop(columns=["run_id", "loaded_at"], errors="ignore")

        exposure_df = _pull("ELT")
        loading_df = _pull("LOADING_FACTOR_MATRIX")
        glob_df = _pull("GLOB_FRACTIONS")
        treaty_df = _pull("TREATY_DEFINITIONS").rename(columns={"layer_limit": "limit"})
        conn.close()
        if not len(exposure_df):
            raise AirflowFailException(f"source_run_id '{source_run_id}' has no STAGING.ELT rows — check the run_id.")
        print(f"Reusing reference data from run {source_run_id}: "
              f"{len(exposure_df)} events, {len(treaty_df)} treaties.")
    else:
        from synth.elt import generate_elt
        from synth.glob_fractions import generate_glob_fractions
        from synth.loading_factors import generate_loading_factor_matrix
        from synth.treaties import generate_treaties

        perils, regions, bus = ["Wind", "Flood"], ["NA-East", "NA-West"], ["Commercial", "Personal"]
        exposure_df = generate_elt(seed=seed, num_events=num_events, perils=perils, regions=regions)
        loading_df = generate_loading_factor_matrix(seed=seed, business_units=bus, regions=regions, perils=perils)
        glob_df = generate_glob_fractions(seed=seed, perils=perils, regions=regions, business_units=bus)
        treaty_df = generate_treaties(seed=seed, num_treaties=5)
        print(f"Generated synthetic reference data: {len(exposure_df)} events, {len(treaty_df)} treaties.")

    return {
        "exposure": exposure_df.to_dict(orient="records"),
        "loading": loading_df.to_dict(orient="records"),
        "glob": glob_df.to_dict(orient="records"),
        "treaty": treaty_df.to_dict(orient="records"),
    }


@task
def validate_glob_gate(inputs: dict) -> dict:
    import pandas as pd
    from engine.glob.validator import validate_glob_fractions

    glob_df = pd.DataFrame(inputs["glob"])
    try:
        validate_glob_fractions(glob_df)
    except Exception as e:
        raise AirflowFailException(f"GLOB fraction validation failed — stopping before simulation: {e}")
    print("GLOB fractions valid (sum to 1.00 per peril/region).")
    return inputs


@task
def run_pipeline_task(run_id: str, inputs: dict) -> dict:
    import pandas as pd
    from pipeline_snowpark import run_pipeline
    from snowflake.snowpark import Session

    context = get_current_context()
    p = context["params"]
    num_years, seed = int(p["num_years"]), int(p["seed"])

    hook = SnowflakeHook(snowflake_conn_id=SNOWFLAKE_CONN_ID)
    conn = hook.get_conn()
    session = Session.builder.configs({"connection": conn}).create()
    try:
        exposure_df = pd.DataFrame(inputs["exposure"])
        loading_df = pd.DataFrame(inputs["loading"])
        glob_df = pd.DataFrame(inputs["glob"])
        treaty_df = pd.DataFrame(inputs["treaty"])
        params = {
            "treaty_currency": "USD", "as_of_date": "2026-01-01", "num_years": num_years,
            "seed": seed, "severity_distribution": "gamma", "apply_adjustment": False,
            "adj_multiplier": 1.0, "adj_reason_code": "airflow_dag", "adj_approver": "airflow",
        }
        return run_pipeline(session, run_id, exposure_df, loading_df, glob_df, treaty_df, params, log=print)
    except Exception as e:
        # run_pipeline() already issued ROLLBACK internally before re-raising
        # (one transaction for the whole run) — this is just adding context.
        raise AirflowFailException(f"Pipeline run {run_id} failed and was rolled back: {e}")
    finally:
        session.close()


@task
def reconciliation_check(run_id: str, summary: dict) -> None:
    hook = SnowflakeHook(snowflake_conn_id=SNOWFLAKE_CONN_ID)
    totals = hook.get_records(
        "SELECT ZONE, DATASET, ROW_COUNT FROM GRISK_POC.AUDIT.CONTROL_TOTALS WHERE RUN_ID = %(run_id)s",
        parameters={"run_id": run_id},
    )
    if not totals:
        raise AirflowFailException(f"No control totals recorded for run {run_id} — reconciliation failed.")
    for zone, dataset, row_count in totals:
        if row_count <= 0:
            raise AirflowFailException(f"{zone}.{dataset} has {row_count} rows for run {run_id}.")

    run_log_count = hook.get_first(
        "SELECT COUNT(*) FROM GRISK_POC.AUDIT.RUN_LOG WHERE RUN_ID = %(run_id)s",
        parameters={"run_id": run_id},
    )[0]
    if run_log_count != 1:
        raise AirflowFailException(f"Expected exactly one AUDIT.RUN_LOG row for run {run_id}, found {run_log_count}.")

    print(
        f"Reconciliation OK for run {run_id}: {summary.get('plt_rows')} PLT rows, "
        f"{summary.get('recovery_rows')} recovery rows, {summary.get('total_seconds')}s total."
    )


@dag(
    dag_id="grisk_simulation_pipeline",
    schedule=None,
    start_date=pendulum.datetime(2026, 1, 1, tz="UTC"),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 1, "retry_delay": pendulum.duration(minutes=2)},
    params={
        "source_run_id": Param(
            None, type=["null", "string"],
            description="Reuse an existing run_id's STAGING reference data instead of generating "
                        "synthetic data. Leave blank to generate synthetic data.",
        ),
        "num_events": Param(30, type="integer", description="Synthetic exposure events (ignored if source_run_id set)"),
        "num_years": Param(2000, type="integer", description="Simulated years — kept small for a fast local test"),
        "seed": Param(7, type="integer"),
    },
    tags=["grisk", "snowflake", "poc"],
    doc_md=__doc__,
)
def grisk_simulation_pipeline():
    run_id = make_run_id()
    inputs = prepare_inputs(run_id)
    validated_inputs = validate_glob_gate(inputs)
    summary = run_pipeline_task(run_id, validated_inputs)
    reconciliation_check(run_id, summary)


grisk_simulation_pipeline()
