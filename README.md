# MiGHT-EHR Replication (MIMIC-IV 3.1)

From-scratch replication of **MiGHT-EHR: A Multi-task Graph Transformer for Heterogeneous Temporal EHRs**
(Rayas, Wang, Turaga). It serves as the baseline for our follow-up research.

We build two versions of the same model:

| Version | What it is |
|---|---|
| **faithful** | Copies the paper exactly, including its evaluation flaws |
| **leakfree** | Same model with the data leaks removed. **This is our real baseline.** |

> **Data is NOT in this repo.** MIMIC-IV is credentialed data (PhysioNet DUA). Every teammate must
> have their own PhysioNet access. Never commit anything from `dataset/`, `processed/`, `ckpt/`,
> `results/` or `logs/` (blocked by `.gitignore`).

## Folder layout (on ASU Sol)
To use another location: `export MIGHTEHR_BASE=/your/path`.

## Setup (once)

```bash
module load mamba/latest
mamba create -n mightehr -c conda-forge python=3.10 -y && source activate mightehr
pip install torch==2.4.0 --index-url https://download.pytorch.org/whl/cu124
pip install dgl -f https://data.dgl.ai/wheels/torch-2.4/cu124/repo.html
pip install -r requirements.txt && pip install --no-deps pyhealth==1.1.6
# DGL needs the conda C++ library on Sol:
mamba install -n mightehr -c conda-forge libstdcxx-ng -y
conda env config vars set -n mightehr LD_LIBRARY_PATH=$CONDA_PREFIX/lib DGLBACKEND=pytorch
```

## Pipeline (run in order)

| # | Script | Output | Hardware |
|---|---|---|---|
| 1 | `src/step1_preprocess.py` | visits, ICD->CCS codes, NDC drugs, concept text | CPU, ~30 GB, 2 min |
| 2 | `src/step2_labels.py` | 4 task labels + faithful (90/10 visit) and leak-free (80/10/10 patient) splits | CPU, 2 min |
| 3 | `src/step3_graph.py` | `graph_faithful.bin`, `graph_leakfree.bin` (5 node types, 18 relations, NPMI) | CPU, 64 GB, 5 min |
| 4 | `src/step4_concept_feats.py` | Bio_ClinicalBERT + PCA-128 concept features | GPU, 2 min |
| 5 | `src/step5_transe.py --mode faithful` and `--mode leakfree` | TransE patient/visit features | GPU, 5 min each |
| 6 | `sbatch --export=MODE=faithful src/run_train.sh` (or `MODE=leakfree`) | model training with DB-MTL | A100, ~2 min/epoch |
| 7 | `src/evaluate.py --mode faithful` (or `leakfree`) | metrics table, Δp vs MulT-EHR, calibration | CPU |

`model.py` = the encoder (Eqs 5–12). `data.py` = subgraph batcher (history visits + 2-hop sampling).

**Sol notes:** class QOS allows 960 GPU-minutes in flight per user and 24 h per job, so `run_train.sh`
trains in pieces (`--time_budget_min`) and resubmits itself, resuming from `ckpt/<mode>_last.pt`.
Edit the `#SBATCH -A` (account) and `#SBATCH -o` (log path) lines to your own before submitting.

## Reproduction check vs the paper

| Item | Ours | Paper |
|---|---|---|
| Patients / visits | 223,452 / 546,028 | exact |
| Diagnosis / procedure / drug nodes | 280 / 231 / 6,588 | exact |
| Membership + next_visit + NPMI edge counts (Table 6) | all match | exact |
| LoS / drug-rec observations | 277,438 / 187,224 | exact |
| Mortality / readmission observations | 163,290 | 160,388 (1.8% off) |
| Drug labels | 530 (ATC-4) | 556 |

## Results (MIMIC-IV test, %, from evaluate.py)

