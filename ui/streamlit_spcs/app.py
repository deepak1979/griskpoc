"""
GRisk Simulation Wizard - Snowpark Container Services front end.

Same wizard, same backend as ui/streamlit_app/streamlit_app.py (an exact
copy, plus pipeline_snowpark.py and engine/ copied unchanged - "same
backend" literally means byte-identical business logic). The ONLY
intentional change is how this file gets its Snowpark session: the
Streamlit-in-Snowflake version calls get_active_session(), which hands
the app the SESSION OF WHOEVER OPENED IT - every viewer needs their own
Snowflake grants on GRISK_POC. This version builds its own session from
the OAuth token Snowpark Container Services injects into every container
at /snowflake/session/token, authenticating as the SERVICE'S OWNER ROLE
(SPCS's default "owner's rights" mode - see Snowflake's own "Tutorial 7:
caller's rights" docs for the alternative, per-viewer mode this
deliberately does NOT use). One shared service identity does every read
and write, regardless of who's looking at the browser - the "service
principal" model, compared side-by-side against streamlit_app.py's
per-viewer model. See ui/streamlit_spcs/README.md for exactly what that
means (and doesn't mean - reaching this app's URL at all still goes
through Snowflake's own login, same as today, unless you additionally
set up token-based access) and for the Snowflake-side setup this needs.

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
import threading
import time
import uuid
from datetime import date, datetime

import pandas as pd
import streamlit as st
from snowflake.snowpark import Session
from snowflake.snowpark.functions import col, max as sf_max

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pipeline_snowpark import run_pipeline, run_oasis_spcs_job, run_oasis_real_spcs_job, run_oasis_e2e_spcs_job, RunCancelled  # noqa: E402

st.set_page_config(page_title="GRisk Simulation Wizard (SPCS)", layout="wide")


@st.cache_resource
def _get_session() -> Session:
    """Builds a session from the SPCS-injected OAuth token (owner's-rights
    mode) - see this module's docstring. SNOWFLAKE_ACCOUNT/HOST/WAREHOUSE/
    DATABASE/SCHEMA are the env vars Snowflake sets on every SPCS container;
    WAREHOUSE/DATABASE/SCHEMA are also set explicitly in service_spec.yaml
    so this doesn't depend on the service owner role's own defaults.
    cache_resource: one session per container process, reused across
    Streamlit reruns and (if this container ever serves concurrent
    sessions) across users too - that sharing IS the service-principal
    model, not a bug to work around.
    """
    with open("/snowflake/session/token") as f:
        token = f.read()
    return Session.builder.configs({
        "account": os.environ["SNOWFLAKE_ACCOUNT"],
        "host": os.environ["SNOWFLAKE_HOST"],
        "authenticator": "oauth",
        "token": token,
        "warehouse": os.environ.get("SNOWFLAKE_WAREHOUSE", "COMPUTE_WH"),
        "database": os.environ.get("SNOWFLAKE_DATABASE", "GRISK_POC"),
        "schema": os.environ.get("SNOWFLAKE_SCHEMA", "APPS"),
    }).create()


session = _get_session()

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
    "exposure_source": "Upload file",
    "exposure_run_id": None,
    "clone_banner": None,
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
    "oasis_real_result": None,
    "oasis_e2e_result": None,
    "oasis_e2e_error": None,
    "report_run_id": None,
}
for k, v in DEFAULTS.items():
    if k not in st.session_state:
        st.session_state[k] = v

# Background-run state (thread handle, cancel event, log lines, result box) -
# deliberately NOT in DEFAULTS above: these hold live Python objects
# (threading.Thread/Event/Lock), not the simple JSON-ish values the wizard's
# other fields hold, and must survive reruns without being reset.
if "run_bg" not in st.session_state:
    st.session_state.run_bg = None  # dict: thread, cancel_event, log_lines, lock, result, request_id, run_id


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


@st.cache_data(ttl=10)
def get_run_ids():
    rows = session.table("AUDIT.RUN_LOG").select("RUN_ID").distinct().sort("RUN_ID").collect()
    return [r["RUN_ID"] for r in rows]


@st.cache_data(ttl=10)
def get_run_ids_by_recency():
    """Same run_ids as get_run_ids(), but newest-first by actual run
    timestamp - for the Reporting dropdown, where "latest run on top"
    matters more than alphabetical order."""
    rows = (
        session.table("AUDIT.RUN_LOG")
        .group_by("RUN_ID").agg(sf_max("CREATED_AT").alias("LATEST_CREATED_AT"))
        .sort(col("LATEST_CREATED_AT").desc())
        .collect()
    )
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


@st.cache_data(ttl=60)
def pull(schema: str, table: str, run_id: str) -> pd.DataFrame:
    """This run's rows from a table, as pandas with lowercase columns."""
    if not run_id:
        return pd.DataFrame()
    df = session.table(f"{schema}.{table}").filter(col("RUN_ID") == run_id).to_pandas()
    df.columns = [c.lower() for c in df.columns]
    return df


