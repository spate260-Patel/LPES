# combined_train_v3: joint training on MIMIC-IV + INSPIRE + HiRID (results)

Aggregate metrics only (no patient-level data, no predictions). Code: [`src/combined_train_v3/`](../../src/combined_train_v3/README.md);
graph: [`src/combined_graph_v3/`](../../src/combined_graph_v3/README.md) (10 node types, 44 relations, 757,371 visits).

One shared encoder (the v2 relation-aware graph transformer, d = 128, 8 heads, 2 layers) with one head per task, trained jointly on
five tasks: next-admission mortality (MIMIC-IV, INSPIRE), 15-day readmission after discharge (MIMIC-IV), length of stay at
admission (MIMIC-IV, INSPIRE), ICU length of stay at 24 h (HiRID) and drug recommendation (496 ATC-4 classes; MIMIC-IV, INSPIRE).

## 1. Protocol v2, 3 seeds (612, 613, 614): validation

Each task is reported from its own `best_<task>` checkpoint, as pre-declared (`src/combined_train_v3/METRICS_AND_SELECTION.md`).

| Task / dataset | Primary metric | Mean ± SD | Best epochs |
|---|---|---|---|
| Mortality / MIMIC-IV | AUROC | 0.762 ± 0.016 (best-overall model: 0.788) | 1, 3, 1 |
| Mortality / INSPIRE | AUROC | 0.894 ± 0.014 (39 deaths) | 1, 3, 1 |
| Readmission ≤ 15 d / MIMIC-IV | AUROC | 0.714 ± 0.001 | 10, 13, 13 |
| LoS at admission / MIMIC-IV | macro-F1 | 0.182 ± 0.002 (QWK 0.409) | 45, 47, 42 |
| LoS at admission / INSPIRE | macro-F1 | 0.243 ± 0.008 (QWK 0.482) | 45, 47, 42 |
| ICU LoS 24 h / HiRID | macro-F1 | 0.087 ± 0.002 (QWK 0.04: no skill) | 21, 8, 1 |
| Drug / MIMIC-IV | micro-F1 | 0.531 ± 0.002 (per-visit AUROC 0.950, AP 0.565) | 46, 50, 43 |
| Drug / INSPIRE | micro-F1 | 0.543 ± 0.001 (per-visit AUROC 0.973, AP 0.642) | 46, 50, 43 |
| Composite (selection score) | | 0.461 ± 0.001 | 5, 6, 5 |

Per-seed curves: `p2_s61*/history.jsonl`. Validation summary incl. the 3-seed ensemble: [`val_summary.md`](val_summary.md).

## 2. Test (one-time, frozen selections, 2026-12-04)

Selections were frozen before any test read (`p2_s61*/SELECTION_FROZEN.json`). Full table: [`test_summary.md`](test_summary.md);
per-seed files `p2_s61*/test_best_*.json`.

| Task / dataset | 3-seed ensemble (primary checkpoint) | Per seed mean ± SD |
|---|---|---|
| Mortality / MIMIC-IV | 0.783 (best-overall: **0.808**) | 0.769 ± 0.028 (best-overall 0.801 ± 0.001) |
| Mortality / INSPIRE | 0.723 [0.62, 0.82] (37 deaths) | 0.705 ± 0.011 |
| Readmission / MIMIC-IV | 0.727 | 0.723 ± 0.001 |
| LoS at admission / MIMIC-IV, INSPIRE | macro-F1 0.185, 0.231 | 0.183, 0.238 |
| ICU LoS 24 h / HiRID | macro-F1 0.069, QWK 0.000 | 0.082 |
| Drug / MIMIC-IV, INSPIRE | micro-F1 0.541, 0.560 | 0.531, 0.545 |

**v2 vs v3, MIMIC-IV mortality, the same 27,444 test admissions (608 deaths, labels agree 100%), paired patient bootstrap:**

| v3 | v3 AUROC | v2 (3-seed mean) | Difference [95% CI] |
|---|---|---|---|
| ensemble, best-overall checkpoint | 0.808 | 0.802 | +0.6 [−0.2, +1.4]: tie |
| ensemble, pre-declared best_mort | 0.783 | 0.802 | −1.9 [−2.8, −0.9]: worse |

