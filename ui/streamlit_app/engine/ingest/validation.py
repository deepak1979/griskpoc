import pandas as pd

ELT_REQUIRED_COLUMNS = [
    "event_id", "annual_rate", "mean_loss", "std_indep", "std_corr",
    "max_exposure", "peril", "region",
]
ELT_NUMERIC_COLUMNS = ["annual_rate", "mean_loss", "std_indep", "std_corr", "max_exposure"]


class IngestValidationError(Exception):
    pass


def validate_elt_schema(df: pd.DataFrame) -> None:
    missing = [c for c in ELT_REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise IngestValidationError(f"missing required columns: {missing}")

    for col in ELT_NUMERIC_COLUMNS:
        if not pd.api.types.is_numeric_dtype(df[col]):
            raise IngestValidationError(f"column '{col}' must be numeric, got {df[col].dtype}")
        if df[col].isna().any():
            raise IngestValidationError(f"column '{col}' contains null values")

    if df["event_id"].duplicated().any():
        dupes = df.loc[df["event_id"].duplicated(), "event_id"].tolist()
        raise IngestValidationError(f"event_id must be unique, duplicates: {dupes}")


def compute_control_totals(df: pd.DataFrame) -> dict:
    """Defensive: computable even on a corrupted frame missing some columns,
    so LANDING can still get a control-total audit row before validation runs."""
    totals = {"row_count": int(len(df))}
    for col in ("annual_rate", "mean_loss"):
        totals[f"sum_{col}"] = float(df[col].sum()) if col in df.columns else None
    return totals
