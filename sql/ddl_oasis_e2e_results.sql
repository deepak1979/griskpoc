-- "Oasis E2E" demo: a self-contained synthetic exposure book, built to live
-- genuinely inside PiWind's own modeled coverage area (real areaperil grid,
-- real occupancy codes), so Oasis's real engine (keys lookup -> gulcalc ->
-- FM) can run on it for real - this is NOT Chubb's data and NOT the
-- "piwind_elt.csv" scenario (which starts from an aggregate ELT; this one
-- starts one step further upstream, from location-level exposure).
--
-- Naming convention for this whole scenario: every object gets the
-- OASIS_E2E_ prefix, and the wizard run_id is threaded straight into
-- AUDIT.OASIS_E2E_RUNS / PRODUCTION.OASIS_E2E_EVENT_LOSSES as OASIS_RUN_ID
-- when the job runs (see oasis-poc/write_results_e2e.py) - unlike
-- AUDIT.OASIS_REAL_RUNS, this run_id is a genuine foreign key back to the
-- same wizard run that uploaded oasis_e2e_elt.csv etc., not just a shared
-- event-numbering convention.

CREATE TABLE IF NOT EXISTS LANDING.OASIS_E2E_EXPOSURE_RAW (
    RUN_ID            STRING,
    PORT_NUMBER       NUMBER,
    ACC_NUMBER        STRING,
    LOC_NUMBER        NUMBER,
    LATITUDE          FLOAT,
    LONGITUDE         FLOAT,
    OCCUPANCY_CODE    NUMBER,
    CONSTRUCTION_CODE NUMBER,
    BUILDING_TIV      FLOAT,
    OTHER_TIV         FLOAT,
    CONTENTS_TIV      FLOAT,
    BI_TIV            FLOAT,
    LOC_CURRENCY      STRING,
    LOADED_AT         TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

CREATE TABLE IF NOT EXISTS AUDIT.OASIS_E2E_RUNS (
    RUN_ID            STRING,   -- = the wizard's own run_id (true FK, not just matching event_ids)
    RUN_TS            TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP(),
    MODEL_NAME        STRING,   -- 'PiWind-E2E'
    NUM_EVENTS        NUMBER,
    GUL_TOTAL         FLOAT,
    IL_TOTAL          FLOAT,
    RI_TOTAL          FLOAT,
    CEDED_TOTAL       FLOAT,
    ELAPSED_SECONDS   FLOAT,
    STATUS            STRING,
    ERROR_MESSAGE     STRING
);

CREATE TABLE IF NOT EXISTS PRODUCTION.OASIS_E2E_EVENT_LOSSES (
    RUN_ID            STRING,
    EVENT_ID          NUMBER,
    GUL_MEAN_LOSS     FLOAT,
    IL_MEAN_LOSS      FLOAT,
    RI_MEAN_LOSS      FLOAT
);
