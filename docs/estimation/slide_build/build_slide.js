const pptxgen = require("pptxgenjs");

const NAVY = "1E2761";
const SLATE = "475569";
const GREEN = "2E7D32";
const AMBER = "E8A33D";
const ICE = "CADCFC";
const WHITE = "FFFFFF";
const GRAY_TEXT = "5B6472";

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.33 x 7.5
const slide = pres.addSlide();
slide.background = { color: WHITE };

// ---- Title ----
slide.addText("Chubb G-Risk → Snowflake: Data Flow & Where Oasis LMF Fits", {
  x: 0.5, y: 0.28, w: 12.33, h: 0.55,
  fontFace: "Cambria", fontSize: 30, bold: true, color: NAVY, align: "left", isTextBox: true, margin: 0,
});
slide.addText(
  "How data flows end-to-end — each stage colour-coded by what Oasis LMF can and can’t take on",
  { x: 0.5, y: 0.86, w: 12.33, h: 0.3, fontFace: "Calibri", fontSize: 14, italic: true, color: GRAY_TEXT, align: "left", isTextBox: true, margin: 0 }
);
slide.addText(
  "Every stage also writes run-id, lineage & control totals to an audit trail (omitted below for clarity)",
  { x: 0.5, y: 1.14, w: 12.33, h: 0.25, fontFace: "Calibri", fontSize: 10, color: GRAY_TEXT, align: "left", isTextBox: true, margin: 0 }
);

// ---- Pipeline boxes ----
const boxY = 1.55, boxH = 1.3, boxW = 1.59, gap = 0.2, startX = 0.5;
const stages = [
  { label: "Raw Exposure /\nEvents", status: "input" },
  { label: "Landing &\nStaging (ELT)", status: "custom" },
  { label: "Loading Factors\n+ FX Normalise", status: "custom" },
  { label: "Simulation\n(ELT → PLT)", status: "fit" },
  { label: "Post-Sim Adjust +\nGLOB Allocation", status: "custom" },
  { label: "Treaty\n(QS / XL / AGG)", status: "partial" },
  { label: "Production &\nReporting", status: "custom" },
];
const styleFor = {
  input: { fill: ICE, text: NAVY, badge: null },
  custom: { fill: SLATE, text: WHITE, badge: { symbol: "✕", color: SLATE } },
  fit: { fill: GREEN, text: WHITE, badge: { symbol: "✓", color: GREEN } },
  partial: { fill: AMBER, text: NAVY, badge: { symbol: "~", color: AMBER } },
};

stages.forEach((stage, i) => {
  const x = startX + i * (boxW + gap);
  const sty = styleFor[stage.status];

  slide.addShape(pres.ShapeType.roundRect, {
    x, y: boxY, w: boxW, h: boxH, rectRadius: 0.07,
    fill: { color: sty.fill }, line: { type: "none" },
    shadow: { type: "outer", color: "888888", opacity: 0.3, blur: 4, offset: 2, angle: 90 },
  });
  slide.addText(stage.label, {
    x: x + 0.06, y: boxY + 0.1, w: boxW - 0.12, h: boxH - 0.2,
    fontFace: "Calibri", fontSize: 12, bold: true, color: sty.text,
    align: "center", valign: "middle", isTextBox: true, margin: 0,
  });

  if (sty.badge) {
    const bx = x + boxW - 0.22, by = boxY - 0.14, bd = 0.34;
    slide.addShape(pres.ShapeType.ellipse, {
      x: bx, y: by, w: bd, h: bd,
      fill: { color: WHITE }, line: { color: sty.badge.color, width: 1.5 },
    });
    slide.addText(sty.badge.symbol, {
      x: bx, y: by, w: bd, h: bd, fontFace: "Calibri", fontSize: 13, bold: true,
      color: sty.badge.color, align: "center", valign: "middle", isTextBox: true, margin: 0,
    });
  }

  if (i < stages.length - 1) {
    const gapStart = x + boxW;
    slide.addShape(pres.ShapeType.rightArrow, {
      x: gapStart + 0.01, y: boxY + boxH / 2 - 0.15, w: 0.18, h: 0.3,
      fill: { color: NAVY }, line: { type: "none" },
    });
  }
});

// ---- Legend ----
const legendY = 3.05;
const legendItems = [
  { color: ICE, label: "Input data", textColor: NAVY },
  { color: GREEN, label: "Oasis LMF fits*" },
  { color: AMBER, label: "Partial fit" },
  { color: SLATE, label: "Fully custom" },
];
let lx = 0.5;
legendItems.forEach((item) => {
  slide.addShape(pres.ShapeType.roundRect, {
    x: lx, y: legendY, w: 0.22, h: 0.22, rectRadius: 0.04,
    fill: { color: item.color }, line: { type: "none" },
  });
  slide.addText(item.label, {
    x: lx + 0.3, y: legendY - 0.04, w: 2.6, h: 0.3,
    fontFace: "Calibri", fontSize: 11, bold: true, color: GRAY_TEXT,
    align: "left", valign: "middle", isTextBox: true, margin: 0,
  });
  lx += 3.1;
});

