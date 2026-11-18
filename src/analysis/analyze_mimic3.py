"""MIMIC-III 1.4 analysis: does it fit the models trained on MIMIC-IV?  (CPU, ~5-10 min)
   python analyze_mimic3.py [--skip_iv_labs] [--skip_notes]"""
import os, sys, time, argparse, numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from pyhealth.medcode import CrossMap

ap = argparse.ArgumentParser(); ap.add_argument("--skip_iv_labs", action="store_true"); ap.add_argument("--skip_notes", action="store_true")
args = ap.parse_args()
S = f"{BASE}/dataset/mimic-iii-1.4"
rd = lambda n, **k: pd.read_csv(f"{S}/{n}.csv.gz", **k)
T0 = time.time(); R = ref()

sec("0. A FEW ROWS OF EACH MAIN TABLE")
for n, kw in [("ADMISSIONS", {}), ("PATIENTS", {}), ("DIAGNOSES_ICD", {"dtype": {"ICD9_CODE": str}}),
              ("PROCEDURES_ICD", {"dtype": {"ICD9_CODE": str}}), ("ICUSTAYS", {}),
              ("PRESCRIPTIONS", {"usecols": ["SUBJECT_ID", "HADM_ID", "STARTDATE", "DRUG", "DRUG_NAME_GENERIC", "NDC", "ROUTE"], "dtype": {"NDC": str}}),
              ("LABEVENTS", {}), ("D_LABITEMS", {})]:
    peek(rd(n, nrows=3, **kw), n)

sec("1. COHORT, VISITS AND TASK LABELS (paper definitions, as in step1/step2)")
adm = rd("ADMISSIONS", parse_dates=["ADMITTIME", "DISCHTIME"]).rename(columns=str.lower)
pat = rd("PATIENTS").rename(columns=str.lower)
adm = adm.sort_values(["subject_id", "admittime", "hadm_id"]).reset_index(drop=True)
g = adm.groupby("subject_id")
adm["next_admit"] = g.admittime.shift(-1); adm["next_expire"] = g.hospital_expire_flag.shift(-1)
adm["los_days"] = (adm.dischtime - adm.admittime).dt.total_seconds() / 86400
nv = g.size()
dist(nv.clip(upper=6).replace(6, "6+").astype(str), "admissions per patient")
dob = pd.to_datetime(pat.set_index("subject_id").dob, errors="coerce")
a_dob = dob.reindex(adm.subject_id).values
age = adm.admittime.dt.year.values - pd.DatetimeIndex(a_dob).year.values
adm["age"] = np.clip(age, 0, 91)
dist(pd.cut(adm.age, [-1, 0, 17, 44, 64, 89, 200], labels=["newborn(0)", "1-17", "18-44", "45-64", "65-89", "90+"]), "age at admission")
dist(adm.admission_type, "admission_type")
dist(adm.admission_location, "admission_location")
gap = (adm.next_admit - adm.admittime).dt.days
has_next = adm.next_admit.notna()
d = {"patients": adm.subject_id.nunique(), "visits": len(adm), "pct_patients_2plus": 100 * (nv >= 2).mean(),
     "median_los": adm.los_days.median(), "inhosp_mort": 100 * adm.hospital_expire_flag.mean(),
     "next_mort": 100 * adm.next_expire[has_next].mean(), "readm15": 100 * (gap[has_next] < 15).mean(),
     "los_dist": (100 * los_bucket(adm.los_days).value_counts(normalize=True)).sort_index().round(1)}
compare_rates("MIMIC-III", d, R)
adult = adm.age >= 18
print(f"\nadults only (age >= 18; MIMIC-IV hosp is adults): {adult.sum():,} visits | in-hospital death {100*adm.hospital_expire_flag[adult].mean():.2f}%"
      f" | newborn visits {int((adm.age == 0).sum()):,}")

sec("2. DIAGNOSES AND PROCEDURES -> CCS (is every category one the MIMIC-IV model knows?)")
def ccs(df, cm):
    u = pd.Series(df.icd_code.dropna().unique())
    m = {c: (lambda r: r[0] if r else None)(_safe(cm, c)) for c in u}
    return df.icd_code.map(m)
def _safe(cm, c):
    try: return cm.map(c)
    except Exception: return []