@st.cache_data(ttl=60)
def row_count(schema: str, table: str, run_id: str) -> int:
    if not run_id:
        return 0
    return session.table(f"{schema}.{table}").filter(col("RUN_ID") == run_id).count()


REPORT_NAV_INDEX = len(STEPS) + 1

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
    st.divider()
    if st.button("📊  Reporting Dashboard", key="nav_report", use_container_width=True,
                 type="primary" if st.session_state.step == REPORT_NAV_INDEX else "secondary"):
        goto(REPORT_NAV_INDEX)

    if st.session_state.run_bg is not None:
        st.divider()
        st.caption(f"🔴 Run **{st.session_state.run_bg['run_id']}** in progress")
        if st.button("⏹ Stop this run", key="sidebar_stop", use_container_width=True):
            st.session_state.run_bg["cancel_event"].set()
            st.toast("Stop requested — finishing the current stage, then rolling back...")

st.title("GRisk Simulation Wizard")
st.caption("One guided wizard drives the whole chain — upload to reporting.")

current = st.session_state.step
if current <= len(STEPS):
    st.progress(current / len(STEPS))
    st.subheader(f"Step {current} of {len(STEPS)} — {STEPS[current - 1]}")
else:
    st.subheader("📊 Reporting Dashboard")

# ---- Step content ----

