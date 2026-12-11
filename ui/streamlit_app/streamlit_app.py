"""
GRisk Simulation Wizard - Streamlit-in-Snowflake front end.

An 8-step guided wizard that collects every parameter needed to run the
full chain (exposure upload -> loading factors -> simulation -> post-sim
adjust -> GLOB allocation -> treaty -> reporting) and now genuinely
triggers it: Steps 1/2/5/6 accept real Excel uploads (or, as a fallback,
an existing run's reference data), and Step 8's "Submit Run" calls
pipeline_snowpark.run_pipeline() in-process, using this app's own
Snowpark session, writing every stage's output into the real
LANDING/STAGING/SIMULATION/PRODUCTION/AUDIT tables.

Oasis LMF on SPCS can also be triggered from Step 8 as a separate,
clearly-labelled action - see pipeline_snowpark.py's module docstring for
why it is not wired into this run's own PLT/treaty numbers.
"""

import io
import os
import sys
import uuid
from datetime import date, datetime

import pandas as pd
import streamlit as st
from snowflake.snowpark.context import get_active_session
from snowflake.snowpark.functions import col

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pipeline_snowpark import run_pipeline, run_oasis_spcs_job  # noqa: E402

st.set_page_config(page_title="GRisk Simulation Wizard", layout="wide")

session = get_active_session()

STEPS = [
    "Upload & Run Info",
    "Loading Factors",
    "Simulation",
    "Post-Sim Adjustment",
    "GLOB Allocation",
    "Treaty Selection",
    "Reporting Outputs",
    "Review & Run",
]

REPORT_OUTPUT_OPTIONS = [
    "AAL", "OEP Curve", "AEP Curve", "TVaR by BU", "TVaR by Treaty", "Gross vs Ceded vs Net",
]
RETURN_PERIOD_OPTIONS = ["1-in-10", "1-in-50", "1-in-100", "1-in-250", "1-in-500"]

ELT_COLUMNS = ["event_id", "annual_rate", "mean_loss", "std_indep", "std_corr", "max_exposure", "peril", "region"]
LOADING_COLUMNS = ["bu", "region", "peril", "factor"]
GLOB_COLUMNS = ["peril", "region", "bu", "fraction"]
TREATY_COLUMNS = ["treaty_id", "type", "currency", "premium", "share", "per_occ_cap", "retention", "limit",
                   "num_reinstatements", "reinstatement_rate", "annual_retention", "annual_limit"]

DEFAULTS = {
    "step": 1,
    "run_name": "",
    "as_of_date": date.today(),
    "treaty_currency": "USD",
    "exposure_file_name": None,
    "exposure_staged_path": None,
    "exposure_df": None,
    "loading_source": "Upload file",
    "loading_factor_run_id": None,
    "loading_df": None,
    "num_years": 10000,
    "seed_mode": "Auto-generate",
    "seed_value": None,
    "severity_distribution": "gamma",
    "apply_adjustment": False,
    "adj_multiplier": 1.0,
    "adj_reason_code": "",
    "adj_approver": "",
    "glob_source": "Upload file",
    "glob_run_id": None,
    "glob_df": None,
    "treaty_source": "Upload file",
    "treaty_run_id": None,
    "treaty_df": None,
    "treaty_types": [],
    "report_outputs": [],
    "return_periods": [],
    "parallel_check": False,
    "reconciliation_tolerance": 5.0,
    "last_request_id": None,
    "last_run_summary": None,
    "oasis_result": None,
}
for k, v in DEFAULTS.items():
    if k not in st.session_state:
        st.session_state[k] = v


# ---- Shared helpers ----

def _read_tabular(uploaded_file) -> pd.DataFrame:
    name = uploaded_file.name.lower()
    if name.endswith(".csv"):
        return pd.read_csv(uploaded_file)
    return pd.read_excel(uploaded_file)


def _check_columns(df: pd.DataFrame, expected: list[str], label: str) -> list[str]:
    missing = [c for c in expected if c not in df.columns]
    if missing:
        st.error(f"{label}: missing column(s) {missing}. Found: {list(df.columns)}")
    return missing


