"""Combined heterogeneous temporal EHR graph over MIMIC-IV, MIMIC-III, INSPIRE and HiRID (CPU, ~20-40 min, ~64 GB).

Starts from the per-dataset tables already produced by the v2 pipeline (all in MIMIC-IV vocabularies and units):
  MIMIC-IV   processed/visits.parquet, processed/v2/{labels_v2, visit_feats_v2, graph_v2, drug_labels_v2}
  MIMIC-III  external/mimic3/*       INSPIRE  external/inspire/*  (+ raw medications for drugs v2 did not know)
  HiRID      <HIRID_ROOT>/processed/v2_external/* (labs in MIMIC units) + processed/combined/hirid/* (hirid_extract.py)

Node types (all concepts are SHARED across datasets):
  visit         one hospital admission (MIMIC-IV/III, INSPIRE) or one ICU stay (HiRID)
  diagnosis     CCS diagnosis category (ICD-9/ICD-10 -> CCS)                         280
  procedure     CCS procedure category                                               231
  drug          normalised generic drug name (v2 nodes + new INSPIRE/HiRID generics)
  dx_group      CCS diagnosis chapter (organ system, 17). HiRID APACHE II/IV groups land here.
  px_group      CCS procedure chapter (16). HiRID surgical APACHE groups land here.
  lab           abnormal lab state, 16 tests x {low, high}, fixed adult reference ranges
  drug_class    ATC level 3 class of a drug node
Relations: visit<->concept membership (visit->concept only from TRAIN visits), primary diagnosis, next_visit,
ontology (diagnosis->dx_group, procedure->px_group, drug->drug_class, both directions) and NPMI co-occurrence
among diagnosis/procedure/drug/lab computed on TRAIN visits only (NPMI kept as edge weight 'w').
Leak rules from v2 are unchanged: patient-level splits (MIMIC-IV keeps its exact v2 split), no patient node,
time = days since the patient's first visit, the target visit's own drug edges are hidden by the sampler.
Labels are the v2/paper labels: next-admission death, readmission < 15 days, 10 LoS classes, ATC-4 drugs.
HiRID has no person linkage: it only has the LoS label (ICU stay, see --hirid_los) and no history.
Output: processed/combined/ (patient-level, git-ignored)."""
import os, sys, time, json, argparse
import numpy as np, pandas as pd, scipy.sparse as sp, torch, dgl
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from drug_names import norm, hirid_generic, Matcher

ap = argparse.ArgumentParser()
ap.add_argument("--datasets", default="mimic4,mimic3,inspire,hirid")
ap.add_argument("--min_drug_visits", type=int, default=5)
ap.add_argument("--min_label_visits", type=int, default=10, help="ATC-4 drug label kept if in >= this many train visits")
ap.add_argument("--hirid_los", type=int, default=1, help="1: train/evaluate LoS on HiRID ICU stays")
ap.add_argument("--out", default="combined")
args = ap.parse_args()
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr"))
P, P2, EXT = f"{BASE}/processed", f"{BASE}/processed/v2", f"{BASE}/external"
HR = os.environ.get("HIRID_ROOT", f"/scratch/{os.environ['USER']}/lpes/datasets/hirid")
OUT = f"{P}/{args.out}"; os.makedirs(OUT, exist_ok=True)
DS = [d for d in ["mimic4", "mimic3", "inspire", "hirid"] if d in args.datasets.split(",")]
TAU, KAPPA, SEED = 0.10, 5, 612
S = {"datasets": DS, "args": vars(args)}
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)

voc_dx = pd.read_csv(f"{P}/vocab_dx.csv", dtype=str); voc_px = pd.read_csv(f"{P}/vocab_px.csv", dtype=str)
voc_rx = pd.read_csv(f"{P2}/vocab_drug_v2.csv", dtype=str)
FST = json.load(open(f"{P2}/feat_stats_v2.json")); NAMES = FST["feature_names"]
atc5 = pd.read_csv(f"{EXT}/maps/iv_v2node_atc5.csv", dtype={"atc5": str})
matcher = Matcher(voc_rx.name, atc5.groupby("name").n.sum())

# ============================================================================ ontology tables
DX_CH = [(1, 10, 1), (11, 47, 2), (48, 58, 3), (59, 64, 4), (65, 75, 5), (650, 670, 5), (76, 95, 6), (96, 121, 7),
         (122, 134, 8), (135, 155, 9), (156, 166, 10), (167, 196, 11), (197, 200, 12), (201, 212, 13), (213, 217, 14),
         (218, 224, 15), (225, 244, 16), (2601, 2621, 16), (245, 259, 17)]
