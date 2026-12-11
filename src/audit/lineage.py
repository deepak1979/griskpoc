import hashlib
from pathlib import Path

import duckdb
import pandas as pd
import snowflake.connector
from snowflake.connector.pandas_tools import write_pandas


def hash_dataframe(df: pd.DataFrame) -> str:
    """A stable input hash for audit lineage (guide step 10: 'input hashes
    in AUDIT')."""
    return hashlib.sha256(pd.util.hash_pandas_object(df, index=True).to_numpy().tobytes()).hexdigest()


class LineageNotFoundError(Exception):
    pass


class DuckDBLineageBackend:
    """Fast, network-free PRODUCTION/AUDIT stand-in for Step 10's tests."""

    def __init__(self, db_path: str | Path = ":memory:"):
        self.conn = duckdb.connect(str(db_path))

    def ensure_tables(self) -> None:
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS run_log (run_id VARCHAR, seed BIGINT, input_hash VARCHAR, "
            "created_at TIMESTAMP DEFAULT now())"
        )
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS loading_factors_used (run_id VARCHAR, event_id BIGINT, "
            "factor DOUBLE, loading_fallback_level VARCHAR)"
        )
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS recoveries (run_id VARCHAR, treaty_id BIGINT, year_id BIGINT, "
            "event_id BIGINT, event_seq BIGINT, recovery DOUBLE)"
        )
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS control_totals (run_id VARCHAR, zone VARCHAR, dataset VARCHAR, "
            "row_count BIGINT, sum_recovery DOUBLE, created_at TIMESTAMP DEFAULT now())"
        )

    def write_run_log(self, run_id: str, seed: int, input_hash: str) -> None:
        self.conn.execute(
            "INSERT INTO run_log (run_id, seed, input_hash) VALUES (?, ?, ?)", [run_id, seed, input_hash]
        )

    def write_loading_factors_used(self, run_id: str, factors: pd.DataFrame) -> None:
        frame = factors[["event_id", "factor", "loading_fallback_level"]].assign(run_id=run_id)
        self.conn.register("lfu_view", frame)
        self.conn.execute(
            "INSERT INTO loading_factors_used (event_id, factor, loading_fallback_level, run_id) "
            "SELECT event_id, factor, loading_fallback_level, run_id FROM lfu_view"
        )
        self.conn.unregister("lfu_view")

    def write_recoveries(self, run_id: str, treaty_id, recoveries: pd.DataFrame) -> None:
        frame = recoveries[["year_id", "event_id", "event_seq", "recovery"]].assign(
            run_id=run_id, treaty_id=treaty_id
        )
        self.conn.register("rec_view", frame)
        self.conn.execute(
            "INSERT INTO recoveries (year_id, event_id, event_seq, recovery, run_id, treaty_id) "
            "SELECT year_id, event_id, event_seq, recovery, run_id, treaty_id FROM rec_view"
        )
        self.conn.unregister("rec_view")
        self.conn.execute(
            "INSERT INTO control_totals (run_id, zone, dataset, row_count, sum_recovery) VALUES (?, ?, ?, ?, ?)",
            [run_id, "PRODUCTION", f"RECOVERIES_{treaty_id}", len(recoveries), float(recoveries["recovery"].sum())],
        )

    def trace_lineage(self, run_id: str, year_id: int, event_id: int) -> dict:
        row = self.conn.execute(
            "SELECT r.year_id, r.event_id, r.event_seq, r.treaty_id, r.recovery, "
            "       f.factor, f.loading_fallback_level, l.seed "
            "FROM recoveries r "
            "JOIN loading_factors_used f ON f.run_id = r.run_id AND f.event_id = r.event_id "
            "JOIN run_log l ON l.run_id = r.run_id "
            "WHERE r.run_id = ? AND r.year_id = ? AND r.event_id = ?",
            [run_id, year_id, event_id],
        ).fetchone()
        if row is None:
            raise LineageNotFoundError(f"no lineage found for run_id={run_id}, year_id={year_id}, event_id={event_id}")
        cols = ["year_id", "event_id", "event_seq", "treaty_id", "recovery", "factor", "loading_fallback_level", "seed"]
        return dict(zip(cols, row))

    def read_recoveries(self, run_id: str) -> pd.DataFrame:
        return self.conn.execute("SELECT * FROM recoveries WHERE run_id = ?", [run_id]).fetchdf()

    def close(self) -> None:
        self.conn.close()


