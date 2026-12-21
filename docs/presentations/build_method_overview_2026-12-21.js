// Method overview deck, academic version (11 slides). Figures: figures/make_overview_figures.py (aggregate results only).
const pptxgen = require("pptxgenjs");
const path = require("path");
const OUT = process.argv[2];
const FIG = (f) => path.join(__dirname, "figures", f);
const BLUE = "1F3864", BLACK = "222222", GREY = "666666", LINE = "BFBFBF";
const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5
pres.title = "Leak-free heterogeneous graph learning for multi-task prediction across EHR datasets";
pres.theme = { headFontFace: "Calibri", bodyFontFace: "Calibri" };
pres.defineSlideMaster({
  title: "PLAIN", background: { color: "FFFFFF" },
  objects: [
    { line: { x: 0.6, y: 1.15, w: 12.1, h: 0, line: { color: LINE, width: 0.75 } } },
    { text: { text: "Team LPES · CSE 576, Arizona State University · December 2026", options: { x: 0.6, y: 7.0, w: 8, h: 0.3, fontSize: 10, color: GREY } } },
  ],
  slideNumber: { x: 12.2, y: 7.0, w: 0.6, h: 0.3, fontSize: 10, color: GREY, align: "right" },
});
const add = (t) => { const s = pres.addSlide({ masterName: "PLAIN" }); s.addText(t, { x: 0.6, y: 0.3, w: 12.1, h: 0.8, fontSize: 28, bold: true, color: BLUE, valign: "middle", margin: 0 }); return s; };
const tx = (s, t, o) => s.addText(t, Object.assign({ fontSize: 16, color: BLACK, valign: "top", margin: 0 }, o));
const bl = (items, fs = 16) => items.map((t, i) => ({ text: t, options: { bullet: { indent: 15 }, fontSize: fs, breakLine: i < items.length - 1, paraSpaceAfter: 7 } }));
const cap = (s, t, x, y, w) => tx(s, t, { x, y, w, h: 0.5, fontSize: 12, italic: true, color: GREY });
const hdr = (r) => r.map((t) => ({ text: t, options: { bold: true, color: BLACK, fill: { color: "E7E9EE" } } }));
const tbl = (s, rows, o) => s.addTable([hdr(rows[0])].concat(rows.slice(1)), Object.assign({ fontSize: 13, color: BLACK, border: { type: "solid", pt: 0.5, color: LINE }, valign: "middle" }, o));
// keep figure aspect ratio: give width, height from pixel size
const fs = require("fs");
const img = (s, f, x, y, w) => { const b = fs.readFileSync(FIG(f)); const ar = b.readUInt32BE(16) / b.readUInt32BE(20); s.addImage({ path: FIG(f), x, y, w, h: w / ar }); };

// 1. Title
let s = pres.addSlide({ background: { color: "FFFFFF" } });
tx(s, "Leak-free heterogeneous graph learning for multi-task prediction across EHR datasets", { x: 0.8, y: 1.6, w: 11.7, h: 1.9, fontSize: 36, bold: true, color: BLUE, valign: "bottom" });
s.addShape(pres.shapes.LINE, { x: 0.8, y: 3.7, w: 11.7, h: 0, line: { color: LINE, width: 1 } });
tx(s, "Shreel, Jay, Daksh, Naimish (Team LPES)", { x: 0.8, y: 3.95, w: 11.7, h: 0.5, fontSize: 20 });
tx(s, "CSE 576 · Arizona State University · December 2026", { x: 0.8, y: 4.5, w: 11.7, h: 0.5, fontSize: 16, color: GREY });
tx(s, "Datasets: MIMIC-IV, MIMIC-III (USA) · INSPIRE (South Korea) · HiRID (Switzerland)", { x: 0.8, y: 5.6, w: 11.7, h: 0.4, fontSize: 14, color: GREY });
s.addNotes("Hi everyone. This is our work on learning from electronic health records with graphs. We started from a published method, made its evaluation honest, then spent most of the semester making the model better and getting it to work across four hospital datasets from three countries.");