// ---- Callout cards ----
const cardY = 3.6, cardH = 1.95, cardW = 5.9, cardGap = 0.3;
slide.addShape(pres.ShapeType.roundRect, {
  x: 0.5, y: cardY, w: cardW, h: cardH, rectRadius: 0.06,
  fill: { color: "EAF4EC" }, line: { color: GREEN, width: 1.25 },
});
slide.addText(
  [
    { text: "Precondition — Simulation needs a hazard model\n", options: { bold: true, color: GREEN, fontSize: 14, breakLine: true } },
    {
      text: "Oasis’s getmodel/gulmc require hazard + vulnerability data (footprint + damage curves) keyed by areaperil — not just exposure. That must be licensed (e.g. RMS, Verisk, CoreLogic) or built; raw exposure data alone doesn’t unlock this stage.",
      options: { color: "1F2A1F", fontSize: 13 },
    },
  ],
  { x: 0.75, y: cardY + 0.2, w: cardW - 0.5, h: cardH - 0.4, fontFace: "Calibri", align: "left", valign: "top", isTextBox: true, margin: 0 }
);

const card2X = 0.5 + cardW + cardGap;
slide.addShape(pres.ShapeType.roundRect, {
  x: card2X, y: cardY, w: cardW, h: cardH, rectRadius: 0.06,
  fill: { color: "FBF1DF" }, line: { color: AMBER, width: 1.25 },
});
slide.addText(
  [
    { text: "Confirmed gap — Reinstatement XL\n", options: { bold: true, color: "9A6B1A", fontSize: 14, breakLine: true } },
    {
      text: "Verified by a full source-code search: zero reinstatement logic exists anywhere in oasislmf. QS and plain XL/AGG are covered by its fm module; reinstatement must be built from scratch regardless of which engine is used.",
      options: { color: "3A2E12", fontSize: 13 },
    },
  ],
  { x: card2X + 0.25, y: cardY + 0.2, w: cardW - 0.5, h: cardH - 0.4, fontFace: "Calibri", align: "left", valign: "top", isTextBox: true, margin: 0 }
);

// ---- Bottom line ----
const bottomY = 5.75;
slide.addShape(pres.ShapeType.roundRect, {
  x: 0.75, y: bottomY, w: 11.83, h: 0.65, rectRadius: 0.08,
  fill: { color: ICE }, line: { type: "none" },
});
slide.addText(
  "Net effect: Oasis LMF can fully take on 1 of 7 stages and partially help a second — the remaining stages stay fully custom regardless of exposure data.",
  {
    x: 0.95, y: bottomY, w: 11.43, h: 0.65, fontFace: "Calibri", fontSize: 15, bold: true, color: NAVY,
    align: "center", valign: "middle", isTextBox: true, margin: 0,
  }
);

// ---- Footer ----
slide.addText(
  "Grounded in this session’s live source inspection & execution of oasislmf 2.5.10 (local Docker + Snowflake SPCS) — not documentation alone.",
  { x: 0.5, y: 6.6, w: 12.33, h: 0.3, fontFace: "Calibri", fontSize: 9.5, italic: true, color: GRAY_TEXT, align: "left", isTextBox: true, margin: 0 }
);

// =====================================================================
// Slide 2: PLT -> Post-Sim Adjusted -> GLOB-Allocated -> Treaty
// =====================================================================
const slide2 = pres.addSlide();
slide2.background = { color: WHITE };

slide2.addText("From Simulated Loss to Treaty Recovery", {
  x: 0.5, y: 0.28, w: 12.33, h: 0.55,
  fontFace: "Cambria", fontSize: 30, bold: true, color: NAVY, align: "left", isTextBox: true, margin: 0,
});
slide2.addText(
  "Why treaty math runs on the adjusted, BU-attributed view of loss — not the raw simulation output",
  { x: 0.5, y: 0.86, w: 12.33, h: 0.3, fontFace: "Calibri", fontSize: 14, italic: true, color: GRAY_TEXT, align: "left", isTextBox: true, margin: 0 }
);

const DARK_AMBER = "9A6B1A";
const cards2 = [
  {
    n: "1", tint: "E7EAEE", badge: SLATE,
    title: "Raw PLT — the simulation’s direct output",
    body: "What might happen, statistically — no business judgment applied yet. Carries event_seq, the order occurrences happened within each simulated year.",
  },
  {
    n: "2", tint: "FBF1DF", badge: DARK_AMBER,
    title: "Post-Sim Adjusted — known model corrections applied",
    body: "Actuaries apply correction multipliers for known model bias or an alternative view of risk. The original PLT is never touched — every adjustment is logged (reason, approver, timestamp) for audit.",
  },
  {
    n: "3", tint: "E8EEFB", badge: NAVY,
    title: "GLOB-Allocated — split to the Business Unit that holds the exposure",
    body: "Treaties, capital and P&L are managed per BU (Property / Casualty / Marine), so each adjusted loss is re-attributed. A control total check ensures the split always reconciles back to the adjusted total.",
  },
  {
    n: "4", tint: "EAF4EC", badge: GREEN,
    title: "Treaty Application — ceded vs. retained, per treaty, per year",
    body: "Runs on the adjusted, BU-attributed loss, in its original event_seq order — critical for reinstatement and aggregate treaties — to compute how much the reinsurer pays vs. what Chubb retains.",
  },
];

