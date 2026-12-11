// Final 5-minute demo deck (CSE 576 M3) + recording runbook, one file.
// node build_final_demo_2026-12-09.js LPES_Final_Demo_2026-12-09.pptx
const pptxgen = require("pptxgenjs");
const SK = "/home/spate260/.claude/skills/synced/8498d5cc-7b5a-49f0-8406-0c0e3acabfb4_8341b56b-77b8-484a-83f3-62f3e595cea2/pptx";
const { applyTheme } = require(SK + "/scripts/apply_theme.js");
const OUT = process.argv[2] || "LPES_Final_Demo_2026-12-09.pptx";
const SCRIPT = require(require("path").join(__dirname, "final_demo_script.json"));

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
const REPO = "github.com/spate260-Patel/LPES";

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "LPES: final project demo (CSE 576, Fall 2026)";
pres.author = "Team LPES";
const C = pres.SchemeColor;

// ---------- layouts ----------
pres.defineSlideMaster({
  title: "TITLE_DARK",
  background: { color: C.text2 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.8, y: 1.7, w: 11.7, h: 1.9, fontSize: 40, bold: true, color: C.background1, valign: "bottom" }, text: "" } },
    { placeholder: { options: { name: "body", type: "body", x: 0.8, y: 3.8, w: 11.7, h: 2.6, fontSize: 18, color: "CFE3E6", valign: "top" }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: C.background1 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.35, w: 12.1, h: 0.85, fontSize: 32, bold: true, color: C.text2, valign: "middle", margin: 0 }, text: "" } },
    { text: { text: "LPES · CSE 576 Fall 2026 · " + REPO, options: { x: 0.6, y: 7.0, w: 8, h: 0.3, fontSize: 10, color: C.accent4, margin: 0 } } },
  ],
  slideNumber: { x: 12.2, y: 7.0, w: 0.6, h: 0.3, fontSize: 10, color: C.accent4, align: "right" },
});
// ---------- helpers ----------
const tx = (s, t, o) => s.addText(t, Object.assign({ isTextBox: true, fontSize: 15, color: C.text1, valign: "top" }, o));
const card = (s, x, y, w, h, fill, name) =>
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.08, fill: { color: fill || C.background2 }, line: { type: "none" }, objectName: name });
const bullets = (items, o = {}) => items.map((it, i) => {
  const t = typeof it === "string" ? { text: it } : it;
  return { text: t.text, options: Object.assign({ bullet: true, breakLine: i < items.length - 1, paraSpaceAfter: 6 }, t.options || {}, o) };
});
function arrow(s, x1, y1, x2, y2, o = {}) {
  const x = Math.min(x1, x2), y = Math.min(y1, y2);
  const w = Math.max(Math.abs(x2 - x1), 0.001), h = Math.max(Math.abs(y2 - y1), 0.001);
  s.addShape(pres.shapes.LINE, { x, y, w, h, flipH: x2 < x1, flipV: y2 < y1, line: { color: o.color || HX.accent4, width: o.width || 1.75, endArrowType: "triangle" } });
}
const SPEAKER_COL = { Naimish: C.accent5, Jay: C.accent2, Shreel: C.accent1, Daksh: C.accent3 };
// speaker pill in the top-right corner: who talks and when
function say(s, no) {
  const seg = SCRIPT.find((g) => g.slide === no);
  s.addNotes(`${seg.speaker} (${seg.start}-${seg.end})\n\n` + seg.lines.map((l) => `[${l.show}]\n${l.say}`).join("\n\n"));
}
const hdr = (r) => r.map((t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: C.text2 } } }));
const tbl = (s, rows, o) => s.addTable([hdr(rows[0])].concat(rows.slice(1)), Object.assign({ fontSize: 13, color: C.text1, border: { type: "solid", pt: 0.5, color: "C9D6D9" }, valign: "middle" }, o));
const chartBase = (o) => Object.assign({
  barDir: "col", barGrouping: "clustered",
  catAxisLabelColor: HX.dk1, valAxisLabelColor: HX.accent4, catAxisLabelFontFace: "+mn-lt", valAxisLabelFontFace: "+mn-lt",
  dataLabelFontFace: "+mn-lt", legendFontFace: "+mn-lt", titleFontFace: "+mn-lt",
  catAxisLabelFontSize: 12, valAxisLabelFontSize: 11, dataLabelFontSize: 11, dataLabelColor: HX.dk1,
  valGridLine: { color: "DDE5E7", size: 0.5 }, catGridLine: { style: "none" },
  showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "0.0",
  showLegend: true, legendPos: "b", legendFontSize: 12, showTitle: true, titleFontSize: 14, titleColor: HX.dk2,
}, o);
// a terminal-looking card
function terminal(s, x, y, w, h, lines, name) {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.06, fill: { color: "1C2B33" }, line: { type: "none" }, objectName: name });
  tx(s, lines.map((l, i) => ({ text: l.t, options: { color: l.c || "D7E6E8", bold: !!l.b, breakLine: i < lines.length - 1 } })),
    { x: x + 0.2, y: y + 0.15, w: w - 0.4, h: h - 0.3, fontFace: "Courier New", fontSize: 13, margin: 0 });
}
const G = "7FD1B9", Y = "F2C879", R = "F08A8F"; // terminal accent colours