// 2. Motivation and research questions
s = add("Motivation and research questions");
tx(s, bl([
  "Hospital records are rich: diagnoses, procedures, prescriptions, lab results and a patient's earlier visits",
  "But every hospital codes them differently, and most models are trained and tested on a single dataset for a single task",
  "Graph models suit EHR well: patients, visits and medical concepts are naturally linked [1, 2]",
  "Their reported results, however, are only as good as the evaluation behind them",
], 17), { x: 0.6, y: 1.45, w: 6.2, h: 4.5 });
tx(s, [
  { text: "Research questions", options: { bold: true, fontSize: 18, color: BLUE, breakLine: true } },
  { text: "RQ1. ", options: { bold: true, fontSize: 16 } }, { text: "Under a leak-free protocol, can our model beat the leading published graph model on the same patients?", options: { fontSize: 16, breakLine: true } },
  { text: " ", options: { fontSize: 8, breakLine: true } },
  { text: "RQ2. ", options: { bold: true, fontSize: 16 } }, { text: "Does training one model on several hospital datasets improve prediction?", options: { fontSize: 16, breakLine: true } },
  { text: " ", options: { fontSize: 8, breakLine: true } },
  { text: "RQ3. ", options: { bold: true, fontSize: 16 } }, { text: "Does the approach carry over to unseen hospitals and to new prediction tasks?", options: { fontSize: 16 } },
], { x: 7.3, y: 1.45, w: 5.4, h: 4.2 });
s.addShape(pres.shapes.LINE, { x: 7.05, y: 1.5, w: 0, h: 4.0, line: { color: LINE, width: 0.75 } });
s.addNotes("Three questions drive the talk. First, is our model actually better than the published state of the art when both are evaluated fairly. Second, does pooling hospitals help. Third, can someone take this to their own hospital and their own task.");

// 3. Background and starting point
s = add("Background: where we started");
tx(s, bl([
  "Graph-based EHR models learn from links between visits and medical codes: GRAM [3], GCT [4], heterogeneous GNNs [5-8]",
  "MiGHT-EHR [1] is a recent multi-task graph transformer on MIMIC-IV [9] for mortality, readmission, length of stay and drug recommendation",
  "We re-implemented it from scratch; our copy reproduces its reported 84.7 mean AUROC",
  "Auditing the protocol, we found six ways information from the future or the test set reached the model",
  "Removing them gives 78.4: this leak-free number is the baseline we compare against",
], 16), { x: 0.6, y: 1.45, w: 6.4, h: 5.2 });
tbl(s, [
  ["Leakage route found", "Our fix"],
  ["Target visit sees its own drug labels", "Hide for target"],
  ["Patient node links to future visits", "Remove patient links"],
  ["Embeddings trained with test edges", "Train-only embeddings"],
  ["Co-occurrence statistics include test visits", "Train visits only"],
  ["Same patients in train and test", "Patient-level split"],
  ["Checkpoint chosen on the test set", "Validation only"],
], { x: 7.3, y: 1.45, w: 5.4, colW: [3.4, 2.0], rowH: 0.52, fontSize: 12 });
s.addNotes("We want to be fair to MiGHT-EHR: once the leaks are removed, it is a solid model and our implementation matches the paper on mortality, length of stay and drugs. 78.4 is the bar for everything that follows.");

