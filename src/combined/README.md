# Combined model: MIMIC-IV + MIMIC-III + INSPIRE + HiRID

One heterogeneous temporal graph over all four datasets, and one v2 graph transformer trained on it.
The goal is a single model that works on every dataset, rather than one trained on MIMIC-IV and applied
zero-shot (v2 zero-shot: MIMIC-III 77.4, INSPIRE 65.3 mean AUROC; see `results_summary/external/`).

No data or derived files are stored in this folder. Everything is written to `processed/combined/`,
`results/comb*/` and `ckpt/comb*` on Sol (git-ignored).

## Graph

All concept nodes are **shared** across datasets, so what is learned on MIMIC-IV transfers through them.

| Node type | Count | Built from |
|---|---|---|
| visit | 757,371 | hospital admissions (MIMIC-IV 546,028 / MIMIC-III 50,765 adults / INSPIRE 126,673) + HiRID ICU stays (33,905) |
| diagnosis | 280 | CCS categories (MIMIC ICD-9/10 → CCS; INSPIRE ICD-10 3-character prefix map) |
| procedure | 231 | CCS procedure categories (INSPIRE ICD-10-PCS 5-character prefix map) |
| drug | 2,764 | 2,391 v2 generic-name nodes + 373 new shared generics (INSPIRE non-US drugs, HiRID Swiss brands) |
| dx_group | 17 | CCS diagnosis chapters (organ systems). **HiRID APACHE II/IV admission groups map here** |
| px_group | 16 | CCS procedure chapters. HiRID *surgical* APACHE groups map here |
| lab | 28 | abnormal lab states (16 tests × low/high, fixed adult reference ranges, MIMIC units) |
| drug_class | 195 | ATC level-3 class of each drug (91% of drug nodes have one) |

36 relations: visit↔concept membership for the 6 visit-level types, primary diagnosis (MIMIC), next_visit,
ontology edges (diagnosis→chapter, procedure→chapter, drug→ATC class, both directions) and NPMI co-occurrence
among diagnosis / procedure / drug / lab (10 pairs, both directions), computed on **training visits only**
(τ = 0.10, κ = 5) and kept as an attention weight.

Why the new node types matter:
- **HiRID has no ICD codes and no patient linkage.** Its only diagnosis signal is the APACHE admission group
  (99.4% of stays). Mapping it onto the same organ-system nodes that MIMIC/INSPIRE diagnoses reach
  (circulatory, respiratory, ...) is what connects HiRID to the rest of the graph.
- **Lab nodes** give every dataset, HiRID included, a shared clinical vocabulary of abnormal physiology, and let labs
  co-occur with diagnoses and drugs (NPMI). The lab values also stay as visit features, as in v2.
- **ATC classes** bridge drugs that exist in only one country (e.g. INSPIRE's ambroxol, HiRID's metamizole)
  to their pharmacological class, which MIMIC drugs also belong to.

### Harmonisation per dataset

| | MIMIC-IV | MIMIC-III | INSPIRE | HiRID |
|---|---|---|---|---|
| Diagnoses | ICD-9/10 → CCS | ICD-9 → CCS | ICD-10 3-char → CCS (+E14, I64) | APACHE II/IV group → dx chapter |
| Procedures | ICD-9/10-PCS → CCS | ICD-9 → CCS | ICD-10-PCS 5-char → CCS | surgical APACHE group → px chapter |
| Drugs | NDC → name (v2) | name | name / same ATC-5, others new nodes | Swiss brand → generic (`drug_names.py`): 87.8% of records hit a v2 node |
| Labs (16) | native | same item ids | 15 by name | 15 with unit conversion (`hirid_workflow`); no bicarbonate |
| Features | 63 v2 features scaled with MIMIC-IV train stats for every dataset; + dataset one-hot, availability flags (admission info, codes, history), APACHE known/surgical | | | unavailable fields = 0 + flag (not MIMIC means) |

### Labels and splits (unchanged definitions)

Mortality = death in the next admission, readmission = next admission < 15 days, 10 LoS classes, drug
recommendation = ATC-4 (504 classes in ≥ 10 training visits). MIMIC-IV keeps its exact v2 split, so
`mimic4/test_core` is the same test set as v1/v2. The other datasets get a patient-level 80/10/10 split (seed 612).

| Dataset | Mortality/readmission | LoS | Drug rec. | Next-admission death | Readmission < 15 d |
|---|---|---|---|---|---|
| MIMIC-IV | 275,557 | 462,916 | 352,943 | 2.3% | 15.3% |
| MIMIC-III | 10,913 | 46,390 | 17,246 | 11.8% | 7.8% |
| INSPIRE | 25,740 | 118,473 | 44,133 | 1.3% | 9.5% |
| HiRID | – | 33,904 (ICU LoS) | – | – | – |