DX_CH_NAME = {1: "infectious and parasitic diseases", 2: "neoplasms", 3: "endocrine, nutritional and metabolic diseases",
              4: "diseases of the blood", 5: "mental illness", 6: "diseases of the nervous system and sense organs",
              7: "diseases of the circulatory system", 8: "diseases of the respiratory system",
              9: "diseases of the digestive system", 10: "diseases of the genitourinary system",
              11: "complications of pregnancy and childbirth", 12: "diseases of the skin", 13: "musculoskeletal diseases",
              14: "congenital anomalies", 15: "perinatal conditions", 16: "injury and poisoning",
              17: "symptoms and ill-defined conditions"}
PX_CH = [(1, 9, 1), (10, 12, 2), (13, 21, 3), (22, 28, 4), (29, 33, 5), (34, 42, 6), (43, 63, 7), (64, 67, 8),
         (68, 99, 9), (100, 112, 10), (113, 118, 11), (119, 125, 12), (126, 141, 13), (142, 164, 14), (165, 175, 15),
         (176, 231, 16)]
PX_CH_NAME = {1: "operations on the nervous system", 2: "operations on the endocrine system", 3: "operations on the eye",
              4: "operations on the ear", 5: "operations on the nose, mouth and pharynx",
              6: "operations on the respiratory system", 7: "operations on the cardiovascular system",
              8: "operations on the hemic and lymphatic system", 9: "operations on the digestive system",
              10: "operations on the urinary system", 11: "operations on the male genital organs",
              12: "operations on the female genital organs", 13: "obstetrical procedures",
              14: "operations on the musculoskeletal system", 15: "operations on the skin and breast",
              16: "miscellaneous diagnostic and therapeutic procedures"}
def chapter(code, table):
    try: c = int(code)
    except Exception: return None
    return next((ch for lo, hi, ch in table if lo <= c <= hi), None)
# HiRID APACHE II (98-114) / IV (190-206) raw codes -> (dx chapter, px chapter or None)
APACHE = {98: (7, None), 99: (8, None), 100: (9, None), 101: (6, None), 102: (1, None), 103: (16, None), 104: (3, None),
          105: (4, None), 106: (17, None), 107: (7, 7), 108: (8, 6), 109: (9, 9), 110: (6, 1), 111: (16, 14),
          112: (10, 10), 113: (10, 12), 114: (13, 14),
          190: (7, None), 191: (8, None), 192: (9, None), 193: (6, None), 194: (16, None), 195: (3, None), 196: (4, None),
          197: (10, None), 198: (17, None), 199: (7, 7), 200: (9, 9), 201: (8, 6), 202: (6, 1), 203: (16, 14),
          204: (10, 10), 205: (17, 16), 206: (16, None)}
# abnormal-lab nodes: adult reference ranges in MIMIC-IV units (low, high); None = no node on that side
REF = {"creatinine": (0.5, 1.3, "serum creatinine"), "sodium": (135, 145, "serum sodium"),
       "potassium": (3.5, 5.1, "serum potassium"), "chloride": (98, 107, "serum chloride"),
       "bicarbonate": (22, 29, "serum bicarbonate"), "bun": (7, 20, "blood urea nitrogen"),
       "glucose": (70, 180, "blood glucose"), "hemoglobin": (12, 17, "hemoglobin"), "wbc": (4, 11, "white blood cell count"),
       "platelets": (150, 450, "platelet count"), "bilirubin": (None, 1.2, "total bilirubin"),
       "albumin": (3.5, None, "serum albumin"), "lactate": (None, 2.0, "blood lactate"), "inr": (None, 1.2, "INR coagulation"),
       "magnesium": (1.7, 2.4, "serum magnesium"), "calcium": (8.5, 10.5, "serum calcium")}
LAB_NODES = [(nm, side) for nm, (lo, hi, _) in REF.items() for side, thr in (("low", lo), ("high", hi)) if thr is not None]
LAB_TEXT = [f"{'low' if s == 'low' else 'high'} {REF[n][2]}" for n, s in LAB_NODES]

def split_patients(subj):
    pats = pd.unique(subj); pp = np.random.default_rng(SEED).permutation(pats); n = len(pp)
    te, va = set(pp[: int(0.1 * n)]), set(pp[int(0.1 * n): int(0.2 * n)])
    s = pd.Series(subj)
    return np.select([s.isin(te).values, s.isin(va).values], ["test", "val"], default="train")

def los_class(days):
    d = np.floor(np.asarray(days, dtype=float))
    return np.select([d < 1, d <= 7, d <= 14], [0, d, 8], default=9)

