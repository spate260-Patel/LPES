"""
Step 2 - task labels + splits
Outputs (processed/):
  labels.parquet   per visit: labels (faithful + clinical), task masks, splits
  rx_atc.parquet   (hadm_id, ndc, atc) full ATC codes, for drug-label vocab choice
"""
import os, json, numpy as np, pandas as pd
from pyhealth.medcode import CrossMap

P = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr") + "/processed")
SEED = 612
v = pd.read_parquet(f"{P}/visits.parquet")
N = len(v)
lab = v[["hadm_id", "subject_id", "visit_idx", "eligible"]].copy()

# ---------------- Length of stay (PyHealth categorize_los) ----------------
d = (v.dischtime - v.admittime).dt.days
los = np.select([d < 1, d <= 7, d <= 14], [0, d, 8], default=9)
lab["y_los"] = pd.Series(los, index=v.index).where(v.eligible).astype("Int64")

# ---------------- Mortality & readmission (faithful / PyHealth) ----------------
mr = v.eligible & v.next_hadm_id.notna()
lab["m_mortreadm"] = mr
lab["y_mort"] = v.next_expire.where(mr).astype("Int64")
gap_admit_days = (v.next_admittime - v.admittime).dt.days
lab["y_readm"] = (gap_admit_days < 15).astype(int).where(mr).astype("Int64")

# ---------------- Clinical versions (for our improved model) ----------------
lab["y_mort_inhosp"] = v.hospital_expire_flag.where(v.eligible).astype("Int64")
alive = v.eligible & (v.hospital_expire_flag == 0)
gap_disch = (v.next_admittime - v.dischtime).dt.total_seconds() / 86400
readm30 = ((gap_disch >= 0) & (gap_disch <= 30)).fillna(False).astype(int)
lab["y_readm30"] = readm30.where(alive).astype("Int64")

# ---------------- Drug recommendation mask ----------------
ec = v[v.eligible].groupby("subject_id").size()
lab["m_drugrec"] = v.eligible & v.subject_id.map(ec).fillna(0).ge(2)

# ---------------- Splits ----------------
rng = np.random.default_rng(SEED)
perm = rng.permutation(N)
split_f = np.full(N, "train", dtype=object)
split_f[perm[: int(round(0.1 * N))]] = "test"
lab["split_faithful"] = split_f

pats = v.subject_id.unique()
pp = np.random.default_rng(SEED).permutation(pats)
n = len(pp)
te, va = pp[: int(0.1 * n)], pp[int(0.1 * n): int(0.2 * n)]
lab["split_leakfree"] = np.select([v.subject_id.isin(te), v.subject_id.isin(va)],
                                  ["test", "val"], default="train")

# ---------------- Report ----------------
def rep(name, ycol, mask, split):
    sub = lab[mask]
    out = []
    for s in ["train", "val", "test"]:
        x = sub[sub[split] == s]
        if len(x) == 0:
            continue
        r = f"{s}={len(x):,}"
        if ycol in ("y_mort", "y_readm", "y_mort_inhosp", "y_readm30"):
            r += f" (pos {x[ycol].mean()*100:.2f}%)"
        out.append(r)
    print(f"  {name:22s} total={mask.sum():>8,} | " + " | ".join(out))

for split in ["split_faithful", "split_leakfree"]:
    print(f"\n=== {split} ===")
    rep("mortality", "y_mort", lab.m_mortreadm, split)
    rep("readmission", "y_readm", lab.m_mortreadm, split)
    rep("length_of_stay", "y_los", lab.eligible, split)
    rep("drug_rec", None, lab.m_drugrec, split)
    rep("mort_inhosp (clin)", "y_mort_inhosp", lab.eligible, split)
    rep("readm30 (clin)", "y_readm30", lab.y_readm30.notna(), split)

print("\nLoS bucket distribution (eligible):")
print(lab.y_los.value_counts().sort_index().to_string())

# leakage size of faithful split
tr_p = set(lab.loc[lab.split_faithful == "train", "subject_id"])
te_v = lab[lab.split_faithful == "test"]
print(f"\nFaithful split: {te_v.subject_id.isin(tr_p).mean()*100:.1f}% of test visits "
      f"belong to a patient who also has train visits (leak #5)")

# ---------------- Drug label vocabulary: find the paper's 556 ----------------
print("\n=== Drug-label vocabulary candidates (drug-rec visits) ===")
rx = pd.read_parquet(f"{P}/rx_ndc.parquet")
rx = rx[rx.hadm_id.isin(set(lab.loc[lab.m_drugrec, "hadm_id"]))]
print("NDC incl '0':", rx.ndc.nunique(), "| NDC excl '0':", rx[rx.ndc != "0"].ndc.nunique())

cm = CrossMap.load("NDC", "ATC")
amap = {}
for c in rx.ndc.unique():
    try:
        amap[c] = cm.map(c)
    except Exception:
        amap[c] = []
print("NDC codes mapped to ATC:", sum(len(a) > 0 for a in amap.values()), "/", len(amap))
pairs = [(c, a) for c, al in amap.items() for a in al]
atc = pd.DataFrame(pairs, columns=["ndc", "atc"])
rx_atc = rx.merge(atc, on="ndc", how="inner")
for lvl, k in [("ATC L1", 1), ("ATC L2", 3), ("ATC L3", 4), ("ATC L4", 5), ("ATC L5", 7)]:
    print(f"  {lvl}: {rx_atc.atc.str[:k].nunique():>5} labels")
vc = rx[rx.ndc != "0"].groupby("ndc").hadm_id.nunique()
for k in [10, 50, 100, 200, 500, 1000]:
    print(f"  NDC with >= {k:>4} visits: {(vc >= k).sum():>5}")
rx_atc.to_parquet(f"{P}/rx_atc.parquet", index=False)

lab.to_parquet(f"{P}/labels.parquet", index=False)
print("\nsaved labels.parquet, rx_atc.parquet")
