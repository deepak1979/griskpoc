"""Structural validation of dags/grisk_pipeline_dag.py.

NOTE: this only validates that the DAG parses and has the right task graph
(dag_obj.test() / actual execution needs a real Airflow scheduler, which
in turn needs `fcntl` - a POSIX-only module. Airflow doesn't support
running on Windows at all (see the RuntimeWarning it prints on import), so
on this machine we can prove the DAG is well-formed but not actually run
it through Airflow's executor; the orchestration LOGIC the DAG wraps is
fully exercised by test_step11_orchestration.py instead.
"""
import importlib.util
from pathlib import Path

import pytest

DAG_PATH = Path(__file__).parent.parent / "dags" / "grisk_pipeline_dag.py"


@pytest.fixture(scope="module")
def dag_obj():
    spec = importlib.util.spec_from_file_location("grisk_pipeline_dag", DAG_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.grisk_pipeline()


def test_dag_parses_and_has_expected_id(dag_obj):
    assert dag_obj.dag_id == "grisk_pipeline"


def test_dag_has_one_task_per_pipeline_stage_plus_start_and_reconcile(dag_obj):
    from src.orchestrate.pipeline import STAGES

    expected_task_ids = {"start_run", "parallel_run_check"} | {name for name, _ in STAGES}
    assert set(dag_obj.task_dict.keys()) == expected_task_ids


def test_dag_tasks_are_chained_in_a_single_linear_order(dag_obj):
    from src.orchestrate.pipeline import STAGES

    stage_order = [name for name, _ in STAGES] + ["parallel_run_check"]

    # start_run fans out to every stage task too (each stage task takes
    # run_id as an input, creating a direct data dependency from start_run
    # on top of the explicit >> chain below) - that's expected and doesn't
    # allow stages to run in parallel with each other, so check it
    # separately from the strict stage-to-stage chain.
    for stage_id in stage_order:
        assert "start_run" in dag_obj.task_dict[stage_id].upstream_task_ids

    # each STAGE task's downstream is exactly {next stage} - a strict
    # linear chain among the stages themselves, nothing fanning out
    for task_id, next_id in zip(stage_order, stage_order[1:]):
        assert dag_obj.task_dict[task_id].downstream_task_ids == {next_id}

    assert dag_obj.task_dict[stage_order[-1]].downstream_task_ids == set()