# ============================================================================ per-dataset loaders
def load_mimic4():
    v = pd.read_parquet(f"{P}/visits.parquet", columns=["subject_id", "hadm_id", "t_rel_days", "visit_idx"])
    L = pd.read_parquet(f"{P2}/labels_v2.parquet"); assert (v.hadm_id.values == L.hadm_id.values).all()
    g = dgl.load_graphs(f"{P2}/graph_v2.bin")[0][0]; hid = L.hadm_id.values
    def pairs(et, voc, col):
        s, d = g.edges(etype=et)
        return pd.DataFrame({"hadm_id": hid[d.numpy()], col: voc[s.numpy()]})
    dx = pairs("diagnosed_in", voc_dx.dx_ccs.values, "ccs"); prim = pairs("primary_in", voc_dx.dx_ccs.values, "ccs")
    px = pairs("treated_in", voc_px.px_ccs.values, "ccs"); rx = pairs("prescribed_in", voc_rx.name.values, "name")
    vf = torch.load(f"{P2}/visit_feats_v2.pt", weights_only=False); assert list(vf["names"]) == NAMES
    V = pd.DataFrame({"subject": "m4:" + L.subject_id.astype(str), "hadm_id": hid, "t_rel_days": v.t_rel_days.values,
                      "split": L.split.values, "y_mort": L.y_mort, "y_readm": L.y_readm, "y_los": L.y_los,
                      "m_mr": L.m_mr.values, "m_los": (L.elig2 & L.y_los.notna()).values, "m_drug": L.m_drug.values,
                      "core_mr": L.core_mr.values, "core_los": L.core_los.values, "core_drug": L.core_drug.values,
                      "subgroup": "all"})
    dl = pd.read_parquet(f"{P2}/drug_labels_v2.parquet")
    return V, vf["x"].numpy(), None, dx, prim, px, rx, dl, dict(adm=1, dx=1, hist=1)

def load_external(name):
    d = f"{EXT}/{name}"; v = pd.read_parquet(f"{d}/visits.parquet"); f = torch.load(f"{d}/feats.pt", weights_only=False)
    assert list(f["names"]) == NAMES
    tag = {"mimic3": "m3", "inspire": "in"}[name]
    V = pd.DataFrame({"subject": f"{tag}:" + v.subject_id.astype(str), "hadm_id": v.hadm_id.values,
                      "t_rel_days": v.t_rel_days.values, "split": split_patients(v.subject_id.values),
                      "y_mort": v.y_mort, "y_readm": v.y_readm, "y_los": v.y_los, "m_mr": v.m_mr.values,
                      "m_los": (v.elig2 & v.y_los.notna()).values, "m_drug": v.m_drug.values,
                      "core_mr": v.core_mr.values, "core_los": v.core_los.values, "core_drug": v.core_drug.values,
                      "subgroup": v.era.values if name == "mimic3" else "all"})
    rd = lambda n: pd.read_parquet(f"{d}/{n}.parquet")
    rx = rd("rx")
    if name == "inspire":
        op = pd.read_csv(f"{BASE}/dataset/inspire-1.4.2/operations.csv.gz", usecols=["hadm_id", "department"])
        dept = op.groupby("hadm_id").department.first().reindex(v.hadm_id.values)
        V["subgroup"] = np.where(dept.values == "OT", "ophthalmology", "non-ophthalmology")
        rx = pd.concat([rx, inspire_extra_drugs(v)], ignore_index=True).drop_duplicates()
    return V, f["x"].numpy(), f["transe"].numpy(), rd("dx"), rd("prim"), rd("px"), rx, rd("dl"), dict(adm=1, dx=1, hist=1)

NEW_ATC = {}          # new drug node -> ATC code (from INSPIRE), used for drug_class edges
def inspire_extra_drugs(v):
    """INSPIRE medications that v2 could not map to a node: map by generic name prefix, else a new shared node."""
    m = pd.read_csv(f"{EXT}/maps/inspire_drug_to_v2node.csv"); um = m[m.node.isna()]
    md = pd.read_csv(f"{BASE}/dataset/inspire-1.4.2/medications.csv.gz", usecols=["subject_id", "chart_time", "drug_name", "atc_code"])
    md = md.merge(um[["drug_name", "atc_code"]], on=["drug_name", "atc_code"])
    gen = {n: norm(n) for n in md.drug_name.unique()}
    md["name"] = md.drug_name.map(lambda n: matcher.match(gen[n]) or gen[n])
    for n, a in md.dropna(subset=["atc_code"]).groupby("name").atc_code.agg(lambda s: s.mode().iloc[0]).items():
        NEW_ATC.setdefault(n, a)
    md["t"] = md.chart_time / 1440.0
    md = md[["subject_id", "t", "name"]].drop_duplicates()
    j = md.merge(v[["subject_id", "hadm_id", "t_admit", "t_disch"]], on="subject_id")
    j = j[(j.t >= j.t_admit) & (j.t <= j.t_disch)][["hadm_id", "name"]].drop_duplicates()
    S["inspire_extra_drug_pairs"] = int(len(j)); S["inspire_extra_drug_names"] = int(j.name.nunique())
    log(f"   INSPIRE: {len(j):,} extra drug pairs from {j.name.nunique()} names v2 had not mapped")
    return j

