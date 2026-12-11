import duckdb
import pandas as pd


def run_sql_xl_with_reinstatements(
    plt: pd.DataFrame,
    retention: float,
    limit: float,
    num_reinstatements: int,
    reinstatement_rate: float,
    premium: float,
) -> pd.DataFrame:
    """Single set-based SQL query (running sums via a window function,
    ordered by event_seq within year - no procedural/recursive loop), run
    on DuckDB. Mirrors src/treaty/xl.py's closed-form vectorised Python
    reference exactly - used to prove the two give identical recoveries."""
    retention, limit = float(retention), float(limit)
    total_year_cap = limit * (1 + int(num_reinstatements))
    reinstatement_rate, premium = float(reinstatement_rate), float(premium)

    con = duckdb.connect()
    con.register("plt", plt)

    sql = f"""
        WITH capped AS (
            SELECT year_id, event_id, event_seq,
                   LEAST(GREATEST(loss_amount - {retention}, 0), {limit}) AS per_occ_capped
            FROM plt
        ),
        cum AS (
            SELECT *,
                   COALESCE(SUM(per_occ_capped) OVER (
                       PARTITION BY year_id ORDER BY event_seq
                       ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
                   ), 0) AS cum_before
            FROM capped
        ),
        rec AS (
            SELECT *,
                   LEAST(per_occ_capped, GREATEST({total_year_cap} - cum_before, 0)) AS recovery
            FROM cum
        )
        SELECT year_id, event_id, event_seq, recovery,
               GREATEST(
                   LEAST(cum_before + recovery, {total_year_cap}) - GREATEST(cum_before, {limit}),
                   0
               ) AS reinstated_amount,
               GREATEST(
                   LEAST(cum_before + recovery, {total_year_cap}) - GREATEST(cum_before, {limit}),
                   0
               ) * {premium} / {limit} * {reinstatement_rate} AS reinstatement_premium
        FROM rec
        ORDER BY year_id, event_seq
    """
    result = con.execute(sql).fetchdf()
    con.close()
    return result
