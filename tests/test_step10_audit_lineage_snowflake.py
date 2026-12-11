import uuid

import pytest

from src.synth.elt import generate_elt
from src.synth.loading_factors import generate_loading_factor_matrix
from src.loading.engine import resolve_loading_factors
from src.simulate.engine import simulate_elt_to_plt
from src.treaty.xl import apply_xl_with_reinstatements
from src.audit.lineage import SnowflakeLineageBackend, hash_dataframe

pytestmark = pytest.mark.snowflake

FALLBACK_LEVELS = ["bu_region_peril", "bu_peril", "region_peril", "peril_default"]
SEED = 55


@pytest.fixture
def backend(config):
    b = SnowflakeLineageBackend(config)
    b.ensure_tables()
    yield b
    b.close()


def test_production_write_and_lineage_trace_against_real_snowflake(backend):
    elt = generate_elt(seed=2, num_events=10, perils=["Wind", "Flood"], regions=["NA_East", "NA_West"])
    matrix = generate_loading_factor_matrix(
        seed=2, business_units=["Property", "Casualty"], regions=["NA_East", "NA_West"], perils=["Wind", "Flood"]
    )
    resolved = resolve_loading_factors(elt, matrix, FALLBACK_LEVELS)
    plt = simulate_elt_to_plt(elt, seed=SEED, num_years=10)
    recoveries = apply_xl_with_reinstatements(
        plt, retention=10e6, limit=30e6, num_reinstatements=1, reinstatement_rate=1.0, premium=1e6
    )

    treaty_id = 1
    run_id = f"test-{uuid.uuid4().hex[:8]}"
    backend.write_run_log(run_id, SEED, hash_dataframe(elt))
    backend.write_loading_factors_used(run_id, resolved)
    backend.write_recoveries(run_id, treaty_id, recoveries)

    sample = recoveries[recoveries["recovery"] > 0].iloc[0]
    lineage = backend.trace_lineage(run_id, year_id=int(sample["year_id"]), event_id=int(sample["event_id"]))

    assert lineage["seed"] == SEED
    assert lineage["treaty_id"] == treaty_id
    assert lineage["recovery"] == pytest.approx(float(sample["recovery"]), rel=1e-6)
    expected_factor = resolved.set_index("event_id").loc[int(sample["event_id"]), "factor"]
    assert lineage["factor"] == pytest.approx(expected_factor, rel=1e-6)

    read_back = backend.read_recoveries(run_id)
    assert len(read_back) == len(recoveries)
