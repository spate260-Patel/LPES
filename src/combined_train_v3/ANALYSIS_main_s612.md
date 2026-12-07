# Analysis of the first baseline run `main_s612` (protocol v1). VALIDATION ONLY

The run is unchanged. Its checkpoints, history and results are untouched. Analysis outputs are under
`results/combined_train_v3/main_s612/analysis/`: validation predictions per checkpoint, `bootstrap.{json,csv}` and `min_delta.json`.
The analysis was produced by `analysis/dump_val_predictions.py` (Slurm 2685074, GPU, validation only) and `analysis/bootstrap_val.py`
(CPU). No test set was read.

## 1. Settings actually used (`run_manifest.json`)

| Setting | Value |
|---|---|
| Steps per epoch | 500 (an epoch is the evaluation interval, not a data pass) |
| Max epochs / patience | 60 / 10 epochs on the **composite only** (protocol v1) |
| Stopped | epoch 17 (8,500 steps), 10 epochs after the best composite (epoch 7) |
| Batch per step | mort 392 MIMIC-IV + 120 INSPIRE; readm15_disch 512; los_admit 340 + 172; icu_los_24h 256; drug 378 + 134 |
| Optimiser | AdamW, lr 5e-4, weight decay 1e-5, warmup 500, cosine to 10%, clip 1.0 |
| Per epoch | about 372 s training + 48 s validation; peak GPU 3.7 GB |

**Exposure after 8,500 steps** (number of passes through each training pool):

| Task / dataset | Passes |
|---|---|
| mort / MIMIC-IV | 15.1 |
| mort / INSPIRE | **49.4** |
| readm15_disch / MIMIC-IV | 14.1 |
| los_admit / MIMIC-IV | 7.8 |
| los_admit / INSPIRE | 15.4 |
| icu_los_24h / HiRID | **160.4** |
| drug / MIMIC-IV | 11.4 |
| drug / INSPIRE | 32.3 |

117,315 targets (about 0.9%) were dropped as cross-task same-patient conflicts.

## 2. Validation curves (primary metrics per epoch)

| Epoch | Composite | mort M4 | mort IN | readm15 | losA M4 | losA IN | icu24 | drug M4 | drug IN |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 0.423 | 0.743 | **0.896** | 0.685 | 0.146 | 0.173 | 0.071 | 0.454 | 0.307 |
| 5 | 0.462 | 0.789 | 0.886 | 0.707 | 0.171 | 0.225 | 0.079 | 0.493 | 0.487 |
| **7** | **0.463** | 0.795 | 0.858 | 0.712 | 0.172 | 0.217 | 0.081 | 0.501 | 0.502 |
| 9 | 0.461 | 0.796 | 0.830 | 0.714 | 0.165 | 0.219 | 0.078 | 0.508 | 0.505 |
| 14 | 0.453 | 0.790 | 0.717 | 0.712 | 0.179 | 0.238 | 0.075 | 0.516 | 0.514 |
| 17 | 0.456 | 0.788 | 0.751 | 0.712 | 0.181 | 0.226 | 0.075 | 0.519 | 0.523 |

The full table for all 17 epochs is in `history.jsonl` / `val_epoch*.json`.

Best epoch per task (`best_<task>.pt`): mort 5 (task mean 0.838), readm15_disch 9 (0.714), los_admit 14 (0.208), icu_los_24h 8 (0.084),
drug 17 (0.521).

## 3. Patient-level bootstrap (1,000 replicates, percentile 95% CI; paired across checkpoints)