// =====================================================================
// The 11 slides shown in the recording; script and notes: final_demo_script.json
// =====================================================================
pres.addSection({ title: "Recording" });

// 1. Title -------------------------------------------------------------
let s = pres.addSlide({ masterName: "TITLE_DARK", sectionTitle: "Recording" });
s.addText("Living Patient Evidence Summary", { placeholder: "title" });
s.addText([
  { text: "Leak-free multi-task graph learning from EHRs across four datasets", options: { breakLine: true } },
  { text: " ", options: { fontSize: 10, breakLine: true } },
  { text: "Dakshkumar Patel · Shreel Patel · Jay Patel · Naimish Shiyani", options: { breakLine: true } },
  { text: "CSE 576 Topics in NLP · Fall 2026 · Instructor: Dr. Vivek Gupta · Mentor: Tejas Anvekar", options: { fontSize: 14, breakLine: true } },
  { text: REPO, options: { fontSize: 14, color: "7FD1B9" } },
], { placeholder: "body" });
say(s, 1);

// 2. Problem -----------------------------------------------------------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Recording" });
s.addText("Scattered records, hidden leaks", { placeholder: "title" });
const srcs = ["Diagnoses", "Procedures", "Prescriptions", "Lab tests", "Many visits"];
srcs.forEach((t, i) => {
  card(s, 0.6, 1.5 + i * 0.85, 2.6, 0.65, C.background2, "source " + t);
  tx(s, t, { x: 0.6, y: 1.5 + i * 0.85, w: 2.6, h: 0.65, fontSize: 15, bold: true, color: C.text2, align: "center", valign: "middle", margin: 0 });
  arrow(s, 3.3, 1.82 + i * 0.85, 4.35, 3.55);
});
s.addShape(pres.shapes.OVAL, { x: 4.45, y: 2.55, w: 2.0, h: 2.0, fill: { color: C.text2 }, line: { type: "none" }, objectName: "graph hub" });
tx(s, [{ text: "One patient graph", options: { bold: true, breakLine: true } }, { text: "multi-task model", options: { fontSize: 12 } }], { x: 4.45, y: 2.55, w: 2.0, h: 2.0, fontSize: 15, color: C.background1, align: "center", valign: "middle", margin: 0 });
const tasks = ["Mortality at next admission", "Readmission", "Length of stay", "Drug recommendation"];
tasks.forEach((t, i) => {
  arrow(s, 6.55, 3.55, 7.15, 1.95 + i * 0.95);
  card(s, 7.25, 1.6 + i * 0.95, 2.6, 0.7, C.accent1, "task " + t);
  tx(s, t, { x: 7.25, y: 1.6 + i * 0.95, w: 2.6, h: 0.7, fontSize: 14, bold: true, color: C.background1, align: "center", valign: "middle", margin: 0 });
});
card(s, 10.15, 1.5, 2.6, 4.05, "FBEDEE", "leak warning");
tx(s, [
  { text: "The catch", options: { bold: true, fontSize: 17, color: C.accent3, breakLine: true } },
  { text: " ", options: { fontSize: 6, breakLine: true } },
  { text: "If the graph lets future or test-set information reach a prediction, scores look better than they really are.", options: { breakLine: true } },
  { text: " ", options: { fontSize: 6, breakLine: true } },
  { text: "Our question: how good are these models once that is impossible?", options: { bold: true } },
], { x: 10.35, y: 1.65, w: 2.2, h: 3.8, fontSize: 14, margin: 0 });
tx(s, "Graph models (GRAM, GraphCare, MulT-EHR, MiGHT-EHR) join these sources, but treat time only as the order of visits.", { x: 0.6, y: 5.95, w: 12.1, h: 0.6, fontSize: 14, italic: true, color: C.accent4, margin: 0 });
say(s, 2);

