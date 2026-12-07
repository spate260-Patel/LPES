# Graph design (implemented)

Everything in this file describes implemented behaviour unless it's marked **Proposal**. The counts are from the
validated development build (2026-11-28, lab scans limited to 3M rows). Final counts are in
`processed/combined_graph_v3/reports/` after the Slurm build.

## Overview

```mermaid
flowchart LR
  subgraph visits["visit nodes (one per admission / ICU stay)"]
    V1["visit t-1"] -- next_visit --> V2["visit t (target)"]
  end
  DX["diagnosis<br/>CCS + namespaced unmapped ICD"] -- diagnosed_in / primary_in --> V2
  PX["procedure<br/>CCS + namespaced unmapped"] -- treated_in --> V2
  RX["drug<br/>exact generic name"] -- prescribed_in --> V2
  LB["lab state<br/>low/high per test"] -- lab_in --> V2
  DG["dx_group<br/>CCS chapter"] -- dxgroup_in --> V2
  PG["px_group<br/>CCS proc. chapter"] -- pxgroup_in --> V2
  AP["apache_group<br/>HiRID only"] -- apache_in --> V2
  DX -- dx_is_a --> DG
  PX -- px_is_a --> PG
  RX -- has_ingredient --> IN["drug_ingredient<br/>ATC-5"]
  RX -- in_class --> CL["drug_class<br/>ATC-3"]
  AP -. "apache_dx_bridge (curated, low)" .-> DG
  AP -. "apache_px_bridge (curated, low)" .-> PG
  DX <-. "NPMI co-occurrence (train)" .-> RX
  DX <-. NPMI .-> PX
  RX <-. NPMI .-> LB
```

Each membership relation has a reverse (`visit → concept`: `diagnosed`, `treated`, `prescribed`, `has_lab`, `in_dxgroup`,
`in_pxgroup`, `in_apache`), and that reverse is built from **training visits only**. Each ontology relation has a reverse as well.
NPMI relations connect all pairs of {diagnosis, procedure, drug, lab}: 4 symmetric same-type relations plus 6 cross-type
pairs in both directions, 16 relations in all. Total: 15 membership + 1 temporal + 12 ontology + 16 co-occurrence = 44 relations.

```mermaid
flowchart TB
  subgraph TRAIN["training visits"]
    T1["train visit"]
  end
  subgraph HELD["val / test / excluded_overlap visits"]
    H1["held-out visit"]
  end
  C(("shared concept"))
  T1 -- "visit → concept (exists)" --> C
  C -- "concept → visit" --> T1
  C -- "concept → visit" --> H1
  H1 -. "visit → concept: NOT in graph" .-x C
```

## Node types

| Type | Dev-build count | Key | Built from | Features |
|---|---|---|---|---|
| visit | 757,371 | `(dataset, source admission id)` → `vid` | admissions (MIMIC-IV/III, INSPIRE) and ICU stays (HiRID) | 128-d TransE fold-in + 70 clinical/flag columns |
| diagnosis | 478 | CCS category, or `ICD9CM:/ICD10CM:/ICD10CM3:<code>` | 279 CCS (v2 vocabulary minus residual hub 259) + 199 unmapped codes with ≥ 5 train visits | SapBERT(text) |
| procedure | 355 | CCS, or `ICD9PCS:/ICD10PCS:/ICD10PCS5:<code>` | 231 CCS + 124 unmapped with ≥ 5 train visits | SapBERT |
| drug | 2,830 | normalised generic name, or `hirid:<product>` | ≥ 5 train visits | SapBERT |
| drug_ingredient | 1,305 | ATC-5 | drug ATC evidence (MAPPINGS.md) | SapBERT(ATC name) |
| drug_class | 194 | ATC-3 | same | SapBERT |
| lab | 27 | `(test, low/high)` | MIMIC-IV reference ranges (5 sides unresolvable, see MAPPINGS.md) | SapBERT("high serum creatinine") |
| dx_group | 17 | CCS multi-level-1 chapter | ontology | SapBERT |
| px_group | 16 | CCS procedure chapter | ontology | SapBERT |
| apache_group | 15 | HiRID-ICU-Benchmark unified APACHE group | HiRID APACHE II/IV | SapBERT |

