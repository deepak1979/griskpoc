import uuid

import pandas as pd
import pytest

from src.synth.elt import generate_elt
from src.fx.normaliser import normalise_to_treaty_currency
from src.fx.snowflake_normaliser import SnowflakeFxNormaliser

pytestmark = pytest.mark.snowflake

AS_OF = "2026-01-01"


@pytest.fixture
def fx_rates():
    return pd.DataFrame([
        {"date": pd.Timestamp(AS_OF), "currency": "USD", "rate_to_treaty_currency": 1.0},
        {"date": pd.Timestamp(AS_OF), "currency": "GBP", "rate_to_treaty_currency": 1.25},
    ])


@pytest.fixture
def backend(config):
    b = SnowflakeFxNormaliser(config)
    b.ensure_tables()
    yield b
    b.close()


def test_snowflake_normalisation_matches_python_reference(backend, fx_rates):
    elt = generate_elt(seed=5, num_events=15, perils=["Wind"], regions=["NA_East"])
    region_currency = {"NA_East": "GBP"}  # deliberately non-identity, to exercise real conversion
    backend.load_reference_data(fx_rates, region_currency)

    run_id = f"test-{uuid.uuid4().hex[:8]}"
    sf_result = backend.normalise(elt, run_id=run_id, as_of_date=AS_OF, treaty_currency="USD")
    py_result = normalise_to_treaty_currency(elt, region_currency, fx_rates, AS_OF, treaty_currency="USD")

    sf_result = sf_result.sort_values("EVENT_ID").reset_index(drop=True)
    py_result = py_result.sort_values("event_id").reset_index(drop=True)

    assert sf_result["MEAN_LOSS"].tolist() == pytest.approx(py_result["mean_loss"].tolist())
    assert sf_result["FX_RATE"].tolist() == pytest.approx(py_result["fx_rate"].tolist())
