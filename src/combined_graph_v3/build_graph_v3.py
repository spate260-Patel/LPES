"""Stage 2 (CPU): combined heterogeneous temporal graph v3 from the stage-1 source tables.

  python build_graph_v3.py [--mimic3_policy auto|official_subset|exclude|carevue_unverified]

Every data-derived statistic (concept vocabularies, frequency filters, drug-label vocabulary, ATC evidence counts,
NPMI co-occurrence, lab-state thresholds) uses TRAIN visits only. Externally defined ontologies (CCS, CCS chapters,
ATC, APACHE groups) are shared across splits. Held-out visits only RECEIVE edges (concept -> visit); they never send
into concept nodes, so they cannot influence training targets through shared concepts.
Outputs: $V3_OUT/ (see README.md, 'Outputs')."""
import os, sys, json, argparse, hashlib
import numpy as np, pandas as pd, scipy.sparse as sp, torch, dgl
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C

ap = argparse.ArgumentParser()
ap.add_argument("--mimic3_policy", default="exclude", choices=["exclude", "official_subset", "carevue_unverified"])
args = ap.parse_args()
log, OUT, ST = C.log, C.OUT, C.STAGE
for d in C.DATASETS: C.need(f"{ST}/{d}/visits.parquet", f"{ST}/{d}/feats.pt")
FST = json.load(open(f"{C.P2}/feat_stats_v2.json")); NAMES = FST["feature_names"]; LAB16 = list(FST["labs"])
R = {"version": C.VERSION}                                       # aggregate build report

# ===================================================================================== ontologies (external)
# AHRQ CCS multi-level 1 chapters for single-level CCS categories (HCUP CCS documentation, multi-level tables)
DX_CH = [(1, 10, 1), (11, 47, 2), (48, 58, 3), (59, 64, 4), (65, 75, 5), (650, 670, 5), (76, 95, 6), (96, 121, 7),
         (122, 134, 8), (135, 155, 9), (156, 166, 10), (167, 196, 11), (197, 200, 12), (201, 212, 13), (213, 217, 14),
         (218, 224, 15), (225, 244, 16), (2601, 2621, 16), (245, 258, 17)]
DX_CH_NAME = {1: "infectious and parasitic diseases", 2: "neoplasms", 3: "endocrine, nutritional and metabolic diseases and immunity disorders",
              4: "diseases of the blood and blood-forming organs", 5: "mental illness", 6: "diseases of the nervous system and sense organs",
              7: "diseases of the circulatory system", 8: "diseases of the respiratory system", 9: "diseases of the digestive system",
              10: "diseases of the genitourinary system", 11: "complications of pregnancy, childbirth and the puerperium",
              12: "diseases of the skin and subcutaneous tissue", 13: "diseases of the musculoskeletal system and connective tissue",
              14: "congenital anomalies", 15: "certain conditions originating in the perinatal period", 16: "injury and poisoning",
              17: "symptoms, signs and ill-defined conditions"}
PX_CH = [(1, 9, 1), (10, 12, 2), (13, 21, 3), (22, 28, 4), (29, 33, 5), (34, 42, 6), (43, 63, 7), (64, 67, 8),
         (68, 99, 9), (100, 112, 10), (113, 118, 11), (119, 125, 12), (126, 141, 13), (142, 164, 14), (165, 175, 15), (176, 231, 16)]
PX_CH_NAME = {1: "operations on the nervous system", 2: "operations on the endocrine system", 3: "operations on the eye",
              4: "operations on the ear", 5: "operations on the nose, mouth and pharynx", 6: "operations on the respiratory system",
              7: "operations on the cardiovascular system", 8: "operations on the hemic and lymphatic system",
              9: "operations on the digestive system", 10: "operations on the urinary system", 11: "operations on the male genital organs",
              12: "operations on the female genital organs", 13: "obstetrical procedures", 14: "operations on the musculoskeletal system",
              15: "operations on the integumentary system", 16: "miscellaneous diagnostic and therapeutic procedures"}
def chapter(code, table):
    try: c = int(code)
    except Exception: return None
    return next((ch for lo, hi, ch in table if lo <= c <= hi), None)
# HiRID-ICU-Benchmark (Yeche et al., NeurIPS D&B 2021) Table 7: raw APACHE II / IV group code -> unified group
APACHE_UNI = {98: 1, 99: 2, 100: 3, 101: 4, 102: 6, 106: 6, 103: 7, 104: 8, 105: 9, 107: 11, 108: 12, 109: 13, 110: 14,
              111: 15, 112: 16, 113: 17, 114: 17, 190: 1, 191: 2, 192: 3, 193: 4, 197: 6, 198: 6, 206: 6, 194: 7, 195: 8,
              196: 9, 199: 11, 201: 12, 200: 13, 202: 14, 203: 15, 204: 16, 205: 17}
APACHE_NAME = {1: "cardiovascular", 2: "respiratory", 3: "gastrointestinal", 4: "neurologic", 6: "other medical diseases",
               7: "trauma, non-surgical", 8: "metabolic or endocrine", 9: "hematologic", 11: "cardiovascular surgical",
               12: "respiratory surgical", 13: "gastrointestinal surgical", 14: "neurologic surgical", 15: "trauma surgical",
               16: "renal surgical", 17: "other surgical"}
# Curated organ-system bridge APACHE unified group -> CCS chapter. Only groups whose body system is unambiguous.
# Groups 6 ('other medical': sepsis + urogenital + intoxication + other) and 17 ('other surgical') get NO bridge.
APACHE_DX_BRIDGE = {1: 7, 2: 8, 3: 9, 4: 6, 7: 16, 8: 3, 9: 4, 11: 7, 12: 8, 13: 9, 14: 6, 15: 16, 16: 10}
APACHE_PX_BRIDGE = {11: 7, 12: 6, 13: 9, 14: 1, 16: 10}
LAB_TEXT = {"creatinine": "serum creatinine", "sodium": "serum sodium", "potassium": "serum potassium", "chloride": "serum chloride",
            "bicarbonate": "serum bicarbonate", "bun": "blood urea nitrogen", "glucose": "blood glucose", "hemoglobin": "hemoglobin",
            "wbc": "white blood cell count", "platelets": "platelet count", "bilirubin": "total bilirubin", "albumin": "serum albumin",
            "lactate": "blood lactate", "inr": "INR prothrombin time", "magnesium": "serum magnesium", "calcium": "serum calcium"}

# ===================================================================================== load stage 1
S = {}
for k, d in enumerate(C.DATASETS):
    o = f"{ST}/{d}"; v = pd.read_parquet(f"{o}/visits.parquet"); f = torch.load(f"{o}/feats.pt", weights_only=False)
    assert list(f["names"]) == NAMES
    S[d] = dict(v=v, x=f["x"].numpy(), obs=f["observed"].numpy(), tr=None if f["transe"] is None else f["transe"].numpy(),
                **{n: pd.read_parquet(f"{o}/{n}.parquet") for n in ["dx", "px", "rx", "dl"]}, rep=json.load(open(f"{o}/report.json")))
    log(f"{d}: {len(v):,} visits")

