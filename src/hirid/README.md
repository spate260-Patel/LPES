# HiRID preparation for existing frozen v2 models

Current goal: inspect HiRID, convert real source fields into the established external
data format, then evaluate saved graph and non-graph models unchanged. No fitting,
optimizer updates, new model heads, new graph architecture, data split, threshold tuning
or fallback retraining is permitted in this workflow.

The HiRID training experiment, preparation script, GPU launcher and model-fitting tests
have been removed. Original LPES model/training source files are preserved; this
workflow does not invoke them. No completed conversion or performance result is claimed.

## First step: source format and saved-model inventory

```bash
export HIRID_ROOT="/scratch/$USER/lpes/datasets/hirid"
export MIGHTEHR_BASE="$HOME/lpes/mightehr"
python src/hirid/inspect_frozen.py --root "$HIRID_ROOT" --base "$MIGHTEHR_BASE"
```

This reads schemas and headers, lists candidate model files and checks saved source
normalization metadata. It does not load or modify model weights or run inference.
The report is `$HIRID_ROOT/reports/frozen_readiness.json`. No clinical data rows are printed.
The real audit previously stopped during CSV dialect detection; this command reports
the exact offending filename and header. Parsing errors remain strict.

The known five-column `hirid_variable_reference_preprocessed.csv` lookup is parsed
explicitly as UTF-8-sig CSV, preserving its source bytes. Only numeric source-ID lists
with unquoted commas may be reconstructed into their single intended middle field;
ambiguous fields or invalid quoting remain errors. All records and any reconstruction
line numbers are reported in `reference_csv_parsing`. No clinical-table parsing rules
are relaxed. The inventory also searches nested saved-model directories for candidate
baseline weights; a candidate still requires validation of its format and preprocessing.

The existing `baseline_flat.py` and `external/flat_external.py` save predictions but do
not persist reusable fitted baseline models. The external script fits models at top level:
never invoke it as an inference-only shortcut. Find any separately saved HGB/MLP weights,
feature ordering, normalization and top-drug ordering. Prediction NPZ/metric JSON files
alone cannot score new records. Missing artifacts are a blocker, not permission to refit.

## Established conversion target

Use `<MIGHTEHR_BASE>/external/hirid/`, matching the existing external adapter contract:

| Artifact | Required validation |
|---|---|
| `visits.parquet` | One row per ICU stay. A HiRID patientid identifies a stay, not longitudinal person identity. |
| `feats.pt` | Exact existing feature order/dimensions and saved MIMIC training statistics. Validate source-unit conversions; never fit a HiRID scaler. |
| `dx.parquet`, `prim.parquet`, `px.parquet` | Only actual source diagnoses/procedures mapped to existing CCS concepts. Standard HiRID lacks equivalent ICD/CCS tables. |
| `rx.parquet`, `dl.parquet` | Verified source-dictionary/ingredient mapping to the existing drug nodes and output vocabulary; report unmatched coverage. |
| Flat model matrix | Saved baseline's exact column order, scaler and top-drug selection. |

The converter and frozen inference runner are pending source-format and mapping checks;
the inventory command does not implement them. Never fabricate ICD codes, person IDs or
labels to satisfy an input schema. Missing-input diagnostic conventions must be explicit.

## Scoring difficulties

| Original v2 target | HiRID limitation |
|---|---|
| Death in next hospital admission | No linkage of repeat stays. ICU discharge mortality is a different endpoint. |
| Readmission | No longitudinal person-level linkage to derive the original label. |
| Hospital length of stay | Standard general table lacks a matching hospital discharge endpoint. Last measurement is a proxy. |
| Hospital prescription recommendation | Local ICU administrations need verified drug mapping and target-equivalence checks. |

Preserve original graph relation types, vocabularies, model heads and weights. Do not
replace visits/concepts with four-hour window nodes. Use inference mode once mapping is
valid. Score only matching real outcomes; otherwise report prediction behavior/coverage
and the scoring blocker. No four-task AUROC can be claimed from incompatible labels.

## Recovery and audit

Recovery/extraction succeeded on Sol; all 15 tests in that earlier workflow passed there.
`recover.py` retains ZIP interval/path/CRC and bundled SHA256 checks and reuses validated
files. It unpacks Parquet preferentially without disabling archive protections.
The manifest verifies internal consistency, not independent source authenticity.

`audit.py` scans every table row for exact counts/nulls and per-variable admission
coverage. Column distinct counts and reservoir quantiles are approximate. Dictionaries
and original units remain in `tables/reference_data/`. Errors identify the exact file.

`run_cpu.sh` runs recovery, non-training tests, frozen-artifact inventory and audit only.
It does not prepare a training cohort or submit/run model jobs.

```bash
python -m pip install -r src/hirid/requirements.txt
python -m unittest discover -s tests/hirid -v
export HIRID_CODE_ROOT="$PWD"
sbatch --chdir="$HIRID_CODE_ROOT" -o "$HIRID_ROOT/logs/cpu_%j.log" src/hirid/run_cpu.sh
```

Submit where sbatch is available. The course account matches existing repository jobs
and can be overridden with `-A`. `HIRID_CODE_ROOT` handles Slurm's copied script location.
All clinical data, derived records, models and reports stay outside this checkout on Sol.

Schema: https://hirid.intensivecare.ai/structure-of-the-published-data

Documentation: https://physionet.org/content/hirid/1.1.1/