| Metric | Paper MiGHT-EHR | Ours faithful (test-selected, ep 195) | Ours leak-free (val-selected, ep 70) |
|---|---|---|---|
| Mortality AUROC / AUPR | 78.84 / 8.71 | 90.26 / 29.01 | 77.20 / 8.41 |
| Readmission AUROC / AUPR | 83.73 / 85.50 | 67.02 / 26.06 | 63.36 / 23.13 |
| LoS Acc / AUROC / F1 | 39.16 / 79.26 / 38.88 | 40.30 / 83.28 / 36.17 | 35.71 / 78.31 / 31.63 |
| Drug AUROC / Jaccard / AUPR | 97.00 / 40.81 / 68.75 | 98.27 / 63.10 / 83.80 | 94.85 / 44.74 / 63.62 |
| **Mean AUROC** | **84.71** | **84.71** | **78.43** |
| ECE mortality / readmission | 0.461 / 0.241 | 0.058 / 0.046 | 0.060 / 0.156 |

- The faithful protocol inflates mortality (AUPR 3x) and drug recommendation (AUPR +15) through leakage.
- Leak-free numbers match the paper on mortality, LoS and drug AUROC; **leak-free = our baseline (78.43)**.
- Readmission cannot be matched: the paper's AUPR ~ AUROC implies a ~50% positive test set, unlike
  PyHealth's 15-day label (14% positive).
- Prior correction (undo balanced training) lowers mortality ECE to 0.003 (faithful 0.007).

## Data leaks in the original protocol (fixed in `leakfree`)

| # | Leak | Fix |
|---|---|---|
| 1 | Target visit is linked to its own prescriptions = the drug-rec labels | hide target visit's `prescribed` edges when sampling |
| 2 | visit → patient → future visit reveals whether/what the next visit is (mortality, readmission labels) | drop `makes`/`made_by` relations |
| 3 | TransE features trained on all edges incl. future and test | TransE on own `diagnosed` + `treated` only; patients = 0 |
| 4 | NPMI co-occurrence edges computed with test visits | NPMI on train visits only |
| 5 | Visit-level split: 75.8% of test visits belong to training patients | patient-level 80/10/10 split |
| 6 | Best checkpoint chosen on the test set | select on validation |

Also: leak-free uses per-patient relative time (days since first visit) instead of a global
timeline, since MIMIC shifts dates per patient; concept nodes only aggregate training visits.

## Choices the paper does not specify

