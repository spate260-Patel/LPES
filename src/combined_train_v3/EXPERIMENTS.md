# Experiments

Status: **P** = prepared (config + command, not submitted), **Q** = submitted/queued, **D** = done. RUNBOOK.md has the live job IDs.

| Experiment | Config | Status | Notes |
|---|---|---|---|
| Test evaluation of the frozen selections (steps 1–3, 2026-12-04) | `SELECTION_FROZEN.json` per p2 seed, `run_test.sh`, `analysis/test_summary.py` | D: Slurm 3149658 (test_summary/test_summary.md) | 6 checkpoints × 3 seeds; pre-declared 3-seed ensemble (val thresholds); v2 vs v3 mortality on the same 27,444 MIMIC-IV test admissions (paired bootstrap). Output `results/combined_train_v3/test_summary/` |
| Protocol v3: mortality selected on MIMIC-IV, proportional mortality batches, no icu_los_24h | `configs/p3_s61{2,3,4}.json` | Q: pilot 3207292 → 3207293 / 3207296 / 3207297 (4 h pieces) | METRICS_AND_SELECTION.md §Protocol v3 |
| Drug-only training (does joint training cost drug?) | `configs/p3_task_drug_s612.json` | Q: pilot 3207294 → 3207295 | compare with p2 best_drug on validation (paired bootstrap) |
| GPU pilot (acceptance gates) | `configs/main.json` | D: Slurm 2680932 passed 12/12 (attempts 1–4 failed, see PILOT_RESULTS.md) | `pilot.py`; gates in PILOT_RESULTS.md |
| Main joint model, seed 612 | `configs/main.json` | D: Slurm 2680933 completed | 5 main tasks; one seed |
| Protocol-v2 pilot → GPU smoke run (20 steps × 4 epochs) → seeds 612/613/614 | `configs/p2_s612.json`, `p2_smoke.json`, `p2_s613.json`, `p2_s614.json` | D: 2685263 / 2685264 / 614: 3018349 → 3048258 (4 h pieces). Validation composite 0.461 ± 0.001 | protocol v2 (METRICS_AND_SELECTION.md); main_s612 not pooled |
| Seeds 613, 614 under protocol v1 | `configs/seed613.json`, `seed614.json` | superseded by protocol v2 | same structure as main, so the main pilot result can gate them via `--pilot_result` |
| Legacy reproduction | `configs/legacy_reproduction.json` | P | `mort`, `readm` (returner-only, admit-to-admit), `readm_unplanned`, `los` (discharge-time retrospective), `drug`. Needs its own pilot (different tasks). Never mixed with the main score |
| Dataset fine-tuning, heads first | `ft_mimic4_heads.json`, `ft_inspire_heads.json`, `ft_hirid_heads.json` | P | init `main_s612/best_overall.pt`, encoder frozen, other dataset excluded from training targets |
| Dataset fine-tuning, encoder | `ft_mimic4_full.json`, `ft_inspire_full.json` | P | init the heads-only checkpoint; encoder lr × 0.1 |
| Task-specific training | `task_<task>.json` (5) | P | only if joint training underperforms on that task (decided on validation) |
| No-HiRID **target-only** ablation | `ablation_no_hirid_targets.json` | P | drops the `icu_los_24h` task. HiRID visits, edges and NPMI **remain in the graph** |
| Complete no-HiRID ablation | – | not prepared | requires a separate graph build without HiRID. `build_graph_v3.py` has no dataset-restriction option yet, so this needs new build support and its own validation, because HiRID contributes to concept vocabularies, NPMI and lab-state statistics |

**Target-only vs complete ablation.** Disabling HiRID *targets* while keeping its graph contribution is a target-only
ablation. HiRID ICU stays still send training edges into shared drug, lab and APACHE nodes, and still enter NPMI. Only a
rebuild without HiRID removes its contribution to graph statistics and artifacts.

## Commands (not submitted)

```bash
cd ~/lpes/mightehr/src/combined_train_v3
P=$HOME/lpes/mightehr/results/combined_train_v3/pilot_main_s612/pilot_result.json
# additional seeds, gated by the main pilot (identical structure)
sbatch --export=ALL,CONFIG=configs/seed613.json,TRAIN_ARGS="--pilot_result $P" run_full.sh
sbatch --export=ALL,CONFIG=configs/seed614.json,TRAIN_ARGS="--pilot_result $P" run_full.sh
# legacy reproduction (own pilot + dependent run)
CONFIG=configs/legacy_reproduction.json bash submit.sh
# fine-tuning from the validation-selected joint checkpoint (heads, then encoder)
sbatch --export=ALL,CONFIG=configs/ft_mimic4_heads.json,TRAIN_ARGS=--skip_pilot_gate run_full.sh
#   after it finishes:
sbatch --export=ALL,CONFIG=configs/ft_mimic4_full.json,TRAIN_ARGS=--skip_pilot_gate run_full.sh
# task-specific (only if needed), target-only no-HiRID ablation: each needs its own pilot
CONFIG=configs/task_drug.json bash submit.sh
CONFIG=configs/ablation_no_hirid_targets.json bash submit.sh
```

`--skip_pilot_gate` is only for fine-tuning runs that start from a gated checkpoint. Their tasks and datasets are a subset of the
gated configuration.

## Drug fine-tuning (prepared, not submitted)

Starts from the protocol-v2 seed-612 run's `best_drug.pt`: heads only first, then the encoder at 0.1× lr. Same protocol-v2 policy,
restricted to drug.
```bash
sbatch --export=ALL,CONFIG=configs/ft_drug_heads.json,TRAIN_ARGS=--skip_pilot_gate run_full.sh
#   after it finishes:
sbatch --export=ALL,CONFIG=configs/ft_drug_full.json,TRAIN_ARGS=--skip_pilot_gate run_full.sh
```
Compare it with the joint model's `best_drug` on validation, with paired bootstrap (`analysis/bootstrap_val.py`), before any test use.

