const pptxgen = require("pptxgenjs");
const SK = "/home/spate260/.claude/skills/synced/8498d5cc-7b5a-49f0-8406-0c0e3acabfb4_8341b56b-77b8-484a-83f3-62f3e595cea2/pptx";
const { applyTheme } = require(SK + "/scripts/apply_theme.js");
const OUT = process.argv[2];

const THEME = {
  name: "LPES Clinical",
  headFontFace: "Cambria",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "1C2B33", lt1: "FFFFFF", dk2: "0F3B47", lt2: "EEF4F5",
    accent1: "0E7C7B", accent2: "E39B3B", accent3: "B8474D", accent4: "6C8A93",
    accent5: "2F5D8A", accent6: "7FB7A8", hlink: "0E7C7B", folHlink: "2F5D8A",
  },
};
const HX = THEME.colors;

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "MiGHT-EHR replication and extensions: progress update";
const C = pres.SchemeColor;
const W = 13.333;

// ---------- layouts ----------
pres.defineSlideMaster({
  title: "TITLE_DARK",
  background: { color: C.text2 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.8, y: 2.2, w: 11.7, h: 1.6, fontSize: 42, bold: true, color: C.background1, valign: "bottom" }, text: "" } },
    { placeholder: { options: { name: "body", type: "body", x: 0.8, y: 4.0, w: 11.7, h: 1.4, fontSize: 18, color: "CFE3E6", valign: "top" }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: C.background1 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.35, w: 12.1, h: 0.85, fontSize: 32, bold: true, color: C.text2, valign: "middle", margin: 0 }, text: "" } },
    { text: { text: "LPES · MiGHT-EHR progress · Dec 2026", options: { x: 0.6, y: 7.0, w: 6, h: 0.3, fontSize: 10, color: C.accent4, margin: 0 } } },
  ],
  slideNumber: { x: 12.2, y: 7.0, w: 0.6, h: 0.3, fontSize: 10, color: C.accent4, align: "right" },
});

let n = 0;
const add = (sec) => pres.addSlide({ masterName: "CONTENT", sectionTitle: sec });
const title = (s, t) => s.addText(t, { placeholder: "title" });
const tx = (s, t, o) => s.addText(t, Object.assign({ isTextBox: true, fontSize: 15, color: C.text1, valign: "top" }, o));
const card = (s, x, y, w, h, fill, name) =>
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.08, fill: { color: fill || C.background2 }, line: { type: "none" }, objectName: name });
const bullets = (items, o = {}) => items.map((it, i) => {
  const t = typeof it === "string" ? { text: it } : it;
  return { text: t.text, options: Object.assign({ bullet: true, breakLine: i < items.length - 1, paraSpaceAfter: 6 }, t.options || {}, o) };
});

// connector line between two points with arrow
function arrow(s, x1, y1, x2, y2, o = {}) {
  const x = Math.min(x1, x2), y = Math.min(y1, y2);
  const w = Math.max(Math.abs(x2 - x1), 0.001), h = Math.max(Math.abs(y2 - y1), 0.001);
  s.addShape(pres.shapes.LINE, {
    x, y, w, h, flipH: x2 < x1, flipV: y2 < y1,
    line: { color: o.color || HX.accent4, width: o.width || 1.5, dashType: o.dash || "solid", endArrowType: o.noArrow ? undefined : "triangle", beginArrowType: o.both ? "triangle" : undefined },
  });
}
function node(s, cx, cy, r, label, sub, fill, fs) {
  s.addShape(pres.shapes.OVAL, { x: cx - r, y: cy - r, w: 2 * r, h: 2 * r, fill: { color: fill }, line: { color: C.background1, width: 2 }, objectName: "node " + label });
  s.addText([{ text: label, options: { bold: true, fontSize: fs || 13, color: C.background1, breakLine: !!sub } }].concat(sub ? [{ text: sub, options: { fontSize: 10, color: C.background1 } }] : []),
    { isTextBox: true, x: cx - r, y: cy - r, w: 2 * r, h: 2 * r, align: "center", valign: "middle", margin: 0 });
}
function edgeLabel(s, x, y, t, w = 1.6) {
  tx(s, t, { x: x - w / 2, y: y - 0.15, w, h: 0.3, fontSize: 10, color: C.accent4, align: "center", italic: true, margin: 0 });
}

// ===================== 1. Title =====================
pres.addSection({ title: "Overview" });
let s = pres.addSlide({ masterName: "TITLE_DARK", sectionTitle: "Overview" });
s.addText("Leak-free multi-task graph transformers for EHR", { placeholder: "title" });
s.addText("Replicating MiGHT-EHR, fixing its evaluation, improving it, and scaling to four datasets\nProgress update for instructor meeting · 1 December 2026", { placeholder: "body" });
s.addNotes("Goal of today: show what we built, the exact graphs and model we trained, what the results say, where we are weak, and what we plan next. Ask for feedback on direction.");

// ===================== 2. Summary =====================
s = add("Overview"); title(s, "Where we stand");
const stats = [
  ["84.7 → 78.4", "Mean AUROC of the paper's protocol vs our leak-free baseline: six data leaks inflate results by 6.3 points", C.accent3],
  ["81.5", "Our v2 model, 3 seeds (± 0.08). +3.1 over the honest baseline, gains significant on all 4 tasks", C.accent1],
  ["77.4 / 65.3", "v2 zero-shot on MIMIC-III / INSPIRE, trained only on MIMIC-IV", C.accent5],
  ["4 datasets", "One validated combined graph (757k visits, 10 node types, 44 relations); joint training under way", C.accent2],
];
stats.forEach(([big, lab, col], i) => {
  const x = 0.6 + i * 3.08;
  card(s, x, 1.5, 2.85, 3.3, C.background2, "stat card " + i);
  tx(s, big, { x: x + 0.2, y: 1.75, w: 2.45, h: 0.9, fontSize: 30, bold: true, color: col, fontFace: "Cambria", margin: 0 });
  tx(s, lab, { x: x + 0.2, y: 2.75, w: 2.45, h: 1.9, fontSize: 14, margin: 0 });
});
card(s, 0.6, 5.2, 12.1, 1.4, C.text2, "key message");
tx(s, [
  { text: "Main finding so far: ", options: { bold: true, color: C.background1 } },
  { text: "the improvement comes from better patient information (labs, history, admission context, larger cohort), not from the graph. A no-graph MLP with the same inputs ties v2; the graph clearly helps drug recommendation and degrades more gracefully under a large dataset shift.", options: { color: C.background1 } },
], { x: 0.85, y: 5.3, w: 11.6, h: 1.2, fontSize: 16, valign: "middle", margin: 0 });
s.addNotes("Four numbers to remember. 84.7 is what the paper reports and what our faithful copy gets; removing six leaks drops it to 78.4. v2 recovers about half of that honestly. External validation and the combined graph are the newest work.");

