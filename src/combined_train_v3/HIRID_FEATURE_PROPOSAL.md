# Proposal: make HiRID ICU length of stay predictable at 24 h (NOT implemented; needs a graph rebuild)

## Evidence that the current task has no usable signal (validation only)

The `icu_los_24h` view, verified on actual validation batches, shows the target only:
- `age`, `male`, `ds=hirid` (5-year age bins);
- one `apache_in` edge, when the APACHE group was first recorded ≤ 24 h after ICU admission (95.8% of validation stays).

All 13 other current-stay relations are hidden. The labs in the graph are last values over the *whole* ICU stay, so they cannot be used
at 24 h. Drug edges carry no time.

HiRID validation (1,659 stays, bins 1–9):

| Method | Accuracy | Balanced acc. | Macro-F1 | QWK |
|---|---|---|---|---|
| majority class | 0.465 | 0.111 | 0.071 | 0.000 |
| stratified random (train prior) | 0.265 | 0.111 | 0.110 | – |
| logistic regression (age, sex, APACHE), class-balanced | 0.153 | 0.135 | 0.093 | 0.081 |
| gradient boosting (age, sex, APACHE), class-balanced | 0.160 | 0.127 | 0.103 | 0.087 |
| graph model main_s612, epoch 7 | 0.456 | see ANALYSIS_main_s612.md | 0.081 | 0.039 |

With these inputs ICU LoS is essentially not predictable. This is a task-definition limit, not a model or training failure.

## Proposed changes (each needs graph work and revalidation)

1. **Windowed HiRID observations (0–24 h after ICU admission).** In `hirid_workflow`/`extract_sources.py`, compute per-stay
   features from the first 24 h only:
   - last value, min/max and count for the 15 mapped labs;
   - heart rate, blood pressure, SpO2, respiratory rate and temperature summaries;
   - GCS where recorded.

   Store them as separate feature columns (`lab24_*`, `vital24_*`), not overwriting the whole-stay columns. Fit the scaling on
   **training** stays only. Add a `current_labs_24h` feature group, allowed only by `icu_los_24h`.
2. **Time-stamped pharma within 24 h.** Add `prescribed_24h` edges for HiRID administrations in [admission, admission + 24 h]:
   vasopressors, sedation, ventilation-related drugs. They are visible to `icu_los_24h` and hidden from views that need the stay-level `prescribed` relation.
3. **Organ-support indicators at 24 h** (mechanical ventilation, vasopressor dose, renal replacement), from HiRID variables, as features.
4. **Label review:** whether "remaining ICU LoS after 24 h" (bins of LoS − 1 d), or a binary "ICU stay > 3 d given ≥ 24 h", is a better
   clinical target. Any new label must be a *separate* task, not a replacement.
5. **Validation:** extend `validate_v3.py` with a 24 h-window audit: no HiRID observation or administration after admission + 24 h may reach
   an `icu_los_24h` target. Use a functional-invariance test that perturbs post-24-h measurements.

## Cost and sequencing

This is a graph rebuild (`combined_graph_v4`) with new validation, then a new training pilot. Until then, `icu_los_24h` stays in protocol v2
exactly as declared (same metric, equal weight), and its results are reported as uninformative.
