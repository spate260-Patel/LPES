"""python evaluate.py --mode faithful|leakfree   -> metrics table, Delta_p, calibration"""
import os, sys, json, argparse
import numpy as np, pandas as pd, torch
from sklearn.metrics import roc_auc_score, average_precision_score, f1_score, accuracy_score

BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr") + ""); P = f"{BASE}/processed"
ap = argparse.ArgumentParser(); ap.add_argument("--mode", default="faithful"); ap.add_argument("--tag", default="")
ap.add_argument("--split", default="test"); args = ap.parse_args()
NAME = args.mode + args.tag; OUT = f"{BASE}/results/{NAME}"

lab = pd.read_parquet(f"{P}/labels.parquet"); V = len(lab)
pr = np.load(f"{OUT}/pred_{args.split}.npz"); idx = pr["idx"]
ck = torch.load(f"{BASE}/ckpt/{NAME}_best.pt", map_location="cpu", weights_only=False)
vocab = ck["vocab"]; a2i = {a: i for i, a in enumerate(vocab)}
print(f"{NAME}: best epoch {ck['epoch']} | split={args.split} | n={len(idx):,}")

# labels
y = {k: lab[c].astype("float").fillna(-1).astype(int).values[idx]
     for k, c in [("mort", "y_mort"), ("readm", "y_readm"), ("los", "y_los")]}
rxa = pd.read_parquet(f"{P}/rx_atc.parquet"); rxa["atc4"] = rxa.atc.str[:5]
pos = pd.Series(np.arange(len(idx)), index=lab.hadm_id.values[idx])
pp_ = rxa[rxa.hadm_id.isin(pos.index)][["hadm_id", "atc4"]].drop_duplicates()
pp_ = pp_[pp_.atc4.isin(a2i)]
DR = np.zeros((len(idx), len(vocab)), dtype=bool)
DR[pos[pp_.hadm_id].values, pp_.atc4.map(a2i).values] = True
md = lab.m_drugrec.values[idx] & DR.any(1)

def ece(conf, correct, M=10):
    b = np.minimum((conf * M).astype(int), M - 1); e = 0.0
    for m in range(M):
        s = b == m
        if s.any(): e += s.mean() * abs(correct[s].mean() - conf[s].mean())
    return e

def bin_ece(p, yy):  # binary: confidence = prob of chosen class
    pred = (p >= 0.5).astype(int); conf = np.where(pred == 1, p, 1 - p)
    return ece(conf, (pred == yy).astype(float))

def prior_correct(p, rate, train_rate=0.5):  # undo balanced-batch training
    lo = np.log(np.clip(p, 1e-7, 1 - 1e-7) / np.clip(1 - p, 1e-7, 1))
    lo += np.log(rate / (1 - rate)) - np.log(train_rate / (1 - train_rate))
    return 1 / (1 + np.exp(-lo))

R, CAL = {}, {}
rng = np.random.default_rng(612)
spcol = "split_faithful" if args.mode == "faithful" else "split_leakfree"
tr_rates = {k: lab[c][lab[spcol] == "train"].dropna().astype(float).mean()
            for k, c in [("mort", "y_mort"), ("readm", "y_readm")]}
for k in ["mort", "readm"]:
    m = y[k] >= 0; yy, p = y[k][m], pr[k][m]
    R[f"{k}_auroc"] = roc_auc_score(yy, p) * 100; R[f"{k}_aupr"] = average_precision_score(yy, p) * 100
    pi, ni = np.where(yy == 1)[0], np.where(yy == 0)[0]; n = min(len(pi), len(ni))
    sel = np.concatenate([pi[:n], rng.choice(ni, n, replace=False)])
    R[f"{k}_aupr_bal"] = average_precision_score(yy[sel], p[sel]) * 100
    pc = prior_correct(p, tr_rates[k])
    CAL[k] = {"ece_raw": bin_ece(p, yy), "ece_prior_corrected": bin_ece(pc, yy),
              "brier_raw": np.mean((p - yy) ** 2), "brier_corrected": np.mean((pc - yy) ** 2),
              "pos_rate": yy.mean()}