const rowY0 = 1.45, rowH = 0.85, rowX = 0.5, rowW = 12.33, arrowH = 0.18, stepY = rowH + 0.25;
cards2.forEach((c, i) => {
  const y = rowY0 + i * stepY;
  slide2.addShape(pres.ShapeType.roundRect, {
    x: rowX, y, w: rowW, h: rowH, rectRadius: 0.06,
    fill: { color: c.tint }, line: { type: "none" },
  });
  const bd = 0.5;
  slide2.addShape(pres.ShapeType.ellipse, {
    x: rowX + 0.2, y: y + (rowH - bd) / 2, w: bd, h: bd,
    fill: { color: c.badge }, line: { type: "none" },
  });
  slide2.addText(c.n, {
    x: rowX + 0.2, y: y + (rowH - bd) / 2, w: bd, h: bd,
    fontFace: "Calibri", fontSize: 18, bold: true, color: WHITE,
    align: "center", valign: "middle", isTextBox: true, margin: 0,
  });
  slide2.addText(
    [
      { text: c.title + "\n", options: { bold: true, fontSize: 14, color: NAVY, breakLine: true } },
      { text: c.body, options: { fontSize: 11, color: "33414D" } },
    ],
    { x: rowX + 0.95, y: y + 0.07, w: rowW - 1.3, h: rowH - 0.14, fontFace: "Calibri", align: "left", valign: "top", isTextBox: true, margin: 0 }
  );

  if (i < cards2.length - 1) {
    slide2.addShape(pres.ShapeType.downArrow, {
      x: rowX + 0.45 - 0.09, y: y + rowH + 0.03, w: 0.18, h: arrowH,
      fill: { color: NAVY }, line: { type: "none" },
    });
  }
});

const calloutY = rowY0 + cards2.length * stepY - 0.1;
slide2.addShape(pres.ShapeType.roundRect, {
  x: 0.5, y: calloutY, w: 12.33, h: 0.85, rectRadius: 0.07,
  fill: { color: ICE }, line: { type: "none" },
});
slide2.addText(
  [
    {
      text: "Why order matters: ",
      options: { bold: true, color: NAVY, fontSize: 12.5 },
    },
    {
      text: "event_seq & year_id must survive every step unchanged — XL-with-reinstatement and AGG treaties depend on what happened earlier in the same simulated year.\n",
      options: { color: NAVY, fontSize: 12.5, breakLine: true },
    },
    {
      text: "Open question: ",
      options: { bold: true, italic: true, color: "3B4B6B", fontSize: 11.5 },
    },
    {
      text: "whether GLOB allocation applies pre- or post-simulation is still unconfirmed with Chubb — this prototype assumes post-simulation, as shown above.",
      options: { italic: true, color: "3B4B6B", fontSize: 11.5 },
    },
  ],
  { x: 0.75, y: calloutY + 0.08, w: 11.83, h: 0.7, fontFace: "Calibri", align: "left", valign: "top", isTextBox: true, margin: 0 }
);

slide2.addText(
  "Tables: SIMULATION.PLT → SIMULATION.PLT_ADJUSTED → SIMULATION.PLT_BU_SPLIT → PRODUCTION.RECOVERIES, with every step logged to AUDIT.",
  { x: 0.5, y: calloutY + 0.95, w: 12.33, h: 0.3, fontFace: "Calibri", fontSize: 9.5, italic: true, color: GRAY_TEXT, align: "left", isTextBox: true, margin: 0 }
);

// =====================================================================
// Slide 3: UI wireframe - Simulation Run Wizard
// =====================================================================
const slide3 = pres.addSlide();
slide3.background = { color: WHITE };
const WF_BORDER = "C9CED6", WF_LIGHT = "F4F5F7", WF_TOPBAR = "F7F8FA";

slide3.addText("UI Wireframe — Simulation Run Wizard", {
  x: 0.5, y: 0.28, w: 12.33, h: 0.55, fontFace: "Cambria", fontSize: 30, bold: true, color: NAVY, align: "left", isTextBox: true, margin: 0,
});
slide3.addText(
  "One guided, self-service wizard drives the whole chain — upload to reporting. Shown here: Step 3 of 8",
  { x: 0.5, y: 0.86, w: 12.33, h: 0.3, fontFace: "Calibri", fontSize: 14, italic: true, color: GRAY_TEXT, align: "left", isTextBox: true, margin: 0 }
);

