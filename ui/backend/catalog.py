"""Static metadata describing the pipeline for the guided dashboard: the
table catalog (for the Data Explorer tab) and the step-by-step process
narrative (for the Overview tab). Content mirrors docs/decisions.md and
the project's technical guide PDF."""

ZONES = ["LANDING", "STAGING", "SIMULATION", "PRODUCTION", "AUDIT"]

TABLE_CATALOG = [
    # Reference / dimension tables - static, not run-scoped
    {"schema": "STAGING", "table": "REF_PERIL", "run_scoped": False,
     "label": "Peril Reference", "description": "The 10 catastrophe perils modelled, with category and description."},
    {"schema": "STAGING", "table": "REF_REGION", "run_scoped": False,
     "label": "Region Reference", "description": "The 5 North American regions modelled."},
    {"schema": "STAGING", "table": "REF_BUSINESS_UNIT", "run_scoped": False,
     "label": "Business Unit Reference", "description": "The 3 business units (Property, Casualty, Marine)."},
    {"schema": "STAGING", "table": "REF_TREATY", "run_scoped": False,
     "label": "Treaty Reference", "description": "Treaty id -> treaty name and cedant (client) name."},

    # Exposure (true input)
    {"schema": "LANDING", "table": "EXPOSURE_RAW", "run_scoped": True,
     "label": "Exposure (Landing, raw)", "description": "Raw ground-up exposure data as received - one row per location per peril it's exposed to."},
    {"schema": "STAGING", "table": "EXPOSURE", "run_scoped": True,
     "label": "Exposure (Staging, validated)", "description": "Validated exposure data: TIV, construction, occupancy, coordinates."},

    # ELT (derived from exposure)
    {"schema": "LANDING", "table": "ELT_RAW", "run_scoped": True,
     "label": "ELT (Landing, raw)", "description": "Event Loss Table derived from exposure, as landed."},
    {"schema": "STAGING", "table": "ELT", "run_scoped": True,
     "label": "ELT (Staging, validated)", "description": "Validated Event Loss Table: one row per modelled event."},
    {"schema": "STAGING", "table": "ELT_LOADED", "run_scoped": True,
     "label": "ELT after Loading Factors", "description": "ELT with the BU x Region x Peril loading factor applied."},
    {"schema": "STAGING", "table": "ELT_FX_NORMALISED", "run_scoped": True,
     "label": "ELT after Currency Normalisation", "description": "ELT converted to the treaty currency."},
    {"schema": "STAGING", "table": "REF_EVENT", "run_scoped": True,
     "label": "Event Reference", "description": "Every event id with a descriptive name and severity band."},

    # Reference matrices actually used this run
    {"schema": "STAGING", "table": "LOADING_FACTOR_MATRIX", "run_scoped": True,
     "label": "Loading Factor Matrix", "description": "The BU x Region x Peril loading factor table used this run."},
    {"schema": "STAGING", "table": "GLOB_FRACTIONS", "run_scoped": True,
     "label": "GLOB Fractions", "description": "The peril/region -> business unit allocation fractions used this run."},
    {"schema": "STAGING", "table": "TREATY_DEFINITIONS", "run_scoped": True,
     "label": "Treaty Definitions", "description": "The 50 synthetic treaty terms (QS / XL / AGG) applied this run."},

    # Simulation
    {"schema": "SIMULATION", "table": "PLT", "run_scoped": True,
     "label": "PLT (Simulated Losses)", "description": "Period Loss Table: one row per simulated occurrence per year."},
    {"schema": "SIMULATION", "table": "PLT_ADJUSTED", "run_scoped": True,
     "label": "PLT after Adjustment", "description": "PLT after the post-simulation trend adjustment."},
    {"schema": "SIMULATION", "table": "PLT_BU_SPLIT", "run_scoped": True,
     "label": "PLT split by Business Unit", "description": "Each PLT loss split into BU rows via the GLOB fractions."},

    # Production / final output
    {"schema": "PRODUCTION", "table": "RECOVERIES", "run_scoped": True,
     "label": "Treaty Recoveries (Final Output)", "description": "What each of the 50 treaties actually recovers."},

    # Audit / lineage
    {"schema": "AUDIT", "table": "RUN_LOG", "run_scoped": True,
     "label": "Run Log", "description": "Run id, seed and input hash for every pipeline run."},
    {"schema": "AUDIT", "table": "LOADING_FACTORS_USED", "run_scoped": True,
     "label": "Loading Factors Used", "description": "The exact factor applied to every event, for lineage."},
    {"schema": "AUDIT", "table": "CONTROL_TOTALS", "run_scoped": True,
     "label": "Control Totals", "description": "Row counts and sums recorded at every zone transition."},
    {"schema": "AUDIT", "table": "ADJUSTMENT_LOG", "run_scoped": True,
     "label": "Adjustment Log", "description": "Every post-simulation adjustment, with reason code and approver."},
]

