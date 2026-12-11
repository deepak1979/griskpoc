import uuid

import pytest

from src.config import load_config
from src.synth.elt import generate_elt
from src.ingest.pipeline import load_elt
from src.ingest.snowflake_backend import SnowflakeBackend

pytestmark = pytest.mark.snowflake


@pytest.fixture
def backend(config):
    b = SnowflakeBackend(config)
    yield b
    b.close()


def test_load_elt_against_real_snowflake(backend):
    df = generate_elt(seed=1, num_events=20, perils=["Wind"], regions=["NA_East"])
    run_id = f"test-{uuid.uuid4().hex[:8]}"

    totals = load_elt(df, run_id=run_id, backend=backend)

    assert totals["LANDING"]["row_count"] == 20
    assert totals["STAGING"]["row_count"] == 20

    staged = backend.read_staging("ELT", run_id=run_id)
    assert len(staged) == 20
    assert staged["MEAN_LOSS"].sum() == pytest.approx(df["mean_loss"].sum(), rel=1e-6)

    landing_audit = backend.read_audit(run_id=run_id, zone="LANDING")
    staging_audit = backend.read_audit(run_id=run_id, zone="STAGING")
    assert landing_audit["row_count"] == 20
    assert staging_audit["row_count"] == 20