// 3. Data ---------------------------------------------------------------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Recording" });
s.addText("Four datasets, three countries", { placeholder: "title" });
tbl(s, [
  ["Dataset", "Setting", "Admissions", "Role"],
  ["MIMIC-IV 3.1", "Boston hospital, 2008–2019", "546,028", "Train + test"],
  ["MIMIC-III 1.4", "Same hospital ICU, 2001–2012", "50,765", "Zero-shot test"],
  ["INSPIRE", "Seoul surgical hospital", "126,673", "Zero-shot + joint"],
  ["HiRID", "Swiss ICU", "33,905 stays", "Joint training"],
], { x: 0.6, y: 1.5, w: 7.6, colW: [1.7, 2.9, 1.4, 1.6], rowH: 0.55 });
const dfacts = [
  ["757,371", "visits in one combined graph"],
  ["ICD → CCS", "codes mapped to shared categories; drugs by generic name; 16 lab tests unit-aligned"],
  ["80 / 10 / 10", "split by patient: nobody appears in both training and test"],
];
dfacts.forEach(([big, lab], i) => {
  card(s, 8.6, 1.5 + i * 1.6, 4.15, 1.4, C.background2, "data fact " + i);
  tx(s, big, { x: 8.8, y: 1.6 + i * 1.6, w: 3.8, h: 0.55, fontSize: 24, bold: true, color: C.accent2, fontFace: "Cambria", margin: 0 });
  tx(s, lab, { x: 8.8, y: 2.15 + i * 1.6, w: 3.8, h: 0.7, fontSize: 13, margin: 0 });
});
tx(s, "All four are credentialed PhysioNet datasets. Patient-level data never leaves ASU's Sol cluster; the repository holds code and aggregate results only.", { x: 0.6, y: 4.95, w: 7.6, h: 0.9, fontSize: 14, italic: true, color: C.accent4, margin: 0 });
say(s, 3);

