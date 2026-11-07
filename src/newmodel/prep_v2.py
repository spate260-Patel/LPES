"""MiGHT-EHR v2 - data preparation (CPU, run once). Writes processed/v2/.
Fixes vs leak-free v1: drug nodes merged by name (no NDC duplicates, no NDC 0, no flushes);
'Residual codes' diagnosis hub removed; primary diagnosis relation; procedure no longer required
(v1 cohort kept as 'core' for fair comparison); cleaned NDC->ATC drug labels; visit features
(demographics, admission info, code counts, history gaps, 16 labs); no patient node;
NPMI on train visits only, kept as an edge weight."""
import os, time, json, argparse
import numpy as np, pandas as pd, scipy.sparse as sp, torch, dgl
from pyhealth.medcode import CrossMap

ap = argparse.ArgumentParser()
ap.add_argument("--no_labs", action="store_true", help="skip lab features (saves ~20-30 min)")
ap.add_argument("--min_drug_visits", type=int, default=5)
args = ap.parse_args()

BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr"))
H, P = f"{BASE}/dataset/mimic-iv-3.1/hosp", f"{BASE}/processed"
P2 = f"{P}/v2"; os.makedirs(P2, exist_ok=True)
TAU, KAPPA = 0.10, 5
S = {}
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)

v = pd.read_parquet(f"{P}/visits.parquet")
lab1 = pd.read_parquet(f"{P}/labels.parquet")
assert (v.hadm_id.values == lab1.hadm_id.values).all()
V = len(v); vid = pd.Series(np.arange(V), index=v.hadm_id.values)
split = lab1.split_leakfree.values; is_tr = split == "train"
log(f"visits {V:,} | train visits {is_tr.sum():,}")

# ---------------- 1. diagnoses ----------------
log("1/7 diagnoses -> CCS, keeping priority (seq_num)")
dxr = pd.read_csv(f"{H}/diagnoses_icd.csv.gz", usecols=["hadm_id", "seq_num", "icd_code", "icd_version"],
                  dtype={"icd_code": str})
dxr["icd_code"] = dxr.icd_code.str.strip()
cm = {9: CrossMap.load("ICD9CM", "CCSCM"), 10: CrossMap.load("ICD10CM", "CCSCM")}
def to_ccs(ver, code):
    try:
        r = cm[int(ver)].map(code); return r[0] if r else None
    except Exception:
        return None
u = dxr[["icd_version", "icd_code"]].drop_duplicates()
u["ccs"] = [to_ccs(a, b) for a, b in zip(u.icd_version, u.icd_code)]
dxr = dxr.merge(u, on=["icd_version", "icd_code"]).dropna(subset=["ccs"])
voc_dx = pd.read_csv(f"{P}/vocab_dx.csv", dtype=str)
resid = set(voc_dx.dx_ccs[voc_dx.text.str.contains("Residual codes", na=False)])
dxr = dxr[~dxr.ccs.isin(resid)]
dx_pairs = dxr[["hadm_id", "ccs"]].drop_duplicates()
prim = dxr[dxr.seq_num == 1][["hadm_id", "ccs"]].drop_duplicates()
S["removed_dx_hub"] = sorted(resid)
log(f"   removed hub {sorted(resid)} | dx pairs {len(dx_pairs):,} | primary-dx pairs {len(prim):,}")
px_pairs = pd.read_parquet(f"{P}/px_ccs.parquet").rename(columns={"px_ccs": "ccs"})
voc_px = pd.read_csv(f"{P}/vocab_px.csv", dtype=str)

# ---------------- 2. drugs merged by name ----------------
log("2/7 drugs merged by name (no NDC duplicates, no NDC 0, no flushes)")
rx = pd.read_csv(f"{H}/prescriptions.csv.gz", usecols=["hadm_id", "drug", "ndc"], dtype={"ndc": str, "drug": str})
rx = rx[rx.ndc.notna() & rx.drug.notna()].copy()
rx["ndc"] = rx.ndc.str.strip()
rx = rx[rx.ndc != "0"]
uniq = pd.Series(rx.drug.unique())
norm = (uniq.str.lower().str.replace("*nf*", "", regex=False)
            .str.replace(r"[^a-z0-9]+", " ", regex=True).str.strip())
