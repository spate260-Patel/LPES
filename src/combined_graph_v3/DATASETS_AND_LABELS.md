# Datasets and labels (verified, r2)

All figures are aggregate counts from the stage-1 reports and the validated r2 development build. No patient-level data.

## 1. Datasets as found on Sol

| | MIMIC-IV 3.1 | MIMIC-III 1.4 | INSPIRE 1.4.2 | HiRID 1.1.1 |
|---|---|---|---|---|
| Path | `dataset/mimic-iv-3.1/{hosp,icu}` | `dataset/mimic-iii-1.4` | `dataset/inspire-1.4.2` | `/scratch/$USER/lpes/datasets/hirid/tables` |
| Unit of a visit | hospital admission | hospital admission (adults; 8,211 newborn/child dropped by the v2 external converter) | surgical hospital admission (`operations`) | ICU stay |
| Visits / patients | 546,028 / 223,452 | 50,765 / 38,551 | 126,673 / 99,886 | 33,905 / 33,905 (unlinkable) |
| Patients with ≥ 2 visits | 100,163 | 7,304 | 19,606 | 0 by construction |
| Time base | per-patient shifted datetimes; `anchor_year_group` gives the real 3-year window | per-patient shifted datetimes, no anchor | minutes relative to first operation | shifted datetimes per stay |
| Diagnoses | ICD-9-CM + ICD-10-CM (`seq_num`) | ICD-9-CM | ICD-10-CM 3-character, dated per patient | APACHE II/IV admission group only |
| Procedures | ICD-9/10-PCS | ICD-9 | ICD-10-PCS 5-character | none |
| Drugs | `prescriptions` name + NDC | `PRESCRIPTIONS` | `medications` generic + WHO ATC (combination components as separate rows) | `pharma_records` (Swiss products) |
| Labs | `labevents` (+ reference ranges) | `LABEVENTS` (same item ids and units) | `labs` (units in `parameters.csv`) | `observations` (converted by `hirid_workflow`) |
| Death | `hospital_expire_flag`; `dod` (out-of-hospital up to 1 y after discharge, v2.0+) | `HOSPITAL_EXPIRE_FLAG` | `inhosp_death_time`, `allcause_death_time` | ICU `discharge_status` (not used) |

## 2. Task catalogue

Existing tasks are unchanged and named as before, so that comparisons with v1/v2 remain valid. Proposed tasks are separate
columns and views, and never replace an existing label. `y_*` is NA wherever `m_*` is false. `r_*` gives the reason.

| View (aliases) | Status | Label / mask | Prediction cutoff | Datasets |
|---|---|---|---|---|
| `mort` | existing | `y_mort` / `m_mort` | current discharge | MIMIC-IV, MIMIC-III*, INSPIRE |
| `readm` (`readm_returner_admit15`) | existing, returner-only | `y_readm` / `m_readm` | current discharge | same |
| `los` (`los_discharge_retrospective`) | existing, **retrospective benchmark** | `y_los` / `m_los` | current discharge | MIMIC-IV, MIMIC-III*, INSPIRE |
| `drug` | existing | `drug_labels.parquet` / `m_drug` | current discharge, own drugs hidden | MIMIC-IV, MIMIC-III*, INSPIRE |
| `readm_unplanned` | proposed, returner-only | `y_readm_unplanned` | current discharge | same as `readm` |
| `readm15_disch` | proposed, discharge cohort | `y_readm15_disch` | current discharge | **MIMIC-IV only** |
| `los_admit` | proposed, prospective | `y_los` / `m_los` | current **admission** | MIMIC-IV, MIMIC-III*, INSPIRE |
| `icu_los` (`icu_los_retrospective`) | proposed, retrospective | `y_icu_los` | ICU discharge proxy | HiRID |
| `icu_los_24h` | proposed, prospective | `y_icu_los_24h` | ICU admission + 24 h | HiRID |

\* MIMIC-III is `excluded_overlap` under the default policy, so it is evaluation-only and never primary (§5).

## 3. Readmission

### 3.1 Existing task `readm`: returner-only, admit-to-admit (unchanged)
- **Estimand:** P(the next *recorded* admission of the patient starts less than 15 whole days after the *start* of this admission |
  this admission is eligible **and the patient has a later recorded admission**).
- **Cohort:** `elig2` (≥ 1 diagnosis and ≥ 1 drug, or the v1 cohort) and a next admission exists in the same dataset.
- **Positive:** floor(next admit − this admit, days) < 15. **Negative:** ≥ 15. **Masked:** every visit without a next
  admission, with reason "no next admission in this dataset (label unknown, not negative)".
