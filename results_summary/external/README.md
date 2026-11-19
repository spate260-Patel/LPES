# External validation: MIMIC-III and INSPIRE (zero-shot)

Aggregate metrics only (no patient-level data). Models are trained on MIMIC-IV 3.1 only and applied
**unchanged** to two unseen datasets. AUROC in %. Per-seed numbers: `zero_shot_auroc.csv`;
3-seed means: `zero_shot_auroc_mean.csv`. Code: [`src/external/`](../../src/external/README.md).

## 1. The two datasets

| | MIMIC-IV (training) | MIMIC-III 1.4 | INSPIRE 1.4.2 |
|---|---|---|---|
| Hospital | BIDMC, Boston, 2008-2019 | BIDMC ICU, 2001-2012 | Seoul National Univ. Hospital, surgical |
| Patients / admissions | 223,452 / 546,028 | 46,520 / 58,976 (38,551 / 50,765 adults) | 99,886 / 126,673 |
| Patients with >= 2 admissions | 44.8% | 16.2% | 19.6% |
| Diagnoses / procedures | ICD-9 + ICD-10 | ICD-9 | ICD-10-CM (3 characters only) / ICD-10-PCS (5 characters only) |
| Drugs | NDC + names | NDC + names | Korean formulary names + WHO ATC |
| Next-admission death (paper label) | 2.50% | 11.8% (ICU) | 1.30% |
| Readmission < 15 days (paper label) | 14.35% | 7.9% | 9.5% (89% planned ophthalmology, see 4) |

**MIMIC-III overlap:** MIMIC-III's MetaVision years (2008-2012) come from the same hospital and years as
MIMIC-IV, so some of those patients may be in our training set. The CareVue years (2001-2008) predate
MIMIC-IV. **The CareVue rows are the clean zero-shot numbers.**

## 2. Mapping onto the MIMIC-IV model (what the model already knows)

| | MIMIC-III | INSPIRE |
|---|---|---|
| Diagnosis category pairs known to the MIMIC-IV graph | 97.8% (unknown: 3 newborn categories; newborns dropped) | 97.4% after a 3-character prefix map (was 10.2%) |
| Procedure category pairs known | 100% | 97.7% after a 5-character prefix map (was 0%) |
| Drug rows matched to a v2 drug node | 95.5% (by name) | 69.0% (57.6% name + 11.4% same WHO ATC-5) |
| Drug labels inside the 501 v2 classes | 100% | 93.7% |
| 16 v2 lab tests | same item ids and units | 15 by name (bicarbonate from blood gas only), no magnesium, no abnormal flag |
| Admission type / location | mapping table | proxy from emergency-operation flag and surgery day |
| Cohorts (v2 rule) | LoS 46,390 / mort-readm 10,913 (1,288 deaths) / drug 17,246 | LoS 118,473 / mort-readm 25,740 (334 deaths) / drug 44,133 |

INSPIRE diagnoses have no admission id: 55% are dated after admission and ~35% in the year before;
diagnoses up to 30 days before admission are linked (94.7% of admissions covered, 2.3 categories per
visit vs ~9.9 in MIMIC-IV).

**Inputs for new visits are exact.** Lab scaling was recomputed from MIMIC-IV train and reproduces the
stored features 100%. The 128-d TransE visit vector is computed by fold-in (`normalize(mean(concept - r))`);
on MIMIC-IV test this changes v2's mean AUROC by at most 0.1 point (80.74 learned vs 80.72 folded-in).

## 3. Zero-shot results (3-seed mean; HGB one run, no drug task)

| Test set | Model | Mortality | Readmission | Length of stay | Drug rec. | Mean (4 tasks) |
|---|---|---|---|---|---|---|
| MIMIC-IV test (in-distribution) | v2 (graph) | 79.5 | 67.5 | 80.0 | 96.0 | **80.7** |
| | MLP (no graph) | 79.4 | 66.2 | 80.9 | 94.7 | 80.3 |
| | HGB (no graph) | 80.2 | 67.4 | 80.3 | - | - |
| MIMIC-III, all | v2 | 68.4 | 69.7 | 76.7 | **94.9** | 77.4 |
| | MLP | 67.1 | 69.6 | 80.0 | 93.6 | **77.6** |
| | HGB | **69.6** | **72.3** | **82.1** | - | - |
| MIMIC-III, CareVue (clean) | v2 | **66.9** | 68.8 | 77.2 | **94.3** | **76.8** |
| | MLP | 64.7 | 68.3 | **79.5** | 93.0 | 76.4 |
| | HGB | 66.6 | **69.2** | 78.7 | - | - |
| INSPIRE, all | v2 | 70.1 | 46.2 (unplanned 55.3) | **67.5** | **77.4** | **65.3** |
| | MLP | 70.2 | 39.7 (unplanned 56.1) | 63.2 | 74.6 | 61.9 |
| | HGB | **72.2** | 24.0 (unplanned 59.1) | 61.6 | - | - |
| INSPIRE, no ophthalmology | v2 | **71.2** | 50.9 | **65.6** | **82.1** | **67.4** |
| | MLP | 69.9 | 49.1 | 63.2 | 79.8 | 65.5 |

(MIMIC-IV rows use all eligible test visits; the earlier v2/flat tables in `../README.md` use the v1 core
test visits, where v2 = 81.47 and MLP = 81.44.)

## 4. Findings

1. **MIMIC-III transfers well**: v2 loses 3.3 points (80.7 -> 77.4; 76.8 on clean CareVue). Drug
   recommendation stays at ~95. Seeds agree within 0.6.
2. **Small shift: the graph does not help overall.** v2 and the MLP tie on MIMIC-III (77.4 vs 77.6), as on
   MIMIC-IV. The graph wins drug recommendation and mortality vs the MLP; the no-graph models win length
   of stay by 3-5 points; HGB is best on mortality/readmission/LoS.
3. **Large shift: the graph degrades more gracefully.** On INSPIRE v2 beats the MLP by 3.4 (all) / 1.9
   (no ophthalmology), from drug recommendation (+2.8) and LoS (+4.3). Seed ranges overlap
   (v2 63.1-68.8, MLP 58.2-66.1), so this is suggestive, not conclusive.
4. **INSPIRE readmission does not transfer for any model** (v2 46, MLP 40, HGB 24). 89% of INSPIRE 15-day
   readmissions are ophthalmology (planned second-eye cataract surgery), 97% return to the same department
   and only 5.4% are emergency operations. The paper's readmission label means something different in a
   surgical hospital. Counting only unplanned (emergency) readmissions, all models score 55-59.
5. **Overlap effect is largest for HGB.** MetaVision minus CareVue: HGB +6.7, MLP +2.9, v2 +1.4 mean points.
6. **What hurts INSPIRE (v2, one input group replaced by the MIMIC-IV training average, seed 612):** the
   admission-type proxy hurts mortality (+4.6 when removed); labs carry the mortality signal (-6.0 when
   removed) but drive the reversed readmission ranking (45 -> 62 when removed); no single group explains
   the gap, so INSPIRE needs to be in training.

## 5. Next step (not done yet)

Train v2 on MIMIC-IV + MIMIC-III, MIMIC-IV + INSPIRE and all three (each dataset keeps its own 80/10/10
patient split), then test on each dataset separately and combined. The zero-shot rows above are the
baseline for that table. MIMIC-III-only training (paper's MIMIC-III setting) runs via `src/mimic3/run_m3.sh`.
