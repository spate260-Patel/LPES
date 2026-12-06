"""Evaluate V3 / V2 / flat runs on the SAME test visits with the full metric set, seed aggregation and
patient-clustered paired bootstrap CIs (patients resampled, so frequent readmitters do not shrink the CIs).
  python evaluate_v3.py --data mimic4 --label A --set test_core --groups "V2=v2base;V3-hist=e1_hist" --ref V2
A group "NAME=stem" collects runs stem_s612, stem_s613, stem_s614 (or the bare stem). Flat runs (flat_*) are
supported for the tasks they predict. Thresholds (F1-optimal) and Platt recalibration are fitted on VALIDATION only.
Writes reports/eval_<data>_<label>_<set>.md and .json."""
import os, json, glob, argparse
import numpy as np, pandas as pd
from sklearn.metrics import (roc_auc_score, average_precision_score, f1_score, accuracy_score, precision_score,
                             recall_score, confusion_matrix, brier_score_loss)
from sklearn.linear_model import LogisticRegression
ap = argparse.ArgumentParser(); ap.add_argument("--data", default="mimic4"); ap.add_argument("--label", default="A")
ap.add_argument("--set", default="test_core"); ap.add_argument("--groups", required=True); ap.add_argument("--ref", default=None)
ap.add_argument("--boot", type=int, default=1000); ap.add_argument("--tag", default="")
ap.add_argument("--subset", default="", help="restrict test/val visits to rows where this labels_v3 column is true")
args = ap.parse_args()
BASES = {"mimic4": "/scratch/{u}/lpes/mightehr", "mimic3": "/scratch/{u}/lpes/mightehr_m3", "joint": "/scratch/{u}/lpes/mightehr_joint"}
BASE = BASES[args.data].format(u=os.environ["USER"]); P2 = f"{BASE}/processed/v2"
XR = f"/scratch/{os.environ['USER']}/lpes/mightehr/experiments/readmission_v3"; P3 = f"{XR}/processed/{args.data}"
REP = os.path.expanduser("~/lpes_experiments/readmission_v3/reports"); os.makedirs(REP, exist_ok=True)
lab = pd.read_parquet(f"{P3}/labels_v3.parquet"); V = len(lab); split = lab.split.values
pid = pd.factorize(lab.subject_id)[0]
num = lambda c: lab[c].astype("float").fillna(-1).astype(int).values
RY, RM, RMC = {"A": ("y_readm", "m_mr", "core_mr"), "B30": ("y_rb30", "m_rb30", "m_rb30_core"), "B15": ("y_rb15", "m_rb15", "m_rb15_core")}[args.label]
Y = {"mort": num("y_mort"), "readm": num(RY), "los": num("y_los")}
B = lambda c: lab[c].values.astype(bool)
vocab = json.load(open(f"{P2}/drug_vocab_v2.json")); a2i = {a: i for i, a in enumerate(vocab)}
dl = pd.read_parquet(f"{P2}/drug_labels_v2.parquet"); dl = dl[dl.atc4.isin(a2i)]
DR = np.zeros((V, len(vocab)), bool); DR[pd.Series(np.arange(V), index=lab.hadm_id.values)[dl.hadm_id].values, dl.atc4.map(a2i).values] = True
core = args.set == "test_core"
M = {"mort": B("core_mr" if core else "m_mr"), "readm": B(RMC if core else RM) & (Y["readm"] >= 0),
     "los": B("core_los" if core else "elig2") & (Y["los"] >= 0), "drug": B("core_drug" if core else "m_drug") & DR.any(1)}
MV = {"mort": B("m_mr"), "readm": B(RM) & (Y["readm"] >= 0), "los": B("elig2") & (Y["los"] >= 0), "drug": B("m_drug") & DR.any(1)}
if args.subset:
    for D_ in (M, MV):
        for k in D_: D_[k] = D_[k] & (~B(args.subset[1:]) if args.subset.startswith("~") else B(args.subset))
TEST = {k: np.where(m & (split == "test"))[0] for k, m in M.items()}; VAL = {k: np.where(m & (split == "val"))[0] for k, m in MV.items()}

def load(run, s):
    f = f"{XR}/results/{run}/pred_{s}.npz"
    if not os.path.exists(f): return None
    z = np.load(f); out = {}
    for k in ["mort", "readm", "los", "drug"]:
        if k not in z.files: continue
        idx = z[f"{k}_idx"] if f"{k}_idx" in z.files else z["idx"]
        out[k] = pd.Series(list(z[k]), index=idx) if z[k].ndim > 1 else pd.Series(z[k], index=idx)
    return out
def get(pred, k, idx):
    s = pred[k]; ok = np.isin(idx, s.index.values); x = s.reindex(idx[ok]).values
    return idx[ok], (np.stack(x) if len(x) and np.ndim(x[0]) else np.asarray(x, dtype=float))