// ===================== 3. Roadmap =====================
s = add("Overview"); title(s, "What we have done so far");
const steps = [
  ["1", "Replicate", "Faithful copy of MiGHT-EHR on MIMIC-IV 3.1; dataset counts match the paper exactly", true],
  ["2", "Audit leaks", "Found 6 leakage routes; built the leak-free v1 baseline", true],
  ["3", "v2 model", "Data fixes, 63 clinical features, new graph, better transformer", true],
  ["4", "Ablations", "11 ablations, 3 seeds, no-graph MLP / gradient boosting baselines", true],
  ["5", "External", "Zero-shot on MIMIC-III and INSPIRE; v2 retrained on MIMIC-III", true],
  ["6", "Graph v3", "MIMIC-IV + III + INSPIRE + HiRID graph v3, passed 44/44 checks", true],
  ["7", "Joint training", "One encoder, 5 task heads; 2 of 3 seeds done (validation only)", false],
];
const sw = 12.1 / 7;
steps.forEach(([num, head, body, done], i) => {
  const x = 0.6 + i * sw, cx = x + sw / 2;
  if (i < steps.length - 1) arrow(s, cx + 0.4, 2.0, cx + sw - 0.4, 2.0, { color: HX.accent4, noArrow: false });
  s.addShape(pres.shapes.OVAL, { x: cx - 0.38, y: 1.62, w: 0.76, h: 0.76, fill: { color: done ? C.accent1 : C.accent2 }, line: { type: "none" }, objectName: "step " + num });
  tx(s, num, { x: cx - 0.38, y: 1.62, w: 0.76, h: 0.76, fontSize: 20, bold: true, color: C.background1, align: "center", valign: "middle", margin: 0 });
  tx(s, head, { x: x + 0.05, y: 2.6, w: sw - 0.1, h: 0.5, fontSize: 16, bold: true, color: C.text2, align: "center", margin: 0 });
  tx(s, body, { x: x + 0.08, y: 3.15, w: sw - 0.16, h: 2.0, fontSize: 13, align: "center", margin: 0 });
});
s.addShape(pres.shapes.OVAL, { x: 0.6, y: 5.75, w: 0.25, h: 0.25, fill: { color: C.accent1 }, line: { type: "none" } });
tx(s, "Done", { x: 0.95, y: 5.7, w: 1.2, h: 0.35, fontSize: 13, margin: 0, valign: "middle" });
s.addShape(pres.shapes.OVAL, { x: 2.1, y: 5.75, w: 0.25, h: 0.25, fill: { color: C.accent2 }, line: { type: "none" } });
tx(s, "In progress (seed 614 queued on Sol; test set not yet touched)", { x: 2.45, y: 5.7, w: 8, h: 0.35, fontSize: 13, margin: 0, valign: "middle" });
s.addNotes("Seven stages. Everything up to the combined graph is finished. Joint training: protocol-v2 seeds 612 and 613 finished, 614 is pending in the Slurm queue. No test numbers for the joint model yet, on purpose: selection must be frozen first.");

// ===================== 4. Tasks & data =====================
s = add("Overview"); title(s, "Tasks and datasets");
const taskRows = [
  ["Task", "Label", "Metric"],
  ["Mortality", "Death at the next admission", "AUROC, AUPR"],
  ["Readmission", "Next admission ≤ 15 days", "AUROC, AUPR"],
  ["Length of stay", "10 ordered bins (PyHealth)", "AUROC, F1"],
  ["Drug rec.", "~500 ATC-4 classes, multi-label", "AUROC, AUPR, Jaccard"],
];
const hdr = (r) => r.map((t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: C.text2 } } }));
s.addTable([hdr(taskRows[0])].concat(taskRows.slice(1)), { x: 0.6, y: 1.5, w: 6.6, colW: [1.6, 3.0, 2.0], fontSize: 13, color: C.text1, border: { type: "solid", pt: 0.5, color: "C9D6D9" }, rowH: 0.5, valign: "middle" });
const dsRows = [
  ["Dataset", "Setting", "Visits"],
  ["MIMIC-IV 3.1", "Boston 2008-19 (training)", "546,028"],
  ["MIMIC-III 1.4", "Same hospital ICU, 2001-12", "50,765"],
  ["INSPIRE 1.4.2", "Seoul, surgical hospital", "126,673"],
  ["HiRID", "Bern, ICU stays", "33,905"],
];
s.addTable([hdr(dsRows[0])].concat(dsRows.slice(1)), { x: 7.5, y: 1.5, w: 5.2, colW: [1.45, 2.55, 1.2], fontSize: 13, color: C.text1, border: { type: "solid", pt: 0.5, color: "C9D6D9" }, rowH: 0.5, valign: "middle" });
card(s, 0.6, 4.6, 12.1, 1.9, C.background2, "split note");
tx(s, bullets([
  "Leak-free split: patients, not visits, are split 80 / 10 / 10 (seed 612). Model selection uses validation only.",
  "MIMIC-IV cohort reproduces the paper: 223,452 patients, 546,028 visits, 280 / 231 / 6,588 diagnosis / procedure / drug nodes.",
  "Combined training adds new task variants: readmission after discharge, LoS at admission time, HiRID ICU LoS at 24 h.",
]), { x: 0.85, y: 4.75, w: 11.6, h: 1.65, fontSize: 15, margin: 0 });
s.addNotes("Same four tasks as the paper. Labels follow PyHealth. Readmission is a 15-day admit-to-admit label, 14% positive; this matters later because the paper's readmission numbers imply a ~50% positive test set.");