On the v2 core subset (16,202 admissions): +0.1 and −1.8 points. Drug (exploratory, 465 shared ATC-4 classes, 35,192 visits):
per-visit AUROC v3 0.949 vs v2 0.959, AP 0.575 vs 0.627.

**Findings.** (1) v3 ties v2 on MIMIC-IV mortality only with the best-overall checkpoint; the pre-declared mortality checkpoint was
picked at epochs 1–3 by noisy INSPIRE validation (39 deaths) and loses. (2) INSPIRE mortality fell from 0.89 (validation) to 0.72
(test), no better than v2 zero-shot (0.70). (3) Drug ranking is below v2. (4) HiRID ICU LoS at 24 h has no skill with the permitted
inputs. (5) Averaging the 3 seeds helps every main task.

## 3. Protocol v3: final validation results (3 seeds, completed 2026-12-07)

Declared 2026-12-05 from validation evidence only (`METRICS_AND_SELECTION.md` §Protocol v3): mortality selected on MIMIC-IV only,
mortality batch split proportional to dataset size (INSPIRE 44 of 512 instead of 120), `icu_los_24h` removed. All three seeds ran to
early stop (every main task stalled for 8 epochs). Each was trained in two Slurm pieces, with a resume at epoch 33 (checkpoint
resume verified by the pilot gate). Test evaluated once on 2026-12-10: section 4.

| Task / dataset | Metric (val) | p2 (3 seeds) | **p3 (3 seeds)** | p3 best epochs |
|---|---|---|---|---|
| Mortality / MIMIC-IV | AUROC | 0.762 ± 0.016 | **0.797 ± 0.004** | 7, 8, 8 |
| Mortality / INSPIRE | AUROC (not selected on) | 0.894 | 0.892 | same checkpoint |
| Readmission ≤ 15 d / MIMIC-IV | AUROC | 0.714 ± 0.001 | 0.712 ± 0.001 | 12, 13, 21 |
| LoS at admission (MIMIC-IV, INSPIRE mean) | macro-F1 | 0.209 | 0.210 ± 0.001 | 50, 21, 31 |
| Drug (MIMIC-IV, INSPIRE mean) | micro-F1 | 0.536 | 0.535 ± 0.001 | 50, 41, 35 |
| Composite (selection score) | | 0.461 (5 tasks) | 0.558 ± 0.001 (4 tasks) | |

Runs (job IDs): s612 = 3207293 + 3274391 (58 epochs), s613 = 3207296 + 3277902 (49 epochs), s614 = 3207297 + 3277865 (43 epochs).
The p2 and p3 composites are not comparable because p3 dropped `icu_los_24h`.

**Drug-only control (`p3_task_drug_s612`, job 3207295, 1 seed).** Drug alone, with the same data, view, loss, optimiser and
per-step drug batch (378 MIMIC-IV + 134 INSPIRE), stopped at epoch 57. Best validation drug micro-F1 was **0.664** (MIMIC-IV 0.670,
INSPIRE 0.658), against **0.535** under joint training. This is a single seed on validation only, but the gap (~13 points) is far
larger than the seed SD (0.001). **Joint training costs drug recommendation.** Seeds 613 and 614 and the test: section 4.

**Findings.** (1) Protocol v3 fixes the mortality selection problem from p2. MIMIC-IV mortality rises from 0.762 to 0.797 on
validation and is stable across seeds. (2) The other tasks are unchanged. (3) Drug recommendation is much better trained alone, so
a drug head trained separately (or a task-grouped model) should be the default for drug.

## 4. Protocol v3 and drug-only: test (one-time, frozen selections, 2026-12-10)

Selections were frozen before any test read (`p3_s61*/SELECTION_FROZEN.json`, `p3_task_drug_s61*/SELECTION_FROZEN.json`).
Before the drug-only test, its inputs were checked for leakage: the target visit's prescription edges are hidden exactly as in
joint training, no visit feature is drug-derived, and the TransE input uses diagnoses and procedures only. Full tables:
[`p3_test_summary.md`](p3_test_summary.md), [`p3_task_drug_test_summary.md`](p3_task_drug_test_summary.md); validation dry runs
`p3_val_summary.*`, `p3_task_drug_val_summary.*`. Slurm jobs 3588977 (p3) and 3615697 (drug-only).