def load_hirid():
    d = f"{HR}/processed/v2_external"; v = pd.read_parquet(f"{d}/visits.parquet")
    f = torch.load(f"{d}/feats.pt", weights_only=False); assert list(f["names"]) == NAMES
    ob = np.load(f"{d}/feature_observed.npz", allow_pickle=True)
    assert list(ob["names"]) == NAMES and (ob["source_stay_id"] == v.hadm_id.values).all()
    X = f["x"].numpy().copy(); obs = ob["observed"].astype(bool)
    islab = np.array([n.startswith("lab_") and n != "lab_abnormal_fraction" for n in NAMES])
    X[:, ~islab] = np.where(obs[:, ~islab], X[:, ~islab], 0.0)       # unavailable fields -> 0 (+ availability flags)
    for nm in REF:                                                    # unmeasured lab -> value 0, missing flag 1
        i, j = NAMES.index(f"lab_{nm}"), NAMES.index(f"lab_{nm}_missing")
        miss = ~obs[:, i]; X[miss, i] = 0.0; X[miss, j] = 1.0
    st = pd.read_parquet(f"{P}/combined/hirid/stays.parquet").set_index("hadm_id").reindex(v.hadm_id.values)
    ph = pd.read_parquet(f"{P}/combined/hirid/pharma.parquet")
    gen = {n: hirid_generic(n) for n in ph.name.dropna().unique()}
    ph["g"] = ph.name.map(gen)
    ph["name2"] = ph.g.map(lambda x: matcher.match(x) or x if x else None)
    S["hirid_pharma_rows_mapped_to_v2_pct"] = float(100 * ph.g.map(lambda x: matcher.match(x) is not None if x else False).mean())
    rx = ph.dropna(subset=["name2"])[["hadm_id", "name2"]].rename(columns={"name2": "name"}).drop_duplicates()
    los = st.icu_los_days.values
    V = pd.DataFrame({"subject": "hi:" + v.hadm_id.astype(str), "hadm_id": v.hadm_id.values, "t_rel_days": 0.0,
                      "split": split_patients(v.hadm_id.values), "y_mort": pd.NA, "y_readm": pd.NA,
                      "y_los": pd.Series(los_class(np.nan_to_num(los))).where(pd.Series(~np.isnan(los))).astype("Int64"),
                      "m_mr": False, "m_los": (~np.isnan(los)) & bool(args.hirid_los), "m_drug": False,
                      "core_mr": False, "core_los": False, "core_drug": False, "subgroup": "icu stay"})
    a2, a4 = st.apache2.values, st.apache4.values
    raw = [int(x) if pd.notna(x) and int(x) in APACHE else (int(y) if pd.notna(y) and int(y) in APACHE else None)
           for x, y in zip(a2, a4)]
    V["apache_raw"] = pd.array(raw, dtype="Int64")
    S["hirid_apache_coverage_pct"] = float(100 * V.apache_raw.notna().mean())
    empty = pd.DataFrame({"hadm_id": pd.Series(dtype="int64"), "ccs": pd.Series(dtype=str)})
    return (V, X, np.zeros((len(V), 128), np.float32), empty, empty, empty, rx,
            pd.DataFrame({"hadm_id": pd.Series(dtype="int64"), "atc4": pd.Series(dtype=str)}), dict(adm=0, dx=0, hist=0))

LOAD = {"mimic4": load_mimic4, "mimic3": lambda: load_external("mimic3"), "inspire": lambda: load_external("inspire"),
        "hirid": load_hirid}

# ============================================================================ load + concatenate
parts = {}
for k, d in enumerate(DS):
    log(f"loading {d}"); parts[d] = LOAD[d]()
    log(f"   {d}: {len(parts[d][0]):,} visits | split {pd.Series(parts[d][0].split).value_counts().to_dict()}")

frames, X, TRN, AV = [], [], [], []
for k, d in enumerate(DS):
    V = parts[d][0].copy(); V.insert(0, "ds", d); V.insert(1, "ds_id", k); frames.append(V)
    X.append(parts[d][1].astype(np.float32)); TRN.append(None if parts[d][2] is None else parts[d][2].astype(np.float32))
    AV.append(np.tile([parts[d][8][c] for c in ("adm", "dx", "hist")], (len(V), 1)))