rx["name"] = rx.drug.map(dict(zip(uniq, norm)))
rx = rx[(rx.name != "") & ~rx.name.str.contains(r"\bflush\b", regex=True)]
pairs = rx[["hadm_id", "name"]].drop_duplicates()
cnt = pairs.groupby("name").size()
keep = set(cnt[cnt >= args.min_drug_visits].index)
rx_pairs = pairs[pairs.name.isin(keep)]
disp = (rx[rx.name.isin(keep)].groupby(["name", "drug"]).size().reset_index(name="n")
          .sort_values("n", ascending=False).drop_duplicates("name"))
voc_rx = pd.DataFrame({"name": sorted(keep)})
voc_rx["text"] = voc_rx.name.map(dict(zip(disp.name, disp.drug))).str.replace("*NF*", "", regex=False).str.strip()
voc_rx.to_csv(f"{P2}/vocab_drug_v2.csv", index=False)
S.update(drug_names_total=int(len(cnt)), drug_nodes=int(len(voc_rx)), drug_pairs=int(len(rx_pairs)))
log(f"   {len(cnt):,} drug names -> {len(voc_rx):,} drug nodes (>= {args.min_drug_visits} visits) | pairs {len(rx_pairs):,}")

# ---------------- 3. cleaned drug labels ----------------
log("3/7 cleaned drug labels (NDC -> ATC-4)")
cx = CrossMap.load("NDC", "ATC")
nd = rx[["hadm_id", "ndc"]].drop_duplicates()
amap = {}
for c in nd.ndc.unique():
    try: amap[c] = cx.map(c)
    except Exception: amap[c] = []
atc = pd.DataFrame([(c, a[:5]) for c, al in amap.items() for a in al], columns=["ndc", "atc4"]).drop_duplicates()
per = atc.groupby("ndc").atc4.nunique()
BAD = ["G01AF", "V04CC", "C05BB"]
atc = atc[atc.ndc.isin(per[per <= 4].index) & ~atc.atc4.isin(BAD)]
dl_all = nd.merge(atc, on="ndc")[["hadm_id", "atc4"]].drop_duplicates()
log(f"   drug codes with ATC {len(per):,} | kept {atc.ndc.nunique():,} | label pairs {len(dl_all):,}")

# ---------------- 4. labels ----------------
log("4/7 labels (paper definitions; larger cohort; v1 cohort flagged as 'core')")
has_dx = v.hadm_id.isin(set(dx_pairs.hadm_id)).values
has_rx = v.hadm_id.isin(set(rx_pairs.hadm_id)).values
core = lab1.eligible.values.astype(bool)
elig = (has_dx & has_rx) | core
L = pd.DataFrame({"hadm_id": v.hadm_id.values, "subject_id": v.subject_id.values, "split": split,
                  "elig2": elig, "core": core})
d = (v.dischtime - v.admittime).dt.days.values
L["y_los"] = pd.Series(np.select([d < 1, d <= 7, d <= 14], [0, d, 8], default=9)).where(pd.Series(elig)).astype("Int64")
nxt = v.next_hadm_id.notna().values
L["m_mr"] = elig & nxt
L["y_mort"] = v.next_expire.where(pd.Series(L.m_mr.values)).astype("Int64")
gap = (v.next_admittime - v.admittime).dt.days
L["y_readm"] = (gap < 15).astype(int).where(pd.Series(L.m_mr.values)).astype("Int64")
dl_all = dl_all[dl_all.hadm_id.isin(set(L.hadm_id[elig]))]
has_dl = L.hadm_id.isin(set(dl_all.hadm_id)).values
ec = L[elig].groupby("subject_id").size()
L["m_drug"] = elig & L.subject_id.map(ec).fillna(0).ge(2).values & has_dl
L["core_mr"] = lab1.m_mortreadm.values.astype(bool)
L["core_los"] = lab1.y_los.notna().values
L["core_drug"] = lab1.m_drugrec.values.astype(bool) & has_dl
dl = dl_all[dl_all.hadm_id.isin(set(L.hadm_id[L.m_drug | L.core_drug]))]
vocab = sorted(dl.atc4.unique())
L.to_parquet(f"{P2}/labels_v2.parquet", index=False)
dl.to_parquet(f"{P2}/drug_labels_v2.parquet", index=False)
json.dump(vocab, open(f"{P2}/drug_vocab_v2.json", "w"))
for t, a, b in [("mortality/readmission", lab1.m_mortreadm.sum(), L.m_mr.sum()),
                ("length of stay", lab1.y_los.notna().sum(), L.y_los.notna().sum()),
                ("drug recommendation", lab1.m_drugrec.sum(), L.m_drug.sum())]:
    log(f"   {t:22s} v1 {int(a):>8,} -> v2 {int(b):>8,}")
