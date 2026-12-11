"""End-to-end physical demo run: EXPOSURE data as the true input (not a
direct ELT), 10 perils / 5 regions, a 10-year simulation, and every stage's
output persisted into real Snowflake tables so the data can be physically
browsed before a UI is built on top of it.

Run directly:  python -m src.physical.run_demo
"""
import uuid

from snowflake.snowpark import Session

from src.config import load_config
from src.synth.reference_data import (
    peril_reference, region_reference, business_unit_reference,
    peril_codes, region_codes, business_unit_codes, treaty_reference, event_reference,
)
from src.synth.exposure import generate_exposure_data
from src.synth.elt_from_exposure import derive_elt_from_exposure
from src.synth.loading_factors import generate_loading_factor_matrix
from src.synth.glob_fractions import generate_glob_fractions
from src.synth.fx_rates import generate_fx_rates
from src.synth.treaties import generate_treaties

from src.loading.engine import apply_loading_factors
from src.glob.validator import validate_glob_fractions
from src.glob.allocator import allocate_glob_on_plt
from src.simulate.engine import simulate_elt_to_plt
from src.adjust.engine import apply_post_sim_adjustment
from src.treaty.dispatch import apply_treaty
from src.treaty.snowpark_xl import register_xl_reinstatement_udtf, upload_plt, apply_registered_xl_udtf_on_upload

from src.ingest.snowflake_backend import SnowflakeBackend
from src.ingest.pipeline import load_elt
from src.fx.snowflake_normaliser import SnowflakeFxNormaliser
from src.audit.lineage import SnowflakeLineageBackend, hash_dataframe
from src.physical.snowflake_physical import PhysicalDemoWriter

FALLBACK_LEVELS = ["bu_region_peril", "bu_peril", "region_peril", "peril_default"]


