"""
Same as write_results.py (see that file's docstring for the full mechanism),
but for the "Oasis E2E" demo scenario: a synthetic exposure book built to
live genuinely inside PiWind's own modeled coverage area (see
oasis-poc/synthetic_locations/generate_piwind_locations.py), rather than
PiWind's own bundled 10-location fixture.

Key difference from write_results.py: RUN_ID here is NOT self-generated.
It is always the wizard's own run_id, passed in via the OASIS_RUN_ID env var
(set by run_oasis_e2e_spcs_job() in pipeline_snowpark.py) - this is what
makes AUDIT.OASIS_E2E_RUNS / PRODUCTION.OASIS_E2E_EVENT_LOSSES genuinely
joinable to LANDING.ELT_RAW on RUN_ID, not just on EVENT_ID like the
piwind_elt.csv / AUDIT.OASIS_REAL_RUNS scenario.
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
    # No random fallback here on purpose - this scenario's whole point is a
    # real RUN_ID foreign key back to the wizard run that uploaded the
    # matching piwind_e2e_elt.csv etc. A missing OASIS_RUN_ID is a wiring bug.
    run_id = os.environ.get("OASIS_RUN_ID")
    if not run_id:
        raise RuntimeError("OASIS_RUN_ID env var not set - this job must be launched with the wizard's own run_id")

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
            INSERT INTO GRISK_POC.AUDIT.OASIS_E2E_RUNS
                (RUN_ID, MODEL_NAME, NUM_EVENTS, GUL_TOTAL, IL_TOTAL, RI_TOTAL,
                 CEDED_TOTAL, ELAPSED_SECONDS, STATUS, ERROR_MESSAGE)
            SELECT %s, %s, %s, %s, %s, %s, %s, %s, %s, NULL
            """,
            (run_id, "PiWind-E2E", num_events, gul_total, il_total, ri_total,
             ceded_total, elapsed, "COMPLETE"),
        )

        rows = [
            (run_id, int(r.event_id), float(r.gul_mean_loss), float(r.il_mean_loss), float(r.ri_mean_loss))
            for r in merged.itertuples(index=False)
        ]
        cur.executemany(
            """
            INSERT INTO GRISK_POC.PRODUCTION.OASIS_E2E_EVENT_LOSSES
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
                INSERT INTO GRISK_POC.AUDIT.OASIS_E2E_RUNS
                    (RUN_ID, MODEL_NAME, STATUS, ERROR_MESSAGE)
                SELECT %s, %s, %s, %s
                """,
                (run_id, "PiWind-E2E", "FAILED", str(e)[:4000]),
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
