-- ============================================================================
-- GRisk PoC - full schema bootstrap for a FRESH Snowflake account.
--
-- Reverse-engineered from the live, working GRISK_POC database (not just the
-- incremental ddl_*.sql files added step-by-step during development, which
-- individually do not cover everything - some tables were created lazily by
-- Python backends such as src/ingest/snowflake_backend.py and
-- src/audit/lineage.py on first run). Running this single file reproduces
-- that same end state on a brand-new account/database.
--
-- Usage:
--   snow sql -c <your_connection> -f sql/00_bootstrap_full_schema.sql
--
-- All statements are idempotent (CREATE ... IF NOT EXISTS), safe to re-run.
-- ============================================================================

CREATE DATABASE IF NOT EXISTS GRISK_POC;
USE DATABASE GRISK_POC;

CREATE WAREHOUSE IF NOT EXISTS COMPUTE_WH
    WAREHOUSE_SIZE = 'XSMALL'
    AUTO_SUSPEND = 300
    AUTO_RESUME = TRUE
    INITIALLY_SUSPENDED = TRUE;

-- ---------------------------------------------------------------- SCHEMAS
CREATE SCHEMA IF NOT EXISTS LANDING;
CREATE SCHEMA IF NOT EXISTS STAGING;
CREATE SCHEMA IF NOT EXISTS SIMULATION;
CREATE SCHEMA IF NOT EXISTS PRODUCTION;
CREATE SCHEMA IF NOT EXISTS AUDIT;
CREATE SCHEMA IF NOT EXISTS REPORTING;
CREATE SCHEMA IF NOT EXISTS APPS;
CREATE SCHEMA IF NOT EXISTS CONTAINERS;