def run_physical_demo(
    run_id: str | None = None,
    num_locations: int | None = None,
    seed: int | None = None,
    log=print,
) -> dict:
    """`num_locations` and `seed` override config.yaml's physical_demo
    defaults - used by the dashboard's Admin tab to let a user spin up a
    fresh, differently-sized demo run on demand. `log` receives one string
    per progress message (defaults to printing; the Admin tab's backend
    passes a callback that appends to a job's in-memory log instead, since
    this whole function runs as a background job behind an HTTP endpoint)."""
    config = load_config()
    demo = config["physical_demo"]
    run_id = run_id or f"demo-{uuid.uuid4().hex[:8]}"
    seed = seed if seed is not None else demo["seed"]
    num_locations = num_locations if num_locations is not None else demo["num_locations"]
    summary = {"run_id": run_id}

    perils = peril_codes()
    regions = region_codes()
    bus = business_unit_codes()

    log(f"[{run_id}] Step 1 - exposure data + reference catalogs")
    exposure = generate_exposure_data(seed, num_locations, demo["max_perils_per_location"])
    elt = derive_elt_from_exposure(exposure, seed)
    event_ref = event_reference(elt)
    matrix = generate_loading_factor_matrix(seed, bus, regions, perils)
    glob_fractions = generate_glob_fractions(seed, perils, regions, bus)
    fx_rates = generate_fx_rates(seed, demo["currencies"], demo["as_of_date"], num_days=1,
                                  treaty_currency=demo["treaty_currency"])
    treaties = generate_treaties(seed, demo["num_treaties"], demo["treaty_currency"])
    treaty_ref = treaty_reference(treaties["treaty_id"].tolist(), seed)
    summary["exposure_rows"] = len(exposure)
    summary["elt_events"] = len(elt)

    writer = PhysicalDemoWriter(config)
    writer.ensure_tables()
    writer.write_peril_reference(peril_reference())
    writer.write_region_reference(region_reference())
    writer.write_business_unit_reference(business_unit_reference())
    writer.write_treaty_reference(treaty_ref)
    writer.write_exposure(exposure, run_id)
    writer.write_event_reference(event_ref, run_id)
    writer.write_loading_factor_matrix(matrix, run_id)
    writer.write_glob_fractions(glob_fractions, run_id)
    writer.write_treaty_definitions(treaties, run_id)

    log(f"[{run_id}] Step 2 - landing/staging load of the derived ELT, with control totals")
    ingest_backend = SnowflakeBackend(config)
    ingest_backend.ensure_tables()
    load_elt(elt, run_id=run_id, backend=ingest_backend)
    ingest_backend.close()

    log(f"[{run_id}] Step 3 - loading factor engine")
    validate_glob_fractions(glob_fractions, tolerance=config["glob"]["tolerance"])  # Step 4, fail-fast
    loaded_elt = apply_loading_factors(elt, matrix, FALLBACK_LEVELS)
    writer.write_loaded_elt(loaded_elt, run_id)
    summary["avg_loading_factor"] = float(loaded_elt["factor"].mean())

    log(f"[{run_id}] Step 5 - currency normalisation (in Snowflake)")
    fx_backend = SnowflakeFxNormaliser(config)
    fx_backend.ensure_tables()
    fx_backend.load_reference_data(fx_rates, demo["region_currency"])
    normalised = fx_backend.normalise(loaded_elt, run_id, demo["as_of_date"], demo["treaty_currency"])
    fx_backend.close()
    normalised.columns = [c.lower() for c in normalised.columns]

    log(f"[{run_id}] Step 6 - simulation ({demo['num_years']} years)")
    plt = simulate_elt_to_plt(normalised, seed, demo["num_years"])
    writer.write_plt(plt, run_id)
    summary["plt_rows"] = len(plt)

    log(f"[{run_id}] Step 7 - post-simulation adjustment")
    adj_cfg = demo["adjustment"]
    adjusted_plt, adjustment_log = apply_post_sim_adjustment(
        plt, adj_cfg["multiplier"], adj_cfg["reason_code"], adj_cfg["approver"], run_id
    )
    writer.write_plt_adjusted(adjusted_plt, run_id)
    writer.write_adjustment_log(adjustment_log, run_id)

    log(f"[{run_id}] Step 8 - GLOB allocation on the PLT")
    glob_split = allocate_glob_on_plt(
        adjusted_plt, elt[["event_id", "peril", "region"]], glob_fractions, tolerance=config["glob"]["tolerance"]
    )
    writer.write_plt_bu_split(glob_split, run_id)
    summary["plt_bu_split_rows"] = len(glob_split)

    log(f"[{run_id}] Step 9/10 - treaty application ({len(treaties)} treaties) + production write")
    lineage = SnowflakeLineageBackend(config)
    lineage.ensure_tables()
    lineage.write_run_log(run_id, seed, hash_dataframe(exposure))
    lineage.write_loading_factors_used(run_id, loaded_elt)

    session = Session.builder.configs({"connection_name": config["connection"]["name"]}).create()
    xl_udtf = register_xl_reinstatement_udtf(session)
    xl_input = upload_plt(session, adjusted_plt)

    recoveries_written = 0
    for _, treaty in treaties.iterrows():
        if treaty["type"] == "XL":
            result = apply_registered_xl_udtf_on_upload(
                xl_udtf, xl_input, treaty["retention"], treaty["limit"],
                treaty["num_reinstatements"], treaty["reinstatement_rate"], treaty["premium"],
            )
        else:
            result = apply_treaty(adjusted_plt, treaty)
            if treaty["type"] == "AGG":
                result = result.assign(event_id=0, event_seq=0)[["year_id", "event_id", "event_seq", "recovery"]]
        lineage.write_recoveries(run_id, int(treaty["treaty_id"]), result)
        recoveries_written += len(result)
    session.close()
    lineage.close()
    summary["recovery_rows"] = recoveries_written

    writer.close()
    log(f"[{run_id}] Done.")
    return summary


if __name__ == "__main__":
    import json
    print(json.dumps(run_physical_demo(), indent=2))