def split_patients(subj):
    pats = pd.unique(subj); pp = np.random.default_rng(C.SEED).permutation(pats); n = len(pp)
    te, va = set(pp[: int(0.1 * n)]), set(pp[int(0.1 * n): int(0.2 * n)]); s = pd.Series(subj)
    return np.select([s.isin(te).values, s.isin(va).values], ["test", "val"], default="train")

# ----- splits and the MIMIC-III / MIMIC-IV overlap policy
v4 = S["mimic4"]["v"]; v4["split"] = v4.split_source
v3 = S["mimic3"]["v"]
policy = args.mimic3_policy
if policy != "official_subset" and C.CAREVUE_SUBSET_DIR:
    log("NOTE: MIMIC3_CAREVUE_SUBSET_DIR is set but --mimic3_policy is", policy, "-> subset not used (opt-in required)")
if policy == "official_subset":
    D3 = C.CAREVUE_SUBSET_DIR; C.need(f"{D3}/PATIENTS.csv.gz", f"{D3}/ADMISSIONS.csv.gz")
    up = lambda f, cols: pd.read_csv(f, usecols=lambda c: c.upper() in cols).rename(columns=str.upper)
    sp_ = set(up(f"{D3}/PATIENTS.csv.gz", {"SUBJECT_ID"}).SUBJECT_ID)
    sa = up(f"{D3}/ADMISSIONS.csv.gz", {"SUBJECT_ID", "HADM_ID"})
    keep_h = set(sa.HADM_ID[sa.SUBJECT_ID.isin(sp_)])
    if os.path.exists(f"{D3}/ICUSTAYS.csv.gz"):          # the subset is defined by CareVue ICU stays
        si = up(f"{D3}/ICUSTAYS.csv.gz", {"HADM_ID", "DBSOURCE"})
        keep_h &= set(si.HADM_ID[si.DBSOURCE.str.lower() == "carevue"]) if "DBSOURCE" in si else set(si.HADM_ID)
    in_sub = v3.hadm_id.isin(keep_h).values & v3.mimic3_subject_id.isin(sp_).values
    # one split per patient: a subject is usable only if EVERY one of its admissions in our cohort is in the subset
    all_in = pd.Series(in_sub).groupby(v3.subject.values).transform("all").values
    clean = in_sub & all_in
    R["mimic3_subset_reproduction"] = {"subset_subjects": len(sp_), "subset_admissions": int(len(keep_h)),
        "our_adult_admissions_in_subset": int(clean.sum()), "our_admissions_of_subset_subjects_not_in_subset": int((v3.mimic3_subject_id.isin(sp_).values & ~in_sub).sum()),
        "subset_subjects_excluded_because_an_admission_is_outside_the_subset": int(v3.subject[in_sub & ~all_in].nunique()),
        "subset_admissions_missing_from_our_adult_cohort": int(len(keep_h - set(v3.hadm_id)))}
    evidence = ("PhysioNet MIMIC-III CareVue subset v1.4 (patients AND admissions/ICU stays): subjects with a MIMIC-IV v2.0 "
                "hospitalisation removed. RESIDUAL: MIMIC-IV v3.0 added 2020-2022 stays (+64,915 patients vs v2.2) that this "
                "exclusion could not consider; subset records are therefore never used for primary independent evaluation")
    status = np.where(clean, "resolved_vs_mimic4_v2.0", "unresolved")
elif policy == "carevue_unverified":
    pe = v3.groupby("subject").patient_era.agg(lambda s: set(s)); clean = v3.subject.map(pe.map(lambda s: s == {"carevue"})).values
    evidence = "UNVERIFIED: all ICU stays CareVue. PhysioNet removed 6,636 CareVue subjects that do appear in MIMIC-IV v2.0, so overlap remains"
    status = np.where(clean, "unverified_carevue", "unresolved")
else:
    clean = np.zeros(len(v3), bool); status = np.full(len(v3), "unresolved")
    evidence = ("no official subset files supplied: every MIMIC-III record may overlap MIMIC-IV (2008-2012 admissions are shared; "
                "CareVue subjects can have MIMIC-IV hospitalisations 2008-2022)")
v3["mimic3_status"] = status
v3["split"] = "excluded_overlap"
if clean.any(): v3.loc[clean, "split"] = split_patients(v3.subject[clean].values)
R["mimic3_overlap"] = {"policy": policy, "evidence": evidence, "clean_visits": int(clean.sum()), "clean_patients": int(v3.subject[clean].nunique()),
                       "excluded_visits": int((~clean).sum()), "excluded_patients": int(v3.subject[~clean].nunique()),
                       "excluded_role": "eval-only: never a training target, never sends edges into concepts, never in any fitted statistic"}
log("MIMIC-III policy:", policy, "| clean patients", R["mimic3_overlap"]["clean_patients"])
for d in ["inspire", "hirid"]: S[d]["v"]["split"] = split_patients(S[d]["v"].subject.values)

# ===================================================================================== visits
frames = []
for k, d in enumerate(C.DATASETS):
    v = S[d]["v"].copy(); v.insert(0, "ds", d); v.insert(1, "ds_id", k); frames.append(v)
VIS = pd.concat(frames, ignore_index=True); N = len(VIS); VIS["vid"] = np.arange(N)
subj = VIS.subject.values
first = pd.Series(np.arange(N)).groupby(subj).transform("min").values
assert (np.arange(N) - first == pd.Series(subj).groupby(subj).cumcount().values).all(), "visits of a patient not contiguous"
same_prev = np.r_[False, subj[1:] == subj[:-1]]
assert (np.diff(VIS.t_admit.values.astype(float))[same_prev[1:]] >= -1e-6).all(), "visits not ordered by admission"
assert VIS.groupby("subject").split.nunique().max() == 1, "a patient spans splits"
VIS["visit_idx"] = pd.Series(subj).groupby(subj).cumcount().values
# MIMIC source quirk: dischtime < admittime for a few hundred admissions (v2 gives them LoS class 0; kept for comparability).
# For temporal filtering the effective discharge is clamped to the admission time; the raw value is kept and flagged.
VIS["t_disch_raw"] = pd.to_numeric(VIS.t_disch, errors="coerce")
VIS["disch_before_admit"] = (VIS.t_disch_raw < VIS.t_admit - 1e-6).values
VIS["t_disch"] = np.where(VIS.disch_before_admit, VIS.t_admit, VIS.t_disch_raw)
R["discharge_before_admission"] = VIS[VIS.disch_before_admit].groupby("ds").size().to_dict()
VIS["last_vid"] = pd.Series(np.arange(N)).groupby(subj).transform("max").values
TR = (VIS.split == "train").values
key = pd.Series(np.arange(N), index=pd.MultiIndex.from_arrays([VIS.ds_id.values, VIS.hadm_id.values])); assert key.index.is_unique
def to_vid(k, df):
    i = key.reindex(pd.MultiIndex.from_arrays([np.full(len(df), k), df.hadm_id.values])).values; ok = ~np.isnan(i)
    return df[ok].assign(vid=i[ok].astype(np.int64))
log(f"combined {N:,} visits | train {TR.sum():,}")

# ===================================================================================== concept vocabularies (train-only filters)
def train_visit_count(df, col):
    return df[TR[df.vid.values]].groupby(col).vid.nunique()
