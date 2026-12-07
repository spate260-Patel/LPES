# Validation

## Status by build

| Build | Code | Where | Result |
|---|---|---|---|
| r1 production | git c02d8ec + r1 v3 files (hashes in `combined_graph_v3_r1_stale/manifest_*.json`) | Slurm 2672151-2672154 | 34/34 under r1 checks. **Stale. Does not validate r2 code.** Kept in `processed/combined_graph_v3_r1_stale/` |
| r2 development | r2 code; lab unit/reference scans limited to 3M rows | interactive allocation 2669236, `processed/combined_graph_v3_devtest/` (removed after review) | **44/44 passed** |
| r2 mock overlap test | r2 code, `--mimic3_policy official_subset` with a **mock** subset (CareVue ICU stays → admissions → subjects from MIMIC-III itself, *without* PhysioNet's MIMIC-IV removal) | `processed/combined_graph_v3_devtest_mock/` (removed) | exercises the code path only (see below); says nothing about real overlap |
| r2 production | r2 code, full scans | Slurm chain (RUNBOOK.md) | **complete only when `processed/combined_graph_v3/VALIDATED` exists** |

## r2 checks (`validate_v3.py`, 44)

Unchanged from r1 (27 structural checks): ids, edges, splits, temporal order, labels/masks, units, mappings, training-only statistics. See
r1's list in `combined_graph_v3_r1_stale/reports/validation.md`. All 27 passed on r2, including MIMIC-IV labels and split identical to v2.

New or changed in r2:

| Check | r2 dev result |
|---|---|
| `PatientDisjointBatches`, production configuration (joint tasks, train, batch 4096): every target exactly once, ≤ 1 per patient per batch | pass: 465,037 targets in 114 batches; 84,344 patients have several targets, and their 317,776 targets are spread across batches |
| `TaskBatcher.make` rejects a batch with two targets of one patient | pass (`ValueError`) |
| cross-batch: a later target's batch keeps its earlier visit's drug edges visible | pass |
| event times float64, equal to `visits.parquet` | pass |
| sampler audit on planner batches: 8 views + joint, train and test, 3 batches each, no de-duplication: no hidden/future/held-out/late-predecessor/late-APACHE edges, history within cutoff, masked and overlapping-previous-LoS features zero | pass |
| sampling + forward reproducible (single-threaded) | pass |
| **functional invariance on planner batches** (v2 model, random weights, eval, no optimiser): perturb all future visits of the batch's patients, all held-out visits outside the seeds, masked target features and, for admission views, the target's discharge time | pass: max change **0.0** for joint, drug, readm15_disch, los_admit, icu_los_24h |
| los_admit: cutoff = admission; 15 relations hidden; codes, labs and TransE masked; overlapping previous LoS zeroed | pass (213 overlapping visits) |
| icu_los_24h: cutoff = admission + 24 h; eligible stays > 24 h; APACHE after 24 h hidden | pass (16,766 eligible; 605 with late APACHE) |
| readm15_disch: MIMIC-IV only; outcome-independent cohort (administrative boundary on positives and negatives); positives 0–15 d after discharge; negatives none; no in-hospital deaths | r2 dev (pre-fix rule): pass, 428,246 / 14.21%. **Corrected rule verified standalone on the full MIMIC-IV tables: 384,769 / 13.75%; to be re-checked by the r2 production validator** |
| readm (returner-only) unchanged | pass |
| MIMIC-III never in primary independent evaluation | pass |
| current-visit death never an input | pass |

## Issue 1: was the r1 invariance failure a loader bug or an invalid test?

**Both, in different senses. Neither is leakage.**
- **Test.** With targets A < B of one patient in a batch, B is one of A's "future" visits. Perturbing B changed B's own
  output (B's inputs). Only B changed, and A was unchanged, so there was **no information flow into A**. Comparing B's output was invalid.
- **Loader (real defect, now fixed).** The exclusions are batch-global, so B's legitimate past was hidden whenever A shared its batch:
  A's own drug edges, and the out-edges of every visit between A and B. B's inputs depended on batch composition. That is
  information loss, not leakage, but it is a train/eval inconsistency.
- **Fix.** It is in the production loader, not the validator. `make()` enforces ≤ 1 target per patient, and `PatientDisjointBatches`
  builds such batches for training and evaluation. Patients with several visits are still trained on every visit, in different
  batches. The invariance test now runs on these production batches **without** de-duplication.

## Defects found and fixed in this review

| Found by | Defect | Fix |
|---|---|---|
| r1 invariance analysis | batch-composition-dependent inputs for same-patient targets | batching rule enforced in the loader + planner |
| r2 sampler audit (`los_admit` "bad history") | times stored as float32: rounding of up to 0.00024 d (~21 s) flipped 144 history decisions at the admission cutoff, admitting previous stays that end seconds after the target admission | `t_admit` and `t_disch` stored and compared in float64, exactly |
| review | admission view exposed `log_prev_los` of an overlapping previous admission (213 visits) | zeroed for those targets |
| review | `icu_los_admit` used APACHE groups recorded up to 35 h after admission (p99) as "admission-time" inputs | replaced by `icu_los_24h` (24 h cutoff, stays > 24 h, late APACHE hidden) |
| review of readm15_disch | administrative boundary applied to negatives only (outcome-dependent cohort, prevalence inflated 14.21%, rising to 15.50% under a stricter boundary) | boundary moved into the cohort definition for all outcomes, plus a 1-year calendar-alignment margin: 384,769 / 13.75%, stable across boundaries. Fixed in stage 1 before the queued r2 jobs started |
| review | subject list alone does not reproduce the CareVue subset's admission restriction; v2.0-based exclusion not sufficient for v3.1 | admission-level restriction, whole-patient rule, opt-in policy, never primary evaluation |

## Mock `official_subset` code-path test

44/44 checks passed with MIMIC-III training records present:
- 24,121 admissions (20,195 patients) usable and 26,644 excluded.
- 2,196 subset subjects excluded because one of their cohort admissions is outside the subset (whole-patient rule).
- 8,064 subset admissions are absent from our adult cohort (CareVue neonatal stays dropped by the v2 converter).
- No MIMIC-III record in primary evaluation.

The mock is *not* the official subset: it lacks PhysioNet's removal of subjects with a MIMIC-IV v2.0 stay.

## Outstanding

- The r2 production build must reach `VALIDATED`.
- Guarantees hold only through `TaskBatcher` + `PatientDisjointBatches`.
- Within-training transductive effect: a training target's own visit contributes to the NPMI and concept statistics; val and test never do.
- MIMIC-III remains excluded until the official subset files are supplied and the policy is opted into. Even then it is never primary evaluation.
- Real overlap of official-subset subjects with MIMIC-IV 2020–2022 stays can't be measured without linkage.
