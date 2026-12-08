# MiGHT-EHR v2: our improved model

v2 keeps every leak fix from the v1 leak-free baseline and adds data fixes, new features,
a new graph and an improved transformer. **It beats the leak-free baseline on all four tasks,
on exactly the same test visits, and every gain is statistically significant.**

## Results (MIMIC-IV 3.1, patient-level split, test set)

Both models were scored on the **same test visits** (the v1 cohort). The 95% confidence intervals
come from a paired bootstrap with 1,000 resamples.

| Task | v1 leak-free | **v2** | v2 - v1 | 95% CI | Verdict |
|---|---|---|---|---|---|
| Mortality (AUROC) | 77.20 | **79.88** | +2.69 | +0.78 to +4.62 | v2 better |
| Readmission (AUROC) | 63.36 | **67.19** | +3.83 | +2.74 to +4.92 | v2 better |
| Length of stay (AUROC, OvO) | 78.31 | **82.20** | +3.88 | +3.67 to +4.12 | v2 better |
| Drug rec. (AUROC) | 94.69 | **96.22** | +1.53 | +1.50 to +1.55 | v2 better |
| Drug rec. (AUPR) | 60.96 | **66.18** | +5.22 | +5.11 to +5.32 | v2 better |
| **Mean AUROC (4 tasks)** | **78.39** | **81.37** | **+2.98** | | |

Test visits: mortality and readmission 16,202; length of stay 27,732; drug recommendation 18,644.
The drug task is scored on the **cleaned labels** for both models, on the 492 ATC-4 classes both predict.

| Version | Mean AUROC | Comment |
|---|---|---|
| Faithful replication (paper protocol, with leaks) | 84.71 | Inflated by 6 data leaks |
| v1 leak-free baseline | 78.39 | Honest baseline |
| **v2 (this folder)** | **81.37** | Recovers about half the leak cost, with no leaks |

Training: early stopping picked validation epoch 45 (stopped at 75). About 100 s per epoch on one A100,
about 2 hours in total. The checkpoint was selected on **validation only**; the test set was never used for any choice.

## What changed from v1 leak-free

| Change | Why |
|---|---|
| Drug nodes merged by name (6,588 NDC nodes -> 2,391 drugs); NDC 0 and flushes removed | NDC duplicates and the saline hub |
| "Residual codes; unclassified" diagnosis node (CCS 259) removed | Junk hub node |
| Primary diagnosis as its own relation (`primary_in`, seq_num = 1) | The main reason for the visit counts more |
| Procedure code no longer required (v1 cohort kept as `core` for comparison) | v1 discarded about half of all visits; training data grew 1.7-1.9x |
| Cleaned NDC -> ATC-4 drug labels (530 -> 501 classes) | About 28% of v1 drug labels were mapping artefacts (e.g. Neutra-Phos) |
| 63 visit features: age, sex, admission type/location, code counts, history gaps, 16 labs + missing flags | Signals v1 never saw |
| SapBERT concept vectors | Averaged ClinicalBERT matched wording, not meaning |
| NPMI strength used inside attention | Strong co-occurrence links count more than weak ones |
| History attention knows day gaps between visits | 13 days vs 2 years matters |
| No patient node | Removes the visit -> patient -> future visit path entirely |
| Early stopping (patience 30), history capped at 50 visits | Hours instead of days |

Leak protections kept from v1: patient-level 80/10/10 split (seed 612), validation-only model selection,
the target visit's own drug edges hidden, visit -> concept edges and NPMI built from training visits only,
time measured as days since the patient's first visit.

## Files

| File | What it does |
|---|---|
| `prep_v2.py` | Cohort, cleaned labels, visit features, labs, graph (CPU, about 5 min) |
| `feats_v2.py` | SapBERT concept embeddings -> PCA-128 |
| `data_v2.py` | Batch sampler: targets, history with day gaps, 2-hop neighbourhood |
| `model_v2.py` | Relation-aware graph transformer with NPMI-weighted attention and gap-aware history attention |
| `train_v2.py` | DB-MTL training, validation selection, early stopping, resumable |
| `evaluate_v2.py` | v1 vs v2 on the same test visits with paired bootstrap CIs |
| `run_prep_v2.sh`, `run_train_v2.sh` | Slurm jobs for ASU Sol (train job resubmits itself and runs the evaluation) |

## How to run

```bash
sbatch run_prep_v2.sh      # writes processed/v2/
sbatch run_train_v2.sh     # trains, then prints the v1 vs v2 table
```

No MIMIC data or derived files are stored in this repository (PhysioNet data use agreement).

## Limits and next steps

- One training seed so far; the CIs cover test-sample variation, not training randomness. Next: 2 more seeds.
- v2 changes many things at once. Next: an ablation study (no labs, core cohort only, ClinicalBERT instead of SapBERT, no NPMI weights, no time gaps) to find which changes matter.
- Validate on non-MIMIC EHR datasets.

## Follow-up experiments (Nov 2026)

- `patch_ablation.py`, `run_ablate.sh`, `ablate_report.py`: 7 ablations + 2 extra seeds.
- `patch_batch2.py`, `run_batch2.sh`, `baseline_flat.py`, `batch2_report.py`: feature-group ablations,
  v2-lite (3 seeds) and no-graph baselines (gradient boosting, MLP).
- Results: [results_summary/README.md](../../results_summary/README.md). v2 over 3 seeds: 81.47 +/- 0.08 mean AUROC.

## GNN baselines (Dec 2026)

- `model_gnn_baselines.py`: GCN / R-GCN / GraphSAGE / GAT layers that replace only v2's graph layer.
- `train_gnn.py`: copy of `train_v2.py` with `--encoder {gcn,rgcn,sage,gat}` and `--device cpu`.
- `run_gnn_cpu.sh`: Slurm CPU job that trains all four encoders in parallel (`SEED=613 sbatch run_gnn_cpu.sh` for more seeds).
- `gnn_report.py`: builds the comparison table vs v2, MLP and gradient boosting on the same test visits.
- Results: [results_summary/gnn_baselines/README.md](../../results_summary/gnn_baselines/README.md).