@st.cache_data(ttl=300)
def get_run_ids():
    rows = session.table("AUDIT.RUN_LOG").select("RUN_ID").distinct().sort("RUN_ID").collect()
    return [r["RUN_ID"] for r in rows]


@st.cache_data(ttl=300)
def get_treaty_types(run_id):
    if not run_id:
        return []
    rows = (
        session.table("STAGING.TREATY_DEFINITIONS")
        .filter(col("RUN_ID") == run_id)
        .select("TYPE")
        .distinct()
        .sort("TYPE")
        .collect()
    )
    return [r["TYPE"] for r in rows]


@st.cache_data(ttl=300)
def get_reference_df(table: str, run_id: str) -> pd.DataFrame:
    """Reads an existing run's reference table, lowercasing columns so it
    matches the shape of an uploaded file (and what engine/ expects)."""
    if not run_id:
        return pd.DataFrame()
    df = session.table(f"STAGING.{table}").filter(col("RUN_ID") == run_id).to_pandas()
    df.columns = [c.lower() for c in df.columns]
    return df.drop(columns=["run_id", "loaded_at"], errors="ignore")


def goto(step):
    st.session_state.step = step
    st.rerun()


# ---- Sidebar navigation ----

with st.sidebar:
    st.markdown("### GRisk Simulation Console")
    for i, name in enumerate(STEPS, start=1):
        if i < st.session_state.step:
            icon = "✓"
        elif i == st.session_state.step:
            icon = "●"
        else:
            icon = "○"
        label = f"{icon} {i}  {name}"
        if st.button(label, key=f"nav_{i}", use_container_width=True,
                     type="primary" if i == st.session_state.step else "secondary"):
            goto(i)

st.title("GRisk Simulation Wizard")
st.caption("One guided wizard drives the whole chain — upload to reporting.")
st.progress(st.session_state.step / len(STEPS))

current = st.session_state.step
st.subheader(f"Step {current} of {len(STEPS)} — {STEPS[current - 1]}")

# ---- Step content ----

if current == 1:
    st.session_state.run_name = st.text_input("Run name", value=st.session_state.run_name,
                                                placeholder="e.g. wave1-na-q1-2027")
    c1, c2 = st.columns(2)
    with c1:
        st.session_state.as_of_date = st.date_input("As-of / valuation date", value=st.session_state.as_of_date)
    with c2:
        st.session_state.treaty_currency = st.selectbox(
            "Treaty currency", ["USD", "GBP", "EUR"],
            index=["USD", "GBP", "EUR"].index(st.session_state.treaty_currency),
        )
    st.markdown("**Portfolio-level exposure (ELT-shaped) file**")
    st.caption("Expected columns: " + ", ".join(ELT_COLUMNS) + "  —  template: `GRisk_01_RawExposure_ELT_v1.xlsx`")
    uploaded = st.file_uploader("Upload exposure file", type=["xlsx", "xls", "csv"], key="exposure_upload")
    if uploaded is not None:
        st.session_state.exposure_file_name = uploaded.name
        try:
            df = _read_tabular(uploaded)
            if not _check_columns(df, ELT_COLUMNS, "Exposure file"):
                st.session_state.exposure_df = df
                st.success(f"Parsed {len(df)} rows.")
                st.dataframe(df.head(10), use_container_width=True)
        except Exception as e:
            st.error(f"Could not read file: {e}")
        if st.button("Also stage raw file to APPS.UPLOADS_STAGE (audit copy)"):
            safe_run = (st.session_state.run_name or "unnamed-run").replace(" ", "_")
            stage_path = f"@APPS.UPLOADS_STAGE/{safe_run}_{uploaded.name}"
            try:
                session.file.put_stream(io.BytesIO(uploaded.getvalue()), stage_path, overwrite=True)
                st.session_state.exposure_staged_path = stage_path
                st.success(f"Staged to {stage_path}")
            except Exception as e:
                st.error(f"Could not stage file: {e}")
    if st.session_state.exposure_df is not None:
        st.caption(f"Current exposure file: {st.session_state.exposure_file_name} "
                   f"({len(st.session_state.exposure_df)} events)")