class SnowflakeLineageBackend:
    """Real PRODUCTION.RECOVERIES / AUDIT.RUN_LOG / AUDIT.LOADING_FACTORS_USED,
    mirroring DuckDBLineageBackend's interface."""

    def __init__(self, config: dict):
        conn_cfg = config["connection"]
        self.database = conn_cfg["database"]
        self.production_schema = config["schemas"]["production"]
        self.audit_schema = config["schemas"]["audit"]
        self.conn = snowflake.connector.connect(connection_name=conn_cfg["name"])

    def _t(self, schema: str, table: str) -> str:
        return f"{self.database}.{schema}.{table}"

    def ensure_tables(self) -> None:
        cur = self.conn.cursor()
        cur.execute(
            f"CREATE TABLE IF NOT EXISTS {self._t(self.audit_schema, 'RUN_LOG')} "
            "(run_id STRING, seed NUMBER, input_hash STRING, created_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP())"
        )
        cur.execute(
            f"CREATE TABLE IF NOT EXISTS {self._t(self.audit_schema, 'LOADING_FACTORS_USED')} "
            "(run_id STRING, event_id NUMBER, factor FLOAT, loading_fallback_level STRING)"
        )
        cur.execute(
            f"CREATE TABLE IF NOT EXISTS {self._t(self.production_schema, 'RECOVERIES')} "
            "(run_id STRING, treaty_id NUMBER, year_id NUMBER, event_id NUMBER, "
            "event_seq NUMBER, recovery FLOAT)"
        )
        cur.execute(
            f"CREATE TABLE IF NOT EXISTS {self._t(self.audit_schema, 'CONTROL_TOTALS')} ("
            "run_id STRING, zone STRING, dataset STRING, row_count NUMBER, "
            "sum_annual_rate FLOAT, sum_mean_loss FLOAT, sum_recovery FLOAT, "
            "loaded_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP())"
        )
        # CONTROL_TOTALS already exists from earlier steps without this
        # column - CREATE TABLE IF NOT EXISTS above is then a no-op, so add
        # it explicitly if missing.
        cur.execute(
            f"ALTER TABLE {self._t(self.audit_schema, 'CONTROL_TOTALS')} ADD COLUMN IF NOT EXISTS sum_recovery FLOAT"
        )

    def write_run_log(self, run_id: str, seed: int, input_hash: str) -> None:
        cur = self.conn.cursor()
        cur.execute(
            f"INSERT INTO {self._t(self.audit_schema, 'RUN_LOG')} (run_id, seed, input_hash) VALUES (%s, %s, %s)",
            (run_id, seed, input_hash),
        )

    def write_loading_factors_used(self, run_id: str, factors: pd.DataFrame) -> None:
        frame = factors[["event_id", "factor", "loading_fallback_level"]].assign(RUN_ID=run_id)
        frame.columns = [c.upper() for c in frame.columns]
        write_pandas(
            self.conn, frame, table_name="LOADING_FACTORS_USED",
            database=self.database, schema=self.audit_schema, quote_identifiers=False,
        )

    def write_recoveries(self, run_id: str, treaty_id, recoveries: pd.DataFrame) -> None:
        frame = recoveries[["year_id", "event_id", "event_seq", "recovery"]].assign(
            RUN_ID=run_id, TREATY_ID=treaty_id
        )
        frame.columns = [c.upper() for c in frame.columns]
        write_pandas(
            self.conn, frame, table_name="RECOVERIES",
            database=self.database, schema=self.production_schema, quote_identifiers=False,
        )
        cur = self.conn.cursor()
        cur.execute(
            f"INSERT INTO {self._t(self.audit_schema, 'CONTROL_TOTALS')} "
            "(run_id, zone, dataset, row_count, sum_recovery) VALUES (%s, %s, %s, %s, %s)",
            (run_id, "PRODUCTION", f"RECOVERIES_{treaty_id}", len(recoveries), float(recoveries["recovery"].sum())),
        )

    def trace_lineage(self, run_id: str, year_id: int, event_id: int) -> dict:
        cur = self.conn.cursor()
        cur.execute(
            f"SELECT r.year_id, r.event_id, r.event_seq, r.treaty_id, r.recovery, "
            f"       f.factor, f.loading_fallback_level, l.seed "
            f"FROM {self._t(self.production_schema, 'RECOVERIES')} r "
            f"JOIN {self._t(self.audit_schema, 'LOADING_FACTORS_USED')} f "
            f"     ON f.run_id = r.run_id AND f.event_id = r.event_id "
            f"JOIN {self._t(self.audit_schema, 'RUN_LOG')} l ON l.run_id = r.run_id "
            "WHERE r.run_id = %s AND r.year_id = %s AND r.event_id = %s",
            (run_id, year_id, event_id),
        )
        row = cur.fetchone()
        if row is None:
            raise LineageNotFoundError(f"no lineage found for run_id={run_id}, year_id={year_id}, event_id={event_id}")
        cols = ["year_id", "event_id", "event_seq", "treaty_id", "recovery", "factor", "loading_fallback_level", "seed"]
        return dict(zip(cols, row))

    def read_recoveries(self, run_id: str) -> pd.DataFrame:
        cur = self.conn.cursor()
        cur.execute(f"SELECT * FROM {self._t(self.production_schema, 'RECOVERIES')} WHERE run_id = %s", (run_id,))
        return cur.fetch_pandas_all()

    def close(self) -> None:
        self.conn.close()
