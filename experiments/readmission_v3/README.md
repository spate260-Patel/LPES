# LPES readmission V3 (local experiment; not in GitHub)

Isolated experiment that improves MiGHT-EHR V2, mainly for readmission, on MIMIC-IV 3.1 and MIMIC-III 1.4.
The V2 graph, sampler and encoder are imported **unchanged** from the repo copy (`<base>/src/newmodel`); every V3 change is a flag.
No repository file, checkpoint or result of V2 is modified. Nothing here is committed or pushed.

## Layout
| Path | Content |
|---|---|
| `preprocessing/audit_readmission.py` | readmission label / cohort audit (both datasets) -> `reports/readmission_audit.md` |
| `preprocessing/prep_v3.py` | history features, discharge features, Track B labels |
| `preprocessing/adults_only_mimic3.py` | MIMIC-III adults only (after the repo's `convert_mimic3.py`) |
| `preprocessing/maps_mimic3.py`, `build_joint.py` | joint MIMIC-IV + MIMIC-III (CareVue-only) graph |
| `src/train_v3.py` | training (V2 + flags `--hist`, `--adapter`, `--readm_label`, `--readm_loss`, `--readm_mult`, `--keep_col`, `--init_ckpt`) |
| `src/head_v3.py` | frozen-encoder readmission heads / loss comparison |
| `src/flat_v3.py` | non-graph HistGradientBoosting baselines |
| `src/evaluate_v3.py` | full metrics, seeds, patient-clustered paired bootstrap |
| `src/run_data_iv.sh`, `src/run_data_m3.sh` | data rebuild (repo pipeline, unchanged code) |
| `src/run_queue.sh`, `config/queue.txt` | sequential, resumable GPU worker (append-only queue) |
| `checkpoints/`, `results/`, `logs/`, `processed/` | symlinks to `/scratch/dpate265/lpes/mightehr/experiments/readmission_v3/` |

## Bases (all on /scratch/dpate265/lpes)
- `mightehr` - MIMIC-IV 3.1 rebuilt with the repo code (V2 artifacts of the original account are not readable from this account).
- `mightehr_m3` - MIMIC-III 1.4 through the same pipeline, adults only.
- `mightehr_joint` - MIMIC-IV graph + MIMIC-III CareVue-only patients mapped into MIMIC-IV space by the repo's `build_external.py`.

## Label tracks (never mixed in one table)
- **Track A (benchmark)**: existing V2/PyHealth label; next admission required; positive = next admission starts < 15 days after this admission STARTS.
- **Track B30 / B15 (clinical)**: alive discharges of the V2 cohort; positive = next admission 0..H days after DISCHARGE; negative only with
  observed follow-up (MIMIC-IV conservative per-patient data-end bound) and no out-of-hospital death within H days. MIMIC-III: censoring cannot be modelled.

## Leakage rules kept
Patient-level split (V2 seed 612; MIMIC-III own split); target visit's drug edges hidden; visit -> concept edges and NPMI from train visits only;
no patient node; validation-only selection; training-only scaling of every new feature; history features use strictly earlier admissions;
discharge features enter only the readmission (and optionally mortality) adapter, never the encoder, LoS or drug heads; lab trajectories use results
with storetime (else charttime) <= dischtime. Joint: only CareVue-only MIMIC-III patients (pre-2008), MetaVision / mixed patients excluded.

## Reproduce
```bash
sbatch --export=ALL,STAGE=cpu src/run_data_iv.sh ; sbatch -G a100:1 --export=ALL,STAGE=gpu src/run_data_iv.sh
STAGE=cpu bash src/run_data_m3.sh ; STAGE=v3 bash src/run_data_m3.sh      # Jupyter node
MIGHTEHR_BASE=/scratch/$USER/lpes/mightehr python preprocessing/prep_v3.py --data mimic4
sbatch src/run_queue.sh                                                       # runs config/queue.txt
python src/evaluate_v3.py --data mimic4 --label A --set test_core --groups "V2=v2base;V3=e2_hist_adp" --ref V2
```

## Results (MIMIC-IV 3.1, test_core, %, validation-selected epochs; full tables in `reports/all_runs_table.md`)
Final model ("E5") = V2 + discharge-feature adapter on the readmission head only (`--adapter readm`), chosen on validation.

| Model (3 seeds, mean ± sd) | Mortality AUROC | Readmission AUROC / AUPR | LoS Acc / AUROC | Drug AUROC / AUPR | Mean AUROC |
|---|---|---|---|---|---|
| V2 baseline | 79.92 ± 0.33 | 67.33 ± 0.25 / 28.53 ± 0.22 | 39.32 / 82.20 | 96.34 / 66.53 | 81.45 ± 0.08 |
| V3 final (E5) | 80.14 ± 0.17 | **71.38 ± 0.46 / 32.59 ± 0.47** | 39.78 / 82.16 | 96.11 / 65.32 | **82.45 ± 0.09** |

- Track A readmission: +4.02 AUROC vs V2, patient-clustered bootstrap 95% CI [+3.27, +4.89] (seed 612). Drug AUROC -0.36 (significant, small).
- Track B30 (discharge-based, censoring handled): V2 76.98 -> V3 77.57; history+adapter variant +0.28 [-0.08, +0.65], not significant.
  Most of the Track A gain comes from current length of stay / discharge destination, which the admit-to-admit label rewards.
- Joint MIMIC-IV + MIMIC-III (CareVue-only) graph: V3 mean AUROC 82.73 (best overall), readmission 71.58.
- MIMIC-III: readmission 70.58 -> 72.26 (not significant; ~75 test positives). IV -> III transfer improves mortality/LoS/drug over CareVue-only training.
- Non-graph HistGradientBoosting with the same discharge features: readmission 72.71 (Track A), 77.55 (B30).
- Frozen-encoder heads: loss choice (natural/weighted/focal/balanced) changes readmission by < 0.2 AUROC; a frozen V2 encoder + adapter head reaches 69.2 val AUROC with all other tasks unchanged.

## Final significance tests (patient-clustered paired bootstrap, 1,000 resamples, 95% CI; V3 = 3 seeds vs V2 = 3 seeds)
| Comparison | Mortality | Readmission | LoS | Drug |
|---|---|---|---|---|
| MIMIC-IV Track A, test_core: V3 vs V2 | +0.22 [-0.45, +0.87] | **+4.05 [+3.31, +4.75]** | -0.04 [-0.11, +0.04] | -0.24 [-0.25, -0.22] |
| MIMIC-IV Track A, test_all: V3 vs V2 | +0.37 [-0.20, +0.94] | **+3.70 [+3.16, +4.23]** | -0.20 [-0.26, -0.14] | -0.27 [-0.28, -0.26] |
| MIMIC-IV Track A: frozen V2 encoder + adapter head vs V2 | +0.34 [-0.26, +1.01] | **+3.38 [+2.67, +4.15]** | 0.00 [-0.05, +0.07] | +0.07 [+0.06, +0.07] |
| MIMIC-IV B30 (clinical label): V3 vs V2 (seed 612) | +0.70 [-0.67, +2.00] | **+0.59 [+0.29, +0.90]** | -0.47 [-0.59, -0.34] | -0.09 [-0.11, -0.08] |
| MIMIC-III: V3 vs V2 (seed 612) | +0.71 [-1.94, +3.55] | +1.68 [-3.41, +6.93] | -0.04 [-0.46, +0.31] | -0.06 [-0.11, -0.00] |
| MIMIC-III: frozen V2 encoder + adapter head vs V2 | 0 | **+2.93 [+0.67, +5.27]** | 0 | 0 |
| Joint graph, MIMIC-IV test visits: V3 vs V2 | +0.27 [-0.84, +1.40] | **+4.06 [+3.23, +4.98]** | -0.28 [-0.42, -0.13] | -0.16 [-0.17, -0.14] |
| CareVue test (22 readmissions): IV->III transfer vs CareVue-only | +5.82 [-0.96, +12.62] | +0.19 [-8.44, +9.62] | +2.27 [+1.42, +3.09] | +0.53 [+0.42, +0.64] |

Reports: `reports/eval_*final*.md`, `eval_*cv*.md`, `eval_joint_A_test_coreiv.md`. Confusion-matrix cells below 10 are shown as `<10`.
A frozen V2 encoder with a discharge-adapter head gives most of the readmission gain (+3.4) while leaving mortality, LoS and drug exactly as V2.

## What is (and is not) in this branch
Included: code, pipeline scripts, queue config, aggregate metrics (`results_aggregate/*/best.json, config.json, history.jsonl, metrics.json`), reports.
Not included (PhysioNet DUA): MIMIC data, processed features/labels, graphs, checkpoints, row-level predictions (`pred_*.npz`), logs. They stay on ASU Sol under `/scratch/<user>/lpes/`.
Aggregate counts below 10 are suppressed in the audit reports.
