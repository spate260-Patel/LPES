# LPES dataset exploration: MIMIC-IV 3.1 and HiRID

**Status:** exploratory data analysis recorded on 2026-11-20, from runs in ASU Sol notebooks and console outputs. These are **observed aggregate results**, not new model scores or audited external validation.

This directory tracks the new EDA alongside the existing MiGHT-EHR replication in the repository. The older replication / leak-free model implementation and its evaluation remain in the root [README](../../README.md) and [results summary](../../results_summary/README.md); this EDA branch does not modify them.

| Topic | MIMIC-IV v3.1 | HiRID |
| --- | --- | --- |
| Primary unit | Hospital admission `hadm_id`; ICU stay `stay_id`; patient `subject_id` | `patientid` labels an ICU admission, not longitudinal patient identity |
| Hospital/admission count | 546,028 hospital admissions, 223,452 admission-linked patients | 33,905 ICU admission records |
| ICU data | 94,458 ICU stay rows | 33,904 admission IDs represented in observation tables |
| Clinical observations | 432,997,491 `chartevents` rows; 158,374,764 `labevents` rows | 776,921,131 raw observation records, 250 Parquet partitions |
| Drug data | Prescription tables / existing drug recommendation pipeline | 16,270,399 pharmaceutical event records, 250 Parquet partitions |
| Event/availability timestamps | `charttime` and `storetime` where present | Observations: `datetime` / `entertime`; drugs: `givenat` / `enteredentryat` |
| Mortality target observed in this EDA | Hospital admission death: 11,801 / 546,028 (2.16%) | ICU discharge death: 2,062 / 33,666 known outcomes (6.12%) |
| Readmission | Preliminary observed 30-day readmission statistic; requires protocol audit | True same-person readmission not supported by the anonymous admission ID |

- [MIMIC-IV detailed EDA](MIMIC_IV_3_1_EDA.md)
- [HiRID detailed EDA](HiRID_EDA.md)
- [Cross-dataset modeling plan, privacy, and outstanding work](METHODS_AND_NEXT_STEPS.md)

## Boundaries and reproducibility

- **No raw patient-level data or generated patient-level features are committed here.** Run full-data scans in the authorized ASU Sol environment only.
- Exact aggregates in these notes were supplied by notebook outputs, not rerun via GitHub.
- Keep **exploratory 24-hour observation evidence** separate from a verified 24-hour ICU-stay cohort. The available HiRID general table has no definitive discharge timestamp.
- Medication exposure is based on qualifying record presence, **not** on individually adjudicated doses, verified treatments, or a causal effect.
- A MIMIC-IV hospital admission mortality label and a HiRID ICU discharge mortality label **are not interchangeable**.
- The new data analyses are **not** the existing MiGHT-EHR model's feature pipeline; do not treat EDA metrics as training/test scores.

## Re-run materials

The analysis to date was performed interactively in notebooks on Sol. For HiRID, the raw files were nested archives inside `HiRID.zip` (reference CSV and observation/pharma Parquet tarballs); for MIMIC-IV the original credentialed v3.1 files remained on Sol. The exact notebook histories and the patient-level Parquet output are not in this repo. Detailed procedures, filters, and observed outputs are preserved in the linked reports for reproducibility and review.