out = {}
for n, cmk, refk in [("DIAGNOSES_ICD", ("ICD9CM", "CCSCM"), "dx_ccs"), ("PROCEDURES_ICD", ("ICD9PROC", "CCSPROC"), "px_ccs")]:
    x = rd(n, usecols=["HADM_ID", "ICD9_CODE"], dtype={"ICD9_CODE": str}).rename(columns={"HADM_ID": "hadm_id", "ICD9_CODE": "icd_code"})
    x["icd_code"] = x.icd_code.str.strip()
    x["ccs"] = ccs(x, CrossMap.load(*cmk))
    pairs = x.dropna(subset=["ccs"])[["hadm_id", "ccs"]].drop_duplicates()
    known = pairs.ccs.isin(R[refk])
    print(f"{n}: rows {len(x):,} | unique codes {x.icd_code.nunique():,} | mapped codes {pct(x.dropna(subset=['ccs']).icd_code.nunique(), x.icd_code.nunique())}"
          f" | CCS categories {pairs.ccs.nunique()} | pairs {len(pairs):,} ({len(pairs)/len(adm):.2f} per visit)"
          f" | pairs whose CCS exists in the MIMIC-IV graph: {pct(known.sum(), len(pairs))}")
    newc = sorted(set(pairs.ccs) - R[refk], key=lambda s: int(s))
    print(f"   CCS categories NOT in the MIMIC-IV vocabulary: {newc[:30]}")
    out[refk] = pairs
has_dx = adm.hadm_id.isin(set(out["dx_ccs"].hadm_id)); has_px = adm.hadm_id.isin(set(out["px_ccs"].hadm_id))

sec("3. PRESCRIPTIONS: drug nodes (v1 NDC, v2 names) and drug labels (ATC-4)")
rx = rd("PRESCRIPTIONS", usecols=["HADM_ID", "DRUG", "NDC"], dtype={"NDC": str, "DRUG": str}).rename(columns=str.lower)
rx["ndc"] = rx.ndc.str.strip()
rxn = rx[rx.ndc.notna()]
p_ndc = rxn[["hadm_id", "ndc"]].drop_duplicates()
print(f"rows {len(rx):,} | rows with NDC {pct(len(rxn), len(rx))} | unique NDC incl. '0' {rxn.ndc.nunique():,} (paper 4,204)"
      f" | visit-NDC pairs {len(p_ndc):,} ({len(p_ndc)/len(adm):.2f} per visit) | NDC '0' in {pct(p_ndc.ndc.eq('0').sum(), p_ndc.hadm_id.nunique())} of visits")
print(f"v1 transfer: visit-NDC pairs whose NDC is a MIMIC-IV drug node: {pct(p_ndc.ndc.isin(R['ndc']).sum(), len(p_ndc))}"
      f" | distinct NDCs known: {pct(len(set(p_ndc.ndc) & R['ndc']), p_ndc.ndc.nunique())}")
rxn2 = rxn[rxn.ndc != "0"].copy(); rxn2["name"] = norm_drug(rxn2.drug)
p_name = rxn2.dropna(subset=["name"])[["hadm_id", "name"]].drop_duplicates()
print(f"v2 transfer: visit-drug-name pairs whose name is a MIMIC-IV v2 drug node: {pct(p_name.name.isin(R['drug_names']).sum(), len(p_name))}"
      f" | distinct names known: {pct(len(set(p_name.name) & R['drug_names']), p_name.name.nunique())}")
cx = CrossMap.load("NDC", "ATC")
amap = {c: _safe(cx, c) for c in rxn2.ndc.unique()}
atc = pd.DataFrame([(c, a[:5]) for c, al in amap.items() for a in al], columns=["ndc", "atc4"]).drop_duplicates()
per = atc.groupby("ndc").atc4.nunique()
atc_c = atc[atc.ndc.isin(per[per <= 4].index) & ~atc.atc4.isin(BAD_ATC)]
lab_pairs = rxn2[["hadm_id", "ndc"]].drop_duplicates().merge(atc_c, on="ndc")[["hadm_id", "atc4"]].drop_duplicates()
print(f"NDC->ATC: NDCs with an ATC code {pct(sum(len(a) > 0 for a in amap.values()), len(amap))} | cleaned ATC-4 classes {lab_pairs.atc4.nunique()} (paper: 351 uncleaned)"
      f" | label pairs inside MIMIC-IV's {len(R['atc4'])} v2 classes: {pct(lab_pairs.atc4.isin(R['atc4']).sum(), len(lab_pairs))}")
print(f"   ATC-4 classes not predicted by the MIMIC-IV v2 model: {sorted(set(lab_pairs.atc4) - R['atc4'])[:25]}")
has_rx = adm.hadm_id.isin(set(p_ndc.hadm_id)); has_rx2 = adm.hadm_id.isin(set(p_name.hadm_id))