VIS = pd.concat(frames, ignore_index=True); N = len(VIS); X = np.concatenate(X); AV = np.concatenate(AV).astype(np.float32)
# contiguity: visits of one patient are consecutive and time-ordered (the history sampler relies on it)
subj = VIS.subject.values; same_prev = np.r_[False, subj[1:] == subj[:-1]]
first_idx = pd.Series(np.arange(N)).groupby(subj).transform("min").values
assert (np.arange(N) - first_idx == pd.Series(subj).groupby(subj).cumcount().values).all(), "patient visits not contiguous"
tt = VIS.t_rel_days.values.astype(float)
assert (np.diff(tt)[same_prev[1:]] >= -1e-6).all(), "visits not time-ordered within patient"
VIS["visit_idx"] = pd.Series(subj).groupby(subj).cumcount().values
VIS["vid"] = np.arange(N)
key = pd.Series(np.arange(N), index=pd.MultiIndex.from_arrays([VIS.ds_id.values, VIS.hadm_id.values]))
assert key.index.is_unique
is_tr = (VIS.split == "train").values
log(f"combined: {N:,} visits | {VIS.subject.nunique():,} patients | train visits {is_tr.sum():,}")

def to_vid(k, df):
    i = key.reindex(pd.MultiIndex.from_arrays([np.full(len(df), k), df.hadm_id.values])).values
    ok = ~np.isnan(i); return df[ok].assign(vid=i[ok].astype(np.int64))

# ============================================================================ concept vocabularies + membership pairs
did = pd.Series(np.arange(len(voc_dx)), index=voc_dx.dx_ccs.values); hub = set(voc_dx.dx_ccs[voc_dx.text.str.contains("Residual codes", na=False)])
pid_ = pd.Series(np.arange(len(voc_px)), index=voc_px.px_ccs.values)
DXp, PRp, PXp, RXp, DLp = [], [], [], [], []
for k, d in enumerate(DS):
    _, _, _, dx, prim, px, rx, dl, _ = parts[d]
    DXp.append(to_vid(k, dx[dx.ccs.isin(did.index) & ~dx.ccs.isin(hub)])); PRp.append(to_vid(k, prim[prim.ccs.isin(did.index) & ~prim.ccs.isin(hub)]))
    PXp.append(to_vid(k, px[px.ccs.isin(pid_.index)])); RXp.append(to_vid(k, rx)); DLp.append(to_vid(k, dl))
cat = lambda L, c: pd.concat(L, ignore_index=True)[["vid", c]].drop_duplicates()
DX, PRIM, PX, RX, DL = cat(DXp, "ccs"), cat(PRp, "ccs"), cat(PXp, "ccs"), cat(RXp, "name"), cat(DLp, "atc4")

# drug vocabulary: all v2 nodes + new generics seen in >= min_drug_visits visits
cnt = RX.groupby("name").vid.nunique()
new = sorted(n for n in cnt.index if n not in set(voc_rx.name) and cnt[n] >= args.min_drug_visits)
drug_names = list(voc_rx.name) + new
drug_text = list(voc_rx.text.fillna(voc_rx.name)) + new
rid = pd.Series(np.arange(len(drug_names)), index=drug_names)
RX = RX[RX.name.isin(rid.index)]
S["drug_nodes"] = {"v2": len(voc_rx), "new": len(new), "total": len(drug_names)}
S["new_drug_examples"] = new[:40]
log(f"drug nodes: {len(voc_rx)} v2 + {len(new)} new = {len(drug_names)}")

# drug -> ATC-3 class
d_atc = atc5.sort_values("n", ascending=False).drop_duplicates("name").set_index("name").atc5.to_dict()
d_atc.update({k: v for k, v in NEW_ATC.items() if k not in d_atc})
cls_pairs = [(rid[n], str(d_atc[n])[:4]) for n in drug_names if isinstance(d_atc.get(n), str) and len(str(d_atc[n])) >= 4]
classes = sorted({c for _, c in cls_pairs}); cid = {c: i for i, c in enumerate(classes)}
try:
    from pyhealth.medcode import InnerMap
    atcm = InnerMap.load("ATC")
    def atc_name(c):
        try: return atcm.lookup(c)
        except Exception: return f"ATC class {c}"
except Exception:
    atc_name = lambda c: f"ATC class {c}"
class_text = [str(atc_name(c)).lower() for c in classes]
S["drug_class_nodes"] = len(classes); S["drug_nodes_with_class_pct"] = float(100 * len(cls_pairs) / len(drug_names))

