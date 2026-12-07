# Training architecture (implemented)

```mermaid
flowchart LR
  subgraph S["TrainSampler (per step)"]
    M1["mort: mimic4 + inspire (sqrt n)"]
    R1["readm15_disch: mimic4"]
    D1["drug: mimic4 + inspire"]
    L1["los_admit: mimic4 + inspire"]
    I1["icu_los_24h: hirid"]
  end
  M1 & R1 & D1 --> P1["pass 1: TaskBatcher(view mort = readm15_disch = drug)<br/>cutoff discharge, own drugs hidden"]
  L1 --> P2["pass 2: TaskBatcher(view los_admit)<br/>cutoff admission, 15 relations hidden, codes/labs/TransE masked"]
  I1 --> P3["pass 3: TaskBatcher(view icu_los_24h)<br/>cutoff admission + 24 h, late APACHE hidden"]
  P1 & P2 & P3 --> E["shared encoder (v2 MiGHTv2: relation-aware graph transformer<br/>+ gap-aware history attention), same weights in every pass"]
  E --> H1["head mort (1, BCE)"] & H2["head readm15_disch (1, BCE)"] & H3["head drug (496, BCE)"]
  E --> H4["head los_admit (10 ordered bins, CE)"] & H5["head icu_los_24h (bins 1-9, CE; bin 0 masked)"]
```

## Verified task facts (from the graph artifacts, checked by `tasks.build_tasks` at every start)

| Task | Label column | Kind | Output width | Train datasets (train targets) |
|---|---|---|---|---|
| mort | `y_mort` (next-admission in-hospital death, returners only; v2 definition) | binary | 1 | MIMIC-IV 220,483; INSPIRE 20,533 |
| readm15_disch | `y_readm15_disch` (recorded same-hospital readmission ≤ 15 d after discharge) | binary | 1 | MIMIC-IV 307,812 |
| los_admit | `y_los` at the admission cutoff | categorical, ordered bins 0–9 | 10 | MIMIC-IV 370,317; INSPIRE 94,720 |
| icu_los_24h | `y_icu_los_24h` | categorical, ordered bins 1–9 (bin 0 impossible) | 10, bin 0 logit = −∞ | HiRID 13,395 |
| drug | `drug_labels.parquet` (ATC-4) | multilabel | **496** | MIMIC-IV 282,497; INSPIRE 35,223 |

- **LoS is categorical (ordinal bins), not continuous.** It is trained with cross-entropy and evaluated with classification and ordinal-error metrics. There is no regression.
- **Drug vocabulary.** The graph's `drug_vocab.json` has 499 sorted codes. Three of them (`05DB0`, `B05D`, `D0586`) are not valid WHO ATC-4 codes. They are malformed INSPIRE source codes, about 1,000 label pairs in total. The trainer keeps the 496 valid codes in sorted order and saves them per run in `drug_label_vocab.json`. Output width is 496, independent of the 2,830 drug *nodes*. The graph artifact is unchanged and should be fixed in a future graph build.
- **MIMIC-III** provides no training, validation-selection or fitted-statistic targets. It is `excluded_overlap`, and validation uses `primary_only=True`.
- **Test labels** are blanked in memory at trainer start (70,402 test visits): every test `m_*` is False and every `y_*` is NA, and test drug labels are not loaded. `evaluate_test.py` is the only code path that reads them.

## Task-specific inputs

- Each task runs on its **own validated view** (`task_views.json`) through `TaskBatcher`.
- Tasks share a forward pass **only if their view specifications are identical**: hidden relations, cutoff, feature masks, previous-overlap masks and APACHE limit. The trainer verifies this at start by building each task's single-view batcher and comparing. `mort`, `readm15_disch` and `drug` are identical (discharge cutoff, own drugs hidden), so they share pass 1. `los_admit` and `icu_los_24h` each get their own pass.
- There is no union of permissive views: each pass's union contains identical permissions.
- All batches are patient-disjoint. Within a pass, a second task's target whose *patient* already appears with a *different* visit is dropped for that step and counted (`dropped_conflicts`). The same visit serving several tasks is kept once.

### Can a training target recover its own label?

The review findings for each path a target could use to see its own answer:

