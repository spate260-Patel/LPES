# combined_graph_v3: one heterogeneous temporal graph over MIMIC-IV, MIMIC-III, INSPIRE and HiRID

**Purpose.** Data preparation and graph construction only, for later training and fine-tuning of the existing
mortality, readmission, length-of-stay and drug-recommendation tasks. Nothing in this folder trains a model.

This folder supersedes `src/combined/` for graph building. That folder, `processed/combined/`, the v2 graph
(`processed/v2/`) and the external converters (`external/`) are read where useful and never modified.

| Document | Contents |
|---|---|
| [GRAPH_DESIGN.md](GRAPH_DESIGN.md) | node and edge types, features, temporal views, harmonisation choices, diagrams |
| [DATASETS_AND_LABELS.md](DATASETS_AND_LABELS.md) | verified schemas, task definitions, cutoffs, eligibility, masks, limitations |
| [MAPPINGS.md](MAPPINGS.md) | mapping sources, confidence rules, coverage, unit conversions, unresolved concepts |
| [VALIDATION.md](VALIDATION.md) | checks run, results, failures found and fixed, open issues |
| [RUNBOOK.md](RUNBOOK.md) | Slurm submission, dependencies, monitoring, restart, completion checks |

## Directory structure

```
src/combined_graph_v3/
  config.py              paths, seeds, thresholds, code-version stamp
  hirid_brands_v3.py     audited Swiss brand -> generic table with confidence classes
  extract_sources.py     stage 1  per-dataset source tables + provenance        (CPU, DuckDB)
  build_graph_v3.py      stage 2  splits, labels/masks, vocabularies, graph      (CPU)
  concept_embed_v3.py    stage 3  SapBERT + PCA-128 concept features            (CPU; GPU optional)
  validate_v3.py         stage 4  checks, leakage audit, aggregate report        (CPU, no training)
  graph_loader.py        GraphV3 / TaskBatcher: the interface training code must use
  env.sh, run_stage*.sh, submit_all.sh   Slurm jobs
processed/combined_graph_v3/       outputs (git-ignored, patient-level, stays on Sol)
logs/combined_graph_v3/            Slurm logs + submissions.txt
```

## Prerequisites (all verified on Sol)

- conda env `~/.conda/envs/mightehr` (torch 2.4, DGL, DuckDB, pyhealth 1.1.6, transformers).
- v2 artifacts: `processed/{visits,labels,vocab_*}`, `processed/v2/{labels_v2, visit_feats_v2, graph_v2, drug_labels_v2,
  feat_stats_v2, transe_foldin_leakfree, vocab_drug_v2}`, `processed/concept_feats.pt`.
- external converters' outputs: `external/{mimic3,inspire}/`, `external/maps/`.
- raw data: `dataset/{mimic-iv-3.1, mimic-iii-1.4, inspire-1.4.2}`, HiRID tables and `processed/v2_external`
  under `/scratch/$USER/lpes/datasets/hirid`.
- SapBERT in the HF cache `/scratch/$USER/lpes/mightehr_work/hf_cache` (already present).
- Optional: the PhysioNet "MIMIC-III CareVue subset" v1.4 files PATIENTS + ADMISSIONS (+ ICUSTAYS) in `MIMIC3_CAREVUE_SUBSET_DIR`, used only with `--mimic3_policy official_subset` (DATASETS_AND_LABELS.md §5).

## Quick start

```bash
cd ~/lpes/mightehr/src/combined_graph_v3
bash submit_all.sh                                    # 4 CPU jobs chained with afterok
squeue -u $USER -n v3_extract,v3_build,v3_embed,v3_validate
test -f ~/lpes/mightehr/processed/combined_graph_v3/VALIDATED && cat ~/lpes/mightehr/processed/combined_graph_v3/reports/validation.md
```

## Outputs (`processed/combined_graph_v3/`)

| File | Contents |
|---|---|
| `graph.bin` | DGL heterograph: 10 node types, 44 relations; visit data `t_admit, t_disch` (float64), `t_rel_days, visit_idx, last_vid, ds, is_train`; edge data `w` (NPMI) and `conf` (mapping confidence) |
| `visits.parquet` | visit index: `vid, ds, subject, hadm_id, split, visit_idx, last_vid, t_admit, t_disch(_raw), disch_before_admit, subgroup, next_planned, patient_era, apache_raw, apache_hours, mimic3_status, eval_primary` |
| `labels.parquet` | per task `y_*`, mask `m_*`, reason `r_*` for mort, readm, readm_unplanned, readm15_disch, los, drug, icu_los, icu_los_24h (+ `core_*` v1 cohorts, `icu_los_days`, `icu_los_capped_28d`, `current_visit_death` for cohort definitions only) |
| `drug_labels.parquet`, `drug_vocab.json` | ATC-4 drug-recommendation targets (vid, atc4) and label vocabulary |
| `features.pt` | `x` [V, 70] clinical + dataset/availability features, `observed` mask, `transe` [V, 128], `names`, `groups` |
| `concept_feats.pt` | 128-d concept inputs per node type (SapBERT + PCA on concept text) |
| `concepts.parquet` | every concept node: type, index, key, text, source datasets, provenance |
| `mappings/` | `dx_map`, `px_map`, `drug_map`, `drug_atc` (parquet), `apache_bridge.csv`: source code → node, method, confidence, counts |
| `relations.json` | relation metadata (src, dst, kind, which visits it is built from, edge weight) |
| `task_views.json` | per-task prediction cutoff, hidden relations, masked feature groups + global leakage rules |
| `preprocessing.json` | every fitted/derived parameter and where it was fitted |
| `manifest_*.json` | build configuration, seed, git commit and file hashes per stage |
| `reports/` | `build_report.json`, `graph_report.{md,csv}`, `validation.{md,json}` (aggregate only) |
| `stage1_sources/<ds>/` | stage-1 tables with provenance + `report.json` coverage |
| `VALIDATED` or `VALIDATION_FAILED` | completion marker written by stage 4 |

Training code must load the graph through `graph_loader.py` and build batches with `PatientDisjointBatches`
(GRAPH_DESIGN.md §Loader interface), because the temporal leakage rules and the one-target-per-patient rule are
enforced at sampling time. The r1 build is kept, stale, in `processed/combined_graph_v3_r1_stale/` (RUNBOOK.md §Build history).