def vocab(df, col, external=()):
    cnt = train_visit_count(df, col); ext = [c for c in external]
    data_derived = sorted(c for c in cnt.index if c not in set(ext) and cnt[c] >= C.MIN_TRAIN_VISITS_CONCEPT)
    return ext + data_derived, cnt

DX = pd.concat([to_vid(k, S[d]["dx"]).assign(ds=d) for k, d in enumerate(C.DATASETS)], ignore_index=True)
PX = pd.concat([to_vid(k, S[d]["px"]).assign(ds=d) for k, d in enumerate(C.DATASETS)], ignore_index=True)
voc_dx = pd.read_csv(f"{C.P}/vocab_dx.csv", dtype=str); voc_px = pd.read_csv(f"{C.P}/vocab_px.csv", dtype=str)
HUB = set(voc_dx.dx_ccs[voc_dx.text.str.contains("Residual codes", na=False)])       # v2 removed CCS 259 (junk hub)
DX = DX[~DX.concept.isin(HUB)]
dx_keys, dx_cnt = vocab(DX, "concept", [c for c in voc_dx.dx_ccs if c not in HUB])
px_keys, px_cnt = vocab(PX, "concept", list(voc_px.px_ccs))
dx_i = pd.Series(np.arange(len(dx_keys)), index=dx_keys); px_i = pd.Series(np.arange(len(px_keys)), index=px_keys)
def keep_report(df, idx, name):
    k = df.concept.isin(idx.index)
    R.setdefault("concept_filter", {})[name] = {"pairs_total": int(len(df)), "pairs_kept": int(k.sum()),
        "unmapped_namespaced_nodes_kept": int(sum(1 for c in idx.index if ":" in c)),
        "unmapped_codes_dropped_rare_in_train": int(df[~k].concept.nunique())}
    return df[k]
DX, PX = keep_report(DX, dx_i, "diagnosis"), keep_report(PX, px_i, "procedure")
PRIM = DX[DX.is_primary.fillna(False).astype(bool)]

# ----- drugs: node key = exact normalised generic; no prefix or fuzzy merging
RX = pd.concat([to_vid(k, S[d]["rx"]).assign(ds=d) for k, d in enumerate(C.DATASETS)], ignore_index=True)
MERGEABLE = {"source_name_v2", "source_generic_name", "verified", "combination"}
RX["node_key"] = np.where(RX.merge_class.isin(list(MERGEABLE)), RX.generic, "hirid:" + RX.generic.fillna(RX.source_name).astype(str))
dr_keys, dr_cnt = vocab(RX, "node_key")
dr_i = pd.Series(np.arange(len(dr_keys)), index=dr_keys)
RXk = RX[RX.node_key.isin(dr_i.index)]
v2names = set(pd.read_csv(f"{C.P2}/vocab_drug_v2.csv", dtype=str).name)
srcs = RXk.groupby("node_key").ds.agg(lambda s: ",".join(sorted(set(s))))
R["drug_nodes"] = {"total": len(dr_keys), "in_v2_vocab": int(sum(k in v2names for k in dr_keys)),
                   "shared_by_2plus_datasets": int((srcs.str.count(",") >= 1).sum()),
                   "hirid_namespaced": int(sum(k.startswith("hirid:") for k in dr_keys))}
# drug mapping table (source product -> node) with provenance
METHOD = {"source_name_v2": ("v2 name normalisation of the prescription drug name", "high"),
          "source_generic_name": ("exact normalised generic name (INSPIRE drug_name)", "high"),
          "verified": ("curated Swiss brand -> generic, exact name equality", "medium"),
          "combination": ("curated Swiss combination product -> combination name, exact equality", "medium"),
          "product_class": ("product class (nutrition/fluid/blood product/mixture), source namespace", "low"),
          "uncertain": ("brand with unverified ingredient/salt, source namespace", "low"),
          "unmapped": ("no generic found, source namespace", "none")}
dmap = (RX.groupby(["ds", "source_name", "merge_class", "node_key"]).agg(visit_pairs=("vid", "size"), visits=("vid", "nunique"))
          .reset_index())
dmap["kept_as_node"] = dmap.node_key.isin(dr_i.index)
dmap["method"] = dmap.merge_class.map(lambda c: METHOD[c][0]); dmap["confidence"] = dmap.merge_class.map(lambda c: METHOD[c][1])
dmap["merged_with_other_dataset"] = dmap.node_key.map(srcs).fillna("").str.contains(",")

# ----- ATC evidence: v2 node -> ATC-5 (PyHealth NDC->ATC majority, external/maps/iv_v2node_atc5.csv); INSPIRE record ATC (train rows)
atc_rows = []
iv = pd.read_csv(f"{C.EXT}/maps/iv_v2node_atc5.csv", dtype={"atc5": str})
for n, a in zip(iv.name, iv.atc5):
    if n in dr_i.index and isinstance(a, str): atc_rows.append((n, a, "MIMIC NDC->ATC (PyHealth CrossMap), majority over NDCs"))
ins = RXk[(RXk.ds == "inspire") & TR[RXk.vid.values] & RXk.atc_src.notna()]
for n, a in ins.groupby("node_key").atc_src.agg(lambda s: s.mode().iloc[0]).items():
    atc_rows.append((n, str(a), "INSPIRE medication record ATC code, modal over train rows"))
ATC0 = pd.DataFrame(atc_rows, columns=["node_key", "atc", "source"])
# agreement where a drug node has ATC evidence from both MIMIC (crosswalk) and INSPIRE (record), BEFORE de-duplication
mi = ATC0[ATC0.source.str.startswith("MIMIC")].set_index("node_key").atc; isp = ATC0[ATC0.source.str.startswith("INSPIRE")].set_index("node_key").atc
bk = mi.index.intersection(isp.index)
R["atc_cross_source_agreement"] = {"drug_nodes_with_mimic_and_inspire_atc": int(len(bk)),
    "same_atc5_pct": round(100 * float((mi[bk].str[:7] == isp[bk].str[:7]).mean()), 1) if len(bk) else None,
    "same_atc4_pct": round(100 * float((mi[bk].str[:5] == isp[bk].str[:5]).mean()), 1) if len(bk) else None,
    "same_atc3_pct": round(100 * float((mi[bk].str[:4] == isp[bk].str[:4]).mean()), 1) if len(bk) else None}
ATC = ATC0.drop_duplicates(["node_key", "atc"])
ing = ATC[ATC.atc.str.len() == 7]; ing_keys = sorted(ing.atc.unique()); ing_i = pd.Series(np.arange(len(ing_keys)), index=ing_keys)
cls = ATC[ATC.atc.str.len() >= 4].assign(c=lambda x: x.atc.str[:4]); cls_keys = sorted(cls.c.unique()); cls_i = pd.Series(np.arange(len(cls_keys)), index=cls_keys)
try:
    from pyhealth.medcode import InnerMap
    _atc = InnerMap.load("ATC"); atcname = lambda c: str(_atc.lookup(c)).lower()
except Exception:
    atcname = lambda c: f"ATC {c}"
def safe(f, c, fb):
    try: return f(c)
    except Exception: return fb