log(f"   drug label classes: {len(vocab)}")
S.update(drug_label_classes=len(vocab), visits_m_mr=int(L.m_mr.sum()), visits_los=int(L.y_los.notna().sum()),
         visits_drug=int(L.m_drug.sum()))

# ---------------- 5. visit features ----------------
log("5/7 visit features")
adm = pd.read_csv(f"{H}/admissions.csv.gz", usecols=["hadm_id", "admission_location"])
aloc = v[["hadm_id"]].merge(adm, on="hadm_id", how="left").admission_location.fillna("NA")
Fs, names = [], []
def add(x, nm):
    Fs.append(np.asarray(x, dtype=np.float32).reshape(V, -1)); names.extend(nm if isinstance(nm, list) else [nm])
def onehot(s, prefix, top):
    cats = list(s.value_counts().index[:top])
    add(np.stack([(s == c).values for c in cats], 1), [f"{prefix}={c}" for c in cats])
age = (v.anchor_age + (v.admittime.dt.year - v.anchor_year)).clip(18, 91).values
add(age / 100, "age"); add((v.gender == "M").values, "male")
onehot(v.admission_type.fillna("NA"), "adm_type", 9); onehot(aloc, "adm_loc", 10)
cdx = dx_pairs.groupby("hadm_id").size().reindex(v.hadm_id).fillna(0).values
cpx = px_pairs.groupby("hadm_id").size().reindex(v.hadm_id).fillna(0).values
add(np.log1p(cdx), "log_n_dx"); add(np.log1p(cpx), "log_n_px"); add(cpx > 0, "has_px")
grp = v.groupby("subject_id")
prev_gap = (v.admittime - grp.admittime.shift(1)).dt.total_seconds() / 86400
add(np.log1p(prev_gap.fillna(0).clip(lower=0).values), "log_days_since_prev"); add(prev_gap.isna().values, "first_visit")
add(np.log1p(v.visit_idx.values), "log_n_prev_visits")
tdays = (v.admittime - v.admittime.min()).dt.total_seconds().values / 86400
key = pd.factorize(v.subject_id)[0].astype(np.float64) * 1e6 + tdays          # v is sorted by patient, time
lo = np.searchsorted(key, key - 365.0, side="left")
add(np.log1p(np.arange(V) - lo), "log_visits_prev_365d")
add(np.log1p(grp.los_days.shift(1).fillna(0).clip(lower=0).values), "log_prev_los")

# ---------------- 6. labs ----------------
LABS = {50912: "creatinine", 50983: "sodium", 50971: "potassium", 50902: "chloride", 50882: "bicarbonate",
        51006: "bun", 50931: "glucose", 51222: "hemoglobin", 51301: "wbc", 51265: "platelets",
        50885: "bilirubin", 50862: "albumin", 50813: "lactate", 51237: "inr", 50960: "magnesium", 50893: "calcium"}
