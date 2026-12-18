import pandas as pd


class GlobValidationError(Exception):
    pass


def validate_glob_fractions(df: pd.DataFrame, tolerance: float = 1e-9) -> None:
    """Assert GLOB fractions sum to 1.00 per peril/region within tolerance.
    Fails the run (raises) naming every offending (peril, region) group -
    per the guide, a broken allocation fails the DAG rather than silently
    normalising or dropping rows."""
    sums = df.groupby(["peril", "region"])["fraction"].sum()
    offending = sums[(sums - 1.0).abs() > tolerance]
    if not offending.empty:
        details = ", ".join(
            f"{peril}/{region} (sum={total:.9f})" for (peril, region), total in offending.items()
        )
        raise GlobValidationError(
            f"GLOB fractions do not sum to 1.00 (tolerance={tolerance}) for: {details}"
        )


def validate_glob_allocation_inputs(
    gross: pd.DataFrame, net: pd.DataFrame | None = None, tolerance: float = 1e-9
) -> None:
    """ASSUMPTION (guide step 4): gross and net GLOB fraction tables are
    separate inputs, each independently required to sum to 1.00 per
    peril/region - the gross table is not derived from or reconciled against
    the net one here. `net` is optional since not every run supplies both.
    Needs client confirmation (docs/decisions.md)."""
    validate_glob_fractions(gross, tolerance=tolerance)
    if net is not None:
        validate_glob_fractions(net, tolerance=tolerance)
