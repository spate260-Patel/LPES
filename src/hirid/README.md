# HiRID recovery, audit and a separate mortality comparison

The Dropbox ZIP transfer is complete, but older Info-ZIP builds can report overlapping
components on large ZIPs. `recover.py` tries Python's independent ZIP implementation;
it does not set `UNZIP_DISABLE_ZIPBOMB_DETECTION`, monkeypatch overlap checks, or accept
CRC/checksum failures. If Python also rejects the ZIP, download the individual archives.

## Run on ASU Sol

Use the existing **mightehr** environment. The default root is
`/scratch/$USER/lpes/datasets/hirid`; `HIRID_ROOT` overrides it. All patient data,
features, models, predictions and reports stay there, outside this checkout.

If `exit` from soldtn says there are stopped jobs, `jobs -l` will show the suspended
`tail -f` process. In the session shown in the conversation it is job 2: `kill %2`,
then `exit` returns to the original compute session. Do processing in an allocation.

```bash
python -m pip install -r src/hirid/requirements.txt
python -m unittest discover -s tests/hirid -v
export HIRID_ROOT="/scratch/$USER/lpes/datasets/hirid"
mkdir -p "$HIRID_ROOT/logs"

# From a node with sbatch available (not soldtn if Slurm tools are absent):
CPU_JOB=$(sbatch --parsable -o "$HIRID_ROOT/logs/cpu_%j.log" src/hirid/run_cpu.sh)
CPU_JOB=${CPU_JOB%%;*}
sbatch --dependency=afterok:"$CPU_JOB" -o "$HIRID_ROOT/logs/models_%j.log" src/hirid/run_models.sh
squeue -u "$USER"
```

The jobs use the same course account as the existing repository jobs. If your current
allocation uses a different account, override `-A` at submission. No GPU is used by the
CPU job. Its checksum, extraction or schema failure prevents the model job from starting.
Review `audit.md` and `protocol.json` before interpreting model output.

Slurm copies batch scripts into a spool directory. Both launchers resolve the real
code from `SLURM_SUBMIT_DIR` when spooled, or from `HIRID_CODE_ROOT` when explicitly
set to the repository root. Direct shell execution also works inside a Jupyter allocation
whose inherited submission directory is unrelated to this checkout.

Alternatively, from an existing CPU allocation, run `python src/hirid/recover.py`,
`python src/hirid/audit.py` and `python src/hirid/prepare.py` in order; submit only the
model job after they succeed. A stopped log viewer is unrelated to the downloaded data.

## What is extracted

1. Validate ZIP member paths; skip only Dropbox's empty `/` directory entry.
2. Reuse an existing outer file only after verifying size and ZIP CRC. Replace incomplete
   files via temporary writes. Python's ZIP CRC/overlap validation remains active.
3. Verify every file listed in the bundled `SHA256SUMS` manifest. This checks consistency
   with the supplied manifest; it does not independently authenticate the source.
4. Unpack reference data and one representation of each raw/merged/imputed table into
   `tables/`, preferring Parquet and falling back to CSV. Reject traversal and tar links.
   Redundant CSV archives remain in `source/` without duplicating their extracted tables.

The 400 GiB declared-output bound applies per ZIP/tar archive; filesystem free-space
checks do not represent the user's personal quota. Existing extracted tar outputs have
a completion marker so successful stages can be reused. The original ZIP is retained.

## Full-table audit

`reports/audit.md` links the aggregate outputs conceptually; actual artifacts are:

- `inventory.json`: every table, partition count, exact row count, columns and types.
- `column_profiles.json`: every column's exact null count; numeric mean/std/min/max;
  approximate distinct values and approximate reservoir quantiles (8192-value reservoir).
- `observation_variables.csv`: exact per-variable rows/admission counts, quality flags,
  numeric distributions. Does not silently call these variable IDs physical columns.