# groups (organ-system chapters)
DXG = DX.assign(g=DX.ccs.map(lambda c: chapter(c, DX_CH))).dropna(subset=["g"])[["vid", "g"]]
PXG = PX.assign(g=PX.ccs.map(lambda c: chapter(c, PX_CH))).dropna(subset=["g"])[["vid", "g"]]
if "hirid" in DS:
    h = VIS[(VIS.ds == "hirid") & VIS.apache_raw.notna()]
    hg = [(v, *APACHE[int(a)]) for v, a in zip(h.vid.values, h.apache_raw.values)]
    DXG = pd.concat([DXG, pd.DataFrame({"vid": [x[0] for x in hg], "g": [x[1] for x in hg]})])
    PXG = pd.concat([PXG, pd.DataFrame({"vid": [x[0] for x in hg if x[2]], "g": [x[2] for x in hg if x[2]]})])
DXG, PXG = DXG.astype({"g": int}).drop_duplicates(), PXG.astype({"g": int}).drop_duplicates()
dxg_ids, pxg_ids = sorted(DX_CH_NAME), sorted(PX_CH_NAME)

# abnormal lab states, recovered from the (MIMIC-IV-scaled) lab features
lab_v, lab_c = [], []
for j, (nm, side) in enumerate(LAB_NODES):
    s = FST["labs"][nm]; z = X[:, NAMES.index(f"lab_{nm}")]; miss = X[:, NAMES.index(f"lab_{nm}_missing")] > 0.5
    raw = z * s["sd"] + s["mu"]; lo, hi, _ = REF[nm]
    hit = ~miss & ((raw < lo) if side == "low" else (raw > hi))
    lab_v.append(np.nonzero(hit)[0]); lab_c.append(np.full(hit.sum(), j))
LAB = pd.DataFrame({"vid": np.concatenate(lab_v), "c": np.concatenate(lab_c)})
S["lab_state_edges"] = int(len(LAB))
S["abnormal_lab_states_per_visit"] = {d: float(LAB.vid.map(VIS.ds).eq(d).sum() / max((VIS.ds == d).sum(), 1)) for d in DS}

# ============================================================================ labels and features
VIS["has_dl"] = VIS.vid.isin(set(DL.vid))
for c in ["m_drug", "core_drug"]: VIS[c] = VIS[c].astype(bool) & VIS.has_dl
lab_cnt = DL[DL.vid.isin(set(VIS.vid[VIS.m_drug & (VIS.split == "train")]))].groupby("atc4").vid.nunique()
vocab = sorted(lab_cnt[lab_cnt >= args.min_label_visits].index)
DL = DL[DL.atc4.isin(set(vocab)) & DL.vid.isin(set(VIS.vid[VIS.m_drug | VIS.core_drug]))]
VIS["m_drug"] &= VIS.vid.isin(set(DL.vid)); VIS["core_drug"] &= VIS.vid.isin(set(DL.vid))
S["drug_label_classes"] = len(vocab)

# TransE visit vector by fold-in (v2 relation vectors) for MIMIC-IV; external sets already have theirs
fo = torch.load(f"{P2}/transe_foldin_leakfree.pt", weights_only=False); cf1 = torch.load(f"{P}/concept_feats.pt", weights_only=False)
TR = np.zeros((N, 128), np.float32)
off = 0
for k, d in enumerate(DS):
    n = len(frames[k])
    if TRN[k] is not None: TR[off:off + n] = TRN[k]
    else:
        num = torch.zeros(N, cf1["diagnosis"].shape[1]); deg = torch.zeros(N)
        for pr_, ct, et, idx in [(DX, "diagnosis", "diagnosed", did), (PX, "procedure", "treated", pid_)]:
            q = pr_[VIS.ds_id.values[pr_.vid.values] == k]
            u = torch.tensor(q.vid.values); w = torch.tensor(idx[q.ccs].values)
            num.index_add_(0, u, cf1[ct].float()[w] - fo["rel"][et]); deg.index_add_(0, u, torch.ones(len(u)))
        t = torch.nn.functional.normalize(num / deg.clamp(min=1).unsqueeze(1), dim=1); t[deg == 0] = 0
        TR[off:off + n] = t.numpy()[off:off + n]
    off += n

extra_names = [f"ds={d}" for d in ["mimic4", "mimic3", "inspire", "hirid"]] + ["avail_admission_info", "avail_dx_codes", "avail_history"]
E = np.zeros((N, len(extra_names)), np.float32)
for k, d in enumerate(DS): E[VIS.ds_id.values == k, ["mimic4", "mimic3", "inspire", "hirid"].index(d)] = 1
E[:, 4:7] = AV
if "hirid" in DS:
    surg = np.zeros(N, np.float32); known = np.zeros(N, np.float32)
    h = VIS.apache_raw.notna().values if "apache_raw" in VIS else np.zeros(N, bool)
    ar = VIS.apache_raw.fillna(-1).astype(int).values if "apache_raw" in VIS else np.full(N, -1)
    known[h] = 1; surg[h] = [1.0 if APACHE[a][1] is not None else 0.0 for a in ar[h]]
    E = np.concatenate([E, known[:, None], surg[:, None]], 1); extra_names += ["apache_group_known", "apache_surgical"]
