# Chubb G-Risk → Snowflake: step-by-step test build guide

Purpose: a guide for Claude Code to build and test, step by step, a **prototype** of the reinsurance simulation pipeline that Chubb wants to move from the legacy G-Risk platform to Snowflake. It uses **synthetic data only**. It is a proof of approach for an RFP response, not production code.

> Rule for Claude Code: build ONE step at a time. For each step write the tests first, then the code, run the tests, and stop for review before the next step. Do not invent business rules. Where this guide marks something **ASSUMPTION**, make it a config value and say so in the code comments.

---

## 1. Context (from the client briefing and deck)

- **Legacy G-Risk:** Chubb's C++/.NET/SQL Server platform (about 25-30 years old). It covers loss allocation, ELT/PLT generation, treaty logic, simulation and aggregation. Performance, compute and orchestration limits are growing with volumes.
- **Decision ("Option C"):** replace G-Risk with a Snowflake-based platform. Moody's TreatyIQ was rejected (vendor lock-in), and so was building a treaty app on top of G-Risk.
- **Treaty calculation** is a **greenfield** capability (no existing internal system). **Hard gaps** to deliver first: treaty model builder and treaty application. **Partial gaps** (can be phased): simulation and aggregation engines.
- **Platform:** Snowflake is primary. Snowpark handles compute-heavy steps (loading factors, post-simulation processing, loss calculations). No Databricks or Informatica. Orchestration is Astronomer (managed Airflow), with AKS/Kubernetes where needed. Power BI is the strategic BI tool.
- **Oasis LMF** is optional (added value if proposed). Open question: can it take an ELT as input? Treat it as a separate proof of concept (Step 12).
- **Scope and timing:** Wave 1 is North America. 9-10 months from a January 2027 start, October go-live, outcome-based delivery. G-Risk runs in parallel first and is decommissioned after reconciliation and business acceptance.
- **NFRs:** auditability, reconciliation, observability, lineage, recoverability and retention are built in. Data stays inside Snowflake's governed boundary.
- **Deck's performance target:** 100,000 simulated years × 50 treaties in under 30 minutes.

## 2. Glossary

| Term | Meaning here |
|---|---|
| ELT | Event Loss Table: one row per modeled event with annual rate and loss statistics (mean, std dev split independent/correlated, max exposure). Aggregate, no policy detail. |
| PLT / YLT / YELT | Period (Year) Loss Table: one row per simulated loss occurrence per simulated year. Deck schema: `year_id, event_id, loss_amount`. |
| Exposure data | Input to a cat model: insured locations/policies with TIV, terms, LOB, BU. Large and detailed. ELT is *derived* from it. |
| Loading factor | Multiplier applied to ELT by BU × Region × Peril, with a 4-level hierarchical fallback (deck). |
| GLOB allocation | Splits losses across business groups by fractions that must sum to 1.00 per peril/region (deck). The expansion of "GLOB" is not given in the materials. |
| QS | Quota share: proportional treaty. Ceded = share × loss. |
| XL | Excess of loss: pays above a retention up to a limit, per occurrence. May have reinstatements. |
| AGG | Aggregate treaty: applies annual aggregate retention/limit across a year's losses. |
| Reinstatement | Restores a layer's limit after a recovery, usually for an additional premium. |
| Seed registry | Records the canonical random seed per run so simulations are reproducible. |

## 3. Target flow (prototype)

```
Sources -> LANDING -> STAGING (ELT) -> [loading factors] -> [FX normalise]
        -> SIMULATION (ELT -> PLT, seeded) -> [post-sim adjuster] -> [GLOB allocation on PLT]
        -> [treaty application: QS / XL / AGG] -> PRODUCTION (recoveries) -> REPORTING
                 every step writes to AUDIT (lineage, control totals, run id, seed)
```

Snowflake zones (schemas): `LANDING` (raw), `STAGING` (in progress), `SIMULATION`, `PRODUCTION` (validated), `AUDIT` (lineage), `REPORTING`.

## 4. Project setup (Step 0)

- Python 3.11, `pytest`, `pandas`, `numpy`, `scipy`, `snowflake-snowpark-python`, `snowflake-connector-python`.
- Local-first: run each calculation as **pure Python/NumPy functions** with unit tests, then add a Snowflake implementation and compare the two. The pure-Python version is the **golden reference**.
- Config via a `config.yaml` (connection names, warehouse, schema names, seed, number of years). No credentials in code; use environment variables.
- Suggested layout:

