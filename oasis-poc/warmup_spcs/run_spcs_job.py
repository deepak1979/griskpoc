"""Runs the real Oasis LMF pipeline (oasis-warmup-spcs image) as an SPCS job
service on GRISK_POC_POOL, then prints status/logs."""
import time
import snowflake.connector

JOB_NAME = "GRISK_POC.CONTAINERS.OASIS_WARMUP_JOB"
IMAGE = "/grisk_poc/containers/warmup_repo/oasis-warmup-spcs:latest"

SPEC = f"""
spec:
  containers:
  - name: oasis-warmup
    image: {IMAGE}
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

print("--- executing job service ---")
start = time.time()
cur.execute(f"""
    EXECUTE JOB SERVICE
      IN COMPUTE POOL GRISK_POC_POOL
      NAME = {JOB_NAME}
      FROM SPECIFICATION $${SPEC}$$
""")
for row in cur.fetchall():
    print(row)
print(f"job call returned after {time.time() - start:.1f}s")

print("--- service status ---")
cur.execute(f"CALL SYSTEM$GET_SERVICE_STATUS('{JOB_NAME}')")
for row in cur.fetchall():
    print(row)

print("--- container logs ---")
cur.execute(f"SELECT SYSTEM$GET_SERVICE_LOGS('{JOB_NAME}', '0', 'oasis-warmup')")
for row in cur.fetchall():
    print(row[0])

conn.close()
