# HiRID conversion and frozen v2 diagnostics

Convert HiRID to the established LPES external file format and run the saved v2 graph.
This workflow estimates no models, scalers, embeddings or thresholds. It preserves the
original architecture, heads, weights and temperature. The previous HiRID training
experiment and launcher were removed; original LPES training files are never invoked.

The actual Sol audit completed: 33,905 general records, 776,921,131 raw observations,
16,270,399 administrations, 225,762,288 merged records and 56,063,371 imputed records.
These are different processing stages, not disjoint patient cohorts. All inspected
source files were readable after fixing the reference CSV parser.

## Scope and limits

The supplied metadata verifies 63 clinical feature names, saved source statistics,
20 raw variable IDs for 15 lab features, and the standard saved v2_best.pt checkpoint.
Dictionary mappings do not guarantee measurement coverage; conversion reports coverage.

HiRID lacks matched diagnosis/procedure concepts and linked admission histories.
The graph run is therefore a **missing-input diagnostic**: new visits are disconnected,
with zero TransE inputs and saved source means for unavailable clinical fields.
The original model class and graph schema are preserved. Predictions show its response
to these incomplete inputs; they cannot establish full graph performance.

| Original output | Scoring blocker |
|---|---|
| Next-admission hospital death | ICU discharge death is a different endpoint; no linked next admission. |
| Readmission | HiRID IDs identify stays; repeat stays cannot be linked to a person. |
| Hospital LOS | No matching hospital discharge time; last ICU measurement is not discharge. |
| Prescription recommendation | No verified administration-to-prescription/ATC mapping and original eligibility. |

No reusable non-graph fitted model was found in the supplied inventory. Existing
baseline_flat.py and external/flat_external.py fit models and save predictions:
**never run/import them for this task**. Inference needs existing fitted weights,
the exact feature order, any scaler and the saved top-drug ordering. Missing artifacts
never trigger refitting. A full graph-versus-flat comparison remains blocked.

## Convert first on Sol

Use the explicit interpreter; the environment prompt previously pointed to another Python.
Submit from a terminal with sbatch, such as the Jupyter compute node, not soldtn.

~~~bash
cd "$HOME/lpes/hirid_workflow"
git fetch origin codex/hirid-recovery-and-benchmark
git merge --ff-only FETCH_HEAD

export HIRID_ROOT="/scratch/$USER/lpes/datasets/hirid"
export MIGHTEHR_BASE="$HOME/lpes/mightehr"
export HIRID_CODE_ROOT="$PWD"
export HIRID_PYTHON="$HOME/.conda/envs/mightehr/bin/python"
mkdir -p "$HIRID_ROOT/logs"

sbatch --chdir="$HIRID_CODE_ROOT" \
  --output="$HIRID_ROOT/logs/convert_%j.log" src/hirid/run_frozen.sh convert
~~~

The job runs non-fitting tests, then conversion. SQL and original-model inference
integration tests run when their dependencies are available on Sol. The inference
fixture uses tiny synthetic records and no gradient updates. Jobs never upgrade packages.
requirements.txt adds DuckDB to the existing LPES environment.

Because saved normalization lacks unit labels, conversion verifies original MIMIC units
once by scanning MIGHTEHR_BASE/dataset/mimic-iv-3.1/hosp/labevents.csv.gz.
It caches unit counts in HIRID_ROOT/reports/v2_target_units.json, estimating no scaling
parameters. A changed source file or saved statistics invalidates the cache.
Missing files or inconsistent nonempty units stop conversion. Missing unit counts are
reported; each dimensioned item must also have verified expected nonempty units.

Monitor with the printed job ID, e.g.:
~~~bash
tail -n 60 "$HIRID_ROOT/logs/convert_123.log"
~~~

The default output is HIRID_ROOT/processed/v2_external. It must be a new directory.
Choose another name with HIRID_FROZEN_DATA under HIRID_ROOT/processed for a rerun;
existing results are never overwritten. The completed audit need not be repeated.

## Mapping and preprocessing

Raw measured observations are used, rather than the 18-variable imputed stage.
The original v2 uses last labs over whole hospital encounters; this adapter uses last
accepted labs over observed ICU encounters beginning at ICU admission. These windows
differ. This is not a prospective or first-24-hours evaluation.

Resolve corrections at each stay/variable/time using latest entry time before filtering,
so a later invalidation cannot resurrect an earlier value. Ties use correction/final
priority and deterministic status/value ordering. Exclude out-of-range, invalidated,
not-measured and censored statuses (bits 1, 2, 32, 64, 128), unknown statuses, preliminary
or unknown result types, nonfinite values and pre-ICU measurements. Null/blank, final
and corrected types are accepted. Exclusion counters may overlap.