# ----- lab states: thresholds = MIMIC-IV labevents reference range, median over TRAIN admissions (stage 1)
ref = S["mimic4"]["rep"]["lab_ref_ranges_train"]; LABN, thr = [], {}
for n in LAB16:
    r = ref.get(n) or {}; st = FST["labs"][n]
    for side, t in (("low", r.get("ref_lower")), ("high", r.get("ref_upper"))):
        if t is None or not (st["lo"] < t < st["hi"]):                 # threshold must be resolvable after v2 clipping
            thr[f"{n}_{side}"] = {"threshold": t, "used": False, "reason": "no range" if t is None else "outside v2 clip bounds"}; continue
        LABN.append((n, side)); thr[f"{n}_{side}"] = {"threshold": t, "used": True}
lab_i = {k: i for i, k in enumerate(LABN)}
X = np.concatenate([S[d]["x"] for d in C.DATASETS]).astype(np.float32)
OBS = np.concatenate([S[d]["obs"] for d in C.DATASETS])
lv, lc = [], []
for j, (n, side) in enumerate(LABN):
    s = FST["labs"][n]; z = X[:, NAMES.index(f"lab_{n}")]; miss = X[:, NAMES.index(f"lab_{n}_missing")] > 0.5
    raw = z * s["sd"] + s["mu"]; t = thr[f"{n}_{side}"]["threshold"]
    hit = ~miss & ((raw < t) if side == "low" else (raw > t)); lv.append(np.nonzero(hit)[0]); lc.append(np.full(hit.sum(), j))
LAB = pd.DataFrame({"vid": np.concatenate(lv), "c": np.concatenate(lc)})

# ----- groups
DXG = DX[DX.concept.isin(set(voc_dx.dx_ccs))].assign(g=lambda x: x.concept.map(lambda c: chapter(c, DX_CH))).dropna(subset=["g"])[["vid", "g"]].astype(int).drop_duplicates()
PXG = PX[PX.concept.isin(set(voc_px.px_ccs))].assign(g=lambda x: x.concept.map(lambda c: chapter(c, PX_CH))).dropna(subset=["g"])[["vid", "g"]].astype(int).drop_duplicates()
hv = VIS[VIS.ds == "hirid"]
araw = [int(a) if pd.notna(a) and int(a) in APACHE_UNI else (int(b) if pd.notna(b) and int(b) in APACHE_UNI else None)
        for a, b in zip(hv.apache2, hv.apache4)]
APV = pd.DataFrame({"vid": hv.vid.values, "raw": araw}).dropna(); APV["g"] = APV.raw.astype(int).map(APACHE_UNI)
ap_keys = sorted(APACHE_NAME); ap_i = {g: i for i, g in enumerate(ap_keys)}
dxg_keys, pxg_keys = sorted(DX_CH_NAME), sorted(PX_CH_NAME); dxg_i = {g: i for i, g in enumerate(dxg_keys)}; pxg_i = {g: i for i, g in enumerate(pxg_keys)}

# ===================================================================================== labels, masks, reasons
L = pd.DataFrame({"vid": VIS.vid.values})
has_next = np.r_[subj[1:] == subj[:-1], False]
def reason(ds, mask, have, kind):
    r = np.where(mask, "eligible", "not eligible (v2 rule)").astype(object)
    if kind in ("mort", "readm", "readm_unplanned"): r[~has_next & ~mask] = "no next admission in this dataset (label unknown, not negative)"
    if kind == "drug": r[~mask & ~VIS.elig2.fillna(False).astype(bool).values] = "visit lacks diagnosis or drug records"
    r[(VIS.ds == "hirid").values] = {"mort": "HiRID: stays cannot be linked to a person; no next admission",
                                     "readm": "HiRID: stays cannot be linked to a person; no next admission",
                                     "readm_unplanned": "HiRID: stays cannot be linked to a person; no next admission",
                                     "los": "HiRID: no hospital admission/discharge times (ICU stays only) -> see icu_los",
                                     "drug": "HiRID: no patient with >= 2 linked visits; no ATC drug labels"}.get(kind, r[(VIS.ds == "hirid").values])
    return r
num = lambda c: pd.to_numeric(VIS[c], errors="coerce").astype("Int64")
L["m_mort"] = L["m_readm"] = VIS.m_mr.fillna(False).astype(bool).values
L["y_mort"] = num("y_mort").where(L.m_mort); L["y_readm"] = num("y_readm").where(L.m_readm)
L["m_readm_unplanned"] = L.m_readm & VIS.next_planned.notna().values
L["y_readm_unplanned"] = num("y_readm_unplanned").where(L.m_readm_unplanned)
L["m_los"] = VIS.m_los.fillna(False).astype(bool).values & num("y_los").notna().values; L["y_los"] = num("y_los").where(L.m_los)
icu = pd.to_numeric(VIS.get("icu_los_days"), errors="coerce").values
dd = np.floor(np.nan_to_num(icu)); cl = np.select([dd < 1, dd <= 7, dd <= 14], [0, dd, 8], default=9)
L["m_icu_los"] = (VIS.ds == "hirid").values & ~np.isnan(icu)
L["y_icu_los"] = pd.Series(cl).where(L.m_icu_los).astype("Int64")
L["icu_los_days"] = icu
L["m_icu_los_24h"] = L.m_icu_los & (np.nan_to_num(icu) > 1.0)          # still in the ICU at the 24 h prediction time
L["y_icu_los_24h"] = L.y_icu_los.where(L.m_icu_los_24h)
L["m_readm15_disch"] = VIS.m_readm15_disch.fillna(False).astype(bool).values
L["y_readm15_disch"] = num("y_readm15_disch").where(L.m_readm15_disch)
L["r_readm15_disch"] = VIS.r_readm15_disch.astype(str).values
# --- how much does the returner-only definition hide? (eligible = elig2 & discharged alive)
q = []
alive = pd.to_numeric(VIS.expire_current, errors="coerce").eq(0).values; el = VIS.elig2.fillna(False).astype(bool).values & alive
for d in ["mimic4", "mimic3", "inspire"]:
    m = el & (VIS.ds == d).values; ret = m & has_next
    row = {"dataset": d, "eligible_discharged_alive": int(m.sum()), "with_next_admission (returner cohort)": int(ret.sum()),
           "masked_by_returner_rule_pct": round(100 * (1 - ret.sum() / max(m.sum(), 1)), 1),
           "readm_admit15_pos_pct_among_returners": round(100 * float(pd.to_numeric(VIS.y_readm[ret], errors="coerce").mean()), 2)}
    if d == "mimic4":
        md = L.m_readm15_disch.values & m
        row.update({"readm15_disch_labelled": int(md.sum()), "readm15_disch_pos_pct": round(100 * float(L.y_readm15_disch[md].astype(float).mean()), 2),
                    "readm15_disch_positives_that_are_readm_admit15_positives_pct":
                        round(100 * float((pd.to_numeric(VIS.y_readm, errors="coerce").values[md & (L.y_readm15_disch.fillna(0).values == 1)] == 1).mean()), 1),
                    "readm_admit15_positives_not_positive_under_disch_def":
                        int(((pd.to_numeric(VIS.y_readm, errors="coerce").values == 1) & m & ~(L.y_readm15_disch.fillna(-1).values == 1)).sum())})
    q.append(row)
