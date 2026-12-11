import duckdb
import pandas as pd

from .engine import FALLBACK_LEVEL_KEYS, LOSS_COLUMNS_SCALED_BY_FACTOR, UnmatchedLoadingFactorError

_LEVEL_FILTER_SQL = {
    "bu_region_peril": "bu IS NOT NULL AND region IS NOT NULL",
    "bu_peril": "bu IS NOT NULL AND region IS NULL",
    "region_peril": "bu IS NULL AND region IS NOT NULL",
    "peril_default": "bu IS NULL AND region IS NULL",
}


def _join_clause(level: str, alias: str, bu: str | None, params: list) -> tuple[str, str]:
    keys = FALLBACK_LEVEL_KEYS[level]
    on_parts = [f"e.{k} = {alias}.{k}" for k in keys if k != "bu"]
    select_keys = [k for k in keys if k != "bu"]
    where_sql = _LEVEL_FILTER_SQL[level]

    if "bu" in keys:
        on_parts.append(f"{alias}.bu = ?")
        params.append(bu)

    group_cols = ", ".join(select_keys) if select_keys else ""
    subquery = (
        f"SELECT {group_cols}{', ' if group_cols else ''}MIN(factor) AS factor "
        f"FROM matrix WHERE {where_sql} "
        f"{'GROUP BY ' + group_cols if group_cols else ''}"
    )
    join_sql = f"LEFT JOIN ({subquery}) {alias} ON {' AND '.join(on_parts)}"
    return join_sql, alias


def run_sql_loading_factors(
    elt: pd.DataFrame, matrix: pd.DataFrame, fallback_levels: list[str], bu: str | None = None
) -> pd.DataFrame:
    """Single set-based SQL query (COALESCE over N LEFT JOINs, no row loop),
    run on DuckDB, mirroring resolve_loading_factors/apply_loading_factors
    in engine.py - used to prove the SQL version gives identical results."""
    con = duckdb.connect()
    con.register("elt", elt)
    con.register("matrix", matrix)

    reachable_levels = [lvl for lvl in fallback_levels if "bu" not in FALLBACK_LEVEL_KEYS[lvl] or bu is not None]

    params: list = []
    joins = []
    aliases = []
    for i, level in enumerate(reachable_levels):
        alias = f"j{i}"
        join_sql, alias = _join_clause(level, alias, bu, params)
        joins.append(join_sql)
        aliases.append((alias, level))

    coalesce_factor = "COALESCE(" + ", ".join(f"{a}.factor" for a, _ in aliases) + ")"
    level_cases = ", ".join(f"CASE WHEN {a}.factor IS NOT NULL THEN '{lvl}' END" for a, lvl in aliases)
    coalesce_level = f"COALESCE({level_cases})"

    sql = (
        f"SELECT e.*, {coalesce_factor} AS factor, {coalesce_level} AS loading_fallback_level "
        f"FROM elt e {' '.join(joins)}"
    )
    result = con.execute(sql, params).fetchdf()
    con.close()

    if result["factor"].isna().any():
        bad_events = result.loc[result["factor"].isna(), "event_id"].tolist()
        raise UnmatchedLoadingFactorError(
            f"no loading factor found (not even at peril-default level) for "
            f"event_id(s): {bad_events}"
        )

    for col in LOSS_COLUMNS_SCALED_BY_FACTOR:
        result[col] = result[col] * result["factor"]
    return result
