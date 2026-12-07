# Pilot results

## Status

| Run | Where | Status |
|---|---|---|
| CPU smoke test (6 steps, all per-task batches 32, eval cap 128, overfit 40 steps; `--override`, `--tag _cpusmoke`) | interactive allocation 2678281 (sc023, CPU) | **completed, all 14 gates passed**. Log: `logs/combined_train_v3/cpusmoke_20261128_2355.log`. Result: `results/combined_train_v3/pilot_main_s612_cpusmoke/pilot_result.json` |
| GPU pilot attempt 1 | Slurm 2679263 (sg007, A100-SXM4-80GB) | **FAILED** at gate 7 (exit 1): `RecursionError` in the pilot's own `reset()` helper. 6 gates had passed. Full run 2679264 was **cancelled by the afterok dependency** and never started. Result kept as `pilot_result_attempt1_job2679263_FAILED.json` |
| GPU pilot attempt 2 | Slurm 2680003 (sg009, A100-SXM4-80GB) | **FAILED** at the resume gate (exit 1): `TypeError: RNG state must be a torch.ByteTensor`. `torch.load(map_location="cuda")` moved the saved CPU RNG state to the GPU; fixed by restoring RNG states with `.cpu()`. Gates 1–8 passed, including 40 real optimiser steps. Full run 2680004 cancelled by `afterok`. Result kept as `pilot_result_attempt2_job2680003_FAILED.json` |
| GPU pilot attempt 3 | Slurm 2680082 (sg009) | **FAILED** in the resume gate's comparison: `torch.equal` across CPU/GPU. With `map_location="cuda"` the loaded AdamW `step` counters sat on the GPU, while the reference copy had them on the CPU. Fixed: checkpoints load with `map_location="cpu"`, so `load_state_dict` places tensors correctly; the comparison is device-independent and the gate now also asserts step-on-CPU / moments-on-GPU. Gates 1–8 passed again. Full run 2680083 cancelled by `afterok`. Result kept as `pilot_result_attempt3_job2680082_FAILED.json` |
| GPU pilot attempt 4 | Slurm 2680188 (sg027) | **FAILED only the overfit gate**: 11/12 gates passed (resume, full validation coverage, all metric paths included). icu_los_24h loss fell to 0.69 of its start (threshold 0.60). Full run 2680189 cancelled by `afterok`. Kept as `pilot_result_attempt4_job2680188_FAILED.json` |
| GPU pilot attempt 5 (overfit criterion changed, see below) | Slurm **2680932** (sg011, A100-80GB) | **PASSED all 12 gates** (03:50 elapsed); `results/combined_train_v3/pilot_main_s612/pilot_result.json` |
| Full run (`configs/main.json`) | Slurm **2680933** (`afterok:2680932`) | **COMPLETED** (01:59:52, exit 0): 17 epochs, early stop; see EXPERIMENTS.md |

**Overfit-gate change after attempt 4 (decided by the user).** The original rule ("loss ≤ 60% of its starting value") measured the
wrong thing. On attempt 4's fixed batch (150 steps):

| Task | Start | Reached | Best constant predictor | Bayes floor |
|---|---|---|---|---|
| mort | 0.753 | 0.0009 | 0.529 | – |
| readm15_disch | 1.184 | 0.0010 | 1.090 | – |
| drug | 0.737 | 0.093 | 0.102 | – |
| los_admit | 2.382 | 0.854 | 2.285 | 0.277 |
| icu_los_24h | 2.208 | 1.531 | 2.069 | 0.333 |

- Drug "passed" while barely beating base rates.
- icu_los_24h "failed" while 26% below any base-rate model and still decreasing. A CPU replication reached 0.60 at 600 steps and 0.58 at 800 steps.
- icu_los_24h's own inputs are only age, sex and the dataset flag (plus the APACHE edge); its floor is reachable in principle but learning is slow.

New rule: for every task, final loss ≤ 95% of the best constant-predictor loss on the same fixed batch, computed with the training
loss definitions and weights. If a binary batch has only one class (constant predictor perfect), that task falls back to the
original ≤ 60%-of-start rule and is listed under `fallback_single_class`. This is a criterion chosen after observing attempt 4, recorded as such.