// ===================== 5. Graph v1 =====================
pres.addSection({ title: "Graphs and model" });
s = add("Graphs and model"); title(s, "Graph 1: the paper's graph (v1)");
// diagram left
const P = { cx: 3.4, cy: 1.95 }, V = { cx: 3.4, cy: 4.05 }, D = { cx: 1.2, cy: 5.85 }, PR = { cx: 3.4, cy: 6.05 }, RX = { cx: 5.6, cy: 5.85 };
arrow(s, P.cx, P.cy + 0.55, V.cx, V.cy - 0.6, { both: true, color: HX.accent3 });
edgeLabel(s, P.cx + 1.05, 3.0, "makes / made_by", 1.8);
arrow(s, V.cx - 0.45, V.cy + 0.4, D.cx + 0.4, D.cy - 0.4, { both: true });
arrow(s, V.cx, V.cy + 0.6, PR.cx, PR.cy - 0.5, { both: true });
arrow(s, V.cx + 0.45, V.cy + 0.4, RX.cx - 0.4, RX.cy - 0.4, { both: true });
arrow(s, D.cx + 0.5, D.cy + 0.15, PR.cx - 0.5, PR.cy + 0.1, { both: true, dash: "dash", color: HX.accent2 });
arrow(s, PR.cx + 0.5, PR.cy + 0.1, RX.cx - 0.5, RX.cy + 0.15, { both: true, dash: "dash", color: HX.accent2 });
// next visit self loop
arrow(s, 1.55, V.cy, V.cx - 0.62, V.cy, {});
edgeLabel(s, 2.2, V.cy - 0.3, "next_visit", 1.1);
node(s, P.cx, P.cy, 0.55, "Patient", "TransE", C.accent3);
node(s, 1.1, V.cy, 0.45, "Earlier", "visit", C.accent4, 11);
node(s, V.cx, V.cy, 0.6, "Visit", "TransE", C.text2);
node(s, D.cx, D.cy, 0.5, "Diagnosis", "280 CCS", C.accent1, 12);
node(s, PR.cx, PR.cy, 0.5, "Procedure", "231 CCS", C.accent1, 12);
node(s, RX.cx, RX.cy, 0.5, "Drug", "6,588 NDC", C.accent1, 12);
tx(s, "NPMI co-occurrence (dashed)", { x: 0.6, y: 1.4, w: 2.15, h: 0.3, fontSize: 11, italic: true, color: C.accent2, margin: 0 });
// right panel
card(s, 7.0, 1.45, 5.7, 5.25, C.background2, "graph1 facts");
tx(s, [
  { text: "5 node types, 18 relations", options: { bold: true, fontSize: 18, color: C.text2, breakLine: true } },
  { text: " ", options: { fontSize: 6, breakLine: true } },
].concat(bullets([
  "Membership (8): makes / made_by, diagnosed(_in), treated(_in), prescribed(_in)",
  "Temporal (1): next_visit links a patient's consecutive visits",
  "Co-occurrence (9): NPMI between dx, px and drug pairs (kept if NPMI > threshold)",
  "Concept features: Bio_ClinicalBERT on code text → PCA-128",
  "Patient / visit features: TransE embeddings (128-d)",
  { text: "Red = the patient node: visit → patient → future visit leaks the mortality and readmission labels. Removed in v2.", options: { color: C.accent3, bold: true } },
])), { x: 7.25, y: 1.6, w: 5.25, h: 5.0, fontSize: 14, margin: 0 });
s.addNotes("This is the paper's graph, which we reproduced exactly: edge counts match the paper's Table 6. Leak-free v1 uses the same structure but drops makes/made_by, hides the target visit's own drug edges, and builds NPMI and TransE on training data only.");

// ===================== 6. Graph v2 =====================
s = add("Graphs and model"); title(s, "Graph 2: our v2 graph (MIMIC-IV)");
const V2 = { cx: 3.4, cy: 2.6 }, D2 = { cx: 1.2, cy: 5.3 }, P2 = { cx: 3.4, cy: 5.5 }, R2 = { cx: 5.6, cy: 5.3 }, VP = { cx: 1.1, cy: 2.6 };
arrow(s, VP.cx + 0.45, VP.cy, V2.cx - 0.6, V2.cy, {});
edgeLabel(s, 2.2, 2.3, "next_visit", 1.1);
arrow(s, V2.cx - 0.45, V2.cy + 0.4, D2.cx + 0.35, D2.cy - 0.4, { both: true });
arrow(s, V2.cx, V2.cy + 0.6, P2.cx, P2.cy - 0.5, { both: true });
arrow(s, V2.cx + 0.45, V2.cy + 0.4, R2.cx - 0.35, R2.cy - 0.4, { both: true });
arrow(s, D2.cx + 0.5, D2.cy + 0.15, P2.cx - 0.5, P2.cy + 0.1, { both: true, dash: "dash", color: HX.accent2 });
arrow(s, P2.cx + 0.5, P2.cy + 0.1, R2.cx - 0.5, R2.cy + 0.15, { both: true, dash: "dash", color: HX.accent2 });
edgeLabel(s, 1.2, 3.95, "diagnosed + primary_in", 1.6);
node(s, VP.cx, VP.cy, 0.45, "Earlier", "visit", C.accent4, 11);
node(s, V2.cx, V2.cy, 0.6, "Visit", "63 feats + TransE", C.text2);
node(s, D2.cx, D2.cy, 0.5, "Diagnosis", "279 CCS", C.accent1, 12);
node(s, P2.cx, P2.cy, 0.5, "Procedure", "231 CCS", C.accent1, 12);
node(s, R2.cx, R2.cy, 0.5, "Drug", "2,391 names", C.accent1, 12);
tx(s, "No patient node", { x: 4.3, y: 1.5, w: 2.4, h: 0.35, fontSize: 13, bold: true, color: C.accent3, margin: 0 });
card(s, 7.0, 1.45, 5.7, 5.25, C.background2, "graph2 facts");
tx(s, [
  { text: "4 node types, 17 relations", options: { bold: true, fontSize: 18, color: C.text2, breakLine: true } },
  { text: " ", options: { fontSize: 6, breakLine: true } },
].concat(bullets([
  "Patient node removed (closes the future-visit leak)",
  "Drugs merged by generic name: 6,588 NDC → 2,391 nodes; NDC 0 and flushes removed",
  "New primary_in relation for the main diagnosis; junk hub CCS 259 removed",
  "Visit → concept edges and NPMI built from training visits only",
  "Visit features: age, sex, admission type/location, code counts, history gaps, 16 labs + missing flags",
  "Concept text embedded with SapBERT; NPMI strength used as an attention weight",
])), { x: 7.25, y: 1.6, w: 5.25, h: 5.0, fontSize: 14, margin: 0 });
s.addNotes("v2 graph: the leak-safe version plus data cleaning. Dropping the procedure requirement grew the training cohort 1.7-1.9x. Drug labels cleaned: about 28% of v1's drug labels were NDC-to-ATC mapping artefacts.");