| Task / dataset | p3 3-seed ensemble | p3 per seed mean ± SD | p2 ensemble (section 2) |
|---|---|---|---|
| Mortality / MIMIC-IV (best_mort) | **0.813** [0.797, 0.830] | 0.807 ± 0.002 | 0.783 |
| Mortality / INSPIRE (best_mort) | 0.747 [0.67, 0.83] (37 deaths) | 0.721 ± 0.015 | 0.723 |
| Readmission / MIMIC-IV | 0.728 | 0.723 ± 0.000 | 0.727 |
| LoS at admission / MIMIC-IV, INSPIRE | macro-F1 0.181, 0.241 | 0.179, 0.237 | 0.185, 0.231 |
| Drug / MIMIC-IV, INSPIRE (joint) | micro-F1 0.539, 0.553 | 0.528, 0.543 | 0.541, 0.560 |
| **Drug / MIMIC-IV, INSPIRE (drug-only)** | **micro-F1 0.674, 0.664** | 0.670 ± 0.001, 0.660 ± 0.001 | |

**MIMIC-IV mortality, same 27,444 test admissions (608 deaths, labels agree 100%), paired patient bootstrap:**

| Comparison | v3 | Reference | Difference [95% CI] |
|---|---|---|---|
| p3 ensemble (best_mort) vs v2 3-seed mean | 0.813 | 0.802 | **+1.1 [+0.4, +1.8]** |
| p3 ensemble (best_overall) vs v2 | 0.813 | 0.802 | +1.0 [+0.2, +1.8] |
| p3 vs v2, v2 core subset (16,202) | 0.818 | 0.810 | +0.8 [−0.1, +1.7] |
| p3 vs p2 ensemble (best_mort), same targets | 0.813 | 0.783 | **+3.0 [+2.1, +3.9]** |
| p3 vs p2, INSPIRE | 0.747 | 0.723 | +2.3 [−2.1, +7.2] |

Each p3 seed also beats its paired v2 seed (+1.0, +1.3, +1.0; all CIs above 0).

**Drug recommendation (test, 3-seed ensembles):**

| | Drug-only | Joint p3 | v2 (exploratory) |
|---|---|---|---|
| Per-visit AP, MIMIC-IV | **0.734** | 0.573 | |
| Per-visit AP, INSPIRE | **0.773** | 0.654 | |
| Drug-only vs joint, per-visit AP | +16.1 [+15.8, +16.3] (MIMIC-IV), +11.9 [+11.4, +12.3] (INSPIRE) | | |
| 465 shared ATC-4 classes, 35,192 visits: per-visit AUROC / AP | **0.974 / 0.734** | 0.948 / 0.573 | 0.959 / 0.627 |

**Findings.** (1) Protocol v3 fixed mortality selection on test as well: the pre-declared checkpoint now beats v2 (+1.1, significant)
instead of losing (−1.9 under p2). (2) Training drugs alone beats joint training by 16 AP points and v2 by 10.7 on shared classes
(exploratory). (3) The best v3 system is therefore p3 for mortality, readmission and LoS plus a separate drug-only model; a
single joint model that keeps the drug quality needs better task balancing. (4) INSPIRE mortality remains uncertain (37 test deaths).

## Files

| Path | Contents |
|---|---|
| `p2_s61*/` | DONE, run manifest (config, cohort counts, environment), per-epoch history, frozen selection, per-checkpoint test metrics |
| `p3_s61*/` | protocol v3 final runs: DONE (best per task), run manifest, full per-epoch history, frozen selection, per-checkpoint test metrics |
| `p3_task_drug_s61*/` | drug-only control, 3 seeds: DONE, run manifest, history, frozen selection, test metrics |
| `main_s612/` | protocol v1 baseline run, its bootstrap analysis and the noise-derived `min_delta` values |
| `test_summary.*`, `val_summary.*` | `src/combined_train_v3/analysis/test_summary.py` output (p2) |
| `p3_*_summary.*`, `p3_task_drug_*_summary.*` | same script with `--prefix p3` / `--prefix p3_task_drug` |
| `pilot_*_result.json` | GPU pilot acceptance gates |