R["readmission_cohorts"] = q
L["current_visit_death"] = pd.to_numeric(VIS.expire_current, errors="coerce").astype("Int64")   # cohort definition only, NEVER an input
L["icu_los_capped_28d"] = VIS["icu_los_capped_28d"].astype("boolean").fillna(False).astype(bool).values
DL = pd.concat([to_vid(k, S[d]["dl"]) for k, d in enumerate(C.DATASETS)], ignore_index=True)[["vid", "atc4"]].drop_duplicates()
mdrug0 = VIS.m_drug.fillna(False).astype(bool).values
lc_ = DL[DL.vid.isin(set(np.nonzero(mdrug0 & TR)[0]))].groupby("atc4").vid.nunique()
dvocab = sorted(lc_[lc_ >= C.MIN_TRAIN_VISITS_LABEL].index)
DL = DL[DL.atc4.isin(set(dvocab)) & DL.vid.isin(set(np.nonzero(mdrug0 | VIS.core_drug.fillna(False).astype(bool).values)[0]))]
L["m_drug"] = mdrug0 & L.vid.isin(set(DL.vid)).values
for c in ["core_mr", "core_los", "core_drug"]: L[c] = VIS[c].fillna(False).astype(bool).values
L["core_drug"] &= L.vid.isin(set(DL.vid)).values
for t, m in [("mort", "m_mort"), ("readm", "m_readm"), ("readm_unplanned", "m_readm_unplanned"), ("los", "m_los"), ("drug", "m_drug")]:
    L[f"r_{t}"] = reason(VIS.ds.values, L[m].values, None, t)
L["r_icu_los_24h"] = np.where(L.m_icu_los_24h, "eligible (in ICU at 24 h)", np.where(L.m_icu_los, "ICU stay <= 24 h (outcome known before the prediction time)", "not built for this dataset (proposed HiRID-only task)"))
L["r_icu_los"] = np.where(L.m_icu_los, "eligible (ICU LoS proxy)", np.where(VIS.ds == "hirid", "no observations", "not built for this dataset (proposed HiRID-only task)"))
for t in ["mort", "readm", "readm_unplanned", "los", "icu_los", "icu_los_24h", "readm15_disch"]:
    assert L.loc[~L[f"m_{t}"], f"y_{t}"].isna().all(), f"label present where masked: {t}"
    assert L.loc[L[f"m_{t}"], f"y_{t}"].notna().all(), f"label missing where eligible: {t}"
assert not (L.m_mort & ~has_next).any(), "mortality/readmission label without a next admission"

# ===================================================================================== features
TRN = np.zeros((N, 128), np.float32); off = 0
fo = torch.load(f"{C.P2}/transe_foldin_leakfree.pt", weights_only=False); cf1 = torch.load(f"{C.P}/concept_feats.pt", weights_only=False)
v1dx = pd.Series(np.arange(len(voc_dx)), index=voc_dx.dx_ccs.values); v1px = pd.Series(np.arange(len(voc_px)), index=voc_px.px_ccs.values)
for k, d in enumerate(C.DATASETS):
    n = len(S[d]["v"])
    if S[d]["tr"] is not None: TRN[off:off + n] = S[d]["tr"]
    else:            # MIMIC-IV: TransE fold-in with the v2 leak-free relation vectors (as external/build_external.py)
        num_ = torch.zeros(n, 128); deg = torch.zeros(n)
        for pr_, ct, et, idx in [(DX, "diagnosis", "diagnosed", v1dx), (PX, "procedure", "treated", v1px)]:
            q = pr_[(pr_.ds == d) & pr_.concept.isin(idx.index)]
            u = torch.tensor(q.vid.values - off); w = torch.tensor(idx[q.concept].values)
            num_.index_add_(0, u, cf1[ct].float()[w] - fo["rel"][et]); deg.index_add_(0, u, torch.ones(len(u)))
        t = torch.nn.functional.normalize(num_ / deg.clamp(min=1).unsqueeze(1), dim=1); t[deg == 0] = 0; TRN[off:off + n] = t.numpy()
    off += n
AVAIL = {"mimic4": (1, 1, 1), "mimic3": (1, 1, 1), "inspire": (1, 1, 1), "hirid": (0, 0, 0)}
ex_names = [f"ds={d}" for d in C.DATASETS] + ["avail_admission_info", "avail_dx_codes", "avail_history"]
EX = np.zeros((N, len(ex_names)), np.float32)
for k, d in enumerate(C.DATASETS):
    m = VIS.ds_id.values == k; EX[m, k] = 1; EX[m, 4:7] = AVAIL[d]
XF = np.concatenate([X, EX], 1); FN = NAMES + ex_names
GROUPS = {"demographics": ["age", "male"], "admission": [n for n in FN if n.startswith(("adm_type=", "adm_loc="))],
          "current_codes": ["log_n_dx", "log_n_px", "has_px"],
          "history": ["log_days_since_prev", "first_visit", "log_n_prev_visits", "log_visits_prev_365d", "log_prev_los"],
          "current_labs": [n for n in FN if n.startswith("lab_") or n == "no_labs"], "dataset_and_availability": ex_names}
assert sorted(sum(GROUPS.values(), [])) == sorted(FN), "feature group partition incomplete"
assert np.isfinite(XF).all() and np.isfinite(TRN).all()

# ===================================================================================== graph
log("graph")
NN = {"visit": N, "diagnosis": len(dx_keys), "procedure": len(px_keys), "drug": len(dr_keys), "drug_ingredient": len(ing_keys),
      "drug_class": len(cls_keys), "lab": len(LABN), "dx_group": len(dxg_keys), "px_group": len(pxg_keys), "apache_group": len(ap_keys)}
T_ = lambda x: torch.as_tensor(np.asarray(x), dtype=torch.int64)
data, W, CONF, REL = {}, {}, {}, {}
def member(rel, rrel, ctype, v, c, conf=None, note=""):
    m = TR[v]
    data[("visit", rel, ctype)] = (T_(v[m]), T_(c[m])); data[(ctype, rrel, "visit")] = (T_(c), T_(v))
    REL[rel] = {"src": "visit", "dst": ctype, "kind": "membership", "built_from": "TRAIN visits only", "note": note}
    REL[rrel] = {"src": ctype, "dst": "visit", "kind": "membership", "built_from": "all visits (held-out visits only receive)", "note": note}
    if conf is not None: CONF[("visit", rel, ctype)] = conf[m]; CONF[(ctype, rrel, "visit")] = conf
conf_of = {"official_crosswalk": 1.0, "category_unique": 1.0}
def edges_with_conf(df):
    """one edge per (visit, concept); confidence = best mapping confidence among the source codes behind it"""
    c = np.where(df.confidence.isin(list(conf_of)), 1.0, pd.to_numeric(df.get("purity", pd.Series(1.0, index=df.index)), errors="coerce").fillna(1.0))
    e = df[["vid", "concept"]].assign(conf=c.astype(np.float32)).groupby(["vid", "concept"], as_index=False).conf.max()
    return e
