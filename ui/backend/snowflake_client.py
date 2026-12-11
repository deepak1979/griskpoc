"""Thin Snowflake query helper for the dashboard API - reuses the same
named `chubb_grisk` CLI connection the rest of the project already uses,
so no new credentials are introduced."""
import threading

import pandas as pd
import snowflake.connector

_CONNECTION_NAME = "chubb_grisk"
_local = threading.local()


def _get_connection():
    conn = getattr(_local, "conn", None)
    if conn is None or conn.is_closed():
        conn = snowflake.connector.connect(connection_name=_CONNECTION_NAME)
        _local.conn = conn
    return conn


def query_df(sql: str, params: tuple = ()) -> pd.DataFrame:
    conn = _get_connection()
    cur = conn.cursor()
    cur.execute(sql, params)
    return cur.fetch_pandas_all()


def query_one(sql: str, params: tuple = ()):
    conn = _get_connection()
    cur = conn.cursor()
    cur.execute(sql, params)
    return cur.fetchone()
