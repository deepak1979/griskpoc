import pandas as pd
import pytest
from snowflake.snowpark import Session

from src.synth.elt import generate_elt
from src.simulate.engine import simulate_elt_to_plt
from src.treaty.xl import apply_xl_with_reinstatements
from src.treaty.snowpark_xl import run_snowpark_xl_with_reinstatements

pytestmark = pytest.mark.snowflake


def _worked_example_plt():
    return pd.DataFrame([
        {"year_id": 1, "event_id": 1, "loss_amount": 30e6, "event_seq": 1},
        {"year_id": 1, "event_id": 2, "loss_amount": 80e6, "event_seq": 2},
        {"year_id": 1, "event_id": 3, "loss_amount": 60e6, "event_seq": 3},
    ])


@pytest.fixture
def session(config):
    s = Session.builder.configs({"connection_name": config["connection"]["name"]}).create()
    yield s
    s.close()


def test_snowpark_udtf_matches_python_on_worked_example(session):
    plt = _worked_example_plt()
    sp = run_snowpark_xl_with_reinstatements(
        session, plt, retention=20e6, limit=50e6, num_reinstatements=1,
        reinstatement_rate=1.0, premium=1_000_000.0,
    )
    assert sp["recovery"].tolist() == pytest.approx([10e6, 50e6, 40e6])


def test_snowpark_udtf_matches_python_on_simulated_data(session):
    elt = generate_elt(seed=6, num_events=20, perils=["Wind", "Flood"], regions=["NA_East", "NA_West"])
    plt = simulate_elt_to_plt(elt, seed=6, num_years=25)

    py = apply_xl_with_reinstatements(
        plt, retention=15e6, limit=40e6, num_reinstatements=1, reinstatement_rate=0.8, premium=750_000.0
    ).sort_values(["year_id", "event_seq"]).reset_index(drop=True)
    sp = run_snowpark_xl_with_reinstatements(
        session, plt, retention=15e6, limit=40e6, num_reinstatements=1, reinstatement_rate=0.8, premium=750_000.0
    )

    assert sp["recovery"].tolist() == pytest.approx(py["recovery"].tolist(), rel=1e-6)
    assert sp["reinstated_amount"].tolist() == pytest.approx(py["reinstated_amount"].tolist(), rel=1e-6)
