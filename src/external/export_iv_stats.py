"""Export what is needed to feed NEW hospitals' visits into the MIMIC-IV-trained v2 model (CPU, ~25-35 min).
   python export_iv_stats.py            (needs ~24 GB RAM; reads MIMIC-IV labevents once)
1) Lab normalisation of visit_feats_v2 (clip p1/p99, mean, sd on leak-free TRAIN visits). prep_v2.py did not save
   these; we recompute them exactly as prep_v2.py does and CHECK them by rebuilding the stored columns.
2) TransE fold-in for the leak-free visit embedding (first 128 visit inputs of v2). For TransE, visit + r ~= concept,
   so r_rel = mean(concept - visit) over all edges and a new visit = normalize(mean(concept - r_rel)) over its own
   diagnosis/procedure edges. Checked on MIMIC-IV visits: cosine between folded-in and trained vectors.
Writes processed/v2/feat_stats_v2.json and processed/v2/transe_foldin_leakfree.pt (no patient-level data)."""
import os, time, json, numpy as np, pandas as pd, torch, dgl, scipy.sparse as sp
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr"))
H, P = f"{BASE}/dataset/mimic-iv-3.1/hosp", f"{BASE}/processed"; P2 = f"{P}/v2"
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
LABS = {50912: "creatinine", 50983: "sodium", 50971: "potassium", 50902: "chloride", 50882: "bicarbonate",
        51006: "bun", 50931: "glucose", 51222: "hemoglobin", 51301: "wbc", 51265: "platelets",
        50885: "bilirubin", 50862: "albumin", 50813: "lactate", 51237: "inr", 50960: "magnesium", 50893: "calcium"}

v = pd.read_parquet(f"{P}/visits.parquet", columns=["hadm_id"])
lab1 = pd.read_parquet(f"{P}/labels.parquet", columns=["hadm_id", "split_leakfree"])
assert (v.hadm_id.values == lab1.hadm_id.values).all()
V = len(v); is_tr = lab1.split_leakfree.values == "train"
vf = torch.load(f"{P2}/visit_feats_v2.pt", weights_only=False); X = vf["x"].numpy(); names = list(vf["names"])
col = {n: i for i, n in enumerate(names)}
ST = {"feature_names": names, "labs": {}}

# ---------------- 2) TransE fold-in (fast, do it first) ----------------
log("TransE fold-in check")
tre = torch.load(f"{P}/feats_leakfree.pt", weights_only=False)["visit"].float()
cf = torch.load(f"{P}/concept_feats.pt", weights_only=False)
g = dgl.load_graphs(f"{P}/graph_leakfree.bin")[0][0]
REL = {}; num = torch.zeros(V, tre.shape[1]); deg = torch.zeros(V)
for et, ct in [("diagnosed", "diagnosis"), ("treated", "procedure")]:
    u, w = g.edges(etype=et); C = cf[ct].float()
    r = (C[w] - tre[u]).mean(0); REL[et] = r
    num.index_add_(0, u, C[w] - r); deg.index_add_(0, u, torch.ones(len(u)))
    log(f"   {et}: {len(u):,} edges | |r| = {r.norm():.3f} | mean |visit + r - concept| = {(tre[u] + r - C[w]).norm(dim=1).mean():.3f}")
fold = torch.nn.functional.normalize(num / deg.clamp(min=1).unsqueeze(1), dim=1); fold[deg == 0] = 0
has = (deg > 0) & (tre.norm(dim=1) > 0)
cos = torch.nn.functional.cosine_similarity(fold[has], tre[has], dim=1)
q = np.percentile(cos.numpy(), [5, 25, 50, 75, 95]).round(3).tolist()
log(f"   visits with dx/px {int(has.sum()):,} | cosine(fold-in, trained): mean {cos.mean():.3f} | 5/25/50/75/95% {q}"
    f" | > 0.9: {100 * (cos > 0.9).float().mean():.1f}%")
