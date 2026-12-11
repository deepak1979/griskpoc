import pandas as pd
import pytest

from src.synth.elt import generate_elt
from src.synth.loading_factors import generate_loading_factor_matrix
from src.synth.glob_fractions import generate_glob_fractions, generate_broken_glob_fractions
from src.synth.fx_rates import generate_fx_rates
from src.synth.treaties import generate_treaties

PERILS = ["Wind", "Flood", "Quake"]
REGIONS = ["NA_East", "NA_West", "NA_Gulf"]
BUS = ["Property", "Casualty", "Marine"]


# --- ELT ---

def test_elt_deterministic_for_fixed_seed():
    a = generate_elt(seed=42, num_events=200, perils=PERILS, regions=REGIONS)
    b = generate_elt(seed=42, num_events=200, perils=PERILS, regions=REGIONS)
    pd.testing.assert_frame_equal(a, b)


def test_elt_different_seed_differs():
    a = generate_elt(seed=42, num_events=200, perils=PERILS, regions=REGIONS)
    b = generate_elt(seed=43, num_events=200, perils=PERILS, regions=REGIONS)
    assert not a["mean_loss"].equals(b["mean_loss"])


def test_elt_schema_and_row_count():
    df = generate_elt(seed=1, num_events=137, perils=PERILS, regions=REGIONS)
    expected_cols = {
        "event_id", "annual_rate", "mean_loss", "std_indep", "std_corr",
        "max_exposure", "peril", "region",
    }
    assert set(df.columns) == expected_cols
    assert len(df) == 137
    assert df["event_id"].is_unique
    assert set(df["peril"].unique()) <= set(PERILS)
    assert set(df["region"].unique()) <= set(REGIONS)
    assert (df["annual_rate"] > 0).all()
    assert (df["mean_loss"] > 0).all()


# --- Loading factor matrix ---

def test_loading_factor_matrix_schema():
    df = generate_loading_factor_matrix(seed=1, business_units=BUS, regions=REGIONS, perils=PERILS)
    assert set(df.columns) == {"bu", "region", "peril", "factor"}
    assert (df["factor"] > 0).all()


def test_loading_factor_matrix_is_deliberately_incomplete_but_has_peril_defaults():
    df = generate_loading_factor_matrix(seed=1, business_units=BUS, regions=REGIONS, perils=PERILS)
    full_cross_product_size = len(BUS) * len(REGIONS) * len(PERILS)
    # deliberately incomplete at the most-specific level
    specific = df[df["bu"].notna() & df["region"].notna()]
    assert len(specific) < full_cross_product_size

    # but every peril must have a peril-only default row (bu and region both null)
    # so step 3's fallback always has somewhere to land
    defaults = df[df["bu"].isna() & df["region"].isna()]
    assert set(defaults["peril"]) == set(PERILS)


# --- GLOB fractions ---

def test_glob_fractions_sum_to_one():
    df = generate_glob_fractions(seed=1, perils=PERILS, regions=REGIONS, business_units=BUS)
    sums = df.groupby(["peril", "region"])["fraction"].sum()
    assert (sums.sub(1.0).abs() < 1e-9).all()


def test_broken_glob_fractions_do_not_sum_to_one():
    df = generate_broken_glob_fractions(seed=1, perils=PERILS, regions=REGIONS, business_units=BUS)
    sums = df.groupby(["peril", "region"])["fraction"].sum()
    assert (sums.sub(1.0).abs() > 1e-9).any()


# --- FX rates ---

def test_fx_rates_schema_and_identity_rate():
    df = generate_fx_rates(seed=1, currencies=["USD", "GBP", "EUR"], start_date="2026-01-01",
                            num_days=5, treaty_currency="USD")
    assert set(df.columns) == {"date", "currency", "rate_to_treaty_currency"}
    assert len(df) == 5 * 3
    usd_rows = df[df["currency"] == "USD"]
    assert (usd_rows["rate_to_treaty_currency"] == 1.0).all()


def test_fx_rates_deterministic():
    a = generate_fx_rates(seed=7, currencies=["USD", "GBP"], start_date="2026-01-01", num_days=3)
    b = generate_fx_rates(seed=7, currencies=["USD", "GBP"], start_date="2026-01-01", num_days=3)
    pd.testing.assert_frame_equal(a, b)


# --- Treaties ---

def test_treaties_schema_and_count():
    df = generate_treaties(seed=1, num_treaties=50)
    assert len(df) == 50
    assert df["treaty_id"].is_unique
    assert set(df["type"].unique()) <= {"QS", "XL", "AGG"}
    assert set(df["type"].unique()) == {"QS", "XL", "AGG"}  # all three present at n=50


def test_treaty_params_present_per_type():
    df = generate_treaties(seed=1, num_treaties=50)
    qs = df[df["type"] == "QS"]
    xl = df[df["type"] == "XL"]
    agg = df[df["type"] == "AGG"]

    assert qs["share"].notna().all()
    assert (qs["share"] > 0).all() and (qs["share"] <= 1).all()

    assert xl[["retention", "limit", "num_reinstatements", "reinstatement_rate"]].notna().all().all()
    assert (xl["limit"] > 0).all()

    assert agg[["annual_retention", "annual_limit"]].notna().all().all()
