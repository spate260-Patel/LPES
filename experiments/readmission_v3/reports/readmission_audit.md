# Readmission label and cohort audit

Readmission label and cohort audit (Priority 1). Aggregates only (counts < 10 suppressed).
Runs on the raw tables (Parquet copies) of MIMIC-IV 3.1 and MIMIC-III 1.4.

Eligibility here is the raw-table approximation of the project cohorts:
  core (v1/paper) = admission has >= 1 diagnosis, >= 1 procedure and >= 1 prescription with NDC != 0
  v2              = >= 1 diagnosis and >= 1 prescription with NDC != 0
Exact cohort counts after CCS mapping come from labels_v2.parquet later; differences are < 1%.

Track A  (existing benchmark, PyHealth): next admission exists and (next.admittime - admittime).days < 15.
Track B  (clinical): discharged alive; positive = next admission starting 0..H days after discharge (H = 15, 30);
         negative only if follow-up of H days is observed (MIMIC-IV: conservative per-patient data-end bound
         from anchor_year / anchor_year_group) and the patient did not die out of hospital within H days.


## MIMIC-IV 3.1

Adult admissions 546,028 (patients 223,452) | v2-eligible 462,905 | core (v1) eligible 278,081  (newborns/children excluded)

### Track A (existing benchmark): who is in the readmission cohort?

- **core cohort (v1/test_core)**: 278,081 eligible admissions -> **163,498 in the readmission task** (58.8%); excluded: 104,988 with no later admission (discharged alive, never seen again), 9,595 died in this admission. Positives (admit-to-admit < 15 d) 22,576 = **13.81%** of the task
- **v2 cohort**: 462,905 eligible admissions -> **275,548 in the readmission task** (59.5%); excluded: 175,683 with no later admission (discharged alive, never seen again), 11,674 died in this admission. Positives (admit-to-admit < 15 d) 40,733 = **14.78%** of the task

Track A positive rate by length of the CURRENT stay (admit-to-admit < 15 d is impossible once a stay lasts >= 15 d):

| current_los | n | trackA_pos_pct | disch15_pos_pct |
|---|---|---|---|
| a) <1 d | 28,415 | 16.82 | 17.79 |
| b) 1-3 d | 94,412 | 16.38 | 18.41 |
| c) 3-7 d | 95,312 | 16.66 | 22.45 |
| d) 7-14 d | 39,205 | 11.70 | 27.87 |
| e) 14-15 d | 2,240 | 0.85 | 29.96 |
| f) >=15 d | 15,964 | 0.01 | 34.14 |

### Track B (clinical, discharge-based) cohort with follow-up / competing-death handling

- **15-day**: 451,227 v2-eligible alive discharges | positives 60,853 | excluded: died out of hospital within 15 d without readmission 5,632, follow-up not guaranteed (possible administrative censoring) 52,830 | overlapping next stay (gap < 0, not counted positive) 25 -> **392,765 labelled, prevalence 15.49%**
- **30-day**: 451,227 v2-eligible alive discharges | positives 90,811 | excluded: died out of hospital within 30 d without readmission 8,391, follow-up not guaranteed (possible administrative censoring) 49,066 | overlapping next stay (gap < 0, not counted positive) 25 -> **393,770 labelled, prevalence 23.06%**

Share of 30-day readmissions that are observation / elective / emergency stays (next admission type):

| next_admission_type | n | pct |
|---|---|---|
| EW EMER. | 34,555 | 38.10 |
| OBSERVATION ADMIT | 17,282 | 19.00 |
| EU OBSERVATION | 12,338 | 13.60 |
| DIRECT EMER. | 7,850 | 8.60 |
| URGENT | 6,631 | 7.30 |
| DIRECT OBSERVATION | 3,929 | 4.30 |
| SURGICAL SAME DAY ADMISSION | 3,692 | 4.10 |
| ELECTIVE | 3,686 | 4.10 |
| AMBULATORY OBSERVATION | 848 | 0.90 |

### Label disagreement on the Track A cohort (v2 cohort, alive discharges with a next admission)

