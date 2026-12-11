# LPES results summary (MIMIC-IV 3.1)

Aggregate metrics only (no patient-level data). All test numbers are on the same test visits
(the v1 cohort's patient-level test split) unless stated otherwise. AUROC in %.

## 1. Replication of MiGHT-EHR and the leak-free baseline

| Model | Mortality | Readmission | Length of stay | Drug rec. | Mean AUROC |
|---|---|---|---|---|---|
| MiGHT-EHR (paper, reported) | 78.84 | 83.73 | 79.26 | 97.00 | 84.71 |
| Ours, faithful (paper protocol, leaky) | 90.26 | 67.02 | 83.28 | 98.27 | 84.71 |
| Ours, leak-free v1 (honest baseline) | 77.20 | 63.36 | 78.31 | 94.85 | 78.43 |

Six leakage routes cost 6.3 points of mean AUROC (mortality -13.1). See `v1_*_report_test.json`.

## 2. v2 vs leak-free v1 (same test visits, paired bootstrap 95% CI)

| Task | v1 | v2 | v2 - v1 | 95% CI |
|---|---|---|---|---|
| Mortality | 77.20 | 79.88 | +2.69 | +0.78 to +4.62 |
| Readmission | 63.36 | 67.19 | +3.83 | +2.74 to +4.92 |
| Length of stay | 78.31 | 82.20 | +3.88 | +3.67 to +4.12 |
| Drug rec. AUROC | 94.69 | 96.22 | +1.53 | +1.50 to +1.55 |
| Drug rec. AUPR | 60.96 | 66.18 | +5.22 | +5.11 to +5.32 |

Three seeds (612, 613, 614): **v2 mean AUROC 81.47 +/- 0.08** (v1: 78.39). See `compare_v1_v2.csv`, `ablation_seeds.csv`.

## 3. Ablation study (v2 with one change turned off, minus 3-seed v2 mean)

Noise threshold for mean AUROC: 0.18 (2.3 x seed std). Negative = the change helps.

| Turned off | Mean AUROC change | Verdict |
|---|---|---|
| All 63 clinical visit features | -3.35 | helps (all tasks) |
| Labs (16 tests) | -1.15 | helps |
| History features | -0.54 | helps |
| Bigger cohort | -0.50 | helps (mortality, readmission) |
| Admission type + location | -0.21 | helps (small) |
| Demographics | -0.14 | no clear effect |
| Code counts | -0.06 | no clear effect |
| Primary-diagnosis relation | +0.10 | no clear effect |
| SapBERT (vs ClinicalBERT) | +0.15 | no clear effect |
| NPMI weights in attention | +0.16 | no clear effect |
| Day gaps in history attention | +0.24 | slightly hurts |

**v2-lite** (no NPMI weights, no day gaps, ClinicalBERT), 3 seeds: 81.36 +/- 0.23, the same as v2 within noise.
See `batch2_ablations.csv`, `batch2_lite.csv`, `batch1_ablation_report.txt`, `batch2_report.txt`.

## 4. Does the graph help? No-graph baselines on the same information

Features per visit (1,285 columns, no graph): the 63 clinical features, this visit's diagnosis and
procedure codes, codes from all earlier visits, and the top-200 drugs of the previous visit
(the visit's own drugs are excluded, as in v2). Script: `src/newmodel/baseline_flat.py`.

| Model | Mortality | Readmission | Length of stay | Drug AUROC | Drug AUPR | Mean AUROC |
|---|---|---|---|---|---|---|
| Gradient boosting, no graph | 80.83 | 67.54 | 82.64 | - | - | - |
| MLP, no graph (3 seeds) | 80.04 | 67.26 | 83.45 | 95.02 | 60.58 | 81.44 +/- 0.15 |
| v2, graph (3 seeds) | 80.22 | 67.63 | 81.97 | 96.07 | 64.92 | 81.47 +/- 0.08 |

See `batch2_flat.csv`.

## Conclusions so far

1. The described MiGHT-EHR protocol allows leakage worth 6.3 mean AUROC points; our leak-free baseline is 78.43.
2. v2 improves the honest baseline by +3.1 mean AUROC, stable across seeds.
3. The gain comes from patient information (labs, history, admission context, a larger cohort), not from the added attention components.
4. A model without a graph, given the same information, matches v2 on mortality, readmission and length of stay. The graph helps drug recommendation (+1.05 AUROC, +4.3 AUPR). Caveat: the no-graph models see only the previous visit's top-200 drugs, while v2 sees all drugs in the history.

## 5. Standard GNN baselines (GCN, R-GCN, GraphSAGE, GAT), 3 seeds

Only the graph layer of v2 is swapped; everything else is identical. Same test visits.

| Model | Mortality | Readmission | Length of stay | Drug AUROC | Drug AUPR | Mean AUROC |
|---|---|---|---|---|---|---|
| v2 (3 seeds) | 80.22 | 67.63 | 81.97 | 96.07 | 64.92 | 81.47 ± 0.08 |
| GCN | 79.52 | 66.85 | 81.91 | 96.31 | 66.25 | 81.15 ± 0.29 (v2 better) |
| R-GCN | 79.47 | 67.11 | 82.44 | 96.43 | 66.99 | 81.36 ± 0.03 (same) |
| GraphSAGE | 80.19 | 67.89 | 82.56 | 96.45 | 67.26 | 81.77 ± 0.06 (+0.30) |
| GAT | 79.66 | 67.01 | 82.31 | 96.40 | 66.85 | 81.35 ± 0.35 (same) |

Standard GraphSAGE edges v2 (+0.30); R-GCN and GAT tie; relation-agnostic GCN is worse. All GNNs beat v2 on drug AUPR.
Details: [gnn_baselines/README.md](gnn_baselines/README.md).

## Next steps

Task balancing so one joint v3 model keeps drug quality; a GraphSAGE encoder inside v3; an event-level graph with availability timestamps; admission-time length of stay; MIMIC-III and external datasets.

## External validation (zero-shot on MIMIC-III and INSPIRE)

See [external/README.md](external/README.md): dataset comparison, mapping coverage, v2 vs MLP vs HGB on
unseen hospitals, and findings.

## Joint training on MIMIC-IV + INSPIRE + HiRID (combined_train_v3)

One graph over four datasets and one model trained jointly on five tasks; 3 seeds, test evaluated once with frozen
selections. On the same 27,444 MIMIC-IV test admissions, v3 ties v2 on mortality (0.808 vs 0.802, +0.6 [−0.2, +1.4]) with the
best-overall checkpoint, drug ranking is below v2 (per-visit AP 0.575 vs 0.627), INSPIRE mortality is 0.72 on test, and HiRID
ICU LoS at 24 h has no skill. Protocol v3 (mortality selected on MIMIC-IV only) finished on 3 seeds. Validation MIMIC-IV
mortality rose from 0.762 to 0.797 ± 0.004 with other tasks unchanged. **Test (once, frozen 2026-12-10): p3 beats v2 on MIMIC-IV
mortality, 0.813 vs 0.802 on the same admissions (+1.1 [+0.4, +1.8]).** A 3-seed drug-only control beats joint training by 16
per-visit AP points on test (0.734 vs 0.573) and v2 on shared classes (0.734 vs 0.627, exploratory).
Details: [combined_v3/README.md](combined_v3/README.md).
