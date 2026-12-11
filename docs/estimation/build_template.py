"""Builds the Chubb G-Risk -> Snowflake fixed-price estimation template."""
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.formatting.rule import CellIsRule
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.chart import BarChart, PieChart, Reference
from openpyxl.utils import get_column_letter

FONT_NAME = "Arial"
TITLE_FONT = Font(name=FONT_NAME, size=16, bold=True, color="FFFFFF")
TITLE_FILL = PatternFill("solid", fgColor="1F4E78")
HEADER_FONT = Font(name=FONT_NAME, size=10, bold=True, color="FFFFFF")
HEADER_FILL = PatternFill("solid", fgColor="2E5C8A")
BODY_FONT = Font(name=FONT_NAME, size=10)
BOLD_FONT = Font(name=FONT_NAME, size=10, bold=True)
INPUT_FONT = Font(name=FONT_NAME, size=10, bold=True, color="0000FF")
INPUT_FILL = PatternFill("solid", fgColor="FFFF99")
NOTE_FONT = Font(name=FONT_NAME, size=9, italic=True, color="595959")
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

SIMPLE_FILL = PatternFill("solid", fgColor="C6E0B4")
MEDIUM_FILL = PatternFill("solid", fgColor="FFE699")
COMPLEX_FILL = PatternFill("solid", fgColor="F8CBAD")

wb = openpyxl.Workbook()
wb.remove(wb.active)


def title_bar(ws, text, span, row=1, height=26):
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=span)
    c = ws.cell(row=row, column=1, value=text)
    c.font = TITLE_FONT
    c.fill = TITLE_FILL
    c.alignment = Alignment(vertical="center", horizontal="left", indent=1)
    ws.row_dimensions[row].height = height
    for col in range(1, span + 1):
        ws.cell(row=row, column=col).fill = TITLE_FILL


def header_row(ws, row, headers, start_col=1):
    for i, h in enumerate(headers):
        c = ws.cell(row=row, column=start_col + i, value=h)
        c.font = HEADER_FONT
        c.fill = HEADER_FILL
        c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        c.border = BORDER
    ws.row_dimensions[row].height = 30


def style_body_row(ws, row, ncols, start_col=1):
    for i in range(ncols):
        c = ws.cell(row=row, column=start_col + i)
        if c.font is None or c.font.name != "Arial" or c.font.color is None or c.font.color.rgb not in ("FF0000FF",):
            c.font = BODY_FONT
        c.border = BORDER
        c.alignment = Alignment(vertical="top", wrap_text=True)


# =====================================================================
# SHEET 1: READ ME
# =====================================================================
ws = wb.create_sheet("Read Me")
ws.sheet_view.showGridLines = False
title_bar(ws, "Chubb G-Risk \u2192 Snowflake: Fixed-Price Estimation Template", 6)

r = 3
ws.cell(row=r, column=1, value=(
    "Purpose: ground a fixed-price proposal for building the full production data lifecycle "
    "(raw portfolio events \u2192 ELT \u2192 custom Monte Carlo PLT simulation \u2192 post-sim adjustment \u2192 "
    "GLOB allocation \u2192 treaty application) on Snowflake, using this proof-of-concept build and the "
    "hands-on Oasis LMF evaluation done in this engagement as the evidence base."
)).font = BODY_FONT
ws.merge_cells(start_row=r, start_column=1, end_row=r + 2, end_column=6)
ws.cell(row=r, column=1).alignment = Alignment(wrap_text=True, vertical="top")

r = 7
ws.cell(row=r, column=1, value="How to use this workbook").font = BOLD_FONT
r += 1
instructions = [
    "1. Assumptions tab: set your own day rates (yellow cells) and confirm the scale assumptions (events/treaties/years) with Chubb.",
    "2. Lifecycle Components tab: the grounded work breakdown - adjust Effort Low/High (yellow cells) if your team's experience differs.",
    "3. Pricing Calculator tab: computes cost automatically from effort x blended rate - no manual edits needed, it recalculates.",
    "4. Summary & Charts tab: roll-up view and the final fixed-price figure for the proposal.",
    "5. Risk Register tab: known unknowns that should be flagged to the client or priced as discovery spikes before final sign-off.",
]
for line in instructions:
    ws.cell(row=r, column=1, value=line).font = BODY_FONT
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=6)
    r += 1

