import pandas as pd
import pytest

from src.synth.elt import generate_elt
from src.simulate.engine import simulate_elt_to_plt
from src.treaty.xl import apply_xl_with_reinstatements
from src.treaty.sql_xl import run_sql_xl_with_reinstatements


def _worked_example_plt():
    return pd.DataFrame([
        {"year_id": 1, "event_id": 1, "loss_amount": 30e6, "event_seq": 1},
        {"year_id": 1, "event_id": 2, "loss_amount": 80e6, "event_seq": 2},
        {"year_id": 1, "event_id": 3, "loss_amount": 60e6, "event_seq": 3},
    ])


def test_sql_matches_python_on_worked_example():
    plt = _worked_example_plt()
    py = apply_xl_with_reinstatements(
        plt, retention=20e6, limit=50e6, num_reinstatements=1, reinstatement_rate=1.0, premium=1_000_000.0
    )
    sql = run_sql_xl_with_reinstatements(
        plt, retention=20e6, limit=50e6, num_reinstatements=1, reinstatement_rate=1.0, premium=1_000_000.0
    )
    assert sql["recovery"].tolist() == pytest.approx(py["recovery"].tolist())
    assert sql["reinstated_amount"].tolist() == pytest.approx(py["reinstated_amount"].tolist())
    assert sql["reinstatement_premium"].tolist() == pytest.approx(py["reinstatement_premium"].tolist())


def test_sql_matches_python_on_simulated_data_many_years():
    elt = generate_elt(seed=4, num_events=25, perils=["Wind", "Flood"], regions=["NA_East", "NA_West"])
    plt = simulate_elt_to_plt(elt, seed=4, num_years=50)

    py = apply_xl_with_reinstatements(
        plt, retention=15e6, limit=40e6, num_reinstatements=2, reinstatement_rate=0.75, premium=500_000.0
    ).sort_values(["year_id", "event_seq"]).reset_index(drop=True)
    sql = run_sql_xl_with_reinstatements(
        plt, retention=15e6, limit=40e6, num_reinstatements=2, reinstatement_rate=0.75, premium=500_000.0
    ).sort_values(["year_id", "event_seq"]).reset_index(drop=True)

    assert sql["recovery"].tolist() == pytest.approx(py["recovery"].tolist())
    assert sql["reinstated_amount"].tolist() == pytest.approx(py["reinstated_amount"].tolist())
