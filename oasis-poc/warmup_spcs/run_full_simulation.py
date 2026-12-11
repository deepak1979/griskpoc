"""Runs inside an SPCS job service: executes Oasis LMF's REAL simulation
pipeline (evepy -> modelpy -> gulmc -> summarypy), on the model fixture
bundled in the oasislmf package, entirely on Snowflake's compute pool - not
on a laptop. Then repeats it with foreign (non-model) event IDs to show how
Oasis behaves when the event list doesn't match the footprint/vulnerability
data, which is the realistic Chubb-events-into-a-third-party-model scenario.

Writes one summary row per scenario to GRISK_POC.AUDIT.OASIS_SPCS_RUNS and
prints full detail to stdout (visible via SYSTEM$GET_SERVICE_LOGS).
"""
import json
import os
import shutil
import struct
import subprocess
import time
from pathlib import Path

import snowflake.connector

DATA = Path("/usr/local/lib/python3.11/site-packages/oasislmf/_data/warmup")
TOKEN_PATH = "/snowflake/session/token"
TABLE = "GRISK_POC.AUDIT.OASIS_SPCS_RUNS"


def connect():
    with open(TOKEN_PATH) as f:
        token = f.read()
    return snowflake.connector.connect(
        host=os.environ["SNOWFLAKE_HOST"],
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        authenticator="oauth",
        token=token,
        warehouse=os.environ.get("SF_WAREHOUSE", "COMPUTE_WH"),
    )


def setup_workspace(ws: Path, event_ids: list[int]) -> None:
    for rel in [
        "input/correlations.bin", "input/coverages.bin", "input/items.bin",
        "static/damage_bin_dict.bin", "static/footprint.bin", "static/footprint.idx",
        "static/vulnerability.bin", "summarypy/single_summary_set/gulsummaryxref.bin",
        "summarypy/single_summary_set/gul_summary_map.csv",
    ]:
        dst = ws / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DATA / rel, dst)
    events_path = ws / "input" / "events.bin"
    with open(events_path, "wb") as f:
        f.write(struct.pack(f"<{len(event_ids)}i", *event_ids))


def run_stage(cmd, stdin_bytes=None, cwd=None):
    # Numba JIT-compiles evepy/modelpy/gulmc on first call; this image was
    # never pre-warmed (see oasislmf's own warmup.py docstring: cold-start
    # can run 163-365s for a single stage), so give it generous headroom.
    return subprocess.run(cmd, input=stdin_bytes, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, cwd=cwd, timeout=420)


def run_scenario(scenario: str, event_ids: list[int]) -> dict:
    print(f"\n=== scenario={scenario} event_ids={event_ids} ===")
    t0 = time.time()
    ws = Path(f"/tmp/ws_{scenario}")
    if ws.exists():
        shutil.rmtree(ws)
    setup_workspace(ws, event_ids)

    r1 = run_stage(["evepy", "1", "1"], cwd=ws)
    print(f"evepy:   rc={r1.returncode} stdout_bytes={len(r1.stdout)} stderr={r1.stderr.decode()[:300]}")
    r2 = run_stage(["modelpy"], stdin_bytes=r1.stdout, cwd=ws)
    print(f"modelpy: rc={r2.returncode} stdout_bytes={len(r2.stdout)} stderr={r2.stderr.decode()[:300]}")
    r3 = run_stage(["gulmc", "-a1", "-S1", "-L0", "--ignore-correlation", "--random-generator=2"],
                    stdin_bytes=r2.stdout, cwd=ws)
    print(f"gulmc:   rc={r3.returncode} stdout_bytes={len(r3.stdout)} stderr={r3.stderr.decode()[:300]}")

    (ws / "gul.bin").write_bytes(r3.stdout)

    from oasislmf.pytools.summary.cli import manager
    summary_csv = ws / "gul_S1_summary.csv"
    manager.main(
        create_summarypy_files=False, low_memory=False, output_zeros=True,
        static_path=ws / "summarypy" / "single_summary_set",
        run_type="gul", files_in=[ws / "gul.bin"],
        summary_sets_output=["-1", str(summary_csv)], ext="csv",
    )
    csv_text = summary_csv.read_text()
    data_rows = [ln for ln in csv_text.strip().splitlines()[1:] if ln]
    print(f"summarypy CSV: {len(data_rows)} data rows")
    for ln in data_rows[:10]:
        print(f"  {ln}")

    elapsed = time.time() - t0
    return {
        "scenario": scenario,
        "event_ids": json.dumps(event_ids),
        "evepy_rc": r1.returncode, "modelpy_rc": r2.returncode, "gulmc_rc": r3.returncode,
        "modelpy_bytes": len(r2.stdout), "gulmc_bytes": len(r3.stdout),
        "summary_rows": len(data_rows),
        "elapsed_seconds": round(elapsed, 2),
        "sample_rows": "; ".join(data_rows[:5]),
    }


def main():
    results = [
        run_scenario("full_simulation_oasis_fixture", [1, 2, 3, 5]),
        run_scenario("foreign_portfolio_events", [10001, 10002, 10003, 10004, 10005]),
    ]

    conn = connect()
    cur = conn.cursor()
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS {TABLE} (
            RUN_TS TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP(),
            SCENARIO VARCHAR,
            EVENT_IDS VARCHAR,
            EVEPY_RC NUMBER, MODELPY_RC NUMBER, GULMC_RC NUMBER,
            MODELPY_BYTES NUMBER, GULMC_BYTES NUMBER,
            SUMMARY_ROWS NUMBER,
            ELAPSED_SECONDS FLOAT,
            SAMPLE_ROWS VARCHAR
        )
    """)
    for r in results:
        cur.execute(f"""
            INSERT INTO {TABLE}
            (SCENARIO, EVENT_IDS, EVEPY_RC, MODELPY_RC, GULMC_RC,
             MODELPY_BYTES, GULMC_BYTES, SUMMARY_ROWS, ELAPSED_SECONDS, SAMPLE_ROWS)
            SELECT %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
        """, (
            r["scenario"], r["event_ids"], r["evepy_rc"], r["modelpy_rc"], r["gulmc_rc"],
            r["modelpy_bytes"], r["gulmc_bytes"], r["summary_rows"], r["elapsed_seconds"], r["sample_rows"],
        ))
    conn.commit()
    print(f"\n--- wrote {len(results)} rows to {TABLE} ---")
    conn.close()


if __name__ == "__main__":
    main()
