// Simple 10-slide overview of the method (white background, black/grey text, one blue accent).
const pptxgen = require("pptxgenjs");
const OUT = process.argv[2];
const BLUE = "1F3864", BLACK = "222222", GREY = "666666", LIGHT = "F2F2F2", LINE = "BFBFBF";
const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5
pres.title = "Leak-free graph learning on EHR: method overview";
pres.theme = { headFontFace: "Calibri", bodyFontFace: "Calibri" };
pres.defineSlideMaster({
  title: "PLAIN", background: { color: "FFFFFF" },
  objects: [
    { line: { x: 0.6, y: 1.2, w: 12.1, h: 0, line: { color: BLUE, width: 1.5 } } },
    { text: { text: "Leak-free graph learning on EHR", options: { x: 0.6, y: 7.0, w: 6, h: 0.3, fontSize: 10, color: GREY } } },
  ],
  slideNumber: { x: 12.2, y: 7.0, w: 0.6, h: 0.3, fontSize: 10, color: GREY, align: "right" },
});
const add = (t) => { const s = pres.addSlide({ masterName: "PLAIN" }); s.addText(t, { x: 0.6, y: 0.35, w: 12.1, h: 0.8, fontSize: 30, bold: true, color: BLACK, valign: "middle", margin: 0 }); return s; };
const tx = (s, t, o) => s.addText(t, Object.assign({ fontSize: 16, color: BLACK, valign: "top", margin: 0 }, o));
const bl = (items, fs = 16) => items.map((t, i) => ({ text: t, options: { bullet: true, fontSize: fs, breakLine: i < items.length - 1, paraSpaceAfter: 8 } }));
const box = (s, x, y, w, h) => s.addShape(pres.shapes.RECTANGLE, { x, y, w, h, fill: { color: LIGHT }, line: { color: LINE, width: 0.75 } });
const hdr = (r) => r.map((t) => ({ text: t, options: { bold: true, color: "FFFFFF", fill: { color: BLUE } } }));
const tbl = (s, rows, o) => s.addTable([hdr(rows[0])].concat(rows.slice(1)), Object.assign({ fontSize: 15, color: BLACK, border: { type: "solid", pt: 0.75, color: LINE }, valign: "middle", align: "center" }, o));
const bigNum = (s, x, y, w, num, label) => { box(s, x, y, w, 1.9); tx(s, num, { x: x + 0.2, y: y + 0.15, w: w - 0.4, h: 0.8, fontSize: 34, bold: true, color: BLUE }); tx(s, label, { x: x + 0.2, y: y + 0.95, w: w - 0.4, h: 0.9, fontSize: 14, color: BLACK }); };

// 1. Title
let s = pres.addSlide({ background: { color: "FFFFFF" } });
s.addShape(pres.shapes.LINE, { x: 0.8, y: 4.0, w: 11.7, h: 0, line: { color: BLUE, width: 2 } });
tx(s, "Leak-free graph learning on electronic health records", { x: 0.8, y: 1.9, w: 11.7, h: 2.0, fontSize: 40, bold: true, valign: "bottom" });
tx(s, "One method for many clinical prediction tasks, across hospitals and countries", { x: 0.8, y: 4.2, w: 11.7, h: 0.6, fontSize: 20, color: GREY });
tx(s, "LPES · CSE 576 · December 2026", { x: 0.8, y: 5.0, w: 11.7, h: 0.5, fontSize: 16, color: GREY });
s.addNotes("This deck summarises what we built: a leak-free, graph-based way to learn from hospital records that works for many prediction tasks and across datasets from three countries.");

