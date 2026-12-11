"""Runs the elt-to-plt image as an SPCS job service: reads ELT from
GRISK_POC.STAGING.ELT_LOADED, simulates a PLT, writes it to
GRISK_POC.SIMULATION.PLT_SPCS_TEST, and prints the container's own logs
(which carry the read/simulate/write timings)."""
import sys
import time
import snowflake.connector

JOB_NAME = "GRISK_POC.CONTAINERS.ELT_TO_PLT_JOB"
IMAGE = "/grisk_poc/containers/elt_to_plt_repo/oasis-elt-to-plt:latest"

elt_run_id = sys.argv[1] if len(sys.argv) > 1 else "demo-75dc291a"
num_years = sys.argv[2] if len(sys.argv) > 2 else "1000"

SPEC = f"""
spec:
  containers:
  - name: elt-to-plt
    image: {IMAGE}
    env:
      ELT_RUN_ID: "{elt_run_id}"
      SIM_NUM_YEARS: "{num_years}"
      SIM_SEED: "42"
    resources:
      requests:
        cpu: 1
        memory: 2Gi
      limits:
        cpu: 2
        memory: 4Gi
"""

conn = snowflake.connector.connect(connection_name="chubb_grisk")
cur = conn.cursor()

print("--- resuming compute pool ---")
cur.execute("ALTER COMPUTE POOL GRISK_POC_POOL RESUME IF SUSPENDED")
print(cur.fetchall())

print(f"--- executing job service (elt_run_id={elt_run_id}, num_years={num_years}) ---")
start = time.time()
cur.execute(
    f"""
    EXECUTE JOB SERVICE
      IN COMPUTE POOL GRISK_POC_POOL
      NAME = {JOB_NAME}
      FROM SPECIFICATION $${SPEC}$$
    """
)
for row in cur.fetchall():
    print(row)
print(f"job call returned after {time.time() - start:.1f}s")

print("--- service status ---")
cur.execute(f"CALL SYSTEM$GET_SERVICE_STATUS('{JOB_NAME}')")
for row in cur.fetchall():
    print(row)

print("--- container logs ---")
cur.execute(f"SELECT SYSTEM$GET_SERVICE_LOGS('{JOB_NAME}', '0', 'elt-to-plt')")
for row in cur.fetchall():
    print(row[0])

conn.close()
