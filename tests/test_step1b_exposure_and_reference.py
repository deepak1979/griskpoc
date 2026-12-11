import pandas as pd
import pytest

from src.synth.reference_data import (
    peril_reference, region_reference, business_unit_reference,
    PERIL_REGION_RELEVANCE, treaty_reference, event_reference,
)
from src.synth.exposure import generate_exposure_data
from src.synth.elt_from_exposure import derive_elt_from_exposure, SEVERITY_BAND_COUNT


def test_reference_tables_have_expected_shape():
    perils = peril_reference()
    regions = region_reference()
    bus = business_unit_reference()

    assert len(perils) == 10
    assert perils["peril_id"].is_unique
    assert perils["peril_code"].is_unique

    assert len(regions) == 5
    assert regions["region_id"].is_unique

    assert len(bus) == 3
    assert bus["bu_id"].is_unique

    # every region referenced in the relevance map is a real region code
    assert set(PERIL_REGION_RELEVANCE.keys()) == set(regions["region_code"])


def test_exposure_data_is_deterministic_and_well_formed():
    a = generate_exposure_data(seed=1, num_locations=50)
    b = generate_exposure_data(seed=1, num_locations=50)
    pd.testing.assert_frame_equal(a, b)

    assert a["location_id"].nunique() == 50
    assert (a["tiv"] > 0).all()
    assert (a["policy_limit"] <= a["tiv"]).all()
    assert (a["policy_deductible"] < a["tiv"]).all()


def test_exposure_only_assigns_region_relevant_perils():
    exposure = generate_exposure_data(seed=2, num_locations=200)
    for region, group in exposure.groupby("region_code"):
        assert set(group["peril_code"]) <= set(PERIL_REGION_RELEVANCE[region])


def test_derive_elt_from_exposure_shape_and_values():
    exposure = generate_exposure_data(seed=3, num_locations=100)
    elt = derive_elt_from_exposure(exposure, seed=3)

    num_groups = exposure.groupby(["peril_code", "region_code"]).ngroups
    assert len(elt) == num_groups * SEVERITY_BAND_COUNT
    assert elt["event_id"].is_unique
    assert (elt["annual_rate"] > 0).all()
    assert (elt["mean_loss"] > 0).all()

    # max_exposure for a given peril/region matches the summed TIV exactly
    totals = exposure.groupby(["peril_code", "region_code"])["tiv"].sum()
    for (peril, region), total_tiv in totals.items():
        group_max_exposure = elt.loc[(elt["peril"] == peril) & (elt["region"] == region), "max_exposure"]
        assert (group_max_exposure - round(total_tiv, 2)).abs().max() < 1e-6


def test_derive_elt_severity_bands_increase_severity_decrease_rate():
    exposure = generate_exposure_data(seed=4, num_locations=100)
    elt = derive_elt_from_exposure(exposure, seed=4)

    for (peril, region), group in elt.groupby(["peril", "region"]):
        ordered = group.sort_values("event_id")
        assert ordered["mean_loss"].is_monotonic_increasing
        assert ordered["annual_rate"].is_monotonic_decreasing


def test_treaty_reference_gives_every_id_a_name_and_cedant():
    ref = treaty_reference(treaty_ids=[1, 2, 3], seed=1)
    assert len(ref) == 3
    assert ref["treaty_name"].notna().all()
    assert ref["cedant_name"].notna().all()


def test_event_reference_gives_every_event_a_descriptive_name():
    exposure = generate_exposure_data(seed=5, num_locations=60)
    elt = derive_elt_from_exposure(exposure, seed=5)
    ref = event_reference(elt)

    assert len(ref) == len(elt)
    assert set(ref["event_id"]) == set(elt["event_id"])
    assert ref["event_name"].str.len().gt(0).all()
    assert ref["severity_band"].isin(["Minor", "Moderate", "Significant", "Severe", "Extreme"]).all()
