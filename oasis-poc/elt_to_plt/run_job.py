"""Runs inside the SPCS job service container: reads an ELT from Snowflake,
runs this project's ELT->PLT Monte Carlo (engine.py, same logic as
src/simulate/engine.py), and writes the resulting PLT back to Snowflake.

Note on Oasis LMF: this does NOT call oasislmf's own ground-up-loss Monte
Carlo (gulmc). gulmc simulates from exposure + hazard/vulnerability data
keyed by areaperil_id (see getmodel/footprint.py) - this project's ELT is
portfolio-level (annual_rate, mean/std loss per event) and has no
areaperil/hazard layer, so gulmc has nothing to key off. The container image
still carries the oasislmf package (this is the same image pushed earlier),
but the simulation step itself is this project's own custom engine, per the
CLAUDE.md Step 6 approach.

Auth: SPCS injects a short-lived OAuth token for the service's owning role
at /snowflake/session/token, plus SNOWFLAKE_ACCOUNT/SNOWFLAKE_HOST env vars
- no password or key is baked into the image.
"""
import os
import time

import pandas as pd
import snowflake.connector
from snowflake.connector.pandas_tools import write_pandas

DATABASE = "GRISK_POC"
ELT_SCHEMA = "STAGING"
ELT_TABLE = "ELT_LOADED"
PLT_SCHEMA = "SIMULATION"
PLT_TABLE = "PLT_SPCS_TEST"
TOKEN_PATH = "/snowflake/session/token"


def connect() -> snowflake.connector.SnowflakeConnection:
    with open(TOKEN_PATH) as f:
        token = f.read()
    return snowflake.connector.connect(
        host=os.environ["SNOWFLAKE_HOST"],
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        authenticator="oauth",
        token=token,
        warehouse=os.environ.get("SF_WAREHOUSE", "COMPUTE_WH"),
        database=DATABASE,
    )


def main() -> None:
    elt_run_id = os.environ.get("ELT_RUN_ID", "demo-75dc291a")
    seed = int(os.environ.get("SIM_SEED", "42"))
    num_years = int(os.environ.get("SIM_NUM_YEARS", "1000"))
    out_run_id = f"{elt_run_id}-spcs"

    conn = connect()
    cur = conn.cursor()

    print(f"--- reading ELT for run_id={elt_run_id} ---")
    t0 = time.time()
    cur.execute(
        f"SELECT * FROM {DATABASE}.{ELT_SCHEMA}.{ELT_TABLE} WHERE run_id = %s",
        (elt_run_id,),
    )
    elt = cur.fetch_pandas_all()
    elt.columns = [c.lower() for c in elt.columns]
    print(f"read {len(elt)} ELT rows in {time.time() - t0:.1f}s")
    if elt.empty:
        raise SystemExit(f"no ELT rows found for run_id={elt_run_id}")

    # local import so the connection/read error above surfaces first
    from engine import simulate_elt_to_plt

    print(f"--- simulating {num_years} years for {len(elt)} events (seed={seed}) ---")
    t0 = time.time()
    plt = simulate_elt_to_plt(elt, seed=seed, num_years=num_years)
    elapsed = time.time() - t0
    rate = f"{len(plt) / elapsed:.0f} rows/s" if elapsed > 0 else "n/a"
    print(f"simulated {len(plt)} PLT rows in {elapsed:.1f}s ({rate})")

    plt["run_id"] = out_run_id
    plt = plt.astype({"year_id": "int64", "event_id": "int64", "event_seq": "int64"})
    # write_pandas quotes identifiers as given; the target table's columns are
    # unquoted (hence stored uppercase), so the dataframe's columns must match.
    plt.columns = [c.upper() for c in plt.columns]

    cur.execute(f"USE SCHEMA {DATABASE}.{PLT_SCHEMA}")
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS {PLT_TABLE} (
            year_id NUMBER,
            event_id NUMBER,
            loss_amount FLOAT,
            event_seq NUMBER,
            run_id VARCHAR
        )
    """)
    cur.execute(f"DELETE FROM {PLT_TABLE} WHERE run_id = %s", (out_run_id,))

    print(f"--- writing {len(plt)} PLT rows to {PLT_SCHEMA}.{PLT_TABLE} (run_id={out_run_id}) ---")
    t0 = time.time()
    success, nchunks, nrows, _ = write_pandas(conn, plt, PLT_TABLE)
    print(f"write_pandas success={success} chunks={nchunks} rows={nrows} in {time.time() - t0:.1f}s")

    cur.execute(f"SELECT COUNT(*), SUM(loss_amount) FROM {PLT_TABLE} WHERE run_id = %s", (out_run_id,))
    count, total_loss = cur.fetchone()
    print(f"--- verification: {count} rows in table, total simulated loss = {total_loss:,.2f} ---")

    conn.close()


if __name__ == "__main__":
    main()
