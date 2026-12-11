import snowflake.connector
from snowflake.connector.pandas_tools import write_pandas
import pandas as pd

from .validation import ELT_REQUIRED_COLUMNS

_ELT_DDL_COLS = """
    event_id     NUMBER,
    annual_rate  FLOAT,
    mean_loss    FLOAT,
    std_indep    FLOAT,
    std_corr     FLOAT,
    max_exposure FLOAT,
    peril        STRING,
    region       STRING,
    run_id       STRING,
    loaded_at    TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
"""


class SnowflakeBackend:
    """Real Snowflake LANDING/STAGING/AUDIT zones, using the connection and
    schema names from config.yaml. Mirrors DuckDBBackend's interface so
    load_elt() works unchanged against either."""

    def __init__(self, config: dict):
        self.config = config
        conn_cfg = config["connection"]
        self.database = conn_cfg["database"]
        self.schemas = config["schemas"]
        self.conn = snowflake.connector.connect(connection_name=conn_cfg["name"])

    def _q(self, schema_key: str, table: str) -> str:
        return f'{self.database}.{self.schemas[schema_key]}.{table}'

    def ensure_tables(self) -> None:
        cur = self.conn.cursor()
        cur.execute(f"CREATE TABLE IF NOT EXISTS {self._q('landing', 'ELT_RAW')} ({_ELT_DDL_COLS})")
        cur.execute(f"CREATE TABLE IF NOT EXISTS {self._q('staging', 'ELT')} ({_ELT_DDL_COLS})")
        cur.execute(
            f"CREATE TABLE IF NOT EXISTS {self._q('audit', 'CONTROL_TOTALS')} ("
            "run_id STRING, zone STRING, dataset STRING, row_count NUMBER, "
            "sum_annual_rate FLOAT, sum_mean_loss FLOAT, "
            "loaded_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP())"
        )

    def _write(self, schema_key: str, table: str, df: pd.DataFrame, run_id: str) -> None:
        frame = df.reindex(columns=ELT_REQUIRED_COLUMNS).assign(run_id=run_id)
        write_pandas(
            self.conn, frame, table_name=table,
            database=self.database, schema=self.schemas[schema_key],
            quote_identifiers=False, auto_create_table=False,
        )

    def write_landing(self, dataset: str, df: pd.DataFrame, run_id: str) -> None:
        self._write("landing", "ELT_RAW", df, run_id)

    def write_staging(self, dataset: str, df: pd.DataFrame, run_id: str) -> None:
        self._write("staging", "ELT", df, run_id)

    def write_audit(self, run_id: str, zone: str, dataset: str, totals: dict) -> None:
        cur = self.conn.cursor()
        cur.execute(
            f"INSERT INTO {self._q('audit', 'CONTROL_TOTALS')} "
            "(run_id, zone, dataset, row_count, sum_annual_rate, sum_mean_loss) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (run_id, zone, dataset, totals["row_count"],
             totals["sum_annual_rate"], totals["sum_mean_loss"]),
        )

    def read_audit(self, run_id: str, zone: str, dataset: str = "ELT") -> dict | None:
        cur = self.conn.cursor()
        cur.execute(
            f"SELECT row_count, sum_annual_rate, sum_mean_loss "
            f"FROM {self._q('audit', 'CONTROL_TOTALS')} "
            "WHERE run_id = %s AND zone = %s AND dataset = %s",
            (run_id, zone, dataset),
        )
        row = cur.fetchone()
        if row is None:
            return None
        return {"row_count": row[0], "sum_annual_rate": row[1], "sum_mean_loss": row[2]}

    def read_staging(self, dataset: str, run_id: str) -> pd.DataFrame:
        cur = self.conn.cursor()
        cur.execute(f"SELECT * FROM {self._q('staging', 'ELT')} WHERE run_id = %s", (run_id,))
        return cur.fetch_pandas_all()

    def close(self) -> None:
        self.conn.close()