// 2. The challenge
s = add("The challenge: EHR models rarely travel");
tx(s, bl([
  "Every hospital records diagnoses, procedures, drugs, labs and visits, but with different coding systems, languages and drug formularies",
  "Most published EHR models are built for one dataset and one task",
  "Evaluation shortcuts (data leaks) make many reported scores look better than they are",
  "Our goal: one accurate, leak-free method that works on any EHR dataset and for any prediction task",
], 18), { x: 0.6, y: 1.5, w: 7.6, h: 5.2 });
bigNum(s, 8.7, 1.6, 4.0, "4 datasets", "from the USA, South Korea and Switzerland in one model");
bigNum(s, 8.7, 3.8, 4.0, "757,371", "hospital visits in one leak-free patient graph");
s.addNotes("The problem we set out to solve: EHR data is rich but fragmented, and most models are tied to one dataset and one task. We built a method that is accurate, leak-free by design, and works across hospitals and tasks.");

// 3. What we built
s = add("What we built");
const steps = [
  ["1. Starting point", "Reproduced MiGHT-EHR, a published graph method, and made its evaluation leak-free"],
  ["2. Better model", "Richer patient information, a new graph design and a relation-aware graph transformer"],
  ["3. All datasets", "One graph over MIMIC-IV, MIMIC-III, INSPIRE and HiRID with shared codes, drugs and labs"],
  ["4. Many tasks", "Mortality, readmission, length of stay, drug recommendation and ICU stay from one model"],
];
steps.forEach(([h, b], i) => {
  const x = 0.6 + i * 3.1;
  box(s, x, 1.6, 2.85, 3.0);
  tx(s, h, { x: x + 0.2, y: 1.8, w: 2.45, h: 0.5, fontSize: 20, bold: true, color: BLUE });
  tx(s, b, { x: x + 0.2, y: 2.45, w: 2.45, h: 2.0, fontSize: 15 });
  if (i < 3) s.addShape(pres.shapes.LINE, { x: x + 2.88, y: 3.1, w: 0.19, h: 0, line: { color: GREY, width: 1.5, endArrowType: "triangle" } });
});
tx(s, bl([
  "757,371 hospital visits in one graph, 10 node types, 44 relation types, 44 of 44 automated leak and integrity checks passed",
  "Every result: 3 random seeds, model choices frozen before the test set is read, test read once",
], 16), { x: 0.6, y: 5.0, w: 12.1, h: 1.6 });
s.addNotes("The replication was only the starting point: it gave us a fair baseline (78.4 mean AUROC once six evaluation leaks were removed). Most of the work went into stages 2-4: a better model, one graph that merges MIMIC-IV and MIMIC-III (USA), INSPIRE (Seoul National University Hospital, South Korea) and HiRID (Bern, Switzerland), and one model trained for several tasks at once.");

// 4. How the method works
s = add("How the method works");
const comps = [
  ["Patient graph", "Visits linked in time to diagnoses, procedures, drugs and labs; shared medical concepts connect similar patients"],
  ["Leak-free task views", "For each task, the graph only shows what is known at prediction time: the outcome and the future are hidden"],
  ["Graph transformer", "Relation-aware attention reads each patient's visit history and related concepts"],
  ["Task heads", "One shared patient representation, one small head per task (risk, length of stay, drug list)"],
];
comps.forEach(([h, b], i) => {
  const y = 1.5 + i * 1.3;
  s.addShape(pres.shapes.RECTANGLE, { x: 0.6, y, w: 3.4, h: 1.05, fill: { color: BLUE }, line: { type: "none" } });
  tx(s, h, { x: 0.7, y, w: 3.2, h: 1.05, fontSize: 19, bold: true, color: "FFFFFF", valign: "middle", align: "center" });
  tx(s, b, { x: 4.3, y, w: 8.4, h: 1.05, fontSize: 17, valign: "middle" });
  if (i < 3) s.addShape(pres.shapes.LINE, { x: 2.3, y: y + 1.07, w: 0, h: 0.2, line: { color: GREY, width: 1.5, endArrowType: "triangle" } });
});
s.addNotes("The key design choice is the task view: a declared prediction time per task, the relations hidden for the target visit, and the features masked. The loader enforces it on every batch, so leakage is prevented by construction rather than by hand.");

