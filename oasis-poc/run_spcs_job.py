"""Runs the pushed oasislmf image as an SPCS job service and reports status/logs.

Step 12's SPCS option (CLAUDE.md): package the engine as a linux/amd64 Docker
image, push it to a Snowflake image repository, run it as a job service on a
compute pool. This script does the "run it as a job service" and "verify"
parts against the resources already created: compute pool GRISK_POC_POOL and
image grisk_poc/containers/oasis_repo/oasislmf:latest.
"""
import time
import snowflake.connector

JOB_NAME = "GRISK_POC.CONTAINERS.OASIS_TEST_JOB"
SPEC = """
spec:
  containers:
  - name: oasis-test
    image: /grisk_poc/containers/oasis_repo/oasislmf:latest
    resources:
      requests:
        cpu: 0.5
        memory: 1Gi
      limits:
        cpu: 1
        memory: 2Gi
"""

conn = snowflake.connector.connect(connection_name="chubb_grisk")
cur = conn.cursor()

print("--- resuming compute pool (no-op if already running) ---")
cur.execute("ALTER COMPUTE POOL GRISK_POC_POOL RESUME IF SUSPENDED")
print(cur.fetchall())

print("--- executing job service ---")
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
cur.execute(f"SELECT SYSTEM$GET_SERVICE_LOGS('{JOB_NAME}', '0', 'oasis-test')")
for row in cur.fetchall():
    print(row[0])

conn.close()