def ece(p, y, n=10):
    b = np.minimum((p * n).astype(int), n - 1); return sum(abs(y[b == i].mean() - p[b == i].mean()) * (b == i).mean() for i in range(n) if (b == i).any())
def drug_scores(P, Yd):
    r = P.argsort(1).argsort(1) + 1; npos = Yd.sum(1); nneg = Yd.shape[1] - npos; ok = (npos > 0) & (nneg > 0)
    au = ((r * Yd).sum(1) - npos * (npos + 1) / 2) / np.maximum(npos * nneg, 1)
    o = np.argsort(-P, 1); ys = np.take_along_axis(Yd, o, 1).astype(float)
    ap_ = ((ys.cumsum(1) / np.arange(1, Yd.shape[1] + 1)) * ys).sum(1) / np.maximum(ys.sum(1), 1)
    top = np.zeros_like(Yd); rk = np.argsort(o, 1); top = rk < npos[:, None]
    jac = (top & Yd).sum(1) / np.maximum((top | Yd).sum(1), 1)
    return au[ok], ap_[ok], jac[ok], ok

def full_metrics(run):
    pt, pv = load(run, args.set), load(run, "val")
    if pt is None: return None
    R = {}
    for k in ["mort", "readm"]:
        if k not in pt: continue
        idx, p = get(pt, k, TEST[k]); y = Y[k][idx]
        R[f"{k}_n"], R[f"{k}_prev"] = len(y), float(y.mean())
        R[f"{k}_auroc"], R[f"{k}_auprc"] = roc_auc_score(y, p), average_precision_score(y, p)
        R[f"{k}_brier_raw"], R[f"{k}_ece_raw"] = brier_score_loss(y, p), ece(p, y)
        if pv is not None and k in pv:
            vi, q = get(pv, k, VAL[k]); yv = Y[k][vi]
            lr = LogisticRegression().fit(np.log(np.clip(q, 1e-6, 1 - 1e-6) / np.clip(1 - q, 1e-6, 1))[:, None], yv)
            pc = lr.predict_proba(np.log(np.clip(p, 1e-6, 1 - 1e-6) / np.clip(1 - p, 1e-6, 1))[:, None])[:, 1]
            R[f"{k}_brier_cal"], R[f"{k}_ece_cal"] = brier_score_loss(y, pc), ece(pc, y)
            ths = np.quantile(q, np.linspace(0.5, 0.995, 120)); f1v = [f1_score(yv, q >= t) for t in ths]; th = float(ths[int(np.argmax(f1v))])
            yh = p >= th; R[f"{k}_threshold_val"] = th
            R[f"{k}_precision"], R[f"{k}_recall"], R[f"{k}_f1"], R[f"{k}_acc"] = precision_score(y, yh, zero_division=0), recall_score(y, yh), f1_score(y, yh), accuracy_score(y, yh)
            R[f"{k}_confusion"] = confusion_matrix(y, yh).ravel().tolist()      # tn, fp, fn, tp
    if "los" in pt:
        idx, p = get(pt, "los", TEST["los"]); y = Y["los"][idx]; p = p / p.sum(1, keepdims=True)
        R["los_acc"], R["los_auroc"], R["los_f1"] = accuracy_score(y, p.argmax(1)), roc_auc_score(y, p, multi_class="ovo", average="macro"), f1_score(y, p.argmax(1), average="weighted")
    if "drug" in pt:
        idx, p = get(pt, "drug", TEST["drug"]); au, ap_, jac, _ = drug_scores(p, DR[idx])
        R["drug_auroc"], R["drug_auprc"], R["drug_jaccard"] = au.mean(), ap_.mean(), jac.mean()
    if all(f"{k}_auroc" in R for k in ["mort", "readm", "los", "drug"]):
        R["mean_auroc"] = float(np.mean([R["mort_auroc"], R["readm_auroc"], R["los_auroc"], R["drug_auroc"]]))
    return R

def runs_of(stem):
    rs = sorted(os.path.basename(d) for d in glob.glob(f"{XR}/results/{stem}_s6[0-9][0-9]") if os.path.exists(f"{d}/DONE"))
    return rs or ([stem] if os.path.exists(f"{XR}/results/{stem}/DONE") else [])
def task_scores(run, rng_idx=None):
    """per-task point scores used by the bootstrap; rng_idx = dict of resampled test rows per task"""
    pt = load(run, args.set); out = {}
    for k in ["mort", "readm", "los", "drug"]:
        if pt is None or k not in pt: continue
        idx = TEST[k] if rng_idx is None else rng_idx[k]; i2, p = get(pt, k, idx)
        if len(i2) != len(idx): continue
        if k in ("mort", "readm"): out[k] = (Y[k][i2], p)
        elif k == "los": out[k] = (Y[k][i2], p / p.sum(1, keepdims=True))
        else: out[k] = drug_scores(p, DR[i2])[0]
    return out
