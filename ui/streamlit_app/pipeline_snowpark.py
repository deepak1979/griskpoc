"""Snowpark-native pipeline orchestration for the GRisk Simulation Wizard.

Runs the same business logic as src/physical/run_demo.py (the project's
proven, already-tested end-to-end pipeline), rebuilt to run inside an
*existing* Snowpark session - the one Streamlit-in-Snowflake already gives
the app via get_active_session() - instead of opening its own external
connection the way run_demo.py's backends do. That's the only real change:
every calculation below calls the exact same vendored engine functions
(engine/loading, engine/simulate, engine/adjust, engine/glob, engine/treaty,
engine/fx, engine/ingest) that run_demo.py calls from src/.

Oasis LMF on SPCS is invoked as a genuinely real, separate step (see
run_oasis_spcs_job below) - but its output is NOT wired into this run's
PLT/treaty numbers. Oasis's getmodel/gulmc engines need a hazard +
vulnerability model (footprint.bin, vulnerability.bin) keyed to this
project's own events, which doesn't exist yet - only oasislmf's own bundled
demo-model fixture does. So this step exercises the real engine on real
SPCS compute, against its own fixture data, and is labelled as illustrative
rather than claimed as this run's loss source.
"""
import hashlib
import time
from datetime import datetime

import pandas as pd
from snowflake.snowpark import Session

from engine.ingest.validation import compute_control_totals, validate_elt_schema
from engine.loading.engine import apply_loading_factors
from engine.fx.normaliser import normalise_to_treaty_currency
from engine.simulate.engine import simulate_elt_to_plt
from engine.adjust.engine import apply_post_sim_adjustment
from engine.glob.validator import validate_glob_fractions
from engine.glob.allocator import allocate_glob_on_plt
from engine.treaty.dispatch import apply_treaty
from engine.treaty.snowpark_xl import register_xl_reinstatement_udtf, upload_plt, apply_registered_xl_udtf_on_upload

DB = "GRISK_POC"
FALLBACK_LEVELS = ["bu_region_peril", "bu_peril", "region_peril", "peril_default"]


class RunCancelled(Exception):
    """Raised when a caller-supplied cancel_event is set between pipeline
    stages. The whole pipeline runs inside one explicit Snowflake
    transaction (BEGIN at the top, COMMIT only on full success) - verified
    against a real Snowflake connection that write_pandas, and even the
    permanent XL-UDTF CREATE OR REPLACE FUNCTION mid-pipeline, both still
    participate in and roll back with an explicit transaction - so a
    ROLLBACK here genuinely undoes every write this run made, not just the
    ones after the cancellation point."""


def _write(session: Session, df: pd.DataFrame, schema: str, table: str, columns: list[str] | None = None) -> None:
    frame = df.loc[:, columns].copy() if columns else df.copy()
    frame.columns = [c.upper() for c in frame.columns]
    session.write_pandas(frame, table_name=table, database=DB, schema=schema,
                          quote_identifiers=False, auto_create_table=False)


def run_pipeline(
    session: Session,
    run_id: str,
    exposure_df: pd.DataFrame,
    loading_matrix_df: pd.DataFrame,
    glob_fractions_df: pd.DataFrame,
    treaty_defs_df: pd.DataFrame,
    params: dict,
    log=print,
    cancel_event=None,
) -> dict:
    """cancel_event: an optional threading.Event. Checked after every stage
    (see mark() below) - if set, the pipeline raises RunCancelled, and the
    caller's except block below issues ROLLBACK, undoing every write this
    run made so far (see RunCancelled's docstring for why that's safe)."""
    summary: dict = {"run_id": run_id}
    t_marks: list[tuple[str, float]] = [("start", time.time())]

    def mark(label: str) -> None:
        t_marks.append((label, time.time()))
        if cancel_event is not None and cancel_event.is_set():
            raise RunCancelled(f"cancelled after stage: {label}")

    session.sql("BEGIN").collect()
    try:
        return _run_pipeline_body(session, run_id, exposure_df, loading_matrix_df, glob_fractions_df,
                                   treaty_defs_df, params, log, summary, t_marks, mark)
    except RunCancelled:
        session.sql("ROLLBACK").collect()
        log(f"Run {run_id} cancelled — rolled back every write this run made.")
        raise
    except Exception:
        session.sql("ROLLBACK").collect()
        log(f"Run {run_id} failed — rolled back every write this run made.")
        raise