r += 1
ws.cell(row=r, column=1, value="Legend").font = BOLD_FONT
r += 1
legend_items = [
    ("Yellow fill, blue bold text", "Editable input cell - fill in your own numbers", INPUT_FILL),
    ("Green fill (Complexity column)", "Simple - close match to this PoC's already-proven pattern", SIMPLE_FILL),
    ("Amber fill (Complexity column)", "Medium - needs real engineering effort and some new design", MEDIUM_FILL),
    ("Red/orange fill (Complexity column)", "Complex - core differentiator, high uncertainty, or a genuine open question", COMPLEX_FILL),
]
for label, desc, fill in legend_items:
    c1 = ws.cell(row=r, column=1, value=label)
    c1.font = BODY_FONT
    c1.fill = fill
    c1.border = BORDER
    c2 = ws.cell(row=r, column=2, value=desc)
    c2.font = BODY_FONT
    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=6)
    r += 1

r += 1
ws.cell(row=r, column=1, value=(
    "Caveat: effort figures are planning-level, order-of-magnitude estimates grounded in this PoC's "
    "actual build experience (CLAUDE.md step guide) plus direct, hands-on verification of Oasis LMF's "
    "capabilities performed during this engagement (calc-rule equivalence, Monte Carlo confirmation, "
    "SPCS provisioning, container build/push - all done live, not assumed). They are NOT a committed "
    "quote. Several items are flagged Complex specifically because they depend on information only "
    "Chubb can provide (real portfolio-level raw data samples, legacy G-Risk reconciliation tolerances, "
    "actual production scale, confirmed GLOB semantics) - see the Risk Register tab."
)).font = NOTE_FONT
ws.merge_cells(start_row=r, start_column=1, end_row=r + 3, end_column=6)
ws.cell(row=r, column=1).alignment = Alignment(wrap_text=True, vertical="top")

widths = [30, 70, 14, 14, 14, 14]
for i, w in enumerate(widths, start=1):
    ws.column_dimensions[get_column_letter(i)].width = w

# =====================================================================
# SHEET 2: ASSUMPTIONS
# =====================================================================
ws = wb.create_sheet("Assumptions")
ws.sheet_view.showGridLines = False
title_bar(ws, "Assumptions & Inputs", 4)

r = 3
ws.cell(row=r, column=1, value="Scale Assumptions (confirm with Chubb before fixing price)").font = BOLD_FONT
r += 1
header_row(ws, r, ["Parameter", "Value", "Unit", "Source / Note"])
scale_rows_start = r + 1
scale_data = [
    ("Number of modeled events", 20000, "events", "CLAUDE.md Step 1 guidance - ASSUMPTION, confirm with Chubb"),
    ("Number of treaties", 50, "treaties", "CLAUDE.md deck performance target"),
    ("Number of simulated years per run", 100000, "years", "CLAUDE.md deck performance target"),
    ("Target simulation + treaty runtime", 30, "minutes", "CLAUDE.md deck performance target (hard NFR)"),
    ("Number of business units", 3, "BUs", "This PoC's synthetic default (Property/Casualty/Marine) - confirm actual"),
    ("Number of regions", 3, "regions", "This PoC's synthetic default - confirm actual"),
    ("Number of perils", 3, "perils", "This PoC's synthetic default - confirm actual"),
]
r += 1
for name, val, unit, note in scale_data:
    ws.cell(row=r, column=1, value=name).font = BODY_FONT
    vcell = ws.cell(row=r, column=2, value=val)
    vcell.font = INPUT_FONT
    vcell.fill = INPUT_FILL
    vcell.number_format = "#,##0"
    ws.cell(row=r, column=3, value=unit).font = BODY_FONT
    ncell = ws.cell(row=r, column=4, value=note)
    ncell.font = NOTE_FONT
    ncell.alignment = Alignment(wrap_text=True)
    for col in range(1, 5):
        ws.cell(row=r, column=col).border = BORDER
    r += 1

r += 1
ws.cell(row=r, column=1, value="Rate Card (fill in your own commercial day rates - local currency)").font = BOLD_FONT
r += 1
header_row(ws, r, ["Role", "Blended Day Rate", "Currency", "Notes"])
rate_start = r + 1
roles = [
    "Solution Architect",
    "Snowflake / Snowpark Engineer",
    "Data Engineer (ingestion / ETL)",
    "Actuarial / Treaty SME",
    "Frontend Engineer (Angular)",
    "QA / Test Engineer",
    "DevOps / Platform Engineer (incl. SPCS/K8s)",
    "Project / Delivery Manager",
]
r += 1
for role in roles:
    ws.cell(row=r, column=1, value=role).font = BODY_FONT
    rcell = ws.cell(row=r, column=2, value=0)
    rcell.font = INPUT_FONT
    rcell.fill = INPUT_FILL
    rcell.number_format = "#,##0"
    ccell = ws.cell(row=r, column=3, value="TBD")
    ccell.font = INPUT_FONT
    ccell.fill = INPUT_FILL
    ws.cell(row=r, column=4, value="Fill in your own commercial rate").font = NOTE_FONT
    for col in range(1, 5):
        ws.cell(row=r, column=col).border = BORDER
    r += 1
