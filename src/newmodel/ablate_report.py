"""Ablation report: each run that turns OFF one v2 change, compared with full v2 on the SAME test visits
(the v1 cohort), with paired bootstrap 95% CIs. Negative difference = removing that change hurts = the change helps.
Also: v2 across 3 seeds (612, 613, 614). Works with whatever runs have finished; run it any time."""
import os, json, numpy as np, pandas as pd
from sklearn.metrics import roc_auc_score

BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr")); P2 = f"{BASE}/processed/v2"; R = f"{BASE}/results"
RUNS = [("_nolabs", "Labs (16 tests + missing flags)"), ("_noclin", "All 63 clinical visit features"),
        ("_core", "Bigger cohort (procedure not required)"), ("_cbert", "SapBERT (vs ClinicalBERT)"),
        ("_nonpmiw", "NPMI weights in attention"), ("_nogap", "Day gaps in history attention"),
        ("_noprim", "Primary-diagnosis relation")]
SEEDS = [("", "612"), ("_s613", "613"), ("_s614", "614")]
N_BOOT = 1000
rng = np.random.default_rng(0)

lab = pd.read_parquet(f"{P2}/labels_v2.parquet"); test = lab.split.values == "test"
vocab = json.load(open(f"{P2}/drug_vocab_v2.json")); a2i = {a: i for i, a in enumerate(vocab)}
dl = pd.read_parquet(f"{P2}/drug_labels_v2.parquet"); dl = dl[dl.atc4.isin(a2i)]
ref = np.load(f"{R}/v2/pred_test_core.npz"); base_idx = ref["idx"]

def load(tag):
    f = f"{R}/v2{tag}/pred_test_core.npz"
    if not os.path.exists(f) or not os.path.exists(f"{R}/v2{tag}/DONE"):
        return None
    p = np.load(f); s = pd.Series(np.arange(len(p["idx"])), index=p["idx"]); return p, s

ref_s = pd.Series(np.arange(len(base_idx)), index=base_idx)
def sel(mask):
    idx = np.where(mask & test)[0]; return idx[np.isin(idx, base_idx)]
I = {"mort": sel(lab.core_mr.values), "los": sel(lab.core_los.values)}
idx_d = sel(lab.core_drug.values)
hid = lab.hadm_id.values[idx_d]; rp = pd.Series(np.arange(len(idx_d)), index=hid)
d2 = dl[dl.hadm_id.isin(rp.index)]
Yd = np.zeros((len(idx_d), len(vocab)), bool); Yd[rp[d2.hadm_id].values, d2.atc4.map(a2i).values] = True
okd = Yd.any(1) & ~Yd.all(1); I["drug"] = idx_d[okd]; Yd = Yd[okd]
Y = {"mort": lab.y_mort.values[I["mort"]].astype(int), "readm": lab.y_readm.values[I["mort"]].astype(int),
     "los": lab.y_los.values[I["los"]].astype(int)}

def drug_pv(Pm):
    r = Pm.argsort(1).argsort(1) + 1; npos = Yd.sum(1); nneg = Yd.shape[1] - npos
    au = ((r * Yd).sum(1) - npos * (npos + 1) / 2) / (npos * nneg)
    o = np.argsort(-Pm, 1); ys = np.take_along_axis(Yd, o, 1).astype(float)
    ap = ((ys.cumsum(1) / np.arange(1, Yd.shape[1] + 1)) * ys).sum(1) / ys.sum(1)
    return au, ap

def preds(run):
    p, s = run
    out = {"mort": p["mort"][s[I["mort"]].values], "readm": p["readm"][s[I["mort"]].values]}
    l = p["los"][s[I["los"]].values].astype(float); out["los"] = l / l.sum(1, keepdims=True)
    out["drug_au"], out["drug_ap"] = drug_pv(p["drug"][s[I["drug"]].values].astype(np.float32))
    return out
los_auc = lambda y, pp: roc_auc_score(y, pp, multi_class="ovo", average="macro")
def scores(o):
    r = {"Mortality": roc_auc_score(Y["mort"], o["mort"]), "Readmission": roc_auc_score(Y["readm"], o["readm"]),
         "Length of stay": los_auc(Y["los"], o["los"]), "Drug AUROC": o["drug_au"].mean(), "Drug AUPR": o["drug_ap"].mean()}
    r["Mean AUROC"] = np.mean([r["Mortality"], r["Readmission"], r["Length of stay"], r["Drug AUROC"]])
    return {k: v * 100 for k, v in r.items()}