Measured in attempt 2 (40 steps, batch sizes 512 / icu 256, A100-80GB): median step 0.72 s (max 1.33 s), peak training GPU memory 3.76 GB,
trainer init 7.9 s, 563 cross-task patient-conflict drops. Training targets per task × dataset over 40 steps: mort 15,680 / 4,800,
readm15_disch 20,339, drug 14,772 / 5,313, los_admit 13,600 / 6,880, icu_los_24h 10,117. Evaluation, overfit and resume were not reached.

The CPU smoke result **cannot** gate the full run: `train.py` requires `device == "cuda"` and no overrides. Only the GPU pilot's
`results/combined_train_v3/pilot_main_s612/pilot_result.json` can.

**Attempt 1 defect.** When `pilot.py` was made CPU-safe, a text replacement also rewrote the bodies of the new helpers. `peak()` and
`reset()` called themselves, and on CPU `cuda and ...` short-circuited, so the smoke test could not reach that path. Both helpers are
fixed, and an AST scan of all training code finds no other self-recursive function. Only `pilot.py` changed. Its new hash is recorded
by the new pilot, and `train.py` checks it.

**History.** The first CPU smoke run failed (a task-group list/tuple key bug, fixed in `data.py`). The second run was interrupted when
the Jupyter session ended, after writing its resume-test checkpoint but before any result. It was rerun once and completed (above).

## Acceptance gates (`pilot.py`; all must pass, or exit 1)

| # | Gate |
|---|---|
| 1 | graph `VALIDATED`, report matches the marker, graph code hashes equal build + validation hashes |
| 2 | head widths equal label-vocabulary sizes; drug classes sorted valid ATC-4; drug width ≠ drug-node count |
| 3 | every task's batcher uses its own validated view (cutoff, hidden relations, feature masks) |
| 4 | MIMIC-III contributes no training or selection targets; test labels blanked in memory |
| 5 | gradient probe: each task alone gives finite, nonzero encoder and own-head gradients, and touches no other head |
| 6 | view protections active in the GPU trainer, on real training batches: no hidden or future edges, masked features zero, patient-disjoint, train split, mask-eligible; a duplicate-patient batch is rejected |
| 7 | finite losses and gradient norms over all pilot steps (real AdamW updates) |
| 8 | every active task × dataset received optimisation targets; excluded datasets none |
| 9 | resume: model, optimiser, scheduler, sampler/RNG and step restored; the next 5 batches are identical |
| 10 | validation planning covers every **full** validation set exactly once, patient-disjoint |
| 11 | every task × dataset metric path executes; primary metrics defined; selection score computed (validation, capped) |
| 12 | overfit: on a fixed small **training** batch, every task's loss falls to ≤ 95% of the best constant-predictor loss on that batch (single-class binary batch: ≤ 60% of start). Evidence of input-dependent learning, not of generalisation. Changed after attempt 4 |
| – | measured: step time (median, max), peak GPU memory (training, evaluation), init time, eval time, conflict drops |

## CPU smoke test: measured values (tiny batches; not representative of GPU scale)

| Item | Value |
|---|---|
| Head widths | mort 1, readm15_disch 1, los_admit 10, icu_los_24h 10 (bin 0 masked), drug 496 (dropped 05DB0, B05D, D0586; 2,830 drug nodes) |
| Views | mort / readm15_disch: discharge cutoff, 2 hidden relations, 0 masked columns; los_admit: admission cutoff, 15 hidden relations, 165 masked columns; icu_los_24h: admission + 1.0 d |
| Test rows blanked | 70,402 |
| Training targets per task × dataset (6 steps) | mort 150 / 42, readm15_disch 192, drug 144 / 48, los_admit 126 / 66, icu_los_24h 192 |
| Resume | params, optimiser, scheduler, sampler + step, next batches: all identical |
| Validation coverage | all full validation sets covered exactly once, patient-disjoint (e.g. mort/MIMIC-IV 27,630, readm15_disch 38,702, los_admit/MIMIC-IV 46,339) |
| Overfit (40 steps) | final/initial loss: mort 0.002, readm15_disch 0.001, drug 0.149, los_admit 0.193, icu_los_24h 0.285 |

Validation metrics from the smoke test come from an essentially untrained model on 128 targets. They only show that the code paths
run, and are **not** results.

## GPU pilot

Not run yet. Fill in from `pilot_result.json` once job 2679263 finishes. No runtime or memory figure is claimed before then.