There is **no patient node**. v2 removed it because visit → patient → future visit leaked the mortality and readmission labels.
History is carried by `next_visit` and by the loader's history attention, which matches v2.

**Unique IDs.** Patients are `"<dataset>:<source subject id>"` and visits are `(dataset, hadm_id)`. Nothing is merged
across datasets: there is no linkage by shifted dates, demographics or coincident IDs. HiRID stays are their own
pseudo-patients (`hirid:<patientid>`), because the source cannot link stays of the same person.

## Visit features (`features.pt`)

The 63 v2 columns are kept in the same order and use the same scaling (v2 statistics fitted on MIMIC-IV **train**), followed by
7 new columns: `ds=<dataset>` one-hot (4) and `avail_admission_info`, `avail_dx_codes`, `avail_history`. HiRID has no
admission type/location, codes or history, so those fields are 0 with an availability flag of 0, instead of v2's
"MIMIC mean" imputation. `observed` marks every cell that was actually measured. Unmeasured labs follow the v2 encoding
(value 0, `lab_*_missing` = 1). INSPIRE `lab_bicarbonate` is missing for every visit, because the source value is
arterial blood-gas HCO3. Feature groups (`groups`): demographics, admission, current_codes, history,
current_labs, dataset_and_availability, plus the 128-d `transe`.

## Temporal views (enforced by `graph_loader.TaskBatcher`)

| View | Status | Cutoff | Hidden for the target (both directions) | Masked target features |
|---|---|---|---|---|
| mort | existing | discharge | prescribed, prescribed_in | – |
| readm | existing (returner-only) | discharge | prescribed, prescribed_in | – |
| los = los_discharge_retrospective | existing, retrospective benchmark | discharge | prescribed, prescribed_in | – |
| drug | existing | discharge | prescribed, prescribed_in | – |
| readm_unplanned | proposed | discharge | prescribed, prescribed_in | – |
| readm15_disch | proposed (MIMIC-IV) | discharge | prescribed, prescribed_in | – |
| los_admit | proposed | admission | all 15 membership relations | current_codes, current_labs, transe; `log_prev_los` if the previous admission overlaps |
| icu_los = icu_los_retrospective | proposed (HiRID) | ICU discharge proxy | prescribed, prescribed_in | – |
| icu_los_24h | proposed (HiRID) | ICU admission + 24 h | all membership relations except APACHE; APACHE edge hidden if first recorded > 24 h | current_codes, current_labs, transe |

Rules applied to every view:
0. **Batching**: at most **one target per patient per batch**. `make()` raises `ValueError` otherwise; build batches with
   `PatientDisjointBatches`. *Why:* rules 1–3 are applied batch-wide. With two targets A < B of one patient in a batch, B's
   legitimate past would be hidden: A's own drug edges (rule 1), and the out-edges of every visit between A and B (rule 3, as
   A's future). B's inputs would then depend on batch composition. That is information loss, not leakage. The r1 invariance
   failure came from this configuration: the only changed output was B's, and B was itself in A's perturbed future set. That
   was an invalid perturbation, and no information flowed into A (verified). The restriction makes every target's view exactly its single-target view.
1. **History**: only earlier visits of the same patient whose effective discharge ≤ the target's cutoff (≤ 50, as in v2). A
   `next_visit` edge from a predecessor not discharged by the cutoff is removed.
2. **Future events**: every `visit → concept` edge leaving a later visit of a target's patient is excluded at sampling time.
3. **Held-out isolation**: `visit → concept` edges exist only for training visits.
4. **Exact times**: `t_admit` and `t_disch` are float64 in the graph. Comparisons are exact; discharge = admission (a transfer) counts as discharged.
   With r1's float32, rounding of up to about 21 s flipped 144 history decisions at the admission cutoff.