rate_end = r - 1

blended_row = r
ws.cell(row=r, column=1, value="Blended Average Day Rate (auto-computed)").font = BOLD_FONT
bcell = ws.cell(row=r, column=2, value=f"=AVERAGE(B{rate_start}:B{rate_end})")
bcell.font = BOLD_FONT
bcell.number_format = "#,##0"
for col in range(1, 5):
    ws.cell(row=r, column=col).border = BORDER
r += 2

contingency_row = r
ws.cell(row=r, column=1, value="Contingency %").font = BOLD_FONT
ccell = ws.cell(row=r, column=2, value=0.15)
ccell.font = INPUT_FONT
ccell.fill = INPUT_FILL
ccell.number_format = "0%"
ws.cell(row=r, column=4, value="Buffer applied to the effort subtotal for estimation risk").font = NOTE_FONT
for col in range(1, 5):
    ws.cell(row=r, column=col).border = BORDER

for i, w in enumerate([38, 18, 12, 55], start=1):
    ws.column_dimensions[get_column_letter(i)].width = w

ASSUMPTIONS_BLENDED_CELL = f"Assumptions!$B${blended_row}"
ASSUMPTIONS_CONTINGENCY_CELL = f"Assumptions!$B${contingency_row}"

# =====================================================================
# SHEET 3: LIFECYCLE COMPONENTS
# =====================================================================
ws = wb.create_sheet("Lifecycle Components")
ws.sheet_view.showGridLines = False
title_bar(ws, "Lifecycle Components - Grounded Work Breakdown", 11)

hdr_row = 3
headers = ["Phase", "#", "Component", "Description", "Build Approach", "Oasis LMF Reuse",
           "Complexity", "Effort Low (days)", "Effort High (days)", "Effort Expected (days)",
           "Key Risk / Grounding Note"]
header_row(ws, hdr_row, headers)