elif current == 2:
    st.session_state.loading_source = st.radio(
        "Loading-factor matrix (BU × Region × Peril)", ["Upload file", "Use existing run"], horizontal=True,
        index=["Upload file", "Use existing run"].index(st.session_state.loading_source),
    )
    if st.session_state.loading_source == "Upload file":
        st.caption("Expected columns: " + ", ".join(LOADING_COLUMNS) + "  —  template: `GRisk_02_LoadingFactors_v1.xlsx`")
        uploaded = st.file_uploader("Upload loading-factor file", type=["xlsx", "xls", "csv"], key="loading_upload")
        if uploaded is not None:
            try:
                df = _read_tabular(uploaded)
                if not _check_columns(df, LOADING_COLUMNS, "Loading-factor file"):
                    st.session_state.loading_df = df
                    st.success(f"Parsed {len(df)} rows.")
                    st.dataframe(df.head(10), use_container_width=True)
            except Exception as e:
                st.error(f"Could not read file: {e}")
    else:
        run_ids = get_run_ids()
        st.session_state.loading_factor_run_id = st.selectbox(
            "Existing run's loading-factor table",
            options=run_ids,
            index=run_ids.index(st.session_state.loading_factor_run_id) if st.session_state.loading_factor_run_id in run_ids else 0 if run_ids else None,
        )
        st.session_state.loading_df = get_reference_df("LOADING_FACTOR_MATRIX", st.session_state.loading_factor_run_id)
    st.caption("The 4-level BU×Region×Peril fallback (bu+region+peril → bu+peril → region+peril → peril) is system config, not set per run.")

elif current == 3:
    st.session_state.num_years = st.number_input(
        "Number of simulated years", min_value=100, max_value=1_000_000,
        value=st.session_state.num_years, step=100,
    )
    st.caption("More years = smoother tail estimates (OEP/AEP, TVaR), but longer runtime.")
    est_minutes = round(st.session_state.num_years / 1000 * 1.2, 1)
    st.info(f"Estimated runtime: ~{est_minutes} min (illustrative, not yet measured against real compute)")

    st.session_state.seed_mode = st.radio("Random seed", ["Auto-generate", "Specify seed"], horizontal=True,
                                            index=["Auto-generate", "Specify seed"].index(st.session_state.seed_mode))
    if st.session_state.seed_mode == "Specify seed":
        st.session_state.seed_value = st.number_input("Seed value", min_value=0, value=st.session_state.seed_value or 42)
    else:
        st.session_state.seed_value = None

    with st.expander("Advanced (optional)"):
        st.session_state.severity_distribution = st.radio(
            "Severity distribution", ["gamma", "beta"],
            index=["gamma", "beta"].index(st.session_state.severity_distribution), horizontal=True,
        )

elif current == 4:
    st.session_state.apply_adjustment = st.checkbox("Apply a post-simulation adjustment this run?",
                                                       value=st.session_state.apply_adjustment)
    if st.session_state.apply_adjustment:
        st.session_state.adj_multiplier = st.number_input("Multiplier", min_value=0.0, value=st.session_state.adj_multiplier, step=0.01)
        st.session_state.adj_reason_code = st.text_input("Reason code", value=st.session_state.adj_reason_code)
        st.session_state.adj_approver = st.text_input("Approver", value=st.session_state.adj_approver)
        st.caption("Governance fields, not just numbers — every change is logged to AUDIT.ADJUSTMENT_LOG.")
    else:
        st.caption("Skipped — the adjusted PLT will pass through unchanged from the raw simulation output.")

