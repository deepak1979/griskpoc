"""Astronomer-compatible Airflow DAG for the Chubb G-Risk -> Snowflake
prototype (build guide Step 11).

Expresses the pipeline (src/orchestrate/pipeline.py's STAGES - Steps 1-10
of the guide) as one Airflow task per step, chained in order, plus a final
parallel-run reconciliation task (Step 11's second deliverable, see
src/orchestrate/parallel_run.py). "Fail-fast on any assertion" comes for
free from Airflow's own default task behaviour: a task that raises (a
GlobValidationError, IngestValidationError, MissingFxRateError, etc. from
the stage it wraps) fails the DAG run, and no downstream task runs.

POC NOTE on state hand-off: each task loads/saves the shared pipeline `ctx`
dict as a local pickle file keyed by run_id, rather than passing it through
Airflow's XCom (which JSON-serialises by default and is not meant to carry
DataFrames) or through the real Snowflake zone tables. A production
Astronomer deployment would read/write LANDING/STAGING/SIMULATION/
PRODUCTION directly between tasks instead - exactly the zones already
built in Steps 2, 5 and 10 - so this file is a structural/demo stand-in for
that, not the final inter-task I/O design.
"""
import pickle
import uuid
from pathlib import Path

from airflow.sdk import dag, task

from src.orchestrate.pipeline import STAGES, PipelineConfig, PipelineStageError
from src.orchestrate.parallel_run import generate_synthetic_legacy_grisk_output, reconcile_or_fail

_WORKDIR = Path(__file__).parent / ".dag_state"
_WORKDIR.mkdir(parents=True, exist_ok=True)

DEFAULT_CONFIG = dict(
    seed=42,
    num_events=500,
    num_years=100,
    perils=["Wind", "Flood", "Quake"],
    regions=["NA_East", "NA_West", "NA_Gulf"],
    business_units=["Property", "Casualty", "Marine"],
    fallback_levels=["bu_region_peril", "bu_peril", "region_peril", "peril_default"],
    region_currency={"NA_East": "USD", "NA_West": "USD", "NA_Gulf": "USD"},
    treaty_currency="USD",
    as_of_date="2026-01-01",
    currencies=["USD"],
    treaty={
        "treaty_id": 1, "type": "XL", "retention": 20_000_000.0, "limit": 50_000_000.0,
        "num_reinstatements": 1, "reinstatement_rate": 1.0, "premium": 1_000_000.0,
    },
)


def _ctx_path(run_id: str) -> Path:
    return _WORKDIR / f"{run_id}.pkl"


def _load_ctx(run_id: str) -> dict:
    path = _ctx_path(run_id)
    return pickle.loads(path.read_bytes()) if path.exists() else {}


def _save_ctx(run_id: str, ctx: dict) -> None:
    _ctx_path(run_id).write_bytes(pickle.dumps(ctx))


@dag(schedule=None, catchup=False, tags=["chubb", "grisk", "poc"])
def grisk_pipeline():

    @task
    def start_run() -> str:
        return f"airflow-{uuid.uuid4().hex[:8]}"

    def _make_stage_task(stage_name: str, stage_fn):
        @task(task_id=stage_name)
        def _run(run_id: str) -> str:
            cfg = PipelineConfig(run_id=run_id, **DEFAULT_CONFIG)
            ctx = _load_ctx(run_id)
            try:
                ctx.update(stage_fn(ctx, cfg))
            except Exception as exc:
                raise PipelineStageError(stage_name, exc) from exc
            _save_ctx(run_id, ctx)
            return "ok"
        return _run

    @task
    def parallel_run_check(run_id: str, _upstream_ok: str) -> str:
        ctx = _load_ctx(run_id)
        legacy = generate_synthetic_legacy_grisk_output(ctx["recoveries"], seed=1, noise_scale=0.0)
        reconcile_or_fail(legacy, ctx["recoveries"], tolerance=0.01)
        return "reconciled"

    run_id = start_run()
    previous_task = None
    for stage_name, stage_fn in STAGES:
        stage_task = _make_stage_task(stage_name, stage_fn)(run_id)
        if previous_task is not None:
            previous_task >> stage_task
        previous_task = stage_task

    parallel_run_check(run_id, previous_task)


grisk_pipeline()