// 4. What we built ------------------------------------------------------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Recording" });
s.addText("What we built, step by step", { placeholder: "title" });
const steps = [
  ["1", "Replicate", "MiGHT-EHR rebuilt from its equations; cohort, nodes and edges match the paper exactly", "src/step1–5, train.py"],
  ["2", "Audit leaks", "6 leakage routes found and closed: the leak-free v1 baseline", "src/evaluate.py"],
  ["3", "v2 model", "Labs, visit history, clean drug labels, new graph", "src/newmodel/"],
  ["4", "Test & explain", "11 ablations, no-graph and GNN baselines, zero-shot hospitals, readmission study", "results_summary/, experiments/"],
  ["5", "Graph v3", "One graph, 4 datasets, per-task time cutoffs, 44 checks, 5-task model", "src/combined_graph_v3/, combined_train_v3/"],
];
const sw = 12.1 / 5;
steps.forEach(([num, head, body, path], i) => {
  const x = 0.6 + i * sw, cx = x + sw / 2;
  if (i < steps.length - 1) arrow(s, cx + 0.45, 1.95, cx + sw - 0.45, 1.95);
  s.addShape(pres.shapes.OVAL, { x: cx - 0.4, y: 1.55, w: 0.8, h: 0.8, fill: { color: C.accent1 }, line: { type: "none" }, objectName: "step " + num });
  tx(s, num, { x: cx - 0.4, y: 1.55, w: 0.8, h: 0.8, fontSize: 22, bold: true, color: C.background1, align: "center", valign: "middle", margin: 0 });
  tx(s, head, { x: x + 0.1, y: 2.55, w: sw - 0.2, h: 0.45, fontSize: 17, bold: true, color: C.text2, align: "center", margin: 0 });
  tx(s, body, { x: x + 0.15, y: 3.05, w: sw - 0.3, h: 1.6, fontSize: 14, align: "center", margin: 0 });
  card(s, x + 0.12, 4.8, sw - 0.24, 0.85, "1C2B33", "path " + num);
  tx(s, path, { x: x + 0.17, y: 4.8, w: sw - 0.34, h: 0.85, fontSize: 11, fontFace: "Courier New", color: "7FD1B9", align: "center", valign: "middle", margin: 0 });
});
tx(s, "Stack: PyTorch 2.4 + DGL heterographs, relation-aware graph transformer (HGT/HAN style), DB-MTL multi-task training, one A100 on ASU Sol.", { x: 0.6, y: 5.95, w: 12.1, h: 0.6, fontSize: 14, italic: true, color: C.accent4, margin: 0 });
say(s, 4);

// 5. Demo 1: repository ------------------------------------------------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Recording" });
s.addText("Demo 1 · The repository", { placeholder: "title" });
tbl(s, [
  ["Folder", "What it holds"],
  ["src/step1–5, train.py, evaluate.py", "v1: MiGHT-EHR replication (faithful and leak-free)"],
  ["src/newmodel/", "v2 model, ablations, no-graph and GNN baselines"],
  ["src/external/, src/mimic3/", "zero-shot tests on MIMIC-III and INSPIRE"],
  ["src/combined_graph_v3/", "four-dataset graph + 44 validation checks"],
  ["src/combined_train_v3/", "joint five-task training, one-time test evaluation"],
  ["experiments/readmission_v3/", "readmission label audit and discharge adapter"],
  ["results_summary/", "aggregate results only (no patient data)"],
], { x: 0.6, y: 1.5, w: 8.4, colW: [3.5, 4.9], rowH: 0.52, fontSize: 13 });
card(s, 9.3, 1.5, 3.45, 4.2, C.background2, "switch note");
tx(s, [
  { text: "Public repository", options: { bold: true, color: C.text2, fontSize: 17, breakLine: true } },
  { text: " ", options: { fontSize: 6, breakLine: true } },
  { text: REPO, options: { fontFace: "Courier New", fontSize: 12, color: C.accent1, breakLine: true } },
  { text: " ", options: { fontSize: 6, breakLine: true } },
  { text: "README: setup, data access, pipeline order and how to reproduce every result. MIT license.", options: { fontSize: 14 } },
], { x: 9.5, y: 1.65, w: 3.05, h: 3.9, margin: 0 });
say(s, 5);