// 5. Results vs published method
s = add("Better than the published method, evaluated fairly");
tbl(s, [
  ["Task (test AUROC %)", "MiGHT-EHR", "Our method", "Gain"],
  ["In-hospital mortality, next visit", "77.2", "80.2", "+3.0"],
  ["Readmission within 15 days", "63.4", "67.6", "+4.3"],
  ["Length of stay", "78.3", "82.0", "+3.7"],
  ["Drug recommendation", "94.9", "96.1", "+1.2"],
  [{ text: "Mean AUROC", options: { bold: true } }, { text: "78.4", options: { bold: true } }, { text: "81.5", options: { bold: true, color: BLUE } }, { text: "+3.0", options: { bold: true, color: BLUE } }],
], { x: 0.6, y: 1.5, w: 8.2, colW: [3.4, 1.8, 1.5, 1.5], rowH: 0.6 });
bigNum(s, 9.2, 1.5, 3.5, "+3.0", "mean AUROC over the published method on the same test patients");
bigNum(s, 9.2, 3.65, 3.5, "4 of 4", "tasks improved, every gain statistically significant");
tx(s, "MIMIC-IV test set. MiGHT-EHR (our leak-free starting point) and our method use the same patients and labels. Our method: mean of 3 seeds (± 0.08).", { x: 0.6, y: 5.6, w: 12.1, h: 0.6, fontSize: 14, color: GREY });
s.addNotes("Gains per task are measured on identical test visits with paired bootstrap tests; all four are significant. The comparison is against MiGHT-EHR run under the same honest protocol.");

// 6. Four-dataset model
s = add("One model, four datasets: stronger still");
tbl(s, [
  ["Same test patients", "Single-dataset model", "Four-dataset model", "Difference"],
  ["Mortality AUROC (27,444 admissions)", "0.802", "0.813", "+1.1 (significant)"],
  ["Drug recommendation, AP per visit", "0.627", "0.734", "+10.7"],
  ["Drug recommendation, AUROC per visit", "0.959", "0.974", "+1.5"],
], { x: 0.6, y: 1.5, w: 12.1, colW: [4.3, 2.7, 2.7, 2.4], rowH: 0.65 });
tx(s, bl([
  "Learning from several hospitals at once improves prediction on each of them",
  "Mortality: 95% confidence interval +0.4 to +1.8 points; every seed improves on its own",
  "Drug recommendation is trained as its own head on the shared graph, which gives the largest gain",
], 17), { x: 0.6, y: 4.4, w: 12.1, h: 2.3 });
s.addNotes("Test set read once with selections frozen in advance. Mortality compared on identical admissions with a paired patient-level bootstrap. The drug comparison uses the 465 drug classes both models predict.");

// 7. Why our method is better
s = add("Why our method is better");
const why = [
  ["Honest by design", "Prediction-time rules are part of the data loader, so leaks cannot slip in"],
  ["More accurate", "+3.0 mean AUROC over the published method; best mortality result on four-dataset training"],
  ["Multi-source", "Combines hospitals with different coding systems, languages and formularies"],
  ["Multi-task", "One shared patient representation serves many predictions at once"],
  ["Reproducible", "Three seeds, frozen choices, one test read, aggregate results published"],
  ["Flexible", "Works with different graph encoders; new tasks and datasets plug in without new code"],
];
why.forEach(([h, b], i) => {
  const c = i % 2, r = Math.floor(i / 2), x = 0.6 + c * 6.15, y = 1.5 + r * 1.75;
  box(s, x, y, 5.95, 1.55);
  tx(s, h, { x: x + 0.25, y: y + 0.2, w: 5.45, h: 0.45, fontSize: 19, bold: true, color: BLUE });
  tx(s, b, { x: x + 0.25, y: y + 0.7, w: 5.45, h: 0.8, fontSize: 15 });
});
s.addNotes("Six reasons, each backed by a result or a design feature in the repository.");