if not args.no_labs:
    log("6/7 labs: last value per visit for 16 common tests (reads labevents in chunks)")
    dli = pd.read_csv(f"{H}/d_labitems.csv.gz").set_index("itemid").label
    parts, ab = [], []
    for i, ch in enumerate(pd.read_csv(f"{H}/labevents.csv.gz", chunksize=10_000_000,
                                       usecols=["hadm_id", "itemid", "charttime", "valuenum", "flag"])):
        ch = ch[ch.hadm_id.notna()]
        hid = ch.hadm_id.astype("int64").values
        ab.append(pd.DataFrame({"hadm_id": hid, "n": 1, "nab": (ch.flag == "abnormal").values.astype(int)})
                    .groupby("hadm_id").sum())
        c = ch[ch.itemid.isin(list(LABS)) & ch.valuenum.notna()]
        parts.append(pd.DataFrame({"hadm_id": c.hadm_id.astype("int64").values, "itemid": c.itemid.values,
                                   "charttime": c.charttime.values, "valuenum": c.valuenum.values}))
        log(f"   chunk {i + 1}: kept {len(c):,} lab values")
    ab = pd.concat(ab).groupby(level=0).sum().reindex(v.hadm_id.values)
    last = (pd.concat(parts).sort_values("charttime").groupby(["hadm_id", "itemid"]).valuenum.last()
              .unstack().reindex(v.hadm_id.values))
    for it, nm in LABS.items():
        col = last[it].values.astype(float) if it in last.columns else np.full(V, np.nan)
        miss = np.isnan(col); ok = is_tr & ~miss
        if ok.sum() < 100:
            log(f"   skip {nm}: too few values"); continue
        lo_, hi_ = np.percentile(col[ok], [1, 99]); x = np.clip(col, lo_, hi_)
        mu, sd = x[ok].mean(), x[ok].std() + 1e-6
        add(np.where(miss, 0.0, (x - mu) / sd), f"lab_{nm}"); add(miss, f"lab_{nm}_missing")
        log(f"   {it} {nm:11s} = '{dli.get(it, '?')}' | present in {(~miss).mean() * 100:5.1f}% of visits")
    add((ab.nab / ab.n).fillna(0).values, "lab_abnormal_fraction"); add(ab.n.isna().values, "no_labs")
else:
    log("6/7 labs skipped (--no_labs)")
X = np.concatenate(Fs, 1).astype(np.float32)
torch.save({"x": torch.from_numpy(X), "names": names}, f"{P2}/visit_feats_v2.pt")
S["visit_feature_columns"] = names
log(f"   visit features: {X.shape[1]} columns")

# ---------------- 7. graph ----------------
log("7/7 graph v2 (no patient node; NPMI on train visits; NPMI kept as weight)")
did = pd.Series(np.arange(len(voc_dx)), index=voc_dx.dx_ccs.values)
pid_ = pd.Series(np.arange(len(voc_px)), index=voc_px.px_ccs.values)
rid = pd.Series(np.arange(len(voc_rx)), index=voc_rx.name.values)
dv, dc = vid[dx_pairs.hadm_id].values, did[dx_pairs.ccs].values
pv, pc = vid[px_pairs.hadm_id].values, pid_[px_pairs.ccs].values
rv, rc = vid[rx_pairs.hadm_id].values, rid[rx_pairs.name].values
mv, mc = vid[prim.hadm_id].values, did[prim.ccs].values
nx_src = np.arange(V)[nxt]; nx_dst = vid[v.next_hadm_id[nxt].astype("int64")].values
def incid(r, c, n): return sp.csr_matrix((np.ones(len(r), np.float32), (r, c)), shape=(V, n))
N = int(is_tr.sum())
M = {"d": incid(dv, dc, len(did))[is_tr], "p": incid(pv, pc, len(pid_))[is_tr], "r": incid(rv, rc, len(rid))[is_tr]}
def npmi_edges(A, B, same):
    C = (A.T @ B).tocoo(); ca = np.asarray(A.sum(0)).ravel(); cb = np.asarray(B.sum(0)).ravel()
    r, c, n = C.row, C.col, C.data
    if same:
        k = r < c; r, c, n = r[k], c[k], n[k]
    pab, pa, pb = n / N, ca[r] / N, cb[c] / N
    with np.errstate(divide="ignore", invalid="ignore"):
        s = np.log(pab / (pa * pb)) / (-np.log(pab))
    s = np.where(pab >= 1.0, 1.0, s); keep_ = (s >= TAU) & (n >= KAPPA)
    return r[keep_], c[keep_], s[keep_].astype(np.float32)