XF = np.concatenate([X, E], 1)
assert np.isfinite(XF).all() and np.isfinite(TR).all()
torch.save({"x": torch.from_numpy(XF), "names": NAMES + extra_names, "transe": torch.from_numpy(TR)}, f"{OUT}/visit_x.pt")

# ============================================================================ graph
log("graph: membership, ontology, NPMI on train visits")
nn_ = {"visit": N, "diagnosis": len(did), "procedure": len(pid_), "drug": len(drug_names), "dx_group": len(dxg_ids),
       "px_group": len(pxg_ids), "lab": len(LAB_NODES), "drug_class": len(classes)}
dxg_i = {g: i for i, g in enumerate(dxg_ids)}; pxg_i = {g: i for i, g in enumerate(pxg_ids)}
M = {"d": (DX.vid.values, did[DX.ccs].values, nn_["diagnosis"]), "p": (PX.vid.values, pid_[PX.ccs].values, nn_["procedure"]),
     "r": (RX.vid.values, rid[RX.name].values, nn_["drug"]), "l": (LAB.vid.values, LAB.c.values, nn_["lab"])}
Ntr = int(is_tr.sum())
def incid(v, c, n): return sp.csr_matrix((np.ones(len(v), np.float32), (v, c)), shape=(N, n))[is_tr]
I = {k: incid(*x) for k, x in M.items()}
def npmi(A, B, same):
    C = (A.T @ B).tocoo(); ca = np.asarray(A.sum(0)).ravel(); cb = np.asarray(B.sum(0)).ravel()
    r, c, n = C.row, C.col, C.data
    if same: k = r < c; r, c, n = r[k], c[k], n[k]
    pab, pa, pb = n / Ntr, ca[r] / Ntr, cb[c] / Ntr
    with np.errstate(divide="ignore", invalid="ignore"): s = np.log(pab / (pa * pb)) / (-np.log(pab))
    s = np.where(pab >= 1.0, 1.0, s); keep = (s >= TAU) & (n >= KAPPA)
    return r[keep], c[keep], s[keep].astype(np.float32)
TY = {"d": "diagnosis", "p": "procedure", "r": "drug", "l": "lab"}
NM = {"d": "diag", "p": "proc", "r": "drug", "l": "lab"}
T_ = lambda x: torch.as_tensor(np.asarray(x), dtype=torch.int64)
data, W = {}, {}
def tr_only(v, c):
    m = is_tr[v]; return T_(v[m]), T_(c[m])
for k, rel, rrel in [("d", "diagnosed", "diagnosed_in"), ("p", "treated", "treated_in"), ("r", "prescribed", "prescribed_in"),
                     ("l", "has_lab", "lab_in")]:
    v, c, _ = M[k]; data[("visit", rel, TY[k])] = tr_only(v, c); data[(TY[k], rrel, "visit")] = (T_(c), T_(v))
data[("diagnosis", "primary_in", "visit")] = (T_(did[PRIM.ccs].values), T_(PRIM.vid.values))
gv, gc = DXG.vid.values, DXG.g.map(dxg_i).values; data[("visit", "in_dxgroup", "dx_group")] = tr_only(gv, gc); data[("dx_group", "dxgroup_in", "visit")] = (T_(gc), T_(gv))
gv, gc = PXG.vid.values, PXG.g.map(pxg_i).values; data[("visit", "in_pxgroup", "px_group")] = tr_only(gv, gc); data[("px_group", "pxgroup_in", "visit")] = (T_(gc), T_(gv))
nx = np.nonzero(np.r_[subj[1:] == subj[:-1], False])[0]
data[("visit", "next_visit", "visit")] = (T_(nx), T_(nx + 1))
dg = [(i, dxg_i[chapter(c, DX_CH)]) for c, i in did.items() if chapter(c, DX_CH) and c not in hub]
pg = [(i, pxg_i[chapter(c, PX_CH)]) for c, i in pid_.items() if chapter(c, PX_CH)]
for (a, b), (s_, rel, t_, rrel) in [(zip(*dg), ("diagnosis", "dx_is_a", "dx_group", "dxgroup_has")),
                                    (zip(*pg), ("procedure", "px_is_a", "px_group", "pxgroup_has")),
                                    (zip(*[(r, cid[c]) for r, c in cls_pairs]) if cls_pairs else ([], []), ("drug", "in_class", "drug_class", "class_has"))]:
    a, b = np.array(list(a)), np.array(list(b))
    data[(s_, rel, t_)] = (T_(a), T_(b)); data[(t_, rrel, s_)] = (T_(b), T_(a))