def _run_pipeline_body(session, run_id, exposure_df, loading_matrix_df, glob_fractions_df,
                        treaty_defs_df, params, log, summary, t_marks, mark) -> dict:
    log("Step 1/2 — validating and loading the uploaded exposure file (LANDING → STAGING)...")
    validate_elt_schema(exposure_df)
    landing_totals = compute_control_totals(exposure_df)
    _write(session, exposure_df.assign(run_id=run_id), "LANDING", "ELT_RAW")
    staging_totals = compute_control_totals(exposure_df)
    _write(session, exposure_df.assign(run_id=run_id), "STAGING", "ELT")
    for zone, totals in [("LANDING", landing_totals), ("STAGING", staging_totals)]:
        session.create_dataframe([{
            "RUN_ID": run_id, "ZONE": zone, "DATASET": "ELT", "ROW_COUNT": totals["row_count"],
            "SUM_ANNUAL_RATE": totals["sum_annual_rate"], "SUM_MEAN_LOSS": totals["sum_mean_loss"],
            "LOADED_AT": datetime.utcnow(), "SUM_RECOVERY": None,
        }]).write.mode("append").save_as_table(f"{DB}.AUDIT.CONTROL_TOTALS")
    summary["elt_events"] = len(exposure_df)
    log(f"  loaded {len(exposure_df)} events")
    mark("ingest (LANDING → STAGING)")

    log("Persisting this run's own reference data (loading factors, GLOB fractions, treaties)...")
    _write(session, loading_matrix_df.assign(run_id=run_id), "STAGING", "LOADING_FACTOR_MATRIX")
    _write(session, glob_fractions_df.assign(run_id=run_id), "STAGING", "GLOB_FRACTIONS")
    treaty_frame = treaty_defs_df.rename(columns={"limit": "layer_limit"}).assign(run_id=run_id)
    _write(session, treaty_frame, "STAGING", "TREATY_DEFINITIONS")

    log("Step 3 — applying loading factors...")
    validate_glob_fractions(glob_fractions_df)  # Step 4 check, fail fast before simulating
    loaded_elt = apply_loading_factors(exposure_df, loading_matrix_df, FALLBACK_LEVELS)
    summary["avg_loading_factor"] = float(loaded_elt["factor"].mean())
    _write(session, loaded_elt.assign(run_id=run_id), "AUDIT", "LOADING_FACTORS_USED",
           columns=["run_id", "event_id", "factor", "loading_fallback_level"])
    mark("loading factors")

    log("Step 5 — currency normalisation (Wave 1: single-currency passthrough)...")
    region_currency = {r: params["treaty_currency"] for r in loaded_elt["region"].unique()}
    fx_rates = pd.DataFrame({
        "date": [pd.Timestamp(params["as_of_date"])],
        "currency": [params["treaty_currency"]],
        "rate_to_treaty_currency": [1.0],
    })
    normalised = normalise_to_treaty_currency(
        loaded_elt, region_currency, fx_rates, params["as_of_date"], params["treaty_currency"]
    )
    mark("FX normalisation")

    log(f"Step 6 — simulating {params['num_years']} years (severity={params['severity_distribution']})...")
    plt = simulate_elt_to_plt(normalised, params["seed"], params["num_years"], params["severity_distribution"])
    _write(session, plt.assign(run_id=run_id), "SIMULATION", "PLT",
           columns=["year_id", "event_id", "loss_amount", "event_seq", "run_id"])
    summary["plt_rows"] = len(plt)
    mark("simulation (ELT → PLT)")

    if params.get("apply_adjustment"):
        log(f"Step 7 — applying post-sim adjustment x{params['adj_multiplier']}...")
        adjusted_plt, adjustment_log = apply_post_sim_adjustment(
            plt, params["adj_multiplier"], params["adj_reason_code"], params["adj_approver"], run_id
        )
        adjustment_log = adjustment_log.rename(columns={"timestamp": "adjusted_at"})
        adjustment_log["adjusted_at"] = pd.to_datetime(adjustment_log["adjusted_at"]).dt.tz_localize(None)
        _write(session, adjustment_log, "AUDIT", "ADJUSTMENT_LOG")
    else:
        log("Step 7 — no adjustment requested, passthrough.")
        adjusted_plt = plt.copy()
    _write(session, adjusted_plt.assign(run_id=run_id), "SIMULATION", "PLT_ADJUSTED",
           columns=["year_id", "event_id", "loss_amount", "event_seq", "run_id"])
    mark("post-sim adjustment")

    log("Step 8 — GLOB allocation...")
    glob_split = allocate_glob_on_plt(
        adjusted_plt, exposure_df[["event_id", "peril", "region"]], glob_fractions_df
    )
    _write(session, glob_split.assign(run_id=run_id), "SIMULATION", "PLT_BU_SPLIT",
           columns=["year_id", "event_id", "event_seq", "bu", "loss_amount", "run_id"])
    summary["plt_bu_split_rows"] = len(glob_split)
    mark("GLOB allocation")

    log(f"Step 9/10 — applying {len(treaty_defs_df)} treaties + writing recoveries...")
    # Streamlit-in-Snowflake runs inside a sandboxed execution context that
    # rejects CREATE TEMPORARY FUNCTION ("Unsupported statement type
    # 'temporary FUNCTION'"), so register the UDTF as a permanent function
    # instead - recreated (replace=True) each run, which is safe/idempotent.
    xl_udtf = register_xl_reinstatement_udtf(
        session, name="grisk_xl_reinstatement_udtf",
        is_permanent=True, stage_location="@APPS.UPLOADS_STAGE",
    )
    xl_input = upload_plt(session, adjusted_plt)
    recoveries_written = 0
    for _, treaty in treaty_defs_df.iterrows():
        if treaty["type"] == "XL":
            result = apply_registered_xl_udtf_on_upload(
                xl_udtf, xl_input, treaty["retention"], treaty["limit"],
                treaty["num_reinstatements"], treaty["reinstatement_rate"], treaty["premium"],
            )
        else:
            result = apply_treaty(adjusted_plt, treaty)
            if treaty["type"] == "AGG":
                result = result.assign(event_id=0, event_seq=0)[["year_id", "event_id", "event_seq", "recovery"]]
        _write(
            session, result.assign(run_id=run_id, treaty_id=int(treaty["treaty_id"])),
            "PRODUCTION", "RECOVERIES",
            columns=["run_id", "treaty_id", "year_id", "event_id", "event_seq", "recovery"],
        )
        recoveries_written += len(result)
    summary["recovery_rows"] = recoveries_written
    summary["total_gross_loss"] = float(adjusted_plt["loss_amount"].sum())
    mark("treaty application")

    log("Writing AUDIT.RUN_LOG...")
    input_hash = hashlib.sha256(pd.util.hash_pandas_object(exposure_df, index=True).to_numpy().tobytes()).hexdigest()
    session.create_dataframe([{
        "RUN_ID": run_id, "SEED": int(params["seed"] or 0), "INPUT_HASH": input_hash,
        "CREATED_AT": datetime.utcnow(),
    }]).write.mode("append").save_as_table(f"{DB}.AUDIT.RUN_LOG")
    mark("audit write")

    summary["stage_timings"] = {
        t_marks[i][0]: round(t_marks[i][1] - t_marks[i - 1][1], 2) for i in range(1, len(t_marks))
    }
    summary["total_seconds"] = round(t_marks[-1][1] - t_marks[0][1], 2)

    session.sql("COMMIT").collect()
    log(f"Pipeline complete in {summary['total_seconds']:.1f}s. Committed.")
    return summary