// App frame
const frX = 0.5, frY = 1.25, frW = 12.33, frH = 5.65;
slide3.addShape(pres.ShapeType.roundRect, { x: frX, y: frY, w: frW, h: frH, rectRadius: 0.04, fill: { color: WHITE }, line: { color: WF_BORDER, width: 1 } });
// top bar
slide3.addShape(pres.ShapeType.rect, { x: frX, y: frY, w: frW, h: 0.35, fill: { color: WF_TOPBAR }, line: { type: "none" } });
["E74C3C", "E8A33D", "2ECC71"].forEach((c, i) => {
  slide3.addShape(pres.ShapeType.ellipse, { x: frX + 0.15 + i * 0.2, y: frY + 0.115, w: 0.12, h: 0.12, fill: { color: c }, line: { type: "none" } });
});
slide3.addText("GRisk Simulation Console", { x: frX + 0.85, y: frY + 0.06, w: 4, h: 0.24, fontFace: "Calibri", fontSize: 10, bold: true, color: GRAY_TEXT, align: "left", valign: "middle", isTextBox: true, margin: 0 });

// Sidebar
const sbX = frX, sbY = frY + 0.35, sbW = 2.9, sbH = frH - 0.35;
slide3.addShape(pres.ShapeType.rect, { x: sbX, y: sbY, w: sbW, h: sbH, fill: { color: WF_LIGHT }, line: { type: "none" } });
slide3.addShape(pres.ShapeType.rect, { x: sbX + sbW, y: sbY, w: 0.015, h: sbH, fill: { color: WF_BORDER }, line: { type: "none" } });

const steps = [
  { n: "1", label: "Upload & Run Info", state: "done" },
  { n: "2", label: "Loading Factors", state: "done" },
  { n: "3", label: "Simulation", state: "active" },
  { n: "4", label: "Post-Sim Adjustment", state: "upcoming" },
  { n: "5", label: "GLOB Allocation", state: "upcoming" },
  { n: "6", label: "Treaty Selection", state: "upcoming" },
  { n: "7", label: "Reporting Outputs", state: "upcoming" },
  { n: "8", label: "Review & Run", state: "upcoming" },
];
const rowH3 = 0.6, rowStart = sbY + 0.15;
steps.forEach((s, i) => {
  const y = rowStart + i * rowH3;
  if (s.state === "active") {
    slide3.addShape(pres.ShapeType.rect, { x: sbX, y, w: sbW, h: rowH3, fill: { color: ICE }, line: { type: "none" } });
  }
  const iconColor = s.state === "done" ? GREEN : s.state === "active" ? NAVY : "A6AEB8";
  const icon = s.state === "done" ? "✓" : s.state === "active" ? "●" : "○";
  slide3.addText(icon, { x: sbX + 0.2, y, w: 0.35, h: rowH3, fontFace: "Calibri", fontSize: 13, bold: true, color: iconColor, align: "center", valign: "middle", isTextBox: true, margin: 0 });
  slide3.addText(`${s.n}  ${s.label}`, {
    x: sbX + 0.55, y, w: sbW - 0.65, h: rowH3, fontFace: "Calibri", fontSize: 11.5,
    bold: s.state === "active", color: s.state === "upcoming" ? "9AA3AD" : NAVY,
    align: "left", valign: "middle", isTextBox: true, margin: 0,
  });
});

// Main content
const mcX = sbX + sbW + 0.3, mcY = sbY + 0.2, mcW = frX + frW - mcX - 0.3;
slide3.addText("Step 3 of 8 — Simulation Settings", { x: mcX, y: mcY, w: mcW, h: 0.35, fontFace: "Calibri", fontSize: 16, bold: true, color: NAVY, align: "left", isTextBox: true, margin: 0 });
slide3.addShape(pres.ShapeType.roundRect, { x: mcX, y: mcY + 0.4, w: mcW, h: 0.1, rectRadius: 0.05, fill: { color: "E1E4E8" }, line: { type: "none" } });
slide3.addShape(pres.ShapeType.roundRect, { x: mcX, y: mcY + 0.4, w: mcW * 0.375, h: 0.1, rectRadius: 0.05, fill: { color: NAVY }, line: { type: "none" } });