rnd = torch.nn.functional.cosine_similarity(fold[has][torch.randperm(int(has.sum()))[:200000]], tre[has][:200000], dim=1)
log(f"   reference: cosine with a RANDOM other visit's vector {rnd.mean():.3f}  (fold-in must be far above this)")
torch.save({"rel": REL, "concept_feats": "processed/concept_feats.pt", "cos_mean": float(cos.mean())}, f"{P2}/transe_foldin_leakfree.pt")
del g, num

# ---------------- 1) lab normalisation, exactly as prep_v2.py ----------------
log("labs: last value per visit for 16 tests + abnormal fraction (reads labevents in chunks)")
parts, ab = [], []
for i, ch in enumerate(pd.read_csv(f"{H}/labevents.csv.gz", chunksize=10_000_000,
                                   usecols=["hadm_id", "itemid", "charttime", "valuenum", "flag"])):
    ch = ch[ch.hadm_id.notna()]; hid = ch.hadm_id.astype("int64").values
    ab.append(pd.DataFrame({"hadm_id": hid, "n": 1, "nab": (ch.flag == "abnormal").values.astype(int)}).groupby("hadm_id").sum())
    c = ch[ch.itemid.isin(list(LABS)) & ch.valuenum.notna()]
    parts.append(pd.DataFrame({"hadm_id": c.hadm_id.astype("int64").values, "itemid": c.itemid.values,
                               "charttime": c.charttime.values, "valuenum": c.valuenum.values}))
    if i % 5 == 0: log(f"   chunk {i + 1}")
ab = pd.concat(ab).groupby(level=0).sum().reindex(v.hadm_id.values)
last = (pd.concat(parts).sort_values("charttime").groupby(["hadm_id", "itemid"]).valuenum.last().unstack().reindex(v.hadm_id.values))
rows = []
for it, nm in LABS.items():
    c = last[it].values.astype(float) if it in last.columns else np.full(V, np.nan)
    miss = np.isnan(c); ok = is_tr & ~miss
    if f"lab_{nm}" not in col: rows.append((nm, "not in model")); continue
    lo, hi = np.percentile(c[ok], [1, 99]); x = np.clip(c, lo, hi); mu, sd = x[ok].mean(), x[ok].std() + 1e-6
    rebuilt = np.where(miss, 0.0, (x - mu) / sd); stored = X[:, col[f"lab_{nm}"]]
    same = np.abs(rebuilt - stored) < 1e-3; miss_same = (miss == X[:, col[f"lab_{nm}_missing"]].astype(bool)).mean()
    ST["labs"][nm] = {"itemid": it, "lo": float(lo), "hi": float(hi), "mu": float(mu), "sd": float(sd)}
    rows.append((nm, f"lo {lo:.2f} hi {hi:.2f} mu {mu:.2f} sd {sd:.2f}", f"{100 * same.mean():.2f}%", f"{100 * miss_same:.2f}%"))
af = (ab.nab / ab.n).fillna(0).values
ST["lab_abnormal_fraction_train_mean"] = float(af[is_tr & ab.n.notna().values].mean())
ST["lab_abnormal_fraction_match"] = float((np.abs(af - X[:, col["lab_abnormal_fraction"]]) < 1e-4).mean())
print(pd.DataFrame(rows, columns=["lab", "train stats", "values rebuilt = stored", "missing flag = stored"]).to_string(index=False))
log(f"   abnormal fraction rebuilt = stored: {100 * ST['lab_abnormal_fraction_match']:.2f}% | train mean {ST['lab_abnormal_fraction_train_mean']:.3f}")
ST["train_means"] = {n: float(X[is_tr, i].mean()) for n, i in col.items()}
json.dump(ST, open(f"{P2}/feat_stats_v2.json", "w"), indent=1)
log("saved", f"{P2}/feat_stats_v2.json", "and", f"{P2}/transe_foldin_leakfree.pt")