// ===================== 7. Graph v3 =====================
s = add("Graphs and model"); title(s, "Graph 3: combined graph, 4 datasets");
const VC = { cx: 3.75, cy: 4.0 };
const ring = [
  ["Diagnosis", "478", -2.5, -1.55, C.accent1], ["Procedure", "355", -2.75, 0.15, C.accent1], ["Drug", "2,830", -2.2, 1.85, C.accent1],
  ["Lab state", "27", 0.0, 2.25, C.accent5], ["APACHE", "15", 2.4, 1.6, C.accent2],
  ["dx_group", "17", 2.4, -1.65, C.accent4], ["px_group", "16", 0.0, -2.2, C.accent4],
];
ring.forEach(([l, c, dx, dy]) => {
  const len = Math.hypot(dx, dy), ux = dx / len, uy = dy / len;
  arrow(s, VC.cx + ux * 0.68, VC.cy + uy * 0.68, VC.cx + dx - ux * 0.5, VC.cy + dy - uy * 0.5, { both: true });
});
ring.forEach(([l, c, dx, dy, col]) => node(s, VC.cx + dx, VC.cy + dy, 0.47, l, c, col, 11));
node(s, VC.cx, VC.cy, 0.68, "Visit", "757,371", C.text2, 14);
tx(s, "+ ATC ingredient (1,305) and ATC class (194) nodes linked to drugs", { x: 0.6, y: 1.35, w: 2.5, h: 0.55, fontSize: 11, italic: true, color: C.accent4, margin: 0 });
card(s, 7.0, 1.45, 5.7, 5.25, C.background2, "graph3 facts");
tx(s, [
  { text: "10 node types, 44 relations", options: { bold: true, fontSize: 18, color: C.text2, breakLine: true } },
  { text: " ", options: { fontSize: 6, breakLine: true } },
].concat(bullets([
  "15 membership + 1 temporal (next_visit) + 12 ontology + 16 NPMI co-occurrence relations",
  "Shared concept nodes across datasets so knowledge transfers; unmapped codes kept as namespaced nodes",
  "Drugs merge only on exact generic names; ATC classes bridge the rest",
  "Leak controls enforced in the loader: per-task time cutoffs, hidden relations, train-only edges, one target per patient per batch, float64 times",
  "Passed 44 / 44 validation checks, including a leakage audit",
])), { x: 7.25, y: 1.6, w: 5.25, h: 5.0, fontSize: 14, margin: 0 });
s.addNotes("Visits: MIMIC-IV 546,028, MIMIC-III 50,765 adults, INSPIRE 126,673, HiRID 33,905 ICU stays. Still no patient node. Each task gets its own 'view': e.g. length of stay at admission hides all 15 current-visit membership relations and masks codes, labs and TransE.");

// ===================== 8. Architecture =====================
s = add("Graphs and model"); title(s, "Model: relation-aware graph transformer");
const blocks = [
  ["Inputs", ["Concept text → ClinicalBERT / SapBERT → PCA-128", "Visit: TransE-128 + 63 clinical features", "Sinusoidal time encoding"], C.accent4],
  ["Sampling", ["Target visit + up to 50 earlier visits", "2-hop neighbours, fanout 10 per relation", "Leaky edges hidden"], C.accent5],
  ["Graph transformer × 2", ["Per-relation Q/K/V attention (HGT-style)", "Relation prior + NPMI weight", "Inter-relation attention, gated residual"], C.text2],
  ["History attention", ["Target attends over its earlier visits", "Keys carry day-gap encoding"], C.accent1],
  ["Task heads", ["Mortality, readmission (binary)", "LoS (10 bins)", "Drug (~500 multi-label)"], C.accent2],
];
const bw = 2.22, gap = 0.25;
blocks.forEach(([h, items, col], i) => {
  const x = 0.6 + i * (bw + gap);
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y: 1.5, w: bw, h: 0.75, rectRadius: 0.08, fill: { color: col }, line: { type: "none" }, objectName: "arch head " + i });
  tx(s, h, { x, y: 1.5, w: bw, h: 0.75, fontSize: 15, bold: true, color: C.background1, align: "center", valign: "middle", margin: 0 });
  card(s, x, 2.35, bw, 2.35, C.background2, "arch body " + i);
  tx(s, bullets(items, { fontSize: 13 }), { x: x + 0.1, y: 2.45, w: bw - 0.2, h: 2.2, margin: 0 });
  if (i < blocks.length - 1) arrow(s, x + bw + 0.02, 1.875, x + bw + gap - 0.02, 1.875, { color: HX.text1 || "1C2B33", width: 2 });
});
const hp = [
  ["Size", "d = 128, 8 heads, 2 layers, dropout 0.3"],
  ["Multi-task loss", "v1 / v2: DB-MTL balancing · v3: weighted sum, AdamW + cosine schedule"],
  ["Compute", "1 A100: ~100 s / epoch (v2), ~2 h per run; v3 ~7 min / 500 steps"],
  ["Stack", "PyTorch 2.4, DGL heterograph, PyHealth 1.1.6 labels, ASU Sol (Slurm)"],
];
hp.forEach(([k, v], i) => {
  tx(s, k, { x: 0.6, y: 5.0 + i * 0.45, w: 2.2, h: 0.4, fontSize: 14, bold: true, color: C.text2, margin: 0, valign: "middle" });
  tx(s, v, { x: 2.9, y: 5.0 + i * 0.45, w: 9.8, h: 0.4, fontSize: 14, margin: 0, valign: "middle" });
});
s.addNotes("Same encoder in every version. v1 implements the paper's equations 5-12: per-relation key/message matrices and a relation prior (as in the Heterogeneous Graph Transformer), then attention across relations and a gated residual. v2 adds NPMI edge weights inside attention and day-gap-aware history attention. v3 reuses the v2 encoder unchanged with five task heads.");

// ===================== 9. Leaks =====================
pres.addSection({ title: "Results" });
s = add("Results"); title(s, "Six data leaks in the original protocol");
const leakRows = [
  ["#", "Leak", "Fix in our leak-free baseline"],
  ["1", "Target visit linked to its own prescriptions (= drug labels)", "Hide the target's prescribed edges"],
  ["2", "Visit → patient → future visit reveals the next visit", "Drop the patient relations"],
  ["3", "TransE trained on all edges, including future and test", "TransE on own diagnoses + procedures only"],
  ["4", "NPMI co-occurrence computed with test visits", "NPMI on training visits only"],
  ["5", "Visit-level split: 75.8% of test visits from training patients", "Patient-level 80/10/10 split"],
  ["6", "Best checkpoint chosen on the test set", "Select on validation"],
];
s.addTable([hdr(leakRows[0])].concat(leakRows.slice(1)), { x: 0.6, y: 1.45, w: 8.3, colW: [0.45, 4.4, 3.45], fontSize: 13, color: C.text1, border: { type: "solid", pt: 0.5, color: "C9D6D9" }, rowH: 0.6, valign: "middle" });
card(s, 9.2, 1.45, 3.5, 2.4, C.background2, "leak stat 1");
tx(s, "−6.3", { x: 9.4, y: 1.6, w: 3.1, h: 0.9, fontSize: 40, bold: true, color: C.accent3, fontFace: "Cambria", margin: 0 });
tx(s, "mean AUROC points lost when all six leaks are removed (84.71 → 78.43)", { x: 9.4, y: 2.55, w: 3.1, h: 1.2, fontSize: 14, margin: 0 });
card(s, 9.2, 4.1, 3.5, 2.5, C.background2, "leak stat 2");
tx(s, "3.5×", { x: 9.4, y: 4.25, w: 3.1, h: 0.9, fontSize: 40, bold: true, color: C.accent3, fontFace: "Cambria", margin: 0 });
tx(s, "inflation of mortality AUPR under the leaky protocol (29.0 vs 8.4)", { x: 9.4, y: 5.2, w: 3.1, h: 1.2, fontSize: 14, margin: 0 });
s.addNotes("This audit is probably our strongest contribution so far. Mortality AUROC drops 13 points (90.3 to 77.2) once the leaks are closed.");