def score(k, v):
    if k in ("mort", "readm"): return roc_auc_score(*v)
    if k == "los": return roc_auc_score(v[0], v[1], multi_class="ovo", average="macro")
    return v.mean()

groups = [tuple(x.split("=")) for x in args.groups.split(";") if x]
rows, J = [], {}
COLS = ["mort_auroc", "mort_auprc", "readm_auroc", "readm_auprc", "readm_prev", "readm_f1", "readm_ece_cal", "los_acc", "los_auroc", "los_f1",
        "drug_auroc", "drug_auprc", "drug_jaccard", "mean_auroc"]
for name, stem in groups:
    rs = runs_of(stem); ms = [m for m in (full_metrics(r) for r in rs) if m]
    if not ms: rows.append({"model": name, "seeds": 0}); continue
    J[name] = {"runs": rs, "per_run": ms}
    row = {"model": name, "seeds": len(ms)}
    for c in COLS:
        vals = [m[c] for m in ms if c in m]
        if vals: row[c] = f"{100 * np.mean(vals):.2f}" + (f" ± {100 * np.std(vals, ddof=1):.2f}" if len(vals) > 1 else "")
    rows.append(row)
tab = pd.DataFrame(rows).fillna("-")

# patient-clustered paired bootstrap of (group mean over seeds) - (ref mean over seeds)
boot_rows = []
if args.ref:
    rng = np.random.default_rng(0)
    pats = {k: pid[TEST[k]] for k in TEST}
    for name, stem in groups:
        if name == args.ref or name not in J or args.ref not in J: continue
        A, Bs = J[name]["runs"], J[args.ref]["runs"]
        cache = {r: task_scores(r) for r in A + Bs}
        for k in ["mort", "readm", "los", "drug"]:
            if not all(k in cache[r] for r in A + Bs): continue
            pt_ = np.mean([score(k, cache[r][k]) for r in A]) - np.mean([score(k, cache[r][k]) for r in Bs])
            up = np.unique(pats[k]); pos_of = pd.Series(np.arange(len(pats[k]))).groupby(pats[k]).apply(np.array)
            d = []
            for _ in range(args.boot if k != "los" else max(100, args.boot // 5)):
                sel = np.concatenate(pos_of.loc[rng.choice(up, len(up))].values)
                try:
                    sa = [score(k, tuple(x[sel] for x in cache[r][k]) if k != "drug" else cache[r][k][sel]) for r in A]
                    sb = [score(k, tuple(x[sel] for x in cache[r][k]) if k != "drug" else cache[r][k][sel]) for r in Bs]
                    d.append(np.mean(sa) - np.mean(sb))
                except ValueError: pass
            lo, hi = np.percentile(d, [2.5, 97.5])
            boot_rows.append({"model": name, "vs": args.ref, "task": k, "diff": f"{100 * pt_:+.2f}", "95% CI (patient bootstrap)": f"[{100 * lo:+.2f}, {100 * hi:+.2f}]",
                              "verdict": "better" if lo > 0 else ("worse" if hi < 0 else "no significant difference")})
title = f"Evaluation: {args.data}, readmission label {args.label}, {args.set}" + (f", subset {args.subset}" if args.subset else "")
md = [f"# {title}", "", f"Test visits: " + ", ".join(f"{k} {len(v):,}" for k, v in TEST.items()) +
      f" | readmission prevalence {100 * Y['readm'][TEST['readm']].mean():.2f}%", "", "Values in %, mean ± sd over seeds.", "",
      tab.to_markdown(index=False)]
if boot_rows: md += ["", "## Paired differences (patient-clustered bootstrap)", "", pd.DataFrame(boot_rows).to_markdown(index=False)]
md += ["", "## Readmission and mortality detail per run (validation-selected F1 threshold; confusion = tn, fp, fn, tp)", ""]
det = []
for name in J:
    for r, m in zip(J[name]["runs"], J[name]["per_run"]):
        det.append({"run": r, **{c: (m[c] if isinstance(m.get(c), list) else (round(100 * m[c], 2) if c in m and "confusion" not in c and "threshold" not in c else m.get(c)))
                                 for c in ["readm_auroc", "readm_auprc", "readm_precision", "readm_recall", "readm_f1", "readm_confusion", "readm_brier_raw", "readm_brier_cal",
                                           "readm_ece_raw", "readm_ece_cal", "mort_auroc", "mort_auprc", "mort_f1", "mort_acc", "mort_brier_cal"]}})
if det: md.append(pd.DataFrame(det).to_markdown(index=False))
f = f"{REP}/eval_{args.data}_{args.label}_{args.set}{args.tag}"
open(f + ".md", "w").write("\n".join(md) + "\n"); json.dump({"groups": J, "bootstrap": boot_rows}, open(f + ".json", "w"), indent=1, default=float)
print("\n".join(md))