- Drug labels at ATC level 4; NDC "0" kept as a node (the paper's 6,588 count includes it).
- Neighbour sampling: all in-edges into visits, 10 per relation into other nodes.
- Drug temperature: T = 0.1^(epoch/100), floor 0.1.
- One shared PCA over all concept types; concept features scaled to mean norm 1.
- Labels follow PyHealth: mortality = next visit's in-hospital death; readmission = next admission
  within 15 days (admit-to-admit); LoS = 10 PyHealth buckets. Clinical variants
  (`y_mort_inhosp`, `y_readm30`) are also saved in `labels.parquet`.

## v2: improved model (src/newmodel)

On the same test visits, v2 raises mean AUROC from **78.39 (v1 leak-free) to 81.37 (+2.98)**,
with statistically significant gains on all four tasks (mortality +2.7, readmission +3.8,
length of stay +3.9, drug recommendation +1.5 AUROC / +5.2 AUPR).
Details: [src/newmodel/README.md](src/newmodel/README.md).

**Standard GNN baselines** (only v2's graph layer swapped, 3 seeds): GraphSAGE 81.77 ± 0.06 edges v2 (81.47 ± 0.08), R-GCN
81.36 and GAT 81.35 tie, and relation-agnostic GCN 81.15 is worse. All GNNs beat v2 on drug AUPR.
Details: [results_summary/gnn_baselines/README.md](results_summary/gnn_baselines/README.md).

## v3: one graph over four datasets, joint training (src/combined_graph_v3, src/combined_train_v3)

A single heterogeneous temporal graph over MIMIC-IV, MIMIC-III, INSPIRE and HiRID (10 node types, 44 relations, 757,371 visits;
validated 44/44), and the v2 graph transformer trained jointly on five tasks with per-task leak-free views. Three seeds; the test
set was evaluated once with frozen selections. MIMIC-IV mortality ties v2 on the same test admissions (0.808 vs 0.802); drug
ranking is below v2. **Protocol v3** (mortality selected on MIMIC-IV only; 3 seeds, tested once) **beats v2 on MIMIC-IV
mortality: 0.813 vs 0.802 on the same test admissions (+1.1 [+0.4, +1.8]).** A 3-seed drug-only model beats joint training by 16
per-visit AP points on test (0.734 vs 0.573) and v2 on shared drug classes (0.734 vs 0.627, exploratory).
Graph: [src/combined_graph_v3/README.md](src/combined_graph_v3/README.md) | training: [src/combined_train_v3/README.md](src/combined_train_v3/README.md) |
results: [results_summary/combined_v3/README.md](results_summary/combined_v3/README.md). `src/combined/` is the earlier combined
pipeline that v3 supersedes.

## Repository layout

| Path | Contents |
|---|---|
| `src/` (step1–5, `train.py`, `evaluate.py`) | v1 replication of MiGHT-EHR (faithful and leak-free) |
| `src/newmodel/` | v2 model, ablations, no-graph baselines, standard GNN baselines |
| `src/external/`, `src/mimic3/`, `src/analysis/` | zero-shot external validation, MIMIC-III pipeline, dataset analyses |
| `src/combined/` | first combined four-dataset pipeline (superseded) |
| `src/combined_graph_v3/`, `src/combined_train_v3/` | v3 graph build and joint training |
| `experiments/readmission_v3/` | readmission study: label audit, discharge adapter, bootstrap reports ([README](experiments/readmission_v3/README.md)) |
| `results_summary/` | aggregate results only (no patient-level data) |
| `docs/presentations/`, `docs/reports/` | meeting decks (with build script) and result reports |
| `research/` | dataset-access research and its deck |

Data, processed graphs, checkpoints, logs and raw results stay on Sol and are git-ignored (PhysioNet DUA).

## What has been pushed

A dated log of every contribution to this repository (branches, pull requests, results): [HISTORY.md](HISTORY.md).

## Results summary

All results so far (replication, leak-free baseline, v2, ablations, no-graph baselines):
[results_summary/README.md](results_summary/README.md).

## External validation (MIMIC-III, INSPIRE)

MIMIC-IV-trained models tested without retraining on MIMIC-III (same hospital, 2001-2012 ICU) and INSPIRE
(Seoul National University Hospital, surgical). v2 keeps 77.4 mean AUROC on MIMIC-III (76.8 on the 2001-08
CareVue patients that cannot overlap MIMIC-IV) and drops to 65.3 on INSPIRE, where the graph beats the
no-graph MLP by 3.4 points. Results: [results_summary/external/README.md](results_summary/external/README.md).
Code and run order: [src/external/README.md](src/external/README.md); dataset analyses in `src/analysis/`;
MIMIC-III training pipeline in `src/mimic3/`.

Dataset EDA (MIMIC-IV, HiRID): see branch dataset-eda/mimic4-hirid-2026-11-20.

## License and copyright

© 2026  Shreel Dipakkumar Patel, Dakshkumar Jignesh Patel, Jay Pareshbhai Patel, Naimish Hareshbhai Shiyani

Developed as a course project for CSE 576: Topics in NLP, Fall 2026, at Arizona State University.
Course instructor: Dr. Vivek Gupta.

**License.** The code, documentation, presentations and aggregate results in this repository are released under the
[MIT License](LICENSE).

**Not covered by this license.**
- **Datasets.** MIMIC-IV, MIMIC-III, INSPIRE and HiRID are not included and are not redistributed. Each must be obtained
  from PhysioNet under its own credentialed data use agreement. Derived patient-level files (processed graphs, features,
  checkpoints, predictions) are never committed.
- **Third-party software and models**, used under their own licenses: PyTorch, DGL, PyHealth (ICD/NDC → CCS/ATC mappings),
  scikit-learn, Hugging Face Transformers, and the pretrained Bio_ClinicalBERT (Alsentzer et al., 2019) and SapBERT
  (Liu et al., 2021) models. The Clinical Classifications Software (CCS) is published by AHRQ / HCUP.
- **MiGHT-EHR** (Rayas, Wang and Turaga): the model is re-implemented here from the paper's equations; no code from the
  original authors is included.