// ===================== 10. Replication chart =====================
s = add("Results"); title(s, "Replication: leak-free is 6.3 points lower");
const cOpts = (o) => Object.assign({
  x: 0.6, y: 1.4, w: 8.2, h: 5.3, barDir: "col", barGrouping: "clustered",
  catAxisLabelColor: HX.dk1, valAxisLabelColor: HX.accent4, catAxisLabelFontFace: "+mn-lt", valAxisLabelFontFace: "+mn-lt", dataLabelFontFace: "+mn-lt", legendFontFace: "+mn-lt",
  catAxisLabelFontSize: 12, valAxisLabelFontSize: 11, dataLabelFontSize: 10, dataLabelColor: HX.dk1,
  valGridLine: { color: "DDE5E7", size: 0.5 }, catGridLine: { style: "none" },
  showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "0.0",
  showLegend: true, legendPos: "b", legendFontSize: 12,
}, o);
s.addChart(pres.charts.BAR, [
  { name: "Paper (reported)", labels: ["Mortality", "Readmission", "Length of stay", "Drug rec.", "Mean"], values: [78.84, 83.73, 79.26, 97.0, 84.71] },
  { name: "Ours, faithful (leaky)", labels: ["Mortality", "Readmission", "Length of stay", "Drug rec.", "Mean"], values: [90.26, 67.02, 83.28, 98.27, 84.71] },
  { name: "Ours, leak-free v1", labels: ["Mortality", "Readmission", "Length of stay", "Drug rec.", "Mean"], values: [77.2, 63.36, 78.31, 94.85, 78.43] },
], cOpts({ chartColors: [HX.accent4, HX.accent3, HX.accent1], valAxisMinVal: 50, valAxisMaxVal: 100, showTitle: true, title: "Test AUROC (%), MIMIC-IV", titleFontSize: 14, titleColor: HX.dk2, titleFontFace: "+mn-lt" }));
card(s, 9.1, 1.4, 3.6, 5.3, C.background2, "replication notes");
tx(s, bullets([
  "Cohort, node and edge counts match the paper exactly",
  "Leak-free matches the paper on mortality, LoS and drug AUROC",
  { text: "Readmission cannot be matched: paper's AUPR ≈ AUROC implies ~50% positives; PyHealth's label has 14%", options: { bold: true } },
  "ECE drops from 0.46 (paper) to 0.06 (ours)",
]), { x: 9.3, y: 1.6, w: 3.2, h: 5.0, fontSize: 14, margin: 0 });
s.addNotes("Faithful and paper have the same mean (84.71) but very different per-task numbers: our faithful mortality is inflated by the leaks, our readmission is lower because of the label definition.");

// ===================== 11. v2 vs v1 =====================
s = add("Results"); title(s, "v2 beats the baseline on every task");
s.addChart(pres.charts.BAR, [
  { name: "v1 leak-free", labels: ["Mortality", "Readmission", "Length of stay", "Drug AUROC", "Drug AUPR"], values: [77.2, 63.36, 78.31, 94.69, 60.96] },
  { name: "v2", labels: ["Mortality", "Readmission", "Length of stay", "Drug AUROC", "Drug AUPR"], values: [79.88, 67.19, 82.2, 96.22, 66.18] },
], cOpts({ chartColors: [HX.accent4, HX.accent1], valAxisMinVal: 50, valAxisMaxVal: 100, showTitle: true, title: "Same test visits, MIMIC-IV (%)", titleFontSize: 14, titleColor: HX.dk2, titleFontFace: "+mn-lt" }));
const dRows = [["Task", "Δ", "95% CI"], ["Mortality", "+2.7", "+0.8 to +4.6"], ["Readmission", "+3.8", "+2.7 to +4.9"], ["LoS", "+3.9", "+3.7 to +4.1"], ["Drug AUROC", "+1.5", "+1.5 to +1.6"], ["Drug AUPR", "+5.2", "+5.1 to +5.3"]];
s.addTable([hdr(dRows[0])].concat(dRows.slice(1)), { x: 9.1, y: 1.4, w: 3.6, colW: [1.4, 0.7, 1.5], fontSize: 13, color: C.text1, border: { type: "solid", pt: 0.5, color: "C9D6D9" }, rowH: 0.45, valign: "middle" });
card(s, 9.1, 4.4, 3.6, 2.3, C.background2, "v2 mean");
tx(s, "78.4 → 81.5", { x: 9.3, y: 4.5, w: 3.2, h: 0.7, fontSize: 26, bold: true, color: C.accent1, fontFace: "Cambria", margin: 0 });
tx(s, "Mean AUROC, 3 seeds (± 0.08). Paired bootstrap, 1,000 resamples; recovers about half of the leak cost with no leaks.", { x: 9.3, y: 5.2, w: 3.2, h: 1.4, fontSize: 13, margin: 0 });
s.addNotes("Single-seed v2 run: 81.37; three seeds: 81.47 ± 0.08. Early stopping on validation, epoch 45. All CIs exclude zero.");

// ===================== 12. Ablations =====================
s = add("Results"); title(s, "Ablations: patient data drives the gain");
const abl = [["All 63 clinical features", -3.35], ["Labs (16 tests)", -1.15], ["History features", -0.54], ["Bigger cohort", -0.5], ["Admission type + location", -0.21], ["Demographics", -0.14], ["Code counts", -0.06], ["Primary-diagnosis relation", 0.1], ["SapBERT (vs ClinicalBERT)", 0.15], ["NPMI weights in attention", 0.16], ["Day gaps in history attention", 0.24]];
s.addChart(pres.charts.BAR, [{ name: "Change in mean AUROC when removed", labels: abl.map((a) => a[0]).reverse(), values: abl.map((a) => a[1]).reverse() }],
  cOpts({ barDir: "bar", w: 8.2, chartColors: [HX.accent1], invertIfNegative: false, showLegend: false, dataLabelFormatCode: "+0.00;-0.00", valAxisMinVal: -4, valAxisMaxVal: 1, showTitle: true, title: "Mean AUROC change when the component is turned off (noise ±0.18)", titleFontSize: 14, titleColor: HX.dk2, titleFontFace: "+mn-lt", catAxisLabelFontSize: 11 }));