// Field 1: number of years
const f1Y = mcY + 0.65;
slide3.addText("Number of simulated years", { x: mcX, y: f1Y, w: 4, h: 0.26, fontFace: "Calibri", fontSize: 12, bold: true, color: NAVY, align: "left", isTextBox: true, margin: 0 });
slide3.addShape(pres.ShapeType.roundRect, { x: mcX, y: f1Y + 0.3, w: 3.2, h: 0.38, rectRadius: 0.04, fill: { color: WHITE }, line: { color: WF_BORDER, width: 1 } });
slide3.addText("e.g. 10,000", { x: mcX + 0.12, y: f1Y + 0.3, w: 3.0, h: 0.38, fontFace: "Calibri", fontSize: 11, italic: true, color: "9AA3AD", align: "left", valign: "middle", isTextBox: true, margin: 0 });
slide3.addShape(pres.ShapeType.roundRect, { x: mcX + 3.45, y: f1Y + 0.3, w: 2.5, h: 0.38, rectRadius: 0.04, fill: { color: ICE }, line: { color: NAVY, width: 0.75, dashType: "dash" } });
slide3.addText("Est. runtime: ~12 min", { x: mcX + 3.45, y: f1Y + 0.3, w: 2.5, h: 0.38, fontFace: "Calibri", fontSize: 9.5, bold: true, color: NAVY, align: "center", valign: "middle", isTextBox: true, margin: 0 });
slide3.addText("More years = smoother tail estimates (OEP/AEP, TVaR), but longer runtime.", { x: mcX, y: f1Y + 0.72, w: 6.5, h: 0.28, fontFace: "Calibri", fontSize: 10, italic: true, color: GRAY_TEXT, align: "left", isTextBox: true, margin: 0 });

// Field 2: random seed
const f2Y = f1Y + 1.15;
slide3.addText("Random seed", { x: mcX, y: f2Y, w: 4, h: 0.26, fontFace: "Calibri", fontSize: 12, bold: true, color: NAVY, align: "left", isTextBox: true, margin: 0 });
slide3.addShape(pres.ShapeType.roundRect, { x: mcX, y: f2Y + 0.3, w: 2.0, h: 0.36, rectRadius: 0.18, fill: { color: ICE }, line: { color: NAVY, width: 1 } });
slide3.addText("● Auto-generate", { x: mcX, y: f2Y + 0.3, w: 2.0, h: 0.36, fontFace: "Calibri", fontSize: 10.5, bold: true, color: NAVY, align: "center", valign: "middle", isTextBox: true, margin: 0 });
slide3.addShape(pres.ShapeType.roundRect, { x: mcX + 2.15, y: f2Y + 0.3, w: 2.0, h: 0.36, rectRadius: 0.18, fill: { color: WHITE }, line: { color: WF_BORDER, width: 1 } });
slide3.addText("○ Specify seed", { x: mcX + 2.15, y: f2Y + 0.3, w: 2.0, h: 0.36, fontFace: "Calibri", fontSize: 10.5, color: "6B7480", align: "center", valign: "middle", isTextBox: true, margin: 0 });
slide3.addShape(pres.ShapeType.roundRect, { x: mcX + 4.3, y: f2Y + 0.3, w: 1.8, h: 0.36, rectRadius: 0.04, fill: { color: "F2F3F5" }, line: { color: WF_BORDER, width: 0.75, dashType: "dash" } });
slide3.addText("disabled", { x: mcX + 4.3, y: f2Y + 0.3, w: 1.8, h: 0.36, fontFace: "Calibri", fontSize: 9.5, italic: true, color: "AEB5BD", align: "center", valign: "middle", isTextBox: true, margin: 0 });

// Advanced collapsed
const advY = f2Y + 0.85;
slide3.addShape(pres.ShapeType.roundRect, { x: mcX, y: advY, w: mcW, h: 0.45, rectRadius: 0.04, fill: { color: WHITE }, line: { color: WF_BORDER, width: 1, dashType: "dash" } });
slide3.addText("▸ Advanced (optional): severity distribution — Gamma / Beta", { x: mcX + 0.2, y: advY, w: mcW - 0.4, h: 0.45, fontFace: "Calibri", fontSize: 10.5, italic: true, color: "6B7480", align: "left", valign: "middle", isTextBox: true, margin: 0 });

// Nav buttons
const navY = frY + frH - 0.55;
slide3.addShape(pres.ShapeType.roundRect, { x: mcX, y: navY, w: 1.3, h: 0.4, rectRadius: 0.06, fill: { color: WHITE }, line: { color: NAVY, width: 1 } });
slide3.addText("< Back", { x: mcX, y: navY, w: 1.3, h: 0.4, fontFace: "Calibri", fontSize: 11, bold: true, color: NAVY, align: "center", valign: "middle", isTextBox: true, margin: 0 });
const nextW = 3.2, nextX = mcX + mcW - nextW;
slide3.addShape(pres.ShapeType.roundRect, { x: nextX, y: navY, w: nextW, h: 0.4, rectRadius: 0.06, fill: { color: NAVY }, line: { type: "none" } });
slide3.addText("Next: Post-Sim Adjustment >", { x: nextX, y: navY, w: nextW, h: 0.4, fontFace: "Calibri", fontSize: 11, bold: true, color: WHITE, align: "center", valign: "middle", isTextBox: true, margin: 0 });

slide3.addText(
  "Wireframe shown for Step 3 (Simulation) — the same sidebar + guided-form + collapsed-advanced pattern repeats for all 8 steps. Full parameter list & rationale: next slide.",
  { x: 0.5, y: frY + frH + 0.08, w: 12.33, h: 0.3, fontFace: "Calibri", fontSize: 10, italic: true, color: GRAY_TEXT, align: "left", isTextBox: true, margin: 0 }
);