// 6. Demo 2: leakage -----------------------------------------------------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Recording" });
s.addText("Demo 2 · With and without leaks", { placeholder: "title" });
terminal(s, 0.6, 1.45, 6.3, 2.75, [
  { t: "$ python src/evaluate.py --mode faithful", c: Y },
  { t: "faithful: best epoch 195 | n=27,699" },
  { t: "ours (faithful)  mort_auroc 90.26  mort_aupr 29.01", c: R, b: true },
  { t: "" },
  { t: "$ python src/evaluate.py --mode leakfree", c: Y },
  { t: "leakfree: best epoch 70 | n=27,732" },
  { t: "ours (leakfree)  mort_auroc 77.20  mort_aupr  8.41", c: G, b: true },
], "terminal eval");
s.addChart(pres.charts.BAR, [
  { name: "Faithful (paper protocol)", labels: ["Mortality", "Readmission", "Length of stay", "Drug rec.", "Mean"], values: [90.26, 67.02, 83.28, 98.27, 84.71] },
  { name: "Leak-free", labels: ["Mortality", "Readmission", "Length of stay", "Drug rec.", "Mean"], values: [77.2, 63.36, 78.31, 94.85, 78.43] },
], chartBase({ x: 7.1, y: 1.4, w: 5.65, h: 3.0, chartColors: [HX.accent3, HX.accent1], valAxisMinVal: 50, valAxisMaxVal: 105, title: "Test AUROC (%), MIMIC-IV", dataLabelFontSize: 10 }));
const leaks = ["Visit linked to its own drugs (= labels)", "Visit → patient → future admission", "TransE trained on future + test edges", "Co-occurrence counted on test visits", "Visit-level split: 75.8% of test patients seen", "Checkpoint chosen on the test set"];
leaks.forEach((l, i) => {
  const x = 0.6 + (i % 3) * 4.07, y = 4.6 + Math.floor(i / 3) * 0.95;
  card(s, x, y, 3.9, 0.8, "FBEDEE", "leak " + i);
  s.addShape(pres.shapes.OVAL, { x: x + 0.12, y: y + 0.17, w: 0.46, h: 0.46, fill: { color: C.accent3 }, line: { type: "none" } });
  tx(s, String(i + 1), { x: x + 0.12, y: y + 0.17, w: 0.46, h: 0.46, fontSize: 14, bold: true, color: C.background1, align: "center", valign: "middle", margin: 0 });
  tx(s, l, { x: x + 0.7, y, w: 3.1, h: 0.8, fontSize: 13, valign: "middle", margin: 0 });
});
say(s, 6);

// 7. Demo 3: validation -----------------------------------------------------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Recording" });
s.addText("Demo 3 · Leakage made testable", { placeholder: "title" });
terminal(s, 0.6, 1.45, 6.6, 2.3, [
  { t: "$ grep -oE '...' logs/combined_graph_v3/v3_validate_2676055.out", c: Y },
  { t: "PASS functional invariance", c: G, b: true },
  { t: "\"max_change\": 0.0" },
  { t: "\"max_change\": 0.0" },
  { t: "44/44 checks passed", c: G, b: true },
], "terminal validate");
card(s, 7.5, 1.45, 5.25, 4.9, C.background2, "invariance steps");
tx(s, [
  { text: "The invariance test (validate_v3.py, lines 213–229)", options: { bold: true, color: C.text2, fontSize: 16, breakLine: true } },
  { text: " ", options: { fontSize: 6, breakLine: true } },
].concat(bullets([
  "Take a real training batch and run the model once",
  "Replace every future visit, every held-out visit and every masked feature with random noise",
  "Run the model again on the same targets",
  { text: "Largest change in any prediction: 0.0", options: { bold: true, color: C.accent1 } },
])), { x: 7.7, y: 1.6, w: 4.85, h: 4.6, fontSize: 15, margin: 0 });
const cut = [["Discharge", "mortality, readmission, drugs"], ["Admission", "length of stay"], ["ICU + 24 h", "ICU length of stay"]];
tx(s, "Each task sees the graph only up to its own prediction time:", { x: 0.6, y: 4.0, w: 6.6, h: 0.4, fontSize: 14, bold: true, color: C.text2, margin: 0 });
cut.forEach(([a, b], i) => {
  card(s, 0.6 + i * 2.25, 4.5, 2.1, 1.85, C.background2, "cutoff " + a);
  tx(s, [{ text: a, options: { bold: true, fontSize: 16, color: C.accent2, breakLine: true } }, { text: b, options: { fontSize: 13 } }], { x: 0.7 + i * 2.25, y: 4.6, w: 1.9, h: 1.65, align: "center", valign: "middle", margin: 0 });
});
say(s, 7);

