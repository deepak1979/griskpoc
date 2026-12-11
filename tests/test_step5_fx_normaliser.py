import pandas as pd
import pytest

from src.fx.normaliser import normalise_to_treaty_currency, MissingFxRateError

AS_OF = "2026-01-01"


def _fx_rates():
    return pd.DataFrame([
        {"date": pd.Timestamp(AS_OF), "currency": "USD", "rate_to_treaty_currency": 1.0},
        {"date": pd.Timestamp(AS_OF), "currency": "GBP", "rate_to_treaty_currency": 1.25},
    ])


def _elt_row(event_id, region, mean_loss=100.0):
    return {
        "event_id": event_id, "annual_rate": 0.1, "mean_loss": mean_loss,
        "std_indep": 10.0, "std_corr": 5.0, "max_exposure": 300.0,
        "peril": "Wind", "region": region,
    }


def test_known_conversion():
    elt = pd.DataFrame([_elt_row(1, "UK_Region", mean_loss=100.0)])
    region_currency = {"UK_Region": "GBP"}
    out = normalise_to_treaty_currency(elt, region_currency, _fx_rates(), AS_OF, treaty_currency="USD")
    assert out.loc[0, "mean_loss"] == pytest.approx(125.0)
    assert out.loc[0, "std_indep"] == pytest.approx(12.5)
    assert out.loc[0, "currency"] == "GBP"
    assert out.loc[0, "treaty_currency"] == "USD"


def test_identity_conversion_for_treaty_currency():
    elt = pd.DataFrame([_elt_row(1, "NA_East", mean_loss=100.0)])
    region_currency = {"NA_East": "USD"}
    out = normalise_to_treaty_currency(elt, region_currency, _fx_rates(), AS_OF, treaty_currency="USD")
    assert out.loc[0, "mean_loss"] == pytest.approx(100.0)


def test_missing_region_mapping_raises_clear_error():
    elt = pd.DataFrame([_elt_row(1, "Unmapped_Region")])
    with pytest.raises(MissingFxRateError, match="Unmapped_Region"):
        normalise_to_treaty_currency(elt, {}, _fx_rates(), AS_OF)


def test_missing_rate_for_date_raises_clear_error():
    elt = pd.DataFrame([_elt_row(1, "UK_Region")])
    region_currency = {"UK_Region": "GBP"}
    with pytest.raises(MissingFxRateError, match="2099-01-01"):
        normalise_to_treaty_currency(elt, region_currency, _fx_rates(), "2099-01-01")


def test_round_trip_tolerance():
    elt = pd.DataFrame([_elt_row(1, "UK_Region", mean_loss=250.0)])
    region_currency = {"UK_Region": "GBP"}
    out = normalise_to_treaty_currency(elt, region_currency, _fx_rates(), AS_OF, treaty_currency="USD")
    rate = out.loc[0, "fx_rate"]
    recovered = out.loc[0, "mean_loss"] / rate
    assert recovered == pytest.approx(250.0, rel=1e-9)
