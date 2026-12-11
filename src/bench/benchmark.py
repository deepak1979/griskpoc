import time

import pandas as pd
from snowflake.snowpark import Session

from src.synth.elt import generate_elt
from src.synth.treaties import generate_treaties
from src.simulate.engine import simulate_elt_to_plt
from src.treaty.dispatch import apply_treaty
from src.treaty.sql_xl import run_sql_xl_with_reinstatements
from src.treaty.snowpark_xl import (
    register_xl_reinstatement_udtf, apply_registered_xl_udtf,
    upload_plt, apply_registered_xl_udtf_on_upload,
)

# Standard Snowflake credit-per-hour rate by warehouse size (Standard
# edition, on-demand) - used only to ESTIMATE compute cost from a measured
# wall-clock duration, not read from actual historical billing (Snowflake's
# ACCOUNT_USAGE views lag by tens of minutes, too slow for a same-run
# benchmark report).
WAREHOUSE_CREDITS_PER_HOUR = {
    "X-Small": 1, "Small": 2, "Medium": 4, "Large": 8,
    "X-Large": 16, "2X-Large": 32, "3X-Large": 64, "4X-Large": 128,
}


def get_warehouse_size(session: Session, warehouse: str) -> str:
    rows = session.sql(f"SHOW WAREHOUSES LIKE '{warehouse}'").collect()
    return rows[0]["size"]


def estimate_credits(seconds: float, warehouse_size: str) -> float:
    rate = WAREHOUSE_CREDITS_PER_HOUR[warehouse_size]
    return rate * (seconds / 3600.0)


def run_benchmark(
    session: Session,
    num_events: int,
    num_years: int,
    num_treaties: int,
    seed: int = 1,
    warehouse: str = "COMPUTE_WH",
) -> dict:
    """Small-scale timing comparison for SQL (local closed-form reference)
    vs the real Snowpark UDTF, for the XL-with-reinstatement treaties among
    `num_treaties` synthetic treaties (QS/AGG are a single trivial SQL
    statement regardless of engine, so the SQL-vs-Snowpark-UDTF question is
    only meaningful for XL - see docs/decisions.md). Returns raw measured
    numbers; extrapolate_to_target() scales them to the guide's 100K-year
    target.
    """
    elt = generate_elt(seed=seed, num_events=num_events, perils=["Wind", "Flood", "Quake"],
                        regions=["NA_East", "NA_West", "NA_Gulf"])
    plt = simulate_elt_to_plt(elt, seed=seed, num_years=num_years)
    treaties = generate_treaties(seed=seed, num_treaties=num_treaties)
    xl_treaties = treaties[treaties["type"] == "XL"]

    # --- local SQL (DuckDB) reference: all 50 treaties, every type ---
    t0 = time.perf_counter()
    for _, treaty in treaties.iterrows():
        apply_treaty(plt, treaty)
    local_all_treaties_seconds = time.perf_counter() - t0

    # --- local SQL (DuckDB), XL subset only (fair comparison basis) ---
    t0 = time.perf_counter()
    for _, treaty in xl_treaties.iterrows():
        run_sql_xl_with_reinstatements(
            plt, treaty["retention"], treaty["limit"], treaty["num_reinstatements"],
            treaty["reinstatement_rate"], treaty["premium"],
        )
    local_xl_only_seconds = time.perf_counter() - t0

    # --- Snowpark UDTF, XL subset, NAIVE: re-register + re-upload the PLT
    # for every treaty call (what apply_registered_xl_udtf's convenience
    # wrapper does if you call it once per treaty) ---
    xl_udtf = register_xl_reinstatement_udtf(session)
    t0 = time.perf_counter()
    for _, treaty in xl_treaties.iterrows():
        apply_registered_xl_udtf(
            xl_udtf, session, plt, treaty["retention"], treaty["limit"],
            treaty["num_reinstatements"], treaty["reinstatement_rate"], treaty["premium"],
        )
    snowpark_xl_naive_seconds = time.perf_counter() - t0

    # --- Snowpark UDTF, XL subset, OPTIMISED: upload the PLT once, reuse
    # the already-registered UDTF and the already-uploaded data for every
    # treaty call ---
    input_df = upload_plt(session, plt)
    t0 = time.perf_counter()
    for _, treaty in xl_treaties.iterrows():
        apply_registered_xl_udtf_on_upload(
            xl_udtf, input_df, treaty["retention"], treaty["limit"],
            treaty["num_reinstatements"], treaty["reinstatement_rate"], treaty["premium"],
        )
    snowpark_xl_optimised_seconds = time.perf_counter() - t0

    warehouse_size = get_warehouse_size(session, warehouse)

    return {
        "num_events": num_events,
        "num_years": num_years,
        "num_treaties": num_treaties,
        "num_xl_treaties": len(xl_treaties),
        "local_all_treaties_seconds": local_all_treaties_seconds,
        "local_xl_only_seconds": local_xl_only_seconds,
        "snowpark_xl_naive_seconds": snowpark_xl_naive_seconds,
        "snowpark_xl_optimised_seconds": snowpark_xl_optimised_seconds,
        "warehouse_size": warehouse_size,
        "estimated_credits_local_run": 0.0,  # local compute, not billed
        "estimated_credits_snowpark_optimised_run": estimate_credits(snowpark_xl_optimised_seconds, warehouse_size),
    }


def extrapolate_to_target(measured_seconds: float, measured_years: int, target_years: int = 100_000) -> float:
    """Linear extrapolation - ASSUMPTION: runtime scales linearly with
    simulated years. Reasonable for the vectorised closed-form SQL/Python
    paths (each year's work is independent, O(1) per year once sorted);
    less certain for the Snowpark UDTF path at real scale, where warehouse
    I/O, spillage and partition-pruning effects only show up at larger data
    volumes and are NOT captured by a small-scale linear projection - see
    docs/decisions.md's caveats before using this number in the RFP."""
    return measured_seconds * (target_years / measured_years)