// =====================================================================
// Slide 4: Input parameters by step - reference table
// =====================================================================
const slide4 = pres.addSlide();
slide4.background = { color: WHITE };

slide4.addText("Input Parameters by Step — Reference", {
  x: 0.5, y: 0.28, w: 12.33, h: 0.55, fontFace: "Cambria", fontSize: 30, bold: true, color: NAVY, align: "left", isTextBox: true, margin: 0,
});
slide4.addText(
  "What each wizard step collects, why it's needed, and what's still an open question",
  { x: 0.5, y: 0.86, w: 12.33, h: 0.3, fontFace: "Calibri", fontSize: 14, italic: true, color: GRAY_TEXT, align: "left", isTextBox: true, margin: 0 }
);

const headerOpts = { bold: true, color: WHITE, fill: { color: NAVY }, fontSize: 11, valign: "middle", align: "left" };
const rowDefs = [
  ["1. Upload & Run Info", "Exposure file, run name, as-of date, treaty currency", "MANDATORY",
    "Run identity matters because every downstream table (AUDIT, PLT_ADJUSTED, RECOVERIES) is keyed by run_id."],
  ["2. Loading Factors", "Loading-factor table (select existing)", "MANDATORY",
    "The 4-level BU×Region×Peril fallback is system config, not something a business user sets per run."],
  ["3. Simulation", "# simulated years, seed (auto/manual), [adv] severity distribution", "MANDATORY",
    "# of years is the real business lever — trades runtime against tail-estimate precision (OEP/AEP, TVaR)."],
  ["4. Post-Sim Adjustment", "Apply adjustment? multiplier, reason_code, approver", "OPTIONAL",
    "Governance fields, not just numbers — every change is logged to AUDIT with who approved it and why."],
  ["5. GLOB Allocation", "GLOB fraction table (select existing; validated to sum to 1.00)", "MANDATORY",
    "Open question: GLOB's exact semantics (what it stands for, what level it applies at) are still unconfirmed with Chubb."],
  ["6. Treaty Selection", "Treaty program / underwriting year (select existing)", "MANDATORY",
    "Treaties change far less often than exposure — selected from a maintained list, not uploaded per run."],
  ["7. Reporting Outputs", "Outputs to generate; return periods / confidence levels", "MANDATORY",
    "Choosing tail points (e.g. 1-in-100, 1-in-250) is a business decision — shouldn't be a buried default."],
  ["8. Review & Run (optional parallel-check)", "Legacy G-Risk file, reconciliation tolerance", "OPTIONAL",
    "Open question: reconciliation tolerance & sign-off criteria for the parallel run are not yet confirmed (CLAUDE.md Q6)."],
];

const tableRows = [
  [
    { text: "Step", options: headerOpts },
    { text: "Key Inputs", options: headerOpts },
    { text: "Status", options: headerOpts },
    { text: "Why / Open Question", options: headerOpts },
  ],
];
rowDefs.forEach((r, i) => {
  const fill = i % 2 === 0 ? WHITE : "F7F8FA";
  const statusColor = r[2] === "MANDATORY" ? NAVY : DARK_AMBER;
  tableRows.push([
    { text: r[0], options: { fill: { color: fill }, color: NAVY, bold: true, fontSize: 10.5, valign: "middle" } },
    { text: r[1], options: { fill: { color: fill }, color: "33414D", fontSize: 10, valign: "middle" } },
    { text: r[2], options: { fill: { color: fill }, color: statusColor, bold: true, fontSize: 10, valign: "middle", align: "center" } },
    { text: r[3], options: { fill: { color: fill }, color: "33414D", fontSize: 10, valign: "middle" } },
  ]);
});

slide4.addTable(tableRows, {
  x: 0.5, y: 1.35, w: 12.33, colW: [1.7, 3.1, 1.1, 6.43],
  fontFace: "Calibri", border: { type: "solid", color: "E1E4E8", pt: 0.75 },
  autoPage: false,
});

slide4.addText(
  "Tables not shown step-by-step as separate wireframes for brevity — same guided-wizard pattern from the previous slide applies throughout.",
  { x: 0.5, y: 7.05, w: 12.33, h: 0.3, fontFace: "Calibri", fontSize: 9.5, italic: true, color: GRAY_TEXT, align: "left", isTextBox: true, margin: 0 }
);

// =====================================================================
// Slide 5: Architecture - Wizard UI, Orchestration & Compute
// =====================================================================
const slide5 = pres.addSlide();
slide5.background = { color: WHITE };

