# Assumptions and decisions log

Per the build guide's rule: every ASSUMPTION is recorded here and later
confirmed or changed against the client's actual answers (see guide section 7,
open questions).

## Step 0

- Project folder: `C:\Users\deepa\projects\chubb-grisk-poc`, separate Snowflake
  database `GRISK_POC` (6 schemas), isolated from other projects on the same
  Snowflake account.
- Local dev uses a venv with `--system-site-packages` so the already-installed
  `snowflake-connector-python` / `snowflake-snowpark-python` are reused.

## Step 1

- **ASSUMPTION**: `synth.num_events` defaults to 500 in `config.yaml` for fast
  local dev/test runs. The guide's target scale (~20,000 events, ~50 treaties,
  100,000 simulated years) is reachable by overriding config only — nothing
  about scale is hardcoded in `src/synth/*`.
- **ASSUMPTION** (guide step 3, carried into the step 1 generator): loading
  factor fallback runs most-to-least specific:
  `bu+region+peril -> bu+peril -> region+peril -> peril default`. The
  generator always emits a peril-level default row for every peril so the
  fallback chain in step 3 always resolves.
- **ASSUMPTION**: GLOB fractions are generated per (peril, region), summing to
  1.00 across business units — gross vs net fraction tables as separate
  inputs is NOT yet implemented (guide step 4 flags this as a separate
  assumption to revisit then).
- **ASSUMPTION**: FX rates are generated as a simple random walk per currency
  around a random base level; the treaty currency itself always has an
  identity rate of 1.0.
- Treaty definitions: QS (share only), XL (retention/limit/reinstatements),
  AGG (annual retention/limit) — types are distributed so all three always
  appear regardless of `num_treaties`.

## Step 2

- **Design decision** (not a guide ASSUMPTION, but worth logging): the
  "load -> validate -> move" ordering is implemented as LANDING always
  receiving the raw frame as-is first (even a corrupted one, for forensics),
  with schema validation gating only the move to STAGING. A corrupted load
  gets an audit row for LANDING but not STAGING, and `IngestValidationError`
  propagates to the caller.
- Two backends share one `load_elt()` pipeline: `DuckDBBackend` (local,
  network-free, used for the fast/default test suite) and `SnowflakeBackend`
  (real `LANDING.ELT_RAW` / `STAGING.ELT` / `AUDIT.CONTROL_TOTALS` tables in
  `GRISK_POC`, exercised by one `@pytest.mark.snowflake` integration test).
  This is the "pure Python reference, then compare to Snowflake" pattern
  from the guide's Step 0, applied to ingestion.
- Verified against the live Snowflake account: 20-row test load landed
  identically in `LANDING.ELT_RAW` and `STAGING.ELT`, with matching control
  totals in `AUDIT.CONTROL_TOTALS`.

## Step 3