# (phase, #, component, description, build approach, oasis reuse, complexity, low, high, note)
components = [
("0 - Foundation", 1, "Snowflake environment setup (DB/schemas/RBAC/warehouses)",
 "Create the GRISK_POC-equivalent database, 6 zone schemas (LANDING/STAGING/SIMULATION/PRODUCTION/AUDIT/REPORTING), roles and warehouses.",
 "Native Snowflake", "No", "Simple", 3, 5,
 "Mechanical setup - directly proven in this PoC build."),
("0 - Foundation", 2, "SPCS compute pool + image repository provisioning",
 "Provision a dedicated compute pool and image repository for containerized workloads (e.g. an Oasis LMF image).",
 "Native Snowflake (SPCS)", "N/A", "Simple", 2, 4,
 "Verified hands-on this engagement on a comparable Azure-region account - compute pool and image repository both provisioned cleanly."),
("0 - Foundation", 3, "CI/CD + environment promotion (dev/test/prod)",
 "Pipeline to promote schema/code changes across environments with change control.",
 "DevOps / Native", "No", "Medium", 8, 15,
 "Not yet built in the current PoC; standard pattern but needs Chubb's own CI/CD standards confirmed."),

("1 - Ingestion", 4, "Portfolio-level raw event ingestion & mapping",
 "Ingest Chubb's real raw data (at PORTFOLIO level, not contract/event level) and derive per-event identity + statistics an ELT needs.",
 "Custom", "Partial (OED mapping concepts)", "Complex", 25, 45,
 "HIGHEST UNCERTAINTY ITEM. This PoC's synthetic ELT already assumes per-event annual_rate/mean/std exist - deriving those FROM portfolio-level aggregates (no contract/event granularity) is an open actuarial/statistical design question (CLAUDE.md Open Q2), not a plain ETL task. Needs a real data sample before this can be tightly priced."),
("1 - Ingestion", 5, "Landing/Staging load with control totals",
 "Load raw/derived ELT into LANDING then STAGING, with row-count and sum-of-rate/loss control totals written to AUDIT.",
 "Native Snowflake", "No", "Simple", 5, 8,
 "Directly follows this PoC's already-built and verified pattern (CLAUDE.md Step 2)."),

("2 - Enrichment", 6, "Loading factor engine (4-level hierarchical fallback)",
 "Join ELT to BU x Region x Peril loading factor matrix with a most-to-least-specific fallback chain.",
 "Snowpark / SQL", "No", "Medium", 8, 12,
 "Pattern already proven in this PoC (Step 3); fallback hierarchy order is still an ASSUMPTION needing Chubb actuary sign-off."),
("2 - Enrichment", 7, "GLOB allocator validation (pre-simulation)",
 "Validate that GLOB fractions sum to 1.00 per peril/region within tolerance; fail the run on breach.",
 "Snowpark / SQL", "No", "Medium", 6, 10,
 "Validation logic proven (Step 4); exact meaning/level of \"GLOB\" is unconfirmed (CLAUDE.md Open Q3)."),
("2 - Enrichment", 8, "Currency normalisation",
 "Convert all loss amounts to treaty currency using an FX rate table, computed in Snowflake.",
 "Snowpark", "No", "Simple", 4, 6,
 "Proven pattern (Step 5); low risk, config-driven."),

("3 - Simulation", 9, "ELT -> PLT custom Monte Carlo simulation engine",
 "Core simulation: for each simulated year, sample occurrence counts and per-occurrence losses from the ELT's statistical parameters.",
 "Custom (Python/Snowpark) - Oasis as reference only", "Partial (methodology benchmark only)", "Complex", 35, 60,
 "Core proprietary IP. Must hit the deck's 100K-years x 50-treaties <30min target - real performance engineering required (partitioning, warehouse sizing, possibly SPCS), not just correctness. Oasis's own Monte Carlo (gulmc, confirmed via Philox4x32 RNG this engagement) needs hazard/vulnerability inputs this project's portfolio-level data doesn't supply - NOT a drop-in replacement."),
("3 - Simulation", 10, "Seed registry & reproducibility",
 "Record the seed per run; the same seed must reproduce an identical PLT.",
 "Custom", "No", "Simple", 3, 5,
 "Already proven pattern in this PoC."),
("3 - Simulation", 11, "Post-simulation adjuster (Step 7)",
 "Apply correction multipliers to PLT rows into a new PLT_ADJUSTED table; original PLT stays immutable; every adjustment logged.",
 "Snowpark / SQL", "No", "Simple", 5, 8,
 "Proven pattern; immutable-original + audit log already built and verified in this PoC."),
("3 - Simulation", 12, "GLOB allocation on the PLT (Step 8, post-simulation)",
 "Split each adjusted PLT loss by BU/group fractions into PLT_BU_SPLIT; control-total reconciliation against the original.",
 "Snowpark / SQL", "No", "Medium", 6, 10,
 "Proven pattern; control-total reconciliation adds rigor and testing effort."),

("4 - Treaty", 13, "Treaty model builder (config/UI for QS/XL/AGG definitions)",
 "A genuinely new capability to define and manage treaty terms - no legacy system to migrate from.",
 "Custom (new capability)", "No", "Complex", 25, 40,
 "CLAUDE.md flags this as a \"hard gap\" - greenfield. Needs real UX/config-model design, not just a backend table."),
("4 - Treaty", 14, "Treaty application - QS (quota share, proportional)",
 "ceded = share x loss, with optional per-occurrence cap.",
 "Snowpark / SQL", "Yes - Oasis calcrule_2 verified byte-identical", "Simple", 5, 8,
 "Verified this engagement: Oasis's calcrule_2 matches this project's QS formula exactly by reading the actual source - low risk either build path."),
("4 - Treaty", 15, "Treaty application - plain XL (per-occurrence)",
 "recovery = min(max(loss - retention, 0), limit), single layer, no reinstatement.",
 "Snowpark / SQL", "Yes - Oasis calcrule_1 verified byte-identical", "Simple", 5, 8,
 "Verified this engagement: Oasis's calcrule_1 is a byte-for-byte match for this formula."),
("4 - Treaty", 16, "Treaty application - XL with reinstatements",
 "Order-dependent within a year: track remaining limit across occurrences in event_seq order; charge reinstatement premium per recovery.",
 "Custom (Snowpark UDTF, order-dependent)", "No - confirmed absent", "Complex", 25, 40,
 "Verified this engagement: grepped the ENTIRE installed oasislmf package for \"reinstatement\" - zero genuine matches. back_allocation.py supports only pro-rata or no-allocation, not sequential exhaustion. Must build custom exactly as this PoC's Step 9 Snowpark UDTF already does - highest-confidence \"must build ourselves\" item."),
("4 - Treaty", 17, "Treaty application - AGG (annual aggregate)",
 "Apply annual aggregate retention and limit across a year's total losses.",
 "Snowpark / SQL", "Partial - Oasis back-allocation is pro-rata only", "Medium", 10, 15,
 "Oasis's back-allocation (confirmed this engagement) is pro-rata/no-allocation only, not inherently this project's order-dependent AGG worked example - build and validate custom against the CLAUDE.md worked example."),
("4 - Treaty", 18, "Multi-layer / inuring order support (stacked treaties)",
 "Support towers of multiple treaty layers applied in a defined inuring order.",
 "Custom", "Partial - architecture reference only", "Complex", 20, 35,
 "Beyond this PoC's current single-layer scope. Oasis's multi-level program structure (confirmed: manager.py level/layer handling) is a candidate reference architecture, not a ready-made solution."),

("5 - Production & Reporting", 19, "Production write + audit/lineage (Step 10)",
 "Write recoveries to PRODUCTION with run id, seed, input hashes and control totals in AUDIT; full lineage traceability.",
 "Native Snowflake", "No", "Simple", 5, 8,
 "Proven pattern - RUN_LOG, CONTROL_TOTALS and lineage already built and verified end-to-end in this PoC."),
("5 - Production & Reporting", 20, "Power BI reporting layer (AAL, OEP/AEP curves, TVaR)",
 "Build the strategic BI layer: average annual loss, exceedance probability curves, tail value-at-risk by BU and treaty.",
 "Power BI + Snowflake views", "No", "Medium", 15, 25,
 "New BI build; exact curve/TVaR definitions need actuarial sign-off before development."),
("5 - Production & Reporting", 21, "Guided Angular+FastAPI dashboard",
 "A guided, tab-based operational dashboard (business process view, data explorer, final output, audit & lineage, lineage map, admin).",
 "Custom", "No", "Medium", 20, 30,
 "This PoC itself is a working reference implementation (6 tabs including a lineage map) - directly reusable as a starting point, cutting real build effort here."),

("6 - Orchestration & NFRs", 22, "Airflow/Astronomer DAG orchestration",
 "Express the pipeline steps as a managed Airflow DAG with fail-fast assertions on control totals/GLOB sums.",
 "Native (Astronomer)", "No", "Medium", 10, 18,
 "Confirmed structurally in this PoC's DAG design; real AKS/Kubernetes deployment adds operational effort."),
("6 - Orchestration & NFRs", 23, "Parallel-run reconciliation vs legacy G-Risk",
 "Compare legacy G-Risk output to new Snowflake output against a configurable tolerance during the parallel-run period.",
 "Custom", "No", "Complex", 20, 35,
 "HIGH UNCERTAINTY. Tolerance criteria and legacy output format are open questions (CLAUDE.md Open Q6) - cannot be tightly scoped until Chubb provides a real G-Risk output sample. Recommend pricing as a discovery spike first."),
("6 - Orchestration & NFRs", 24, "Cross-cutting NFRs (auditability, idempotency, retention)",
 "Remaining hardening beyond what's built step-by-step: retention policies, recoverability drills, idempotent re-run guarantees.",
 "Native Snowflake + custom", "No", "Medium", 15, 25,
 "Partially built into every step already in this PoC; this line is the remaining hardening and drill/testing effort."),

("7 - Oasis Enablement (Optional)", 25, "SPCS/Kubernetes containerized compute for Oasis",
 "Stand up a production SPCS (or AKS) environment to run an Oasis LMF container as a job service.",
 "Native Snowflake SPCS", "N/A", "Medium", 10, 18,
 "Verified hands-on this engagement: compute pool + image repository provisioned, a real oasislmf image built and pushed successfully."),
("7 - Oasis Enablement (Optional)", 26, "Oasis FM integration for QS/XL (optional alternate engine)",
 "Wire Oasis's financial module in as a second/validation engine for the treaty types it already matches.",
 "Oasis-based", "Yes", "Medium", 15, 25,
 "Only worth pricing if Chubb wants Oasis as a second/validation engine rather than replacing Phase 4's custom build; calc-rule equivalence already verified this engagement, cutting PoC cost."),
("7 - Oasis Enablement (Optional)", 27, "Benchmark: 100K years x 50 treaties performance validation",
 "Prove the deck's <30 minute target at full target scale, whichever engine(s) are chosen.",
 "Custom benchmarking", "No", "Medium", 10, 15,
 "Needed regardless of engine choice. This PoC's own Step 12 benchmark (SQL vs Snowpark UDTF) is a direct starting point."),
]