| trackA_admit15 | disch15 | disch30 | n |
|---|---|---|---|
| 0 | 0 | 0 | 184,710 |
| 0 | 0 | 1 | 29,958 |
| 0 | 1 | 1 | 20,146 |
| 1 | 0 | 0 | 23 |
| 1 | 1 | 1 | 40,707 |

### Time from discharge to next admission (v2 cohort, alive discharges with a next admission)

| gap | n | pct |
|---|---|---|
| a) overlapping (<0) | 25 | 0.01 |
| b) <1 d | 5,580 | 2.03 |
| c) 1-7 d | 29,124 | 10.57 |
| d) 8-15 d | 26,149 | 9.49 |
| e) 16-30 d | 29,958 | 10.87 |
| f) 31-90 d | 49,720 | 18.04 |
| g) 91-365 d | 61,873 | 22.45 |
| h) >1 y | 73,115 | 26.53 |

### Repeat admissions and frequent readmitters (v2 cohort, Track A)

| task_rows_per_patient | patients | task_rows | positives | pos_pct | pct_of_all_positives |
|---|---|---|---|---|---|
| 1 | 41,254 | 41,254.00 | 5,840.00 | 14.16 | 14.30 |
| 2-3 | 28,858 | 67,803.00 | 8,851.00 | 13.05 | 21.70 |
| 4-10 | 17,511 | 101,002.00 | 13,947.00 | 13.81 | 34.20 |
| >10 | 3,691 | 65,489.00 | 12,095.00 | 18.47 | 29.70 |

Track A positive rate by prior hospitalisation history (the signal V2's history features only partly capture):

| admissions_prev_365d | n | trackA_pos_pct | pct_whose_previous_admission_was_a_readmission |
|---|---|---|---|
| a) 0 | 126,418 | 12.81 | 0.00 |
| b) 1 | 59,413 | 13.54 | 19.02 |
| c) 2-3 | 50,212 | 15.13 | 20.33 |
| d) 4-6 | 25,130 | 19.11 | 24.42 |
| e) 7+ | 14,375 | 28.46 | 34.41 |

Track A positive rate by discharge location (available at discharge; not a V2 feature):

| discharge_location | n | trackA_pos_pct |
|---|---|---|
| HOME | 113,827 | 14.24 |
| HOME HEALTH CARE | 67,416 | 14.44 |
| (missing) | 41,984 | 16.34 |
| SKILLED NURSING FACILITY | 31,933 | 11.92 |
| REHAB | 7,139 | 8.54 |
| CHRONIC/LONG TERM ACUTE CARE | 5,405 | 6.59 |
| AGAINST ADVICE | 2,242 | 35.82 |
| PSYCH FACILITY | 2,053 | 62.20 |
| ACUTE HOSPITAL | 1,201 | 36.64 |
| HOSPICE | 975 | 42.56 |
| OTHER FACILITY | 948 | 14.35 |
| ASSISTED LIVING | 391 | 15.86 |

## MIMIC-III 1.4

Adult admissions 50,796 (patients 38,578) | v2-eligible 46,425 | core (v1) eligible 40,775  (newborns/children excluded)

### Track A (existing benchmark): who is in the readmission cohort?

- **core cohort (v1/test_core)**: 40,775 eligible admissions -> **9,517 in the readmission task** (23.3%); excluded: 26,471 with no later admission (discharged alive, never seen again), 4,787 died in this admission. Positives (admit-to-admit < 15 d) 685 = **7.20%** of the task
- **v2 cohort**: 46,425 eligible admissions -> **10,915 in the readmission task** (23.5%); excluded: 30,354 with no later admission (discharged alive, never seen again), 5,156 died in this admission. Positives (admit-to-admit < 15 d) 826 = **7.57%** of the task

Track A positive rate by length of the CURRENT stay (admit-to-admit < 15 d is impossible once a stay lasts >= 15 d):

| current_los | n | trackA_pos_pct | disch15_pos_pct |
|---|---|---|---|
| a) <1 d | 182 | 20.88 | 21.98 |
| b) 1-3 d | 1,233 | 13.54 | 15.25 |
| c) 3-7 d | 3,670 | 10.57 | 15.07 |
| d) 7-14 d | 3,305 | 7.05 | 18.37 |
| e) 14-15 d | 231 | 0.00 | 20.78 |
| f) >=15 d | 2,294 | 0.00 | 21.49 |

