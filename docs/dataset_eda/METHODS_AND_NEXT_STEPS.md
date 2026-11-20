# LPES EDA — methods, cross-dataset limits, and next work

## Relationship to the existing repository

This new EDA documentation is **complementary** to the implemented MiGHT-EHR replication and v2 model in the current LPES repository. It is not a rewrite, does not change existing model code, and must not be used to retroactively claim the current test scores came from the new HiRID exploration.

### Finished and documented

- MIMIC-IV v3.1: table-level demographics, admissions, ICU LOS, diagnosis/procedure counts, laboratory and ICU chart-event completeness, timestamp inconsistencies, and preliminary readmission definition.
- HiRID: complete general-table, observation (250 partitions), pharmaceutical (250 partitions), reference mappings, medication exposure, unadjusted mortality comparisons, first-24h observation-evidence cohort, initial vital features, and respiratory-source comparison.
- Results are **aggregate notebook outputs** observed in the user's Sol sessions; the original data and generated features were not copied to GitHub.

### Work drafted but not yet shown as executed

- HiRID respiratory ID 300 cleaning (5–60/min preliminary screen), updating the local patient-level feature table, and computing its final post-screen coverage.
- HiRID laboratory feature extraction, exact landmark eligibility validation, medication-event semantic audit, and mortality model training on the newly engineered features.
- Cross-hospital/dataset harmonization of observation variables and aligned outcome definitions.

## Outcome definitions cannot simply be equated

| Topic | MIMIC-IV v3.1 | HiRID |
| --- | --- | --- |
| Entity hierarchy | Patient `subject_id` -> hospital admission `hadm_id` -> ICU stay `stay_id` | `patientid` is an ICU admission identifier |
| Repeated admissions | Can link by `subject_id` | Cannot link the same person across admissions |
| Mortality counted in this EDA | **In-hospital** admission death flag | **ICU discharge** dead/alive status |
| Length of stay | ICU `los` available in `icustays` | No explicit discharge timestamp in the inspected general table |
| 24h predictions | Need index time per admission/stay and horizon-specific labels | 16,591-admission **observation-evidence proxy** cohort so far |
| Timing | `charttime`, `storetime`, admission/ICU time fields | `datetime`, `entertime`, `givenat`, `enteredentryat` |

**Do not compare raw mortality percentages between these datasets as if they were the same target.** Likewise, HiRID's 8.16% is not a standard 24-hour ICU mortality incidence estimate: it is the ICU discharge outcome rate in an observation-evidence-restricted cohort.

## Bi-temporal model principles

1. Record both **clinical event time** and **availability/entry time**; keep raw timestamps alongside any derived, conservative proxy.
2. A feature at landmark `t` should satisfy the chosen observation/event-time and availability-time restrictions. A conservative initial rule for time-stamped events is `max(event_time, entry_time) <= t`, but it is not proof of bedside availability.
3. Report missing availability timestamps, negative offsets, and long delays by variable; do not globally clamp or discard records without investigating source semantics.
4. Medication exposure requires validating status flags and identifying infusion start/update/stop events; avoid labeling any record as a confirmed new dose without further checks.
5. Define the cohort **before** feature association analysis and model selection. Verify whether patients remain at risk at the 24h landmark; consider exclusion/selection and immortal-time bias.
6. Fit normalization, imputation, feature selection, vocabulary, dimensionality reduction, and graph-derived statistics **only on training data**.
7. Split by patient for MIMIC-IV. HiRID admission IDs do not establish cross-stay identity; avoid claims of a patient-independent evaluation there.

## Suggested next work, in order

1. **HiRID QA:** finish/execute ID 300 respiratory-rate cleaning; compare outliers, availability offsets, status semantics, and the preprocessed mapping.
2. **HiRID feature engineering:** add first-24h labs and non-leaking medication exposure (frequency/units/routes only if interpretable), then audit missingness by outcome.
3. **Cohort sensitivity:** compare observation-evidence 24h proxy against alternative observable endpoints / landmark definitions; state survival-to-landmark uncertainty.
4. **Baseline modeling:** mortality with demographics; then vitals; then vitals+labs; then medication exposure. Use stratified validation, AUROC, AUPRC, calibration, and subgroup/error checks.
5. **Graph modeling:** define time-constrained admission/event/concept edges and evaluate GCN/GAT/R-GCN/HGT or an event graph against strong no-graph baselines.
6. **MIMIC-IV harmonization:** map corresponding vital/lab/drug concepts; resolve any coding differences and use comparable labels before any cross-dataset comparison.
7. **Reproducibility:** record source version, filtering code, number of admissions/deaths at each cohort transition, random seeds, model-selection policy, and aggregate evaluation outputs.

## Privacy and version control

- Work with credentialed MIMIC/HiRID archives only in authorized compute/storage.
- Do not commit raw CSV/Parquet archives, patient-level features, row-level examples, clinical identifiers, model embeddings of restricted records, credentials, or copied patient data.
- The existing `.gitignore` blocks data-like extensions and output directories. Documentation here intentionally uses only population-level counts and aggregated findings.
- Preserve branch separation; merge through normal review only after checking the source methodology and privacy constraints.
