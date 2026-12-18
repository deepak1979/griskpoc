# Step 12: benchmarks and proofs of concept

Scope decisions made with the client before running anything (see chat):
run the benchmark small-scale and extrapolate rather than the full 100K-year
run (credit cost); document the Oasis LMF and SPCS proofs of concept rather
than execute them (both need Docker, and are more open-ended than the rest
of this build).

## Benchmark: SQL vs Snowpark UDTF, extrapolated to 100K years × 50 treaties

Measured for real against the live Snowflake account (`chubb_grisk`
connection, `COMPUTE_WH`, X-Small), at 500 synthetic events × 2,000 simulated
years × 50 treaties (17 of which are XL with reinstatements - see
`src/bench/benchmark.py`):

| Path | Measured (2,000 years) | Linearly extrapolated to 100,000 years |
|---|---|---|
| Local Python/DuckDB, **all 50 treaties** | 1.42 s | **1.18 min** |
| Local Python/DuckDB, **XL subset only (17)** | 2.85 s | **2.37 min** |
| Snowpark UDTF, XL subset, **naive** (re-register + re-upload PLT per treaty) | 93.7 s | 78.1 min |
| Snowpark UDTF, XL subset, **optimised** (upload PLT once, reuse registration) | 41.7 s | **34.78 min** |

Estimated credits for the optimised Snowpark run at 2,000 years: ~0.0116
credits (X-Small = 1 credit/hour); extrapolated linearly to 100K years:
~0.58 credits - trivial cost either way at this treaty count.

**Finding #1 - a real implementation bug/inefficiency, fixed as part of this
benchmark**: calling `apply_registered_xl_udtf` once per treaty re-uploads
the *entire* PLT to a fresh Snowflake temp table every single time, even
though the PLT doesn't change between treaties. Uploading the PLT once and
reusing it (`upload_plt()` + `apply_registered_xl_udtf_on_upload()`, added to
`src/treaty/snowpark_xl.py` as part of this benchmark) more than halved the
Snowpark time for 17 treaty calls (93.7s -> 41.7s). **This is the actual
architectural recommendation for the real build**: persist the PLT in
Snowflake once per run (which Step 10 already does, into `PRODUCTION`) and
have every treaty's UDTF call read from that one table, never re-upload
per-treaty.

**Finding #2 - important caveat on the extrapolation itself**: even after
that fix, 41.7s / 17 calls ≈ 2.5s per call is suspiciously constant
regardless of data size - consistent with Snowflake query-compile and
network round-trip latency *per call* dominating at this small scale, not
genuine per-row compute. That means:
- The **linear "x50 years → x50 time" extrapolation likely overstates** the
  Snowpark UDTF path specifically, because a fixed per-call overhead
  component does *not* scale with years - only the true per-row compute
  component does, and the treaty *count* (17 calls) doesn't change with
  years either.
- The local Python/DuckDB numbers are comfortably under the deck's 30-minute
  target even on this naive linear projection (with a lot of headroom), and
  the mechanism (closed-form vectorised cumulative sum, proven identical to
  the Snowpark UDTF's output in Step 9's tests) scales genuinely linearly
  with row count, so that extrapolation is on firmer ground.
- The Snowpark UDTF number sits right at the 30-minute boundary on this
  small-scale projection, with a plausible argument it would actually come
  in *under* 30 minutes at the real 100K-year scale, once fixed per-call
  overhead is amortised across far more rows per call. **This needs an
  actual at-scale run before committing to a number in the RFP** - don't
  quote either the 78-minute (naive) or 34.78-minute (optimised,
  extrapolated) figures as a guarantee.
- A second lever worth testing before the RFP: a bigger warehouse (Small or
  Medium) parallelises within a single query over more data without
  materially changing per-call compile/round-trip overhead, which should
  help the Snowpark path specifically more than it helps the
  already-fast local path.

**Bottom line for the RFP**: the SQL/vectorised-closed-form approach
(whether run locally in Python or as the DuckDB-style SQL in Snowflake) is
clearly fast enough at any plausible scale. The Snowpark UDTF's value isn't
raw speed for XL reinstatement specifically (the guide's own worked example
shows the vectorised SQL gives an identical answer, faster) - it's useful
where genuinely sequential, hard-to-vectorise per-row logic is unavoidable.
Recommend: use the SQL/window-function approach as the primary
implementation for XL reinstatement in production, with the Snowpark UDTF
kept as a validated, testable reference that proves the SQL path is
correct (as Step 9 already does) rather than as the workhorse.