// 4. Method
s = add("Method: one temporal graph, one view per task");
const stages = [["EHR sources", "4 datasets,\n3 countries"], ["Shared vocabulary", "ICD/CCS groups,\nATC drugs, labs"], ["Temporal graph", "visits + concepts,\n44 relation types"], ["Task view", "cutoff time,\nhidden relations"], ["Graph transformer", "relation-aware\nattention"], ["Task heads", "risk, LoS,\ndrug list"]];
const bw = 1.78, gap = 0.27;
stages.forEach(([h, b], i) => {
  const x = 0.6 + i * (bw + gap);
  s.addShape(pres.shapes.RECTANGLE, { x, y: 1.55, w: bw, h: 1.45, fill: { color: i === 3 ? "E7E9EE" : "FFFFFF" }, line: { color: BLUE, width: 1 } });
  tx(s, [{ text: h, options: { bold: true, fontSize: 14, color: BLUE, breakLine: true } }, { text: b, options: { fontSize: 12 } }], { x: x + 0.08, y: 1.62, w: bw - 0.16, h: 1.3, align: "center", valign: "middle" });
  if (i < stages.length - 1) s.addShape(pres.shapes.LINE, { x: x + bw + 0.02, y: 2.28, w: gap - 0.04, h: 0, line: { color: GREY, width: 1.25, endArrowType: "triangle" } });
});
cap(s, "Figure 1. Pipeline. The task view (shaded) is applied by the data loader on every batch, so a task cannot see information it should not have.", 0.6, 3.1, 12.1);
tx(s, [
  { text: "Task view. ", options: { bold: true } },
  { text: "For a target visit v, task τ declares a prediction time t_τ(v) (admission, 24 h, or discharge) and a set of hidden relations H_τ. The model sees only", options: { breakLine: true } },
], { x: 0.6, y: 3.75, w: 12.1, h: 0.75, fontSize: 16 });
tx(s, "G_τ(v)  =  { edges e of the patient's history : time(e) ≤ t_τ(v) }  \\  H_τ(v)", { x: 0.6, y: 4.5, w: 12.1, h: 0.5, fontSize: 18, fontFace: "Cambria Math", align: "center", color: BLUE });
tx(s, bl([
  "The patient's earlier visits are linked in time; shared concept nodes (diagnoses, drugs, labs) connect similar patients across hospitals",
  "One shared encoder produces a visit representation; each task adds a small head and is trained jointly or on its own",
], 15), { x: 0.6, y: 5.2, w: 12.1, h: 1.5 });
s.addNotes("The idea that makes everything else work is the task view. Instead of trusting each experiment to be careful, the loader enforces the cutoff and the hidden relations, and 44 automated checks confirm it on the built graph.");

// 5. Experimental setup
s = add("Experimental setup");
tbl(s, [
  ["Dataset", "Country", "Admissions", "Patients", "Use"],
  ["MIMIC-IV 3.1 [9]", "USA", "546,028", "223,452", "train / val / test"],
  ["INSPIRE [10]", "South Korea", "126,673", "99,886", "train / val / test"],
  ["HiRID [11]", "Switzerland", "33,905", "33,905", "train / val / test"],
  ["MIMIC-III [12]", "USA", "50,765", "38,551", "external test"],
], { x: 0.6, y: 1.45, w: 7.3, colW: [1.9, 1.35, 1.35, 1.2, 1.5], rowH: 0.5, align: "center" });
cap(s, "Table 1. Datasets in the combined graph (757,371 visits). MIMIC-III is only used to test transfer.", 0.6, 4.05, 7.3);
tx(s, [{ text: "Tasks and metrics", options: { bold: true, color: BLUE, fontSize: 17, breakLine: true } }].concat(bl([
  "Mortality and 15-day readmission (AUROC)",
  "Length of stay, 10 classes (AUROC, macro-F1)",
  "Drug recommendation, ATC-4 classes (AUROC, AP)",
], 15)), { x: 8.3, y: 1.45, w: 4.4, h: 2.3 });
tx(s, [{ text: "Protocol", options: { bold: true, color: BLUE, fontSize: 17, breakLine: true } }].concat(bl([
  "Patient-level 80/10/10 split",
  "3 seeds (612, 613, 614)",
  "Model choices frozen before the test set is read; test read once",
  "Paired patient-level bootstrap, 1,000 resamples",
], 15)), { x: 8.3, y: 3.85, w: 4.4, h: 2.9 });
s.addNotes("All comparisons are paired: same patients, same labels. When we say significant, we mean the 95% bootstrap interval excludes zero.");