card(s, 9.1, 1.4, 3.6, 5.3, C.background2, "ablation notes");
tx(s, bullets([
  { text: "Negative = the component helps", options: { bold: true } },
  "Clinical features, labs, history and the larger cohort matter",
  "Model-side additions (NPMI weights, day gaps, SapBERT, primary relation) are within noise",
  "v2-lite without them: 81.36 ± 0.23, same as v2",
]), { x: 9.3, y: 1.6, w: 3.2, h: 5.0, fontSize: 14, margin: 0 });
s.addNotes("Noise threshold 0.18 = 2.3 x seed standard deviation. So the honest story is: v2's gain is a data and feature story, not an architecture story.");

// ===================== 13. Graph vs no graph =====================
s = add("Results"); title(s, "Does the graph help? Mainly for drugs");
const gRows = [
  ["Model (MIMIC-IV test)", "Mortality", "Readm.", "LoS", "Drug AUROC", "Drug AUPR", "Mean AUROC"],
  ["Gradient boosting, no graph", "80.83", "67.54", "82.64", "–", "–", "–"],
  ["MLP, no graph (3 seeds)", "80.04", "67.26", "83.45", "95.02", "60.58", "81.44 ± 0.15"],
  [{ text: "v2, graph (3 seeds)", options: { bold: true } }, "80.22", "67.63", "81.97", { text: "96.07", options: { bold: true, color: C.accent1 } }, { text: "64.92", options: { bold: true, color: C.accent1 } }, "81.47 ± 0.08"],
];
s.addTable([hdr(gRows[0])].concat(gRows.slice(1)), { x: 0.6, y: 1.5, w: 12.1, colW: [3.4, 1.35, 1.35, 1.35, 1.5, 1.5, 1.65], fontSize: 14, color: C.text1, border: { type: "solid", pt: 0.5, color: "C9D6D9" }, rowH: 0.55, valign: "middle", align: "center" });
const gc = [
  ["Same inputs, no graph", "1,285 flat features: 63 clinical, current codes, all earlier codes, top-200 drugs of previous visit"],
  ["Tie on 3 tasks", "MLP and boosting match v2 on mortality, readmission and LoS"],
  ["Graph wins drugs", "+1.05 AUROC, +4.3 AUPR. Caveat: flat model sees only previous visit's top-200 drugs"],
];
gc.forEach(([h, b], i) => {
  const x = 0.6 + i * 4.1;
  card(s, x, 4.1, 3.85, 2.5, C.background2, "graph card " + i);
  tx(s, h, { x: x + 0.2, y: 4.25, w: 3.45, h: 0.45, fontSize: 17, bold: true, color: C.text2, margin: 0 });
  tx(s, b, { x: x + 0.2, y: 4.8, w: 3.45, h: 1.7, fontSize: 14, margin: 0 });
});
s.addNotes("This is the uncomfortable result and the main thing we want advice on: in-distribution, the graph structure adds little beyond the features it carries.");

// ===================== 14. External =====================
s = add("Results"); title(s, "Zero-shot on unseen hospitals");
const extL = ["MIMIC-IV test", "MIMIC-III all", "MIMIC-III CareVue (clean)", "INSPIRE all", "INSPIRE no ophth."];
s.addChart(pres.charts.BAR, [
  { name: "v2 (graph)", labels: extL, values: [80.74, 77.42, 76.78, 65.28, 67.43] },
  { name: "MLP (no graph)", labels: extL, values: [80.32, 77.57, 76.39, 61.91, 65.5] },
], cOpts({ chartColors: [HX.accent1, HX.accent4], valAxisMinVal: 50, valAxisMaxVal: 85, showTitle: true, title: "Mean AUROC over 4 tasks (%), 3 seeds, trained on MIMIC-IV only", titleFontSize: 14, titleColor: HX.dk2, titleFontFace: "+mn-lt", catAxisLabelFontSize: 11 }));
card(s, 9.1, 1.4, 3.6, 5.3, C.background2, "external notes");
tx(s, bullets([
  "MIMIC-III transfers well: −3.3 points; drug rec. stays ~95",
  "Large shift (INSPIRE): graph beats MLP by 3.4, from drugs and LoS (suggestive; seed ranges overlap)",
  "INSPIRE readmission fails for all models: 89% are planned second-eye cataract surgery",
  "v2 retrained on MIMIC-III: 76.4 vs v1 71.0",
]), { x: 9.3, y: 1.6, w: 3.2, h: 5.0, fontSize: 14, margin: 0 });
s.addNotes("CareVue years (2001-08) predate MIMIC-IV, so those are the clean zero-shot numbers. INSPIRE needed prefix maps for ICD-10 codes (coverage 10% to 97%) and name/ATC matching for Korean formulary drugs (69% matched).");

// ===================== 15. Joint training =====================
s = add("Results"); title(s, "Joint training on 4 datasets (validation)");
const jRows = [
  ["Task / dataset", "Metric", "Run 1 (v1 stop)", "Seed 612", "Seed 613", "Reference"],
  ["Mortality / MIMIC-IV", "AUROC", "0.795", "0.743", "0.775", "v2: ~0.80"],
  ["Mortality / INSPIRE", "AUROC", "0.858", "0.896", "0.879", "39 deaths only"],
  ["Readmission 15d / MIMIC-IV", "AUROC", "0.712", "0.712", "0.715", "–"],
  ["LoS at admission / MIMIC-IV", "macro-F1", "0.172", "0.180", "0.184", "majority acc. 0.18"],
  ["LoS at admission / INSPIRE", "macro-F1", "0.217", "0.246", "0.248", "–"],
  ["ICU LoS 24 h / HiRID", "macro-F1", "0.081", "0.084", "0.087", { text: "random 0.110", options: { color: C.accent3, bold: true } }],
  ["Drug / MIMIC-IV", "micro-F1", "0.501", "0.529", "0.532", "AUROC/visit 0.94"],
  ["Drug / INSPIRE", "micro-F1", "0.502", "0.543", "0.544", "AUROC/visit 0.97"],
];
s.addTable([hdr(jRows[0])].concat(jRows.slice(1)), { x: 0.6, y: 1.4, w: 8.6, colW: [2.65, 1.05, 1.35, 1.05, 1.05, 1.45], fontSize: 12, color: C.text1, border: { type: "solid", pt: 0.5, color: "C9D6D9" }, rowH: 0.5, valign: "middle" });
card(s, 9.5, 1.4, 3.2, 5.3, C.background2, "joint notes");
tx(s, bullets([
  "One shared v2 encoder, 5 heads, 3 forward passes (one per time-cutoff view)",
  "Seeds 612/613 use per-task smoothed stopping (protocol v2), best checkpoint per task",
  "Drug and LoS improve with longer training; INSPIRE mortality degrades after a few epochs",
  "Seed 614 queued; test not evaluated",
]), { x: 9.7, y: 1.6, w: 2.85, h: 5.0, fontSize: 13, margin: 0 });
s.addNotes("Run 1 = main_s612 at its best composite epoch (7). Seeds 612/613 values are at each task's best epoch. Numbers are not directly comparable to v2 because task definitions and the drug vocabulary (496 classes) differ. Mortality best-checkpoint lands at epoch 1-3 because INSPIRE mortality (39 validation deaths) dominates the noisy task score.");