DXe, PXe = edges_with_conf(DX), edges_with_conf(PX)
member("diagnosed", "diagnosed_in", "diagnosis", DXe.vid.values, dx_i[DXe.concept].values, DXe.conf.values)
member("treated", "treated_in", "procedure", PXe.vid.values, px_i[PXe.concept].values, PXe.conf.values)
RXp = RXk[["vid", "node_key"]].drop_duplicates()
member("prescribed", "prescribed_in", "drug", RXp.vid.values, dr_i[RXp.node_key].values, note="target visit's own edges are hidden by the loader")
member("has_lab", "lab_in", "lab", LAB.vid.values, LAB.c.values, note="abnormal last lab value of the visit")
member("in_dxgroup", "dxgroup_in", "dx_group", DXG.vid.values, DXG.g.map(dxg_i).values)
member("in_pxgroup", "pxgroup_in", "px_group", PXG.vid.values, PXG.g.map(pxg_i).values)
member("in_apache", "apache_in", "apache_group", APV.vid.values.astype(int), APV.g.map(ap_i).values, note="HiRID only; first recorded APACHE group")
PRIM = PRIM[["vid", "concept"]].drop_duplicates()
data[("diagnosis", "primary_in", "visit")] = (T_(dx_i[PRIM.concept].values), T_(PRIM.vid.values))
REL["primary_in"] = {"src": "diagnosis", "dst": "visit", "kind": "membership", "built_from": "all visits (MIMIC seq_num = 1)"}
nx = np.nonzero(has_next)[0]; data[("visit", "next_visit", "visit")] = (T_(nx), T_(nx + 1))
REL["next_visit"] = {"src": "visit", "dst": "visit", "kind": "temporal", "built_from": "consecutive admissions of one patient (source patient id)"}
def onto(s_, rel, t_, rrel, a, b, note):
    data[(s_, rel, t_)] = (T_(a), T_(b)); data[(t_, rrel, s_)] = (T_(b), T_(a))
    REL[rel] = {"src": s_, "dst": t_, "kind": "ontology", "built_from": note}; REL[rrel] = {"src": t_, "dst": s_, "kind": "ontology", "built_from": note}
dg = [(i, dxg_i[chapter(c, DX_CH)]) for c, i in dx_i.items() if ":" not in c and chapter(c, DX_CH)]
onto("diagnosis", "dx_is_a", "dx_group", "dxgroup_has", [a for a, _ in dg], [b for _, b in dg], "AHRQ CCS multi-level 1 chapter ranges")
pg = [(i, pxg_i[chapter(c, PX_CH)]) for c, i in px_i.items() if ":" not in c and chapter(c, PX_CH)]
onto("procedure", "px_is_a", "px_group", "pxgroup_has", [a for a, _ in pg], [b for _, b in pg], "AHRQ CCS procedure multi-level 1 chapter ranges")
ie = ing[ing.node_key.isin(dr_i.index)]; onto("drug", "has_ingredient", "drug_ingredient", "ingredient_of", dr_i[ie.node_key].values, ing_i[ie.atc].values, "ATC level 5 (see drug_atc.parquet sources)")
ce = cls[cls.node_key.isin(dr_i.index)].drop_duplicates(["node_key", "c"]); onto("drug", "in_class", "drug_class", "class_has", dr_i[ce.node_key].values, cls_i[ce.c].values, "ATC level 3")
ab = [(ap_i[g], dxg_i[c]) for g, c in APACHE_DX_BRIDGE.items()]; onto("apache_group", "apache_dx_bridge", "dx_group", "dx_bridge_apache", [a for a, _ in ab], [b for _, b in ab], "curated organ-system correspondence (MAPPINGS.md), confidence low")
pb = [(ap_i[g], pxg_i[c]) for g, c in APACHE_PX_BRIDGE.items()]; onto("apache_group", "apache_px_bridge", "px_group", "px_bridge_apache", [a for a, _ in pb], [b for _, b in pb], "curated organ-system correspondence (MAPPINGS.md), confidence low")
# NPMI co-occurrence on TRAIN visits
Ntr = int(TR.sum())
def incid(v, c, n): return sp.csr_matrix((np.ones(len(v), np.float32), (v, c)), shape=(N, n))[TR]
I = {"d": incid(DXe.vid.values, dx_i[DXe.concept].values, NN["diagnosis"]), "p": incid(PXe.vid.values, px_i[PXe.concept].values, NN["procedure"]),
     "r": incid(RXp.vid.values, dr_i[RXp.node_key].values, NN["drug"]), "l": incid(LAB.vid.values, LAB.c.values, NN["lab"])}
for k in I: I[k].data[:] = 1.0
def npmi(A, B, same):
    Cm = (A.T @ B).tocoo(); ca = np.asarray(A.sum(0)).ravel(); cb = np.asarray(B.sum(0)).ravel(); r, c, n = Cm.row, Cm.col, Cm.data
    if same: k = r < c; r, c, n = r[k], c[k], n[k]
    pab, pa, pb = n / Ntr, ca[r] / Ntr, cb[c] / Ntr
    with np.errstate(divide="ignore", invalid="ignore"): s = np.log(pab / (pa * pb)) / (-np.log(pab))
    s = np.where(pab >= 1.0, 1.0, s); keep = (s >= C.NPMI_TAU) & (n >= C.NPMI_KAPPA)
    return r[keep], c[keep], s[keep].astype(np.float32)
TY = {"d": "diagnosis", "p": "procedure", "r": "drug", "l": "lab"}; NMc = {"d": "diag", "p": "proc", "r": "drug", "l": "lab"}
npmi_counts = {}
for a, b in [("d", "d"), ("p", "p"), ("r", "r"), ("l", "l"), ("d", "p"), ("d", "r"), ("p", "r"), ("d", "l"), ("p", "l"), ("r", "l")]:
    r, c, s = npmi(I[a], I[b], a == b)
    if a == b:
        e = (TY[a], f"co_{NMc[a]}", TY[a]); data[e] = (T_(np.r_[r, c]), T_(np.r_[c, r])); W[e] = np.r_[s, s]; REL[e[1]] = {"src": TY[a], "dst": TY[a]}
    else:
        e1, e2 = (TY[a], f"co_{NMc[a]}_{NMc[b]}", TY[b]), (TY[b], f"co_{NMc[b]}_{NMc[a]}", TY[a])
        data[e1] = (T_(r), T_(c)); data[e2] = (T_(c), T_(r)); W[e1] = W[e2] = s
        REL[e1[1]] = {"src": TY[a], "dst": TY[b]}; REL[e2[1]] = {"src": TY[b], "dst": TY[a]}
    npmi_counts[f"{a}{b}"] = int(len(s))
for e in W: REL[e[1]].update({"kind": "co-occurrence", "built_from": f"NPMI over TRAIN visits (tau={C.NPMI_TAU}, kappa={C.NPMI_KAPPA})", "edge_weight": "w = NPMI"})
g = dgl.heterograph(data, num_nodes_dict=NN)
for e, w in W.items(): g.edges[e].data["w"] = torch.as_tensor(w, dtype=torch.float32)
for e, w in CONF.items(): g.edges[e].data["conf"] = torch.as_tensor(w, dtype=torch.float32)
g.nodes["visit"].data["t_rel_days"] = torch.tensor(pd.to_numeric(VIS.t_admit, errors="coerce").fillna(0).values, dtype=torch.float32)
for c_, v_ in [("t_admit", VIS.t_admit), ("t_disch", VIS.t_disch)]:     # float64: cutoff comparisons must be exact
    g.nodes["visit"].data[c_] = torch.tensor(pd.to_numeric(v_, errors="coerce").fillna(0).values, dtype=torch.float64)