slide5.addText("Architecture — Wizard UI, Orchestration & Compute", {
  x: 0.5, y: 0.28, w: 12.33, h: 0.55, fontFace: "Cambria", fontSize: 30, bold: true, color: NAVY, align: "left", isTextBox: true, margin: 0,
});
slide5.addText(
  "How the UI, Airflow orchestration, and Snowflake-native compute layers fit together",
  { x: 0.5, y: 0.86, w: 12.33, h: 0.3, fontFace: "Calibri", fontSize: 14, italic: true, color: GRAY_TEXT, align: "left", isTextBox: true, margin: 0 }
);

const colX = 0.6, colW = 8.2;
const boxCX = colX + colW / 2;

// Box 1: Business user
slide5.addShape(pres.ShapeType.roundRect, { x: colX + 1.1, y: 1.3, w: 6.0, h: 0.5, rectRadius: 0.06, fill: { color: ICE }, line: { type: "none" } });
slide5.addText("Business User (Browser)", { x: colX + 1.1, y: 1.3, w: 6.0, h: 0.5, fontFace: "Calibri", fontSize: 13, bold: true, color: NAVY, align: "center", valign: "middle", isTextBox: true, margin: 0 });

slide5.addShape(pres.ShapeType.downArrow, { x: boxCX - 0.12, y: 1.83, w: 0.24, h: 0.17, fill: { color: NAVY }, line: { type: "none" } });

// Box 2: Streamlit in Snowflake
slide5.addShape(pres.ShapeType.roundRect, { x: colX + 1.1, y: 2.03, w: 6.0, h: 1.1, rectRadius: 0.06, fill: { color: NAVY }, line: { type: "none" } });
slide5.addText(
  [
    { text: "Streamlit in Snowflake — Simulation Wizard UI\n", options: { bold: true, fontSize: 13, breakLine: true } },
    { text: "Snowpark session, auto-authenticated · runs on small UI_WH warehouse\n", options: { fontSize: 9.5, breakLine: true } },
    { text: "Triggers runs; polls AUDIT + reads REPORTING views for results", options: { fontSize: 9.5 } },
  ],
  { x: colX + 1.3, y: 2.08, w: 5.6, h: 1.0, fontFace: "Calibri", color: WHITE, align: "center", valign: "middle", isTextBox: true, margin: 0 }
);

slide5.addShape(pres.ShapeType.downArrow, { x: boxCX - 0.12, y: 3.18, w: 0.24, h: 0.17, fill: { color: NAVY }, line: { type: "none" } });
slide5.addText("① trigger run — params + run_id → Snowpark proc / Airflow API call", { x: colX + 1.1, y: 3.36, w: 6.0, h: 0.2, fontFace: "Calibri", fontSize: 9, italic: true, color: GRAY_TEXT, align: "center", isTextBox: true, margin: 0 });

// Box 3: Orchestration
slide5.addShape(pres.ShapeType.roundRect, { x: colX + 1.1, y: 3.6, w: 6.0, h: 0.58, rectRadius: 0.06, fill: { color: SLATE }, line: { type: "none" } });
slide5.addText(
  [
    { text: "Orchestration — Astronomer (Airflow DAG)\n", options: { bold: true, fontSize: 12.5, breakLine: true } },
    { text: "Fail-fast on control-total / GLOB-sum checks", options: { fontSize: 9.5 } },
  ],
  { x: colX + 1.3, y: 3.6, w: 5.6, h: 0.58, fontFace: "Calibri", color: WHITE, align: "center", valign: "middle", isTextBox: true, margin: 0 }
);

slide5.addShape(pres.ShapeType.downArrow, { x: boxCX - 0.12, y: 4.23, w: 0.24, h: 0.17, fill: { color: NAVY }, line: { type: "none" } });
slide5.addText("② executes pipeline steps as Snowpark stored procs / tasks", { x: colX + 1.1, y: 4.41, w: 6.0, h: 0.2, fontFace: "Calibri", fontSize: 9, italic: true, color: GRAY_TEXT, align: "center", isTextBox: true, margin: 0 });
slide5.addText("③ runs on a separate, larger compute warehouse (SIM_WH) — or SPCS for containerized engines", { x: colX, y: 4.61, w: colW, h: 0.2, fontFace: "Calibri", fontSize: 9, italic: true, color: GRAY_TEXT, align: "center", isTextBox: true, margin: 0 });

// Zone row (schemas)
const zones = ["LANDING", "STAGING", "SIMULATION", "PRODUCTION", "REPORTING"];
const zoneGap = 0.15, zoneW = (colW - zoneGap * (zones.length - 1)) / zones.length, zoneY = 4.86, zoneH = 0.55;
zones.forEach((z, i) => {
  const x = colX + i * (zoneW + zoneGap);
  slide5.addShape(pres.ShapeType.roundRect, { x, y: zoneY, w: zoneW, h: zoneH, rectRadius: 0.05, fill: { color: ICE }, line: { color: NAVY, width: 0.75 } });
  slide5.addText(z, { x, y: zoneY, w: zoneW, h: zoneH, fontFace: "Calibri", fontSize: 10.5, bold: true, color: NAVY, align: "center", valign: "middle", isTextBox: true, margin: 0 });
  if (i < zones.length - 1) {
    slide5.addShape(pres.ShapeType.rightArrow, { x: x + zoneW + 0.01, y: zoneY + zoneH / 2 - 0.06, w: zoneGap - 0.02, h: 0.12, fill: { color: NAVY }, line: { type: "none" } });
  }
});