## HiRID

`icu_los_24h` has no skill with its permitted inputs (ANALYSIS_main_s612.md §4). The feature-improvement plan is in
HIRID_FEATURE_PROPOSAL.md (needs a graph rebuild; not launched).

## Not prepared yet (by design)

Hyperparameter search, mixture-of-experts or dataset adapters, mixed precision, DB-MTL balancing.

## Results: main_s612 (VALIDATION only; test not evaluated)

The run had 17 epochs × 500 steps (8,500 steps). Each epoch took about 372 s of training and 48 s of validation, with peak GPU memory 3.7 GB.
Early stopping came 10 epochs after the best composite score (epoch 7, 0.4630). Checkpoints: `best_overall` (epoch 7),
`best_<task>`, `last` (epoch 17).

Epoch-7 validation metrics:

| Task / dataset | n (positives) | Primary metric | Other metrics |
|---|---|---|---|
| mort / MIMIC-IV | 27,630 (636) | AUROC 0.795 | AUPRC 0.118 (prevalence 0.023) |
| mort / INSPIRE | 2,592 (39) | AUROC 0.858 | AUPRC 0.103. Only 39 deaths: AUROC ranges 0.72–0.89 across epochs |
| readm15_disch / MIMIC-IV | 38,702 (5,281) | AUROC 0.712 | AUPRC 0.302 (prevalence 0.136) |
| los_admit / MIMIC-IV | 46,339 | macro-F1 0.172 | accuracy 0.240 (majority class 0.184), QWK 0.409, within-1-bin 0.505, OvO AUROC 0.664 |
| los_admit / INSPIRE | 11,879 | macro-F1 0.217 | accuracy 0.330 (majority 0.191), QWK 0.469, OvO AUROC 0.702 |
| icu_los_24h / HiRID | 1,659 | macro-F1 0.081 | accuracy 0.456 (**majority class 0.465**), QWK **0.039**, OvO AUROC 0.546: **essentially no skill** |
| drug / MIMIC-IV | 35,254 | micro-F1 0.501 (threshold 0.25) | 0.412 at 0.5, macro-F1 0.072, Jaccard 0.328, P@10 0.620, per-visit AUROC 0.942 |
| drug / INSPIRE | 4,429 | micro-F1 0.502 (threshold 0.23) | Jaccard 0.377, P@10 0.498, per-visit AUROC 0.965 |

Observations, to be confirmed by later experiments:
- The composite peaked early (epoch 7) and was then flat or noisy (0.453–0.462). Its fluctuation is driven largely by INSPIRE mortality,
  which has only 39 validation deaths.
- Drug micro-F1 was still rising at epoch 17 (0.501 to 0.521); `best_drug.pt` is the epoch-17 model.
- Mortality training loss kept falling (0.43 to 0.34) while validation did not, which suggests overfitting on that head.
- icu_los_24h at a 24 h cutoff with only age, sex and APACHE is not predictive in this setup.
- Not comparable to v2: different tasks, cohorts and drug vocabulary (METRICS_AND_SELECTION.md).

## p3 and drug-only: validation results, leakage check, frozen selections (2026-12-10)

Validation, 3 seeds unless noted (mean ± SD of the per-seed primary checkpoints):

| | p2 | p3 | drug-only (s612, s613) |
|---|---|---|---|
| best_mort epochs | 1, 3, 1 | 7, 8, 8 | |
| mort / MIMIC-IV AUROC (best_mort) | 0.762 ± 0.016 | 0.798 ± 0.004 | |
| mort / INSPIRE AUROC (best_mort) | | 0.892 ± 0.023 | |
| readm15_disch AUROC | | 0.713 ± 0.001 | |
| drug / MIMIC-IV micro-F1@thr | 0.531 ± 0.002 | 0.528 ± 0.001 | 0.670 ± 0.001 |
| drug / MIMIC-IV per-visit AP | 0.565 ± 0.002 | 0.563 ± 0.002 | 0.728 ± 0.001 |
| drug / INSPIRE per-visit AP | 0.642 ± 0.005 | 0.643 ± 0.003 | 0.768 ± 0.001 |

Validation ensemble, p3 vs p2 on identical targets (`analysis/test_summary.py --split val --prefix p3`): MIMIC-IV mortality
best_mort +0.030 [+0.021, +0.039], best_overall +0.010 [+0.003, +0.017]; INSPIRE unchanged.

Leakage check of the drug-only gain (code review, before any test read): the drug-only run uses the same `drug` view as joint
training (target `prescribed`/`prescribed_in` edges hidden in both directions, future out-edges excluded); no visit feature is
drug-derived (feature groups: demographics, admission, current_codes = n_dx/n_px/has_px, history, current_labs, availability);
the TransE fold-in uses diagnosis and procedure edges only (`build_graph_v3.py`, `external/build_external.py`); co-occurrence
edges are built from train visits only. The inputs are identical to joint training; only the task mix differs. Likely cause:
in joint training the drug head gets a small share of the gradient (one of 4-5 losses, smallest per-batch loss scale).

Frozen 2026-12-10 (`SELECTION_FROZEN.json`): p3_s612/613/614 (best_overall, best_mort, best_readm15_disch, best_los_admit,
best_drug) and p3_task_drug_s612/613 (best_drug; s614 frozen with the same declaration when it finishes, drug-only test read
only after that). Test job for p3: `PREFIX=p3 sbatch run_test.sh`.
