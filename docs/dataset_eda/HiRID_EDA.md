# HiRID — complete raw-data EDA and first 24-hour feature exploration

**Source:** user-run ASU Sol notebook outputs, reported through 2026-11-20. This page documents *aggregate* findings, methodology, and limitations; it does not contain patient-level data. HiRID was analyzed from nested archives inside `HiRID.zip`:

- `reference_data.tar.gz` → `general_table.csv`, `hirid_variable_reference.csv`
- `raw_stage/observation_tables_parquet.tar.gz` → 250 observation Parquet partitions
- `raw_stage/pharma_records_parquet.tar.gz` → 250 pharmaceutical Parquet partitions

## 1. General table: demographics and outcomes

| Check | Result |
| --- | ---: |
| ICU admission records and unique `patientid` values | 33,905 |
| Males / females | 21,767 / 12,138 |
| Age mean / median | 63.52 / 65 years |
| Age range | 20–90 years |
| Alive at ICU discharge | 31,604 |
| Dead at ICU discharge | 2,062 |
| Discharge status missing | 239 |
| Mortality among 33,666 known outcomes | **6.12%** |

Here `patientid` represents an anonymized ICU admission; do **not** infer repeated admissions of the same person from these IDs. Admission timestamps use shifted dates; calculate relative time from each admission instead of interpreting calendar years clinically.

## 2. Raw observations: all partitions

| Measure | Result |
| --- | ---: |
| Parquet partitions | 250 |
| Raw observation records | **776,921,131** |
| Admissions represented | 33,904 / 33,905 (**99.9971%**) |
| Observed clinical variable IDs | 148 |
| Missing numeric `value` entries | 43,609 |
| Missing `datetime` / `entertime` | 0 / 0 |
| `entertime < datetime` | 100,227,534 (**12.90%**) |
| Negative offset over 5 minutes | 289,736 |
| Negative offset over 1 hour | 24,674 |

Exactly one general-table admission had **no raw observation rows**; it also had no pharmaceutical rows. Its ID and row are intentionally omitted from version control.

Most frequent raw observations:

| ID | Reference name | Records |
| --- | --- | ---: |
| 200 | Heart rate | 60,432,336 |
| 4000 | Peripheral oxygen saturation | 57,358,955 |
| 110 | Invasive mean arterial pressure | 54,426,795 |
| 120 | Invasive diastolic arterial pressure | 54,382,330 |
| 100 | Invasive systolic arterial pressure | 54,380,521 |
| 5685 | Respiratory rate (one of several IDs) | 43,601,686 |

The first observation partition contained 3,307,075 records across 148 admissions. Its 399,104 negative offsets (12.07%) were examined in more detail: 57,931 were <1 second early; 187,875 were 1–10 seconds early; 146,911 were 10–60 seconds early; 5,612 were 1–5 minutes early; 775 exceeded 5 minutes, including 85 exceeding an hour. Thus many offsets are only seconds long, but several are extreme. The precise causes (device, rounding, entry convention, retroactive correction) have **not** been established.

Keep `datetime` (measurement) and `entertime` (database entry) as separate fields. `max(datetime, entertime)` is a **conservative modeling availability proxy**, not an observed clinician-visible time. Do not automatically delete negative-offset records.

## 3. Raw pharmaceutical records: all partitions

| Measure | Result |
| --- | ---: |
| Parquet partitions | 250 |
| Pharmaceutical records | **16,270,399** |
| Drug-type (`typeid=1`) records | 15,111,816 |
| Fluid-type (`typeid=0`) records | 1,158,583 |
| Admissions with any pharma record | 33,815 (**99.73%**) |
| Unique pharma IDs observed | 533 |
| Pharma reference entries | 565 |
| IDs matched to reference names | 531 / 533 |
| Records for 2 unmapped IDs combined | 10,074 |
| Missing doses and time columns | 0 |
| `enteredentryat < givenat` | 10,725,299 (**65.92%**) |
| Negative entry lag >5 minutes | 75,115 |
| Negative entry lag >1 hour | 220 |
| Entry >1 hour after `givenat` | 278,871 |
| Rows with invalidation bit flag (analysis implementation) | 24 |
| Rows with notified/not-administered bit flag (analysis implementation) | 29,987 |

