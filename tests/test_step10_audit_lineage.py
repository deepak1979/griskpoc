import uuid

import pytest

from src.synth.elt import generate_elt
from src.synth.loading_factors import generate_loading_factor_matrix
from src.loading.engine import resolve_loading_factors
from src.simulate.engine import simulate_elt_to_plt
from src.treaty.xl import apply_xl_with_reinstatements
from src.audit.lineage import DuckDBLineageBackend, hash_dataframe, LineageNotFoundError

FALLBACK_LEVELS = ["bu_region_peril", "bu_peril", "region_peril", "peril_default"]
SEED = 42


@pytest.fixture
def backend():
    b = DuckDBLineageBackend()
    b.ensure_tables()
    yield b
    b.close()


def _build_run():
    elt = generate_elt(seed=1, num_events=10, perils=["Wind", "Flood"], regions=["NA_East", "NA_West"])
    matrix = generate_loading_factor_matrix(
        seed=1, business_units=["Property", "Casualty"], regions=["NA_East", "NA_West"], perils=["Wind", "Flood"]
    )
    resolved = resolve_loading_factors(elt, matrix, FALLBACK_LEVELS)
    plt = simulate_elt_to_plt(elt, seed=SEED, num_years=10)
    recoveries = apply_xl_with_reinstatements(
        plt, retention=10e6, limit=30e6, num_reinstatements=1, reinstatement_rate=1.0, premium=1e6
    )
    return elt, resolved, recoveries


def test_production_write_and_lineage_trace_back_to_year_factor_and_seed(backend):
    elt, resolved, recoveries = _build_run()
    treaty_id = 1
    run_id = f"test-{uuid.uuid4().hex[:8]}"

    backend.write_run_log(run_id, SEED, hash_dataframe(elt))
    backend.write_loading_factors_used(run_id, resolved)
    backend.write_recoveries(run_id, treaty_id, recoveries)

    sample = recoveries[recoveries["recovery"] > 0].iloc[0]
    lineage = backend.trace_lineage(run_id, year_id=int(sample["year_id"]), event_id=int(sample["event_id"]))

    assert lineage["year_id"] == int(sample["year_id"])
    assert lineage["event_id"] == int(sample["event_id"])
    assert lineage["treaty_id"] == treaty_id
    assert lineage["recovery"] == pytest.approx(float(sample["recovery"]))
    assert lineage["seed"] == SEED

    expected_factor = resolved.set_index("event_id").loc[int(sample["event_id"]), "factor"]
    assert lineage["factor"] == pytest.approx(expected_factor)
    assert lineage["loading_fallback_level"] in FALLBACK_LEVELS


def test_lineage_trace_not_found_raises_clear_error(backend):
    with pytest.raises(LineageNotFoundError):
        backend.trace_lineage("nonexistent-run", year_id=1, event_id=1)


def test_control_total_recorded_for_every_recovery_write(backend):
    elt, resolved, recoveries = _build_run()
    run_id = f"test-{uuid.uuid4().hex[:8]}"
    backend.write_run_log(run_id, SEED, hash_dataframe(elt))
    backend.write_loading_factors_used(run_id, resolved)
    backend.write_recoveries(run_id, treaty_id=1, recoveries=recoveries)

    row = backend.conn.execute(
        "SELECT row_count, sum_recovery FROM control_totals WHERE run_id = ? AND zone = 'PRODUCTION'", [run_id]
    ).fetchone()
    assert row is not None
    assert row[0] == len(recoveries)
    assert row[1] == pytest.approx(float(recoveries["recovery"].sum()))


def test_round_tripped_recoveries_match_in_memory(backend):
    elt, resolved, recoveries = _build_run()
    run_id = f"test-{uuid.uuid4().hex[:8]}"
    backend.write_run_log(run_id, SEED, hash_dataframe(elt))
    backend.write_loading_factors_used(run_id, resolved)
    backend.write_recoveries(run_id, treaty_id=1, recoveries=recoveries)

    read_back = backend.read_recoveries(run_id)
    assert len(read_back) == len(recoveries)
    assert read_back["recovery"].sum() == pytest.approx(recoveries["recovery"].sum())
