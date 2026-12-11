"""Step 12 SPCS-vs-Snowpark comparison, read/write side: runs the exact same
ELT->PLT work the SPCS job service does (oasis-poc/elt_to_plt), but as a
Snowpark Python stored procedure executing on a warehouse instead of a
container on a compute pool. Same ELT run_id, same seed, same num_years, and
literally the same simulation code (src/simulate/engine.py, uploaded as an
`imports=` dependency) - the only thing that differs is where the Python
runs, so the timings are a fair apples-to-apples comparison.

Usage: python -m src.bench.run_snowpark_elt_to_plt [elt_run_id] [num_years]
"""
import json
import sys
import time

from snowflake.snowpark import Session

DATABASE = "GRISK_POC"
ELT_SCHEMA = "STAGING"
ELT_TABLE = "ELT_LOADED"
PLT_SCHEMA = "SIMULATION"
PLT_TABLE = "PLT_SNOWPARK_TEST"
ENGINE_PATH = "src/simulate/engine.py"


def elt_to_plt_handler(session: Session, elt_run_id: str, seed: int, num_years: int, out_run_id: str) -> str:
    """Runs server-side inside the stored procedure's Python sandbox."""
    import time as _time
    from engine import simulate_elt_to_plt

    t0 = _time.time()
    elt = session.table(f"{DATABASE}.{ELT_SCHEMA}.{ELT_TABLE}").filter(
        f"run_id = '{elt_run_id}'"
    ).to_pandas()
    elt.columns = [c.lower() for c in elt.columns]
    read_seconds = _time.time() - t0
    if elt.empty:
        raise ValueError(f"no ELT rows found for run_id={elt_run_id}")

    t0 = _time.time()
    plt = simulate_elt_to_plt(elt, seed=seed, num_years=num_years)
    sim_seconds = _time.time() - t0

    plt["run_id"] = out_run_id
    plt = plt.astype({"year_id": "int64", "event_id": "int64", "event_seq": "int64"})
    plt.columns = [c.upper() for c in plt.columns]

    qualified = f"{DATABASE}.{PLT_SCHEMA}.{PLT_TABLE}"
    session.sql(f"""
        CREATE TABLE IF NOT EXISTS {qualified} (
            YEAR_ID NUMBER, EVENT_ID NUMBER, LOSS_AMOUNT FLOAT,
            EVENT_SEQ NUMBER, RUN_ID VARCHAR
        )
    """).collect()
    session.sql(f"DELETE FROM {qualified} WHERE RUN_ID = '{out_run_id}'").collect()

    t0 = _time.time()
    session.write_pandas(
        plt, PLT_TABLE, database=DATABASE, schema=PLT_SCHEMA,
        auto_create_table=False, overwrite=False,
    )
    write_seconds = _time.time() - t0

    return json.dumps({
        "elt_rows": len(elt),
        "plt_rows": len(plt),
        "read_seconds": round(read_seconds, 3),
        "sim_seconds": round(sim_seconds, 3),
        "write_seconds": round(write_seconds, 3),
    })


def main() -> None:
    elt_run_id = sys.argv[1] if len(sys.argv) > 1 else "demo-75dc291a"
    num_years = int(sys.argv[2]) if len(sys.argv) > 2 else 1000
    seed = 42
    out_run_id = f"{elt_run_id}-snowpark"

    session = Session.builder.config("connection_name", "chubb_grisk").create()

    print("--- registering stored procedure ---")
    sproc = session.sproc.register(
        elt_to_plt_handler,
        name="elt_to_plt_sproc",
        is_permanent=False,
        packages=["snowflake-snowpark-python", "pandas", "numpy", "pyarrow"],
        imports=[ENGINE_PATH],
        replace=True,
    )

    warehouse_size = session.sql("SHOW WAREHOUSES LIKE 'COMPUTE_WH'").collect()[0]["size"]
    print(f"warehouse: COMPUTE_WH ({warehouse_size})")

    print(f"--- calling sproc (elt_run_id={elt_run_id}, num_years={num_years}) ---")
    t0 = time.time()
    result = json.loads(sproc(elt_run_id, seed, num_years, out_run_id))
    total_seconds = time.time() - t0

    print(f"server-side read:  {result['read_seconds']:.3f}s ({result['elt_rows']} ELT rows)")
    print(f"server-side sim:   {result['sim_seconds']:.3f}s ({result['plt_rows']} PLT rows)")
    print(f"server-side write: {result['write_seconds']:.3f}s")
    print(f"total client-observed wall time (incl. sproc call overhead): {total_seconds:.1f}s")

    count, total_loss = session.sql(
        f"SELECT COUNT(*), SUM(LOSS_AMOUNT) FROM {PLT_SCHEMA}.{PLT_TABLE} WHERE RUN_ID = '{out_run_id}'"
    ).collect()[0]
    print(f"--- verification: {count} rows in table, total simulated loss = {total_loss:,.2f} ---")

    session.close()


if __name__ == "__main__":
    main()
