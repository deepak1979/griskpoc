"""
Runs after `oasislmf model run` completes (see Dockerfile.piwind_real's CMD).

Finds the ORD "moment ELT" (melt) output files oasislmf just wrote
(gul/il/ri_S*_melt.csv - real per-event mean loss for Ground-Up Loss,
Insured Loss [post-policy], and net-of-Reinsurance loss), aggregates them,
and writes the result straight into Snowflake using this container's own
SPCS-injected OAuth token - the same "owner's-rights" pattern
ui/streamlit_spcs/app.py uses, just from a one-shot job instead of a
long-running service.

ASSUMPTION: SampleType == 1 (oasislmf's "numerical"/sample-based mean, as
opposed to SampleType 2's analytical mean) is used consistently for every
perspective - see docs/step12_benchmarks_and_pocs.md.
"""
import glob
import json
import os
import sys
import time
import traceback

import pandas as pd
import snowflake.connector

RUN_ROOT = "/home/worker/model/runs"


def find_output_dir() -> str:
    candidates = sorted(glob.glob(f"{RUN_ROOT}/losses-*/output"), key=os.path.getmtime)
    if not candidates:
        raise RuntimeError(f"No output directory found under {RUN_ROOT}")
    return candidates[-1]


def find_melt_csv(output_dir: str, perspective: str) -> str:
    matches = glob.glob(f"{output_dir}/{perspective}_S*_melt.csv")
    if not matches:
        raise RuntimeError(f"No {perspective}_S*_melt.csv found in {output_dir}")
    return matches[0]


def perspective_totals(output_dir: str, perspective: str) -> pd.DataFrame:
    path = find_melt_csv(output_dir, perspective)
    df = pd.read_csv(path)
    df = df[df["SampleType"] == 1]
    agg = df.groupby("EventId")["MeanLoss"].sum().reset_index()
    agg.columns = ["event_id", f"{perspective}_mean_loss"]
    return agg


def connect():
    with open("/snowflake/session/token") as f:
        token = f.read()
    return snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        host=os.environ["SNOWFLAKE_HOST"],
        authenticator="oauth",
        token=token,
        warehouse=os.environ.get("SNOWFLAKE_WAREHOUSE", "COMPUTE_WH"),
        database=os.environ.get("SNOWFLAKE_DATABASE", "GRISK_POC"),
        schema=os.environ.get("SNOWFLAKE_SCHEMA", "AUDIT"),
    )


def main():
    t0 = time.time()
    run_id = os.environ.get("OASIS_RUN_ID") or f"piwind-real-{time.strftime('%Y%m%d%H%M%S')}"
    conn = connect()
    cur = conn.cursor()
    try:
        output_dir = find_output_dir()
        print(f"Reading ORD outputs from {output_dir}")

        gul = perspective_totals(output_dir, "gul")
        il = perspective_totals(output_dir, "il")
        ri = perspective_totals(output_dir, "ri")

        merged = gul.merge(il, on="event_id", how="outer").merge(ri, on="event_id", how="outer").fillna(0.0)

        gul_total = float(merged["gul_mean_loss"].sum())
        il_total = float(merged["il_mean_loss"].sum())
        ri_total = float(merged["ri_mean_loss"].sum())
        ceded_total = il_total - ri_total
        num_events = int(len(merged))
        elapsed = time.time() - t0

        print(json.dumps({
            "run_id": run_id, "num_events": num_events, "gul_total": gul_total,
            "il_total": il_total, "ri_total": ri_total, "ceded_total": ceded_total,
        }, indent=2))

        cur.execute(
            """
            INSERT INTO GRISK_POC.AUDIT.OASIS_REAL_RUNS
                (RUN_ID, MODEL_NAME, NUM_EVENTS, GUL_TOTAL, IL_TOTAL, RI_TOTAL,
                 CEDED_TOTAL, ELAPSED_SECONDS, STATUS, ERROR_MESSAGE)
            SELECT %s, %s, %s, %s, %s, %s, %s, %s, %s, NULL
            """,
            (run_id, "PiWind", num_events, gul_total, il_total, ri_total,
             ceded_total, elapsed, "COMPLETE"),
        )

        rows = [
            (run_id, int(r.event_id), float(r.gul_mean_loss), float(r.il_mean_loss), float(r.ri_mean_loss))
            for r in merged.itertuples(index=False)
        ]
        cur.executemany(
            """
            INSERT INTO GRISK_POC.PRODUCTION.OASIS_REAL_EVENT_LOSSES
                (RUN_ID, EVENT_ID, GUL_MEAN_LOSS, IL_MEAN_LOSS, RI_MEAN_LOSS)
            VALUES (%s, %s, %s, %s, %s)
            """,
            rows,
        )
        conn.commit()
        print(f"Wrote run {run_id}: {num_events} events, "
              f"GUL={gul_total:,.0f} IL={il_total:,.0f} RI={ri_total:,.0f} Ceded={ceded_total:,.0f}")

    except Exception as e:
        traceback.print_exc()
        try:
            cur.execute(
                """
                INSERT INTO GRISK_POC.AUDIT.OASIS_REAL_RUNS
                    (RUN_ID, MODEL_NAME, STATUS, ERROR_MESSAGE)
                SELECT %s, %s, %s, %s
                """,
                (run_id, "PiWind", "FAILED", str(e)[:4000]),
            )
            conn.commit()
        except Exception:
            pass
        sys.exit(1)
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    main()
