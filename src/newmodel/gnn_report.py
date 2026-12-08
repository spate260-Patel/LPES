"""GNN baselines vs v2, MLP and gradient boosting on the SAME test visits (v1 cohort 'test_core').
Reuses batch2_report.py's cohort, labels and scoring (scores_from). Noise rule as in batch2: a single run differs from
the 3-seed v2 mean only if |diff| > 2.3 x v2 seed std. Writes results/gnn_baselines.csv and prints the table."""
import os, numpy as np, pandas as pd
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "batch2_report.py")).read()
exec(src[: src.index("run = lambda tag")])                      # cohort, labels, scores_from (no report side effects)
run = lambda tag: scores_from(f"{R}/v2{tag}/pred_test_core.npz")
def group(paths):
    rs = [x for x in (scores_from(p) for p in paths) if x is not None]
    if not rs: return None, None, 0
    df = pd.DataFrame(rs); return df.mean(), (df.std(ddof=1) if len(rs) > 1 else None), len(rs)
m2, s2, n2 = group([f"{R}/v2{t}/pred_test_core.npz" for t in V2]); thr = 2.3 * s2
mm, ms, mn = group([f"{R}/flat/pred_test_core_mlp_s{s}.npz" for s in (612, 613, 614)])
hgb = scores_from(f"{R}/flat/pred_test_core_hgb.npz")
NAMES = {"gcn": "GCN (relation-agnostic)", "rgcn": "R-GCN (relation-specific)", "sage": "GraphSAGE (mean)", "gat": "GAT (8 heads)"}
rows = []
def add(name, r, sd=None, n=1, cmp=False):
    if r is None: rows.append({"model": name, "seeds": 0}); return
    row = {"model": name, "seeds": n, **{k: round(float(r[k]), 2) for k in COLS if k in r and not pd.isna(r[k])}}
    if sd is not None: row.update({f"{k} sd": round(float(sd[k]), 2) for k in COLS if k in sd})
    if cmp:
        d = r["Mean AUROC"] - m2["Mean AUROC"]; row["mean AUROC vs v2"] = round(float(d), 2)
        row["verdict"] = "v2 better" if d < -thr["Mean AUROC"] else ("baseline better" if d > thr["Mean AUROC"] else "same within noise")
    rows.append(row)
add("v2 (relation-aware graph transformer)", m2, s2, n2)
for e, nm in NAMES.items():
    paths = [f"{R}/gnn_{e}{t}/pred_test_core.npz" for t in ("", "_s613", "_s614")]
    m, s, n = group(paths); add(nm, m, s, n, cmp=n > 0)
add("MLP, no graph", mm, ms, mn, cmp=mn > 0); add("Gradient boosting, no graph", hgb, None, 1)
T = pd.DataFrame(rows); pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
print(f"Test visits (v1 cohort): mortality/readmission {len(I['mort']):,} | LoS {len(I['los']):,} | drugs {len(I['drug']):,}")
print(f"Noise threshold, mean AUROC (2.3 x v2 seed std): {thr['Mean AUROC']:.2f}\n"); print(T.to_string(index=False))
T.to_csv(f"{R}/gnn_baselines.csv", index=False); print(f"\nsaved {R}/gnn_baselines.csv")