| Task / dataset (patients) | Epoch 7 | Best-task checkpoint vs epoch 7 | Epoch 17 vs epoch 7 |
|---|---|---|---|
| mort / MIMIC-IV (9,050; 636 deaths) | AUROC 0.795 [0.778, 0.811] | epoch 5: −0.006 [−0.012, −0.001] | −0.006 [−0.015, +0.003] |
| mort / INSPIRE (1,889; **39 deaths**) | AUROC 0.858 [0.809, 0.914], SE 0.027 | epoch 5: +0.029 [−0.019, +0.078] | **−0.104 [−0.160, −0.042]** |
| readm15 / MIMIC-IV (16,378) | AUROC 0.712 [0.703, 0.721] | epoch 9: +0.002 [−0.000, +0.004] | +0.000 [−0.003, +0.003] |
| los_admit / MIMIC-IV (19,668) | macro-F1 0.172 [0.169, 0.175] | epoch 14: +0.006 [+0.004, +0.009] | +0.009 [+0.006, +0.012] |
| los_admit / INSPIRE (9,316) | macro-F1 0.217 [0.212, 0.222] | epoch 14: **+0.020 [+0.016, +0.024]** | +0.009 [+0.005, +0.013] |
| icu_los_24h / HiRID (1,659) | macro-F1 0.081 [0.074, 0.087] | epoch 8: +0.003 [−0.001, +0.008] | −0.006 [−0.014, +0.003] |
| drug / MIMIC-IV (8,587) | micro-F1 0.501 [0.499, 0.503] | epoch 17: **+0.018 [+0.017, +0.019]** | same |
| drug / INSPIRE (1,866) | micro-F1 0.502 [0.495, 0.508] | epoch 17: **+0.021 [+0.017, +0.025]** | same |

Findings:
- **INSPIRE mortality.** Its interval is about 10 AUROC points wide, and the decline after epoch 7 is a real (paired) degradation, not
  only noise. The INSPIRE mortality pool was passed through 49 times.
- **Drug and los_admit** were still improving significantly when training stopped.
- **MIMIC-IV mortality and readmission** were flat from about epoch 5 on.
- Composite-only stopping therefore stopped too early for drug and LoS and too late for INSPIRE mortality. Per-task checkpoints are needed.
- Drug micro-F1 at the validation-selected threshold is optimistic (the threshold is chosen on the same data).

## 4. HiRID `icu_los_24h`: permitted inputs and simple baselines

Verified on actual validation batches through the trainer's batcher:
- Cutoff: ICU admission + 24 h.
- Nonzero target input columns: `age`, `male`, `ds=hirid`.
- Edges into the target: only `apache_in`, present when the APACHE group was recorded ≤ 24 h (95.8% of validation stays).
- All 13 other current-stay relations are hidden.

| Method (HiRID validation, n = 1,659) | Accuracy | Balanced acc. | Macro-F1 | QWK |
|---|---|---|---|---|
| majority class | 0.465 | 0.111 | 0.071 | 0.000 |
| stratified random (train prior) | 0.265 | 0.111 | 0.110 | – |
| logistic regression (age, sex, APACHE) | 0.465 | 0.111 | 0.071 | 0.000 |
| … class-balanced | 0.153 | 0.135 | 0.093 | 0.081 |
| gradient boosting, class-balanced | 0.160 | 0.127 | 0.103 | 0.087 |
| **graph model, epoch 7** | 0.456 [0.431, 0.479] | **0.115 [0.111, 0.120]** | 0.081 [0.074, 0.087] | 0.039 [0.004, 0.072] |

The model's balanced accuracy interval reaches chance (0.111), and its macro-F1 is below stratified random guessing. The permitted inputs carry
almost no signal (even class-balanced baselines on the same inputs reach balanced accuracy of only 0.13). This is a task-definition limit.
See HIRID_FEATURE_PROPOSAL.md.

## 5. Consequences for protocol v2

See METRICS_AND_SELECTION.md §Protocol v2.
- The per-task `min_delta` values are 1 × the paired-difference bootstrap SE: mort 0.0153, readm15_disch 0.0012, los_admit 0.0011,
  icu_los_24h 0.0032, drug 0.0008. They come from **noise estimates only**.
- Task weights are **unchanged**: no weight was chosen for its effect on scores.
- **`main_s612` does not count as a protocol-v2 seed.** Its stopping rule differs: it stopped at epoch 17, which v2 might not. Protocol v2
  therefore runs three new seeds (612, 613, 614).
