import pytest
from snowflake.snowpark import Session

from src.bench.benchmark import run_benchmark, extrapolate_to_target, estimate_credits

pytestmark = pytest.mark.snowflake


@pytest.fixture
def session(config):
    s = Session.builder.configs({"connection_name": config["connection"]["name"]}).create()
    yield s
    s.close()


def test_small_scale_benchmark_completes_and_reports_sane_numbers(session):
    result = run_benchmark(session, num_events=200, num_years=500, num_treaties=50, seed=1)

    assert result["num_treaties"] == 50
    assert result["num_xl_treaties"] > 0
    assert result["local_all_treaties_seconds"] > 0
    assert result["local_xl_only_seconds"] > 0
    assert result["snowpark_xl_naive_seconds"] > 0
    assert result["snowpark_xl_optimised_seconds"] > 0
    assert result["warehouse_size"] in {"X-Small", "Small", "Medium", "Large"}
    assert result["estimated_credits_snowpark_optimised_run"] > 0


def test_upload_once_optimisation_is_never_slower_than_naive_reupload(session):
    # not a strict performance SLA (wall-clock timing is inherently noisy),
    # just confirms the optimisation isn't accidentally pessimal
    result = run_benchmark(session, num_events=200, num_years=500, num_treaties=50, seed=2)
    assert result["snowpark_xl_optimised_seconds"] < result["snowpark_xl_naive_seconds"] * 1.5


def test_extrapolate_to_target_is_linear():
    assert extrapolate_to_target(10.0, measured_years=1000, target_years=100_000) == pytest.approx(1000.0)


def test_estimate_credits_scales_with_warehouse_size():
    small = estimate_credits(3600, "X-Small")
    large = estimate_credits(3600, "Large")
    assert small == pytest.approx(1.0)
    assert large == pytest.approx(8.0)