- **ASSUMPTION** (ties to guide open question #3): ELT rows carry
  `peril`/`region` but no `bu`, so the two BU-specific fallback levels
  (`bu_region_peril`, `bu_peril`) are only reachable when a `bu` value is
  explicitly passed into `resolve_loading_factors(..., bu=...)` - for a plain
  ELT row they are skipped entirely, and resolution only ever reaches
  `region_peril` then `peril_default`. This is what keeps Step 3's output
  row count equal to the input row count (no BU explosion), per the guide's
  acceptance criteria. If the client confirms loading factors should instead
  be applied per-BU at this stage (before any BU split exists on the data),
  this needs revisiting together with open question #3 (GLOB timing).
- **Design decision**: a loading factor scales `mean_loss`, `std_indep`,
  `std_corr` and `max_exposure` together (the whole loss distribution and its
  exposure ceiling); `annual_rate` (frequency) is left untouched since a
  loading factor is a severity/exposure adjustment, not a frequency one.
- Implemented both a Python/pandas reference (`src/loading/engine.py`) and a
  single set-based SQL version on DuckDB (`src/loading/sql_engine.py`,
  COALESCE over N LEFT JOINs, no per-row loop) - a parity test confirms they
  produce identical factors, levels and scaled losses on the same data.
- Not yet persisted to a Snowflake table: Step 3 is an in-pipeline transform
  feeding Step 5 (FX) / Step 6 (simulation), not a load into a zone, so no
  Snowflake write was added here (unlike Step 2's LANDING/STAGING). A
  Snowpark UDTF/view equivalent can be added when Step 9's three-way
  Python/SQL/Snowpark comparison is built, if still useful by then.

## Step 4

- **ASSUMPTION** (guide step 4, explicitly flagged there): gross and net
  GLOB fraction tables are separate inputs, each independently required to
  sum to 1.00 per peril/region in `validate_glob_allocation_inputs()` - the
  gross table is not derived from or reconciled against the net one. `net`
  is optional. Needs client confirmation.
- A broken set raises `GlobValidationError` naming every offending
  (peril, region) group and its actual sum - this is the "fail the run"
  behaviour the deck calls for; Step 11's orchestration will let this
  propagate as a fail-fast DAG task failure rather than catching it.

## Step 5

- **ASSUMPTION**: ELT rows carry no per-event date, so FX normalisation at
  the ELT stage uses one configured `as_of_date` rate (`config.yaml ->
  fx.as_of_date`) rather than the FX table's daily series - daily
  granularity only matters once rows have a real date (e.g. PLT/reporting).
- **ASSUMPTION**: a region's native currency is fixed via config
  (`fx.region_currency`). Wave 1 is North America, so every region there is
  already USD = treaty currency; tests exercise a genuine non-USD currency
  to prove the conversion math, not just the identity case.
- Built per the guide's explicit "in Snowflake" instruction for this step:
  `src/fx/normaliser.py` (Python reference) and
  `src/fx/snowflake_normaliser.py` (real Snowflake - reference tables
  `STAGING.FX_RATES`/`STAGING.REGION_CURRENCY`, a single joined SQL query,
  results written to `STAGING.ELT_FX_NORMALISED` with an `AUDIT.CONTROL_TOTALS`
  row). A `@pytest.mark.snowflake` test proves the Snowflake result matches
  the Python reference exactly on the same (deliberately non-identity) data.

## Step 6

- **ASSUMPTION** (guide step 6, explicitly flagged there, needs client
  confirmation - ties to open question #2): simulating from ELT, not
  exposure data. Per simulated year, occurrences are drawn
  `Poisson(annual_rate)`; per-occurrence severity is fitted by the method of
  moments to a configurable distribution (`config.yaml -> simulate.severity_
  distribution`: `gamma` default, or `beta` bounded by `max_exposure`).
- **ASSUMPTION**: `std_indep` and `std_corr` are combined in quadrature
  (`sqrt(std_indep^2 + std_corr^2)`) into a single severity-distribution
  std. Cross-event correlation itself is NOT modelled in this POC - a real
  correlated simulation would need a copula or shared-shock approach, out of
  scope here.
- **ASSUMPTION** (ties to open question #1 - "Flag if the client's PLT has
  no such field"): the client's actual PLT schema may carry no event
  date/order within a year. Here, each occurrence gets a synthetic
  day-of-year proxy purely to derive a plausible `event_seq` ordering
  (needed later for Step 9's reinstatement logic); this has **not** been
  confirmed against Chubb's real PLT definition.
- Reproducibility/partition-independence mechanism: each event gets its own
  RNG seeded from `(seed, event_id)` via `numpy.random.SeedSequence`, so a
  partitioned/parallel run (split by event) is bit-for-bit identical to a
  serial run - this is what a Snowpark UDTF partitioned by event would rely
  on later.
- Seed registry implemented as a small in-memory class
  (`src/audit/seed_registry.py`) for now; wiring it to a persistent
  `AUDIT.SEED_REGISTRY` table in Snowflake is deferred until a later step
  actually needs to look a seed back up across process runs.
- PLT output stays in-memory (a DataFrame) for now, not yet written to the
  `SIMULATION` schema - deferred to whichever later step first needs it
  persisted (likely around Step 9/10), same reasoning as Step 3.

## Step 7

- **Design decision** (not a guide-flagged ASSUMPTION): a correction
  multiplier can be a single global float (every row) or a dict keyed by
  `event_id` (named events get their multiplier, everything else defaults to
  1.0 = unchanged). The guide didn't specify granularity, and this covers
  both "trend the whole PLT" and "re-model just this event" cases without
  inventing anything beyond what was asked for.
- `apply_post_sim_adjustment()` never mutates its input `plt` - it returns a
  new adjusted frame plus a row-per-PLT-row audit log carrying
  `reason_code`, `approver` and `timestamp`, matching the guide's field
  names exactly. `reason_code`/`approver` are required (raises
  `AdjustmentError` if either is blank).
- Same deferral as Steps 3 and 6: the original/adjusted PLT and the audit
  log stay as DataFrames for now, not yet written to Snowflake
  `SIMULATION`/`AUDIT` tables - deferred until the pipeline is wired
  end-to-end.

## Step 8

- **Design decision**: PLT carries no peril/region after simulation (only
  `year_id, event_id, loss_amount, event_seq`), so `allocate_glob_on_plt()`
  re-joins back to the originating ELT's `event_id -> peril, region` to know
  which GLOB fractions apply - "fractions applied by peril/region" per the
  guide. An event_id with no ELT metadata, or a peril/region with no GLOB
  fraction entry, raises a clear `GlobAllocationError` naming it.
- **Design decision**: reused Step 4's `validate_glob_fractions()` as a
  guard inside the allocator, so a broken fraction table is rejected at
  allocation time too, not only when Step 4 happens to run first - not a new
  business rule, just composing the two steps' existing logic.
- Control totals checked both per PLT row (year_id/event_id/event_seq) and
  overall, using `numpy.isclose` with the configured tolerance as a
  *relative* tolerance (not absolute) - floating-point summation across many
  rows accumulates error roughly in proportion to magnitude, so a relative
  check is the correct interpretation of the guide's "tolerance 1e-9" here.

## Step 9 (core of the work)

- **Data model gap, fixed**: Step 1's treaty generator had no `premium`
  field, but the guide's reinstatement-premium formula needs one. Added
  `premium` (all types) and `per_occ_cap` (QS, optional, ASSUMPTION per the
  guide's "optional per-occurrence cap") to `generate_treaties()`. Existing
  Step 1 tests still pass (they never asserted an exact column set for
  treaties).
- **ASSUMPTION/design decision**: QS's optional cap is applied to the
  *ceded* amount (`min(share*loss, per_occ_cap)`), not to the raw loss
  before the share - the guide doesn't say which; this is the structurally
  more common real-world placement (an event-limit on cessions).
- **Design decision** (derived from the worked example, not stated outright
  in the guide): two genuinely different XL mechanisms exist, selected by
  whether a treaty specifies reinstatement terms:
  - `apply_xl_single_occurrence()` - the plain stateless formula
    (`min(max(loss-retention,0),limit)`), unlimited occurrences per year, no
    annual cap. For a treaty with no reinstatement terms at all.
  - `apply_xl_with_reinstatements()` - a finite `num_reinstatements` caps
    the WHOLE YEAR at `limit * (1+num_reinstatements)`, with each
    occurrence still individually capped at `limit`. Verified bit-for-bit
    against the guide's worked example (30M/80M/60M -> 10M/50M/40M, total
    100M). `num_reinstatements=0` is a real, distinct case (one hit total
    per year, not "unlimited" - that's the other function).
- **Design decision**: proved (and documented as a short proof in code
  comments) that this stateful, sequential "running pool" computation has an
  exact **closed-form vectorised equivalent**: cumulative-sum each
  occurrence's per-occurrence-capped amount (ordered by `event_seq` within
  year), then `recovery_i = min(per_occ_capped_i, max(cap - cum_before_i,
  0))`. No Python row-loop, and it is exactly what the SQL window-function
  version (`src/treaty/sql_xl.py`) computes - verified identical on the
  worked example and on simulated data.
- **ASSUMPTION/design decision**: the reinstatement premium is charged only
  on the portion of a recovery that comes from BEYOND the original limit
  (i.e. required a reinstatement), pro-rated when a single occurrence's
  recovery straddles that boundary - computed as the overlap of
  `[cum_before, cum_after]` with `[limit, total_year_cap]`. The guide's
  formula doesn't say how to handle a straddling occurrence; this is a
  reasonable extension, not confirmed by the client.
- **Bug found and fixed (originating in Step 6)**: `event_seq` was being
  assigned per-event, not globally per year across ALL events - so two
  different events occurring in the same year could get duplicate
  `event_seq` values, which the SQL-vs-Python parity test caught (ties broke
  differently between pandas and DuckDB's sort). Fixed by splitting
  simulation into `simulate_event_plt_raw()` (per-event draws, still safely
  partitionable/parallel - unaffected) and a new `combine_and_sequence()`
  step that assigns one global, deterministic `event_seq` per year only
  after all events for that year are combined. Step 6's
  partition-independence test and claim were revised accordingly: the
  **simulation draws** are partition-independent (that was always true and
  still is); the **final sequencing** is a single combine step over the
  whole year's data, same as a real distributed engine's map-then-sort
  pattern. A regression test now checks event_seq is globally unique and
  complete per year.
- All three implementations built and compared, per the guide:
  1. Python reference (`src/treaty/qs.py`, `xl.py`, `agg.py`, `dispatch.py`).
  2. SQL on DuckDB (`src/treaty/sql_xl.py`) - single set-based query using a
     window function running sum, no recursion/loop.
  3. Snowpark UDTF, partitioned by year ordered by event_seq, with
     `process()` carrying real per-partition state
     (`src/treaty/snowpark_xl.py`) - run for real against the Snowflake
     account and matched against the Python reference. (Registration note:
     the UDTF handler class had to be defined *inside* the registering
     function, not at module level, otherwise cloudpickle tries to
     serialise it "by reference" to our local `src` package, which doesn't
     exist in Snowflake's sandbox.)
- Tests cover: QS (with/without cap, order-independence), XL single
  occurrence (edge cases: below retention, exactly at limit), XL
  reinstatement (worked example recoveries AND reinstated-amount
  breakdown, genuine order-dependence with a constructed example, resets
  per year, zero-reinstatements case), AGG (below retention, between,
  capped), multiple independent layers, unknown-type dispatch error, and a
  50-treaty smoke run on simulated data.

## Step 10

- Built `src/audit/lineage.py` (DuckDB + real Snowflake backends, same
  dual-track pattern as Steps 2/5): `AUDIT.RUN_LOG` (run_id, seed,
  input_hash), `AUDIT.LOADING_FACTORS_USED` (event_id -> factor/level per
  run), `PRODUCTION.RECOVERIES` (year_id, event_id, event_seq, treaty_id,
  recovery, run_id), and a `trace_lineage(run_id, year_id, event_id)` query
  joining all three - directly satisfies "trace a recovery row back to its
  PLT year, loading factor and seed". Verified against the real Snowflake
  account; also extended the already-existing `AUDIT.CONTROL_TOTALS` table
  with a `sum_recovery` column via `ALTER TABLE ... ADD COLUMN IF NOT
  EXISTS` (it already existed from Steps 2/5 without that column).
- **ASSUMPTION** (reporting layer, not specified by the guide): a treaty
  recovery is a whole-book figure with no BU dimension (treaties attach to
  the ceding company's total loss, not a BU - consistent with Step 9's
  design). To report "TVaR by BU", `reallocate_recovery_to_bu()` splits
  each recovery back down to BUs using the SAME proportions as the gross
  loss's own GLOB split for that row - i.e. ceded follows the same BU mix
  as the gross loss it came from. Not confirmed by the client.
- Reporting views (`src/reporting/metrics.py`) implemented as Python
  functions over PLT/recoveries for now, not yet as literal Snowflake SQL
  views in the `REPORTING` schema (which Power BI would ultimately read) -
  AAL, empirical OEP/AEP curves, TVaR, and the gross/ceded/net
  reconciliation. Turning these into real Snowflake views is a natural,
  mechanical follow-on once the pipeline is orchestrated end-to-end
  (Step 11) and is deferred until then, same reasoning as Steps 3/6/7/8/9's
  non-persistence of intermediate artifacts.
- Guide's explicit Step 10 tests are both covered: lineage trace (above),
  and gross = ceded + net reconciliation balances to within 1e-6 - tested
  both with real recoveries and the degenerate zero-recovery case
  (net == gross).

## Step 11

- Built a fail-fast Python orchestrator (`src/orchestrate/pipeline.py`)
  chaining Steps 1-10 as an explicit, inspectable `STAGES` list (not a
  hidden if/else chain), so an Airflow DAG can map 1:1 onto it.
  `PipelineStageError` wraps whichever stage's exception stopped the run,
  naming the stage and preserving the original exception as `__cause__` -
  tested to confirm it actually stops at Step 4 (GLOB validation) and at
  Step 5 (FX) on deliberately broken inputs, with no later stage running.
- **ASSUMPTION/scope limitation for this orchestrator**: uses the local
  `DuckDBBackend`/`DuckDBLineageBackend` for Steps 2 and 10 (fast,
  network-free), not the real Snowflake backends built earlier - a
  production run would substitute those in, same interface either way.
- **Built the actual Airflow DAG** (`dags/grisk_pipeline_dag.py`), per the
  guide's "Astronomer-compatible" ask - installed `apache-airflow` 3.4.0
  (resolves fine on Python 3.13) specifically to validate this, not just
  write it on faith. One task per `STAGES` entry, chained in a strict
  linear order, plus a final parallel-run reconciliation task. Verified by
  actually importing the DAG module and inspecting the built task graph
  (12 tasks, correct dependency chain) - see
  `tests/test_step11_dag_structure.py`.
  - **Known limitation, not a bug**: Airflow explicitly does not support
    running on Windows (`fcntl`, a POSIX-only module, is required by its
    executor/scheduler internals) - confirmed directly: `dag_obj.test()`
    fails with `ModuleNotFoundError: No module named 'fcntl'` on this
    machine. So the DAG is proven to *parse and be structurally correct*
    here, but not actually *executed* end-to-end through Airflow's own
    runtime on this machine - that would need Linux/WSL2/a container,
    which is exactly how Astronomer itself deploys anyway. The
    orchestration *logic* each task wraps is fully exercised already by
    `test_step11_orchestration.py` in plain Python.
  - **POC simplification, flagged in the file itself**: inter-task state
    is handed off via a small pickle file per run_id, not Airflow's XCom
    (which doesn't serialise DataFrames well by default) and not yet the
    real Snowflake zone tables. A production deployment would read/write
    `LANDING`/`STAGING`/`SIMULATION`/`PRODUCTION` directly between tasks
    instead, matching the zones already built in Steps 2, 5 and 10.
- **Parallel-run reconciliation** (`src/orchestrate/parallel_run.py`):
  `generate_synthetic_legacy_grisk_output()` - **ASSUMPTION**: there is no
  real legacy G-Risk system to compare against in this POC (open question
  #5), so the stand-in is the new pipeline's own output perturbed by
  configurable noise, purely to exercise the comparison mechanism, not to
  claim anything about G-Risk's actual behaviour.
  `reconcile_parallel_run()` reports a full diff (within/outside tolerance,
  present-in-legacy-only/new-only) rather than failing on the first bad
  row; `reconcile_or_fail()` is the fail-fast variant used by the DAG's
  final task.

## Step 12 (optional)

- Scoped down per explicit client decision before running anything (real
  Snowflake credit cost and heavy external/Docker dependencies involved):
  small-scale benchmark + linear extrapolation instead of the full
  100K-year run; Oasis LMF and SPCS proofs of concept documented, not
  executed (both need Docker Desktop, not part of this project's toolchain).
- Full write-up: **[docs/step12_benchmarks_and_pocs.md](step12_benchmarks_and_pocs.md)**.
- Headline finding: fixing a real inefficiency (re-uploading the unchanged
  PLT to Snowflake for every treaty call, instead of once per run) more
  than halved the Snowpark UDTF benchmark time. Even so, the honest
  conclusion is that a linear extrapolation from small-scale timing likely
  *overstates* the Snowpark UDTF path's cost at true 100K-year scale
  (fixed per-call overhead dominates at small scale, and doesn't scale with
  years) - an actual at-scale run is needed before quoting a number in the
  RFP. The local/vectorised-SQL path is comfortably within the deck's
  30-minute target on this projection either way.
- Added `upload_plt()` / `apply_registered_xl_udtf_on_upload()` to
  `src/treaty/snowpark_xl.py` as the efficient, reusable pattern this
  benchmark surfaced - a genuine improvement to Step 9's code, not just a
  benchmark-only trick.

## Physical demo run (exposure-as-input, full Snowflake persistence)

Built on explicit request to (a) persist every stage's output table into
real Snowflake for visualization, (b) use ground-up EXPOSURE data as the
true pipeline input rather than a direct ELT, (c) cover at least 10
perils, (d) simulate only 10 years for speed, and (e) give every id a
meaningful reference value. See `src/physical/run_demo.py` (entry point:
`python -m src.physical.run_demo`), `src/synth/reference_data.py`,
`src/synth/exposure.py`, `src/synth/elt_from_exposure.py`,
`src/physical/snowflake_physical.py`, and `config.yaml`'s new
`physical_demo:` section.

- **Answers guide open question #2 for this run**: exposure data (one row
  per location per peril it's exposed to - `STAGING.EXPOSURE`) is the real
  input; the ELT (`STAGING.ELT`/`ELT_LOADED`) is derived from it by
  aggregating total insured value per peril/region and applying an
  **ASSUMPTION-flagged, illustrative** peril-specific frequency/severity
  model (`PERIL_SEVERITY_ASSUMPTIONS` in `elt_from_exposure.py`) - not
  calibrated to any real cat model, and said so directly in that module's
  docstring. This coexists with, and does not replace, the direct
  `generate_elt()` path the rest of the test suite still uses.
- **ASSUMPTION**: the 10-peril / 5-region catalog in
  `reference_data.py`, and which perils are plausible in which region
  (`PERIL_REGION_RELEVANCE`), are a representative, not authoritative,
  catalog - ties to the guide's open question #4 (which perils/treaty
  structures are actually in Wave 1) and needs client confirmation.
- **Design decision**: a treaty recovery has no natural `event_id` for an
  AGG treaty (its output is one whole-year figure, not tied to an
  occurrence - see Step 10's notes). For this persisted demo, AGG
  recoveries are written with a sentinel `event_id=0, event_seq=0` so they
  still fit the same `PRODUCTION.RECOVERIES` schema as QS/XL - this means
  the Step 10 lineage trace (which joins on event_id) does not resolve a
  loading factor for AGG rows, which is expected and not a bug (an
  annual-aggregate recovery was never tied to one event's factor anyway).
- Every table below is tagged with `run_id` (except the four static
  reference tables, which are truncate-and-reloaded each run since they're
  a fixed catalog, not per-run data) so multiple demo runs coexist without
  clobbering each other - filter `WHERE run_id = '<the run's id>'`.

| Zone | Table | What it holds |
|---|---|---|
| STAGING | REF_PERIL, REF_REGION, REF_BUSINESS_UNIT | Static catalogs: 10 perils, 5 regions, 3 BUs |
| STAGING | REF_TREATY | treaty_id -> treaty_name, cedant_name |
| STAGING | REF_EVENT | event_id -> descriptive name + severity band |
| STAGING | TREATY_DEFINITIONS | The 50 synthetic treaty terms (QS/XL/AGG) |
| LANDING / STAGING | EXPOSURE_RAW / EXPOSURE | Ground-up exposure (800 rows this run) |
| LANDING / STAGING | ELT_RAW / ELT | Derived ELT (84 events this run) |
| STAGING | ELT_LOADED | ELT after Step 3's loading factors |
| STAGING | LOADING_FACTOR_MATRIX, GLOB_FRACTIONS | The reference matrices actually used |
| STAGING | ELT_FX_NORMALISED | ELT after Step 5's currency normalisation |
| SIMULATION | PLT | Step 6's raw simulated losses (70 rows, 10 years) |
| SIMULATION | PLT_ADJUSTED | Step 7's output (a +2% illustrative trend applied) |
| SIMULATION | PLT_BU_SPLIT | Step 8's GLOB-on-PLT output (210 rows = 70 x 3 BUs) |
| PRODUCTION | RECOVERIES | All 50 treaties' recoveries (2,540 rows this run) |
| AUDIT | RUN_LOG, LOADING_FACTORS_USED, CONTROL_TOTALS, ADJUSTMENT_LOG | Full lineage for this run |

Verified by direct query after the run (not just a successful exit code):
row counts reconcile exactly (e.g. 1,190 QS + 1,190 XL + 160 AGG = 2,540
recovery rows), and sample rows read as intended, e.g. `"Minor EQ Event -
NA_West (#1)"` and `"Atlantic Coastal Mutual - Treaty 001"` rather than
bare ids.

## PiWind-grounded demo scenario (oasis-poc/piwind_demo_data/) - new ASSUMPTIONs

Added alongside the existing NA Wave-1 `synth:` config (does not replace it)
so this project's own Step 9 engine and Oasis LMF's own engine share a real
event catalogue for a demo. See `oasis-poc/piwind_demo_data/README.md` for
the full provenance of each CSV. New assumptions this introduced:

1. **`std_indep` floor = 15% of mean_loss.** PiWind's own reference SDLoss
   collapses to ~0 at per-event granularity for a 10-location demo
   portfolio; this project's gamma-fit simulate step requires std > 0, so a
   placeholder coefficient-of-variation was used. Not a real actuarial
   figure - revisit if this scenario is ever used for anything beyond a demo.
2. **`peril`="WS", `region`="UK" for every event.** PiWind is a single-peril
   (UK windstorm) model; no per-event peril/region split exists upstream of
   the exposure/location level, so every row got the same two values.
3. **Single business unit ("Property") for this scenario**, unlike the NA
   Wave-1 config's three BUs - GLOB fractions trivially sum to 1.00 for one
   BU. Real multi-BU allocation for a PiWind-style book is unconfirmed.
4. **Treaty terms (GBP, 6 treaties) sized by inspection** of this dataset's
   actual loss scale (per-event mean loss £175k-£3.4M), not from any client
   input - purely so the demo shows non-trivial, non-zero recoveries.
5. **Oasis's own FM results use `SampleType == 1`** ("numerical"/sample-based
   mean) consistently across GUL/IL/RI, not `SampleType == 2` (analytical
   mean) - an arbitrary but consistent choice; see
   `oasis-poc/write_results.py`.
6. **Oasis's real engine run still uses PiWind's own bundled 10-location
   demo exposure**, not any exposure a user uploads - see this project's
   `docs/step12_benchmarks_and_pocs.md` "UPDATE 3" for why that gap was left
   open rather than attempted (needs a real hazard/vulnerability model,
   which is a cat-model-vendor-scale undertaking).
7. **`GRISK_APP_ROLE` deliberately does NOT have account-level `CREATE
   COMPUTE POOL`.** A self-healing version of `run_oasis_real_spcs_job()`
   that recreated `GRISK_POC_POOL_M` on demand was tried and reverted for
   this reason - least-privilege choice for a PoC app role, not an
   oversight. Consequence: once `GRISK_POC_POOL_M` is dropped for cost
   cleanup (as it was, after the UPDATE 3 verification), it must be
   recreated once outside the app (as a role with that privilege) before
   the wizard's "Run real Oasis LMF + FM" button works again - exact DDL in
   `docs/step12_benchmarks_and_pocs.md` "UPDATE 3", point 6.

8. **"Oasis E2E" demo scenario (`oasis-poc/piwind_e2e_demo_data/`)** - built
   to answer "can we see a real end-to-end process, start to finish, with
   one shared run_id?" without claiming it works for Chubb's own data:
   - A synthetic 25-location exposure book
     (`oasis-poc/synthetic_locations/generate_piwind_locations.py`) was
     generated to sit **genuinely inside** PiWind's own real modeled
     coverage area (real `area_peril_id` grid read from
     `areaperil_dict.csv`: lat 52.7339933-52.7946584, lon
     -0.9176515--0.8569864) with occupancy codes PiWind's own
     `vulnerability_dict.csv` actually has curves for - not an arbitrary
     bounding box, and not Chubb's data.
   - Unlike `AUDIT.OASIS_REAL_RUNS` (which generates its own `run_id` and
     only shares event numbering with the wizard's `LANDING.ELT_RAW`),
     `oasis-poc/write_results_e2e.py` **requires** `OASIS_RUN_ID` to be set
     and writes `AUDIT.OASIS_E2E_RUNS` / `PRODUCTION.OASIS_E2E_EVENT_LOSSES`
     under that exact value - `run_oasis_e2e_spcs_job()` in
     `pipeline_snowpark.py` passes the wizard's own run_id through, so this
     is a genuine foreign key, not a coincidence of event IDs.
   - `piwind_e2e_elt.csv`'s `mean_loss` values are this synthetic book's own
     real computed GUL from Oasis's real engine (seed run `e2e-seed-run-01`:
     478 non-zero-loss events, GUL total 552,058,025) - same derivation
     method as `piwind_elt.csv` (occurrence_lt.csv for annual_rate, 15%
     floor on std_indep), just one step further upstream.
   - `piwind_e2e_treaties.csv` sized by inspection to this book's loss scale
     (per-event mean loss GBP 5,661-12,183,687) - this run's particular
     account.csv layers happen to cede ≈0 net (IL ≈ RI); a genuine result
     of this book/layer combination, not a bug.
   - **Still not a route to Chubb's own data**: this only works because the
     25 locations were deliberately placed inside PiWind's tiny modeled
     footprint. The underlying gap from point 6 above (no real
     hazard/vulnerability model for arbitrary uploaded exposure) is
     unchanged - this scenario demonstrates the plumbing, not a resolution
     of that gap.

## Open questions still unresolved (guide section 7)

Not yet answered by the client; nothing in the code guesses at these:
1. Does the PLT carry event date/order within the year?
2. Is the simulation input an ELT, or exposure data?
3. What does "GLOB" stand for, and at what level are fractions defined?
4. Which treaty types/structures are actually in Wave 1?
5. How is simulation implemented in G-Risk today?
6. Reconciliation tolerances and sign-off criteria for parallel run.
7. Is Snowpark Container Services allowed on Chubb's Azure Snowflake account?
