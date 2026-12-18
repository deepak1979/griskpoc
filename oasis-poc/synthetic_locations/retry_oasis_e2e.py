import io
import sys

from snowflake.snowpark import Session

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="backslashreplace")
sys.path.insert(0, "C:/Users/deepa/projects/chubb-grisk-poc/ui/streamlit_spcs")
from pipeline_snowpark import run_oasis_e2e_spcs_job  # noqa: E402

RUN_ID = "e2e-proof-c6b33f80"

session = Session.builder.config("connection_name", "chubb_grisk").create()
result = run_oasis_e2e_spcs_job(session, RUN_ID, log=print)
print("elapsed:", result["elapsed_seconds"])
print(result["run_summary"])

proof = session.sql(f"""
    SELECT
        (SELECT COUNT(*) FROM GRISK_POC.LANDING.ELT_RAW WHERE RUN_ID = '{RUN_ID}') AS project_elt_rows,
        (SELECT COUNT(*) FROM GRISK_POC.PRODUCTION.RECOVERIES WHERE RUN_ID = '{RUN_ID}') AS project_recovery_rows,
        (SELECT COUNT(*) FROM GRISK_POC.AUDIT.OASIS_E2E_RUNS WHERE RUN_ID = '{RUN_ID}') AS oasis_run_rows,
        (SELECT COUNT(*) FROM GRISK_POC.PRODUCTION.OASIS_E2E_EVENT_LOSSES WHERE RUN_ID = '{RUN_ID}') AS oasis_event_rows
""").collect()
print(proof)
session.close()