- **Follow-up and censoring:** none are needed, because the label is conditioned on the patient returning. That conditioning is
  **selection on a future event**. At prediction time it is unknown whether the patient will return, so this is not a risk
  estimate for discharged patients. Being admit-to-admit, it also mixes in the length of the current stay: a stay longer than
  15 days cannot be positive.
- **Effect of the returner rule** (eligible admissions discharged alive):

| Dataset | Eligible, discharged alive | With a next admission | **Masked by the returner rule** | `readm` positive among returners |
|---|---|---|---|---|
| MIMIC-IV | 451,237 | 275,553 | **38.9%** | 15.34% |
| MIMIC-III | 41,198 | 10,871 | **73.6%** | 7.52% |
| INSPIRE | 117,241 | 25,424 | **78.3%** | 9.54% |

### 3.2 Proposed task `readm15_disch`: discharge cohort (MIMIC-IV only)
- **Outcome:** a **recorded same-source readmission**, i.e. a MIMIC-IV admission (this hospital) starting 0–15 days after this
  discharge. Admissions to other hospitals are not observed, so a negative means "no recorded readmission here", not "not readmitted anywhere".
- **Cohort (decided before looking at the outcome):** `elig2`, discharged alive, and discharge + 15 d at or before the patient's
  **conservative administrative boundary**. The same rule applies to positives and negatives.
- **Administrative boundary is not complete follow-up.** The boundary only guarantees that enough calendar time remains before the
  database's administrative end (MIMIC-IV v3.x real coverage ends 2022-12-31). It does **not** show that the patient was observable during
  the window: they could move away or be admitted elsewhere. No patient-level follow-up information exists in MIMIC-IV.
- **Boundary calculation (full `anchor_year_group` uncertainty):**
  1. A patient's shifted `anchor_year` corresponds to an unknown real year in its group [g_start, g_end].
  2. The latest possible real calendar is g_end, giving the earliest shifted database end, Dec 31 of (`anchor_year` + 2022 − g_end).
  3. MIMIC-IV does not document that its date shift is aligned to calendar years, so one more year is subtracted.
  4. **Boundary = Dec 31 of (`anchor_year` + 2022 − g_end − 1).**

  Cohort sizes (eligible, discharged alive) within each candidate boundary:

  | Boundary | Cohort size |
  |---|---|
  | implemented (g_end, −1 y) | 389,476 |
  | g_end without the margin | 430,738 |
  | g_start, which ignores the group uncertainty (not used) | 450,702 |
- **Positive:** recorded admission 0–15 d after discharge. **Negative:** none in that window.
- **Exclusions (with reasons):**
  - not eligible (83,112)
  - died in hospital (11,679)
  - after the administrative boundary (61,761)
  - next admission starts before discharge, an overlapping record (23)
  - **died within 15 d after discharge without a recorded readmission (4,684)**
- **Effect of the death exclusion.** This is an **exclusion, not a competing-risk model**. The estimand becomes "recorded readmission among
  patients who were either readmitted or survived the 15-day window".
  - The excluded group is 1.2% of the boundary cohort and older (median age 77 vs 62 in the labelled set).
  - Counting those deaths as negatives would give 13.58% instead of 13.75%.
  - Deaths after a readmission stay positive. A competing-risk formulation (cause-specific or Fine–Gray) is not implemented.
- **Result:** 384,769 labelled, **13.75% positive**.
- **Correction made in this review.** The first r2 code applied the boundary to negatives only, which made the cohort depend on the
  outcome: 14.21% positive, rising to 15.50% under a stricter boundary. With the outcome-independent cohort, prevalence is stable across
  boundary choices (13.64% vs 13.75%). The queued r2 production jobs had not started and run the corrected code.
- **Not available for MIMIC-III or INSPIRE** (no anchor from shifted or relative time to a database end; masked with that reason), nor
  for HiRID (no person linkage).

### 3.3 `readm_unplanned` (proposed, returner-only)
`readm` = 1 and the next admission is not planned. Planned means: MIMIC-IV next `admission_type` ∈ {ELECTIVE, SURGICAL SAME DAY
ADMISSION}; MIMIC-III ELECTIVE; INSPIRE next `emop` = 0. Positive rates: MIMIC-IV 14.3%, MIMIC-III 7.4%, INSPIRE 0.5% (INSPIRE's
`readm` is mostly planned returns).

## 4. Length of stay

