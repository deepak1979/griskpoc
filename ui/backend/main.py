"""Guided-dashboard API for the Chubb G-Risk -> Snowflake prototype.
Every endpoint queries Snowflake directly (via the project's existing
`chubb_grisk` named connection) and returns JSON for the Angular frontend.
Read-only, except the Admin tab's /api/admin/* endpoints, which run a full
new pipeline demo run (writes new rows to Snowflake) on request.
"""
import math
import sys
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from catalog import TABLE_CATALOG, PROCESS_STEPS, ZONES
from snowflake_client import query_df, query_one

# project root is two levels up from ui/backend/main.py - add it so
# `src.physical.run_demo` (and everything it imports) resolves the same
# way it does for the rest of the project.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.physical.run_demo import run_physical_demo  # noqa: E402

app = FastAPI(title="Chubb G-Risk Dashboard API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4210"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_CATALOG_BY_KEY = {f"{t['schema']}.{t['table']}": t for t in TABLE_CATALOG}
_DATABASE = "GRISK_POC"


def _clean(df):
    """NaN/NaT -> None so FastAPI's JSON encoder doesn't choke on them.
    df.where(df.notnull(), None) looks right but silently fails on float
    columns: assigning None into a float64 ndarray coerces it straight
    back to NaN, so the replacement has to happen after converting to
    plain Python records instead."""
    records = df.to_dict(orient="records")
    for row in records:
        for key, value in row.items():
            if isinstance(value, float) and math.isnan(value):
                row[key] = None
    return records


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/runs")
def list_runs():
    df = query_df(
        f"SELECT RUN_ID, SEED, INPUT_HASH, CREATED_AT FROM {_DATABASE}.AUDIT.RUN_LOG "
        "ORDER BY CREATED_AT DESC LIMIT 50"
    )
    return _clean(df)


@app.get("/api/catalog")
def catalog():
    return {"zones": ZONES, "tables": TABLE_CATALOG}


@app.get("/api/process")
def process():
    return PROCESS_STEPS


@app.get("/api/lineage/domains")
def lineage_domains(run_id: str | None = None):
    """The same PROCESS_STEPS business domains the Business Process tab
    narrates, but each domain's tables enriched with a live row count for
    the selected run - what the Lineage Map tab renders as a connected
    end-to-end flow from Exposure through to the final output."""
    domains = []
    for step in PROCESS_STEPS:
        tables = []
        for fq_key in step["tables"]:
            meta = _CATALOG_BY_KEY.get(fq_key)
            if meta is None:
                continue
            fq_table = f"{_DATABASE}.{meta['schema']}.{meta['table']}"
            where_clause, params = "", ()
            if meta["run_scoped"] and run_id:
                where_clause, params = "WHERE RUN_ID = %s", (run_id,)
            count_row = query_one(f"SELECT COUNT(*) FROM {fq_table} {where_clause}", params)
            tables.append({
                "schema": meta["schema"], "table": meta["table"], "label": meta["label"],
                "run_scoped": meta["run_scoped"], "row_count": int(count_row[0]),
            })
        domains.append({"id": step["id"], "title": step["title"], "tables": tables})
    return domains


@app.get("/api/reference/perils")
def ref_perils():
    return _clean(query_df(f"SELECT * FROM {_DATABASE}.STAGING.REF_PERIL ORDER BY PERIL_ID"))


@app.get("/api/reference/regions")
def ref_regions():
    return _clean(query_df(f"SELECT * FROM {_DATABASE}.STAGING.REF_REGION ORDER BY REGION_ID"))


@app.get("/api/reference/business-units")
def ref_business_units():
    return _clean(query_df(f"SELECT * FROM {_DATABASE}.STAGING.REF_BUSINESS_UNIT ORDER BY BU_ID"))


@app.get("/api/reference/treaties")
def ref_treaties():
    return _clean(query_df(f"SELECT * FROM {_DATABASE}.STAGING.REF_TREATY ORDER BY TREATY_ID"))


@app.get("/api/tables/{schema}/{table}")
def table_data(schema: str, table: str, run_id: str | None = None,
               limit: int = Query(50, le=500), offset: int = Query(0, ge=0)):
    key = f"{schema.upper()}.{table.upper()}"
    meta = _CATALOG_BY_KEY.get(key)
    if meta is None:
        raise HTTPException(404, f"Unknown table {key}")

    fq_table = f"{_DATABASE}.{meta['schema']}.{meta['table']}"
    where_clause = ""
    params: tuple = ()
    if meta["run_scoped"] and run_id:
        where_clause = "WHERE RUN_ID = %s"
        params = (run_id,)

    total_row = query_one(f"SELECT COUNT(*) FROM {fq_table} {where_clause}", params)
    total = int(total_row[0])

    rows_df = query_df(
        f"SELECT * FROM {fq_table} {where_clause} LIMIT %s OFFSET %s", params + (limit, offset)
    )
    return {
        "schema": meta["schema"], "table": meta["table"], "label": meta["label"],
        "description": meta["description"], "run_scoped": meta["run_scoped"],
        "total": total, "limit": limit, "offset": offset,
        "columns": list(rows_df.columns), "rows": _clean(rows_df),
    }


def _safe(value):
    if value is None:
        return 0
    if isinstance(value, float) and math.isnan(value):
        return 0
    return value


@app.get("/api/output/summary")
def output_summary(run_id: str):
    tiv = query_one(f"SELECT SUM(TIV) FROM {_DATABASE}.STAGING.EXPOSURE WHERE RUN_ID = %s", (run_id,))
    gross = query_one(f"SELECT SUM(LOSS_AMOUNT) FROM {_DATABASE}.SIMULATION.PLT_ADJUSTED WHERE RUN_ID = %s", (run_id,))
    recoveries = query_one(f"SELECT SUM(RECOVERY) FROM {_DATABASE}.PRODUCTION.RECOVERIES WHERE RUN_ID = %s", (run_id,))
    n_events = query_one(f"SELECT COUNT(*) FROM {_DATABASE}.STAGING.ELT WHERE RUN_ID = %s", (run_id,))
    n_treaties = query_one(f"SELECT COUNT(*) FROM {_DATABASE}.STAGING.TREATY_DEFINITIONS WHERE RUN_ID = %s", (run_id,))
    n_locations = query_one(
        f"SELECT COUNT(DISTINCT LOCATION_ID) FROM {_DATABASE}.STAGING.EXPOSURE WHERE RUN_ID = %s", (run_id,)
    )
    return {
        "run_id": run_id,
        "total_tiv": _safe(tiv[0]),
        "total_gross_loss": _safe(gross[0]),
        "total_recoveries": _safe(recoveries[0]),
        "num_events": _safe(n_events[0]),
        "num_treaties": _safe(n_treaties[0]),
        "num_locations": _safe(n_locations[0]),
    }


@app.get("/api/output/gross-by-year")
def gross_by_year(run_id: str):
    df = query_df(
        f"SELECT YEAR_ID, SUM(LOSS_AMOUNT) AS GROSS_LOSS FROM {_DATABASE}.SIMULATION.PLT_ADJUSTED "
        "WHERE RUN_ID = %s GROUP BY YEAR_ID ORDER BY YEAR_ID", (run_id,)
    )
    return _clean(df)


@app.get("/api/output/recoveries-by-type")
def recoveries_by_type(run_id: str):
    df = query_df(
        f"""SELECT td.TYPE, SUM(r.RECOVERY) AS TOTAL_RECOVERY, COUNT(DISTINCT r.TREATY_ID) AS N_TREATIES
            FROM {_DATABASE}.PRODUCTION.RECOVERIES r
            JOIN {_DATABASE}.STAGING.TREATY_DEFINITIONS td
                 ON td.TREATY_ID = r.TREATY_ID AND td.RUN_ID = r.RUN_ID
            WHERE r.RUN_ID = %s
            GROUP BY td.TYPE ORDER BY TOTAL_RECOVERY DESC""", (run_id,)
    )
    return _clean(df)


@app.get("/api/output/top-treaties")
def top_treaties(run_id: str, limit: int = 10):
    df = query_df(
        f"""SELECT r.TREATY_ID, rt.TREATY_NAME, rt.CEDANT_NAME, td.TYPE,
                   SUM(r.RECOVERY) AS TOTAL_RECOVERY
            FROM {_DATABASE}.PRODUCTION.RECOVERIES r
            JOIN {_DATABASE}.STAGING.REF_TREATY rt ON rt.TREATY_ID = r.TREATY_ID
            JOIN {_DATABASE}.STAGING.TREATY_DEFINITIONS td
                 ON td.TREATY_ID = r.TREATY_ID AND td.RUN_ID = r.RUN_ID
            WHERE r.RUN_ID = %s
            GROUP BY r.TREATY_ID, rt.TREATY_NAME, rt.CEDANT_NAME, td.TYPE
            ORDER BY TOTAL_RECOVERY DESC LIMIT %s""", (run_id, limit)
    )
    return _clean(df)


@app.get("/api/output/gross-by-peril")
def gross_by_peril(run_id: str):
    df = query_df(
        f"""SELECT e.PERIL, rp.PERIL_NAME, SUM(p.LOSS_AMOUNT) AS GROSS_LOSS
            FROM {_DATABASE}.SIMULATION.PLT_ADJUSTED p
            JOIN {_DATABASE}.STAGING.ELT e ON e.EVENT_ID = p.EVENT_ID AND e.RUN_ID = p.RUN_ID
            JOIN {_DATABASE}.STAGING.REF_PERIL rp ON rp.PERIL_CODE = e.PERIL
            WHERE p.RUN_ID = %s
            GROUP BY e.PERIL, rp.PERIL_NAME ORDER BY GROSS_LOSS DESC""", (run_id,)
    )
    return _clean(df)


@app.get("/api/output/gross-by-bu")
def gross_by_bu(run_id: str):
    df = query_df(
        f"""SELECT s.BU, bu.BU_NAME, SUM(s.LOSS_AMOUNT) AS GROSS_LOSS
            FROM {_DATABASE}.SIMULATION.PLT_BU_SPLIT s
            JOIN {_DATABASE}.STAGING.REF_BUSINESS_UNIT bu ON bu.BU_CODE = s.BU
            WHERE s.RUN_ID = %s
            GROUP BY s.BU, bu.BU_NAME ORDER BY GROSS_LOSS DESC""", (run_id,)
    )
    return _clean(df)


# ---------------------------------------------------------------- AUDIT & LINEAGE

@app.get("/api/audit/run-info")
def audit_run_info(run_id: str):
    row = query_one(
        f"SELECT RUN_ID, SEED, INPUT_HASH, CREATED_AT FROM {_DATABASE}.AUDIT.RUN_LOG WHERE RUN_ID = %s",
        (run_id,),
    )
    if row is None:
        raise HTTPException(404, f"No run_log entry for {run_id}")
    return {"run_id": row[0], "seed": row[1], "input_hash": row[2], "created_at": str(row[3])}


@app.get("/api/audit/control-totals")
def audit_control_totals(run_id: str):
    # PRODUCTION has one control-total row per treaty (50 of them) - too
    # many for a readable zone funnel, so it's summarised separately rather
    # than drowning out the LANDING/STAGING ingestion rows.
    ingestion = query_df(
        f"""SELECT ZONE, DATASET, ROW_COUNT, SUM_ANNUAL_RATE, SUM_MEAN_LOSS, LOADED_AT
            FROM {_DATABASE}.AUDIT.CONTROL_TOTALS
            WHERE RUN_ID = %s AND ZONE != 'PRODUCTION' ORDER BY LOADED_AT""", (run_id,)
    )
    production = query_one(
        f"""SELECT COUNT(*), SUM(ROW_COUNT), SUM(SUM_RECOVERY)
            FROM {_DATABASE}.AUDIT.CONTROL_TOTALS WHERE RUN_ID = %s AND ZONE = 'PRODUCTION'""", (run_id,)
    )
    return {
        "ingestion": _clean(ingestion),
        "production_summary": {
            "n_writes": production[0] or 0,
            "total_rows": production[1] or 0,
            "total_recovery": production[2] or 0,
        },
    }


@app.get("/api/audit/fallback-levels")
def audit_fallback_levels(run_id: str):
    df = query_df(
        f"""SELECT LOADING_FALLBACK_LEVEL, COUNT(*) AS N_EVENTS
            FROM {_DATABASE}.AUDIT.LOADING_FACTORS_USED WHERE RUN_ID = %s
            GROUP BY LOADING_FALLBACK_LEVEL ORDER BY N_EVENTS DESC""", (run_id,)
    )
    return _clean(df)


@app.get("/api/audit/adjustments")
def audit_adjustments(run_id: str):
    df = query_df(
        f"""SELECT REASON_CODE, APPROVER, COUNT(*) AS N_ROWS,
                   SUM(ORIGINAL_LOSS_AMOUNT) AS TOTAL_ORIGINAL, SUM(ADJUSTED_LOSS_AMOUNT) AS TOTAL_ADJUSTED,
                   AVG(MULTIPLIER) AS AVG_MULTIPLIER, MAX(ADJUSTED_AT) AS ADJUSTED_AT
            FROM {_DATABASE}.AUDIT.ADJUSTMENT_LOG WHERE RUN_ID = %s
            GROUP BY REASON_CODE, APPROVER ORDER BY ADJUSTED_AT""", (run_id,)
    )
    return _clean(df)


@app.get("/api/audit/lineage-candidates")
def audit_lineage_candidates(run_id: str, limit: int = 15):
    df = query_df(
        f"""SELECT r.EVENT_ID, r.YEAR_ID, r.EVENT_SEQ, r.TREATY_ID, rt.TREATY_NAME, td.TYPE,
                   r.RECOVERY, re.EVENT_NAME, re.SEVERITY_BAND
            FROM {_DATABASE}.PRODUCTION.RECOVERIES r
            JOIN {_DATABASE}.STAGING.REF_TREATY rt ON rt.TREATY_ID = r.TREATY_ID
            JOIN {_DATABASE}.STAGING.TREATY_DEFINITIONS td
                 ON td.TREATY_ID = r.TREATY_ID AND td.RUN_ID = r.RUN_ID
            LEFT JOIN {_DATABASE}.STAGING.REF_EVENT re ON re.EVENT_ID = r.EVENT_ID AND re.RUN_ID = r.RUN_ID
            WHERE r.RUN_ID = %s AND r.EVENT_ID != 0 AND r.RECOVERY > 0
            ORDER BY r.RECOVERY DESC LIMIT %s""", (run_id, limit)
    )
    return _clean(df)


@app.get("/api/audit/trace")
def audit_trace(run_id: str, event_id: int, year_id: int, treaty_id: int):
    run = query_one(
        f"SELECT SEED, INPUT_HASH, CREATED_AT FROM {_DATABASE}.AUDIT.RUN_LOG WHERE RUN_ID = %s", (run_id,)
    )
    if run is None:
        raise HTTPException(404, "Unknown run")

    exposure = query_one(
        f"""SELECT e.PERIL, rp.PERIL_NAME, e.REGION, rr.REGION_NAME, e.MEAN_LOSS, e.ANNUAL_RATE,
                   re.EVENT_NAME, re.SEVERITY_BAND
            FROM {_DATABASE}.STAGING.ELT e
            JOIN {_DATABASE}.STAGING.REF_PERIL rp ON rp.PERIL_CODE = e.PERIL
            JOIN {_DATABASE}.STAGING.REF_REGION rr ON rr.REGION_CODE = e.REGION
            LEFT JOIN {_DATABASE}.STAGING.REF_EVENT re ON re.EVENT_ID = e.EVENT_ID AND re.RUN_ID = e.RUN_ID
            WHERE e.RUN_ID = %s AND e.EVENT_ID = %s""", (run_id, event_id)
    )

    factor = query_one(
        f"""SELECT FACTOR, LOADING_FALLBACK_LEVEL FROM {_DATABASE}.AUDIT.LOADING_FACTORS_USED
            WHERE RUN_ID = %s AND EVENT_ID = %s""", (run_id, event_id)
    )

    event_seq_row = query_one(
        f"""SELECT EVENT_SEQ FROM {_DATABASE}.PRODUCTION.RECOVERIES
            WHERE RUN_ID = %s AND EVENT_ID = %s AND YEAR_ID = %s AND TREATY_ID = %s""",
        (run_id, event_id, year_id, treaty_id),
    )
    event_seq = event_seq_row[0] if event_seq_row else None

    simulated = query_one(
        f"""SELECT LOSS_AMOUNT FROM {_DATABASE}.SIMULATION.PLT
            WHERE RUN_ID = %s AND EVENT_ID = %s AND YEAR_ID = %s AND EVENT_SEQ = %s""",
        (run_id, event_id, year_id, event_seq),
    )

    adjustment = query_one(
        f"""SELECT ORIGINAL_LOSS_AMOUNT, ADJUSTED_LOSS_AMOUNT, MULTIPLIER, REASON_CODE, APPROVER
            FROM {_DATABASE}.AUDIT.ADJUSTMENT_LOG
            WHERE RUN_ID = %s AND EVENT_ID = %s AND YEAR_ID = %s AND EVENT_SEQ = %s""",
        (run_id, event_id, year_id, event_seq),
    )

    treaty = query_one(
        f"""SELECT rt.TREATY_NAME, rt.CEDANT_NAME, td.TYPE, r.RECOVERY
            FROM {_DATABASE}.PRODUCTION.RECOVERIES r
            JOIN {_DATABASE}.STAGING.REF_TREATY rt ON rt.TREATY_ID = r.TREATY_ID
            JOIN {_DATABASE}.STAGING.TREATY_DEFINITIONS td ON td.TREATY_ID = r.TREATY_ID AND td.RUN_ID = r.RUN_ID
            WHERE r.RUN_ID = %s AND r.EVENT_ID = %s AND r.YEAR_ID = %s AND r.TREATY_ID = %s""",
        (run_id, event_id, year_id, treaty_id),
    )

    return {
        "run": {"seed": run[0], "input_hash": run[1], "created_at": str(run[2])},
        "exposure": {
            "peril": exposure[0], "peril_name": exposure[1], "region": exposure[2], "region_name": exposure[3],
            "mean_loss": exposure[4], "annual_rate": exposure[5], "event_name": exposure[6], "severity_band": exposure[7],
        } if exposure else None,
        "loading_factor": {"factor": factor[0], "level": factor[1]} if factor else None,
        "simulated_loss": simulated[0] if simulated else None,
        "event_seq": event_seq,
        "adjustment": {
            "original": adjustment[0], "adjusted": adjustment[1], "multiplier": adjustment[2],
            "reason_code": adjustment[3], "approver": adjustment[4],
        } if adjustment else None,
        "treaty": {
            "treaty_name": treaty[0], "cedant_name": treaty[1], "type": treaty[2], "recovery": treaty[3],
        } if treaty else None,
    }


# ---------------------------------------------------------------- ADMIN: new demo runs

MIN_LOCATIONS, MAX_LOCATIONS = 10, 5000

# In-memory job registry - this is a local dev tool with one user, so a
# simple dict is enough; a job's full record never needs to survive a
# backend restart.
_JOBS: dict[str, dict] = {}


class CreateRunRequest(BaseModel):
    num_locations: int = Field(..., ge=MIN_LOCATIONS, le=MAX_LOCATIONS)
    seed: int | None = None


def _run_job_in_background(job_id: str, run_id: str, num_locations: int, seed: int | None) -> None:
    job = _JOBS[job_id]

    def log(message: str) -> None:
        job["logs"].append(message)

    try:
        summary = run_physical_demo(run_id=run_id, num_locations=num_locations, seed=seed, log=log)
        job["status"] = "done"
        job["summary"] = summary
    except Exception as exc:  # noqa: BLE001 - surfaced to the UI, not swallowed
        job["status"] = "error"
        job["error"] = str(exc)


@app.post("/api/admin/create-run")
def admin_create_run(req: CreateRunRequest):
    job_id = uuid.uuid4().hex[:10]
    run_id = f"admin-{job_id}"
    _JOBS[job_id] = {
        "job_id": job_id,
        "run_id": run_id,
        "num_locations": req.num_locations,
        "seed": req.seed,
        "status": "running",
        "logs": [],
        "summary": None,
        "error": None,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    thread = threading.Thread(
        target=_run_job_in_background, args=(job_id, run_id, req.num_locations, req.seed), daemon=True
    )
    thread.start()
    return {"job_id": job_id, "run_id": run_id}


@app.get("/api/admin/jobs/{job_id}")
def admin_job_status(job_id: str):
    job = _JOBS.get(job_id)
    if job is None:
        raise HTTPException(404, f"Unknown job {job_id}")
    return job


@app.get("/api/admin/jobs")
def admin_list_jobs():
    return sorted(_JOBS.values(), key=lambda j: j["created_at"], reverse=True)