m = y["los"] >= 0; yy, p = y["los"][m], pr["los"][m].astype(np.float64); p /= p.sum(1, keepdims=True)
R["los_acc"] = accuracy_score(yy, p.argmax(1)) * 100
R["los_auroc"] = roc_auc_score(yy, p, multi_class="ovo", average="macro") * 100
R["los_f1"] = f1_score(yy, p.argmax(1), average="weighted") * 100
CAL["los"] = {"ece_raw": ece(p.max(1), (p.argmax(1) == yy).astype(float)),
              "brier_raw": np.mean(((p - np.eye(10)[yy]) ** 2).sum(1))}
yt, pt = DR[md], pr["drug"][md]
au = [roc_auc_score(a, b) for a, b in zip(yt, pt) if 0 < a.sum() < len(a)]
apv = [average_precision_score(a, b) for a, b in zip(yt, pt) if a.sum() > 0]
k_ = yt.sum(1); order = np.argsort(-pt, 1); topk = np.zeros_like(yt)
for i in range(len(yt)): topk[i, order[i, :k_[i]]] = True
R["drug_auroc"] = np.mean(au) * 100; R["drug_aupr"] = np.mean(apv) * 100
R["drug_jacc"] = np.mean((topk & yt).sum(1) / np.maximum((topk | yt).sum(1), 1)) * 100
fl_p, fl_y = pt.ravel(), yt.ravel().astype(int)
CAL["drug"] = {"ece_raw": bin_ece(fl_p, fl_y), "brier_raw": np.mean((fl_p - fl_y) ** 2)}

# ---------------- comparison with the paper (MIMIC-IV columns) ----------------
PAPER = {"MiGHT-EHR (paper)": dict(mort_auroc=78.84, mort_aupr=8.71, readm_auroc=83.73, readm_aupr=85.496,
                                   los_acc=39.16, los_auroc=79.26, los_f1=38.88,
                                   drug_auroc=97.00, drug_jacc=40.81, drug_aupr=68.75),
         "MulT-EHR (paper)":  dict(mort_auroc=78.79, mort_aupr=6.85, readm_auroc=76.89, readm_aupr=77.40,
                                   los_acc=42.20, los_auroc=79.50, los_f1=39.11,
                                   drug_auroc=97.66, drug_jacc=41.46, drug_aupr=72.61)}
cols = ["mort_auroc", "mort_aupr", "readm_auroc", "readm_aupr", "los_acc", "los_auroc", "los_f1",
        "drug_auroc", "drug_jacc", "drug_aupr"]
tab = pd.DataFrame({**PAPER, f"ours ({NAME})": {c: R[c] for c in cols}}).T[cols].round(2)
pd.set_option("display.width", 250)
print("\n=== MIMIC-IV results (%) ==="); print(tab.to_string())
print(f"\nbalanced-test AUPR  mort={R['mort_aupr_bal']:.2f}  readm={R['readm_aupr_bal']:.2f}"
      "  (compare with paper's AUPR if their test set was balanced)")

# ---------------- Delta_p vs MulT-EHR (Eq 15, MIMIC-IV only) ----------------
TASKC = {"Mort.": ["mort_auroc", "mort_aupr"], "Readm.": ["readm_auroc", "readm_aupr"],
         "Drug_rec": ["drug_auroc", "drug_jacc", "drug_aupr"], "LoS": ["los_acc", "los_auroc", "los_f1"]}
base = PAPER["MulT-EHR (paper)"]
def delta(row):
    d = {t: 100 * np.mean([(row[c] - base[c]) / base[c] for c in cs]) for t, cs in TASKC.items()}
    d["Delta_p"] = np.mean(list(d.values())); return d
dt = pd.DataFrame({"MiGHT-EHR (paper)": delta(PAPER["MiGHT-EHR (paper)"]), f"ours ({NAME})": delta(R)}).T.round(2)
print("\n=== Delta_p (%) vs MulT-EHR, MIMIC-IV only ==="); print(dt.to_string())

print("\n=== Calibration ===")
print(pd.DataFrame(CAL).T.round(4).to_string())
print("paper (MIMIC-IV, Table 12): ECE  LoS 0.018 | drug 0.003 | readm 0.241 | mort 0.461")

json.dump({"metrics": R, "calibration": {k: {a: float(b) for a, b in v.items()} for k, v in CAL.items()},
           "delta_p": dt.loc[f"ours ({NAME})"].to_dict()}, open(f"{OUT}/report_{args.split}.json", "w"), indent=1)
print(f"\nsaved {OUT}/report_{args.split}.json")
