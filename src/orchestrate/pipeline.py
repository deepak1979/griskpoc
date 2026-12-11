from dataclasses import dataclass, field

import pandas as pd

from src.synth.elt import generate_elt
from src.synth.loading_factors import generate_loading_factor_matrix
from src.synth.glob_fractions import generate_glob_fractions
from src.synth.fx_rates import generate_fx_rates
from src.ingest.duckdb_backend import DuckDBBackend
from src.ingest.pipeline import load_elt
from src.loading.engine import apply_loading_factors
from src.glob.validator import validate_glob_fractions
from src.fx.normaliser import normalise_to_treaty_currency
from src.simulate.engine import simulate_elt_to_plt
from src.adjust.engine import apply_post_sim_adjustment
from src.glob.allocator import allocate_glob_on_plt
from src.treaty.dispatch import apply_treaty
from src.audit.lineage import DuckDBLineageBackend, hash_dataframe


class PipelineStageError(Exception):
    """Wraps whichever stage's exception triggered the fail-fast stop, so
    the caller (here, or an Airflow task) always knows exactly which stage
    failed - the guide's 'fail-fast on any assertion (GLOB sum, control
    totals)' requirement. The original exception is preserved as __cause__."""

    def __init__(self, stage: str, original: Exception):
        super().__init__(f"pipeline failed at stage '{stage}': {original}")
        self.stage = stage
        self.original = original


@dataclass
class PipelineConfig:
    run_id: str
    seed: int
    num_events: int
    num_years: int
    perils: list
    regions: list
    business_units: list
    fallback_levels: list
    region_currency: dict
    treaty_currency: str
    as_of_date: str
    currencies: list
    treaty: dict  # a single XL treaty definition (dict shaped like generate_treaties()'s XL rows)


# Each entry is (stage_name, callable(ctx) -> partial ctx update). Kept as
# an explicit, inspectable list (not a hidden if/else chain) so an Airflow
# DAG can map 1:1 onto it - see dags/grisk_pipeline_dag.py.
def _stage_generate_sources(ctx: dict, cfg: PipelineConfig) -> dict:
    return {
        "elt": generate_elt(cfg.seed, cfg.num_events, cfg.perils, cfg.regions),
        "loading_factor_matrix": generate_loading_factor_matrix(
            cfg.seed, cfg.business_units, cfg.regions, cfg.perils
        ),
        "glob_fractions": generate_glob_fractions(cfg.seed, cfg.perils, cfg.regions, cfg.business_units),
        "fx_rates": generate_fx_rates(cfg.seed, cfg.currencies, cfg.as_of_date, num_days=1,
                                       treaty_currency=cfg.treaty_currency),
    }


def _stage_ingest(ctx: dict, cfg: PipelineConfig) -> dict:
    backend = DuckDBBackend()
    load_elt(ctx["elt"], run_id=cfg.run_id, backend=backend)
    return {"ingest_backend": backend}


def _stage_loading_factors(ctx: dict, cfg: PipelineConfig) -> dict:
    loaded = apply_loading_factors(ctx["elt"], ctx["loading_factor_matrix"], cfg.fallback_levels)
    return {"loaded_elt": loaded}


def _stage_glob_validate(ctx: dict, cfg: PipelineConfig) -> dict:
    validate_glob_fractions(ctx["glob_fractions"])  # fail-fast: raises GlobValidationError on a broken set
    return {}


def _stage_fx_normalise(ctx: dict, cfg: PipelineConfig) -> dict:
    normalised = normalise_to_treaty_currency(
        ctx["loaded_elt"], cfg.region_currency, ctx["fx_rates"], cfg.as_of_date, cfg.treaty_currency
    )
    return {"normalised_elt": normalised}


def _stage_simulate(ctx: dict, cfg: PipelineConfig) -> dict:
    plt = simulate_elt_to_plt(ctx["normalised_elt"], cfg.seed, cfg.num_years)
    return {"plt": plt}


def _stage_adjust(ctx: dict, cfg: PipelineConfig) -> dict:
    adjusted, audit_log = apply_post_sim_adjustment(
        ctx["plt"], multipliers=1.0, reason_code="NO_ADJUSTMENT", approver="pipeline", run_id=cfg.run_id
    )
    return {"adjusted_plt": adjusted, "adjustment_audit": audit_log}


def _stage_glob_allocate(ctx: dict, cfg: PipelineConfig) -> dict:
    split = allocate_glob_on_plt(
        ctx["adjusted_plt"], ctx["elt"][["event_id", "peril", "region"]], ctx["glob_fractions"]
    )
    return {"glob_split": split}


def _stage_treaty(ctx: dict, cfg: PipelineConfig) -> dict:
    recoveries = apply_treaty(ctx["adjusted_plt"], pd.Series(cfg.treaty))
    return {"recoveries": recoveries}


def _stage_production(ctx: dict, cfg: PipelineConfig) -> dict:
    lineage_backend = DuckDBLineageBackend()
    lineage_backend.ensure_tables()
    lineage_backend.write_run_log(cfg.run_id, cfg.seed, hash_dataframe(ctx["elt"]))
    lineage_backend.write_loading_factors_used(cfg.run_id, ctx["loaded_elt"])
    lineage_backend.write_recoveries(cfg.run_id, cfg.treaty["treaty_id"], ctx["recoveries"])
    return {"lineage_backend": lineage_backend}


STAGES = [
    ("step1_generate_sources", _stage_generate_sources),
    ("step2_ingest", _stage_ingest),
    ("step3_loading_factors", _stage_loading_factors),
    ("step4_glob_validate", _stage_glob_validate),
    ("step5_fx_normalise", _stage_fx_normalise),
    ("step6_simulate", _stage_simulate),
    ("step7_adjust", _stage_adjust),
    ("step8_glob_allocate", _stage_glob_allocate),
    ("step9_treaty", _stage_treaty),
    ("step10_production", _stage_production),
]


def run_pipeline(cfg: PipelineConfig) -> dict:
    """Runs Steps 1-10 in order, fail-fast: the first stage to raise stops
    the whole run immediately (no later stage runs on partial/invalid
    data) - this is what Airflow's own task-dependency failure propagation
    gives for free once each stage is a task (see dags/grisk_pipeline_dag.py),
    and what this function gives directly for local/CI testing without
    needing an Airflow scheduler running."""
    ctx: dict = {}
    for stage_name, stage_fn in STAGES:
        try:
            ctx.update(stage_fn(ctx, cfg))
        except Exception as exc:
            raise PipelineStageError(stage_name, exc) from exc
    return ctx
