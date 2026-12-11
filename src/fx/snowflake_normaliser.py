import pandas as pd
import snowflake.connector
from snowflake.connector.pandas_tools import write_pandas

from .normaliser import LOSS_COLUMNS, MissingFxRateError

_ELT_COLS = [
    "event_id", "annual_rate", "mean_loss", "std_indep", "std_corr",
    "max_exposure", "peril", "region",
]


class SnowflakeFxNormaliser:
    """Step 5, 'in Snowflake': a single set-based SQL join against reference
    tables, run on the real account - mirrors normaliser.py so results can
    be compared to the Python reference."""

    def __init__(self, config: dict):
        self.config = config
        conn_cfg = config["connection"]
        self.database = conn_cfg["database"]
        self.staging_schema = config["schemas"]["staging"]
        self.audit_schema = config["schemas"]["audit"]
        self.conn = snowflake.connector.connect(connection_name=conn_cfg["name"])

    def _t(self, schema: str, table: str) -> str:
        return f"{self.database}.{schema}.{table}"

    def ensure_tables(self) -> None:
        cur = self.conn.cursor()
        cur.execute(
            f"CREATE TABLE IF NOT EXISTS {self._t(self.staging_schema, 'FX_RATES')} "
            "(date DATE, currency STRING, rate_to_treaty_currency FLOAT)"
        )
        cur.execute(
            f"CREATE TABLE IF NOT EXISTS {self._t(self.staging_schema, 'REGION_CURRENCY')} "
            "(region STRING, currency STRING)"
        )
        cur.execute(
            f"CREATE TABLE IF NOT EXISTS {self._t(self.staging_schema, 'ELT_FX_NORMALISED')} ("
            "event_id NUMBER, annual_rate FLOAT, mean_loss FLOAT, std_indep FLOAT, "
            "std_corr FLOAT, max_exposure FLOAT, peril STRING, region STRING, "
            "currency STRING, fx_rate FLOAT, treaty_currency STRING, "
            "run_id STRING, loaded_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP())"
        )
        cur.execute(
            f"CREATE TABLE IF NOT EXISTS {self._t(self.audit_schema, 'CONTROL_TOTALS')} ("
            "run_id STRING, zone STRING, dataset STRING, row_count NUMBER, "
            "sum_annual_rate FLOAT, sum_mean_loss FLOAT, "
            "loaded_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP())"
        )

    def load_reference_data(self, fx_rates: pd.DataFrame, region_currency: dict) -> None:
        cur = self.conn.cursor()
        cur.execute(f"TRUNCATE TABLE {self._t(self.staging_schema, 'FX_RATES')}")
        fx_rates_to_write = fx_rates[["date", "currency", "rate_to_treaty_currency"]].copy()
        fx_rates_to_write["date"] = pd.to_datetime(fx_rates_to_write["date"]).dt.date
        write_pandas(
            self.conn, fx_rates_to_write,
            table_name="FX_RATES", database=self.database, schema=self.staging_schema,
            quote_identifiers=False,
        )
        rc_df = pd.DataFrame(list(region_currency.items()), columns=["region", "currency"])
        cur.execute(f"TRUNCATE TABLE {self._t(self.staging_schema, 'REGION_CURRENCY')}")
        write_pandas(
            self.conn, rc_df, table_name="REGION_CURRENCY",
            database=self.database, schema=self.staging_schema, quote_identifiers=False,
        )

    def normalise(
        self, elt: pd.DataFrame, run_id: str, as_of_date: str, treaty_currency: str = "USD"
    ) -> pd.DataFrame:
        cur = self.conn.cursor()
        input_table = self._t(self.staging_schema, "ELT_FX_INPUT_TMP")
        cur.execute(f"CREATE OR REPLACE TEMPORARY TABLE {input_table} LIKE {self._t(self.staging_schema, 'ELT')}")
        write_pandas(
            self.conn, elt[_ELT_COLS].assign(run_id=run_id), table_name="ELT_FX_INPUT_TMP",
            database=self.database, schema=self.staging_schema, quote_identifiers=False,
        )

        loss_sql = ", ".join(f"e.{c} * f.rate_to_treaty_currency AS {c}" for c in LOSS_COLUMNS)
        sql = f"""
            SELECT e.event_id, e.annual_rate, {loss_sql}, e.peril, e.region,
                   rc.currency, f.rate_to_treaty_currency AS fx_rate
            FROM {input_table} e
            LEFT JOIN {self._t(self.staging_schema, 'REGION_CURRENCY')} rc ON e.region = rc.region
            LEFT JOIN {self._t(self.staging_schema, 'FX_RATES')} f
                   ON f.currency = rc.currency AND f.date = %s
        """
        result = cur.execute(sql, (as_of_date,)).fetch_pandas_all()

        missing = result["FX_RATE"].isna()
        if missing.any():
            bad = sorted(result.loc[missing, "REGION"].unique().tolist())
            raise MissingFxRateError(f"no FX rate found for region(s) {bad} on {as_of_date}")

        result["TREATY_CURRENCY"] = treaty_currency
        write_pandas(
            self.conn, result.assign(RUN_ID=run_id), table_name="ELT_FX_NORMALISED",
            database=self.database, schema=self.staging_schema, quote_identifiers=False,
        )

        cur.execute(
            f"INSERT INTO {self._t(self.audit_schema, 'CONTROL_TOTALS')} "
            "(run_id, zone, dataset, row_count, sum_annual_rate, sum_mean_loss) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (run_id, "STAGING", "ELT_FX_NORMALISED", len(result),
             float(result["ANNUAL_RATE"].sum()), float(result["MEAN_LOSS"].sum())),
        )
        return result

    def close(self) -> None:
        self.conn.close()
