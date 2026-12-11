"""Persists every pipeline stage's output - and the reference/dimension
tables that give ids like peril, region, BU, treaty and event a meaningful
value to look up - into real Snowflake tables, so the data can be
physically browsed (e.g. before building a UI on top of it).

Composes with, rather than duplicates, the existing per-step Snowflake
backends: ELT landing/staging reuses src/ingest/snowflake_backend.py,
FX normalisation reuses src/fx/snowflake_normaliser.py, and treaty
recoveries/run lineage reuse src/audit/lineage.py. This module covers
everything those don't yet: exposure data, reference tables, the loaded
ELT, loading factor / GLOB reference tables, the PLT and its adjusted/
BU-split variants, and the post-sim adjustment audit log.
"""
import pandas as pd
import snowflake.connector
from snowflake.connector.pandas_tools import write_pandas


class PhysicalDemoWriter:
    def __init__(self, config: dict):
        conn_cfg = config["connection"]
        self.database = conn_cfg["database"]
        self.schemas = config["schemas"]
        self.conn = snowflake.connector.connect(connection_name=conn_cfg["name"])

    def _t(self, schema_key: str, table: str) -> str:
        return f"{self.database}.{self.schemas[schema_key]}.{table}"

    def ensure_tables(self) -> None:
        cur = self.conn.cursor()
        statements = [
            (f"{self._t('staging', 'REF_PERIL')} (peril_id NUMBER, peril_code STRING, peril_name STRING, "
             "peril_category STRING, description STRING)"),
            (f"{self._t('staging', 'REF_REGION')} (region_id NUMBER, region_code STRING, region_name STRING, "
             "country STRING, description STRING)"),
            (f"{self._t('staging', 'REF_BUSINESS_UNIT')} (bu_id NUMBER, bu_code STRING, bu_name STRING, division STRING)"),
            (f"{self._t('staging', 'REF_TREATY')} (treaty_id NUMBER, treaty_name STRING, cedant_name STRING, "
             "inception_date DATE, expiry_date DATE)"),
            (f"{self._t('staging', 'REF_EVENT')} (event_id NUMBER, peril STRING, region STRING, "
             "severity_band STRING, event_name STRING, run_id STRING)"),
            (f"{self._t('staging', 'TREATY_DEFINITIONS')} (treaty_id NUMBER, type STRING, currency STRING, "
             "premium FLOAT, share FLOAT, per_occ_cap FLOAT, retention FLOAT, layer_limit FLOAT, "
             "num_reinstatements NUMBER, reinstatement_rate FLOAT, annual_retention FLOAT, "
             "annual_limit FLOAT, run_id STRING)"),
            (f"{self._t('landing', 'EXPOSURE_RAW')} (location_id NUMBER, policy_id NUMBER, bu_code STRING, "
             "region_code STRING, peril_code STRING, line_of_business STRING, construction_type STRING, "
             "occupancy STRING, year_built NUMBER, latitude FLOAT, longitude FLOAT, tiv FLOAT, "
             "policy_limit FLOAT, policy_deductible FLOAT, run_id STRING)"),
            (f"{self._t('staging', 'EXPOSURE')} (location_id NUMBER, policy_id NUMBER, bu_code STRING, "
             "region_code STRING, peril_code STRING, line_of_business STRING, construction_type STRING, "
             "occupancy STRING, year_built NUMBER, latitude FLOAT, longitude FLOAT, tiv FLOAT, "
             "policy_limit FLOAT, policy_deductible FLOAT, run_id STRING)"),
            (f"{self._t('staging', 'ELT_LOADED')} (event_id NUMBER, annual_rate FLOAT, mean_loss FLOAT, "
             "std_indep FLOAT, std_corr FLOAT, max_exposure FLOAT, peril STRING, region STRING, "
             "factor FLOAT, loading_fallback_level STRING, run_id STRING)"),
            (f"{self._t('staging', 'LOADING_FACTOR_MATRIX')} (bu STRING, region STRING, peril STRING, "
             "factor FLOAT, run_id STRING)"),
            (f"{self._t('staging', 'GLOB_FRACTIONS')} (peril STRING, region STRING, bu STRING, "
             "fraction FLOAT, run_id STRING)"),
            (f"{self._t('simulation', 'PLT')} (year_id NUMBER, event_id NUMBER, loss_amount FLOAT, "
             "event_seq NUMBER, run_id STRING)"),
            (f"{self._t('simulation', 'PLT_ADJUSTED')} (year_id NUMBER, event_id NUMBER, loss_amount FLOAT, "
             "event_seq NUMBER, run_id STRING)"),
            (f"{self._t('simulation', 'PLT_BU_SPLIT')} (year_id NUMBER, event_id NUMBER, event_seq NUMBER, "
             "bu STRING, loss_amount FLOAT, run_id STRING)"),
            (f"{self._t('audit', 'ADJUSTMENT_LOG')} (run_id STRING, year_id NUMBER, event_id NUMBER, "
             "event_seq NUMBER, original_loss_amount FLOAT, adjusted_loss_amount FLOAT, multiplier FLOAT, "
             "reason_code STRING, approver STRING, adjusted_at TIMESTAMP_NTZ)"),
        ]
        for stmt in statements:
            cur.execute(f"CREATE TABLE IF NOT EXISTS {stmt}")

    def _replace(self, schema_key: str, table: str, df: pd.DataFrame) -> None:
        """Truncate-and-reload - for small, static reference tables."""
        cur = self.conn.cursor()
        cur.execute(f"TRUNCATE TABLE IF EXISTS {self._t(schema_key, table)}")
        frame = df.copy()
        frame.columns = [c.upper() for c in frame.columns]
        write_pandas(self.conn, frame, table_name=table, database=self.database,
                     schema=self.schemas[schema_key], quote_identifiers=False)

    def _append(self, schema_key: str, table: str, df: pd.DataFrame, run_id: str) -> None:
        frame = df.copy()
        if "run_id" not in frame.columns:
            frame = frame.assign(run_id=run_id)
        frame.columns = [c.upper() for c in frame.columns]
        write_pandas(self.conn, frame, table_name=table, database=self.database,
                     schema=self.schemas[schema_key], quote_identifiers=False)

    # --- reference / dimension tables (truncate + reload each run) ---
    def write_peril_reference(self, df: pd.DataFrame) -> None:
        self._replace("staging", "REF_PERIL", df)

    def write_region_reference(self, df: pd.DataFrame) -> None:
        self._replace("staging", "REF_REGION", df)

    def write_business_unit_reference(self, df: pd.DataFrame) -> None:
        self._replace("staging", "REF_BUSINESS_UNIT", df)

    def write_treaty_reference(self, df: pd.DataFrame) -> None:
        self._replace("staging", "REF_TREATY", df)

    # --- run-scoped stage output tables (append, tagged by run_id) ---
    def write_event_reference(self, df: pd.DataFrame, run_id: str) -> None:
        self._append("staging", "REF_EVENT", df, run_id)

    def write_treaty_definitions(self, df: pd.DataFrame, run_id: str) -> None:
        frame = df.rename(columns={"limit": "layer_limit"})
        self._append("staging", "TREATY_DEFINITIONS", frame, run_id)

    def write_exposure(self, df: pd.DataFrame, run_id: str) -> None:
        self._append("landing", "EXPOSURE_RAW", df, run_id)
        self._append("staging", "EXPOSURE", df, run_id)

    def write_loaded_elt(self, df: pd.DataFrame, run_id: str) -> None:
        self._append("staging", "ELT_LOADED", df, run_id)

    def write_loading_factor_matrix(self, df: pd.DataFrame, run_id: str) -> None:
        self._append("staging", "LOADING_FACTOR_MATRIX", df, run_id)

    def write_glob_fractions(self, df: pd.DataFrame, run_id: str) -> None:
        self._append("staging", "GLOB_FRACTIONS", df, run_id)

    def write_plt(self, df: pd.DataFrame, run_id: str) -> None:
        self._append("simulation", "PLT", df, run_id)

    def write_plt_adjusted(self, df: pd.DataFrame, run_id: str) -> None:
        self._append("simulation", "PLT_ADJUSTED", df, run_id)

    def write_plt_bu_split(self, df: pd.DataFrame, run_id: str) -> None:
        self._append("simulation", "PLT_BU_SPLIT", df, run_id)

    def write_adjustment_log(self, df: pd.DataFrame, run_id: str) -> None:
        frame = df.rename(columns={"timestamp": "adjusted_at"})
        # adjusted_at is tz-aware (pd.Timestamp.now("UTC")); write_pandas
        # warns and can mis-write tz-aware datetimes into a TIMESTAMP_NTZ
        # column, so drop the tzinfo (already UTC) before writing.
        frame["adjusted_at"] = pd.to_datetime(frame["adjusted_at"]).dt.tz_localize(None)
        self._append("audit", "ADJUSTMENT_LOG", frame, run_id)

    def close(self) -> None:
        self.conn.close()