```
src/
  synth/        # synthetic data generators
  ingest/       # landing + staging loads, control totals
  loading/      # loading factor engine
  fx/           # currency normaliser
  simulate/     # ELT -> PLT sampler, seed registry
  adjust/       # post-sim adjuster
  glob/         # GLOB allocator
  treaty/       # qs.py, xl.py, agg.py (reference) + snowflake variants
  audit/        # run log, control totals, lineage
  bench/        # performance benchmark
sql/            # DDL and SQL implementations
tests/
```

Acceptance for Step 0: `pytest` runs (empty tests pass), a Snowflake connection test passes, and the six schemas exist.

## 5. Step-by-step build plan

Each step lists **inputs, outputs, tests/acceptance**.

### Step 1: Synthetic data generators
- **ELT** (`event_id, annual_rate, mean_loss, std_indep, std_corr, max_exposure, peril, region`): about 20,000 events, several perils/regions, seeded.
- **Loading factor matrix** (BU × Region × Peril) plus a deliberately incomplete set to exercise the fallback.
- **GLOB fractions** per peril/region, summing to 1.00 (and a deliberately broken set).
- **FX rates** (daily, several currencies) and treaty definitions (QS, XL with reinstatements, AGG), about 50 treaties.
- Tests: deterministic output for a fixed seed; schemas match; row counts as configured.

### Step 2: Landing and staging load with control totals
- Load synthetic files into `LANDING`, validate schema, move to `STAGING`.
- Control totals recorded in `AUDIT`: row counts, sum of rates, sum of mean losses, per source vs per target.
- Tests: totals match after load; a corrupted file is rejected with a clear error; an audit row is written for every load.

### Step 3: Loading factor engine
- Join ELT to the BU × Region × Peril matrix and multiply losses. **4-level hierarchical fallback**: **ASSUMPTION** that levels run from most to least specific (BU+Region+Peril → BU+Peril → Region+Peril → Peril default). Make the levels configurable.
- Single set-based SQL/Snowpark operation (no row loops).
- Tests: expected factor chosen per fallback level; an unmatched event raises a clear error; output row count equals input; total before/after reconciles to expected multiplier effect.

### Step 4: GLOB allocator validation
- Assert fractions sum to 1.00 per peril/region (tolerance 1e-9). On failure, **fail the run** (the deck says it fails the DAG).
- Tests: valid set passes; broken set fails with the offending peril/region named. Gross vs net fraction tables supported as separate inputs (**ASSUMPTION**).

### Step 5: Currency normaliser
- Convert all loss amounts to the treaty currency using the FX table, in Snowflake.
- Tests: known conversions; missing rate raises an error; round-trip tolerance.

### Step 6: Simulation (ELT → PLT), seeded
- **ASSUMPTION (needs client confirmation):** simulate from ELT. For each simulated year draw the number of occurrences per event from a Poisson(annual_rate), and the loss per occurrence from a distribution fitted to mean and std dev (beta or gamma). Make the distribution configurable.
- Seed registry: record the seed per run; the same seed must reproduce the same PLT exactly.
- Output schema: `year_id, event_id, loss_amount`. Also try adding `event_seq`/`event_date` so order within the year exists (reinstatement/aggregate logic depends on it). Flag if the client's PLT has no such field.
- Tests: reproducibility with the same seed; different seeds differ; simulated mean annual loss approximates the ELT's expected value within tolerance; parallel (partitioned) runs equal serial run for the same seed.

### Step 7: Post-simulation adjuster
- Apply correction multipliers to PLT rows. The **original PLT stays immutable**; adjusted PLT is a new table. Every adjustment logged with `reason_code, approver, timestamp`.
- Tests: original unchanged (hash compare); adjusted equals original × multiplier; audit rows present.

### Step 8: GLOB allocation on the PLT (post-simulation)
- Split each PLT loss by the fractions into BU/group rows.
- Control total: sum of split losses equals original per year and overall. Fail on mismatch.
- Tests: sums match to tolerance; fractions applied by peril/region.

### Step 9: Treaty application (core of the work)
Build the **Python reference first**, then SQL and Snowpark versions, and compare results exactly.