g.nodes["visit"].data["visit_idx"] = torch.tensor(VIS.visit_idx.values, dtype=torch.int64)
g.nodes["visit"].data["last_vid"] = torch.tensor(VIS.last_vid.values, dtype=torch.int64)
g.nodes["visit"].data["ds"] = torch.tensor(VIS.ds_id.values, dtype=torch.int64)
g.nodes["visit"].data["is_train"] = torch.tensor(TR)

# ===================================================================================== task views
CONCEPT_RELS = sorted(r for r, m in REL.items() if m.get("kind") == "membership")
DRUG_RELS = ["prescribed", "prescribed_in"]
ADMIT_SAFE = "demographics, admission type/location, dataset/availability flags, history features computed from earlier admissions, discharged earlier visits"
VIEWS = {
 "mort": {"label": "y_mort", "mask": "m_mort", "status": "existing (v2/paper)", "cutoff": {"base": "t_disch", "offset_days": 0},
          "outcome": "in-hospital death during the NEXT recorded admission of the same patient (returners only, see DATASETS_AND_LABELS.md)",
          "hide_target_relations": DRUG_RELS, "mask_target_feature_groups": [], "notes": "target drug edges hidden as in v2 joint training"},
 "readm": {"label": "y_readm", "mask": "m_readm", "status": "existing (v2/paper): returner-only, admit-to-admit", "cutoff": {"base": "t_disch", "offset_days": 0},
           "outcome": "next RECORDED admission starts < 15 whole days after this admission STARTS; defined only for visits that have a next admission",
           "hide_target_relations": DRUG_RELS, "mask_target_feature_groups": []},
 "readm_unplanned": {"label": "y_readm_unplanned", "mask": "m_readm_unplanned", "status": "PROPOSED (separate, returner-only)", "cutoff": {"base": "t_disch", "offset_days": 0},
                     "outcome": "readm = 1 and the next admission is not planned/elective", "hide_target_relations": DRUG_RELS, "mask_target_feature_groups": []},
 "readm15_disch": {"label": "y_readm15_disch", "mask": "m_readm15_disch", "status": "PROPOSED (separate, MIMIC-IV only)", "cutoff": {"base": "t_disch", "offset_days": 0},
                   "outcome": "any hospital admission starting within 15 d after THIS discharge, over eligible admissions discharged alive with verified follow-up",
                   "hide_target_relations": DRUG_RELS, "mask_target_feature_groups": []},
 "los": {"label": "y_los", "mask": "m_los", "status": "existing (v2/paper) = RETROSPECTIVE benchmark", "alias_of": None, "cutoff": {"base": "t_disch", "offset_days": 0},
         "outcome": "hospital LoS class 0 (<1 d), 1..7, 8 (8-14 d), 9 (>14 d)", "hide_target_relations": DRUG_RELS, "mask_target_feature_groups": [],
         "notes": "uses whole-admission codes and last labs (discharge-time information): a retrospective classification, NOT an admission-time prediction"},
 "drug": {"label": "drug_labels.parquet", "mask": "m_drug", "status": "existing (v2/paper)", "cutoff": {"base": "t_disch", "offset_days": 0},
          "outcome": "set of ATC-4 classes given during this admission", "hide_target_relations": DRUG_RELS, "mask_target_feature_groups": []},
 "los_admit": {"label": "y_los", "mask": "m_los", "status": "PROPOSED (separate, prospective)", "cutoff": {"base": "t_admit", "offset_days": 0},
               "outcome": "hospital LoS class predicted AT ADMISSION", "hide_target_relations": CONCEPT_RELS,
               "mask_target_feature_groups": ["current_codes", "current_labs", "transe"], "mask_if_prev_overlaps": ["log_prev_los"],
               "allowed_target_inputs": ADMIT_SAFE,
               "excluded_target_inputs": "all current-admission codes, procedures, drugs, labs, lab states, groups (diagnosis codes are assigned at discharge), TransE of current codes, previous-visit LoS when that visit was not discharged before this admission, any visit not discharged by the admission time"},
 "icu_los": {"label": "y_icu_los", "mask": "m_icu_los", "status": "PROPOSED (separate, HiRID) = RETROSPECTIVE", "cutoff": {"base": "t_disch", "offset_days": 0},
             "outcome": "ICU LoS class from the last-observation proxy", "hide_target_relations": DRUG_RELS, "mask_target_feature_groups": [],
             "notes": "last labs over the whole ICU stay: retrospective"},
 "icu_los_24h": {"label": "y_icu_los_24h", "mask": "m_icu_los_24h", "status": "PROPOSED (separate, HiRID, prospective at 24 h)", "cutoff": {"base": "t_admit", "offset_days": 1.0},
                 "outcome": "total ICU LoS class, predicted 24 h after ICU admission, for stays still in the ICU at 24 h",
                 "hide_target_relations": [r for r in CONCEPT_RELS if r not in ("in_apache", "apache_in")],
                 "mask_target_feature_groups": ["current_codes", "current_labs", "transe"], "apache_max_hours": 24.0,
                 "allowed_target_inputs": "age, sex, dataset flags, APACHE group only if first recorded <= 24 h after ICU admission",
                 "excluded_target_inputs": "whole-stay labs and lab states, drugs (stay-level edges have no time), APACHE recorded after 24 h"},
}
ALIASES = {"los_discharge_retrospective": "los", "readm_returner_admit15": "readm", "icu_los_retrospective": "icu_los"}
GLOBAL_RULES = {"history": "only earlier visits of the same patient with t_disch(history) <= cutoff(target)",
                "future_visits": "out-edges (visit -> concept) of every same-patient visit after the target are excluded at sampling time",
                "held_out": "visit -> concept edges exist only for TRAIN visits; val/test/excluded visits never send into shared nodes",
                "multi_task_batches": "a batch serving several tasks uses the union of their hidden relations / feature masks and the earliest cutoff",
                "batching": "at most ONE target per patient per batch (enforced by TaskBatcher.make; use PatientDisjointBatches). Exclusions are batch-global, so two same-patient targets in one batch would hide the later target's legitimate past"}

# ===================================================================================== export
os.makedirs(f"{OUT}/mappings", exist_ok=True); os.makedirs(f"{OUT}/reports", exist_ok=True)
dgl.save_graphs(f"{OUT}/graph.bin", [g])
vcols = ["vid", "ds", "ds_id", "subject", "hadm_id", "split", "visit_idx", "last_vid", "t_admit", "t_disch", "t_disch_raw", "disch_before_admit", "subgroup", "next_planned"]
Vout = VIS[vcols].copy(); Vout["next_planned"] = Vout.next_planned.astype("boolean"); Vout["subgroup"] = Vout.subgroup.astype(str)
Vout["patient_era"] = VIS.get("patient_era").astype(str); Vout["apache_raw"] = pd.array([None] * N, dtype="Int64")
Vout.loc[APV.vid.values.astype(int), "apache_raw"] = APV.raw.astype(int).values
Vout["mimic3_status"] = VIS.get("mimic3_status").astype(str)
Vout["eval_primary"] = (Vout.ds != "mimic3").values & (Vout.split != "excluded_overlap").values   # MIMIC-III never primary independent evaluation
Vout["apache_hours"] = pd.to_numeric(VIS.get("apache_hours_after_admission"), errors="coerce").astype(float).values
Vout.to_parquet(f"{OUT}/visits.parquet", index=False)
L.to_parquet(f"{OUT}/labels.parquet", index=False)
DL.to_parquet(f"{OUT}/drug_labels.parquet", index=False); json.dump(dvocab, open(f"{OUT}/drug_vocab.json", "w"))
torch.save({"x": torch.from_numpy(XF), "names": FN, "observed": torch.from_numpy(np.concatenate([OBS, np.ones((N, len(ex_names)), bool)], 1)),
            "transe": torch.from_numpy(TRN), "groups": GROUPS}, f"{OUT}/features.pt")