HiRID can only train and test **length of stay**, measured as ICU stay length (last observation minus ICU admission).
Its stays cannot be linked to a person, so it has no next admission (no mortality or readmission label) and no
history (no drug-recommendation cohort). Turn it off with `EXTRA="--hirid_los 0"` on the build. HiRID stays then
only contribute graph structure.

## Model and training (`train_combined.py`)

- The v2 encoder (`../newmodel/model_v2.py`): relation-aware graph transformer, NPMI-weighted attention, and history
  attention aware of day gaps. It now runs over the 8 node types and 36 relations.
- **Per-dataset bias on every head**: base rates differ 10x between datasets (next-admission death 1.3-11.8%).
- **Dataset-balanced sampling**: each epoch draws training visits with p_d ∝ n_d^0.5 (`--alpha`). Shares are
  MIMIC-IV 0.48, MIMIC-III 0.15, INSPIRE 0.24, HiRID 0.13, instead of 0.75 MIMIC-IV.
- DB-MTL, early stopping (patience 30), validation-only model selection on the **mean over datasets** of each dataset's
  mean AUROC, so the chosen checkpoint has to be good everywhere.
- Leak rules from v2 are kept: the target visit's own drug edges are hidden, visit→concept edges and NPMI come only from
  training visits, there is no patient node, and there are no cross-split patients inside a dataset.

Test sets reported: `<ds>/test` for each dataset, plus `mimic4/test_core` (the v1/v2 comparison visits),
`mimic3/test_carevue` (2001-08, cannot overlap MIMIC-IV patients) and `inspire/test_non-ophthalmology`.

## Run on Sol

```bash
cd ~/lpes/mightehr/src/combined
B=$(sbatch --parsable run_build.sh)                                   # CPU ~5 min: HiRID extras + graph
F=$(sbatch --parsable -d afterok:$B run_feats.sh)                      # GPU ~2 min: SapBERT concept features
sbatch -d afterok:$F run_train.sh                                      # GPU: main model (resubmits itself)
```

Ablations and extra seeds (run after the build and features exist):

```bash
sbatch --export=ALL,TAG=_s613,EXTRA="--seed 613" run_train.sh
sbatch --export=ALL,TAG=_s614,EXTRA="--seed 614" run_train.sh
sbatch --export=ALL,TAG=_m4only,EXTRA="--train_ds mimic4 --sel_ds mimic4" run_train.sh   # same graph, MIMIC-IV targets only
sbatch --export=ALL,TAG=_nobias,EXTRA="--no_ds_bias" run_train.sh
sbatch --export=ALL,TAG=_alpha1,EXTRA="--alpha 1.0" run_train.sh                         # natural (unbalanced) mix
sbatch --export=ALL,TAG=_nonewrels,EXTRA="--drop_rels in_dxgroup,dxgroup_in,in_pxgroup,pxgroup_in,has_lab,lab_in" run_train.sh
```

Report (also run automatically when a training job finishes): `python report_combined.py --tag "" _s613 _s614`.
It writes aggregate tables to `results_summary/combined/` (add with `git add -f`; aggregate metrics only).

## Files

| File | What it does |
|---|---|
| `hirid_extract.py` | HiRID ICU LoS, APACHE II/IV groups, administered drugs (DuckDB) |
| `drug_names.py` | generic-name matcher + HiRID brand → generic table |
| `build_combined.py` | unified visits, labels, splits, features and the heterogeneous graph |
| `concept_feats.py` | SapBERT PCA-128 features for all concept node types |
| `train_combined.py` | training / validation selection / per-dataset test metrics |
| `report_combined.py` | results table next to v2 and zero-shot baselines |
| `run_build.sh`, `run_feats.sh`, `run_train.sh` | Slurm jobs |

## Caveats

- MIMIC-III MetaVision patients (2008-12) may also be in MIMIC-IV, under different ids, so they cannot be removed.
  `mimic3/test_carevue` is the clean number.
- Zero-shot reference rows in the report are measured on all visits of MIMIC-III/INSPIRE. Combined-model rows use the
  held-out 10% test patients.
- INSPIRE readmission is mostly planned second-eye cataract surgery. The dataset bias lets the model learn that base
  rate, but the label still means something different there.
- HiRID LoS is ICU LoS, while the other datasets use hospital LoS. They share one head, with a HiRID-specific bias.