// 8. v2 results ---------------------------------------------------------------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Recording" });
s.addText("v2: better, and we know why", { placeholder: "title" });
s.addChart(pres.charts.BAR, [
  { name: "Mean AUROC (%)", labels: ["v1 leak-free", "v2 (3 seeds)", "MLP, no graph", "GraphSAGE", "GAT"], values: [78.43, 81.47, 81.44, 81.76, 81.74] },
], chartBase({ x: 0.6, y: 1.4, w: 6.6, h: 4.9, chartColors: [HX.accent4, HX.accent1, HX.accent2, HX.accent5, HX.accent5], valAxisMinVal: 75, valAxisMaxVal: 83, title: "Mean AUROC over 4 tasks, same MIMIC-IV test visits", showLegend: false, dataLabelFormatCode: "0.00" }));
const v2f = [
  ["+3.1", "mean AUROC over the leak-free baseline; better on all 4 tasks (±0.08 over 3 seeds)", C.accent1],
  ["Labs", "the biggest single source of the gain (−1.15 when removed); visit history next", C.accent2],
  ["≈ tie", "a model with no graph, given the same inputs, matches v2; the graph helps drug recommendation", C.accent5],
];
v2f.forEach(([big, lab, col], i) => {
  card(s, 7.5, 1.45 + i * 1.65, 5.25, 1.45, C.background2, "v2 fact " + i);
  tx(s, big, { x: 7.7, y: 1.5 + i * 1.65, w: 1.6, h: 1.35, fontSize: 28, bold: true, color: col, fontFace: "Cambria", valign: "middle", margin: 0 });
  tx(s, lab, { x: 9.35, y: 1.5 + i * 1.65, w: 3.25, h: 1.35, fontSize: 14, valign: "middle", margin: 0 });
});
tx(s, "GNN baselines: 1 seed each (more seeds in progress).", { x: 0.6, y: 6.4, w: 6.6, h: 0.35, fontSize: 12, italic: true, color: C.accent4, margin: 0 });
say(s, 8);

// 9. Readmission -----------------------------------------------------------------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Recording" });
s.addText("Readmission: model vs. label", { placeholder: "title" });
s.addChart(pres.charts.BAR, [
  { name: "Paper's label (15 d from admission)", labels: ["<1 d", "1–3 d", "3–7 d", "7–14 d", "14–15 d", "≥15 d"], values: [16.82, 16.38, 16.66, 11.7, 0.85, 0.01] },
  { name: "Counted from discharge", labels: ["<1 d", "1–3 d", "3–7 d", "7–14 d", "14–15 d", "≥15 d"], values: [17.79, 18.41, 22.45, 27.87, 29.96, 34.14] },
], chartBase({ x: 0.6, y: 1.4, w: 7.0, h: 5.0, chartColors: [HX.accent3, HX.accent1], valAxisMinVal: 0, valAxisMaxVal: 40, title: "% readmitted within 15 days, by length of the current stay", dataLabelFontSize: 10 }));
const rf = [
  ["67.3 → 71.4", "readmission AUROC with the discharge adapter (3 seeds, +4.1, 95% CI +3.3 to +4.8)", C.accent1],
  ["0 %", "a stay of 15+ days can never be positive under the paper's label, so it rewards knowing the stay's length", C.accent3],
  ["+0.6", "the same adapter's gain on a clinical 30-day label counted from discharge", C.accent2],
];
rf.forEach(([big, lab, col], i) => {
  card(s, 7.9, 1.45 + i * 1.65, 4.85, 1.45, C.background2, "readm fact " + i);
  tx(s, big, { x: 8.1, y: 1.5 + i * 1.65, w: 4.5, h: 0.55, fontSize: 24, bold: true, color: col, fontFace: "Cambria", margin: 0 });
  tx(s, lab, { x: 8.1, y: 2.05 + i * 1.65, w: 4.5, h: 0.8, fontSize: 13, margin: 0 });
});
say(s, 9);

