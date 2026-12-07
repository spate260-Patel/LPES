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

## 3. Protocol v3 (in progress, validation only)

Declared 2026-12-05 from validation evidence only (`METRICS_AND_SELECTION.md` §Protocol v3): mortality selected on MIMIC-IV only,
mortality batch split proportional to dataset size (INSPIRE 44 of 512 instead of 120), `icu_los_24h` removed. Interim curves after
33 epochs: `p3_s61*_interim/history.jsonl`.

| Mortality checkpoint | Epochs (3 seeds) | MIMIC-IV AUROC (val) | INSPIRE AUROC (val) |
|---|---|---|---|
| p2 | 1, 3, 1 | 0.762 ± 0.016 | 0.894 |
| p3 (interim) | 7, 8, 8 | **0.798 ± 0.004** | 0.892 |

Readmission and drug unchanged; LoS at admission +0.001 to +0.003 macro-F1 on every seed. A drug-only run
(`p3_task_drug_s612`) tests whether joint training costs drug ranking.

## Files

| Path | Contents |
|---|---|
| `p2_s61*/` | DONE, run manifest (config, cohort counts, environment), per-epoch history, frozen selection, per-checkpoint test metrics |
| `p3_s61*_interim/` | protocol v3 history after the first 33 epochs (runs continue) |
| `main_s612/` | protocol v1 baseline run, its bootstrap analysis and the noise-derived `min_delta` values |
| `test_summary.*`, `val_summary.*` | `src/combined_train_v3/analysis/test_summary.py` output |
| `pilot_*_result.json` | GPU pilot acceptance gates |
