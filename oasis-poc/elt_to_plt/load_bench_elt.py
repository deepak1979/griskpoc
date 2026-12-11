"""Generates a synthetic ELT at a given scale and loads it into
GRISK_POC.STAGING.ELT_LOADED under a dedicated run_id, so the SPCS-vs-Snowpark
comparison can be re-run at a larger raw-event count than the small demo run.

Usage: python oasis-poc/elt_to_plt/load_bench_elt.py <num_events> <run_id>
"""
import sys

import snowflake.connector
from snowflake.connector.pandas_tools import write_pandas

sys.path.insert(0, ".")
from src.synth.elt import generate_elt

num_events = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
run_id = sys.argv[2] if len(sys.argv) > 2 else "bench-1000ev"

elt = generate_elt(
    seed=42, num_events=num_events,
    perils=["Wind", "Flood", "Quake"], regions=["NA_East", "NA_West", "NA_Gulf"],
)
elt["factor"] = 1.0
elt["loading_fallback_level"] = "raw_synthetic"
elt["run_id"] = run_id
elt.columns = [c.upper() for c in elt.columns]

conn = snowflake.connector.connect(connection_name="chubb_grisk")
cur = conn.cursor()
cur.execute("DELETE FROM GRISK_POC.STAGING.ELT_LOADED WHERE RUN_ID = %s", (run_id,))
success, nchunks, nrows, _ = write_pandas(conn, elt, "ELT_LOADED", database="GRISK_POC", schema="STAGING")
print(f"loaded {nrows} ELT rows under run_id={run_id} (success={success})")
conn.close()