// 6. RQ1
s = add("RQ1: our model beats MiGHT-EHR on every task");
img(s, "fig1_per_task.png", 0.6, 1.4, 7.4);
cap(s, "Figure 2. MIMIC-IV test AUROC on identical visits; leak-free MiGHT-EHR [1] vs our model (error bars: SD over 3 seeds).", 0.6, 5.85, 7.4);
tx(s, bl([
  "Mean AUROC 78.4 → 81.5 (± 0.08 over seeds)",
  "Gains on all four tasks, each significant in a paired bootstrap",
  "Largest on readmission (+4.3) and length of stay (+3.7)",
  "Drug recommendation, already strong, still improves (+1.2)",
], 16), { x: 8.4, y: 1.6, w: 4.3, h: 4.5 });
s.addNotes("This is the headline for RQ1. Same visits, same labels, same leak-free rules for both models. The differences are well outside seed noise.");

// 7. Analysis
s = add("What drives the improvement");
img(s, "fig2_ablation.png", 0.6, 1.4, 6.0);
img(s, "fig3_encoders.png", 6.9, 1.4, 5.8);
cap(s, "Figure 3. Removing feature groups one at a time (3 seeds each; grey band = seed noise).", 0.6, 4.65, 6.0);
cap(s, "Figure 4. The framework with different graph encoders (mean ± SD, 3 seeds); dashed: leak-free MiGHT-EHR.", 6.9, 4.95, 5.8);
tx(s, bl([
  "Clinical context matters most: labs, history and admission details account for most of the gain",
  "Every encoder we plugged into the framework lands at 81.2-81.8, about 3 points above the published model: the gain belongs to the framework, not one architecture",
], 15), { x: 0.6, y: 5.55, w: 12.1, h: 1.3 });
s.addNotes("Two analyses. On the left, ablations show which patient information the model relies on. On the right, we swapped the graph layer for four standard GNNs [5-8]; all of them stay well above the baseline, which tells us the data representation and the leak-free views are what carry the method.");

// 8. RQ2 mortality
s = add("RQ2: training on four datasets improves mortality prediction");
img(s, "fig4_mort_curves.png", 0.6, 1.4, 6.0);
img(s, "fig5_forest.png", 6.9, 1.55, 5.8);
cap(s, "Figure 5. Validation AUROC on MIMIC-IV (mean ± SD, 3 seeds). Anchoring checkpoint selection on MIMIC-IV picks epochs 7-8.", 0.6, 5.5, 6.0);
cap(s, "Figure 6. Test AUROC difference vs the single-dataset model on the same 27,444 admissions (608 deaths).", 6.9, 4.2, 5.8);
tx(s, bl([
  "Four-dataset model: 0.813 vs 0.802",
  "Interval excludes zero for the ensemble and for every seed",
], 15), { x: 6.9, y: 4.85, w: 5.8, h: 1.2 });
s.addNotes("Pooling datasets helps, but only once checkpoint selection is anchored on the target hospital. The forest plot is the paired test comparison: every row is to the right of zero.");

// 9. RQ2 drugs + RQ3 transfer
s = add("Drug recommendation, and transfer to an unseen hospital");
img(s, "fig6_drug.png", 0.6, 1.45, 5.9);
img(s, "fig7_zero_shot.png", 7.2, 1.4, 5.0);
cap(s, "Figure 7. Drug recommendation on 465 shared ATC-4 classes, 35,192 test visits; the four-dataset model uses a dedicated drug head.", 0.6, 4.85, 5.9);
cap(s, "Figure 8. Trained on MIMIC-IV only, no retraining (mean AUROC, 4 tasks, 3 seeds; transfer-study cohort).", 7.0, 4.95, 5.5);
tx(s, bl([
  "Drug ranking: per-visit AP 0.627 → 0.734 (+10.7)",
  "On an unseen hospital the model keeps most of its accuracy, including the CareVue years that predate MIMIC-IV entirely",
], 15), { x: 0.6, y: 5.6, w: 12.1, h: 1.2 });
s.addNotes("Left: with its own head on the shared four-dataset graph, drug recommendation improves by more than ten AP points. Right: RQ3, transfer. A model that never saw MIMIC-III still reaches 77.4 mean AUROC there.");

