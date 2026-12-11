from pathlib import Path

import duckdb
import pandas as pd

from .validation import ELT_REQUIRED_COLUMNS


class DuckDBBackend:
    """Local, free, network-free stand-in for the Snowflake LANDING/STAGING/AUDIT
    zones - the fast 'golden reference' target for Step 2's tests."""

    def __init__(self, db_path: str | Path = ":memory:"):
        self.conn = duckdb.connect(str(db_path))

    def ensure_tables(self) -> None:
        cols_sql = ", ".join(
            f"{c} DOUBLE" if c not in ("event_id", "peril", "region") else
            (f"{c} BIGINT" if c == "event_id" else f"{c} VARCHAR")
            for c in ELT_REQUIRED_COLUMNS
        )
        for table in ("elt_landing", "elt_staging"):
            self.conn.execute(
                f"CREATE TABLE IF NOT EXISTS {table} "
                f"({cols_sql}, run_id VARCHAR, loaded_at TIMESTAMP DEFAULT now())"
            )
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS audit_control_totals ("
            "run_id VARCHAR, zone VARCHAR, dataset VARCHAR, row_count BIGINT, "
            "sum_annual_rate DOUBLE, sum_mean_loss DOUBLE, loaded_at TIMESTAMP DEFAULT now())"
        )

    def _write(self, table: str, df: pd.DataFrame, run_id: str) -> None:
        frame = df.reindex(columns=ELT_REQUIRED_COLUMNS)
        frame = frame.assign(run_id=run_id)
        self.conn.register("df_view", frame)
        self.conn.execute(
            f"INSERT INTO {table} ({', '.join(ELT_REQUIRED_COLUMNS)}, run_id) "
            f"SELECT {', '.join(ELT_REQUIRED_COLUMNS)}, run_id FROM df_view"
        )
        self.conn.unregister("df_view")

    def write_landing(self, dataset: str, df: pd.DataFrame, run_id: str) -> None:
        self._write("elt_landing", df, run_id)

    def write_staging(self, dataset: str, df: pd.DataFrame, run_id: str) -> None:
        self._write("elt_staging", df, run_id)

    def write_audit(self, run_id: str, zone: str, dataset: str, totals: dict) -> None:
        self.conn.execute(
            "INSERT INTO audit_control_totals "
            "(run_id, zone, dataset, row_count, sum_annual_rate, sum_mean_loss) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [run_id, zone, dataset, totals["row_count"],
             totals["sum_annual_rate"], totals["sum_mean_loss"]],
        )

    def read_audit(self, run_id: str, zone: str, dataset: str = "ELT") -> dict | None:
        row = self.conn.execute(
            "SELECT row_count, sum_annual_rate, sum_mean_loss FROM audit_control_totals "
            "WHERE run_id = ? AND zone = ? AND dataset = ?",
            [run_id, zone, dataset],
        ).fetchone()
        if row is None:
            return None
        return {"row_count": row[0], "sum_annual_rate": row[1], "sum_mean_loss": row[2]}

    def read_staging(self, dataset: str, run_id: str) -> pd.DataFrame:
        return self.conn.execute(
            "SELECT * FROM elt_staging WHERE run_id = ?", [run_id]
        ).fetchdf()

    def close(self) -> None:
        self.conn.close()
