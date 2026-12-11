# Chubb G-Risk Guided Dashboard

A local Angular + FastAPI dashboard for browsing the chubb-grisk-poc pipeline's
Snowflake data: the business process, every stage's data tables, and the
final treaty-recovery output. Mostly read-only - the one exception is the
Admin tab, which can trigger a brand new full pipeline run on request.

## Architecture

- **Backend** (`backend/`): FastAPI, queries Snowflake directly via the
  project's existing `chubb_grisk` named connection (same one the rest of
  the project uses - no new credentials). Runs on **port 8010**.
- **Frontend** (`frontend/`): Angular 22 + Angular Material + Chart.js
  (via ng2-charts). Runs on **port 4210**.

## Running it

**Backend** (uses the project's existing Python venv, which already has
FastAPI/uvicorn/snowflake-connector-python installed):

```bash
cd ui/backend
../../.venv/Scripts/python.exe -m uvicorn main:app --port 8010 --host 127.0.0.1
```

**Frontend** (separate terminal):

```bash
cd ui/frontend
npm start -- --port 4210
```

Then open **http://localhost:4210**.

## What's in it

Six tabs:

1. **Business Process** - a guided, expandable walkthrough of all 9 major
   stages (exposure data through treaty application), each with its
   business purpose, technical implementation, and which Snowflake tables
   hold its output. Click a table chip to jump straight to it in the Data
   Explorer.
2. **Data Explorer** - every table in the pipeline, grouped by Snowflake
   zone (LANDING/STAGING/SIMULATION/PRODUCTION/AUDIT), with a paginated
   grid of real data. Reference tables (perils, regions, business units,
   treaties) are the same across every run; everything else is scoped to
   the run selected in the top-right picker.
3. **Final Output** - KPI cards, charts (gross loss by year/peril/business
   unit, recoveries by treaty type) and a top-10-treaties table, all
   computed live via SQL against the selected run's Snowflake tables.
4. **Audit & Lineage** - the data-flow funnel through LANDING/STAGING,
   loading-factor fallback-level breakdown, the post-simulation adjustment
   audit trail (before/after), and the centerpiece: an interactive lineage
   trace explorer. Click any recovery in the candidate list and watch the
   full chain animate through real data - run/seed, the modelled event,
   the loading factor applied (and which fallback level resolved it), the
   simulated loss, the post-simulation adjustment, and finally what the
   treaty recovered. AGG-treaty recoveries are excluded from the trace list
   since they're whole-year aggregates, not tied to a single event.
5. **Lineage Map** - the end-to-end business-domain view: the same 9
   stages as Business Process, but rendered as a connected chain from
   Exposure Data down to Treaty Application/Audit, each domain's card
   showing the live row count of every table it writes for the selected
   run (dashed chips are shared reference tables, not run-scoped). Click
   any chip to jump to it in the Data Explorer - a lineage map you can
   actually click through, not just read.
6. **Admin** - the one tab that writes: pick a number of exposure
   locations (10-5,000) and an optional seed, click Start, and watch a
   brand new, fully independent demo run execute end to end against
   Snowflake in real time (progress log streams in via polling). A run
   gets its own `admin-<id>` run_id, so it never touches existing data.
   Typically takes 1-3 minutes - dominated by applying all 50 treaties
   (including real Snowpark UDTF calls), not by the exposure count. When
   it finishes, "View this run" switches the toolbar's run picker to the
   new run and jumps to Final Output.

## Notes

- The run picker in the top toolbar controls which run's data the Data
  Explorer and Final Output tabs show (reference tables aren't run-scoped).
- CORS on the backend is locked to `http://localhost:4210` - if you serve
  the frontend from a different port, update `main.py`'s `allow_origins`.