| Path | Finding |
|---|---|
| Visit-to-concept and reverse relations | In discharge views a training target's own current codes, labs and groups go to concept nodes and come back to it. That is current-visit information, legitimately before the cutoff. Its **drug** edges are hidden in both directions, so drug labels can't echo back. In `los_admit` and `icu_los_24h` all current-visit relations are hidden in both directions. |
| Future visits (mort, readm15_disch labels come from the next admission) | Out-edges of every later visit of the patient are excluded at sampling time. `next_visit` points forward only, and history attention uses earlier, discharged visits only. |
| Cached embeddings | Concept features are SapBERT of concept **text** only. The TransE visit vector is a fold-in of the current visit's diagnoses and procedures, and is masked in admission views. No label enters any embedding. |
| NPMI co-occurrence | Computed on training visits, so for a **training** target the dx–drug and drug–drug co-occurrence edges partly reflect its own drug set (its drug label), with κ = 5. This can make training fit slightly optimistic. **It cannot affect validation or test metrics**, because those visits are excluded from NPMI. It is documented, not changed: a leave-one-out NPMI per batch is not supported by the graph artifact. |
| Lab states | Discharge views see the target's own last labs (current visit, before the cutoff). Admission views mask them. |
| Features | No outcome is a feature (validated). `current_visit_death` is never an input. |

Conclusion: no material leakage path to validation or test labels. The training-only NPMI effect is recorded as a limitation.

## Sampling and epoch definition

- A **stream** exists per (task, dataset). Each stream cycle is a seeded permutation planned into patient-disjoint chunks with
  `PatientDisjointBatches`. Sampling is **without replacement within a cycle**; small datasets cycle more often. There is no
  with-replacement sampling.
- Per-step task batch sizes come from the config (`batch_sizes`: 512, and 256 for icu_los_24h). They are split over datasets
  proportionally to √n_train (largest remainder):
  - mort: MIMIC-IV 392, INSPIRE 120
  - los_admit: MIMIC-IV 340, INSPIRE 172
  - drug: MIMIC-IV 378, INSPIRE 134

  The run manifest logs the exact allocation.
- **Every step draws one chunk from every stream.** So each task contributes every step, regardless of its size.
- **Epoch** = `steps_per_epoch` (500) optimiser steps. That is the evaluation interval, not a full pass over the data. Exposure per
  task/dataset (examples, cycles) is logged every epoch, and small tasks cycle many times per epoch.

## Losses and balancing

- **Per task:** a mean over its valid targets.
  - Binary: BCE with a per-(task, dataset) `pos_weight` = min(n_neg / n_pos, 10), from training labels.
  - Ordinal: weighted CE with √(inverse class frequency) weights from training labels, capped at 5 and normalised by the sum of the
    weights of the batch's targets.
  - Drug: BCE summed and divided by examples × classes (496).
- A task with no targets in a step contributes nothing: no loss and no gradient.
- **Balancing:** an explicit sum Σ w_t · L_t, with w_t = 1 for every main task (configurable).
- **v2's DB-MTL is not used.** It needs per-task gradients from one shared forward pass. Here tasks use separate passes with
  different views, and its EMA/gradient-norm logic has not been verified under that setup. No second balancing method is stacked.

## Optimisation

- **Optimiser:** AdamW (lr 5e-4 and weight decay 1e-5, from v2's Adam settings), gradient clipping at 1.0, optional gradient accumulation.
- **Schedule:** linear warmup over 500 steps, then cosine decay to 10% over `max_epochs × steps_per_epoch`.
- **Early stopping:** patience 10 epochs on the validation selection score.
- **Encoder (as v2):** d = 128, 8 heads, 2 layers, dropout 0.3, fanout 10, history ≤ 50.
- **Mixed precision is OFF.** It has not been verified with DGL's edge softmax in this model. Cutoff comparisons stay float64 inside `graph_loader`.

## Checkpoints and resumption

`ckpt/combined_train_v3/<run>/{last, best_overall, best_<task>}.pt` contain:
- model, optimiser and scheduler state
- per-stream sampler state (cycle, position), exposure counters
- Python, NumPy, torch and CUDA RNG states
- step, epoch, best scores, patience counter
- validation thresholds
- config and graph provenance

Resuming refuses a changed config or changed graph files. On a time limit, `run_full.sh` resubmits itself (exit code 3), as in v2.