| View | Cutoff | Target inputs allowed | Target inputs excluded |
|---|---|---|---|
| `los` = `los_discharge_retrospective` | discharge | everything v2 used: whole-admission codes, last labs, history (own drugs hidden) | none beyond v2. **Retrospective: discharge-time information, not a prediction** |
| `los_admit` | admission (`t_admit`) | demographics, admission type and location, dataset/availability flags, history features computed from earlier admissions, earlier visits discharged by the admission time | all 15 current-visit concept relations (codes are assigned at discharge, plus drugs, labs, lab states, groups); TransE of current codes; current code counts and labs; previous-visit LoS when that admission was not discharged by this admission (213 visits); any visit not discharged by the cutoff; the target's own discharge time (functional test) |
| `icu_los` = `icu_los_retrospective` (HiRID) | ICU discharge proxy | whole-stay last labs, APACHE | own drugs |
| `icu_los_24h` (HiRID) | ICU admission + 24 h | age, sex, dataset flags, APACHE group only if first recorded ≤ 24 h (605 eligible stays have it later, so it is hidden) | whole-stay labs and lab states, drugs (stay-level edges carry no time), codes |

- **Hospital vs ICU LoS are separate targets.** `y_los` is hospital LoS only and is NA for HiRID. `y_icu_los` and `y_icu_los_24h` are HiRID only.
- **HiRID ICU LoS proxy:** last valid observation minus ICU admission. Quality checks: 1 stay without observations; the last heart rate
  precedes the last observation by a median of 0.12 h (90th percentile 2.0 h); 1 stay has a drug given more than 1 h after its last observation; 15 stays
  are shorter than 2 h; 117 stays reach the 28-day data cap (class > 14 d still correct; flag `icu_los_capped_28d`).
- **`icu_los_24h` cohort:** stays with proxy LoS > 24 h (16,766), because shorter stays have ended before the prediction time.

## 5. MIMIC-III vs MIMIC-IV overlap

**Verified facts.**
1. PhysioNet: MIMIC-III and MIMIC-IV share the 2008–2012 admissions, and their identifiers cannot be linked.
2. The official **MIMIC-III CareVue subset v1.4** (2022) is built in four steps:
   - (a) take CareVue ICU stays (`icustays.dbsource = 'carevue'`) with their subject, admission and ICU-stay ids;
   - (b) filter every table by its most specific id;
   - (c) cut lab and note events at the last subset discharge;
   - (d) remove **6,636 subjects with a hospitalisation in MIMIC-IV v2.0**.

   A subject list alone does **not** reproduce step (a): it would keep MetaVision and no-ICU admissions of the same subjects.
3. MIMIC-IV **v3.0 added stays from 2020–2022**: 364,627 patients vs 299,712 in v2.2, i.e. +64,915. In MIMIC-IV 3.1, 49,173 subjects have
   `anchor_year_group` = 2020–2022. The subset's exclusion predates these additions, and subject ids are not guaranteed stable across versions.

**Consequence.** A CareVue subject whose only MIMIC-IV hospitalisations are in 2020–2022 is not removed by the subset. The
exclusion is sufficient against MIMIC-IV v2.0, **not proven sufficient against v3.1**. The residual can't be quantified without linkage.

**Implemented policies** (`build_graph_v3.py --mimic3_policy`):

| Policy | Requires | MIMIC-III records used for training | Primary independent evaluation |
|---|---|---|---|
| `exclude` (**default**; used in r2) | nothing | none: all 50,765 visits are `excluded_overlap` (eval-only, never send edges, never fitted) | never |
| `official_subset` (explicit opt-in) | `MIMIC3_CAREVUE_SUBSET_DIR` with `PATIENTS.csv.gz` **and** `ADMISSIONS.csv.gz` (`ICUSTAYS.csv.gz` used if present) | subset admissions of subjects whose **every** cohort admission is in the subset. `mimic3_status = resolved_vs_mimic4_v2.0`. Residual v3.0/3.1 risk documented | never (`eval_primary = False`) |
| `carevue_unverified` (opt-in, own folder) | nothing | CareVue-only patients (known to include overlap) | never |

Primary independent evaluation (`G.targets(..., primary_only=True)`) covers MIMIC-IV test, INSPIRE test and HiRID test only.
Setting the directory without `--mimic3_policy official_subset` does nothing, and the build logs a note saying so.

## 6. Splits

- MIMIC-IV keeps the v2 patient split exactly.
- INSPIRE and HiRID get new patient-level 80/10/10 splits (seed 612). In HiRID each stay is its own "patient"; the source can't link
  repeat stays of a person, which remains a limitation.

## 7. Other limitations

- 264 MIMIC admissions are discharged before admission in the source. They keep their v2 label, are flagged, and their effective discharge is clamped to admission.
- INSPIRE diagnoses are linked if recorded from 30 days before admission up to discharge, and a code can link to more than one admission.
- The MIMIC-IV glucose reference range (70–100 mg/dL) is a fasting range.