if current == 1:
    if st.session_state.clone_banner:
        cb1, cb2 = st.columns([5, 1])
        with cb1:
            st.info(
                f"🔁 Cloned the configuration from run **{st.session_state.clone_banner}**. "
                f"Every input below defaults to \"Use existing run\" pointing at it — switch any ONE "
                f"of them to \"Upload file\" to replace just that reference file; leave the rest alone "
                f"to reuse the old data. Submitting still creates a brand-new run_id."
            )
        with cb2:
            if st.button("Dismiss", key="dismiss_clone_banner"):
                st.session_state.clone_banner = None
                st.rerun()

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
    st.session_state.exposure_source = st.radio(
        "Exposure data", ["Upload file", "Use existing run"], horizontal=True,
        index=["Upload file", "Use existing run"].index(st.session_state.exposure_source),
        key="exposure_source_radio",
    )
    if st.session_state.exposure_source == "Upload file":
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
    else:
        run_ids = get_run_ids()
        st.session_state.exposure_run_id = st.selectbox(
            "Existing run's exposure data", options=run_ids,
            index=(run_ids.index(st.session_state.exposure_run_id)
                   if st.session_state.exposure_run_id in run_ids else (len(run_ids) - 1 if run_ids else None)),
            key="exposure_run_select",
        )
        st.session_state.exposure_df = get_reference_df("ELT", st.session_state.exposure_run_id)
        st.session_state.exposure_file_name = f"(reused from {st.session_state.exposure_run_id})"
        if st.session_state.exposure_df is not None and len(st.session_state.exposure_df):
            st.success(f"Reusing {len(st.session_state.exposure_df)} events from {st.session_state.exposure_run_id}.")
            st.dataframe(st.session_state.exposure_df.head(10), use_container_width=True)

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

    run_in_progress = st.session_state.run_bg is not None
    col_old, col_new = st.columns(2)
    with col_old:
        submit_old = st.button(
            "Run (old process)", type="secondary", disabled=bool(missing) or run_in_progress,
            help="This project's own pipeline only: ELT -> loading factors -> simulation -> GLOB -> "
                 "treaty application -> PRODUCTION.RECOVERIES.",
        )
    with col_new:
        submit_new = st.button(
            "Run (new process + Oasis E2E)", type="primary", disabled=bool(missing) or run_in_progress,
            help="Runs this project's own pipeline, then automatically runs Oasis's real engine against "
                 "a synthetic exposure under this same run_id. Needs the piwind_e2e_* files uploaded at "
                 "Steps 1/2/5/6 - see oasis-poc/piwind_e2e_demo_data/README.md.",
        )
    if submit_old or submit_new:
        also_run_oasis_e2e = submit_new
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

        # Run the pipeline on a background thread so the Stop button below
        # stays clickable while it executes (Streamlit's own script thread
        # is blocked for as long as a plain function call runs — a thread
        # is the only way the UI can react mid-run). run_pipeline() wraps
        # every write in one Snowflake transaction and only COMMITs at the
        # very end, so setting cancel_event makes it raise RunCancelled at
        # the next stage boundary and ROLLBACK everything written so far —
        # a real "stop and undo", not a cosmetic one.
        cancel_event = threading.Event()
        log_lines = []
        log_lock = threading.Lock()
        result = {}

        def _background_run(exposure_df, loading_df, glob_df, treaty_df, params, also_run_oasis_e2e):
            def log(msg):
                with log_lock:
                    log_lines.append(msg)
            try:
                summary = run_pipeline(session, run_id, exposure_df, loading_df, glob_df, treaty_df,
                                        params, log=log, cancel_event=cancel_event)
                result["status"] = "complete"
                result["summary"] = summary
                if also_run_oasis_e2e:
                    try:
                        log("Starting Oasis E2E job for this same run_id...")
                        result["oasis_e2e_result"] = run_oasis_e2e_spcs_job(session, run_id, log=log)
                    except Exception as e:
                        result["oasis_e2e_error"] = str(e)
            except RunCancelled:
                result["status"] = "cancelled"
            except Exception as e:
                result["status"] = "failed"
                result["error"] = str(e)

        thread = threading.Thread(
            target=_background_run,
            args=(st.session_state.exposure_df, st.session_state.loading_df,
                  st.session_state.glob_df, treaty_df_selected, params, also_run_oasis_e2e),
            daemon=True,
        )
        st.session_state.run_bg = {
            "thread": thread, "cancel_event": cancel_event, "log_lines": log_lines,
            "lock": log_lock, "result": result, "request_id": request_id, "run_id": run_id,
        }
        thread.start()
        st.rerun()

    if st.session_state.run_bg is not None:
        bg = st.session_state.run_bg
        st.markdown(f"#### Run **{bg['run_id']}** in progress")
        if st.button("⏹ Stop run (rolls back everything written so far)", key="step8_stop"):
            bg["cancel_event"].set()
            st.warning("Stop requested — finishing the current stage, then rolling back the whole run...")
        with bg["lock"]:
            lines = list(bg["log_lines"])
        st.code("\n".join(lines) or "Starting...", language=None)

        if "status" in bg["result"]:
            st.session_state.run_bg = None
            status = bg["result"]["status"]
            if status == "complete":
                st.session_state.last_request_id = bg["request_id"]
                st.session_state.last_run_summary = bg["result"]["summary"]
                session.sql(
                    f"UPDATE AUDIT.UI_RUN_REQUESTS SET STATUS = 'COMPLETE' WHERE REQUEST_ID = '{bg['request_id']}'"
                ).collect()
                if "oasis_e2e_result" in bg["result"]:
                    st.session_state.oasis_e2e_result = bg["result"]["oasis_e2e_result"]
                    st.session_state.oasis_e2e_error = None
                elif "oasis_e2e_error" in bg["result"]:
                    st.session_state.oasis_e2e_result = None
                    st.session_state.oasis_e2e_error = bg["result"]["oasis_e2e_error"]
                else:
                    st.session_state.oasis_e2e_result = None
                    st.session_state.oasis_e2e_error = None
            elif status == "cancelled":
                session.sql(
                    f"UPDATE AUDIT.UI_RUN_REQUESTS SET STATUS = 'CANCELLED' WHERE REQUEST_ID = '{bg['request_id']}'"
                ).collect()
                st.warning(
                    f"Run {bg['run_id']} was cancelled. Every write it made was rolled back — "
                    f"nothing from this run was left behind in LANDING/STAGING/SIMULATION/PRODUCTION/AUDIT."
                )
            else:
                session.sql(
                    f"UPDATE AUDIT.UI_RUN_REQUESTS SET STATUS = 'FAILED' WHERE REQUEST_ID = '{bg['request_id']}'"
                ).collect()
                st.error(
                    f"Pipeline failed: {bg['result'].get('error')} — every write this run made was "
                    f"rolled back (same transaction-wide rollback as a manual Stop)."
                )
            st.rerun()
        else:
            time.sleep(1.2)
            st.rerun()

    if st.session_state.last_run_summary:
        st.success(f"Last completed run: **{st.session_state.last_run_summary['run_id']}**")
        st.json(st.session_state.last_run_summary)
        if st.button("📊  View Reporting Dashboard for this run", type="primary"):
            st.session_state.report_run_id = st.session_state.last_run_summary["run_id"]
            goto(REPORT_NAV_INDEX)

        if st.session_state.oasis_e2e_error:
            st.error(
                f"Oasis E2E job failed for run {st.session_state.last_run_summary['run_id']}: "
                f"{st.session_state.oasis_e2e_error}"
            )

        oasis_e2e = st.session_state.oasis_e2e_result
        if oasis_e2e is not None:
            e2e_summary = oasis_e2e["run_summary"]
            if (len(e2e_summary) and e2e_summary["status"].iloc[0] == "COMPLETE"
                    and e2e_summary["run_id"].iloc[0] == st.session_state.last_run_summary["run_id"]):
                s = e2e_summary.iloc[0]
                st.markdown("##### Oasis E2E results for this run (real OasisLMF engine, same run_id)")
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("GUL (ground-up)", f"{s['gul_total']:,.0f}")
                c2.metric("IL (gross, post-policy)", f"{s['il_total']:,.0f}")
                c3.metric("RI (net, post-treaty)", f"{s['ri_total']:,.0f}")
                c4.metric("Ceded (IL - RI)", f"{s['ceded_total']:,.0f}",
                          delta=f"{s['ceded_total'] / s['il_total']:.1%} of IL" if s["il_total"] else None)
                events = oasis_e2e["event_losses"]
                if len(events):
                    st.bar_chart(events.set_index("event_id")[["gul_mean_loss", "il_mean_loss", "ri_mean_loss"]])

    with st.expander("Advanced: run Oasis jobs individually / diagnostics"):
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

        st.divider()
        st.markdown("#### Real OasisLMF + Oasis FM (PiWind UK windstorm, real numbers)")
        st.caption(
            "Runs the real OasisLMF engine (keys lookup -> gulcalc -> Oasis's own FM module) "
            "against PiWind's real UK windstorm event catalogue (1,447 events) and demo exposure, "
            "on a dedicated bigger compute pool (GRISK_POC_POOL_M). GUL = ground-up loss, "
            "IL = insured/gross loss after policy terms, RI = net loss after Oasis FM's own "
            "treaty recoveries (ceded = IL - RI) - genuinely computed, not illustrative. "
            "This project's own ELT/loading-factor/GLOB/treaty CSVs built from this same real "
            "PiWind event catalogue are in `oasis-poc/piwind_demo_data/` - upload them at Step 1 "
            "to run *this* pipeline's own QS/XL/AGG engine over the same event IDs. "
            "Gap (by design, not hidden): Oasis still runs against PiWind's own bundled exposure, "
            "not whatever you upload here - that needs a hazard/vulnerability model mapping this "
            "project's own exposures into Oasis's scheme, which is out of scope for this PoC."
        )
        if st.button("Run real Oasis LMF + FM on SPCS (~2-3 min)"):
            real_log = []
            with st.status("Running real OasisLMF + FM on GRISK_POC_POOL_M...", expanded=True) as rbox:
                def rlog(msg):
                    real_log.append(msg)
                    rbox.write(msg)
                try:
                    result = run_oasis_real_spcs_job(session, log=rlog)
                    st.session_state.oasis_real_result = result
                    rbox.update(label="Real OasisLMF + FM job complete", state="complete")
                except Exception as e:
                    rbox.update(label="Real OasisLMF + FM job failed", state="error")
                    st.error(f"Job failed: {e}")
        if st.session_state.oasis_real_result:
            rr = st.session_state.oasis_real_result
            st.write(f"Elapsed: {rr['elapsed_seconds']}s")
            summary = rr["run_summary"]
            if len(summary) and summary["status"].iloc[0] == "COMPLETE":
                s = summary.iloc[0]
                rc1, rc2, rc3, rc4 = st.columns(4)
                rc1.metric("GUL (ground-up)", f"{s['gul_total']:,.0f}")
                rc2.metric("IL (gross, post-policy)", f"{s['il_total']:,.0f}")
                rc3.metric("RI (net, post-treaty)", f"{s['ri_total']:,.0f}")
                rc4.metric("Ceded (IL - RI)", f"{s['ceded_total']:,.0f}",
                           delta=f"{s['ceded_total'] / s['il_total']:.1%} of IL" if s["il_total"] else None)
                events = rr["event_losses"]
                if len(events):
                    st.caption(f"Per-event mean loss, {len(events)} PiWind events with non-zero loss for this exposure")
                    st.bar_chart(events.set_index("event_id")[["gul_mean_loss", "il_mean_loss", "ri_mean_loss"]])
            elif len(summary):
                st.error(f"Run {summary['run_id'].iloc[0]} failed: {summary['error_message'].iloc[0]}")

        st.divider()
        st.markdown("#### Oasis E2E demo (synthetic exposure, same run_id as this wizard run)")
        st.caption(
            "Unlike the button above (which runs against PiWind's own bundled 10-location "
            "fixture), this runs Oasis's real engine against a synthetic exposure book built "
            "to live genuinely inside PiWind's own modeled coverage area - not PiWind's fixture, "
            "not Chubb's data, but a self-consistent demo book Oasis can honestly simulate. "
            "Upload `oasis-poc/piwind_e2e_demo_data/piwind_e2e_elt.csv` (+ loading-factor/GLOB/"
            "treaty CSVs from that same folder) at Steps 1/2/5/6 before submitting this run, "
            "then click this button - it passes **this run's own run_id** into the job, so "
            "AUDIT.OASIS_E2E_RUNS / PRODUCTION.OASIS_E2E_EVENT_LOSSES join back to "
            "LANDING.ELT_RAW on RUN_ID directly, not just on matching event_ids."
        )
        if not st.session_state.last_run_summary:
            st.info("Submit a run at Step 8 first (with the piwind_e2e_* files uploaded) - this needs a run_id to pass to the job.")
        elif st.button("Run Oasis E2E job on SPCS for this run_id (~2-3 min)"):
            e2e_run_id = st.session_state.last_run_summary["run_id"]
            e2e_log = []
            with st.status(f"Running Oasis E2E job for run_id={e2e_run_id}...", expanded=True) as ebox:
                def elog(msg):
                    e2e_log.append(msg)
                    ebox.write(msg)
                try:
                    result = run_oasis_e2e_spcs_job(session, e2e_run_id, log=elog)
                    st.session_state.oasis_e2e_result = result
                    ebox.update(label="Oasis E2E job complete", state="complete")
                except Exception as e:
                    ebox.update(label="Oasis E2E job failed", state="error")
                    st.error(f"Job failed: {e}")
        if st.session_state.oasis_e2e_result:
            er = st.session_state.oasis_e2e_result
            st.write(f"Elapsed: {er['elapsed_seconds']}s")
            summary = er["run_summary"]
            if len(summary) and summary["status"].iloc[0] == "COMPLETE":
                s = summary.iloc[0]
                ec1, ec2, ec3, ec4 = st.columns(4)
                ec1.metric("GUL (ground-up)", f"{s['gul_total']:,.0f}")
                ec2.metric("IL (gross, post-policy)", f"{s['il_total']:,.0f}")
                ec3.metric("RI (net, post-treaty)", f"{s['ri_total']:,.0f}")
                ec4.metric("Ceded (IL - RI)", f"{s['ceded_total']:,.0f}",
                           delta=f"{s['ceded_total'] / s['il_total']:.1%} of IL" if s["il_total"] else None)
                events = er["event_losses"]
                if len(events):
                    st.caption(f"Per-event mean loss, {len(events)} events with non-zero loss for this synthetic exposure")
                    st.bar_chart(events.set_index("event_id")[["gul_mean_loss", "il_mean_loss", "ri_mean_loss"]])
            elif len(summary):
                st.error(f"Run {summary['run_id'].iloc[0]} failed: {summary['error_message'].iloc[0]}")