### Track B (clinical, discharge-based) cohort with follow-up / competing-death handling

- **15-day**: 41,227 v2-eligible alive discharges | positives 1,886 | excluded: died out of hospital within 15 d without readmission 1,138, follow-up not guaranteed (possible administrative censoring) 0 | overlapping next stay (gap < 0, not counted positive) 1 -> **40,089 labelled, prevalence 4.70%**
- **30-day**: 41,227 v2-eligible alive discharges | positives 2,913 | excluded: died out of hospital within 30 d without readmission 1,708, follow-up not guaranteed (possible administrative censoring) 0 | overlapping next stay (gap < 0, not counted positive) 1 -> **39,519 labelled, prevalence 7.37%**

Share of 30-day readmissions that are observation / elective / emergency stays (next admission type):

| next_admission_type | n | pct |
|---|---|---|
| EMERGENCY | 2,750 | 94.40 |
| ELECTIVE | 138 | 4.70 |
| URGENT | 25 | 0.90 |

### Label disagreement on the Track A cohort (v2 cohort, alive discharges with a next admission)

| trackA_admit15 | disch15 | disch30 | n |
|---|---|---|---|
| 0 | 0 | 0 | 7,960 |
| 0 | 0 | 1 | 1,027 |
| 0 | 1 | 1 | 1,098 |
| 1 | 1 | 1 | 788 |

### Time from discharge to next admission (v2 cohort, alive discharges with a next admission)

| gap | n | pct |
|---|---|---|
| b) <1 d | 95 | 0.87 |
| c) 1-7 d | 949 | 8.73 |
| d) 8-15 d | 842 | 7.74 |
| e) 16-30 d | 1,027 | 9.45 |
| f) 31-90 d | 2,058 | 18.93 |
| g) 91-365 d | 2,731 | 25.12 |
| h) >1 y | 3,170 | 29.15 |

### Repeat admissions and frequent readmitters (v2 cohort, Track A)

| task_rows_per_patient | patients | task_rows | positives | pos_pct | pct_of_all_positives |
|---|---|---|---|---|---|
| 1 | 4,446 | 4,446.00 | 366.00 | 8.23 | 44.30 |
| 2-3 | 1,652 | 3,760.00 | 251.00 | 6.68 | 30.40 |
| 4-10 | 431 | 2,212.00 | 151.00 | 6.83 | 18.30 |
| >10 | 29 | 497.00 | 58.00 | 11.67 | 7.00 |

Track A positive rate by prior hospitalisation history (the signal V2's history features only partly capture):

| admissions_prev_365d | n | trackA_pos_pct | pct_whose_previous_admission_was_a_readmission |
|---|---|---|---|
| a) 0 | 7,593 | 7.09 | 0.00 |
| b) 1 | 1,983 | 8.12 | 7.16 |
| c) 2-3 | 1,005 | 8.06 | 9.45 |
| d) 4-6 | 251 | 7.97 | 14.34 |
| e) 7+ | 83 | 31.33 | 31.33 |

Track A positive rate by discharge location (available at discharge; not a V2 feature):

| discharge_location | n | trackA_pos_pct |
|---|---|---|
| HOME HEALTH CARE | 3,115 | 6.90 |
| HOME | 2,882 | 8.36 |
| SNF | 2,045 | 7.73 |
| REHAB/DISTINCT PART HOSP | 1,654 | 5.08 |
| LONG TERM CARE HOSPITAL | 827 | 6.53 |
| LEFT AGAINST MEDICAL ADVI | 138 | 15.94 |
| DISCH-TRAN TO PSYCH HOSP | 64 | 4.69 |
| SHORT TERM HOSPITAL | 53 | 9.43 |
| DEAD/EXPIRED | 42 | 90.48 |
| HOME WITH HOME IV PROVIDR | 26 | 0.00 |
| DISC-TRAN CANCER/CHLDRN H | 21 | 4.76 |
| OTHER FACILITY | 17 | 5.88 |
