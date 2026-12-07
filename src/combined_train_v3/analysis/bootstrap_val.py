"""Patient-level bootstrap on VALIDATION predictions (val_pred_<ckpt>.npz from dump_val_predictions.py). CPU.
   python bootstrap_val.py --run main_s612 [--B 1000]
- Resamples PATIENTS with replacement within each task x dataset (all of a patient's eligible visits move together),
  identical resamples for every checkpoint -> paired intervals for checkpoint differences.
- Binary: AUROC, AUPRC. Ordinal: macro-F1 (bins present), balanced accuracy, accuracy, QWK.
  Drug: micro-F1 at the checkpoint's validation-selected threshold (optimistic, threshold chosen on this data) and at 0.5, P@10.
- Thresholds are taken as fixed from the checkpoint (not re-selected per replicate).
Writes results/combined_train_v3/<run>/analysis/bootstrap.{json,csv} (aggregate only). Never reads test predictions."""
import os, sys, glob, json, argparse, numpy as np, pandas as pd
from sklearn.metrics import roc_auc_score, average_precision_score, f1_score, balanced_accuracy_score, accuracy_score, cohen_kappa_score
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr"))
ap = argparse.ArgumentParser(); ap.add_argument("--run", required=True); ap.add_argument("--B", type=int, default=1000)
ap.add_argument("--ckpts", default="best_overall,best_mort,best_readm15_disch,best_los_admit,best_icu_los_24h,best_drug,last")
a = ap.parse_args()
A = f"{BASE}/results/combined_train_v3/{a.run}/analysis"; GD = f"{BASE}/processed/combined_graph_v3"
V = pd.read_parquet(f"{GD}/visits.parquet", columns=["vid", "subject", "split"]); L = pd.read_parquet(f"{GD}/labels.parquet")
cfg = json.load(open(f"{BASE}/results/combined_train_v3/{a.run}/run_manifest.json"))["config"]
vocab = json.load(open(f"{BASE}/results/combined_train_v3/{a.run}/drug_label_vocab.json")); a2i = {c: i for i, c in enumerate(vocab)}
P = {c: np.load(f"{A}/val_pred_{c}.npz") for c in a.ckpts.split(",") if os.path.exists(f"{A}/val_pred_{c}.npz")}
TH = {c: json.load(open(f"{A}/thresholds_{c}.json")) for c in P}
EP = {c: int(P[c]["epoch"]) for c in P}
LABEL = {"mort": "y_mort", "readm15_disch": "y_readm15_disch", "los_admit": "y_los", "icu_los_24h": "y_icu_los_24h"}
KIND = {"mort": "binary", "readm15_disch": "binary", "los_admit": "ordinal", "icu_los_24h": "ordinal", "drug": "multilabel"}
CLS = {"los_admit": list(range(10)), "icu_los_24h": list(range(1, 10))}
dl = pd.read_parquet(f"{GD}/drug_labels.parquet")

def metrics(t, y, p, thr):
    if KIND[t] == "binary":
        if len(np.unique(y)) < 2: return {"auroc": np.nan, "auprc": np.nan}
        return {"auroc": roc_auc_score(y, p), "auprc": average_precision_score(y, p)}
    if KIND[t] == "ordinal":
        cl = CLS[t]; yh = np.asarray(cl)[p[:, cl].argmax(1)]; pres = sorted(set(y))
        return {"macro_f1": f1_score(y, yh, labels=pres, average="macro", zero_division=0), "balanced_acc": balanced_accuracy_score(y, yh),
                "accuracy": accuracy_score(y, yh), "qwk": cohen_kappa_score(y, yh, weights="quadratic")}
    # multilabel: p is the per-visit statistics matrix from drug_stats() (columns: tp,npred,ntrue @thr | @0.5 | hits@10)
    S = p.sum(0)
    return {"micro_f1@thr": 2 * S[0] / (S[1] + S[2]), "micro_f1@0.5": 2 * S[3] / (S[4] + S[5]), "precision@10": S[6] / (10 * len(p))}

