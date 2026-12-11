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
selected on validation mean AUROC. 2026-12-06 to 2026-12-07, 7 h 36 min. Seeds 613 and 614: jobs 3419515 and 3419516
(2026-12-09 / 10, 9 h 30 min and 7 h 30 min).

## Test results (v1 cohort `test_core`, same visits as all earlier tables, AUROC %)

| Model | Seeds | Mortality | Readmission | Length of stay | Drug AUROC | Drug AUPR | Mean AUROC | vs v2 | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| **v2** (relation-aware graph transformer) | 3 | 80.22 | 67.63 | 81.97 | 96.07 | 64.92 | **81.47 ± 0.08** | | |
| GCN | 3 | 79.52 | 66.85 | 81.91 | 96.31 | 66.25 | 81.15 ± 0.29 | −0.32 | v2 better |
| R-GCN | 3 | 79.47 | 67.11 | 82.44 | 96.43 | 66.99 | 81.36 ± 0.03 | −0.11 | same within noise |
| **GraphSAGE** | 3 | 80.19 | 67.89 | 82.56 | 96.45 | 67.26 | **81.77 ± 0.06** | **+0.30** | baseline better |
| GAT | 3 | 79.66 | 67.01 | 82.31 | 96.40 | 66.85 | 81.35 ± 0.35 | −0.12 | same within noise |
| MLP, no graph | 3 | 80.04 | 67.26 | 83.45 | 95.02 | 60.58 | 81.44 ± 0.15 | −0.03 | same within noise |
| Gradient boosting, no graph | 1 | 80.83 | 67.54 | 82.64 | – | – | – | | |

Noise rule (as in batch 2): a result differs from v2 only if |diff| > 2.3 × v2 seed SD = **0.18** mean AUROC.

Seed 612 best validation mean AUROC: R-GCN 0.8049 (epoch 60), GAT 0.8044 (45), GraphSAGE 0.8038 (45), GCN 0.8003 (45).
Seed 612 alone had GAT at 81.74; with 3 seeds GAT ties v2 and only GraphSAGE stays above the noise threshold.

## Findings

1. **The custom attention in v2 is not what makes it work.** Standard GraphSAGE beats v2 by +0.30 mean AUROC (3 seeds each,
   above the 0.18 noise threshold); R-GCN and GAT tie it.
2. **Treating every relation the same hurts.** Relation-agnostic GCN is the only encoder below v2 (−0.32), mostly
   on mortality and readmission.
3. **All GNNs beat v2 on drug recommendation** (AUPR 66.3 to 67.3 vs 64.9). This supports the earlier result that the graph helps drug recommendation.
4. Together with the no-graph MLP (81.44), the mean AUROC for mortality, readmission and LoS is set by the input features,
   not by the graph encoder.

## Caveats and next steps

- Three seeds per GNN (612, 613, 614), as for v2.
- The GNNs were capped at 60 epochs (CPU time). R-GCN was still improving at epoch 60. v2 used patience 30 with no cap.

## Files

| Path | Contents |
|---|---|
| `gnn_baselines.csv` | the table above (output of `gnn_report.py`) |
| `<encoder>/best.json`, `<encoder>_s613/`, `<encoder>_s614/` | best epoch with val, `test_core` and `test_all` metrics (seed 612, 613, 614) |
| `<encoder>/history.jsonl` | validation metrics every 5 epochs |