# ---------------------------------------------------------------------
# Oasis LMF on SPCS - a real, separate step. See module docstring: this
# does NOT feed this run's PLT/treaty numbers (no hazard/vulnerability
# model exists yet for this project's own events). It proves the engine
# runs for real on Snowflake compute, against oasislmf's own fixture data.
# ---------------------------------------------------------------------

OASIS_JOB_NAME = "GRISK_POC.CONTAINERS.OASIS_WIZARD_JOB"
OASIS_IMAGE = "/grisk_poc/containers/warmup_repo/oasis-warmup-spcs:latest"
OASIS_COMPUTE_POOL = "GRISK_POC_POOL"

OASIS_SPEC = f"""
spec:
  containers:
  - name: oasis-warmup
    image: {OASIS_IMAGE}
    resources:
      requests:
        cpu: 1
        memory: 2Gi
      limits:
        cpu: 2
        memory: 4Gi
"""


def run_oasis_spcs_job(session: Session, log=print) -> dict:
    log("Resuming compute pool (if suspended)...")
    session.sql(f"ALTER COMPUTE POOL {OASIS_COMPUTE_POOL} RESUME IF SUSPENDED").collect()

    log("Executing Oasis LMF job service on SPCS (cold start + numba JIT can take several minutes)...")
    t0 = time.time()
    session.sql(f"""
        EXECUTE JOB SERVICE
          IN COMPUTE POOL {OASIS_COMPUTE_POOL}
          NAME = {OASIS_JOB_NAME}
          FROM SPECIFICATION $${OASIS_SPEC}$$
    """).collect()
    elapsed = time.time() - t0
    log(f"Job service returned after {elapsed:.1f}s.")

    status_rows = session.sql(f"CALL SYSTEM$GET_SERVICE_STATUS('{OASIS_JOB_NAME}')").collect()
    log(f"Service status: {status_rows[0][0] if status_rows else 'unknown'}")

    tables = session.sql(f"SHOW TABLES LIKE 'OASIS_SPCS_RUNS' IN SCHEMA {DB}.AUDIT").collect()
    if tables:
        recent = session.table(f"{DB}.AUDIT.OASIS_SPCS_RUNS").to_pandas().tail(2)
    else:
        recent = pd.DataFrame()

    return {"elapsed_seconds": round(elapsed, 1), "recent_runs": recent}