- `pharma_variables.csv`: counts by drug ID and recorded dose unit.
- categorical count CSVs: sex, outcome, status flags, routes and units where present.
- `availability_lags.json`: missing entry timestamps, negative lags and lag quantiles.
- `task_compatibility.json`: what the standard release can and cannot evaluate.

All partitions are scanned, without loading whole clinical tables into pandas. Reference
tables and their original labels/units remain in `tables/reference_data/`. Exact duplicate
event detection, clinical adjudication of outliers, unit harmonization and a drug ingredient
crosswalk are not performed by this initial audit. No raw row samples are exported.

## Model comparison: what it means

The original v2 predicts next-admission hospital mortality and requires ICD/CCS and
longitudinal visit inputs. HiRID cannot link repeat stays to the same person. The
existing checkpoint is **not scored on an incompatible target**, and no four-task mean
is produced. Readmission, next-admission death and prescription recommendation are
reported as blocked rather than fabricated. The standard general table also lacks a
verified discharge timestamp; last observation is not labelled true ICU length of stay.

This runnable first experiment is **HiRID-only retraining for ICU discharge mortality**:

- Adults with alive/dead ICU discharge status, valid heart-rate measurement at or after
  24 hours as an observation-supported retention proxy, and at least one usable predictor.
  This proxy selects a particular cohort and is not proof of a recorded discharge time.
- Both measurement and entry timestamps must fall by the 24-hour landmark. Unknown
  entry times are excluded. Invalid/out-of-range/not-measured/censored status bits are
  excluded; duplicate measurement timestamps retain the latest available entry.
- Six four-hour bins of 26 fixed raw variable IDs, mean/min/max/last, missingness, counts,
  and age/sex. IDs come from the data authors' published variable reference, not outcome
  correlations. Variables are kept separate in their native HiRID units.
- One stratified 70/15/15 stay split, seed 612. Train-only clipping/scaling. A stay's bins
  are never split apart. True person-disjointness cannot be proven from this release.
- HGB with fixed hyperparameters; MLP and graph trained with seeds 612/613/614.
  Neural checkpoints and F1 thresholds are selected on validation only. Each trained
  model is tested after selection; all specified seeds are retained.
- The MLP uses the existing baseline's 512/256 hidden-layer design. The graph reuses
  `src/newmodel/model_v2.py::MiGHTv2`, with within-stay bin nodes and directed earlier-bin
  edges in place of the original ICD/drug/longitudinal graph. This is an **architecture
  adaptation**, not the same graph and not validation of the original MIMIC checkpoint.
  HGB/MLP see all the same bin features, flattened. Graphs share no nodes across stays.

`processed/icu_mortality/protocol.json` records the exact cohort, labels, features and split.
`processed/icu_mortality/models/comparison.json` contains AUROC, AUPRC, base rate, Brier,
ECE, F1/precision/recall and paired bootstrap confidence intervals for graph-minus-baseline
differences. Those CIs resample stays, condition on trained models, and cannot account
for hidden repeat persons. Report training-seed variation separately.

For a genuine frozen-model **external validation**, first construct a matching ICU
landmark task and harmonized available features in MIMIC, train on MIMIC alone, and keep
HiRID as the external test. That is a follow-up study, not what these HiRID-only scores show.

## Evidence and verification limits

Source schema: https://hirid.intensivecare.ai/structure-of-the-published-data

Variable-ID reference: https://github.com/ratschlab/HIRID-ICU-Benchmark/blob/bee770094bf8389920bc09823895b87e09a563dd/preprocessing/resources/varref.tsv

ZIP compatibility bug: https://bugzilla.redhat.com/show_bug.cgi?id=2359844

Local tests use synthetic records only. The actual Sol dataset, course queue, installed
DGL/CUDA build and actual model scores must be validated by running this workflow on Sol.
The CPU workflow runs the complete synthetic integration suite after recovery, requires
the SQL and graph dependencies, and refuses to advance with skipped dependency checks.