// 10. External + v3 ------------------------------------------------------------------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Recording" });
s.addText("New hospitals, one joint model", { placeholder: "title" });
s.addChart(pres.charts.BAR, [
  { name: "v2 graph model", labels: ["MIMIC-IV", "MIMIC-III", "INSPIRE"], values: [80.7, 77.4, 65.3] },
  { name: "MLP, no graph", labels: ["MIMIC-IV", "MIMIC-III", "INSPIRE"], values: [80.3, 77.6, 61.9] },
], chartBase({ x: 0.6, y: 1.4, w: 6.0, h: 4.9, chartColors: [HX.accent1, HX.accent2], valAxisMinVal: 50, valAxisMaxVal: 85, title: "Zero-shot mean AUROC (%), trained on MIMIC-IV only" }));
card(s, 6.9, 1.45, 5.85, 2.2, C.background2, "inspire note");
tx(s, [
  { text: "Why INSPIRE drops", options: { bold: true, color: C.text2, fontSize: 16, breakLine: true } },
  { text: "89% of its quick readmissions are planned eye surgery (second cataract), not a sign of trouble. The graph beats no-graph by 3.4 here (seed ranges overlap).", options: { fontSize: 14 } },
], { x: 7.1, y: 1.6, w: 5.45, h: 1.95, margin: 0 });
card(s, 6.9, 3.85, 5.85, 2.5, C.text2, "v3 note");
tx(s, [
  { text: "Four-dataset model (v3), test read once", options: { bold: true, fontSize: 16, breakLine: true } },
  { text: "MIMIC-IV mortality: 0.808 vs v2's 0.802 on the same 27,444 admissions (a tie). Drug ranking is worse than v2: training drugs alone gives 0.664 vs 0.535 micro-F1.", options: { fontSize: 14 } },
], { x: 7.1, y: 4.0, w: 5.45, h: 2.2, color: C.background1, margin: 0 });
say(s, 10);

// 11. Completed vs in progress --------------------------------------------------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Recording" });
s.addText("Completed, in progress, and the lesson", { placeholder: "title" });
const cols = [
  ["Completed", C.accent1, ["Exact MiGHT-EHR replication", "Six-leak audit + leak-free protocol", "v2, 11 ablations, no-graph and GNN baselines", "Zero-shot on MIMIC-III and INSPIRE", "Readmission adapter + label audit", "Four-dataset graph, 44 checks, one-time test"]],
  ["In progress", C.accent2, ["Test read for corrected protocol v3 (validation done: mortality 0.762 → 0.797)", "More seeds: GNN baselines, drug-only control", "Separately trained drug head"]],
  ["Not built", C.accent4, ["Symptoms from clinical notes", "Event-level availability times"]],
];
cols.forEach(([h, col, items], i) => {
  const x = 0.6 + i * 4.1;
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y: 1.45, w: 3.9, h: 0.6, rectRadius: 0.08, fill: { color: col }, line: { type: "none" }, objectName: "col head " + h });
  tx(s, h, { x, y: 1.45, w: 3.9, h: 0.6, fontSize: 17, bold: true, color: C.background1, align: "center", valign: "middle", margin: 0 });
  card(s, x, 2.15, 3.9, 3.2, C.background2, "col body " + h);
  tx(s, bullets(items, { fontSize: 14 }), { x: x + 0.15, y: 2.3, w: 3.6, h: 2.95, margin: 0 });
});
card(s, 0.6, 5.55, 12.1, 1.15, C.text2, "lesson");
tx(s, [
  { text: "Check the protocol before the model: ", options: { bold: true } },
  { text: "closing six leaks moved results by 6.3 points; our biggest architecture change moved them by 0.24.  " },
  { text: REPO, options: { color: "7FD1B9", fontFace: "Courier New" } },
], { x: 0.85, y: 5.6, w: 11.6, h: 1.05, fontSize: 16, color: C.background1, valign: "middle", margin: 0 });
say(s, 11);

(async () => {
  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("wrote", OUT);
})();
