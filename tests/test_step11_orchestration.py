import pytest

from src.orchestrate.pipeline import run_pipeline, PipelineConfig, PipelineStageError
from src.glob.validator import GlobValidationError
from src.fx.normaliser import MissingFxRateError


def _base_config(**overrides) -> PipelineConfig:
    defaults = dict(
        run_id="orch-test-1",
        seed=1,
        num_events=15,
        num_years=10,
        perils=["Wind", "Flood"],
        regions=["NA_East", "NA_West"],
        business_units=["Property", "Casualty"],
        fallback_levels=["bu_region_peril", "bu_peril", "region_peril", "peril_default"],
        region_currency={"NA_East": "USD", "NA_West": "USD"},
        treaty_currency="USD",
        as_of_date="2026-01-01",
        currencies=["USD"],
        treaty={
            "treaty_id": 1, "type": "XL", "retention": 10e6, "limit": 30e6,
            "num_reinstatements": 1, "reinstatement_rate": 1.0, "premium": 1e6,
        },
    )
    defaults.update(overrides)
    return PipelineConfig(**defaults)


def test_full_pipeline_runs_end_to_end():
    ctx = run_pipeline(_base_config())

    assert len(ctx["elt"]) == 15
    assert len(ctx["plt"]) > 0
    assert len(ctx["glob_split"]) > 0
    assert "recovery" in ctx["recoveries"].columns
    assert ctx["lineage_backend"] is not None

    # the production write actually landed, and is traceable
    recs = ctx["lineage_backend"].read_recoveries("orch-test-1")
    assert len(recs) == len(ctx["recoveries"])


def test_fail_fast_stops_at_glob_validation_and_no_later_stage_runs(monkeypatch):
    cfg = _base_config(run_id="orch-test-2")

    import src.orchestrate.pipeline as pipeline_module
    from src.synth.glob_fractions import generate_broken_glob_fractions

    # force a broken GLOB fraction set, as if Step 1 had produced one
    monkeypatch.setattr(
        pipeline_module, "generate_glob_fractions",
        lambda seed, perils, regions, business_units: generate_broken_glob_fractions(
            seed, perils, regions, business_units
        ),
    )

    with pytest.raises(PipelineStageError) as excinfo:
        run_pipeline(cfg)

    assert excinfo.value.stage == "step4_glob_validate"
    assert isinstance(excinfo.value.original, GlobValidationError)


def test_fail_fast_stops_at_fx_normalise_on_missing_currency_mapping():
    cfg = _base_config(run_id="orch-test-3", regions=["NA_East", "NA_Gulf"], region_currency={"NA_East": "USD"})

    with pytest.raises(PipelineStageError) as excinfo:
        run_pipeline(cfg)

    assert excinfo.value.stage == "step5_fx_normalise"
    assert isinstance(excinfo.value.original, MissingFxRateError)


def test_pipeline_is_reproducible_for_the_same_seed():
    ctx_a = run_pipeline(_base_config(run_id="orch-test-4a"))
    ctx_b = run_pipeline(_base_config(run_id="orch-test-4b"))
    assert ctx_a["recoveries"]["recovery"].tolist() == pytest.approx(ctx_b["recoveries"]["recovery"].tolist())
