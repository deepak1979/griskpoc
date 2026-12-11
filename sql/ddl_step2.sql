-- Step 2: LANDING / STAGING / AUDIT tables for the ELT dataset.
-- Database/schema names come from config.yaml; this file assumes the
-- session has already USE DATABASE'd into the right one (see
-- SnowflakeBackend.ensure_tables, which qualifies names from config instead).

CREATE TABLE IF NOT EXISTS LANDING.ELT_RAW (
    event_id     NUMBER,
    annual_rate  FLOAT,
    mean_loss    FLOAT,
    std_indep    FLOAT,
    std_corr     FLOAT,
    max_exposure FLOAT,
    peril        STRING,
    region       STRING,
    run_id       STRING,
    loaded_at    TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

CREATE TABLE IF NOT EXISTS STAGING.ELT (
    event_id     NUMBER,
    annual_rate  FLOAT,
    mean_loss    FLOAT,
    std_indep    FLOAT,
    std_corr     FLOAT,
    max_exposure FLOAT,
    peril        STRING,
    region       STRING,
    run_id       STRING,
    loaded_at    TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

CREATE TABLE IF NOT EXISTS AUDIT.CONTROL_TOTALS (
    run_id          STRING,
    zone            STRING,
    dataset         STRING,
    row_count       NUMBER,
    sum_annual_rate FLOAT,
    sum_mean_loss   FLOAT,
    loaded_at       TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);