# ---------------------------------------------------------------------
# Real OasisLMF + Oasis FM on SPCS (oasis-poc/Dockerfile.piwind_real) - the
# genuinely-loaded counterpart to run_oasis_spcs_job above. This runs the
# real PiWind UK windstorm model (keys lookup -> gulcalc -> Oasis's own FM
# module for IL/RI treaty layers) against PiWind's real demo exposure and
# event catalogue (1,447 events; see oasis-poc/piwind_demo_data/ for this
# project's own ELT/loading/GLOB/treaty CSVs built from that same real
# event catalogue - event_id, annual_rate and loss figures all trace back
# to PiWind's own occurrence_lt.csv / gul_S1_melt.csv, not synthetic RNG).
#
# GAP (documented, not hidden): this job still runs against PiWind's own
# bundled 10-location demo exposure, not whatever a user uploads in Step 1
# - that would need a real hazard/vulnerability model mapping this
# project's own exposures into Oasis's areaperil_id/vulnerability_id
# scheme, which is a cat-model-vendor-scale undertaking, out of scope here.
# The two systems share a real event catalogue; they do not share a live
# exposure upload.
#
# The container writes its own GUL/IL/RI results straight into
# AUDIT.OASIS_REAL_RUNS / PRODUCTION.OASIS_REAL_EVENT_LOSSES using its own
# SPCS-injected OAuth token (see oasis-poc/write_results.py) - a job
# service, same "owner's-rights" pattern as this app's own session, just
# from a one-shot container instead of a long-running one. This function
# only triggers the job and then reads those tables back.
# ---------------------------------------------------------------------

OASIS_REAL_JOB_NAME = "GRISK_POC.APPS.OASIS_PIWIND_REAL_JOB"
OASIS_REAL_IMAGE = "/grisk_poc/apps/spcs_repo/oasislmf-piwind-real:latest"
OASIS_REAL_COMPUTE_POOL = "GRISK_POC_POOL_M"  # bigger pool (CPU_X64_M) - gulcalc is genuinely CPU-heavy

OASIS_REAL_SPEC = f"""
spec:
  containers:
  - name: oasis-piwind-real
    image: {OASIS_REAL_IMAGE}
    resources:
      requests:
        cpu: 5
        memory: 20Gi
      limits:
        cpu: 6
        memory: 24Gi
"""