| Feature | HiRID IDs | Conversion to original-model units |
|---|---|---|
| Creatinine | 20000600 | umol/L / 88.4 -> mg/dL |
| Sodium; potassium; chloride | 20000400; 20000500; 24000439 | mmol/L -> mEq/L, numerically equal for monovalent ions |
| BUN | 20004100 (urea) | mmol/L * 2.80134 -> mg/dL nitrogen, not total urea |
| Glucose | 20005110, 24000523, 24000585 | mmol/L * 18.0156 -> mg/dL |
| Hemoglobin | 20000900, 24000836 | g/L / 10 -> g/dL |
| WBC; platelets | 20000700; 20000110 | G/L -> K/uL, numerically equal; G means giga-counts |
| Total bilirubin | 20004300 | umol/L / 17.1037 -> mg/dL |
| Albumin | 24000605 | g/L / 10 -> g/dL |
| Lactate | 24000524, 24000732, 24000485 | mmol/L unchanged |
| INR | 24000567 | dimensionless, unchanged |
| Magnesium | 24000230 | mmol/L / 0.4114 -> mg/dL |
| Total calcium | 20005100 | mmol/L / 0.2495 -> mg/dL; ionized calcium excluded |
| Bicarbonate | no accepted mapping | Arterial 20004200 is not substituted for serum item 50882 |

Each mapped ID, analyte label and unit is checked. Blood/serum, bedside/central and
arterial/venous assay differences remain explicit in the manifest; physical unit
conversion alone does not establish clinical equivalence. Converted values use only
the saved MIMIC clip bounds, means and standard deviations. Missing labs get normalized
zero and missing flag one, as in v2.

Unavailable admission categories, diagnosis/procedure counts, history, all-lab abnormal
fraction and all-lab absence use **saved MIMIC training means**. No clinical absence is
inferred from missing tables. HiRID demographics are deidentified/binned.

| Output | Contents |
|---|---|
| visits.parquet | Every general-table stay; HiRID ID as encounter ID. Person ID and original task labels null, all scoring masks false. ICU discharge status retained only descriptively. |
| feats.pt | Exact source-order features and names, plus 128-dimensional zero TransE inputs. |
| dx/prim/px/rx/dl.parquet | Typed empty tables declaring unavailable concepts/labels. |
| last_labs.parquet | Selected raw/converted measurements, original IDs and times for local review. |
| feature_observed.npz | Per-stay feature provenance mask and feature order. |
| conversion.json | Coverage, clipping/exclusions, mappings, source references, limitations and checksums; published only on successful completion. |

Files follow the existing external format and remain outside git. Original external
eval_external.py does not support HiRID's unavailable labels; use the dedicated runner.
Do not pass these diagnostic tables into training.

## Run the frozen graph after successful conversion

~~~bash
sbatch --chdir="$HIRID_CODE_ROOT" \
  --output="$HIRID_ROOT/logs/frozen_%j.log" src/hirid/run_frozen.sh infer
~~~

The default CPU job needs no GPU. CUDA requires a suitable Sol GPU allocation plus
HIRID_DEVICE=cuda. The standard v2_best.pt is selected in advance, without consulting
HiRID outputs. The Python runner accepts an explicit saved checkpoint if needed.

~~~bash
cat "$HIRID_ROOT/processed/v2_external_predictions/summary.txt"
~~~

summary.json records probability distributions, entropy, class counts, original artifact
hashes before/after, and scoring blockers. predictions.npz stores stay IDs and original
mortality/readmission/LOS/drug probabilities. Drug temperature follows the saved
checkpoint's schedule, with no HiRID calibration. A full accuracy comparison and
non-graph inference remain blocked as described above. Code availability does not mean
that real HiRID inference has already run.

## Retained recovery and audit

recover.py preserves ZIP interval/path/CRC and bundled SHA256 validation, safe tar
extraction and Parquet preference. Validated files are reused. The bundled manifest
checks internal integrity, not independent source authenticity. The reference CSV parser
is strict and preserves source bytes; clinical parsing errors are never ignored.

inspect_frozen.py inventories schemas and saved artifact candidates without loading
weights. audit.py scans all rows for exact counts/nulls and per-variable stay coverage;
column distinct estimates and reservoir quantiles are approximate. run_cpu.sh remains
a separate recovery/tests/inventory/audit-only job. run_frozen.sh handles conversion or
inference with Slurm spool path resolution. Override the course account with sbatch -A.

Sources:
- https://hirid.intensivecare.ai/structure-of-the-published-data
- https://hirid.intensivecare.ai/data-details
- https://www.niddk.nih.gov/research-funding/research-programs/kidney-clinical-research-epidemiology/laboratory/glomerular-filtration-rate-equations/adults
- https://cdn.clinicaltrials.gov/large-docs/93/NCT02963493/SAP_002.pdf (SI table)
- https://academic.oup.com/ndt/article/33/1/4/3605326 (urea/BUN conversion)