// ===================== 15b. Training curves =====================
const TR = require(__dirname + "/traj612.json");
const ep = TR["mort/mimic4"].map((_, i) => String(i + 1));
s = add("Results"); title(s, "Joint training: what longer training bought");
s.addChart(pres.charts.LINE, [
  { name: "Mortality AUROC, MIMIC-IV", labels: ep, values: TR["mort/mimic4"] },
  { name: "Mortality AUROC, INSPIRE", labels: ep, values: TR["mort/inspire"] },
  { name: "Drug micro-F1, MIMIC-IV", labels: ep, values: TR["drug/mimic4"] },
  { name: "Drug micro-F1, INSPIRE", labels: ep, values: TR["drug/inspire"] },
], {
  x: 0.6, y: 1.4, w: 8.2, h: 5.3, chartColors: [HX.accent1, HX.accent3, HX.accent5, HX.accent2],
  lineSize: 2, lineDataSymbol: "none", valAxisMinVal: 0.4, valAxisMaxVal: 0.95, valAxisLabelFormatCode: "0.00",
  catAxisLabelFrequency: 5, catAxisTitle: "Epoch (500 steps each)", showCatAxisTitle: true, catAxisTitleFontSize: 11, catAxisTitleColor: HX.accent4,
  catAxisLabelColor: HX.dk1, valAxisLabelColor: HX.accent4, catAxisLabelFontFace: "+mn-lt", valAxisLabelFontFace: "+mn-lt", legendFontFace: "+mn-lt", titleFontFace: "+mn-lt", catAxisTitleFontFace: "+mn-lt",
  catAxisLabelFontSize: 11, valAxisLabelFontSize: 11, valGridLine: { color: "DDE5E7", size: 0.5 }, catGridLine: { style: "none" },
  showLegend: true, legendPos: "b", legendFontSize: 12,
  showTitle: true, title: "Validation curves, seed 612 (seed 613 looks the same)", titleFontSize: 14, titleColor: HX.dk2,
});
card(s, 9.1, 1.4, 3.6, 5.3, C.background2, "curve notes");
tx(s, bullets([
  { text: "Drugs and LoS keep improving to epoch ~45-50 (drug micro-F1 0.50 → 0.53 MIMIC-IV, 0.50 → 0.54 INSPIRE)", options: {} },
  { text: "MIMIC-IV mortality peaks at 0.796 (epochs 9-11), then overfits to 0.74", options: {} },
  { text: "INSPIRE mortality falls from 0.90 to 0.58-0.66 (only 39 validation deaths)", options: { color: C.accent3, bold: true } },
  { text: "So the selection rule picks mortality at epoch 1-3, where MIMIC-IV is only 0.74-0.78", options: { color: C.accent3, bold: true } },
  "Runs are exactly reproducible: seed 612 repeats the first run for all 17 shared epochs",
]), { x: 9.3, y: 1.55, w: 3.2, h: 5.05, fontSize: 13, margin: 0 });
s.addNotes("Protocol v2 changed only the stopping rule; with the same seed the first 17 epochs are identical to the first run, so the gain from training longer is cleanly attributable. Drug and LoS benefit. Mortality is the problem: INSPIRE mortality starts high and declines, which dominates the smoothed mortality score, so the best_mort checkpoint is from epoch 1 (seed 612) and 3 (seed 613).");

// ===================== 15c. Verdict =====================
s = add("Results"); title(s, "Are the joint-training results good?");
const verdict = [
  ["Good", C.accent1, [
    "Pipeline is trustworthy: leak-audited graph (44/44 checks), exactly reproducible runs",
    "Seeds agree within 0.004 on every task except mortality",
    "MIMIC-IV mortality ~0.79-0.80 and readmission 0.71 at good epochs: v2's level while also learning 3 other datasets",
    "Drug rec. transfers to INSPIRE's Korean formulary (P@10 0.53)",
  ]],
  ["Weak", C.accent3, [
    "Mortality checkpoint choice is broken by the small, overfitting INSPIRE set",
    "HiRID ICU LoS at 24 h: no skill (macro-F1 0.08 vs random 0.11)",
    "LoS at admission is hard: macro-F1 0.18-0.25, QWK ~0.41-0.49",
  ]],
  ["Not known yet", C.accent2, [
    "Test-set performance (selection not frozen)",
    "Seed-to-seed spread with 3 seeds (614 queued)",
    "Whether joint training beats single-dataset v2 on the same cohorts",
  ]],
];
verdict.forEach(([h, col, items], i) => {
  const x = 0.6 + i * 4.1;
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y: 1.45, w: 3.85, h: 0.6, rectRadius: 0.08, fill: { color: col }, line: { type: "none" }, objectName: "verdict head " + i });
  tx(s, h, { x, y: 1.45, w: 3.85, h: 0.6, fontSize: 17, bold: true, color: C.background1, align: "center", valign: "middle", margin: 0 });
  card(s, x, 2.15, 3.85, 3.55, C.background2, "verdict body " + i);
  tx(s, bullets(items, { fontSize: 14 }), { x: x + 0.2, y: 2.3, w: 3.45, h: 3.3, margin: 0 });
});
card(s, 0.6, 5.9, 12.1, 0.8, C.text2, "verdict line");
tx(s, [
  { text: "Verdict: ", options: { bold: true, color: C.background1 } },
  { text: "promising, not yet a result. The setup is sound and the drug / LoS gains are real; mortality selection and HiRID must be fixed before we freeze and test.", options: { color: C.background1 } },
], { x: 0.85, y: 5.9, w: 11.6, h: 0.8, fontSize: 15, valign: "middle", margin: 0 });
s.addNotes("Honest framing for the professor: the infrastructure works and is reproducible, and numbers on MIMIC-IV are in line with the single-dataset v2 model. But we cannot claim joint training helps until we have the test run and a fair re-score of v2 on the same cohorts and label definitions.");