5. **Multi-task batches** use the union of the hidden relations and masks, and the earliest cutoff.

**Compatibility trade-off.** The existing tasks keep v2's discharge-time view. `los` is therefore a retrospective benchmark, and
`los_admit` is the prospective, separate task.

**Residual within-training effect (documented).** For a *training* target, NPMI statistics and concept aggregation include its own
training visit (transductive design). This never applies to val or test targets.

## Harmonisation choices (details in MAPPINGS.md)

- Diagnoses and procedures go to AHRQ CCS. MIMIC uses PyHealth CrossMap; INSPIRE uses its 3- and 5-character prefixes, accepted only at
  purity ≥ 0.5 with the confidence kept on the edge (`conf`). Unmapped codes are kept as namespaced nodes, not dropped.
- Drugs merge **only on exact normalised generic names**. There is no prefix or fuzzy matching (v2-combined matched HiRID
  cefuroxime IV to MIMIC "cefuroxime axetil" oral; v3 does not). HiRID products of class `product_class`, `uncertain` or
  `unmapped` stay `hirid:` nodes. Ingredients (ATC-5) and classes (ATC-3) bridge drugs that don't share a name.
- Lab states use MIMIC-IV's own reference ranges, taken as the median over training admissions.
- APACHE groups are their own node type, never presented as ICD diagnoses. The bridges to CCS chapters are a separate,
  droppable, low-confidence relation.

## Loader interface (what training code must use)

```python
import os, sys; sys.path.insert(0, os.path.expanduser("~/lpes/mightehr/src/combined_graph_v3"))
from graph_loader import GraphV3, TaskBatcher, PatientDisjointBatches
G   = GraphV3("~/lpes/mightehr/processed/combined_graph_v3", device="cuda")
bat = TaskBatcher(G, tasks=["mort", "readm", "los", "drug"], fanout=10, layers=2, max_hist=50)
tr  = G.targets("mort", "train")                     # or the union over tasks, as in v2 joint training
for tg in PatientDisjointBatches(G, tr, batch_size=4096, shuffle=True, seed=epoch):
    blocks, x, ew, t_vis, tgt_pos, pred_pos, mask, gap = bat.make(tg)   # == v2 Batcher.make output
    out, z = model(blocks, x, ew, t_vis, tgt_pos, pred_pos, mask, gap)   # src/newmodel/model_v2.py:MiGHTv2
te  = G.targets("mort", "test", primary_only=True)   # primary independent evaluation (no MIMIC-III)
for tg in PatientDisjointBatches(G, te, 4096, shuffle=False): ...       # evaluation uses the same rule
y = G.label("mort"); Y = G.drug_matrix(); ds = G.ds    # -1 where masked; BoolTensor [V, n_drug]; dataset ids
```
- Task names accept the aliases in `task_views.json` (`los_discharge_retrospective`, `readm_returner_admit15`, `icu_los_retrospective`).
- Production configuration, verified on the train split: joint tasks, batch size 4096. That gives 465,037 targets in 114 batches; 84,344 patients have
  several targets, and their 317,776 targets are spread over different batches.
- For reproducible CPU sampling, set `OMP_NUM_THREADS=1` and `dgl.seed(s)`.

## What still needs training ablations (not claimed "best")

Each of these choices is motivated but untested by any training run:
1. the new node types (lab, dx/px_group, apache_group, ingredient/class)
2. keeping unmapped codes as namespaced nodes
3. dropping prefix drug matches
4. MIMIC-reference-range lab states versus training-quantile states
5. the APACHE bridges
6. dataset flags and availability flags
7. the MIMIC-III policy (exclude versus official subset)
8. pooled versus per-dataset NPMI
9. `los_admit` versus `los`
10. the one-target-per-patient batching rule, compared with v2's unrestricted batches (it changes the epoch composition)

All of these can be ablated without rebuilding: drop relations with `dgl.edge_type_subgraph`, or zero feature groups.