Medication records are not interchangeable with unique administrations: infusions may generate multiple start, update, and stop events. Do not sum all `givendose` across rows or compare raw dose magnitudes across mixed units. Status-bit definitions and exposure interpretation must be checked against the dataset documentation before definitive treatment claims.

The most-recorded IDs were Liquemin 5000 U/ml (3,703,254), Disoprivan 2% (2,168,479), and insulin Actrapid (1,142,173). These are **event counts**, not treated-patient counts.

## 4. Early (first 24h) medication exposure

Exploratory code kept `typeid=1`, removed records carrying flags 2 or 32, required `admissiontime <= givenat <= admissiontime+24h` and `max(givenat,enteredentryat) <= admissiontime+24h`, then de-duplicated by (`patientid`, `pharmaid`) for exposure.

| Output | Result |
| --- | ---: |
| Drug records before status exclusions | 15,111,816 |
| Drug records excluded by status filters | 29,999 |
| Records meeting time cutoffs | 4,802,354 |
| Admissions with qualifying drug records at any time | 33,807 |
| Admissions with qualifying drug records in first 24h | 33,729 |
| IDs with early-exposure mortality comparison, original known-outcome cohort | 485 |
| IDs with >=200 exposed and >=200 unexposed in original cohort | 148 |

Most prevalent early drug-record exposure: Fentanyl injection **25,391** admissions (74.89% of full general-table cohort), Disoprivan 2% **16,755** (49.42%), Liquemin **15,871** (46.81%), Perfalgan **14,409** (42.50%), and magnesium sulfate **13,569** (40.02%). These counts precede any confirmed 24h ICU-stay eligibility filter.

## 5. 24-hour observation-evidence cohort

The general table lacks an exact discharge timestamp. The notebook used the **latest non-excluded observation timestamp** as a proxy for whether a record extends to 24 hours after admission. It did not verify ICU presence at the landmark.

| Cohort step | Admissions |
| --- | ---: |
| General table | 33,905 |
| Observation timestamps available | 33,904 |
| Evidence reaching at least 24h | 16,779 |
| Evidence not reaching 24h / absent | 17,126 |
| >=24h evidence + known outcome | **16,591** |
| Alive / dead within known-outcome subgroup | 15,238 / 1,353 |
| ICU mortality in this subgroup | **8.16%** |
| >=24h evidence + unknown outcome | 188 |
| No >=24h evidence and recorded death | 709 |

**Selection warning:** 8.16% is the outcome rate of an **observation-evidence-selected** group, not of all ICU admissions surviving to 24h. Some excluded deaths may have occurred before 24h or the recording period may have ended early; these cannot be distinguished without better discharge-time information.

Recomputed drug mortality comparisons on this proxy cohort covered **475 medication IDs**, of which **117** had >=200 exposed and >=200 unexposed admissions.

Examples of *unadjusted* mortality-rate differences (early drug-record exposure minus no such record):

| Drug record | Exposed admissions | Mortality exposed | Mortality unexposed | Difference |
| --- | ---: | ---: | ---: | ---: |
| Noradrenalin 20 µg/ml Perfusor | 4,981 | 12.87% | 6.13% | +6.74 pp |
| Dormicum inj 1 mg/ml | 4,588 | 12.25% | 6.59% | +5.66 pp |
| Insulin Actrapid inj | 3,345 | 12.05% | 7.17% | +4.88 pp |
| Fentanyl inj 50 µg/ml | 12,828 | 7.63% | 9.94% | -2.31 pp |
| Zinacef Amp 1.5 g | 3,351 | 3.94% | 9.22% | -5.28 pp |

**These are unadjusted associations, not causal effects or model feature importances.** Treating a drug's presence as a marker of illness severity may create confounding by indication; comparisons are sensitive to ICU landmark selection.

## 6. First-24-hour vital-sign features (patient-level output retained on Sol only)

For the 16,591-admission proxy cohort, the notebook scanned the 250 observation partitions, used selected IDs, time-limited rows to the admission's first 24h and required entry time by cutoff, applied preliminary observation-status flags, and calculated per-admission count/mean/min/max/population SD.