// Audit band
slide5.addShape(pres.ShapeType.roundRect, { x: colX, y: zoneY + zoneH + 0.1, w: colW, h: 0.32, rectRadius: 0.04, fill: { color: "F2F3F5" }, line: { type: "none" } });
slide5.addText("Every step writes run_id, lineage & control totals to AUDIT — fail-fast on mismatch.", { x: colX, y: zoneY + zoneH + 0.1, w: colW, h: 0.32, fontFace: "Calibri", fontSize: 9.5, italic: true, color: GRAY_TEXT, align: "center", valign: "middle", isTextBox: true, margin: 0 });

// Right panel: alternative UI
const panX = 9.1, panW = 3.73, panY = 1.3, panH = 4.5;
slide5.addShape(pres.ShapeType.roundRect, { x: panX, y: panY, w: panW, h: panH, rectRadius: 0.05, fill: { color: "F7F8FA" }, line: { type: "none" } });
slide5.addText("Alternative UI: React SPA", { x: panX + 0.2, y: panY + 0.12, w: panW - 0.4, h: 0.35, fontFace: "Calibri", fontSize: 14, bold: true, color: NAVY, align: "left", isTextBox: true, margin: 0 });
slide5.addText("If a fully custom frontend is required instead of Streamlit's Python-rendered UI:", { x: panX + 0.2, y: panY + 0.5, w: panW - 0.4, h: 0.55, fontFace: "Calibri", fontSize: 10.5, color: "33414D", align: "left", valign: "top", isTextBox: true, margin: 0 });

slide5.addShape(pres.ShapeType.roundRect, { x: panX + 0.2, y: panY + 1.1, w: panW - 0.4, h: 0.75, rectRadius: 0.05, fill: { color: "FBF1DF" }, line: { color: DARK_AMBER, width: 1, dashType: "dash" } });
slide5.addText("SPCS-hosted container service — React build (static) + API backend, same Snowflake compute boundary", { x: panX + 0.35, y: panY + 1.15, w: panW - 0.7, h: 0.65, fontFace: "Calibri", fontSize: 10, bold: true, color: DARK_AMBER, align: "left", valign: "middle", isTextBox: true, margin: 0 });

slide5.addText("Same orchestration & data layers underneath — only the UI layer changes.", { x: panX + 0.2, y: panY + 1.95, w: panW - 0.4, h: 0.45, fontFace: "Calibri", fontSize: 10, italic: true, color: GRAY_TEXT, align: "left", valign: "top", isTextBox: true, margin: 0 });

slide5.addShape(pres.ShapeType.roundRect, { x: panX + 0.2, y: panY + 2.45, w: panW - 0.4, h: 1.6, rectRadius: 0.05, fill: { color: WHITE }, line: { color: DARK_AMBER, width: 1, dashType: "dash" } });
slide5.addText(
  [
    { text: "Open question\n", options: { bold: true, color: DARK_AMBER, fontSize: 11, breakLine: true } },
    { text: "Is SPCS permitted on Chubb's Azure-hosted Snowflake account? (CLAUDE.md Q7) — this choice is contingent on that answer.", options: { color: "33414D", fontSize: 10 } },
  ],
  { x: panX + 0.35, y: panY + 2.55, w: panW - 0.7, h: 1.15, fontFace: "Calibri", align: "left", valign: "top", isTextBox: true, margin: 0 }
);

// Bottom banner
slide5.addShape(pres.ShapeType.roundRect, { x: 0.5, y: 5.95, w: 12.33, h: 0.6, rectRadius: 0.06, fill: { color: ICE }, line: { type: "none" } });
slide5.addText(
  "UI and orchestration layers are swappable — Streamlit or SPCS/React — the Snowflake-native data layer (schemas, Snowpark compute, AUDIT trail) stays the same either way.",
  { x: 0.75, y: 5.95, w: 11.83, h: 0.6, fontFace: "Calibri", fontSize: 13, bold: true, color: NAVY, align: "center", valign: "middle", isTextBox: true, margin: 0 }
);

slide5.addText(
  "Reflects this session's architecture discussion: Streamlit-in-Snowflake execution model, Snowpark session semantics, and the SPCS precedent already exercised this session.",
  { x: 0.5, y: 6.62, w: 12.33, h: 0.3, fontFace: "Calibri", fontSize: 9.5, italic: true, color: GRAY_TEXT, align: "left", isTextBox: true, margin: 0 }
);

pres.writeFile({ fileName: "Chubb_GRisk_Oasis_Pipeline_Flow.pptx" }).then(() => {
  console.log("written");
});