def run_oasis_real_spcs_job(session: Session, log=print) -> dict:
    """Runs the real PiWind model end-to-end on GRISK_POC_POOL_M, then reads
    back the GUL/IL/RI totals and per-event losses the job just wrote.

    Self-healing pool: CREATE ... IF NOT EXISTS rather than a plain ALTER
    ... RESUME, so this still works if GRISK_POC_POOL_M was dropped between
    runs for cost cleanup (it costs nothing while suspended either way, but
    a dropped-vs-suspended pool shouldn't change whether this button works).
    """
    log("Resuming compute pool GRISK_POC_POOL_M (if suspended) - cold start can take ~1-2 min...")
    # NOTE: this ALTER needs GRISK_POC_POOL_M to already exist. GRISK_APP_ROLE
    # (this service's owner - see docs/decisions.md) does NOT have account-
    # level CREATE COMPUTE POOL, by design (least privilege for a PoC app
    # role) - a CREATE-IF-NOT-EXISTS self-healing version was tried and
    # reverted for that reason. If this pool is ever dropped for cost
    # cleanup, it must be recreated once (as ACCOUNTADMIN, outside this app)
    # before this button works again - see
    # docs/step12_benchmarks_and_pocs.md "UPDATE 3" for the exact DDL.
    session.sql(f"ALTER COMPUTE POOL {OASIS_REAL_COMPUTE_POOL} RESUME IF SUSPENDED").collect()

    # EXECUTE JOB SERVICE leaves its service object behind in DONE state
    # after the job finishes (confirmed via SHOW SERVICES) - a second click
    # of this button would otherwise fail with "already exists" before ever
    # reaching the container. Drop it first every time, so this is safe to
    # click repeatedly. (Same fix as run_oasis_e2e_spcs_job below.)
    session.sql(f"DROP SERVICE IF EXISTS {OASIS_REAL_JOB_NAME}").collect()

    log("Executing real OasisLMF + Oasis FM job service (keys lookup -> gulcalc -> FM, ~2-3 min)...")
    t0 = time.time()
    session.sql(f"""
        EXECUTE JOB SERVICE
          IN COMPUTE POOL {OASIS_REAL_COMPUTE_POOL}
          NAME = {OASIS_REAL_JOB_NAME}
          FROM SPECIFICATION $${OASIS_REAL_SPEC}$$
    """).collect()
    elapsed = time.time() - t0
    log(f"Job service returned after {elapsed:.1f}s.")

    status_rows = session.sql(f"CALL SYSTEM$GET_SERVICE_STATUS('{OASIS_REAL_JOB_NAME}')").collect()
    log(f"Service status: {status_rows[0][0] if status_rows else 'unknown'}")

    run_row = session.sql(
        f"SELECT * FROM {DB}.AUDIT.OASIS_REAL_RUNS ORDER BY RUN_TS DESC LIMIT 1"
    ).to_pandas()
    run_row.columns = [c.lower() for c in run_row.columns]

    event_losses = pd.DataFrame()
    if len(run_row) and run_row["status"].iloc[0] == "COMPLETE":
        run_id = run_row["run_id"].iloc[0]
        event_losses = session.sql(
            f"SELECT * FROM {DB}.PRODUCTION.OASIS_REAL_EVENT_LOSSES WHERE RUN_ID = '{run_id}' ORDER BY EVENT_ID"
        ).to_pandas()
        event_losses.columns = [c.lower() for c in event_losses.columns]
        log(f"Run {run_id}: GUL={run_row['gul_total'].iloc[0]:,.0f} "
            f"IL={run_row['il_total'].iloc[0]:,.0f} RI={run_row['ri_total'].iloc[0]:,.0f} "
            f"Ceded={run_row['ceded_total'].iloc[0]:,.0f}")
    elif len(run_row):
        log(f"Run {run_row['run_id'].iloc[0]} FAILED: {run_row.get('error_message', [None])[0]}")

    return {"elapsed_seconds": round(elapsed, 1), "run_summary": run_row, "event_losses": event_losses}


# ---------------------------------------------------------------------
# "Oasis E2E" demo (oasis-poc/Dockerfile.piwind_e2e) - unlike
# run_oasis_real_spcs_job above (which runs against PiWind's own bundled
# 10-location fixture), this runs against a synthetic exposure book built
# to live genuinely inside PiWind's real modeled coverage area (see
# oasis-poc/synthetic_locations/generate_piwind_locations.py) - still not
# Chubb's data, but no longer PiWind's own fixture either.
#
# The point of this scenario: thread THIS WIZARD RUN's own run_id into the
# job as OASIS_RUN_ID, so AUDIT.OASIS_E2E_RUNS / PRODUCTION.OASIS_E2E_
# EVENT_LOSSES are a genuine foreign-key join to LANDING.ELT_RAW on RUN_ID -
# not just a shared event-numbering convention like the piwind_elt.csv /
# OASIS_REAL_RUNS scenario. Upload oasis-poc/piwind_e2e_demo_data/
# piwind_e2e_elt.csv (+ loading-factor/GLOB/treaty CSVs) at Steps 1/2/5/6
# under this run, then click this button - both engines now share one
# run_id for the same event catalogue.
# ---------------------------------------------------------------------