| Variable ID | Feature | Admissions with values | Coverage | Qualifying measurements |
| --- | --- | ---: | ---: | ---: |
| 100 | Systolic BP | 16,233 | 97.84% | 11,493,777 |
| 110 | Mean arterial pressure | 16,236 | 97.86% | 11,503,750 |
| 120 | Diastolic BP | 16,232 | 97.84% | 11,493,742 |
| 200 | Heart rate | 16,530 | 99.63% | 12,333,186 |
| 4000 | Oxygen saturation | 16,529 | 99.63% | 11,865,845 |
| 5685 | Respiratory rate (initial selection) | 2,967 | 17.88% | 8,625,016 |

Total qualifying rows: **67,315,316**. The resulting feature table has **16,591 rows and 35 columns** including identifiers/outcome. It was saved **locally on Sol only** as `~/HiRID_24h_vitals_features.parquet`; the patient-level output is **not in GitHub**.

The initial respiratory-rate choice (ID 5685) had low coverage and implausibly high averages. A follow-up compared the three IDs named `Respiratory rate`:

| ID | Admissions | Coverage | Rows in 24h window | Fraction outside preliminary 5–60/min screen | Mean of patient means |
| --- | ---: | ---: | ---: | ---: | ---: |
| **300** | **16,514** | **99.54%** | **5,553,869** | **0.21%** | **17.74** |
| 310 | 10,518 | 63.40% | 4,342,573 | 34.45% | 13.05 |
| 5685 | 2,967 | 17.88% | 8,625,016 | 42.25% | 59.56 |

All 16,514 admissions with *any* of these three respiratory-rate IDs had ID 300, so combining IDs would **not increase admission coverage**. ID 300 is the best **provisional** respiratory-rate source, but its maximum patient-level mean (230.3/min) requires an extreme-value audit. Do not merge 300/310/5685 without verifying instrument semantics in the preprocessed reference mapping.

### Completed follow-up: ID 300 cleaning (reported 2026-11-20)

The follow-up cell **has now been executed successfully**, scanning all 250 raw-observation partitions again, retaining ID 300 and applying the same tentative timing/status screen as the earlier vital-feature analysis, then screening respiratory-rate values to **5–60 breaths/min** (inclusive).

| Metric | Observed result |
| --- | ---: |
| Initial first-24h eligible ID-300 rows | 5,553,869 |
| Rows excluded by preliminary 5–60/min screen | 11,608 (0.21%) |
| Retained observations | **5,542,261** |
| Admissions with cleaned respiratory-rate feature | **16,514 / 16,591 (99.54%)** |
| Missing respiratory-rate feature | **0.46%** |
| Mean of admission-level cleaned means | **17.6212 /min** |
| Median of admission-level cleaned means | **16.8830 /min** |
| 10th / 90th percentiles of admission-level means | 12.5761 / 23.4950 /min |
| Min / max of admission-level means | 7.0226 / 47.7348 /min |
| Updated patient-level feature matrix | **16,591 rows × 35 columns** |

The code **replaced the five `vital_5685_*` columns** with corresponding `vital_300_*` aggregates (mean, minimum, maximum, std, n). The cleaned dataset was saved **locally on ASU Sol only** as `~/HiRID_24h_vitals_features_cleaned.parquet`; it was **not uploaded to GitHub**.

**Caveat:** 5–60/min is an exploratory quality screen, not a confirmed clinically valid range for every population or device. We have not independently rerun the notebook or audited the precise status-bit semantics. Preserve original data and compare the effects of this filtering rule in later sensitivity analyses.

## 7. Open scientific and implementation questions

1. Verify observation/pharma status bit definitions, repeated infusion semantics, and the timing available to clinicians.
2. Inspect HiRID preprocessed variable mapping and plausible clinical ranges; prefer ID 300 only after audit.
3. Derive a valid 24h ICU landmark cohort using trustworthy discharge/end-of-stay information if obtainable; otherwise report a proxy-cohort sensitivity analysis.
4. Add labs (lactate, glucose, electrolytes, creatinine, hemoglobin) and medication features using only information before the cutoff.
5. Use train/validation/test splits by **admission**, with no cross-admission identity available; do preprocessing and feature selection using training data only.
6. Compare demographics-only, vital-only, vital+drug, and graph models using AUROC **and** AUPRC with class imbalance.
7. Do not claim a readmission task, longitudinal patient history, or verified ICU LOS from anonymous HiRID `patientid` alone.