// 10. Conclusion
s = add("Conclusions and how to extend the method");
tx(s, [{ text: "Answers to the research questions", options: { bold: true, color: BLUE, fontSize: 17, breakLine: true } }].concat(bl([
  "RQ1: yes, +3.0 mean AUROC over MiGHT-EHR, significant on all four tasks",
  "RQ2: yes, pooling four datasets lifts MIMIC-IV mortality to 0.813 and drug AP to 0.734",
  "RQ3: the model transfers to an unseen hospital and new tasks are a configuration change",
], 15)), { x: 0.6, y: 1.45, w: 6.0, h: 2.7 });
tx(s, [{ text: "Adding a new hospital", options: { bold: true, color: BLUE, fontSize: 17, breakLine: true } }].concat(bl([
  "Map codes to shared groups (ICD-9/10 → CCS), drugs to ATC, labs to common names",
  "Rebuild the graph; the 44 leak and integrity checks rerun automatically",
], 15)), { x: 0.6, y: 4.3, w: 6.0, h: 2.4 });
tx(s, [{ text: "Adding a new task", options: { bold: true, color: BLUE, fontSize: 17, breakLine: true } }, { text: "Declare a label, a prediction time and what to hide:", options: { fontSize: 15 } }], { x: 7.0, y: 1.45, w: 5.7, h: 0.9 });
tbl(s, [
  ["Built in this work", "Same recipe applies to"],
  ["In-hospital mortality", "Sepsis onset"],
  ["15-day readmission", "Acute kidney injury"],
  ["Length of stay at admission", "ICU transfer"],
  ["Drug recommendation", "Adverse drug events"],
  ["ICU length of stay (24 h)", "Resource and cost planning"],
], { x: 7.0, y: 2.45, w: 5.7, colW: [2.85, 2.85], rowH: 0.48 });
cap(s, "Code, configurations and aggregate results: github.com/spate260-Patel/LPES", 7.0, 5.55, 5.7);
s.addNotes("To close: the method is accurate, honest by construction, and portable. A group with its own EHR can map its codes, rebuild the graph and declare its task, and reuse everything else.");

// 11. References
s = add("References");
tx(s, [
  "[1]  Rayas, Wang, Turaga. MiGHT-EHR: A Multi-task Graph Transformer for Heterogeneous Temporal EHRs.",
  "[2]  Yang et al. PyHealth: A Deep Learning Toolkit for Healthcare Applications. KDD 2023.",
  "[3]  Choi et al. GRAM: Graph-based Attention Model for Healthcare Representation Learning. KDD 2017.",
  "[4]  Choi et al. Learning the Graphical Structure of Electronic Health Records with Graph Convolutional Transformer. AAAI 2020.",
  "[5]  Kipf, Welling. Semi-Supervised Classification with Graph Convolutional Networks. ICLR 2017.",
  "[6]  Schlichtkrull et al. Modeling Relational Data with Graph Convolutional Networks. ESWC 2018.",
  "[7]  Hamilton, Ying, Leskovec. Inductive Representation Learning on Large Graphs. NeurIPS 2017.",
  "[8]  Veličković et al. Graph Attention Networks. ICLR 2018.",
  "[9]  Johnson et al. MIMIC-IV, a freely accessible electronic health record dataset. Scientific Data 2023.",
  "[10] Lim et al. INSPIRE, a publicly available research dataset for perioperative medicine. Scientific Data 2024.",
  "[11] Hyland et al. Early prediction of circulatory failure in the intensive care unit using machine learning. Nature Medicine 2020.",
  "[12] Johnson et al. MIMIC-III, a freely accessible critical care database. Scientific Data 2016.",
].map((t, i, a) => ({ text: t, options: { breakLine: i < a.length - 1, paraSpaceAfter: 5 } })), { x: 0.6, y: 1.45, w: 12.1, h: 5.3, fontSize: 13 });
s.addNotes("Full citations for the work referenced in the talk.");

pres.writeFile({ fileName: OUT }).then(() => console.log("wrote", OUT));
