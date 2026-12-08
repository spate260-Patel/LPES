"""Non-graph baselines for V3 (CPU). Same 1,285 inputs as newmodel/baseline_flat.py (63 clinical | dx / px of the visit |
dx / px of earlier visits | top-200 drugs of the previous visit; the visit's own drugs are never used), optionally
  + hist   admission-time history features (all tasks)
  + disch  discharge-time features (readmission and mortality ONLY, as in the graph adapter)
HistGradientBoosting per task (mortality, readmission, LoS); same split, labels, cohorts and test visits as train_v3.
  python flat_v3.py --data mimic4 --feats v2|hist|hist_disch --readm_label A|B30|B15 --tasks readm[,mort,los]
Writes <V3_ROOT>/results/flat_<data>_<feats>_<label>/pred_{val,test_core,test_all}.npz and metrics.json."""
import os, json, time, argparse
import numpy as np, pandas as pd, torch, dgl
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score, average_precision_score
ap = argparse.ArgumentParser(); ap.add_argument("--data", default="mimic4"); ap.add_argument("--feats", default="v2", choices=["v2", "hist", "hist_disch"])
ap.add_argument("--readm_label", default="A", choices=["A", "B30", "B15"]); ap.add_argument("--tasks", default="readm")
ap.add_argument("--seed", type=int, default=612)
ap.add_argument("--disch_groups", default="", help="subset of discharge feature groups: los,dest,icu,transfers,drugs,labs (default all)"); ap.add_argument("--max_iter", type=int, default=400)
args = ap.parse_args()
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr")); P2 = f"{BASE}/processed/v2"
XR = os.environ.get("V3_ROOT", f"{BASE}/experiments/readmission_v3"); P3 = f"{XR}/processed/{args.data}"
NAME = f"flat_{args.data}_{args.feats}_{args.readm_label}" + (f"_d-{args.disch_groups.replace(',', '+')}" if args.disch_groups else "") + (f"_s{args.seed}" if args.seed != 612 else "")
OUT = f"{XR}/results/{NAME}"; os.makedirs(OUT, exist_ok=True)

lab = pd.read_parquet(f"{P3}/labels_v3.parquet"); V = len(lab); split = lab.split.values; is_tr = split == "train"
g = dgl.load_graphs(f"{P2}/graph_v2.bin")[0][0]
vidx = g.nodes["visit"].data["visit_idx"].numpy().astype(np.int64)
vf = torch.load(f"{P2}/visit_feats_v2.pt", weights_only=False)["x"].numpy().astype(np.float32)
def multihot(et, n, cols=None):
    s, d = g.edges(etype=et); s, d = s.numpy(), d.numpy()
    if cols is not None: m = np.isin(s, cols); s, d = np.searchsorted(cols, s[m]), d[m]; n = len(cols)
    M = np.zeros((V, n), np.uint8); M[d, s] = 1; return M
def history(M):
    cs = np.cumsum(M, axis=0, dtype=np.int32); prev = np.zeros_like(cs); prev[1:] = cs[:-1]
    first = np.arange(V) - vidx; base = np.zeros_like(cs); m = first > 0; base[m] = cs[first[m] - 1]
    return ((prev - base) > 0).astype(np.uint8)
