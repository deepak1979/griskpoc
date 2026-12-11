from typing import Protocol

import pandas as pd

from .validation import compute_control_totals, validate_elt_schema


class IngestBackend(Protocol):
    def ensure_tables(self) -> None: ...
    def write_landing(self, dataset: str, df: pd.DataFrame, run_id: str) -> None: ...
    def write_staging(self, dataset: str, df: pd.DataFrame, run_id: str) -> None: ...
    def write_audit(self, run_id: str, zone: str, dataset: str, totals: dict) -> None: ...


def load_elt(df: pd.DataFrame, run_id: str, backend: IngestBackend) -> dict:
    """Load -> validate -> move, per the guide's Step 2 ordering.

    LANDING always receives the raw frame as-is (so a corrupted load still
    leaves an audit trail). Only a frame that passes schema validation is
    moved on to STAGING. Raises IngestValidationError on a corrupted frame,
    after the LANDING write/audit row but before any STAGING write.
    """
    backend.ensure_tables()

    landing_totals = compute_control_totals(df)
    backend.write_landing("ELT", df, run_id)
    backend.write_audit(run_id, zone="LANDING", dataset="ELT", totals=landing_totals)

    validate_elt_schema(df)

    staging_totals = compute_control_totals(df)
    backend.write_staging("ELT", df, run_id)
    backend.write_audit(run_id, zone="STAGING", dataset="ELT", totals=staging_totals)

    return {"LANDING": landing_totals, "STAGING": staging_totals}