row = hdr_row + 1
first_data_row = row
for (phase, num, comp, desc, approach, oasis, complexity, lo, hi, note) in components:
    ws.cell(row=row, column=1, value=phase).font = BODY_FONT
    ws.cell(row=row, column=2, value=num).font = BODY_FONT
    ws.cell(row=row, column=3, value=comp).font = BOLD_FONT
    ws.cell(row=row, column=4, value=desc).font = BODY_FONT
    ws.cell(row=row, column=5, value=approach).font = BODY_FONT
    ws.cell(row=row, column=6, value=oasis).font = BODY_FONT
    ccell = ws.cell(row=row, column=7, value=complexity)
    ccell.font = BOLD_FONT
    ccell.alignment = Alignment(horizontal="center", vertical="top")
    locell = ws.cell(row=row, column=8, value=lo)
    locell.font = INPUT_FONT
    locell.fill = INPUT_FILL
    locell.number_format = "#,##0"
    hicell = ws.cell(row=row, column=9, value=hi)
    hicell.font = INPUT_FONT
    hicell.fill = INPUT_FILL
    hicell.number_format = "#,##0"
    expcell = ws.cell(row=row, column=10, value=f"=AVERAGE(H{row}:I{row})")
    expcell.font = BODY_FONT
    expcell.number_format = "#,##0.0"
    ws.cell(row=row, column=11, value=note).font = NOTE_FONT
    style_body_row(ws, row, 11)
    row += 1
