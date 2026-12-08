# Standard GNN baselines vs v2 (GCN, R-GCN, GraphSAGE, GAT)

Aggregate metrics only (no patient-level data, no predictions). Code: `src/newmodel/model_gnn_baselines.py`,
`src/newmodel/train_gnn.py`, `src/newmodel/run_gnn_cpu.sh`; table: `src/newmodel/gnn_report.py`.

**Question.** Does v2's relation-aware graph transformer matter, or would a standard GNN do as well? In each baseline, **only
the graph layer changes**. Input projections, visit time encoding, gap-aware history attention, task heads, DB-MTL training,
features, cohort and test visits are all identical to v2. Any difference therefore comes from message passing alone.

| Encoder | Message passing per layer |
|---|---|
| GCN | one GraphConv shared by all relations (relation-agnostic), summed over relations |
| R-GCN | one GraphConv per relation (relation-specific weights), summed |
| GraphSAGE | one SAGEConv (mean) shared by all relations, averaged |
| GAT | one GATConv (8 heads) shared by all relations, averaged |

Run: Slurm job 3279088 (CPU, 32 cores, all four in parallel), seed 612, 60 epochs max, evaluated every 5 epochs, model
selected on validation mean AUROC. 2026-12-06 to 2026-12-07, 7 h 36 min.

## Test results (v1 cohort `test_core`, same visits as all earlier tables, AUROC %)

| Model | Seeds | Mortality | Readmission | Length of stay | Drug AUROC | Drug AUPR | Mean AUROC | vs v2 | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| **v2** (relation-aware graph transformer) | 3 | 80.22 | 67.63 | 81.97 | 96.07 | 64.92 | **81.47 ± 0.08** | | |
| GCN | 1 | 78.79 | 66.14 | 81.99 | 96.36 | 66.60 | 80.82 | −0.65 | v2 better |
| R-GCN | 1 | 79.29 | 67.09 | 82.55 | 96.49 | 67.32 | 81.35 | −0.12 | same within noise |
| GraphSAGE | 1 | 80.07 | 67.79 | 82.68 | 96.48 | 67.39 | 81.76 | +0.28 | baseline better |
| GAT | 1 | 80.43 | 67.55 | 82.51 | 96.47 | 67.28 | 81.74 | +0.27 | baseline better |
| MLP, no graph | 3 | 80.04 | 67.26 | 83.45 | 95.02 | 60.58 | 81.44 ± 0.15 | −0.03 | same within noise |
| Gradient boosting, no graph | 1 | 80.83 | 67.54 | 82.64 | – | – | – | | |

Noise rule (as in batch 2): a result differs from v2 only if |diff| > 2.3 × v2 seed SD = **0.18** mean AUROC.

Best validation mean AUROC: R-GCN 0.8049 (epoch 60), GAT 0.8044 (45), GraphSAGE 0.8038 (45), GCN 0.8003 (45).

## Findings

1. **The custom attention in v2 is not what makes it work.** Standard GraphSAGE and GAT match or slightly beat v2 (+0.27 to
   +0.28 mean AUROC). The gain sits just above the noise threshold, and it comes from one seed compared against a 3-seed mean.
2. **Treating every relation the same hurts.** Relation-agnostic GCN is the only encoder clearly below v2 (−0.65), mostly
   on mortality and readmission.
3. **All GNNs beat v2 on drug recommendation** (AUPR 66.6 to 67.4 vs 64.9). This supports the earlier result that the graph helps drug recommendation.
4. Together with the no-graph MLP (81.44), the mean AUROC for mortality, readmission and LoS is set by the input features,
   not by the graph encoder.

## Caveats and next steps

- **One seed per GNN.** "Baseline better" needs seeds 613 and 614 (`SEED=613 sbatch run_gnn_cpu.sh`) before it is reported.
- The GNNs were capped at 60 epochs (CPU time). R-GCN was still improving at epoch 60. v2 used patience 30 with no cap.

## Files

| Path | Contents |
|---|---|
| `gnn_baselines.csv` | the table above (output of `gnn_report.py`) |
| `<encoder>/best.json` | best epoch with val, `test_core` and `test_all` metrics |
| `<encoder>/history.jsonl` | validation metrics every 5 epochs |