sec("4. TASK COHORTS (paper rule: visit has diagnosis & procedure & prescription)")
elig = has_dx & has_px & has_rx
e_next = elig & adm.next_admit.notna()
ec = adm[elig].groupby("subject_id").size()
n_drug = int(adm[elig].subject_id.map(ec).ge(2).sum())
print(f"visits with dx {pct(has_dx.sum(), len(adm))} | px {pct(has_px.sum(), len(adm))} | rx {pct(has_rx.sum(), len(adm))} | all three {pct(elig.sum(), len(adm))}")
print(f"length of stay {int(elig.sum()):,} (paper 44,407) | mortality/readmission {int(e_next.sum()):,} (paper 9,718) | drug rec. {n_drug:,} (paper 14,142)")
print(f"labels inside the mortality/readmission cohort: next-admission death {100*adm.next_expire[e_next].mean():.2f}% | readmission<15d {100*(gap[e_next] < 15).mean():.2f}%")
e2 = has_dx & has_rx2
print(f"v2 cohort rule (dx & rx, no procedure needed): {int(e2.sum()):,} visits | with next visit {int((e2 & adm.next_admit.notna()).sum()):,}")
print(f"expected leak-free TEST set (10% of patients): ~{int(e_next.sum()*0.1):,} mortality/readmission visits -> "
      f"~{int(e_next.sum()*0.1*adm.next_expire[e_next].mean()):,} deaths: wide confidence intervals")

sec("5. LAB TESTS USED BY v2 (same item ids as MIMIC-IV?)")
dli = rd("D_LABITEMS").set_index("ITEMID")
def lab_stats(path, hadm_col, item_col, val_col, uom_col, chunks):
    acc = {it: [] for it in LABS}; units = {it: {} for it in LABS}; hs = {it: set() for it in LABS}
    for ch in pd.read_csv(path, usecols=[hadm_col, item_col, val_col, uom_col], chunksize=chunks):
        ch = ch[ch[item_col].isin(list(LABS)) & ch[val_col].notna()]
        for it, gch in ch.groupby(item_col):
            acc[it].append(gch[val_col].sample(min(len(gch), 20000), random_state=0).values)
            hs[it].update(gch[hadm_col].dropna().astype("int64").unique())
            for u, c in gch[uom_col].value_counts().items(): units[it][u] = units[it].get(u, 0) + c
    rows = []
    for it, nm in LABS.items():
        v = np.concatenate(acc[it]) if acc[it] else np.array([np.nan])
        u = max(units[it], key=units[it].get) if units[it] else "-"
        rows.append((it, nm, len(hs[it]), np.nanpercentile(v, 5), np.nanmedian(v), np.nanpercentile(v, 95), u))
    return pd.DataFrame(rows, columns=["itemid", "lab", "admissions", "p5", "median", "p95", "unit"])
t3 = lab_stats(f"{S}/LABEVENTS.csv.gz", "HADM_ID", "ITEMID", "VALUENUM", "VALUEUOM", 5_000_000)
t3.insert(2, "MIMIC-III label", [dli.LABEL.get(i, "MISSING") for i in t3.itemid])
t3["coverage"] = (100 * t3.admissions / len(adm)).round(1).astype(str) + "%"
ref_path = f"{BASE}/logs/iv_lab_ref.csv"
if not args.skip_iv_labs and not os.path.exists(ref_path):
    print("computing MIMIC-IV lab reference (streams MIMIC-IV labevents, ~3-4 min) ...", flush=True)
    t4 = lab_stats(f"{BASE}/dataset/mimic-iv-3.1/hosp/labevents.csv.gz", "hadm_id", "itemid", "valuenum", "valueuom", 10_000_000)
    t4.to_csv(ref_path, index=False)
if os.path.exists(ref_path):
    t4 = pd.read_csv(ref_path).set_index("itemid")
    t3["IV median"] = t3.itemid.map(t4["median"]); t3["IV unit"] = t3.itemid.map(t4["unit"])
print(t3.round(2).to_string(index=False))

sec("6. v2 VISIT FEATURES: do the categories match the MIMIC-IV one-hot columns?")
fn = R["feat_names"]
for key, col in [("adm_type=", "admission_type"), ("adm_loc=", "admission_location")]:
    known = [f[len(key):] for f in fn if f.startswith(key)]
    vc = adm[col].fillna("NA").value_counts()
    matched = vc[vc.index.isin(known)].sum()
    print(f"{col}: MIMIC-IV columns {known}")
    print(f"   MIMIC-III values {list(vc.index)}")
    print(f"   visits whose value matches a MIMIC-IV column exactly: {pct(matched, len(adm))}  -> needs a mapping table if low")

if not args.skip_notes:
    sec("7. CLINICAL NOTES (NOTEEVENTS; for later NLP use)")
    cats, hs = {}, set()
    for ch in rd("NOTEEVENTS", usecols=["HADM_ID", "CATEGORY"], chunksize=500_000):
        for k, c in ch.CATEGORY.value_counts().items(): cats[k] = cats.get(k, 0) + c
        hs.update(ch.HADM_ID.dropna().astype("int64").unique())
    print(pd.Series(cats).sort_values(ascending=False).to_string())
    print(f"admissions with at least one note: {pct(len(hs & set(adm.hadm_id)), len(adm))}")
print(f"\nanalysis finished in {(time.time()-T0)/60:.1f} min")
