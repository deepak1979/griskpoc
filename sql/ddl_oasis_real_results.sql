-- Real OasisLMF + Oasis FM results (oasis-poc/Dockerfile.piwind_real), as opposed
-- to AUDIT.OASIS_SPCS_RUNS which only ever exercised oasislmf's own tiny dummy
-- fixture. This job runs the actual PiWind model (keys lookup -> gulcalc -> FM
-- for IL/RI treaty layers) on real UK windstorm hazard data and writes its own
-- GUL / IL / RI mean-loss totals here, from the ORD "melt" (moment ELT) outputs.
--
-- GUL  = ground-up loss (before any policy/treaty terms)
-- IL   = insured loss, i.e. gross-to-the-cedant after policy terms (deductible/limit)
-- RI   = net loss after treaty reinsurance recoveries
-- Ceded (= IL - RI) is therefore Oasis FM's own treaty recovery, independent of
-- this project's own Step 9 QS/XL/AGG engine.

CREATE TABLE IF NOT EXISTS AUDIT.OASIS_REAL_RUNS (
    RUN_ID            STRING,
    RUN_TS            TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP(),
    MODEL_NAME        STRING,
    NUM_EVENTS        NUMBER,
    GUL_TOTAL         FLOAT,
    IL_TOTAL          FLOAT,
    RI_TOTAL          FLOAT,
    CEDED_TOTAL       FLOAT,
    ELAPSED_SECONDS   FLOAT,
    STATUS            STRING,
    ERROR_MESSAGE     STRING
);

CREATE TABLE IF NOT EXISTS PRODUCTION.OASIS_REAL_EVENT_LOSSES (
    RUN_ID            STRING,
    EVENT_ID          NUMBER,
    GUL_MEAN_LOSS     FLOAT,
    IL_MEAN_LOSS      FLOAT,
    RI_MEAN_LOSS      FLOAT
);