last_data_row = row - 1

# Complexity dropdown + conditional formatting
dv = DataValidation(type="list", formula1='"Simple,Medium,Complex"', allow_blank=False)
ws.add_data_validation(dv)
dv.add(f"G{first_data_row}:G{last_data_row}")

rng = f"G{first_data_row}:G{last_data_row}"
ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"Simple"'], fill=SIMPLE_FILL))
ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"Medium"'], fill=MEDIUM_FILL))
ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"Complex"'], fill=COMPLEX_FILL))

widths = [20, 4, 34, 48, 26, 26, 12, 12, 12, 14, 48]
for i, w in enumerate(widths, start=1):
    ws.column_dimensions[get_column_letter(i)].width = w
ws.freeze_panes = f"A{first_data_row}"

LC_FIRST = first_data_row
LC_LAST = last_data_row

# =====================================================================
# SHEET 4: PRICING CALCULATOR
# =====================================================================
ws = wb.create_sheet("Pricing Calculator")
ws.sheet_view.showGridLines = False
title_bar(ws, "Pricing Calculator", 6)

hdr_row = 3
header_row(ws, hdr_row, ["Phase", "Component", "Complexity", "Effort Expected (days)",
                         "Blended Day Rate", "Estimated Cost"])

row = hdr_row + 1
pc_first = row
for i, src_row in enumerate(range(LC_FIRST, LC_LAST + 1)):
    ws.cell(row=row, column=1, value=f"='Lifecycle Components'!A{src_row}").font = BODY_FONT
    ws.cell(row=row, column=2, value=f"='Lifecycle Components'!C{src_row}").font = BODY_FONT
    ws.cell(row=row, column=3, value=f"='Lifecycle Components'!G{src_row}").font = BODY_FONT
    ecell = ws.cell(row=row, column=4, value=f"='Lifecycle Components'!J{src_row}")
    ecell.number_format = "#,##0.0"
    ecell.font = BODY_FONT
    rcell = ws.cell(row=row, column=5, value=f"={ASSUMPTIONS_BLENDED_CELL}")
    rcell.number_format = "#,##0"
    rcell.font = BODY_FONT
    costcell = ws.cell(row=row, column=6, value=f"=D{row}*E{row}")
    costcell.number_format = "#,##0"
    costcell.font = BODY_FONT
    style_body_row(ws, row, 6)
    row += 1
pc_last = row - 1

row += 1
ws.cell(row=row, column=3, value="Subtotal").font = BOLD_FONT
sub_effort_cell = f"D{row}"
sub_cost_cell = f"F{row}"
e = ws.cell(row=row, column=4, value=f"=SUM(D{pc_first}:D{pc_last})")
e.font = BOLD_FONT
e.number_format = "#,##0.0"
f = ws.cell(row=row, column=6, value=f"=SUM(F{pc_first}:F{pc_last})")
f.font = BOLD_FONT
f.number_format = "#,##0"
subtotal_row = row

row += 1
ws.cell(row=row, column=3, value="Contingency").font = BOLD_FONT
cont = ws.cell(row=row, column=6, value=f"={sub_cost_cell}*{ASSUMPTIONS_CONTINGENCY_CELL}")
cont.font = BOLD_FONT
cont.number_format = "#,##0"
contingency_cost_row = row

row += 1
ws.cell(row=row, column=3, value="TOTAL FIXED PRICE ESTIMATE").font = Font(name=FONT_NAME, size=12, bold=True)
total = ws.cell(row=row, column=6, value=f"=F{subtotal_row}+F{contingency_cost_row}")
total.font = Font(name=FONT_NAME, size=12, bold=True)
total.number_format = "#,##0"
total.fill = PatternFill("solid", fgColor="FFE699")
total_row = row

widths = [20, 40, 12, 16, 14, 16]
for i, w in enumerate(widths, start=1):
    ws.column_dimensions[get_column_letter(i)].width = w

PC_FIRST, PC_LAST = pc_first, pc_last
TOTAL_CELL = f"'Pricing Calculator'!F{total_row}"
SUBTOTAL_EFFORT_CELL = f"'Pricing Calculator'!D{subtotal_row}"

# =====================================================================
# SHEET 5: SUMMARY & CHARTS
# =====================================================================
ws = wb.create_sheet("Summary & Charts")
ws.sheet_view.showGridLines = False
title_bar(ws, "Summary & Charts", 4)

