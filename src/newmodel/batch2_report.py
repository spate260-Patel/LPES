"""Batch 2 report. Everything on the SAME test visits (v1 cohort, 'test_core').
Noise rule: full v2 was trained with 3 seeds; a single run counts as a real difference from the v2 average only if
|difference| > 2.3 x seed std (2 x the std of 'one run minus a 3-run mean'). 3-seed vs 3-seed: |diff| > 2 x standard error.
A: all ablations (batch 1 + feature groups) | B: v2-lite vs v2 | C: non-graph baselines vs v2."""
import os, json, numpy as np, pandas as pd
from sklearn.metrics import roc_auc_score

BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr")); P2 = f"{BASE}/processed/v2"; R = f"{BASE}/results"
COLS = ["Mortality", "Readmission", "Length of stay", "Drug AUROC", "Drug AUPR", "Mean AUROC"]
ABL = [("_noclin", "All 63 clinical features"), ("_nolabs", "Labs (16 tests)"), ("_fnodemo", "Demographics (age, sex)"),
       ("_fnoadmit", "Admission type + location"), ("_fnocodes", "Code counts (n dx, n px, has px)"),
       ("_fnohist", "History (gaps, prior visits, prior LoS)"), ("_core", "Bigger cohort"),
       ("_noprim", "Primary-diagnosis relation"), ("_cbert", "SapBERT (vs ClinicalBERT)"),
       ("_nonpmiw", "NPMI weights in attention"), ("_nogap", "Day gaps in history attention")]
V2 = ["", "_s613", "_s614"]; LITE = ["_lite612", "_lite613", "_lite614"]

lab = pd.read_parquet(f"{P2}/labels_v2.parquet"); test = lab.split.values == "test"
vocab = json.load(open(f"{P2}/drug_vocab_v2.json")); a2i = {a: i for i, a in enumerate(vocab)}
dl = pd.read_parquet(f"{P2}/drug_labels_v2.parquet"); dl = dl[dl.atc4.isin(a2i)]
base_idx = np.load(f"{R}/v2/pred_test_core.npz")["idx"]
def sel(mask):
    idx = np.where(mask & test)[0]; return idx[np.isin(idx, base_idx)]
I = {"mort": sel(lab.core_mr.values), "los": sel(lab.core_los.values)}
idx_d = sel(lab.core_drug.values); rp = pd.Series(np.arange(len(idx_d)), index=lab.hadm_id.values[idx_d])
d2 = dl[dl.hadm_id.isin(rp.index)]
Yd = np.zeros((len(idx_d), len(vocab)), bool); Yd[rp[d2.hadm_id].values, d2.atc4.map(a2i).values] = True
okd = Yd.any(1) & ~Yd.all(1); I["drug"] = idx_d[okd]; Yd = Yd[okd]
Y = {"mort": lab.y_mort.values[I["mort"]].astype(int), "readm": lab.y_readm.values[I["mort"]].astype(int),
     "los": lab.y_los.values[I["los"]].astype(int)}

def scores_from(path, need_done=True):
    if not os.path.exists(path) or (need_done and not os.path.exists(os.path.join(os.path.dirname(path), "DONE"))):
        return None
    p = np.load(path); s = pd.Series(np.arange(len(p["idx"])), index=p["idx"]); r = {}
    if not set(I["mort"]).issubset(s.index): return None
    r["Mortality"] = roc_auc_score(Y["mort"], p["mort"][s[I["mort"]].values]) * 100
    r["Readmission"] = roc_auc_score(Y["readm"], p["readm"][s[I["mort"]].values]) * 100
    l = p["los"][s[I["los"]].values].astype(float); l /= l.sum(1, keepdims=True)
    r["Length of stay"] = roc_auc_score(Y["los"], l, multi_class="ovo", average="macro") * 100
    if "drug" in p.files:
        Pm = p["drug"][s[I["drug"]].values].astype(np.float32)
        rk = Pm.argsort(1).argsort(1) + 1; npos = Yd.sum(1); nneg = Yd.shape[1] - npos
        r["Drug AUROC"] = (((rk * Yd).sum(1) - npos * (npos + 1) / 2) / (npos * nneg)).mean() * 100
        o = np.argsort(-Pm, 1); ys = np.take_along_axis(Yd, o, 1).astype(float)
        r["Drug AUPR"] = (((ys.cumsum(1) / np.arange(1, Yd.shape[1] + 1)) * ys).sum(1) / ys.sum(1)).mean() * 100
        r["Mean AUROC"] = np.mean([r["Mortality"], r["Readmission"], r["Length of stay"], r["Drug AUROC"]])
    return r
run = lambda tag: scores_from(f"{R}/v2{tag}/pred_test_core.npz")
def group(tags, fn=run):
    rs = [x for x in (fn(t) for t in tags) if x is not None]
    if not rs: return None, None, 0
    df = pd.DataFrame(rs); return df.mean(), df.std(ddof=1) if len(rs) > 1 else None, len(rs)
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
f2 = lambda x: f"{x:.2f}"