elif current == 5:
    st.session_state.glob_source = st.radio(
        "GLOB fraction table", ["Upload file", "Use existing run"], horizontal=True,
        index=["Upload file", "Use existing run"].index(st.session_state.glob_source),
        key="glob_source_radio",
    )
    if st.session_state.glob_source == "Upload file":
        st.caption("Expected columns: " + ", ".join(GLOB_COLUMNS) + "  —  template: `GRisk_03_GLOBFractions_v1.xlsx`")
        uploaded = st.file_uploader("Upload GLOB-fraction file", type=["xlsx", "xls", "csv"], key="glob_upload")
        if uploaded is not None:
            try:
                df = _read_tabular(uploaded)
                if not _check_columns(df, GLOB_COLUMNS, "GLOB-fraction file"):
                    st.session_state.glob_df = df
                    st.success(f"Parsed {len(df)} rows.")
            except Exception as e:
                st.error(f"Could not read file: {e}")
    else:
        run_ids = get_run_ids()
        st.session_state.glob_run_id = st.selectbox(
            "Existing run's GLOB-fraction table", options=run_ids,
            index=run_ids.index(st.session_state.glob_run_id) if st.session_state.glob_run_id in run_ids else 0 if run_ids else None,
            key="glob_select",
        )
        st.session_state.glob_df = get_reference_df("GLOB_FRACTIONS", st.session_state.glob_run_id)

    glob_df = st.session_state.glob_df
    if glob_df is not None and len(glob_df) and set(GLOB_COLUMNS).issubset(glob_df.columns):
        check_df = glob_df.groupby(["peril", "region"])["fraction"].sum().reset_index()
        check_df.columns = ["Peril", "Region", "Total Fraction"]
        bad = check_df[(check_df["Total Fraction"] - 1.0).abs() > 1e-6]
        if len(bad):
            st.error(f"{len(bad)} peril/region combination(s) do not sum to 1.00 — this run would fail the DAG:")
            st.dataframe(bad, use_container_width=True)
        else:
            st.success("All peril/region fractions sum to 1.00 for this run.")
        with st.expander("View full fraction check"):
            st.dataframe(check_df, use_container_width=True)
    st.caption("Open question: GLOB's exact semantics are still unconfirmed with Chubb.")

elif current == 6:
    st.session_state.treaty_source = st.radio(
        "Treaty definitions", ["Upload file", "Use existing run"], horizontal=True,
        index=["Upload file", "Use existing run"].index(st.session_state.treaty_source),
        key="treaty_source_radio",
    )
    if st.session_state.treaty_source == "Upload file":
        st.caption("Expected columns: " + ", ".join(TREATY_COLUMNS) + "  —  template: `GRisk_04_TreatyDefinitions_v1.xlsx`")
        uploaded = st.file_uploader("Upload treaty-definitions file", type=["xlsx", "xls", "csv"], key="treaty_upload")
        if uploaded is not None:
            try:
                df = _read_tabular(uploaded)
                if not _check_columns(df, ["treaty_id", "type", "currency", "premium"], "Treaty-definitions file"):
                    st.session_state.treaty_df = df
                    st.success(f"Parsed {len(df)} rows.")
            except Exception as e:
                st.error(f"Could not read file: {e}")
    else:
        run_ids = get_run_ids()
        st.session_state.treaty_run_id = st.selectbox(
            "Existing run's treaty program", options=run_ids,
            index=run_ids.index(st.session_state.treaty_run_id) if st.session_state.treaty_run_id in run_ids else 0 if run_ids else None,
            key="treaty_select",
        )
        tdf = get_reference_df("TREATY_DEFINITIONS", st.session_state.treaty_run_id)
        if "layer_limit" in tdf.columns:
            tdf = tdf.rename(columns={"layer_limit": "limit"})
        st.session_state.treaty_df = tdf

    treaty_df = st.session_state.treaty_df
    available_types = sorted(treaty_df["type"].unique().tolist()) if treaty_df is not None and len(treaty_df) else []
    st.session_state.treaty_types = st.multiselect(
        "Treaty types to include", options=available_types,
        default=[t for t in st.session_state.treaty_types if t in available_types] or available_types,
    )
    if treaty_df is not None and len(treaty_df):
        st.dataframe(treaty_df.head(10), use_container_width=True)

elif current == 7:
    st.session_state.report_outputs = st.multiselect(
        "Outputs to generate", options=REPORT_OUTPUT_OPTIONS, default=st.session_state.report_outputs,
    )
    st.session_state.return_periods = st.multiselect(
        "Return periods / confidence levels", options=RETURN_PERIOD_OPTIONS, default=st.session_state.return_periods,
    )
    st.caption("Choosing tail points is a business decision — shouldn't be a buried default.")