PROCESS_STEPS = [
    {
        "id": "exposure",
        "title": "1. Exposure Data",
        "business": "Everything starts with what's actually insured: buildings, their value, "
                     "where they are, and which catastrophe perils they're exposed to. This is the "
                     "ground truth a real catastrophe model would ingest.",
        "technical": "800 synthetic exposure records, one row per (location, peril it's exposed "
                     "to), with total insured value, construction type, occupancy and approximate "
                     "coordinates. Each location is only exposed to perils plausible for its region "
                     "(no wildfire in the Northeast, no earthquake in the Gulf).",
        "snowflake": "Landed raw, then validated into Snowflake via the same load-then-validate "
                     "pattern used throughout - LANDING.EXPOSURE_RAW then STAGING.EXPOSURE.",
        "tables": ["LANDING.EXPOSURE_RAW", "STAGING.EXPOSURE"],
    },
    {
        "id": "elt",
        "title": "2. Event Loss Table (ELT)",
        "business": "The exposure data is aggregated into a statistical view of risk: for each "
                     "peril/region combination, how often does a loss happen, and how severe is it "
                     "typically? This is the actuarial input to simulation.",
        "technical": "Derived from exposure by summing insured value per peril/region and applying "
                     "an illustrative frequency/severity model with 3 severity bands per group "
                     "(minor/moderate/severe) - rarer events cost more, the classic ELT shape.",
        "snowflake": "Loaded through the same control-totalled LANDING/STAGING pipeline as every "
                     "other dataset, so even this derived table has a full audit trail.",
        "tables": ["LANDING.ELT_RAW", "STAGING.ELT", "STAGING.REF_EVENT"],
    },
    {
        "id": "loading",
        "title": "3. Loading Factors",
        "business": "Different business units, regions and perils carry different pricing "
                     "assumptions. This step applies that business calibration to the raw losses.",
        "technical": "A 4-level fallback (most to least specific) picks the right multiplier for "
                     "every event, resolved as a single set-based operation - no row-by-row logic.",
        "snowflake": "The factor matrix itself, and the loaded result, are both persisted so you can "
                     "see exactly which factor was applied to every event.",
        "tables": ["STAGING.LOADING_FACTOR_MATRIX", "STAGING.ELT_LOADED"],
    },
    {
        "id": "fx",
        "title": "4. Currency Normalisation",
        "business": "Wave 1 is North America (all USD today), but the pipeline is built to handle "
                     "a future non-USD wave without a redesign.",
        "technical": "A single SQL join converts every loss to the treaty currency using a "
                     "configurable FX rate table - run natively in Snowflake, not pulled into Python.",
        "snowflake": "Runs as a genuine Snowflake SQL query, per the build guide's explicit "
                     "instruction for this specific step.",
        "tables": ["STAGING.ELT_FX_NORMALISED"],
    },
    {
        "id": "simulation",
        "title": "5. Simulation (ELT to PLT)",
        "business": "This is the Monte Carlo engine: turning statistical risk into concrete "
                     "simulated years of losses, directly replacing G-Risk's own simulation core.",
        "technical": "For each of 10 simulated years, occurrences are drawn per event from a "
                     "Poisson distribution, with severity from a fitted gamma/beta distribution.",
        "snowflake": "The simulated Period Loss Table (PLT) is persisted in full, so every simulated "
                     "loss is physically inspectable.",
        "tables": ["SIMULATION.PLT"],
    },
    {
        "id": "adjustment",
        "title": "6. Post-Simulation Adjustment",
        "business": "Actuaries sometimes need to apply a correction to already-simulated losses - "
                     "a trend update, for example - without ever losing the original figures.",
        "technical": "A +2% illustrative trend was applied this run. The original PLT is never "
                     "modified; the adjustment is a new table plus a full audit log entry.",
        "snowflake": "Both the adjusted PLT and the reason-coded, approved audit log live in "
                     "Snowflake as separate, traceable tables.",
        "tables": ["SIMULATION.PLT_ADJUSTED", "AUDIT.ADJUSTMENT_LOG"],
    },
    {
        "id": "glob",
        "title": "7. GLOB Allocation",
        "business": "A single simulated loss gets split across the business units that actually "
                     "bear it - the number Finance needs sliced by BU, not just by the book as a whole.",
        "technical": "Each PLT loss is split into BU rows using fractions that must sum to exactly "
                     "1.00 per peril/region - validated before any splitting happens.",
        "snowflake": "The split result is persisted with its own control total, reconciled back to "
                     "the pre-split loss.",
        "tables": ["STAGING.GLOB_FRACTIONS", "SIMULATION.PLT_BU_SPLIT"],
    },
    {
        "id": "treaty",
        "title": "8. Treaty Application",
        "business": "The core of the whole build: turning a simulated loss into what the reinsurer "
                     "actually pays, under real treaty mechanics - quota share, excess-of-loss with "
                     "reinstatements, and aggregate covers.",
        "technical": "All 50 treaties applied for real - the XL/reinstatement treaties run through a "
                     "genuine Snowpark Python UDTF with real per-partition running state, matched "
                     "exactly against a pure-Python and a pure-SQL reference.",
        "snowflake": "The treaty terms and every recovery are both in Snowflake - "
                     "STAGING.TREATY_DEFINITIONS and PRODUCTION.RECOVERIES.",
        "tables": ["STAGING.TREATY_DEFINITIONS", "STAGING.REF_TREATY", "PRODUCTION.RECOVERIES"],
    },
    {
        "id": "audit",
        "title": "9. Audit & Lineage",
        "business": "Finance and Internal Audit need to trace any single recovery back to its "
                     "source: which run, which seed, which loading factor.",
        "technical": "A single join across the run log, the loading factors used, and the "
                     "recoveries answers the lineage question directly for any recovery row.",
        "snowflake": "AUDIT.RUN_LOG, AUDIT.LOADING_FACTORS_USED and AUDIT.CONTROL_TOTALS together "
                     "give a full, queryable chain of custody.",
        "tables": ["AUDIT.RUN_LOG", "AUDIT.LOADING_FACTORS_USED", "AUDIT.CONTROL_TOTALS"],
    },
]
