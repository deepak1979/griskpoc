-- Supporting objects for the Streamlit-in-Snowflake simulation wizard
-- (ui/streamlit_app/). This is the UI shell only: submitting the wizard
-- writes a request row here, it does not trigger the pipeline yet.
-- Wiring this table to Airflow / a Snowpark stored procedure is the next step.

CREATE SCHEMA IF NOT EXISTS APPS;

-- Holds the uploaded portfolio-level exposure files from Step 1 of the wizard.
CREATE STAGE IF NOT EXISTS APPS.UPLOADS_STAGE;

-- One row per wizard submission (Step 8: Review & Run). Mirrors the 8-step
-- parameter list from the estimation slide pack's "Input Parameters by
-- Step" reference slide.
CREATE TABLE IF NOT EXISTS AUDIT.UI_RUN_REQUESTS (
    request_id              STRING,
    submitted_at             TIMESTAMP_NTZ,
    requested_by             STRING,
    -- Step 1: Upload & Run Info
    run_name                 STRING,
    as_of_date               DATE,
    treaty_currency          STRING,
    exposure_staged_path     STRING,
    -- Step 2: Loading Factors
    loading_factor_run_id    STRING,
    -- Step 3: Simulation
    num_years                NUMBER,
    seed_mode                STRING,
    seed_value                NUMBER,
    severity_distribution    STRING,
    -- Step 4: Post-Sim Adjustment (optional)
    apply_adjustment          BOOLEAN,
    adjustment_multiplier    FLOAT,
    adjustment_reason_code   STRING,
    adjustment_approver      STRING,
    -- Step 5: GLOB Allocation
    glob_run_id               STRING,
    -- Step 6: Treaty Selection
    treaty_run_id             STRING,
    treaty_types              VARIANT,
    -- Step 7: Reporting Outputs
    report_outputs            VARIANT,
    return_periods             VARIANT,
    -- Step 8: Review & Run (optional parallel-check)
    parallel_check             BOOLEAN,
    reconciliation_tolerance  FLOAT,
    -- Lifecycle
    status                     STRING DEFAULT 'PENDING' -- PENDING | RUNNING | COMPLETE | FAILED
);
