# Runbook: build combined_graph_v3 on ASU Sol

All four stages are CPU jobs. GPUs are not needed: SapBERT embeds about 5k short concept texts in under a minute on CPU.
**No stage trains a model.**

## Verified Slurm settings

Taken from the existing `src/newmodel/run_*.sh` and checked with `sacctmgr show assoc user=$USER` and `sacctmgr show qos class`:
account `class_cse57669240fall2026`, partition `public`, QOS `class` (max wall 1 day).

| Stage | Script | Job name | CPUs | Memory | Time limit | Measured (dev build) |
|---|---|---|---|---|---|---|
| 1 extract | `run_stage1_extract.sh` | v3_extract | 8 | 64G | 3 h | 2 min, 5.9 GB peak (lab scans limited to 3M rows; the full scan adds the 2.6 GB-compressed MIMIC-IV labevents pass) |
| 2 build | `run_stage2_build.sh` | v3_build | 8 | 48G | 2 h | 1 min 40 s, 13.2 GB peak |
| 3 embed | `run_stage3_embed.sh` | v3_embed | 4 | 16G | 1 h | < 1 min |
| 4 validate | `run_stage4_validate.sh` | v3_validate | 4 | 32G | 1 h | 27 s, 5.6 GB peak |

Logs: `~/lpes/mightehr/logs/combined_graph_v3/<jobname>_<jobid>.out`. Every log ends with `stage … exit code N` and the
`/usr/bin/time` peak memory. Submissions are appended to `logs/combined_graph_v3/submissions.txt`.

## Submit

```bash
cd ~/lpes/mightehr/src/combined_graph_v3
bash submit_all.sh                     # prints the 4 job ids; each stage waits for the previous one (afterok)
```

Variants:
```bash
# official MIMIC-III CareVue subset (PATIENTS + ADMISSIONS [+ ICUSTAYS] from PhysioNet mimic3-carevue 1.4); explicit opt-in,
# separate output folder. Subset records may train but are never primary evaluation (see DATASETS_AND_LABELS.md §5)
MIMIC3_CAREVUE_SUBSET_DIR=/scratch/$USER/lpes/mimic3-carevue-1.4 EXTRA="--mimic3_policy official_subset" \
  V3_OUT=$HOME/lpes/mightehr/processed/combined_graph_v3_officialsubset bash submit_all.sh
# explicit unverified CareVue policy, into its own folder (never overwrites the default build)
EXTRA="--mimic3_policy carevue_unverified" V3_OUT=$HOME/lpes/mightehr/processed/combined_graph_v3_carevue_unverified bash submit_all.sh
```

## Monitor

```bash
squeue -u $USER -n v3_extract,v3_build,v3_embed,v3_validate
sacct -u $USER -n -X -S today --name v3_extract,v3_build,v3_embed,v3_validate -o JobID,JobName,State,Elapsed,MaxRSS
tail -n 30 $(ls -t ~/lpes/mightehr/logs/combined_graph_v3/*.out | head -1)
```
If a stage fails, the later stages show `DependencyNeverSatisfied`. Cancel them with `scancel <ids>` and restart (below).

## Restart / resume (safe)

Each stage overwrites only its own outputs inside `$V3_OUT`. Earlier graphs (`processed/v2`, `processed/combined`,
`external/`) are never written, and `env.sh` refuses any `V3_OUT` whose folder name does not start with `combined_graph_v3`.
```bash
FROM=2 bash submit_all.sh     # stage 1 outputs exist: rebuild graph, embeddings, validation
FROM=3 bash submit_all.sh     # only embeddings + validation
FROM=4 bash submit_all.sh     # only validation
```
Interactive (inside an allocation, not on a login node): `source env.sh && $PY validate_v3.py`.

## Completion check

The build is complete **only** if:
```bash
test -f ~/lpes/mightehr/processed/combined_graph_v3/VALIDATED && cat ~/lpes/mightehr/processed/combined_graph_v3/reports/validation.md
```
Required files: `graph.bin, visits.parquet, labels.parquet, drug_labels.parquet, drug_vocab.json, features.pt,
concept_feats.pt, concepts.parquet, relations.json, task_views.json, preprocessing.json, manifest_build.json,
manifest_embed.json, mappings/{dx_map,px_map,drug_map,drug_atc}.parquet, mappings/apache_bridge.csv,
reports/{build_report.json, graph_report.md, graph_report.csv, validation.json, validation.md}, stage1_sources/<4 datasets>/`.
A `VALIDATION_FAILED` marker means at least one check failed. Read `reports/validation.md` and do not train on that build.

## Build history

| Build | Folder | Status |
|---|---|---|
| r1 | `processed/combined_graph_v3_r1_stale/` (moved from `combined_graph_v3`; `VALIDATED` renamed `VALIDATED_r1`; `STALE` note with provenance) | jobs 2672151-2672154, 34/34 under the r1 code (git c02d8ec + v3 files hashed in its manifests). **Stale**: superseded by r2 (batching rule, float64 times, readmission/LoS views, MIMIC-III subset rules) |
| r2 | `processed/combined_graph_v3/` | see `submissions.txt` and `reports/validation.md` |

r1 logs are kept as `logs/combined_graph_v3/v3_*_267215[1-4].out`; r2 job logs get new job ids in the same folder.

## Data handling

All outputs are patient-level derived data under the PhysioNet / HiRID / INSPIRE data use agreements. They stay on Sol, and
`/processed` and `/logs` are git-ignored. Only aggregate reports may be copied into `results_summary/`.