Dx = multihot(("diagnosis", "diagnosed_in", "visit"), g.num_nodes("diagnosis")); Px = multihot(("procedure", "treated_in", "visit"), g.num_nodes("procedure"))
rs, rd = [x.numpy() for x in g.edges(etype=("drug", "prescribed_in", "visit"))]
top = np.sort(np.argsort(-np.bincount(rs[is_tr[rd]], minlength=g.num_nodes("drug")))[:200])   # train visits only
R = multihot(("drug", "prescribed_in", "visit"), None, cols=top); Rprev = np.zeros_like(R); hp = vidx > 0; Rprev[hp] = R[np.where(hp)[0] - 1]
blocks = [vf, Dx, Px, history(Dx), history(Px), Rprev]
if args.feats != "v2": blocks.append(torch.load(f"{P3}/hist_feats.pt", weights_only=False)["x"].numpy())
X = np.hstack(blocks).astype(np.float32); del Dx, Px, R, Rprev, blocks
XD = None
if args.feats == "hist_disch":
    dd = torch.load(f"{P3}/disch_feats.pt", weights_only=False); XD = dd["x"].numpy()
    if args.disch_groups:
        GR = {"los": lambda n: n.startswith("d_los") or n == "d_log_los_days", "dest": lambda n: n.startswith("d_dest"),
              "icu": lambda n: "icu" in n, "transfers": lambda n: "transfer" in n, "drugs": lambda n: "drug" in n, "labs": lambda n: n.startswith("d_lab")}
        keep = [i for i, n in enumerate(dd["names"]) if any(GR[g](n) for g in args.disch_groups.split(","))]
        assert keep; XD = XD[:, keep]
log(f"{NAME}: shared features {X.shape[1]}" + (f" + discharge features {XD.shape[1]} (readm/mort only)" if XD is not None else ""))

num = lambda c: lab[c].astype("float").fillna(-1).astype(int).values
RY = {"A": "y_readm", "B30": "y_rb30", "B15": "y_rb15"}[args.readm_label]
RM, RMC = {"A": ("m_mr", "core_mr"), "B30": ("m_rb30", "m_rb30_core"), "B15": ("m_rb15", "m_rb15_core")}[args.readm_label]
Y = {"mort": num("y_mort"), "readm": num(RY), "los": num("y_los")}
B = lambda c: lab[c].values.astype(bool)
TRM = {"mort": B("m_mr"), "readm": B(RM) & (Y["readm"] >= 0), "los": B("elig2") & (Y["los"] >= 0)}
COR = {"mort": B("core_mr"), "readm": B(RMC) & (Y["readm"] >= 0), "los": B("core_los") & (Y["los"] >= 0)}
sets = {"val": (split == "val", TRM), "test_core": (split == "test", COR), "test_all": (split == "test", TRM)}
res, preds = {}, {s: {} for s in sets}
for k in args.tasks.split(","):
    t0 = time.time(); tr = np.where(is_tr & TRM[k])[0]
    Xk = (lambda idx: np.hstack([X[idx], XD[idx]])) if (XD is not None and k in ("readm", "mort")) else (lambda idx: X[idx])
    clf = HistGradientBoostingClassifier(max_iter=args.max_iter, learning_rate=0.1, max_leaf_nodes=63, early_stopping=True,
                                         validation_fraction=0.1, n_iter_no_change=20, random_state=args.seed).fit(Xk(tr), Y[k][tr])
    for s, (sm, Mk) in sets.items():
        idx = np.where(sm & Mk[k])[0]; p = clf.predict_proba(Xk(idx)); p = p[:, 1] if k != "los" else p
        preds[s][k] = (idx, p)
        y = Y[k][idx]
        res[f"{s}/{k}_auroc"] = roc_auc_score(y, p) if k != "los" else roc_auc_score(y, p, multi_class="ovo")
        if k != "los": res[f"{s}/{k}_aupr"] = average_precision_score(y, p); res[f"{s}/{k}_prev"] = float(y.mean())
    log(f"HGB {k}: {clf.n_iter_} iterations, {time.time() - t0:.0f}s | " + " ".join(f"{s} AUROC {res[f'{s}/{k}_auroc']:.4f}" for s in sets))
for s in sets:
    np.savez(f"{OUT}/pred_{s}.npz", **{f"{k}_idx": v[0] for k, v in preds[s].items()}, **{k: v[1] for k, v in preds[s].items()})
json.dump({"args": vars(args), **res}, open(f"{OUT}/metrics.json", "w"), indent=1)
open(f"{OUT}/DONE", "w").write("ok"); log("saved", OUT)
