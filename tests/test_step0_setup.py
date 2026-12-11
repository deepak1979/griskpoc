from pathlib import Path

import snowflake.connector

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_pytest_runs():
    assert True


def test_project_structure_exists():
    expected_dirs = [
        "src/synth", "src/ingest", "src/loading", "src/fx", "src/simulate",
        "src/adjust", "src/glob", "src/treaty", "src/audit", "src/bench",
        "sql", "tests",
    ]
    for rel in expected_dirs:
        assert (REPO_ROOT / rel).is_dir(), f"missing directory: {rel}"


def test_snowflake_connection_and_six_schemas(config):
    conn_cfg = config["connection"]
    schema_cfg = config["schemas"]

    conn = snowflake.connector.connect(connection_name=conn_cfg["name"])
    try:
        cur = conn.cursor()
        cur.execute("SELECT CURRENT_DATABASE(), CURRENT_WAREHOUSE()")
        database, warehouse = cur.fetchone()
        assert database == conn_cfg["database"]
        assert warehouse == conn_cfg["warehouse"]

        cur.execute(f"SHOW SCHEMAS IN DATABASE {conn_cfg['database']}")
        existing = {row[1] for row in cur.fetchall()}  # name is column index 1
        for schema_name in schema_cfg.values():
            assert schema_name in existing, f"missing schema: {schema_name}"
    finally:
        conn.close()
