-- Physical demo: every stage's output table, plus reference/dimension
-- tables so ids (peril, region, BU, treaty, event) are meaningful.
-- Database/schema names are qualified in Python from config.yaml; this
-- file documents the DDL that src/physical/snowflake_physical.py creates.

-- ============================================================ REFERENCE (STAGING)
CREATE TABLE IF NOT EXISTS STAGING.REF_PERIL (
    peril_id NUMBER, peril_code STRING, peril_name STRING,
    peril_category STRING, description STRING
);

CREATE TABLE IF NOT EXISTS STAGING.REF_REGION (
    region_id NUMBER, region_code STRING, region_name STRING,
    country STRING, description STRING
);

CREATE TABLE IF NOT EXISTS STAGING.REF_BUSINESS_UNIT (
    bu_id NUMBER, bu_code STRING, bu_name STRING, division STRING
);

CREATE TABLE IF NOT EXISTS STAGING.REF_TREATY (
    treaty_id NUMBER, treaty_name STRING, cedant_name STRING,
    inception_date DATE, expiry_date DATE
);

CREATE TABLE IF NOT EXISTS STAGING.REF_EVENT (
    event_id NUMBER, peril STRING, region STRING,
    severity_band STRING, event_name STRING, run_id STRING
);

CREATE TABLE IF NOT EXISTS STAGING.TREATY_DEFINITIONS (
    treaty_id NUMBER, type STRING, currency STRING, premium FLOAT,
    share FLOAT, per_occ_cap FLOAT, retention FLOAT, layer_limit FLOAT,
    num_reinstatements NUMBER, reinstatement_rate FLOAT,
    annual_retention FLOAT, annual_limit FLOAT, run_id STRING
);

-- ============================================================ EXPOSURE (LANDING / STAGING)
CREATE TABLE IF NOT EXISTS LANDING.EXPOSURE_RAW (
    location_id NUMBER, policy_id NUMBER, bu_code STRING, region_code STRING,
    peril_code STRING, line_of_business STRING, construction_type STRING,
    occupancy STRING, year_built NUMBER, latitude FLOAT, longitude FLOAT,
    tiv FLOAT, policy_limit FLOAT, policy_deductible FLOAT, run_id STRING
);

CREATE TABLE IF NOT EXISTS STAGING.EXPOSURE (
    location_id NUMBER, policy_id NUMBER, bu_code STRING, region_code STRING,
    peril_code STRING, line_of_business STRING, construction_type STRING,
    occupancy STRING, year_built NUMBER, latitude FLOAT, longitude FLOAT,
    tiv FLOAT, policy_limit FLOAT, policy_deductible FLOAT, run_id STRING
);

-- ============================================================ ELT (STAGING) - ELT_RAW/ELT already exist (Step 2)
CREATE TABLE IF NOT EXISTS STAGING.ELT_LOADED (
    event_id NUMBER, annual_rate FLOAT, mean_loss FLOAT, std_indep FLOAT,
    std_corr FLOAT, max_exposure FLOAT, peril STRING, region STRING,
    factor FLOAT, loading_fallback_level STRING, run_id STRING
);

CREATE TABLE IF NOT EXISTS STAGING.LOADING_FACTOR_MATRIX (
    bu STRING, region STRING, peril STRING, factor FLOAT, run_id STRING
);

CREATE TABLE IF NOT EXISTS STAGING.GLOB_FRACTIONS (
    peril STRING, region STRING, bu STRING, fraction FLOAT, run_id STRING
);

-- ============================================================ SIMULATION
CREATE TABLE IF NOT EXISTS SIMULATION.PLT (
    year_id NUMBER, event_id NUMBER, loss_amount FLOAT, event_seq NUMBER, run_id STRING
);

CREATE TABLE IF NOT EXISTS SIMULATION.PLT_ADJUSTED (
    year_id NUMBER, event_id NUMBER, loss_amount FLOAT, event_seq NUMBER, run_id STRING
);

CREATE TABLE IF NOT EXISTS SIMULATION.PLT_BU_SPLIT (
    year_id NUMBER, event_id NUMBER, event_seq NUMBER, bu STRING, loss_amount FLOAT, run_id STRING
);

-- ============================================================ AUDIT
CREATE TABLE IF NOT EXISTS AUDIT.ADJUSTMENT_LOG (
    run_id STRING, year_id NUMBER, event_id NUMBER, event_seq NUMBER,
    original_loss_amount FLOAT, adjusted_loss_amount FLOAT, multiplier FLOAT,
    reason_code STRING, approver STRING, adjusted_at TIMESTAMP_NTZ
);

-- PRODUCTION.RECOVERIES, AUDIT.RUN_LOG, AUDIT.LOADING_FACTORS_USED,
-- AUDIT.CONTROL_TOTALS already exist (Step 10).