r = 3
ws.cell(row=r, column=1, value="Effort & Cost by Phase").font = BOLD_FONT
r += 1
header_row(ws, r, ["Phase", "Effort (days)", "Cost"])
phase_hdr = r
r += 1
phases = sorted(set(p for p, *_ in components), key=lambda x: x)
phase_start = r
for phase in phases:
    ws.cell(row=r, column=1, value=phase).font = BODY_FONT
    ecell = ws.cell(row=r, column=2, value=f"=SUMIF('Pricing Calculator'!$A${pc_first}:$A${pc_last},A{r},'Pricing Calculator'!$D${pc_first}:$D${pc_last})")
    ecell.number_format = "#,##0.0"
    ecell.font = BODY_FONT
    ccell = ws.cell(row=r, column=3, value=f"=SUMIF('Pricing Calculator'!$A${pc_first}:$A${pc_last},A{r},'Pricing Calculator'!$F${pc_first}:$F${pc_last})")
    ccell.number_format = "#,##0"
    ccell.font = BODY_FONT
    style_body_row(ws, r, 3)
    r += 1
phase_end = r - 1

r += 1
ws.cell(row=r, column=1, value="Effort & Cost by Complexity").font = BOLD_FONT
r += 1
header_row(ws, r, ["Complexity", "Count", "Effort (days)", "Cost"])
r += 1
complexity_start = r
for comp_level in ["Simple", "Medium", "Complex"]:
    ws.cell(row=r, column=1, value=comp_level).font = BODY_FONT
    cnt = ws.cell(row=r, column=2, value=f"=COUNTIF('Lifecycle Components'!$G${LC_FIRST}:$G${LC_LAST},A{r})")
    cnt.font = BODY_FONT
    cnt.number_format = "#,##0"
    ecell = ws.cell(row=r, column=3, value=f"=SUMIF('Pricing Calculator'!$C${pc_first}:$C${pc_last},A{r},'Pricing Calculator'!$D${pc_first}:$D${pc_last})")
    ecell.number_format = "#,##0.0"
    ecell.font = BODY_FONT
    ccell = ws.cell(row=r, column=4, value=f"=SUMIF('Pricing Calculator'!$C${pc_first}:$C${pc_last},A{r},'Pricing Calculator'!$F${pc_first}:$F${pc_last})")
    ccell.number_format = "#,##0"
    ccell.font = BODY_FONT
    style_body_row(ws, r, 4)
    r += 1
complexity_end = r - 1

r += 1
ws.cell(row=r, column=1, value="TOTAL FIXED PRICE ESTIMATE").font = Font(name=FONT_NAME, size=14, bold=True)
tot = ws.cell(row=r, column=3, value=f"={TOTAL_CELL}")
tot.font = Font(name=FONT_NAME, size=14, bold=True)
tot.number_format = "#,##0"
tot.fill = PatternFill("solid", fgColor="FFE699")
r += 1
ws.cell(row=r, column=1, value="Total Effort (days)").font = BOLD_FONT
te = ws.cell(row=r, column=3, value=f"={SUBTOTAL_EFFORT_CELL}")
te.font = BOLD_FONT
te.number_format = "#,##0.0"

# Bar chart: Effort by Phase
bar = BarChart()
bar.type = "col"
bar.title = "Effort (days) by Phase"
bar.roundedCorners = False
bar.y_axis.title = "Days"
bar.x_axis.title = "Phase"
bar.x_axis.delete = False
bar.y_axis.delete = False
bar.legend = None
data = Reference(ws, min_col=2, min_row=phase_hdr, max_row=phase_end)
cats = Reference(ws, min_col=1, min_row=phase_start, max_row=phase_end)
bar.add_data(data, titles_from_data=True)
bar.set_categories(cats)
bar.height = 9
bar.width = 20
ws.add_chart(bar, f"F{3}")

# Pie chart: Cost by Complexity
pie = PieChart()
pie.title = "Cost by Complexity"
pie.roundedCorners = False
pie.legend.overlay = False
data2 = Reference(ws, min_col=4, min_row=complexity_start - 1, max_row=complexity_end)
cats2 = Reference(ws, min_col=1, min_row=complexity_start, max_row=complexity_end)
pie.add_data(data2, titles_from_data=True)
pie.set_categories(cats2)
pie.height = 9
pie.width = 14
ws.add_chart(pie, f"F{22}")

widths = [26, 14, 14, 14]
for i, w in enumerate(widths, start=1):
    ws.column_dimensions[get_column_letter(i)].width = w

# =====================================================================
# SHEET 6: RISK REGISTER
# =====================================================================
ws = wb.create_sheet("Risk Register")
ws.sheet_view.showGridLines = False
title_bar(ws, "Risk Register - Known Unknowns", 7)