def ci(a, b):
    """paired bootstrap CI of (a - b) per task, in points"""
    out = {}
    for k, y, f, nb in [("mort", Y["mort"], roc_auc_score, N_BOOT), ("readm", Y["readm"], roc_auc_score, N_BOOT),
                        ("los", Y["los"], los_auc, 200)]:
        d = []
        for _ in range(nb):
            s = rng.integers(0, len(y), len(y))
            try: d.append(f(y[s], a[k][s]) - f(y[s], b[k][s]))
            except ValueError: pass
        out[k] = np.percentile(d, [2.5, 97.5]) * 100
    for k in ["drug_au", "drug_ap"]:
        dd = a[k] - b[k]; out[k] = np.percentile([dd[rng.integers(0, len(dd), len(dd))].mean() for _ in range(N_BOOT)], [2.5, 97.5]) * 100
    return dict(zip(["Mortality", "Readmission", "Length of stay", "Drug AUROC", "Drug AUPR"], out.values()))
def best_epoch(tag):
    try: return json.load(open(f"{R}/v2{tag}/best.json"))["epoch"]
    except Exception: return None

full = preds((ref, ref_s)); S0 = scores(full)
cols = ["Mortality", "Readmission", "Length of stay", "Drug AUROC", "Drug AUPR", "Mean AUROC"]
rows = []
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
print(f"\nTest visits (v1 cohort): mortality/readmission {len(I['mort']):,} | LoS {len(I['los']):,} | drugs {len(I['drug']):,}")
print("Full v2 (seed 612): " + " | ".join(f"{k} {S0[k]:.2f}" for k in cols))

print("\n=== ABLATIONS: v2 with ONE change turned off, minus full v2 (points). Negative = that change HELPS ===")
for tag, name in RUNS:
    run = load(tag)
    if run is None:
        status = "FAILED" if os.path.exists(f"{R}/v2{tag}/FAILED") else "not finished"
        print(f"  {name:42s} {status}"); continue
    o = preds(run); S = scores(o); C = ci(o, full)
    row = {"turned off": name, "tag": tag, "best epoch": best_epoch(tag)}
    for k in cols: row[k] = round(S[k] - S0[k], 2)
    for k in cols[:-1]:
        lo, hi = C[k]; row[k + " CI"] = f"[{lo:+.2f}, {hi:+.2f}]"
        row[k + " sig"] = "helps" if hi < 0 else ("hurts" if lo > 0 else "-")
    rows.append(row)
if rows:
    df = pd.DataFrame(rows).sort_values("Mean AUROC")
    print(df[["turned off"] + cols + ["best epoch"]].to_string(index=False))
    print("\nSignificance per task (helps = removing it is significantly worse; hurts = removing it is significantly better; - = tied):")
    print(df[["turned off"] + [c + " sig" for c in cols[:-1]]].rename(columns=lambda c: c.replace(" sig", "")).to_string(index=False))
    print("\n95% CIs of the difference:")
    print(df[["turned off"] + [c + " CI" for c in cols[:-1]]].rename(columns=lambda c: c.replace(" CI", "")).to_string(index=False))
    df.to_csv(f"{R}/ablation_summary.csv", index=False)

print("\n=== SEEDS: full v2 trained 3 times (different random initialisation, same data split) ===")
srows = []
for tag, seed in SEEDS:
    run = (ref, ref_s) if tag == "" else load(tag)
    if run is None: print(f"  seed {seed}: not finished"); continue
    srows.append({"seed": seed, **{k: round(v, 2) for k, v in scores(preds(run)).items()}, "best epoch": best_epoch(tag)})
if srows:
    sd = pd.DataFrame(srows); print(sd.to_string(index=False))
    if len(sd) > 1:
        m, s = sd[cols].mean(), sd[cols].std(ddof=1)
        print("mean +/- std: " + " | ".join(f"{k} {m[k]:.2f} +/- {s[k]:.2f}" for k in cols))
        print(f"v1 leak-free mean AUROC 78.39 (seed 612) -> v2 {m['Mean AUROC']:.2f} +/- {s['Mean AUROC']:.2f} over {len(sd)} seeds")
    sd.to_csv(f"{R}/ablation_seeds.csv", index=False)
print(f"\nsaved {R}/ablation_summary.csv and {R}/ablation_seeds.csv")