m2, s2, n2 = group(V2)
print(f"\nTest visits (v1 cohort): mortality/readmission {len(I['mort']):,} | LoS {len(I['los']):,} | drugs {len(I['drug']):,}")
print(f"Full v2, {n2} seeds: " + " | ".join(f"{k} {m2[k]:.2f} +/- {s2[k]:.2f}" for k in COLS))
thr = 2.3 * s2
print("Noise threshold for a single run (2.3 x seed std): " + " | ".join(f"{k} {thr[k]:.2f}" for k in COLS))

print("\n=== A. ABLATIONS: one change turned off, minus the 3-seed v2 average (points). Negative = the change HELPS ===")
rows = []
for tag, name in ABL:
    r = run(tag)
    if r is None:
        st = "FAILED" if os.path.exists(f"{R}/v2{tag}/FAILED") else "not finished"; print(f"  {name:42s} {st}"); continue
    d = {k: r[k] - m2[k] for k in COLS}
    row = {"turned off": name, **{k: round(d[k], 2) for k in COLS}}
    row["verdict (mean AUROC)"] = "HELPS" if d["Mean AUROC"] < -thr["Mean AUROC"] else ("hurts" if d["Mean AUROC"] > thr["Mean AUROC"] else "no clear effect")
    row["tasks it clearly helps"] = ", ".join(k for k in COLS[:-1] if d[k] < -thr[k]) or "-"
    row["tasks it clearly hurts"] = ", ".join(k for k in COLS[:-1] if d[k] > thr[k]) or "-"
    rows.append(row)
if rows:
    A = pd.DataFrame(rows).sort_values("Mean AUROC")
    print(A[["turned off"] + COLS].to_string(index=False))
    print(); print(A[["turned off", "verdict (mean AUROC)", "tasks it clearly helps", "tasks it clearly hurts"]].to_string(index=False))
    A.to_csv(f"{R}/batch2_ablations.csv", index=False)

print("\n=== B. v2-lite (no NPMI weights, no day gaps, ClinicalBERT) vs full v2, 3 seeds each ===")
ml, sl, nl = group(LITE)
if nl:
    rows = []
    for k in COLS:
        diff = ml[k] - m2[k]
        se = np.sqrt((s2[k] ** 2) / n2 + ((sl[k] ** 2) / nl if sl is not None else s2[k] ** 2))
        rows.append({"metric": k, "v2": f"{m2[k]:.2f} +/- {s2[k]:.2f}",
                     "v2-lite": f"{ml[k]:.2f}" + (f" +/- {sl[k]:.2f}" if sl is not None else ""),
                     "lite - v2": round(diff, 2),
                     "verdict": "lite better" if diff > 2 * se else ("v2 better" if diff < -2 * se else "same")})
    B = pd.DataFrame(rows); print(f"({nl} lite seeds finished)"); print(B.to_string(index=False)); B.to_csv(f"{R}/batch2_lite.csv", index=False)
else:
    print("  not finished")

print("\n=== C. Does the graph help? Non-graph models on the same information vs v2 (3-seed average) ===")
F = f"{R}/flat"
hgb = scores_from(f"{F}/pred_test_core_hgb.npz")
mm, ms, mn = group([612, 613, 614], fn=lambda s: scores_from(f"{F}/pred_test_core_mlp_s{s}.npz"))
v1 = None
try:
    p1 = np.load(f"{R}/leakfree/pred_test.npz"); s1 = pd.Series(np.arange(len(p1["idx"])), index=p1["idx"])
    if set(I["mort"]).issubset(s1.index) and set(I["los"]).issubset(s1.index):
        l1 = p1["los"][s1[I["los"]].values].astype(float); l1 /= l1.sum(1, keepdims=True)
        v1 = {"Mortality": roc_auc_score(Y["mort"], p1["mort"][s1[I["mort"]].values]) * 100,
              "Readmission": roc_auc_score(Y["readm"], p1["readm"][s1[I["mort"]].values]) * 100,
              "Length of stay": roc_auc_score(Y["los"], l1, multi_class="ovo", average="macro") * 100}
except Exception as e:
    print("  (v1 not loaded:", e, ")")
rows = []
def add(name, r, sd=None):
    if r is None: rows.append({"model": name, **{k: "not finished" for k in COLS[:3]}}); return
    rows.append({"model": name, **{k: (f2(r[k]) + (f" +/- {sd[k]:.2f}" if sd is not None else "")) if k in r and not pd.isna(r[k]) else "-" for k in COLS}})
add("v1 leak-free (graph, paper features)", v1)
add("Gradient boosting, no graph", hgb)
add(f"MLP, no graph ({mn} seeds)" if mn else "MLP, no graph", None if not mn else mm.to_dict(), ms)
add(f"v2 (graph + clinical features, {n2} seeds)", m2.to_dict(), s2)
C = pd.DataFrame(rows); print(C.to_string(index=False)); C.to_csv(f"{R}/batch2_flat.csv", index=False)
if mn and "Mean AUROC" in mm:
    print(f"\nv2 minus MLP, mean AUROC: {m2['Mean AUROC'] - mm['Mean AUROC']:+.2f}  (positive = the graph model is better)")
if hgb:
    print("v2 minus gradient boosting: " + " | ".join(f"{k} {m2[k] - hgb[k]:+.2f}" for k in COLS[:3]))
print(f"\nsaved {R}/batch2_ablations.csv, batch2_lite.csv, batch2_flat.csv")
   