hdr_row = 3
header_row(ws, hdr_row, ["#", "Risk", "Life-Cycle Area", "Likelihood", "Impact",
                         "Grounding / Evidence", "Mitigation"])
risks = [
(1, "Portfolio-level raw data vs event-level ELT assumption", "Ingestion (Phase 1)", "High", "High",
 "CLAUDE.md Open Question 2 remains unanswered; this PoC's synthetic ELT assumes per-event statistics already exist.",
 "Run a discovery workshop + sample-data review with Chubb actuaries before fixing Phase 1 price; may need a bespoke statistical derivation step."),
(2, "XL reinstatement math not available in Oasis LMF", "Simulation/Treaty (Phase 3-4)", "Confirmed fact", "Medium",
 "Verified this engagement: grepped the entire installed oasislmf package, zero genuine \"reinstatement\" references; back_allocation.py supports only pro-rata/no-allocation.",
 "Build reinstatement logic custom exactly as this PoC's Step 9 Snowpark UDTF already does; do not budget for Oasis to cover this."),
(3, "Parallel-run reconciliation tolerance undefined", "Orchestration/NFR (Phase 6)", "High", "High",
 "CLAUDE.md Open Question 6; no legacy G-Risk output sample available yet.",
 "Request a representative legacy output extract early; price as a discovery spike first, fixed-price the full build after."),
(4, "\"GLOB\" semantics and allocation level unconfirmed", "Enrichment/Simulation (Phase 2-3)", "Medium", "Medium",
 "CLAUDE.md Open Question 3: expansion of \"GLOB\" and whether fractions apply pre- or post-simulation is not given in client materials.",
 "Confirm with Chubb before finalizing Phase 2/3 scope."),
(5, "Loading-factor fallback hierarchy is an assumption", "Enrichment (Phase 2)", "Medium", "Low",
 "CLAUDE.md Step 3 ASSUMPTION: most-to-least-specific fallback order has not been confirmed by the client.",
 "Confirm hierarchy order with Chubb actuaries; low cost to adjust since it is config-driven."),
(6, "Windows dev-toolchain gap for Oasis LMF", "Oasis Enablement (Phase 7)", "Confirmed fact", "Low",
 "Verified this engagement: oasislmf's compute kernel has a genuine Windows socket I/O bug (select.select() on a regular file); SPCS/Kubernetes (Linux-based) sidesteps it entirely.",
 "Target SPCS or AKS for any Oasis workload; never plan Windows-hosted Oasis compute."),
(7, "SPCS availability only verified on a lab account", "Foundation/Oasis Enablement (Phase 0, 7)", "Medium", "Medium",
 "Verified this engagement on account BTEDHNA-VB49016 (Azure, Switzerland North region) - Chubb's actual production Snowflake account/region/edition is unconfirmed.",
 "Confirm SPCS is enabled (or enable-able) on Chubb's actual target account/region before committing Phase 7 pricing."),
(8, "Scale assumptions (20K events/50 treaties/100K years) are from the sales deck, not validated client data", "All simulation/treaty phases", "Medium", "High",
 "CLAUDE.md states these as the deck's stated target, not confirmed production volumes.",
 "Confirm actual production scale with Chubb before finalizing Phase 3/4 pricing - effort scales non-linearly with volume given the <30 min performance target."),
]
row = hdr_row + 1
for (num, risk, area, lik, imp, ev, mit) in risks:
    ws.cell(row=row, column=1, value=num).font = BODY_FONT
    ws.cell(row=row, column=2, value=risk).font = BOLD_FONT
    ws.cell(row=row, column=3, value=area).font = BODY_FONT
    likc = ws.cell(row=row, column=4, value=lik)
    likc.font = BODY_FONT
    likc.alignment = Alignment(horizontal="center", vertical="top", wrap_text=True)
    impc = ws.cell(row=row, column=5, value=imp)
    impc.font = BODY_FONT
    impc.alignment = Alignment(horizontal="center", vertical="top", wrap_text=True)
    ws.cell(row=row, column=6, value=ev).font = NOTE_FONT
    ws.cell(row=row, column=7, value=mit).font = BODY_FONT
    style_body_row(ws, row, 7)
    row += 1

widths = [4, 36, 24, 14, 10, 50, 46]
for i, w in enumerate(widths, start=1):
    ws.column_dimensions[get_column_letter(i)].width = w
ws.freeze_panes = f"A{hdr_row + 1}"

OUT_PATH = r"C:\Users\deepa\projects\chubb-grisk-poc\docs\estimation\Chubb_GRisk_Snowflake_Estimation_Template.xlsx"
wb.save(OUT_PATH)
print("saved", OUT_PATH)
