"""
Standalone proof that the Oasis E2E demo scenario actually works end to
end under one shared run_id - exercises the exact same
pipeline_snowpark.run_pipeline() / run_oasis_e2e_spcs_job() functions the
wizard UI calls, just from a script instead of Streamlit, so this can run
without driving a browser.
"""
import io
import sys
import uuid

import pandas as pd
from snowflake.snowpark import Session

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="backslashreplace")

sys.path.insert(0, "C:/Users/deepa/projects/chubb-grisk-poc/ui/streamlit_spcs")
from pipeline_snowpark import run_pipeline, run_oasis_e2e_spcs_job  # noqa: E402

DATA_DIR = "C:/Users/deepa/projects/chubb-grisk-poc/oasis-poc/piwind_e2e_demo_data"

session = Session.builder.config("connection_name", "chubb_grisk").create()

run_id = f"e2e-proof-{uuid.uuid4().hex[:8]}"
print(f"run_id = {run_id}")

exposure_df = pd.read_csv(f"{DATA_DIR}/piwind_e2e_elt.csv")
loading_df = pd.read_csv(f"{DATA_DIR}/piwind_e2e_loading_factors.csv")
glob_df = pd.read_csv(f"{DATA_DIR}/piwind_e2e_glob_fractions.csv")
treaty_df = pd.read_csv(f"{DATA_DIR}/piwind_e2e_treaties.csv")

params = {
    "treaty_currency": "GBP",
    "as_of_date": "2026-12-13",
    "num_years": 1000,
    "seed": 42,
    "severity_distribution": "gamma",
    "apply_adjustment": False,
    "adj_multiplier": 1.0,
    "adj_reason_code": "e2e_proof",
    "adj_approver": "e2e_proof_script",
}

print("--- running this project's own pipeline (run_pipeline) ---")
summary = run_pipeline(session, run_id, exposure_df, loading_df, glob_df, treaty_df, params, log=print)
session.sql("COMMIT").collect()
print("project pipeline summary:", summary)

print("--- running Oasis's real engine for the SAME run_id (run_oasis_e2e_spcs_job) ---")
oasis_result = run_oasis_e2e_spcs_job(session, run_id, log=print)
print("elapsed:", oasis_result["elapsed_seconds"])
print(oasis_result["run_summary"])

print("--- proof: both sides joinable on RUN_ID ---")
proof = session.sql(f"""
    SELECT
        (SELECT COUNT(*) FROM GRISK_POC.LANDING.ELT_RAW WHERE RUN_ID = '{run_id}') AS project_elt_rows,
        (SELECT COUNT(*) FROM GRISK_POC.PRODUCTION.RECOVERIES WHERE RUN_ID = '{run_id}') AS project_recovery_rows,
        (SELECT COUNT(*) FROM GRISK_POC.AUDIT.OASIS_E2E_RUNS WHERE RUN_ID = '{run_id}') AS oasis_run_rows,
        (SELECT COUNT(*) FROM GRISK_POC.PRODUCTION.OASIS_E2E_EVENT_LOSSES WHERE RUN_ID = '{run_id}') AS oasis_event_rows
""").collect()
print(proof)

session.close()