## Oasis LMF proof of concept - UPDATE: partially executed in a follow-up session

The original plan below (documented, not executed - needs Docker) was the
right call for the full PiWind cat-model PoC. Separately, in a follow-up
session, the narrower question "where would Oasis fit for treaty
application specifically" was investigated for real, without Docker,
using Oasis's newer pure-Python engine (`oasislmf`'s `pytools`, installable
via plain `pip install oasislmf`). Findings:

- **Oasis LMF is open source** (BSD-3-Clause, github.com/OasisLMF).
- Its financial module (`fmpy`) is the right integration point for treaty
  application specifically (not ELT-to-PLT simulation) - see the chat
  record for the full reasoning. Simulation (`gulcalc`/`gulpy`) needs
  Oasis's own hazard/vulnerability/event-set modelling stack, a much
  bigger commitment than swapping in a calculation engine; the financial
  module takes a loss-per-event stream (structurally identical to our PLT)
  and applies policy/reinsurance terms to it - a close interface match to
  Step 9.
- **Confirmed by reading the actual source, not documentation**:
  `calcrule_2` (deductible/attachment/limit/share) is byte-for-byte our QS
  formula, and `calcrule_1` (deductible/limit) is byte-for-byte our plain
  XL formula. Oasis's FM also supports multi-level aggregation with
  back-allocation (for AGG and reinstatement-style structures), but
  whether its back-allocation is order-dependent (matching our guide's
  worked example) or purely pro-rata was not resolved - a real open
  question for anyone pursuing this further.
- **Confirmed by actually running it**: built real `fm_programme`,
  `fm_policytc`, `fm_profile`, `fm_xref` and a `gul` loss stream for the
  guide's own XL worked example, converted them to Oasis's binary format,
  and ran `fmpy` for real. It got through structure-building
  (`--create-financial-structure-files`) but the compute step itself
  crashed with `OSError: [WinError 10038] An operation was attempted on
  something that is not a socket` - `oasislmf`'s stream reader calls
  `select.select()` on a regular file, which only works on sockets on
  Windows. This is a genuine, structural Windows incompatibility in the
  library's I/O layer, not something fixable by changing input format -
  it confirms the package's own "not supported on Windows" warning is
  accurate for the actual calculation engine, and means running Oasis for
  real needs the same thing Step 11's Airflow DAG needs: WSL2, Linux, or a
  container.
- **Net assessment**: Oasis's formulas are a verified, independent match
  for QS/XL and a credible candidate for replacing or complementing Step
  9's treaty engine, specifically for structures beyond what this
  prototype built (multi-layer towers with inuring order). Getting a
  working, verified run needs a POSIX environment - the half-day PoC
  recommended below is still the right next step, now with concrete
  calcrule mappings in hand rather than starting from zero.

## Oasis LMF proof of concept - UPDATE 2: real PiWind data, real Docker run (inconclusive)

A further follow-up session went past the earlier Windows-only `fmpy` test
(hand-built synthetic FM structure files) to actually run the **real**
`OasisPiWind` model end-to-end via Docker, to settle whether our synthetic
`event_id`s would need remapping against PiWind's real event catalog before
a "realistic" test was possible.

**Real PiWind numbers** (from `github.com/OasisLMF/OasisPiWind`, fetched
directly - not estimated): the model's real event catalog
(`model_data/PiWind/events_p.csv`) has **1,447 events, `event_id` 1-1447,
contiguous**; only 491 of those carry footprint rows in the bundled demo
data. `model_id` ("PiWind") and `event_id` are different concepts entirely -
one `model_id` names the whole catalog/version
(`keys_data/PiWind/lookup_config.json`), `event_id` is the per-event key
inside it. **Key finding: this distinction turned out not to matter for
our actual integration point.** Oasis's financial module (`fmpy`, see
UPDATE 1 above) treats `event_id` as an opaque key in the loss stream - it
never validates it against `events_p.csv`/`footprint.csv` (that lookup only
happens upstream, in `gulcalc`, which our "bring your own PLT" approach
bypasses entirely). So remapping our synthetic `event_id`s into PiWind's
1-1447 range would have been cosmetic only, not a real step toward
"realistic" - it wouldn't touch the actual blocker below.