elif current == REPORT_NAV_INDEX:
    st.caption(
        "Business outcome and technical diagnostics for a completed run — pick any run_id "
        "that has written to AUDIT.RUN_LOG, not just the one you just submitted."
    )
    all_run_ids = get_run_ids_by_recency()
    if not all_run_ids:
        st.info("No completed runs yet. Submit a run from Step 8 first.")
    else:
        default_run = st.session_state.report_run_id or (
            st.session_state.last_run_summary["run_id"] if st.session_state.last_run_summary else all_run_ids[0]
        )
        run_id = st.selectbox(
            "Run", options=all_run_ids,
            index=all_run_ids.index(default_run) if default_run in all_run_ids else 0,
        )
        st.session_state.report_run_id = run_id

        run_log = pull("AUDIT", "RUN_LOG", run_id)
        ui_requests = session.table("AUDIT.UI_RUN_REQUESTS").to_pandas()
        ui_requests.columns = [c.lower() for c in ui_requests.columns]
        ui_requests["derived_run_id"] = "wizard-" + ui_requests["request_id"].str.slice(0, 10)
        this_request = ui_requests[ui_requests["derived_run_id"] == run_id]

        if st.button("🔁  Re-run this configuration (swap some reference files)", key="clone_run"):
            # Every reference input defaults to "reuse this run's data";
            # the user only has to touch (switch to "Upload file") the one
            # or two they actually want to change. Submitting still mints a
            # brand-new run_id — this never mutates or overwrites run_id.
            st.session_state.exposure_source = "Use existing run"
            st.session_state.exposure_run_id = run_id
            st.session_state.loading_source = "Use existing run"
            st.session_state.loading_factor_run_id = run_id
            st.session_state.glob_source = "Use existing run"
            st.session_state.glob_run_id = run_id
            st.session_state.treaty_source = "Use existing run"
            st.session_state.treaty_run_id = run_id
            if len(this_request):
                r = this_request.iloc[0]
                st.session_state.run_name = f"{r['run_name']}-rerun"
                st.session_state.treaty_currency = r["treaty_currency"] or st.session_state.treaty_currency
                st.session_state.num_years = int(r["num_years"]) if pd.notna(r["num_years"]) else st.session_state.num_years
                st.session_state.severity_distribution = r["severity_distribution"] or st.session_state.severity_distribution
                st.session_state.seed_mode = r["seed_mode"] or st.session_state.seed_mode
                st.session_state.seed_value = int(r["seed_value"]) if pd.notna(r["seed_value"]) else None
            else:
                st.session_state.run_name = f"{run_id}-rerun"
            st.session_state.clone_banner = run_id
            goto(1)

        meta_cols = st.columns(4)
        meta_cols[0].metric("Run ID", run_id)
        meta_cols[1].metric("Run name", this_request["run_name"].iloc[0] if len(this_request) else "—")
        meta_cols[2].metric("Seed", int(run_log["seed"].iloc[0]) if len(run_log) else "—")
        meta_cols[3].metric(
            "Created",
            run_log["created_at"].iloc[0].strftime("%Y-%m-%d %H:%M") if len(run_log) else "—",
        )

        biz_tab, tech_tab = st.tabs(["📈 Business Outcome", "⚙️ Technical Detail"])

        # ===================================================== Business Outcome
        with biz_tab:
            plt_adj = pull("SIMULATION", "PLT_ADJUSTED", run_id)
            recoveries = pull("PRODUCTION", "RECOVERIES", run_id)
            treaty_defs = pull("STAGING", "TREATY_DEFINITIONS", run_id)
            bu_split = pull("SIMULATION", "PLT_BU_SPLIT", run_id)
            elt = pull("STAGING", "ELT", run_id)

            if not len(plt_adj):
                st.info("No simulation output found for this run.")
            else:
                num_years = int(plt_adj["year_id"].nunique())
                gross = float(plt_adj["loss_amount"].sum())
                ceded = float(recoveries["recovery"].sum()) if len(recoveries) else 0.0
                net = gross - ceded

                st.markdown("##### Gross vs. Ceded vs. Net")
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Gross loss", f"{gross:,.0f}")
                m2.metric("Ceded (recoveries)", f"{ceded:,.0f}", delta=f"{ceded / gross:.1%} of gross" if gross else None)
                m3.metric("Net loss", f"{net:,.0f}")
                m4.metric("Average Annual Loss (net)", f"{net / num_years:,.0f}" if num_years else "—")

                st.markdown("##### Treaties considered for recoveries")
                if len(recoveries) and len(treaty_defs):
                    by_treaty = recoveries.groupby("treaty_id")["recovery"].sum().reset_index()
                    by_treaty = by_treaty.merge(
                        treaty_defs[["treaty_id", "type", "currency", "retention", "layer_limit", "share"]],
                        on="treaty_id", how="left",
                    ).sort_values("recovery", ascending=False)
                    by_treaty.columns = ["Treaty ID", "Recovery", "Type", "Currency", "Retention", "Limit", "Share"]
                    c1, c2 = st.columns([1, 1])
                    with c1:
                        st.dataframe(by_treaty, use_container_width=True, hide_index=True)
                    with c2:
                        st.bar_chart(by_treaty.set_index("Treaty ID")["Recovery"])
                else:
                    st.caption("No recoveries recorded for this run.")

                st.markdown("##### Loss by business unit (GLOB allocation)")
                if len(bu_split):
                    by_bu = bu_split.groupby("bu")["loss_amount"].sum().sort_values(ascending=False)
                    st.bar_chart(by_bu)
                else:
                    st.caption("No GLOB/BU split recorded for this run.")

                st.markdown("##### Loss by peril and region")
                if len(elt):
                    joined = plt_adj.merge(elt[["event_id", "peril", "region"]], on="event_id", how="left")
                    pc1, pc2 = st.columns(2)
                    with pc1:
                        st.caption("By peril")
                        st.bar_chart(joined.groupby("peril")["loss_amount"].sum().sort_values(ascending=False))
                    with pc2:
                        st.caption("By region")
                        st.bar_chart(joined.groupby("region")["loss_amount"].sum().sort_values(ascending=False))

                st.markdown("##### Exceedance curve (OEP) — gross vs. net")
                year_gross = plt_adj.groupby("year_id")["loss_amount"].sum()
                year_ceded = recoveries.groupby("year_id")["recovery"].sum() if len(recoveries) else pd.Series(dtype=float)
                year_net = (year_gross - year_ceded.reindex(year_gross.index, fill_value=0.0))
                gross_sorted = year_gross.sort_values(ascending=False)
                net_sorted = year_net.sort_values(ascending=False)
                rp_rows = []
                for rp in [10, 50, 100, 250, 500]:
                    if rp > num_years:
                        continue
                    rank = max(1, round(num_years / rp))
                    rp_rows.append({
                        "Return period": f"1-in-{rp}",
                        "Gross loss": gross_sorted.iloc[rank - 1],
                        "Net loss": net_sorted.iloc[rank - 1],
                    })
                if rp_rows:
                    st.dataframe(pd.DataFrame(rp_rows), use_container_width=True, hide_index=True)
                else:
                    st.caption(f"Need more than {num_years} simulated years for standard return periods.")

                st.markdown("##### Tail Value at Risk (TVaR) contribution")
                tail_pct = st.slider("Tail (worst % of simulated years)", 1, 20, 5, key="tvar_pct")
                tail_n = max(1, round(num_years * tail_pct / 100))
                tail_years = year_gross.sort_values(ascending=False).head(tail_n).index
                tv1, tv2 = st.columns(2)
                with tv1:
                    st.caption(f"By business unit, worst {tail_pct}% of years")
                    if len(bu_split):
                        tail_bu = bu_split[bu_split["year_id"].isin(tail_years)].groupby("bu")["loss_amount"].sum()
                        st.bar_chart(tail_bu.sort_values(ascending=False))
                with tv2:
                    st.caption(f"By treaty, worst {tail_pct}% of years")
                    if len(recoveries):
                        tail_rec = recoveries[recoveries["year_id"].isin(tail_years)].groupby("treaty_id")["recovery"].sum()
                        st.bar_chart(tail_rec.sort_values(ascending=False))

        # ===================================================== Technical Detail
        with tech_tab:
            st.markdown("##### Run metadata")
            meta = {
                "run_id": run_id,
                "seed": int(run_log["seed"].iloc[0]) if len(run_log) else None,
                "input_hash": run_log["input_hash"].iloc[0][:16] + "…" if len(run_log) else None,
                "created_at": str(run_log["created_at"].iloc[0]) if len(run_log) else None,
            }
            if len(this_request):
                r = this_request.iloc[0]
                meta.update({
                    "run_name": r["run_name"], "requested_by": r["requested_by"],
                    "submitted_at": str(r["submitted_at"]), "num_years": int(r["num_years"]) if pd.notna(r["num_years"]) else None,
                    "severity_distribution": r["severity_distribution"], "status": r["status"],
                })
            st.json(meta)

            st.markdown("##### Pipeline volumetrics (rows written per stage, this run)")
            stage_counts = {
                "LANDING.ELT_RAW": row_count("LANDING", "ELT_RAW", run_id),
                "STAGING.ELT": row_count("STAGING", "ELT", run_id),
                "SIMULATION.PLT": row_count("SIMULATION", "PLT", run_id),
                "SIMULATION.PLT_ADJUSTED": row_count("SIMULATION", "PLT_ADJUSTED", run_id),
                "SIMULATION.PLT_BU_SPLIT": row_count("SIMULATION", "PLT_BU_SPLIT", run_id),
                "PRODUCTION.RECOVERIES": row_count("PRODUCTION", "RECOVERIES", run_id),
            }
            st.bar_chart(pd.Series(stage_counts))
            st.dataframe(
                pd.DataFrame(stage_counts.items(), columns=["Stage", "Row count"]),
                use_container_width=True, hide_index=True,
            )

            st.markdown("##### Control totals (AUDIT.CONTROL_TOTALS)")
            control_totals = pull("AUDIT", "CONTROL_TOTALS", run_id)
            if len(control_totals):
                st.dataframe(control_totals, use_container_width=True, hide_index=True)
            else:
                st.caption("No control totals recorded for this run.")

            st.markdown("##### Loading-factor diagnostics (AUDIT.LOADING_FACTORS_USED)")
            loading_used = pull("AUDIT", "LOADING_FACTORS_USED", run_id)
            if len(loading_used):
                lc1, lc2 = st.columns([1, 1])
                with lc1:
                    st.metric("Avg factor applied", f"{loading_used['factor'].mean():.3f}")
                    st.metric("Min / Max factor", f"{loading_used['factor'].min():.3f} / {loading_used['factor'].max():.3f}")
                with lc2:
                    st.caption("Fallback level used (how specific a match each event got)")
                    st.bar_chart(loading_used["loading_fallback_level"].value_counts())
            else:
                st.caption("Not recorded for this run (ran before AUDIT.LOADING_FACTORS_USED was wired up).")

            st.markdown("##### Post-sim adjustment log (AUDIT.ADJUSTMENT_LOG)")
            adj_log = pull("AUDIT", "ADJUSTMENT_LOG", run_id)
            if len(adj_log):
                ac1, ac2, ac3 = st.columns(3)
                ac1.metric("Original total", f"{adj_log['original_loss_amount'].sum():,.0f}")
                ac2.metric("Adjusted total", f"{adj_log['adjusted_loss_amount'].sum():,.0f}")
                ac3.metric("Multiplier", f"{adj_log['multiplier'].iloc[0]:.3f}")
                st.caption(f"Reason: {adj_log['reason_code'].iloc[0]} — Approver: {adj_log['approver'].iloc[0]}")
            else:
                st.caption("No adjustment applied for this run (pass-through).")

            st.markdown("##### Stage timings")
            if (st.session_state.last_run_summary
                    and st.session_state.last_run_summary.get("run_id") == run_id
                    and "stage_timings" in st.session_state.last_run_summary):
                timings = st.session_state.last_run_summary["stage_timings"]
                st.bar_chart(pd.Series(timings))
                st.caption(f"Total pipeline wall-clock time: {st.session_state.last_run_summary['total_seconds']:.1f}s")
            else:
                st.caption(
                    "Only captured for the run just executed in this browser session — "
                    "not persisted, so historical runs don't show it here."
                )

            st.markdown("##### Recent Oasis LMF on SPCS jobs (illustrative, not run_id-scoped)")
            oasis_tables = session.sql("SHOW TABLES LIKE 'OASIS_SPCS_RUNS' IN SCHEMA AUDIT").collect()
            if oasis_tables:
                recent_oasis = session.table("AUDIT.OASIS_SPCS_RUNS").to_pandas().tail(5)
                if len(recent_oasis):
                    st.dataframe(recent_oasis, use_container_width=True, hide_index=True)
                else:
                    st.caption("No Oasis SPCS jobs have run yet.")

# ---- Back / Next ----

if current <= len(STEPS):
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
