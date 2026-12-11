# Repository history: what has been pushed

A dated log of everything pushed to this repository, newest first. Every result here is an aggregate metric. MIMIC, INSPIRE
and HiRID data, processed graphs, checkpoints, predictions and logs are never committed (PhysioNet / data use agreements).

## Merged into `main`

| Date | Branch / PR | What was added |
|---|---|---|
| 2026-12-08 | `readmission-v3` (merge) | Readmission V3 experiment: label audit, discharge adapter, frozen-encoder heads, aggregate results and bootstrap significance reports; LICENSE (MIT) and course copyright notice |
| 2026-12-08 | PR #6 `results/p3-final-gnn-baselines` | Protocol v3 final validation results, drug-only control, standard GNN baselines; 7 Dec progress deck |
| 2026-12-06 | PR #5 `v3/joint-training-results` | Combined four-dataset graph v3 (MIMIC-IV, MIMIC-III, INSPIRE, HiRID; 10 node types, 44 relations, 757,371 visits); joint five-task training; one-time test evaluation with frozen selections; protocol v3 declaration; v3 results summary and reports; docs reorganised |
| 2026-12-02 | `main` | Prioritised LPES dataset-access deck (`research/`) |
| 2026-12-01 | PRs #3, #4 `docs/progress-update-2026-12-01` | Instructor-meeting progress deck; joint-training curves, verdict and v3 next-steps slides |
| 2026-11-25 | `main` | Living-patients evidence summary presentation |
| 2026-11-18 | `main` | Zero-shot external validation of MIMIC-IV models on MIMIC-III and INSPIRE (dataset builder, frozen-model evaluator, mapping checks, no-graph baselines zero-shot, AUROC tables); MIMIC-III converter and pipeline; dataset analyses |
| 2026-11-18 | `main` | Ablation study, v2-lite, no-graph baselines (MLP, gradient boosting) and `results_summary/` |
| 2026-11-10 / 11 | `main` | Ablations batch 1 (7 ablations + 2 seeds) and batch 2 (feature-group ablations, v2-lite) |
| 2026-11-10 | PR #1 `update-dataset-slides` | Dataset information slides |
| 2026-11-06 / 07 | `main` | MiGHT-EHR v2: data fixes, new features, new graph and model; **+2.98 mean AUROC** over the leak-free baseline |
| 2026-10-30 | `main` | Final evaluation of the v1 replication (faithful vs leak-free) |
| 2026-10-28 | `main` | MiGHT-EHR replication on MIMIC-IV 3.1 (preprocessing, labels, graph, features, TransE, training, evaluation) |

## Pushed on branches not yet merged

| Date | Branch | What it holds |
|---|---|---|
| 2026-12-10 | `results/p3-drug-only-test-2026-12-10` | Protocol v3 and drug-only one-time test results (frozen selections, summaries), GNN baselines seeds 613 and 614, 10 Dec progress deck, final demo deck and script (for mentor review) |
| 2026-11-20 | `dataset-eda/mimic4-hirid-2026-11-20` | MIMIC-IV 3.1 and HiRID EDA write-ups, methods and next steps, aggregate-only audit helpers |
| 2026-11-18 / 19 | `codex/hirid-recovery-and-benchmark` | HiRID archive recovery, audited ICU mortality comparisons, HiRID → v2 inputs with frozen missing-input diagnostics |

## Latest results at a glance

| Experiment | Headline | Details |
|---|---|---|
| v1 replication | Paper protocol leaks: faithful 84.71 vs leak-free 78.43 mean AUROC | [README](README.md) |
| v2 | 81.47 ± 0.08 mean AUROC (3 seeds), +3.1 over leak-free v1 | [results_summary](results_summary/README.md) |
| No-graph baselines | MLP 81.44 matches v2; the graph helps only drug recommendation | [results_summary](results_summary/README.md) |
| GNN baselines (1 seed) | GraphSAGE 81.76, GAT 81.74, R-GCN 81.35, GCN 80.82 | [gnn_baselines](results_summary/gnn_baselines/README.md) |
| External validation | v2 77.4 on MIMIC-III, 65.3 on INSPIRE (zero-shot) | [external](results_summary/external/README.md) |
| v3 joint training, p2 (test) | MIMIC-IV mortality ties v2 (0.808 vs 0.802); drug below v2 | [combined_v3](results_summary/combined_v3/README.md) |
| v3 protocol v3 (val) | MIMIC-IV mortality 0.762 → 0.797; drug alone 0.664 vs joint 0.535 micro-F1 | [combined_v3](results_summary/combined_v3/README.md) |