-- ============================================================ LANDING
CREATE TABLE IF NOT EXISTS LANDING.ELT_RAW (
    EVENT_ID     NUMBER,
    ANNUAL_RATE  FLOAT,
    MEAN_LOSS    FLOAT,
    STD_INDEP    FLOAT,
    STD_CORR     FLOAT,
    MAX_EXPOSURE FLOAT,
    PERIL        STRING,
    REGION       STRING,
    RUN_ID       STRING,
    LOADED_AT    TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

CREATE TABLE IF NOT EXISTS LANDING.EXPOSURE_RAW (
    LOCATION_ID        NUMBER,
    POLICY_ID          NUMBER,
    BU_CODE            STRING,
    REGION_CODE        STRING,
    PERIL_CODE         STRING,
    LINE_OF_BUSINESS   STRING,
    CONSTRUCTION_TYPE  STRING,
    OCCUPANCY          STRING,
    YEAR_BUILT         NUMBER,
    LATITUDE           FLOAT,
    LONGITUDE          FLOAT,
    TIV                FLOAT,
    POLICY_LIMIT       FLOAT,
    POLICY_DEDUCTIBLE  FLOAT,
    RUN_ID             STRING
);

-- ============================================================ STAGING
CREATE TABLE IF NOT EXISTS STAGING.ELT (
    EVENT_ID     NUMBER,
    ANNUAL_RATE  FLOAT,
    MEAN_LOSS    FLOAT,
    STD_INDEP    FLOAT,
    STD_CORR     FLOAT,
    MAX_EXPOSURE FLOAT,
    PERIL        STRING,
    REGION       STRING,
    RUN_ID       STRING,
    LOADED_AT    TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

CREATE TABLE IF NOT EXISTS STAGING.EXPOSURE (
    LOCATION_ID        NUMBER,
    POLICY_ID          NUMBER,
    BU_CODE            STRING,
    REGION_CODE        STRING,
    PERIL_CODE         STRING,
    LINE_OF_BUSINESS   STRING,
    CONSTRUCTION_TYPE  STRING,
    OCCUPANCY          STRING,
    YEAR_BUILT         NUMBER,
    LATITUDE           FLOAT,
    LONGITUDE          FLOAT,
    TIV                FLOAT,
    POLICY_LIMIT       FLOAT,
    POLICY_DEDUCTIBLE  FLOAT,
    RUN_ID             STRING
);

CREATE TABLE IF NOT EXISTS STAGING.ELT_LOADED (
    EVENT_ID               NUMBER,
    ANNUAL_RATE            FLOAT,
    MEAN_LOSS              FLOAT,
    STD_INDEP              FLOAT,
    STD_CORR               FLOAT,
    MAX_EXPOSURE           FLOAT,
    PERIL                  STRING,
    REGION                 STRING,
    FACTOR                 FLOAT,
    LOADING_FALLBACK_LEVEL STRING,
    RUN_ID                 STRING
);

CREATE TABLE IF NOT EXISTS STAGING.ELT_FX_NORMALISED (
    EVENT_ID        NUMBER,
    ANNUAL_RATE     FLOAT,
    MEAN_LOSS       FLOAT,
    STD_INDEP       FLOAT,
    STD_CORR        FLOAT,
    MAX_EXPOSURE    FLOAT,
    PERIL           STRING,
    REGION          STRING,
    CURRENCY        STRING,
    FX_RATE         FLOAT,
    TREATY_CURRENCY STRING,
    RUN_ID          STRING,
    LOADED_AT       TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

CREATE TABLE IF NOT EXISTS STAGING.LOADING_FACTOR_MATRIX (
    BU     STRING,
    REGION STRING,
    PERIL  STRING,
    FACTOR FLOAT,
    RUN_ID STRING
);

CREATE TABLE IF NOT EXISTS STAGING.GLOB_FRACTIONS (
    PERIL    STRING,
    REGION   STRING,
    BU       STRING,
    FRACTION FLOAT,
    RUN_ID   STRING
);

CREATE TABLE IF NOT EXISTS STAGING.TREATY_DEFINITIONS (
    TREATY_ID           NUMBER,
    TYPE                STRING,
    CURRENCY            STRING,
    PREMIUM             FLOAT,
    SHARE               FLOAT,
    PER_OCC_CAP         FLOAT,
    RETENTION           FLOAT,
    LAYER_LIMIT         FLOAT,
    NUM_REINSTATEMENTS  NUMBER,
    REINSTATEMENT_RATE  FLOAT,
    ANNUAL_RETENTION    FLOAT,
    ANNUAL_LIMIT        FLOAT,
    RUN_ID              STRING
);

CREATE TABLE IF NOT EXISTS STAGING.FX_RATES (
    DATE                     DATE,
    CURRENCY                 STRING,
    RATE_TO_TREATY_CURRENCY  FLOAT
);

CREATE TABLE IF NOT EXISTS STAGING.REGION_CURRENCY (
    REGION   STRING,
    CURRENCY STRING
);

-- Reference / dimension tables (src/physical/snowflake_physical.py)
CREATE TABLE IF NOT EXISTS STAGING.REF_PERIL (
    PERIL_ID NUMBER, PERIL_CODE STRING, PERIL_NAME STRING,
    PERIL_CATEGORY STRING, DESCRIPTION STRING
);
CREATE TABLE IF NOT EXISTS STAGING.REF_REGION (
    REGION_ID NUMBER, REGION_CODE STRING, REGION_NAME STRING,
    COUNTRY STRING, DESCRIPTION STRING
);
CREATE TABLE IF NOT EXISTS STAGING.REF_BUSINESS_UNIT (
    BU_ID NUMBER, BU_CODE STRING, BU_NAME STRING, DIVISION STRING
);
CREATE TABLE IF NOT EXISTS STAGING.REF_TREATY (
    TREATY_ID NUMBER, TREATY_NAME STRING, CEDANT_NAME STRING,
    INCEPTION_DATE DATE, EXPIRY_DATE DATE
);
CREATE TABLE IF NOT EXISTS STAGING.REF_EVENT (
    EVENT_ID NUMBER, PERIL STRING, REGION STRING,
    SEVERITY_BAND STRING, EVENT_NAME STRING, RUN_ID STRING
);

-- ============================================================ SIMULATION
CREATE TABLE IF NOT EXISTS SIMULATION.PLT (
    YEAR_ID     NUMBER,
    EVENT_ID    NUMBER,
    LOSS_AMOUNT FLOAT,
    EVENT_SEQ   NUMBER,
    RUN_ID      STRING
);

CREATE TABLE IF NOT EXISTS SIMULATION.PLT_ADJUSTED (
    YEAR_ID     NUMBER,
    EVENT_ID    NUMBER,
    LOSS_AMOUNT FLOAT,
    EVENT_SEQ   NUMBER,
    RUN_ID      STRING
);

CREATE TABLE IF NOT EXISTS SIMULATION.PLT_BU_SPLIT (
    YEAR_ID     NUMBER,
    EVENT_ID    NUMBER,
    EVENT_SEQ   NUMBER,
    BU          STRING,
    LOSS_AMOUNT FLOAT,
    RUN_ID      STRING
);

-- ============================================================ PRODUCTION
CREATE TABLE IF NOT EXISTS PRODUCTION.RECOVERIES (
    RUN_ID     STRING,
    TREATY_ID  NUMBER,
    YEAR_ID    NUMBER,
    EVENT_ID   NUMBER,
    EVENT_SEQ  NUMBER,
    RECOVERY   FLOAT
);

-- ============================================================ AUDIT
CREATE TABLE IF NOT EXISTS AUDIT.RUN_LOG (
    RUN_ID     STRING,
    SEED       NUMBER,
    INPUT_HASH STRING,
    CREATED_AT TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

CREATE TABLE IF NOT EXISTS AUDIT.CONTROL_TOTALS (
    RUN_ID          STRING,
    ZONE            STRING,
    DATASET         STRING,
    ROW_COUNT       NUMBER,
    SUM_ANNUAL_RATE FLOAT,
    SUM_MEAN_LOSS   FLOAT,
    LOADED_AT       TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
    SUM_RECOVERY    FLOAT
);

CREATE TABLE IF NOT EXISTS AUDIT.LOADING_FACTORS_USED (
    RUN_ID                  STRING,
    EVENT_ID                NUMBER,
    FACTOR                  FLOAT,
    LOADING_FALLBACK_LEVEL  STRING
);

CREATE TABLE IF NOT EXISTS AUDIT.ADJUSTMENT_LOG (
    RUN_ID                 STRING,
    YEAR_ID                NUMBER,
    EVENT_ID               NUMBER,
    EVENT_SEQ              NUMBER,
    ORIGINAL_LOSS_AMOUNT   FLOAT,
    ADJUSTED_LOSS_AMOUNT   FLOAT,
    MULTIPLIER             FLOAT,
    REASON_CODE            STRING,
    APPROVER               STRING,
    ADJUSTED_AT            TIMESTAMP_NTZ
);

-- Audit trail for the Oasis-on-SPCS proof-of-concept job (oasis-poc/).
CREATE TABLE IF NOT EXISTS AUDIT.OASIS_SPCS_RUNS (
    RUN_TS          TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP(),
    SCENARIO        STRING,
    EVENT_IDS       STRING,
    EVEPY_RC        NUMBER,
    MODELPY_RC      NUMBER,
    GULMC_RC        NUMBER,
    MODELPY_BYTES   NUMBER,
    GULMC_BYTES     NUMBER,
    SUMMARY_ROWS    NUMBER,
    ELAPSED_SECONDS FLOAT,
    SAMPLE_ROWS     STRING
);

-- One row per GRisk Simulation Wizard submission (ui/streamlit_app/).
CREATE TABLE IF NOT EXISTS AUDIT.UI_RUN_REQUESTS (
    REQUEST_ID               STRING,
    SUBMITTED_AT             TIMESTAMP_NTZ,
    REQUESTED_BY             STRING,
    RUN_NAME                 STRING,
    AS_OF_DATE               DATE,
    TREATY_CURRENCY          STRING,
    EXPOSURE_STAGED_PATH     STRING,
    LOADING_FACTOR_RUN_ID    STRING,
    NUM_YEARS                NUMBER,
    SEED_MODE                STRING,
    SEED_VALUE               NUMBER,
    SEVERITY_DISTRIBUTION    STRING,
    APPLY_ADJUSTMENT         BOOLEAN,
    ADJUSTMENT_MULTIPLIER    FLOAT,
    ADJUSTMENT_REASON_CODE   STRING,
    ADJUSTMENT_APPROVER      STRING,
    GLOB_RUN_ID              STRING,
    TREATY_RUN_ID            STRING,
    TREATY_TYPES             VARIANT,
    REPORT_OUTPUTS           VARIANT,
    RETURN_PERIODS           VARIANT,
    PARALLEL_CHECK           BOOLEAN,
    RECONCILIATION_TOLERANCE FLOAT,
    STATUS                   STRING DEFAULT 'PENDING'
);

-- ============================================================ APPS
-- Holds uploaded exposure files from the wizard's Step 1, and (via
-- `snow streamlit deploy`) the Streamlit app's own staged code.
CREATE STAGE IF NOT EXISTS APPS.UPLOADS_STAGE;

-- ============================================================ CONTAINERS (optional - Oasis-on-SPCS PoC only)
-- Only needed if you intend to exercise the Oasis-on-SPCS illustrative step
-- (see oasis-poc/ and the "Run Oasis LMF job on SPCS" button in Step 8 of
-- the wizard). Skip this section entirely if you don't need it.
--
-- CREATE COMPUTE POOL IF NOT EXISTS GRISK_POC_POOL
--     MIN_NODES = 1 MAX_NODES = 1 INSTANCE_FAMILY = CPU_X64_XS
--     AUTO_SUSPEND_SECS = 60 AUTO_RESUME = TRUE
--     COMMENT = 'Small test pool for GRisk SPCS feasibility check';
--
-- CREATE IMAGE REPOSITORY IF NOT EXISTS CONTAINERS.WARMUP_REPO;
-- CREATE IMAGE REPOSITORY IF NOT EXISTS CONTAINERS.OASIS_REPO;
-- CREATE IMAGE REPOSITORY IF NOT EXISTS CONTAINERS.ELT_TO_PLT_REPO;
--
-- After creating the repositories, build and push the image from
-- oasis-poc/Dockerfile (see DEPLOYMENT.md's Oasis-on-SPCS section) before
-- running oasis-poc/warmup_spcs/run_spcs_job.py or the wizard's SPCS button.