def drug_stats(Y, P, thr):
    """per-visit sufficient statistics; micro-F1 and P@10 of any resample are functions of their sums"""
    cols = []
    for th in (thr, 0.5):
        yh = P >= th; cols += [(yh & Y).sum(1), yh.sum(1), Y.sum(1)]
    top = np.argpartition(-P, 10, axis=1)[:, :10]; cols.append(np.take_along_axis(Y, top, 1).sum(1))
    return np.stack(cols, 1).astype(np.float64)

rows, res = [], {}
keys = sorted({k.rsplit("/", 1)[0] for k in P[next(iter(P))].files if k.endswith("/vid")})
for key in keys:
    t, d = key.split("/"); vid = P[next(iter(P))][f"{key}/vid"]
    assert (V.split.values[vid] == "val").all(), "non-validation visit in predictions"
    order = {c: np.argsort(P[c][f"{key}/vid"]) for c in P}; vs = np.sort(vid)
    for c in P: assert (P[c][f"{key}/vid"][order[c]] == vs).all(), f"{c}: target set differs"
    if KIND[t] == "multilabel":
        sub = dl[dl.vid.isin(set(vs)) & dl.atc4.isin(a2i)]; Y = np.zeros((len(vs), len(vocab)), bool)
        pos = pd.Series(np.arange(len(vs)), index=vs); Y[pos[sub.vid].values, sub.atc4.map(a2i).values] = True; y = Y
    else: y = pd.to_numeric(L[LABEL[t]].values[vs]).astype(int)
    pr = {c: P[c][f"{key}/p"][order[c]].astype(np.float32) for c in P}
    if KIND[t] == "multilabel": pr = {c: drug_stats(y, pr[c], TH[c].get(key)) for c in P}
    subj = V.subject.values[vs]; pats, inv = np.unique(subj, return_inverse=True)
    groups = pd.Series(np.arange(len(vs))).groupby(inv).agg(list).values
    rng = np.random.default_rng(612); B = a.B
    point = {c: metrics(t, y, pr[c], TH[c].get(key)) for c in P}
    boot = {c: [] for c in P}
    for b in range(B):
        draw = rng.integers(0, len(pats), len(pats)); idx = np.concatenate([groups[i] for i in draw])
        for c in P: boot[c].append(metrics(t, y[idx], pr[c][idx], TH[c].get(key)))
    res[key] = {"n_targets": int(len(vs)), "n_patients": int(len(pats)), "positives": int(y.sum()) if KIND[t] == "binary" else None, "by_ckpt": {}}
    for c in P:
        r = {}
        for m in point[c]:
            arr = np.array([x[m] for x in boot[c]], float); arr = arr[np.isfinite(arr)]
            lo, hi = np.percentile(arr, [2.5, 97.5]); r[m] = {"est": float(point[c][m]), "lo": float(lo), "hi": float(hi), "se": float(arr.std())}
            if c != "best_overall":
                dif = np.array([x[m] for x in boot[c]], float) - np.array([x[m] for x in boot["best_overall"]], float); dif = dif[np.isfinite(dif)]
                dlo, dhi = np.percentile(dif, [2.5, 97.5]); r[m]["diff_vs_best_overall"] = {"est": float(point[c][m] - point["best_overall"][m]), "lo": float(dlo), "hi": float(dhi)}
            rows.append({"task_dataset": key, "ckpt": c, "epoch": EP[c], "metric": m, **{k: v for k, v in r[m].items() if k != "diff_vs_best_overall"},
                         **({f"diff_{k}": v for k, v in r[m]["diff_vs_best_overall"].items()} if "diff_vs_best_overall" in r[m] else {})})
        res[key]["by_ckpt"][c] = r
    print(f"done {key} ({len(pats)} patients)", flush=True)
json.dump({"B": a.B, "epochs": EP, "results": res, "note": "validation only; patient-level percentile bootstrap"}, open(f"{A}/bootstrap.json", "w"), indent=1)
pd.DataFrame(rows).to_csv(f"{A}/bootstrap.csv", index=False); print("wrote", f"{A}/bootstrap.{{json,csv}}")