co_stats = {}
for a, b in [("d", "d"), ("p", "p"), ("r", "r"), ("l", "l"), ("d", "p"), ("d", "r"), ("p", "r"), ("d", "l"), ("p", "l"), ("r", "l")]:
    r, c, s = npmi(I[a], I[b], a == b)
    if a == b:
        e = (TY[a], f"co_{NM[a]}", TY[a]); data[e] = (T_(np.r_[r, c]), T_(np.r_[c, r])); W[e] = np.r_[s, s]
    else:
        e1, e2 = (TY[a], f"co_{NM[a]}_{NM[b]}", TY[b]), (TY[b], f"co_{NM[b]}_{NM[a]}", TY[a])
        data[e1] = (T_(r), T_(c)); data[e2] = (T_(c), T_(r)); W[e1] = W[e2] = s
    co_stats[f"{a}{b}"] = int(len(s))
log("   NPMI edges kept:", co_stats)
g = dgl.heterograph(data, num_nodes_dict=nn_)
for e, w in W.items(): g.edges[e].data["w"] = torch.as_tensor(w, dtype=torch.float32)
g.nodes["visit"].data["t_rel_days"] = torch.tensor(VIS.t_rel_days.values, dtype=torch.float32)
g.nodes["visit"].data["visit_idx"] = torch.tensor(VIS.visit_idx.values, dtype=torch.int64)
g.nodes["visit"].data["ds"] = torch.tensor(VIS.ds_id.values, dtype=torch.int64)
dgl.save_graphs(f"{OUT}/graph.bin", [g])

# ============================================================================ save
keep_cols = ["ds", "ds_id", "subject", "hadm_id", "vid", "split", "t_rel_days", "visit_idx", "subgroup", "y_mort", "y_readm",
             "y_los", "m_mr", "m_los", "m_drug", "core_mr", "core_los", "core_drug"]
out = VIS[keep_cols].copy()
for c in ["y_mort", "y_readm", "y_los"]: out[c] = pd.to_numeric(out[c], errors="coerce").astype("Int64")
for c in ["m_mr", "m_los", "m_drug", "core_mr", "core_los", "core_drug"]: out[c] = out[c].astype(bool)
out["subgroup"] = out.subgroup.astype(str)
out.to_parquet(f"{OUT}/visits.parquet", index=False)
DL.to_parquet(f"{OUT}/drug_labels.parquet", index=False); json.dump(vocab, open(f"{OUT}/drug_vocab.json", "w"))
texts = {"diagnosis": list(voc_dx.text.fillna("diagnosis " + voc_dx.dx_ccs)), "procedure": list(voc_px.text.fillna("procedure " + voc_px.px_ccs)),
         "drug": drug_text, "dx_group": [DX_CH_NAME[i] for i in dxg_ids], "px_group": [PX_CH_NAME[i] for i in pxg_ids],
         "lab": LAB_TEXT, "drug_class": class_text}
assert all(len(texts[t]) == nn_[t] for t in texts)
json.dump({"texts": texts, "drug_names": drug_names, "drug_classes": classes, "lab_nodes": LAB_NODES}, open(f"{OUT}/concepts.json", "w"))

S["nodes"] = nn_; S["relations"] = {f"{s}-{e}->{d}": int(g.num_edges((s, e, d))) for s, e, d in g.canonical_etypes}
tab = []
for d in DS:
    q = out[out.ds == d]
    for sp_ in ["train", "val", "test"]:
        x = q[q.split == sp_]
        tab.append({"ds": d, "split": sp_, "visits": len(x), "mort_readm": int(x.m_mr.sum()),
                    "mort_pos%": round(100 * x.y_mort[x.m_mr].astype(float).mean(), 2) if x.m_mr.any() else None,
                    "readm_pos%": round(100 * x.y_readm[x.m_mr].astype(float).mean(), 2) if x.m_mr.any() else None,
                    "los": int(x.m_los.sum()), "drug": int(x.m_drug.sum())})
S["cohorts"] = tab
json.dump(S, open(f"{OUT}/summary.json", "w"), indent=1, default=str)
print(pd.DataFrame(tab).to_string(index=False))
print(pd.DataFrame([(s, e, d, g.num_edges((s, e, d))) for s, e, d in g.canonical_etypes], columns=["src", "relation", "dst", "edges"]).to_string(index=False))
log("nodes:", nn_, "| relations:", len(g.canonical_etypes), "| drug labels:", len(vocab))
log("DONE ->", OUT)