co = {k: npmi_edges(M[a], M[b], same) for k, a, b, same in
      [("dd", "d", "d", True), ("pp", "p", "p", True), ("rr", "r", "r", True),
       ("dp", "d", "p", False), ("dr", "d", "r", False), ("pr", "p", "r", False)]}
T = lambda x: torch.as_tensor(np.asarray(x), dtype=torch.int64)
def tr_only(a, b):
    m = is_tr[a]; return T(a[m]), T(b[m])
sym = lambda r, c: (T(np.concatenate([r, c])), T(np.concatenate([c, r])))
data = {
    ("visit", "diagnosed", "diagnosis"): tr_only(dv, dc),
    ("diagnosis", "diagnosed_in", "visit"): (T(dc), T(dv)),
    ("diagnosis", "primary_in", "visit"): (T(mc), T(mv)),
    ("visit", "treated", "procedure"): tr_only(pv, pc),
    ("procedure", "treated_in", "visit"): (T(pc), T(pv)),
    ("visit", "prescribed", "drug"): tr_only(rv, rc),
    ("drug", "prescribed_in", "visit"): (T(rc), T(rv)),
    ("visit", "next_visit", "visit"): (T(nx_src), T(nx_dst)),
    ("diagnosis", "co_diag", "diagnosis"): sym(co["dd"][0], co["dd"][1]),
    ("procedure", "co_proc", "procedure"): sym(co["pp"][0], co["pp"][1]),
    ("drug", "co_drug", "drug"): sym(co["rr"][0], co["rr"][1]),
    ("diagnosis", "co_diag_proc", "procedure"): (T(co["dp"][0]), T(co["dp"][1])),
    ("procedure", "co_proc_diag", "diagnosis"): (T(co["dp"][1]), T(co["dp"][0])),
    ("diagnosis", "co_diag_drug", "drug"): (T(co["dr"][0]), T(co["dr"][1])),
    ("drug", "co_drug_diag", "diagnosis"): (T(co["dr"][1]), T(co["dr"][0])),
    ("procedure", "co_proc_drug", "drug"): (T(co["pr"][0]), T(co["pr"][1])),
    ("drug", "co_drug_proc", "procedure"): (T(co["pr"][1]), T(co["pr"][0])),
}
g = dgl.heterograph(data, num_nodes_dict={"visit": V, "diagnosis": len(did), "procedure": len(pid_), "drug": len(rid)})
for et, k, both in [("co_diag", "dd", True), ("co_proc", "pp", True), ("co_drug", "rr", True),
                    ("co_diag_proc", "dp", False), ("co_proc_diag", "dp", False), ("co_diag_drug", "dr", False),
                    ("co_drug_diag", "dr", False), ("co_proc_drug", "pr", False), ("co_drug_proc", "pr", False)]:
    s = co[k][2]; g.edges[et].data["w"] = torch.as_tensor(np.concatenate([s, s]) if both else s)
g.nodes["visit"].data["t_rel_days"] = torch.tensor(v.t_rel_days.values, dtype=torch.float32)
g.nodes["visit"].data["visit_idx"] = torch.tensor(v.visit_idx.values, dtype=torch.int64)
dgl.save_graphs(f"{P2}/graph_v2.bin", [g])
print(pd.DataFrame([(s, e, d, g.num_edges((s, e, d))) for s, e, d in g.canonical_etypes],
                   columns=["source", "relation", "target", "edges"]).to_string(index=False))
S["nodes"] = {t: g.num_nodes(t) for t in g.ntypes}; S["relations"] = len(g.etypes)
json.dump(S, open(f"{P2}/prep_summary.json", "w"), indent=1, default=str)
log("DONE ->", P2)
