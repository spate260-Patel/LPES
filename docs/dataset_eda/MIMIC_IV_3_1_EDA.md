# MIMIC-IV v3.1 — exploratory data analysis

**Source:** counts and summaries from local ASU Sol notebook outputs reported during 2026-11-19/20. **Scope:** table inspection, aggregate counts, quality checks, and exploratory labels. No MIMIC raw data or row-level samples are included.

## Cohort and demographics

| Source / measure | Observed result |
| --- | ---: |
| `hosp/patients`: rows / unique patients | 364,627 |
| Sex recorded as female | 191,984 |
| Sex recorded as male | 172,643 |
| Anchor age: mean / median | 48.875 / 48 years |
| Anchor age: observed range | 18–91 |
| Missing date of death (`dod`) | 326,326 |
| `hosp/admissions`: admission records | 546,028 |
| Unique patients with admissions | 223,452 |
| Patients with a single admission | 123,289 |
| Patients with multiple admissions | 100,163 |
| Highest admissions per patient | 238 |
| Hospital admission death indicators | 11,801 (2.16% of admissions) |
| Admissions not marked as hospital death | 534,227 |

**Important:** all `patients` rows and the subset of patients with an `admissions` row are different populations. Do not silently replace the 364,627 patient-table total with the 223,452 admission-linked patient count. The `dod` field is not a complete in-hospital death label.

## Admissions and ICU stays

| Metric | Observed result |
| --- | ---: |
| `icu/icustays` rows | 94,458 |
| Patients with ICU stays | 65,366 |
| ICU LOS nonmissing | 94,444 |
| Missing ICU LOS | 14 |
| ICU LOS mean / median (days) | 3.630025 / 1.965648 |
| ICU LOS maximum (days) | 226.403079 |

Preliminary 30-day readmission check: **109,343 / 534,227 (20.47%)** under the exploratory next-admission definition used in the notebook. The interval inspection found **47 overlapping/negative gaps** (minimum -30.9875 days). This is **not yet a finalized readmission benchmark**: revisit index-event eligibility, admit-to-admit versus discharge-to-next-admit definitions, follow-up, transfers, and patient-level splits.

## Diagnoses and procedures

| Table | Rows | Unique patients | Unique ICD codes |
| --- | ---: | ---: | ---: |
| `hosp/diagnoses_icd` | 6,364,488 | 223,291 | 28,583 |
| `hosp/procedures_icd` | 859,655 | 150,711 | 14,911 |

The repo's separate MiGHT-EHR replication converts diagnosis and procedure concepts to CCS groups and drugs to NDC/ATC representations. These aggregation decisions are model-pipeline choices, not properties of the raw tables; see the existing root README.

## Laboratory events (`hosp/labevents`)

| Check | Observed |
| --- | ---: |
| Records | 158,374,764 |
| Unique lab item IDs | 976 |
| Patients with lab records | 313,442 |
| Missing `hadm_id` | 73,768,897 |
| Missing numeric `valuenum` | 21,490,341 |
| Missing `charttime` | 0 |
| Missing `storetime` | 2,568,511 |
| `storetime < charttime` | 1,372 |

Five highly recorded tests (observed record counts): hematocrit **4,331,615**; creatinine **4,319,091**; platelet count **4,214,048**; urea nitrogen **4,202,807**; hemoglobin **4,181,121**.

Do not assume a missing numeric `valuenum` means no lab information: some events have text or nonnumeric results. Lab events without `hadm_id` require careful treatment, not arbitrary joining to admissions. For temporal modeling preserve `charttime` (measurement) and `storetime` (entry/availability proxy), including missingness flags.

## ICU chart events (`icu/chartevents`)

| Check | Observed |
| --- | ---: |
| Records | 432,997,491 |
| Patients with chart events | 65,366 |
| ICU stay IDs with chart events | 94,450 |
| Distinct item IDs | 2,311 |
| Missing numeric values | 263,786,245 |
| Missing `charttime` | 0 |
| Missing `storetime` | 583,305 |
| `storetime < charttime` | 36,530,969 |

Eight `icustays` rows are not represented among `chartevents` stay IDs (94,458 vs 94,450), **assuming the same stay-id universe**; reconcile the actual ID sets before treating this as confirmed omission. The large number of missing numeric values warrants item/type-specific inspection; nonnumeric readings may still carry information. A chart entry before its chart time should not automatically be deleted, nor used as evidence of clinician availability.

## Prescription work and relation to existing baseline

The original LPES/MiGHT-EHR replication already uses `hosp/prescriptions`, ICD concept tables, code mappings, the graph pipeline and four tasks (mortality, readmission, LOS, drug recommendation). Existing baseline documentation reports approximately **20.3 million prescription orders** and includes faithful versus leak-free protocols and v2 results. These existing model scores were **not produced by this EDA** and are intentionally not copied here.

## Known gaps / next actions

1. Confirm all rates/denominators against the exact filters in the Sol scripts.
2. Audit encounter linkage and timestamps for lab, prescription, and ICU observations, especially missing `hadm_id` and negative timestamp offsets.
3. Define explicit prediction landmark and outcome horizon for each task (hospital death versus ICU death, 15-day versus 30-day readmission, LOS buckets versus days).
4. Derive features from records *available before the cutoff*, validate labels, and split by patient before fitting imputers, vocabularies, or graph components.
5. Report counts for the actual modeling cohort separately from full raw-table counts.

**Privacy:** MIMIC-IV is credentialed PhysioNet data. No raw rows, patient/stay IDs, patient-level exports, or generated EHR graphs belong in GitHub.