- **QS:** `ceded = share × loss` (optional per-occurrence cap). Stateless, so plain SQL.
- **XL per occurrence (single layer):** `recovery = min(max(loss - retention, 0), limit)`.
- **XL with reinstatements** (order-dependent within a year): track remaining limit; process occurrences in order; total recoverable in a year = `limit × (1 + number_of_reinstatements)`. Reinstatement premium for each recovery (pro-rata as to amount) = `premium × reinstated_amount / limit × reinstatement_rate`. **Needs event order within the year.**
- **AGG:** apply annual aggregate retention and limit to the year's total.
- **Worked example for a test:** layer 50M xs 20M, 1 reinstatement at 100%, annual aggregate limit 100M. Events in one year: 30M, 80M, 60M. Recoveries are 10M, 50M, 40M (after the first two, remaining limit is 40M, the third is capped at 40M); total 100M = aggregate limit. Use this and a few edge cases (loss below retention, loss exactly at limit, multiple layers).
- Implementations to compare:
  1. Pure Python reference.
  2. SQL (window functions: running sums per year ordered by sequence).
  3. Snowpark **UDTF partitioned by year**, with `process()` per row and state across the partition.
- Tests: all three implementations give identical recoveries on the Step 1 data; edge cases pass; QS needs no ordering; run for 50 treaties.

### Step 10: Production write, audit and reporting
- Write recoveries to `PRODUCTION`, with run id, seed, input hashes and control totals in `AUDIT`.
- Reporting views: AAL, OEP/AEP curves, TVaR by BU and treaty, gross vs ceded vs net.
- Tests: audit lineage lets you trace a recovery row back to its PLT year, loading factor and seed; reconciliation views balance (gross = ceded + net).

### Step 11: Orchestration and parallel-run reconciliation
- Express the steps as an Airflow DAG (Astronomer-compatible). Fail-fast on any assertion (GLOB sum, control totals).
- Parallel-run check: a comparison step that takes legacy G-Risk output (synthetic stand-in) and the new output and reports differences against a configurable tolerance.

### Step 12 (optional): Benchmarks and proofs of concept
- **Benchmark:** 100K years × 50 treaties. Record runtime, warehouse size and credits for SQL vs Snowpark UDTF. Target from the deck: under 30 minutes.
- **Oasis LMF proof of concept:** run the PiWind demo model locally in Docker. Check what inputs it accepts and whether an ELT-to-PLT path exists. Document the result; do not assume.
- **SPCS option:** package an engine as a linux/amd64 Docker image, push it to a Snowflake image repository, run it as a job service on a compute pool, and compare against Snowpark and AKS on runtime and data movement.

## 6. Cross-cutting requirements

- **Auditability:** every step writes run id, inputs, outputs, row counts, control totals, seed and timestamps.
- **Reproducibility:** same inputs and seed give the same outputs.
- **Reconciliation:** a control total after each transformation; mismatch fails the run.
- **Idempotency:** re-running a step with the same run id must not duplicate rows.
- **No hardcoded business rules:** loading-factor levels, tolerances, distributions and treaty terms are configuration.

## 7. Open questions (do not guess in code)

1. Does the PLT carry event date/order within the year?
2. Is the simulation input an ELT, or exposure data? How does allocation to LOB/BU work (fractions vs lower-granularity simulation)?
3. What exactly does "GLOB" stand for, and at what level are fractions defined? Are they applied pre-simulation, post-simulation, or both?
4. Which treaty types and structures are in Wave 1 (QS, XL, AGG, multi-layer, reinstatement terms)?
5. How is simulation implemented in G-Risk today, and what are its inputs/outputs?
6. Reconciliation tolerances and sign-off criteria for parallel run.
7. Is Snowpark Container Services allowed on Chubb's Azure Snowflake account, or must containerised workloads run on AKS?

## 8. How to use this file with Claude Code

1. Put this file in an empty project folder as `CLAUDE.md` (or reference it from one).
2. Start with: *"Read the guide. Do Step 0 and Step 1 only. Write the tests first, then the code, run them, and stop."*
3. After each step is reviewed, ask for the next: *"Proceed to Step N."*
4. Keep a `docs/decisions.md` where every ASSUMPTION is recorded and later confirmed or changed against the client's answers.