elif current == 8:
    st.session_state.parallel_check = st.checkbox("Run a parallel-run reconciliation against legacy G-Risk output?",
                                                     value=st.session_state.parallel_check)
    if st.session_state.parallel_check:
        st.file_uploader("Legacy G-Risk comparison file", type=["csv", "xlsx"], key="legacy_file")
        st.session_state.reconciliation_tolerance = st.number_input(
            "Reconciliation tolerance (%)", min_value=0.0, value=st.session_state.reconciliation_tolerance, step=0.5,
        )
        st.caption("Open question: tolerance & sign-off criteria not yet confirmed (CLAUDE.md Q6).")

    st.markdown("#### Review")
    st.json({
        "run_name": st.session_state.run_name,
        "as_of_date": str(st.session_state.as_of_date),
        "treaty_currency": st.session_state.treaty_currency,
        "exposure_events": len(st.session_state.exposure_df) if st.session_state.exposure_df is not None else 0,
        "loading_factor_rows": len(st.session_state.loading_df) if st.session_state.loading_df is not None else 0,
        "glob_fraction_rows": len(st.session_state.glob_df) if st.session_state.glob_df is not None else 0,
        "treaty_rows": len(st.session_state.treaty_df) if st.session_state.treaty_df is not None else 0,
        "num_years": st.session_state.num_years,
        "seed_mode": st.session_state.seed_mode,
        "seed_value": st.session_state.seed_value,
        "severity_distribution": st.session_state.severity_distribution,
        "apply_adjustment": st.session_state.apply_adjustment,
        "adj_multiplier": st.session_state.adj_multiplier if st.session_state.apply_adjustment else None,
        "treaty_types": st.session_state.treaty_types,
        "report_outputs": st.session_state.report_outputs,
        "return_periods": st.session_state.return_periods,
        "parallel_check": st.session_state.parallel_check,
    })

    missing = []
    if not st.session_state.run_name:
        missing.append("run name (Step 1)")
    if st.session_state.exposure_df is None or not len(st.session_state.exposure_df):
        missing.append("exposure file (Step 1)")
    if st.session_state.loading_df is None or not len(st.session_state.loading_df):
        missing.append("loading-factor data (Step 2)")
    if st.session_state.glob_df is None or not len(st.session_state.glob_df):
        missing.append("GLOB-fraction data (Step 5)")
    if st.session_state.treaty_df is None or not len(st.session_state.treaty_df):
        missing.append("treaty-definition data (Step 6)")
    if not st.session_state.treaty_types:
        missing.append("at least one treaty type (Step 6)")
    if not st.session_state.report_outputs:
        missing.append("at least one report output (Step 7)")

    if missing:
        st.warning("Before submitting: " + "; ".join(missing))

    if st.button("Submit Run", type="primary", disabled=bool(missing)):
        request_id = str(uuid.uuid4())
        run_id = f"wizard-{request_id[:10]}"
        row = {
            "REQUEST_ID": request_id,
            "SUBMITTED_AT": datetime.utcnow(),
            "REQUESTED_BY": str(session.sql("SELECT CURRENT_USER()").collect()[0][0]),
            "RUN_NAME": st.session_state.run_name,
            "AS_OF_DATE": st.session_state.as_of_date,
            "TREATY_CURRENCY": st.session_state.treaty_currency,
            "EXPOSURE_STAGED_PATH": st.session_state.exposure_staged_path,
            "LOADING_FACTOR_RUN_ID": st.session_state.loading_factor_run_id,
            "NUM_YEARS": st.session_state.num_years,
            "SEED_MODE": st.session_state.seed_mode,
            "SEED_VALUE": st.session_state.seed_value,
            "SEVERITY_DISTRIBUTION": st.session_state.severity_distribution,
            "APPLY_ADJUSTMENT": st.session_state.apply_adjustment,
            "ADJUSTMENT_MULTIPLIER": st.session_state.adj_multiplier if st.session_state.apply_adjustment else None,
            "ADJUSTMENT_REASON_CODE": st.session_state.adj_reason_code if st.session_state.apply_adjustment else None,
            "ADJUSTMENT_APPROVER": st.session_state.adj_approver if st.session_state.apply_adjustment else None,
            "GLOB_RUN_ID": st.session_state.glob_run_id,
            "TREATY_RUN_ID": st.session_state.treaty_run_id,
            "TREATY_TYPES": st.session_state.treaty_types,
            "REPORT_OUTPUTS": st.session_state.report_outputs,
            "RETURN_PERIODS": st.session_state.return_periods,
            "PARALLEL_CHECK": st.session_state.parallel_check,
            "RECONCILIATION_TOLERANCE": st.session_state.reconciliation_tolerance if st.session_state.parallel_check else None,
            "STATUS": "RUNNING",
        }
        try:
            session.create_dataframe([row]).write.save_as_table("AUDIT.UI_RUN_REQUESTS", mode="append")
        except Exception as e:
            st.error(f"Could not log request: {e}")

        params = {
            "treaty_currency": st.session_state.treaty_currency,
            "as_of_date": str(st.session_state.as_of_date),
            "num_years": int(st.session_state.num_years),
            "seed": int(st.session_state.seed_value) if st.session_state.seed_value else 42,
            "severity_distribution": st.session_state.severity_distribution,
            "apply_adjustment": st.session_state.apply_adjustment,
            "adj_multiplier": st.session_state.adj_multiplier,
            "adj_reason_code": st.session_state.adj_reason_code or "ui_wizard_adjustment",
            "adj_approver": st.session_state.adj_approver or "wizard_user",
        }
        treaty_df_selected = st.session_state.treaty_df[
            st.session_state.treaty_df["type"].isin(st.session_state.treaty_types)
        ]

        log_lines = []
        with st.status("Running pipeline...", expanded=True) as status_box:
            def log(msg):
                log_lines.append(msg)
                status_box.write(msg)

            try:
                summary = run_pipeline(
                    session, run_id,
                    st.session_state.exposure_df, st.session_state.loading_df,
                    st.session_state.glob_df, treaty_df_selected,
                    params, log=log,
                )
                st.session_state.last_request_id = request_id
                st.session_state.last_run_summary = summary
                status_box.update(label=f"Run {run_id} complete", state="complete")
                session.sql(
                    f"UPDATE AUDIT.UI_RUN_REQUESTS SET STATUS = 'COMPLETE' WHERE REQUEST_ID = '{request_id}'"
                ).collect()
            except Exception as e:
                status_box.update(label="Run failed", state="error")
                st.error(f"Pipeline failed: {e}")
                session.sql(
                    f"UPDATE AUDIT.UI_RUN_REQUESTS SET STATUS = 'FAILED' WHERE REQUEST_ID = '{request_id}'"
                ).collect()

    if st.session_state.last_run_summary:
        st.success(f"Last completed run: **{st.session_state.last_run_summary['run_id']}**")
        st.json(st.session_state.last_run_summary)

    st.divider()
    st.markdown("#### Oasis LMF on SPCS (separate, illustrative step)")
    st.caption(
        "Exercises the real Oasis LMF engine (evepy → modelpy → gulmc) on real SPCS compute, "
        "against oasislmf's own bundled fixture model — NOT this run's uploaded exposure. "
        "No hazard/vulnerability model exists yet mapping this project's own events to Oasis's "
        "areaperil_id scheme, so Oasis can't simulate your uploaded data until that's built. "
        "This button proves the engine runs for real on Snowflake compute; it does not feed "
        "the numbers above."
    )
    if st.button("Run Oasis LMF job on SPCS (can take several minutes)"):
        oasis_log = []
        with st.status("Running Oasis LMF on SPCS...", expanded=True) as obox:
            def olog(msg):
                oasis_log.append(msg)
                obox.write(msg)
            try:
                result = run_oasis_spcs_job(session, log=olog)
                st.session_state.oasis_result = result
                obox.update(label="Oasis SPCS job complete", state="complete")
            except Exception as e:
                obox.update(label="Oasis SPCS job failed", state="error")
                st.error(f"Oasis SPCS job failed: {e}")
    if st.session_state.oasis_result:
        st.write(f"Elapsed: {st.session_state.oasis_result['elapsed_seconds']}s")
        if len(st.session_state.oasis_result["recent_runs"]):
            st.dataframe(st.session_state.oasis_result["recent_runs"], use_container_width=True)

# ---- Back / Next ----

st.divider()
nav_l, nav_r = st.columns([1, 1])
with nav_l:
    if current > 1:
        if st.button("< Back"):
            goto(current - 1)
with nav_r:
    if current < len(STEPS):
        if st.button(f"Next: {STEPS[current]} >", type="primary"):
            goto(current + 1)
