import pandas as pd
import pytest

from src.synth.elt import generate_elt
from src.ingest.validation import IngestValidationError
from src.ingest.pipeline import load_elt
from src.ingest.duckdb_backend import DuckDBBackend

PERILS = ["Wind"]
REGIONS = ["NA"]


@pytest.fixture
def backend():
    b = DuckDBBackend()
    yield b
    b.close()


def test_control_totals_match_after_load(backend):
    df = generate_elt(seed=1, num_events=50, perils=PERILS, regions=REGIONS)
    totals = load_elt(df, run_id="run1", backend=backend)

    assert totals["LANDING"]["row_count"] == 50
    assert totals["STAGING"]["row_count"] == 50
    assert totals["LANDING"]["sum_mean_loss"] == pytest.approx(totals["STAGING"]["sum_mean_loss"])
    assert totals["STAGING"]["sum_mean_loss"] == pytest.approx(df["mean_loss"].sum())

    staged = backend.read_staging("ELT", run_id="run1")
    assert len(staged) == 50
    assert staged["mean_loss"].sum() == pytest.approx(df["mean_loss"].sum())


def test_corrupted_file_missing_column_rejected_with_clear_error(backend):
    df = generate_elt(seed=1, num_events=20, perils=PERILS, regions=REGIONS)
    corrupted = df.drop(columns=["mean_loss"])

    with pytest.raises(IngestValidationError, match="mean_loss"):
        load_elt(corrupted, run_id="run2", backend=backend)

    # LANDING still has the audit trail for the rejected file...
    landing_audit = backend.read_audit(run_id="run2", zone="LANDING")
    assert landing_audit is not None
    assert landing_audit["row_count"] == 20
    # ...but it never reached STAGING
    assert backend.read_audit(run_id="run2", zone="STAGING") is None
    assert len(backend.read_staging("ELT", run_id="run2")) == 0


def test_duplicate_event_id_rejected(backend):
    df = generate_elt(seed=1, num_events=10, perils=PERILS, regions=REGIONS)
    dup = pd.concat([df, df.iloc[[0]]], ignore_index=True)

    with pytest.raises(IngestValidationError, match="unique"):
        load_elt(dup, run_id="run3", backend=backend)


def test_audit_row_written_for_every_successful_load(backend):
    df = generate_elt(seed=2, num_events=10, perils=PERILS, regions=REGIONS)
    load_elt(df, run_id="run4", backend=backend)

    for zone in ("LANDING", "STAGING"):
        audit = backend.read_audit(run_id="run4", zone=zone)
        assert audit is not None, f"missing audit row for zone {zone}"
        assert audit["row_count"] == 10
        assert audit["sum_annual_rate"] == pytest.approx(df["annual_rate"].sum())