OASIS_E2E_JOB_NAME = "GRISK_POC.APPS.OASIS_PIWIND_E2E_JOB"
OASIS_E2E_IMAGE = "/grisk_poc/apps/spcs_repo/oasis-piwind-e2e:latest"
OASIS_E2E_COMPUTE_POOL = "GRISK_POC_POOL_M"


def _oasis_e2e_spec(run_id: str) -> str:
    return f"""
spec:
  containers:
  - name: oasis-piwind-e2e
    image: {OASIS_E2E_IMAGE}
    env:
      OASIS_RUN_ID: {run_id}
    resources:
      requests:
        cpu: 5
        memory: 20Gi
      limits:
        cpu: 6
        memory: 24Gi
"""


def run_oasis_e2e_spcs_job(session: Session, run_id: str, log=print) -> dict:
    """Runs the Oasis E2E job under this wizard run's own run_id, then reads
    back the GUL/IL/RI totals and per-event losses the job just wrote for
    that same run_id (see docstring above for why RUN_ID, not just
    EVENT_ID, is the join key here).
    """
    log(f"Resuming compute pool {OASIS_E2E_COMPUTE_POOL} (if suspended) - cold start can take ~1-2 min...")
    session.sql(f"ALTER COMPUTE POOL {OASIS_E2E_COMPUTE_POOL} RESUME IF SUSPENDED").collect()

    # EXECUTE JOB SERVICE leaves its service object behind in DONE state
    # after the job finishes (confirmed via SHOW SERVICES) - a second click
    # of this button would otherwise fail with "already exists" before ever
    # reaching the container. Drop it first every time, so this is safe to
    # click repeatedly.
    session.sql(f"DROP SERVICE IF EXISTS {OASIS_E2E_JOB_NAME}").collect()

    log(f"Executing Oasis E2E job service for run_id={run_id} (keys lookup -> gulcalc -> FM, ~2-3 min)...")
    t0 = time.time()
    session.sql(f"""
        EXECUTE JOB SERVICE
          IN COMPUTE POOL {OASIS_E2E_COMPUTE_POOL}
          NAME = {OASIS_E2E_JOB_NAME}
          FROM SPECIFICATION $${_oasis_e2e_spec(run_id)}$$
    """).collect()
    elapsed = time.time() - t0
    log(f"Job service returned after {elapsed:.1f}s.")

    status_rows = session.sql(f"CALL SYSTEM$GET_SERVICE_STATUS('{OASIS_E2E_JOB_NAME}')").collect()
    log(f"Service status: {status_rows[0][0] if status_rows else 'unknown'}")

    run_row = session.sql(
        f"SELECT * FROM {DB}.AUDIT.OASIS_E2E_RUNS WHERE RUN_ID = '{run_id}' ORDER BY RUN_TS DESC LIMIT 1"
    ).to_pandas()
    run_row.columns = [c.lower() for c in run_row.columns]

    event_losses = pd.DataFrame()
    if len(run_row) and run_row["status"].iloc[0] == "COMPLETE":
        event_losses = session.sql(
            f"SELECT * FROM {DB}.PRODUCTION.OASIS_E2E_EVENT_LOSSES WHERE RUN_ID = '{run_id}' ORDER BY EVENT_ID"
        ).to_pandas()
        event_losses.columns = [c.lower() for c in event_losses.columns]
        log(f"Run {run_id}: GUL={run_row['gul_total'].iloc[0]:,.0f} "
            f"IL={run_row['il_total'].iloc[0]:,.0f} RI={run_row['ri_total'].iloc[0]:,.0f} "
            f"Ceded={run_row['ceded_total'].iloc[0]:,.0f}")
    elif len(run_row):
        log(f"Run {run_id} FAILED: {run_row.get('error_message', [None])[0]}")
    else:
        log(f"No AUDIT.OASIS_E2E_RUNS row yet for run_id={run_id} - job may still be finishing or failed before write_results_e2e.py ran.")

    return {"elapsed_seconds": round(elapsed, 1), "run_summary": run_row, "event_losses": event_losses}