**What was actually run**: cloned `OasisPiWind` (`oasis-poc/piwind_model/`,
gitignored - reproduce with `git clone
https://github.com/OasisLMF/OasisPiWind.git`), pulled the official
`coreoasis/model_worker:latest` image (has `oasislmf` + compiled `ktools`
for Linux, sidestepping the earlier Windows-only `select()` crash
entirely), and ran `oasislmf model run -C oasislmf.json` inside it against
PiWind's **own real bundled demo exposure** (`SourceLocOEDPiWind10.csv`,
10 locations) and its real 1,447-event catalog - not our synthetic data.

Result, **confirmed working end-to-end, no errors**: OED validation, keys
lookup (40 items keyed, 20 key errors against the 10 demo locations), and
full FM structure generation for both IL and RI layers (22 and 72 nodes
respectively) - all against real PiWind data, in about 20 seconds.

Result, **inconclusive**: the actual loss-computation step
(`oasislmf.execution.runner.run`, which launches 8 parallel `gulcalc`
workers per `oasislmf.json`'s `kernel_num_processes: 8`) printed `Gul
starting (0/8 ready)` and never advanced past that for 66+ seconds, while
the whole host sat at 96-99% CPU (confirmed via Windows `Get-Counter`) and
even made the Docker CLI itself unresponsive to `docker ps`. The run was
killed (`wsl --terminate docker-desktop`) at that point on request, before
it either completed or threw a real error. The resource-monitor log left
behind in the mounted volume
(`runs/losses-*/log/resource_monitor.csv`) shows the `gulmc` worker
processes genuinely consuming 30-38% CPU and ~875MB RAM each at the moment
of the kill - i.e. **not a dead hang** - but whether they would have
eventually reported ready (plausibly slow given the host was
simultaneously running Docker Desktop, VS Code, and everything else this
session had open) or were genuinely stuck on something is unresolved.

**Net assessment, updated**: the earlier Windows-specific crash is
confirmed fixed by running in a real Linux container (as expected). A new,
different stall appeared at the `gulcalc` parallel-worker-startup step,
with evidence pointing at resource contention rather than a hard bug, but
this was not proven either way. **Next step, not yet done**: retry with
`kernel_num_processes: 1` (serial, removes 8-way contention as a variable)
on an otherwise-idle machine, with a multi-minute timeout before judging
stuck vs. slow.

## Oasis LMF proof of concept - UPDATE 3: resolved on SPCS, wired into the wizard, real FM treaty numbers

Picks up directly from UPDATE 2's open question (stall vs. genuine bug).
Resolution and everything built on top of it, in order:

**1. The UPDATE 2 stall was resource contention, not a bug.** Moved the
same image to a dedicated `CPU_X64_M` SPCS compute pool
(`GRISK_POC_POOL_M`, created for this test: 6 vCPU / 28 GiB, vs. the laptop
sharing CPU with Docker Desktop/VS Code/everything else). The full MDK run
(`oasislmf model run -C oasislmf.json`) completed end to end in **132.66s**:
keys lookup + FM structure generation in under a second (same as UPDATE 2),
then `gulcalc` actually finished - all 8 workers ready, all 1,447 events
processed in 55s - followed by 21s of IL/RI output processing (24 outputs).
Exit code 0. This is the first time this project's real-PiWind attempt
(real hazard data, real `gulcalc`, real FM) has gone all the way through.

**2. The image push itself was also separately slow (~12-17KB/s) for
unrelated reasons**, diagnosed and fixed in the same session: the user's
actual upload bandwidth tested at ~41-49 Mbps (confirmed both natively and
from inside the Docker VM) - the slow push was a single `docker push`
connection stuck in a degraded state after sitting through earlier network
congestion, not a bandwidth, registry, or latency problem. Killing it and
re-pushing fresh resolved it (~6MB/s, finished in under a minute; later,
unrelated pushes of small incremental changes took 5-12s).

**3. Oasis's own FM treaty module genuinely works** - `il_output`/
`ri_output` in `analysis_settings.json` (PiWind's own bundled config)
request ORD "moment ELT" (`melt`) reports for all three perspectives:
GUL (ground-up loss) = **235,819,240**, IL (insured/gross loss after policy
terms) = **28,989,962**, RI (net loss after Oasis's own treaty recoveries)
= **28,043,524**, so Ceded (IL - RI) = **946,438** against PiWind's own
bundled 10-location demo exposure. This is Oasis's FM module actually
applying policy and reinsurance layer terms, not this project's own QS/XL/
AGG engine - a second, independent treaty-calculation engine, now proven on
real SPCS compute.

**4. Wired into the project, not left as a one-off job log**:
   - `oasis-poc/Dockerfile.piwind_real` now runs `write_results.py` after
     the model run, which reads the ORD `gul/il/ri_S*_melt.csv` outputs and
     pushes GUL/IL/RI totals + per-event mean losses straight into
     `AUDIT.OASIS_REAL_RUNS` / `PRODUCTION.OASIS_REAL_EVENT_LOSSES` (DDL:
     `sql/ddl_oasis_real_results.sql`) using the container's own
     SPCS-injected OAuth token - same "owner's-rights" pattern
     `ui/streamlit_spcs/app.py` already used, just from a one-shot job.
   - `pipeline_snowpark.py` (both `ui/streamlit_app/` and
     `ui/streamlit_spcs/` - kept byte-identical per this project's existing
     convention) gained `run_oasis_real_spcs_job()`, which executes that
     job on `GRISK_POC_POOL_M` and reads the results back.
   - Both wizard front ends gained a "Real OasisLMF + Oasis FM" section at
     the bottom of Step 8 (next to the pre-existing illustrative-fixture
     button), showing GUL/IL/RI/Ceded metrics and a per-event bar chart -
     real numbers, not illustrative.
   - `oasis-poc/piwind_demo_data/` (new): an ELT + loading-factor + GLOB +
     treaty CSV set for **this project's own pipeline**, whose `event_id`
     values and loss figures are derived from PiWind's real event catalogue
     (occurrence rates from `occurrence_lt.csv`, mean losses from PiWind's
     own reference `gul_S1_melt.csv`) rather than synthetic RNG - see that
     folder's own README for exact provenance and every ASSUMPTION made
     building it (also logged in `docs/decisions.md`). Additive: the
     existing NA Wave-1 `synth:` config in `config.yaml` is untouched.

**5. The gap that was NOT closed, by design**: Oasis's real engine still
runs against **PiWind's own bundled exposure**, not whatever a user
uploads via the wizard's Step 1. The two systems now share a real event
catalogue (point 4's CSVs), but Oasis's `gulcalc`/`getmodel` would need a
real hazard + vulnerability model (footprint/vulnerability tables keyed to
areaperil_id/vulnerability_id) mapping this project's own exposures into
Oasis's scheme to simulate anything this project's own users upload - that
is cat-model-vendor-scale work, correctly out of scope for this PoC per the
user's own instruction ("whatever treaty is a gap is fine, leave that").

**Net assessment**: Steps 1-3 above answer UPDATE 2's open question
definitively (contention, not a bug) and prove both the `gulcalc` loss
simulation AND Oasis's own FM treaty module work for real on SPCS compute.
Step 4 turns that from a one-off diagnostic log into a repeatable,
UI-triggered part of this project. Step 5 is the one remaining, clearly
documented gap - not attempted, not hidden.

**6. Cost cleanup, and the one known limitation it creates.** After the
above was verified, `GRISK_POC_POOL_M` was dropped (it cost nothing while
suspended, but the user asked for it cleaned up regardless - the compute
pool object itself, not just an idle node count, was the thing to remove).
A self-healing `CREATE COMPUTE POOL IF NOT EXISTS` (so the wizard's button
could recreate it automatically) was tried in `run_oasis_real_spcs_job()`
and **reverted**: `GRISK_APP_ROLE` (the service's owner - see
`docs/decisions.md`) deliberately has no account-level `CREATE COMPUTE
POOL` privilege, by design, least-privilege choice for a PoC app role, so
that statement would just fail from inside the service. The function still
reads `ALTER COMPUTE POOL GRISK_POC_POOL_M RESUME IF SUSPENDED` - which
needs the pool to already exist.

**Known limitation, not hidden**: the "Run real Oasis LMF + FM" button
in the wizard will fail with "pool does not exist" until `GRISK_POC_POOL_M`
is recreated once, outside the app, as a role with `CREATE COMPUTE POOL`
(e.g. via `snow sql` on the account's default/ACCOUNTADMIN connection):

```sql
CREATE COMPUTE POOL IF NOT EXISTS GRISK_POC_POOL_M
  INSTANCE_FAMILY = CPU_X64_M
  MIN_NODES = 1
  MAX_NODES = 1
  AUTO_SUSPEND_SECS = 120
  AUTO_RESUME = TRUE
  COMMENT = 'Dedicated bigger pool for the real PiWind gulcalc + FM job';
GRANT USAGE, OPERATE, MONITOR ON COMPUTE POOL GRISK_POC_POOL_M TO ROLE GRISK_APP_ROLE;
```

Suspended (not dropped), it costs nothing - so this trade-off only matters
if the pool is dropped again for cleanup between sessions.

### Original plan (still valid, not yet executed with Docker)

What it would take:

1. **Setup**: Oasis LMF publishes a `PiWind` demo model and an
   `oasislmf`/`OasisPlatform` Docker Compose stack
   (github.com/OasisLMF/OasisPiWind, github.com/OasisLMF/OasisPlatform).
   Running it locally means `docker compose up` on that stack, then loading
   the PiWind demo model's analysis settings through the Oasis API or CLI
   (`oasislmf model run`).
2. **What to check** (per the guide - "do not assume"):
   - What input format Oasis actually expects: PiWind ships with its own
     exposure/location files (`location.csv`, `account.csv`) and a OED
     (Open Exposure Data) convention, *not* this project's ELT format
     directly. The real question is whether an ELT (aggregate, no policy
     detail) can be mapped onto Oasis's own loss-table concepts at all, or
     whether Oasis fundamentally wants ground-up exposure data (closer to
     what the guide's glossary calls "Exposure data", the input ELT is
     *derived from*).
   - Oasis's own output is a "GUL" (Ground Up Loss) / "IL" (Insured Loss) /
     "RI" (Reinsurance Loss) file set, generated through its own event-loss
     footprint + financial-module pipeline - this is architecturally a
     *parallel* simulation+financial engine to the one being built here, not
     a drop-in ELT-to-PLT converter. Whether there's a supported path to
     feed a pre-computed PLT (skipping Oasis's own event simulation
     entirely) and use only its financial/reinsurance module is the key
     open question for a real PoC, and isn't something to assume either way
     without running it.
3. **Recommended next step**: a half-day timeboxed PoC - stand up
   OasisPiWind, load its own bundled demo data (not Chubb's), confirm it
   runs end-to-end, then specifically probe whether `oasislmf`'s file
   formats document any supported "bring your own event loss table" entry
   point. Document the answer either way before proposing Oasis as a
   component in the RFP.

## SPCS (Snowpark Container Services) option - documented, not executed

Also not run this session (needs Docker + an SPCS-enabled account/role,
and real compute-pool credit spend). What it would take:

1. **Package**: build a `linux/amd64` Docker image containing a Python
   engine (e.g. the treaty-application reference from Step 9, exposed as a
   small service or batch job) - `docker buildx build --platform
   linux/amd64`.
2. **Push**: `docker tag`/`docker push` to a Snowflake image repository
   (`CREATE IMAGE REPOSITORY`, then push via the account's registry URL -
   requires `SNOWFLAKE.ACCOUNT_USAGE`-level privileges and SPCS enabled on
   the account).
3. **Run**: create a compute pool (`CREATE COMPUTE POOL`) and submit the
   image as a job service (`EXECUTE JOB SERVICE`), pointing at a stage for
   input/output or directly at Snowflake tables via the Snowflake Python
   connector from inside the container.
4. **Compare against Snowpark and AKS**: the dimensions that matter are (a)
   data movement - SPCS and Snowpark both avoid moving data out of
   Snowflake's governed boundary, which AKS does not, a real factor given
   the client's stated NFR that "data stays inside Snowflake's governed
   boundary"; (b) startup/cold-start latency - compute pools have a
   provisioning delay AKS pods may or may not share depending on how
   they're kept warm; (c) flexibility - SPCS runs arbitrary containers
   (any language/runtime), Snowpark Python UDTFs are more constrained but
   have no image-build/push step at all.
5. **Open question #7 from the guide is the actual blocker here**: whether
   SPCS is allowed at all on Chubb's Azure-hosted Snowflake account, or
   whether containerised workloads must run on AKS instead. This needs a
   direct answer from the client before spending any more effort on this
   PoC - if SPCS isn't permitted, the comparison is moot and AKS is the
   only containerised option regardless of its merits.