// ===================== 15d. Next steps for v3 =====================
s = add("Results"); title(s, "Next steps for joint training");
const nxt = [
  ["1", "Finish seed 614", "Slurm job 2685265, queued since Nov 29 for a free A100 (~7 h run)"],
  ["2", "Fix mortality selection", "Declare protocol v3 before any test: select mortality on MIMIC-IV, or require a minimum epoch / longer smoothing"],
  ["3", "Stop INSPIRE mortality overfitting", "Fewer passes over its small pool (it cycles ~3× faster than MIMIC-IV), or early-stop that head"],
  ["4", "Freeze and test once", "Write SELECTION_FROZEN.json, run evaluate_test.py, report 3-seed mean ± SD with bootstrap CIs"],
  ["5", "Fair comparison", "Re-score v2 on the v3 cohorts; run the prepared per-dataset and drug fine-tuning configs"],
  ["6", "HiRID", "Graph v4 with first-24 h labs, vitals and drugs; until then report ICU LoS as uninformative"],
];
nxt.forEach(([num, h, b], i) => {
  const col = i % 2, row = Math.floor(i / 2);
  const x = 0.6 + col * 6.15, y = 1.45 + row * 1.75;
  card(s, x, y, 5.95, 1.55, C.background2, "next " + num);
  s.addShape(pres.shapes.OVAL, { x: x + 0.25, y: y + 0.3, w: 0.55, h: 0.55, fill: { color: i < 2 ? C.accent2 : C.accent1 }, line: { type: "none" } });
  tx(s, num, { x: x + 0.25, y: y + 0.3, w: 0.55, h: 0.55, fontSize: 18, bold: true, color: C.background1, align: "center", valign: "middle", margin: 0 });
  tx(s, h, { x: x + 1.0, y: y + 0.2, w: 4.75, h: 0.4, fontSize: 17, bold: true, color: C.text2, margin: 0 });
  tx(s, b, { x: x + 1.0, y: y + 0.65, w: 4.75, h: 0.8, fontSize: 14, margin: 0 });
});
s.addNotes("Steps 1 and 2 (amber) are blocking: no test evaluation until seed 614 is done and the mortality selection rule is fixed and declared. Everything for steps 4-5 is already coded (evaluate_test.py, fine-tuning configs).");

// ===================== 16. Gaps =====================
pres.addSection({ title: "Gaps and next steps" });
s = add("Gaps and next steps"); title(s, "Where we are lacking");
const gaps = [
  ["Graph adds little", "No-graph MLP ties v2 on 3 of 4 tasks; v2's model additions are within noise"],
  ["Readmission gap", "63-67 AUROC vs paper's 83.7; label definition differs and paper's is unclear"],
  ["HiRID ICU LoS", "No signal at 24 h with age, sex and APACHE only: worse than random guessing"],
  ["Unstable selection", "INSPIRE mortality has 39 validation deaths; best mortality checkpoint lands at epoch 1-3"],
  ["No test results yet", "Joint model: 2 of 3 seeds, test untouched; v3 not yet comparable to v2"],
  ["Narrow baselines", "Only our transformer; no GCN / GAT / R-GCN / HGT; 10 graph-design choices untested"],
];
gaps.forEach(([h, b], i) => {
  const col = i % 2, row = Math.floor(i / 2);
  const x = 0.6 + col * 6.15, y = 1.45 + row * 1.75;
  card(s, x, y, 5.95, 1.55, C.background2, "gap " + i);
  s.addShape(pres.shapes.OVAL, { x: x + 0.25, y: y + 0.3, w: 0.5, h: 0.5, fill: { color: C.accent3 }, line: { type: "none" } });
  tx(s, "!", { x: x + 0.25, y: y + 0.3, w: 0.5, h: 0.5, fontSize: 18, bold: true, color: C.background1, align: "center", valign: "middle", margin: 0 });
  tx(s, h, { x: x + 0.95, y: y + 0.2, w: 4.8, h: 0.4, fontSize: 17, bold: true, color: C.text2, margin: 0 });
  tx(s, b, { x: x + 0.95, y: y + 0.65, w: 4.8, h: 0.8, fontSize: 14, margin: 0 });
});
s.addNotes("Also: LoS in v1/v2 is predicted at discharge time (retrospective). INSPIRE drug matching covers only 69% of drug rows. The drug vocabulary in graph v3 has 3 malformed INSPIRE ATC codes that the trainer drops.");

// ===================== 17. Future =====================
s = add("Gaps and next steps"); title(s, "Future extensions");
const fut = [
  ["Short term (next 2-3 weeks)", C.accent1, [
    "Finish seed 614, freeze selection, run the one-time test evaluation",
    "Re-score v2 on the v3 cohorts for a fair comparison",
    "Per-dataset fine-tuning (heads, then encoder) and drug fine-tuning: configs ready",
    "Leak-free GNN baselines: GCN, GraphSAGE, GAT, R-GCN, HGT",
  ]],
  ["Medium term", C.accent5, [
    "Graph v4: first-24 h HiRID labs, vitals, time-stamped drugs and organ support",
    "Ablate v3 design choices (new node types, pooled vs per-dataset NPMI, APACHE bridges)",
    "Event-level temporal graph with availability timestamps; admission-time (prospective) tasks",
    "Better multi-task balancing across views; dataset adapters; calibration",
  ]],
  ["Write-up", C.accent2, [
    "Leakage audit of graph-based EHR benchmarks as a standalone contribution",
    "Honest comparison: when does a graph beat a flat model? (drugs, dataset shift)",
    "Multi-dataset graph with enforced temporal leak controls as a reusable resource",
  ]],
];
fut.forEach(([h, col, items], i) => {
  const x = 0.6 + i * 4.1;
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y: 1.45, w: 3.85, h: 0.65, rectRadius: 0.08, fill: { color: col }, line: { type: "none" }, objectName: "future head " + i });
  tx(s, h, { x, y: 1.45, w: 3.85, h: 0.65, fontSize: 16, bold: true, color: C.background1, align: "center", valign: "middle", margin: 0 });
  card(s, x, 2.2, 3.85, 4.5, C.background2, "future body " + i);
  tx(s, bullets(items, { fontSize: 14 }), { x: x + 0.2, y: 2.35, w: 3.45, h: 4.25, margin: 0 });
});
s.addNotes("All short-term items have code and configs prepared (EXPERIMENTS.md); they only need submission. Graph v4 is the largest piece of work.");

// ===================== 18. Discussion =====================
s = pres.addSlide({ masterName: "TITLE_DARK", sectionTitle: "Gaps and next steps" });
s.addText("Questions for discussion", { placeholder: "title" });
s.addText([
  { text: "Is the leakage audit strong enough to publish on its own, and where?", options: { bullet: true, breakLine: true } },
  { text: "Readmission: follow the paper's unclear label, or a clinical 30-day label?", options: { bullet: true, breakLine: true } },
  { text: "Priority: GNN baselines, prospective tasks, or graph v4 for HiRID?", options: { bullet: true } },
], { placeholder: "body", fontSize: 18 });
s.addNotes("Close by asking for direction on these three decisions.");

(async () => {
  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("wrote", OUT);
})();