// 8. Extending to EHR around the world
s = add("Extending to hospitals around the world");
tbl(s, [
  ["Dataset", "Country", "Setting", "Role"],
  ["MIMIC-IV", "USA", "Hospital and ICU", "training and test"],
  ["MIMIC-III", "USA", "ICU, 2001-2012", "external test"],
  ["INSPIRE", "South Korea", "Surgical patients", "training and test"],
  ["HiRID", "Switzerland", "Intensive care", "training and test"],
], { x: 0.6, y: 1.5, w: 7.4, colW: [1.6, 1.6, 2.4, 1.8], rowH: 0.55, fontSize: 14 });
tx(s, [{ text: "How a new hospital joins", options: { bold: true, fontSize: 18, color: BLUE, breakLine: true } }].concat(bl([
  "Map diagnoses and procedures to shared code groups (ICD-9, ICD-10, local codes)",
  "Map drugs to the international ATC classes",
  "Map lab tests to shared names and units",
  "Add the visits to the graph; the same leak checks run automatically",
], 15)), { x: 8.4, y: 1.5, w: 4.3, h: 4.0 });
tx(s, "Example: mapping raised INSPIRE's diagnosis-code coverage from 10% to 97%. A model trained only on MIMIC-IV reaches 77.4 mean AUROC on MIMIC-III without retraining.", { x: 0.6, y: 4.6, w: 7.4, h: 1.2, fontSize: 15 });
s.addNotes("Because the graph is built on international standards (ICD, CCS groups, ATC drug classes), adding a new hospital is a mapping exercise, not a new model. We did this for a Korean and a Swiss dataset.");

// 9. One method, many tasks
s = add("One method, many task-specific problems");
tx(s, [{ text: "A new task is three lines of configuration:", options: { bold: true, fontSize: 18, color: BLUE, breakLine: true } }].concat(bl([
  "the label (what to predict)",
  "the prediction time (admission, 24 hours, discharge)",
  "what must be hidden (the outcome itself, anything recorded later)",
], 17)), { x: 0.6, y: 1.5, w: 5.6, h: 2.6 });
tx(s, "The same graph, encoder and leak checks are reused.", { x: 0.6, y: 4.2, w: 5.6, h: 0.5, fontSize: 16, color: GREY });
tbl(s, [
  ["Already built", "Fits the same recipe"],
  ["Mortality", "Sepsis onset"],
  ["Readmission", "Acute kidney injury"],
  ["Length of stay at admission", "ICU transfer"],
  ["Drug recommendation", "Adverse drug events"],
  ["ICU length of stay", "Cost and resource planning"],
], { x: 6.7, y: 1.5, w: 6.0, colW: [3.0, 3.0], rowH: 0.6, fontSize: 15 });
s.addNotes("Tasks are declared in task_views.json. Each view sets the label, the cutoff time, hidden relations and masked feature groups; the batcher enforces them. The right-hand column lists tasks that fit the same recipe.");

// 10. Why anyone can use it
s = add("Why anyone can use this method for their EHR task");
const fin = [
  ["Accurate", "Beats the published MiGHT-EHR method on all four tasks under fair evaluation"],
  ["Trustworthy", "Leak-free by construction: results hold up on unseen patients"],
  ["Global", "Already spans the USA, South Korea and Switzerland through standard codes"],
  ["Task-agnostic", "Any label and prediction time: declare it, train, evaluate"],
  ["Open", "Code, configurations and aggregate results are on GitHub"],
];
fin.forEach(([h, b], i) => {
  const y = 1.45 + i * 0.98;
  s.addShape(pres.shapes.RECTANGLE, { x: 0.6, y, w: 2.8, h: 0.82, fill: { color: BLUE }, line: { type: "none" } });
  tx(s, h, { x: 0.6, y, w: 2.8, h: 0.82, fontSize: 19, bold: true, color: "FFFFFF", align: "center", valign: "middle" });
  tx(s, b, { x: 3.7, y, w: 9.0, h: 0.82, fontSize: 18, valign: "middle" });
});
tx(s, "github.com/spate260-Patel/LPES", { x: 0.6, y: 6.4, w: 12.1, h: 0.4, fontSize: 14, color: GREY });
s.addNotes("Close: an accurate, honest and reusable recipe for EHR prediction that a hospital or research group can apply to its own data and its own task.");

pres.writeFile({ fileName: OUT }).then(() => console.log("wrote", OUT));