from pyhealth.medcode import InnerMap
ccsn = {"dx": voc_dx.set_index("dx_ccs").text.to_dict(), "px": voc_px.set_index("px_ccs").text.to_dict()}
_IM = {}
def icd_text(c):
    sysn, code = c.split(":", 1)
    m = {"ICD9CM": "ICD9CM", "ICD10CM": "ICD10CM", "ICD10CM3": "ICD10CM", "ICD9PCS": "ICD9PROC", "ICD10PCS": "ICD10PROC", "ICD10PCS5": "ICD10PROC"}.get(sysn)
    if m and m not in _IM: _IM[m] = safe(InnerMap.load, m, None)
    return safe(lambda x: str(_IM[m].lookup(x)), code, f"{sysn} code {code}") if m and _IM.get(m) else f"{sysn} code {code}"
dtext = pd.read_csv(f"{C.P2}/vocab_drug_v2.csv", dtype=str).set_index("name").text.to_dict()
rows = []
add = lambda t, keys, txt, src, prov: rows.extend({"ntype": t, "index": i, "key": str(k), "text": txt(k), "source": src(k), "provenance": prov(k)} for i, k in enumerate(keys))
add("diagnosis", dx_keys, lambda k: ccsn["dx"].get(k) or icd_text(k), lambda k: "CCS" if ":" not in k else "source namespace",
    lambda k: "AHRQ CCS single-level" if ":" not in k else f"unmapped code kept (>= {C.MIN_TRAIN_VISITS_CONCEPT} train visits)")
add("procedure", px_keys, lambda k: ccsn["px"].get(k) or icd_text(k), lambda k: "CCS" if ":" not in k else "source namespace",
    lambda k: "AHRQ CCS procedure single-level" if ":" not in k else f"unmapped code kept (>= {C.MIN_TRAIN_VISITS_CONCEPT} train visits)")
add("drug", dr_keys, lambda k: (dtext.get(k) or k.replace("hirid:", "")), lambda k: srcs.get(k, ""),
    lambda k: "HiRID product, not merged" if k.startswith("hirid:") else "exact normalised generic name")
add("drug_ingredient", ing_keys, lambda k: safe(atcname, k, f"ATC {k}"), lambda k: "ATC", lambda k: "WHO ATC level 5")
add("drug_class", cls_keys, lambda k: safe(atcname, k, f"ATC {k}"), lambda k: "ATC", lambda k: "WHO ATC level 3")
add("lab", LABN, lambda k: f"{'low' if k[1] == 'low' else 'high'} {LAB_TEXT[k[0]]}", lambda k: "v2 labs", lambda k: f"MIMIC-IV reference range ({k[1]}) = {thr[f'{k[0]}_{k[1]}']['threshold']}")
add("dx_group", dxg_keys, lambda k: DX_CH_NAME[k], lambda k: "CCS", lambda k: "AHRQ CCS multi-level 1")
add("px_group", pxg_keys, lambda k: PX_CH_NAME[k], lambda k: "CCS", lambda k: "AHRQ CCS procedure multi-level 1")
add("apache_group", ap_keys, lambda k: f"ICU admission group: {APACHE_NAME[k]}", lambda k: "HiRID", lambda k: "HiRID-ICU-Benchmark unified APACHE group")
CON = pd.DataFrame(rows); assert all((CON.ntype == t).sum() == n for t, n in NN.items() if t != "visit")
CON.to_parquet(f"{OUT}/concepts.parquet", index=False)
for name, df in [("dx", DX), ("px", PX)]:
    m = (df.groupby(["ds", "code_system", "source_code", "concept", "method", "confidence"]).agg(visit_pairs=("vid", "size"), visits=("vid", "nunique")).reset_index())
    m.to_parquet(f"{OUT}/mappings/{name}_map.parquet", index=False)
dmap.to_parquet(f"{OUT}/mappings/drug_map.parquet", index=False); ATC.to_parquet(f"{OUT}/mappings/drug_atc.parquet", index=False)
pd.DataFrame([{"apache_group": g, "name": APACHE_NAME[g], "dx_chapter": APACHE_DX_BRIDGE.get(g), "px_chapter": APACHE_PX_BRIDGE.get(g)} for g in ap_keys]
             ).to_csv(f"{OUT}/mappings/apache_bridge.csv", index=False)
C.dump({"relations": REL, "canonical_etypes": [list(c) for c in g.canonical_etypes], "nodes": NN}, f"{OUT}/relations.json")
C.dump({"views": VIEWS, "aliases": ALIASES, "global_rules": GLOBAL_RULES, "feature_groups": GROUPS}, f"{OUT}/task_views.json")
C.dump({"lab_state_thresholds": thr, "lab_threshold_source": "median ref_range_lower/upper in MIMIC-IV hosp/labevents over TRAIN admissions",
        "feature_scaling": "v2 statistics fitted on MIMIC-IV TRAIN visits (processed/v2/feat_stats_v2.json); applied unchanged to every dataset",
        "transe": "v2 leak-free TransE relation vectors (trained on MIMIC-IV train edges); fold-in for every visit",
        "npmi": {"tau": C.NPMI_TAU, "kappa": C.NPMI_KAPPA, "visits": "TRAIN", "edges_kept": npmi_counts},
        "concept_min_train_visits": C.MIN_TRAIN_VISITS_CONCEPT, "drug_label_min_train_visits": C.MIN_TRAIN_VISITS_LABEL,
        "drug_label_classes": len(dvocab), "prefix_min_purity": C.PREFIX_MIN_PURITY,
        "embedding_fit": "concept_embed_v3.py: SapBERT on concept TEXT only + PCA fitted on concept texts (no patient data)"}, f"{OUT}/preprocessing.json")
R.update({"nodes": NN, "edges": {f"{s}-{e}->{d}": int(g.num_edges((s, e, d))) for s, e, d in g.canonical_etypes},
          "drug_atc": {"ingredients": len(ing_keys), "classes": len(cls_keys),
                       "drug_nodes_with_class_pct": round(100 * ce.node_key.nunique() / len(dr_keys), 1)},
          "lab_states": len(LABN), "apache_coverage_pct": round(100 * len(APV) / max(len(hv), 1), 2)})
C.dump(R, f"{OUT}/reports/build_report.json")
C.dump({"stage": "build_graph_v3", "args": vars(args), "seed": C.SEED, "code": C.code_version(), "out": OUT,
        "inputs": {d: f"{ST}/{d}" for d in C.DATASETS}}, f"{OUT}/manifest_build.json")
log("nodes", NN, "| relations", len(g.canonical_etypes), "| drug labels", len(dvocab)); log("DONE stage 2 ->", OUT)
