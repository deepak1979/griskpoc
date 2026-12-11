import pandas as pd
import pytest

from src.synth.glob_fractions import generate_glob_fractions, generate_broken_glob_fractions
from src.glob.validator import validate_glob_fractions, validate_glob_allocation_inputs, GlobValidationError

PERILS = ["Wind", "Flood"]
REGIONS = ["NA_East", "NA_West"]
BUS = ["Property", "Casualty"]


def test_valid_set_passes():
    df = generate_glob_fractions(seed=1, perils=PERILS, regions=REGIONS, business_units=BUS)
    validate_glob_fractions(df)  # should not raise


def test_broken_set_fails_with_offending_peril_region_named():
    df = generate_broken_glob_fractions(seed=1, perils=PERILS, regions=REGIONS, business_units=BUS)
    with pytest.raises(GlobValidationError) as excinfo:
        validate_glob_fractions(df)
    assert PERILS[0] in str(excinfo.value)
    assert REGIONS[0] in str(excinfo.value)


def test_tolerance_boundary():
    df = pd.DataFrame([
        {"peril": "Wind", "region": "NA_East", "bu": "Property", "fraction": 0.6},
        {"peril": "Wind", "region": "NA_East", "bu": "Casualty", "fraction": 0.4 + 5e-10},
    ])
    validate_glob_fractions(df, tolerance=1e-9)  # within tolerance, passes

    df_bad = df.copy()
    df_bad.loc[1, "fraction"] = 0.4 + 1e-6
    with pytest.raises(GlobValidationError):
        validate_glob_fractions(df_bad, tolerance=1e-9)


def test_gross_and_net_validated_independently_net_broken():
    gross = generate_glob_fractions(seed=1, perils=PERILS, regions=REGIONS, business_units=BUS)
    net = generate_broken_glob_fractions(seed=2, perils=PERILS, regions=REGIONS, business_units=BUS)
    with pytest.raises(GlobValidationError):
        validate_glob_allocation_inputs(gross, net)


def test_gross_and_net_validated_independently_gross_broken():
    gross = generate_broken_glob_fractions(seed=1, perils=PERILS, regions=REGIONS, business_units=BUS)
    net = generate_glob_fractions(seed=2, perils=PERILS, regions=REGIONS, business_units=BUS)
    with pytest.raises(GlobValidationError):
        validate_glob_allocation_inputs(gross, net)


def test_net_is_optional():
    gross = generate_glob_fractions(seed=1, perils=PERILS, regions=REGIONS, business_units=BUS)
    validate_glob_allocation_inputs(gross)  # no net supplied, should not raise
