"""Compare v2 with the v1 leak-free baseline on the SAME test visits (the v1 cohort), with paired
bootstrap 95% CIs. Drug metrics: both models scored on the cleaned labels, on the classes both predict."""
import os, json, argparse, numpy as np, pandas as pd, torch
from sklearn.metrics import roc_auc_score
ap = argparse.ArgumentParser(); ap.add_argument("--tag", default=""); ap.add_argument("--n_boot", type=int, default=1000)
args = ap.parse_args()
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr")); P2 = f"{BASE}/processed/v2"
lab = pd.read_parquet(f"{P2}/labels_v2.parquet"); test = lab.split.values == "test"
p2 = np.load(f"{BASE}/results/v2{args.tag}/pred_test_core.npz"); voc2 = json.load(open(f"{P2}/drug_vocab_v2.json"))
p1 = np.load(f"{BASE}/results/leakfree/pred_test.npz")
voc1 = list(torch.load(f"{BASE}/ckpt/leakfree_best.pt", map_location="cpu", weights_only=False)["vocab"])
s1 = pd.Series(np.arange(len(p1["idx"])), index=p1["idx"]); s2 = pd.Series(np.arange(len(p2["idx"])), index=p2["idx"])
rng = np.random.default_rng(0); rows = []
def both(mask):
    idx = np.where(mask & test)[0]; return idx[np.isin(idx, p1["idx"]) & np.isin(idx, p2["idx"])]
def report(task, a_full, b_full, diffs, n):
    lo, hi = np.percentile(diffs, [2.5, 97.5]) * 100
    verdict = "v2 better" if lo > 0 else ("v1 better" if hi < 0 else "tied")
    rows.append([task, n, b_full * 100, a_full * 100, (a_full - b_full) * 100, f"{lo:+.2f} to {hi:+.2f}", verdict])
def boot(y, a, b, f, n_boot):
    d = []
    for _ in range(n_boot):
        s = rng.integers(0, len(y), len(y))
        try: d.append(f(y[s], a[s]) - f(y[s], b[s]))
        except ValueError: pass
    return np.array(d)

for task, mcol, ycol, key in [("Mortality", "core_mr", "y_mort", "mort"), ("Readmission", "core_mr", "y_readm", "readm")]:
    idx = both(lab[mcol].values); y = lab[ycol].values[idx].astype(int)
    a, b = p2[key][s2[idx].values], p1[key][s1[idx].values]
    report(task, roc_auc_score(y, a), roc_auc_score(y, b), boot(y, a, b, roc_auc_score, args.n_boot), len(idx))

idx = both(lab.core_los.values); y = lab.y_los.values[idx].astype(int)
a = p2["los"][s2[idx].values].astype(float); a /= a.sum(1, keepdims=True)
b = p1["los"][s1[idx].values].astype(float); b /= b.sum(1, keepdims=True)
f = lambda yy, pp: roc_auc_score(yy, pp, multi_class="ovo", average="macro")
report("Length of stay", f(y, a), f(y, b), boot(y, a, b, f, max(100, args.n_boot // 5)), len(idx))

common = sorted(set(voc1) & set(voc2)); c1 = [voc1.index(x) for x in common]; c2 = [voc2.index(x) for x in common]
dl = pd.read_parquet(f"{P2}/drug_labels_v2.parquet"); dl = dl[dl.atc4.isin(common)]
idx = both(lab.core_drug.values); hid = lab.hadm_id.values[idx]
rp = pd.Series(np.arange(len(idx)), index=hid); dl = dl[dl.hadm_id.isin(rp.index)]
Ym = np.zeros((len(idx), len(common)), bool); ci = {x: i for i, x in enumerate(common)}
Ym[rp[dl.hadm_id].values, dl.atc4.map(ci).values] = True
ok = (Ym.sum(1) > 0) & (Ym.sum(1) < len(common)); Ym = Ym[ok]
A = p2["drug"][s2[idx[ok]].values][:, c2]; Bd = p1["drug"][s1[idx[ok]].values][:, c1]
def pv_auroc(Pm, Yv):
    r = Pm.argsort(1).argsort(1) + 1; npos = Yv.sum(1); nneg = Yv.shape[1] - npos
    return ((r * Yv).sum(1) - npos * (npos + 1) / 2) / (npos * nneg)
def pv_ap(Pm, Yv):
    o = np.argsort(-Pm, 1); ys = np.take_along_axis(Yv, o, 1).astype(float)
    return ((ys.cumsum(1) / np.arange(1, Yv.shape[1] + 1)) * ys).sum(1) / ys.sum(1)
for name, fn_ in [("Drug rec. AUROC", pv_auroc), ("Drug rec. AUPR", pv_ap)]:
    ua, ub = fn_(A, Ym), fn_(Bd, Ym); dd = ua - ub
    diffs = np.array([dd[rng.integers(0, len(dd), len(dd))].mean() for _ in range(args.n_boot)])
    report(name, ua.mean(), ub.mean(), diffs, len(dd))

df = pd.DataFrame(rows, columns=["task", "test visits", "v1 leak-free", "v2", "v2 - v1", "95% CI", "verdict"])
pd.set_option("display.width", 200)
print(f"\nSame test visits (v1 cohort). Drug: cleaned labels, {len(common)} classes both models predict.\n")
print(df.round(2).to_string(index=False))
m1 = df[df.task != "Drug rec. AUPR"]["v1 leak-free"].mean(); m2 = df[df.task != "Drug rec. AUPR"]["v2"].mean()
print(f"\nMean AUROC (4 tasks): v1 {m1:.2f} -> v2 {m2:.2f} ({m2 - m1:+.2f})")
df.to_csv(f"{BASE}/results/v2{args.tag}/compare_v1_v2.csv", index=False)
