# Metrics and checkpoint selection (declared before the full run)

All metrics are computed **per task × dataset on validation**. The trainer can't evaluate test (`assert split == "val"`, and test
labels are blanked). Undefined metrics are `None`, with the reason in `undefined`. They are never set to 0.

## Metrics (`metrics.py`)

| Kind | Metrics |
|---|---|
| Binary (mort, readm15_disch) | AUROC, AUPRC, prevalence, n. At the validation-selected threshold: F1, sensitivity, specificity, PPV |
| Ordinal LoS (los_admit bins 0–9, icu_los_24h bins 1–9) | accuracy, macro-F1 and weighted F1 over the bins present, MAE in bins, within-±1-bin accuracy, quadratic-weighted kappa, OvO macro AUROC (for v2 comparability), class counts |
| Multilabel drug (496 ATC-4) | micro-F1, macro-F1 (over classes with ≥ 1 positive in the split; the count of excluded classes is reported) and sample Jaccard, each at the **validation-selected** threshold and at a **fixed 0.5**; precision@5/10/20, recall@5/10/20; per-visit AUROC and AP (ranking) |

## Thresholds (reproducible)

- **Binary:** per task × dataset, the F1-maximising threshold on the validation predictions. Grid 0.01–0.99 in steps of 0.01; ties go to the smallest threshold.
- **Drug:** per dataset, the global micro-F1-maximising threshold on validation, same grid. A fixed-0.5 variant is always reported too.
- Thresholds are stored in each checkpoint and reused unchanged on test (`evaluate_test.py`). They are never re-selected on test.

## Selection score

score = mean over the 5 main tasks of [mean over that task's supported datasets of its primary metric]

| Task | Primary metric | Datasets in score |
|---|---|---|
| mort | AUROC | MIMIC-IV, INSPIRE |
| readm15_disch | AUROC | MIMIC-IV |
| los_admit | macro-F1 (argmax over the possible bins) | MIMIC-IV, INSPIRE |
| icu_los_24h | macro-F1 (bins 1–9) | HiRID |
| drug | micro-F1 at the validation-selected threshold | MIMIC-IV, INSPIRE |

- Excluded from the score: legacy tasks (`readm`, `readm_unplanned`, `los`), all of MIMIC-III and every test set.
- If any component is undefined, the score is `None` for that epoch and no "best" checkpoint is written for it.
- Every component is logged in `val_epoch*.json` and `history.jsonl`.
- Checkpoints kept: `best_overall.pt` (highest score) and `best_<task>.pt` (highest task component), plus `last.pt`.
- **Caveat:** the drug threshold is chosen on the same validation set that selects the checkpoint. This is deterministic and never
  uses test, but it makes the validation micro-F1 slightly optimistic.
- **Why macro-F1 for LoS:** the bins are categorical with a defined order, so a bounded classification metric suits selection;
  ordinal errors (MAE, κ) are reported alongside.

## Protocol v2: smoothed per-task selection (declared 2026-11-29, before any v2 result)

Protocol v1, used by `main_s612`, early-stops on the composite alone. ANALYSIS_main_s612.md shows that this stops improving tasks (drug,
LoS) too early while INSPIRE mortality degrades. Protocol v2 changes **only stopping and checkpointing**; tasks, primary metrics, equal
weights and data are identical (`policy.py`, `configs/p2_s61{2,3,4}.json`).

1. **Smoothing:** each task × dataset primary metric is averaged over the last 3 evaluations. The smoothed task value is the mean over
   its datasets; the smoothed composite is the mean over tasks.
2. **Improvement:** a task improves when its smoothed value exceeds its best so far by at least `min_delta[t]`. That is 1 × the
   paired-difference bootstrap SE from `main_s612`: mort 0.0153, readm15_disch 0.0012, los_admit 0.0011, icu_los_24h 0.0032,
   drug 0.0008. The composite uses the mean of these deltas.
3. **Checkpoints:** `best_<task>.pt` at each task improvement and `best_overall.pt` at each composite improvement, each saved with its
   validation predictions (`val_pred_*.npz`); plus `last.pt`.
4. **Stop** when every main task has gone 8 epochs without improving, or at 60 epochs.
5. **Pre-declared reporting:** per-task results use that task's `best_<task>` checkpoint. `best_overall` is the single-model summary.
   Results are reported over 3 seeds (mean, SD, per-seed values) with patient-level bootstrap intervals per seed.
   Undefined metrics stay undefined.

`main_s612` is kept as the protocol-v1 baseline and is **not** pooled with the v2 seeds.

## Test evaluation (prepared, not run)

`evaluate_test.py` runs only after `results/combined_train_v3/<run>/SELECTION_FROZEN.json` names the chosen checkpoint
**and** `--confirm_selection_frozen` is passed. It evaluates primary-evaluation test sets only (no MIMIC-III), using stored
thresholds. Test results must not be used to choose later configurations.

## Comparisons with earlier models

v2 numbers are **not directly comparable**:
- The task definitions differ (`readm15_disch` and `los_admit` are new).
- The drug vocabulary differs (v2: 501 classes; v3: 496 valid ATC-4).
- MIMIC-IV mortality labels and test patients are identical to v2, but v2 was trained on MIMIC-IV alone with a different graph.

Before claiming an improvement, re-evaluate v2 checkpoints on identical cohorts and label definitions. For mortality on the same
MIMIC-IV test patients, and for `los`/`readm` through `configs/legacy_reproduction.json`, report the result as a separate comparison.

## Protocol v3 (declared 2026-12-05, from validation evidence only)

Test results of p2 (2026-12-04) were **not** used to choose these changes. Each change follows from validation findings recorded
before the test read (ANALYSIS_main_s612.md; p2 validation curves; frozen in SELECTION_FROZEN.json on 2026-12-04).
Configs `p3_s61{2,3,4}.json`:
1. **Mortality selection on MIMIC-IV only** (`selection.datasets = {"mort": ["mimic4"]}`). INSPIRE is still evaluated and logged.
   With 39 validation deaths it drove `best_mort` to epochs 1–3 in all p2 seeds. `min_delta` for mortality is 0.0036, which is
   1 × the mean paired-difference bootstrap SE of MIMIC-IV mortality AUROC in main_s612 (same rule as before).
2. **Mortality batch split proportional to dataset size** (`alloc_power = {"mort": 1.0}`): 468 MIMIC-IV + 44 INSPIRE per step
   instead of 392 + 120, so the INSPIRE pool is no longer passed about 3× more often. The validation decline of INSPIRE mortality
   after epoch 5 was a real paired degradation (ANALYSIS §3).
3. **`icu_los_24h` removed** from training and the composite. It had no skill on validation (below stratified random); HiRID stays in the graph.

All other settings are as in p2. These are three changes at once (aimed at the best model, not an ablation); attribute
effects only with follow-up ablations. `p3_task_drug_s612` (drug only, p2 policy) tests whether joint training costs drug ranking.
