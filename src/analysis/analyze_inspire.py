"""INSPIRE 1.4.2 analysis: can our four tasks and our models be applied?  (CPU, ~3-5 min)
   python analyze_inspire.py"""
import os, sys, time, numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from pyhealth.medcode import CrossMap

S = f"{BASE}/dataset/inspire-1.4.2"
rd = lambda n, **k: pd.read_csv(f"{S}/{n}", **k)
T0 = time.time(); R = ref()
def _safe(cm, c):
    try: return cm.map(c)
    except Exception: return []

sec("0. DATA DICTIONARIES AND A FEW ROWS OF EACH TABLE")
for f in ["department.csv", "icd10_excluded.csv", "parameters.csv"]:
    print(f"-- {f}"); print(rd(f).to_string(index=False))
for f in ["operations.csv.gz", "diagnosis.csv.gz", "medications.csv.gz", "labs.csv.gz", "ward_vitals.csv.gz", "vitals.csv.gz"]:
    peek(rd(f, nrows=3), f)

sec("1. TIME UNITS (all times are 'relative time')")
op = rd("operations.csv.gz")
for c in ["opdate", "admission_time", "discharge_time", "orin_time", "inhosp_death_time"]:
    print(f"{c:18s} min {op[c].min():>12,.0f} | median {op[c].median():>12,.0f} | max {op[c].max():>12,.0f} | missing {pct(op[c].isna().sum(), len(op))}")
los_raw = op.discharge_time - op.admission_time
print("discharge - admission (raw units): quantiles 5/25/50/75/95% =", np.nanpercentile(los_raw, [5, 25, 50, 75, 95]).round(0).tolist())
UNIT = 1440.0 if np.nanmedian(los_raw) > 300 else (24.0 if np.nanmedian(los_raw) > 15 else 1.0)
print(f"-> assuming time is in {'minutes' if UNIT == 1440 else 'hours' if UNIT == 24 else 'days'} (median stay {np.nanmedian(los_raw)/UNIT:.1f} days)")

sec("2. OPERATIONS -> ADMISSIONS (our 'visit' = hospital admission, hadm_id)")
print(f"operations {len(op):,} | patients {op.subject_id.nunique():,} | admissions {op.hadm_id.nunique():,}")
dist(op.groupby("hadm_id").size().clip(upper=4).astype(str).replace("4", "4+"), "operations per admission")
adm = op.sort_values("admission_time").groupby("hadm_id").agg(
    subject_id=("subject_id", "first"), admission_time=("admission_time", "min"), discharge_time=("discharge_time", "max"),
    inhosp_death_time=("inhosp_death_time", "min"), allcause_death_time=("allcause_death_time", "min"),
    age=("age", "min"), sex=("sex", "first"), race=("race", "first"), asa=("asa", "max"), emop=("emop", "max"),
    department=("department", "first"), icu=("icuin_time", lambda s: s.notna().any()), n_ops=("op_id", "size")).reset_index()
adm = adm.sort_values(["subject_id", "admission_time", "hadm_id"]).reset_index(drop=True)
g = adm.groupby("subject_id"); nv = g.size()
dist(nv.clip(upper=6).astype(str).replace("6", "6+"), "admissions per patient")
adm["los_days"] = (adm.discharge_time - adm.admission_time) / UNIT
adm["died"] = adm.inhosp_death_time.notna()
adm["next_admit"] = g.admission_time.shift(-1); adm["next_died"] = g.died.shift(-1)
has_next = adm.next_admit.notna()
gap_days = (adm.next_admit - adm.admission_time) / UNIT
d = {"patients": adm.subject_id.nunique(), "visits": len(adm), "pct_patients_2plus": 100 * (nv >= 2).mean(),
     "median_los": adm.los_days.median(), "inhosp_mort": 100 * adm.died.mean(),
     "next_mort": 100 * adm.next_died[has_next].astype(float).mean(), "readm15": 100 * (gap_days[has_next] < 15).mean(),
     "los_dist": (100 * los_bucket(adm.los_days).value_counts(normalize=True)).sort_index().round(1)}
compare_rates("INSPIRE", d, R)
print(f"\nother outcomes: ICU after surgery {pct(adm.icu.sum(), len(adm))} of admissions | death any time recorded {pct(adm.allcause_death_time.notna().sum(), len(adm))}"
      f" | admissions with a next admission {pct(has_next.sum(), len(adm))}")
dist(pd.cut(adm.age, [-1, 17, 44, 64, 89, 200], labels=["<18", "18-44", "45-64", "65-89", "90+"]), "age")
for c in ["sex", "race", "asa", "emop", "department"]:
    dist(adm[c], c, top=12)
dist(op.antype, "anesthesia type", top=8)

def link(events, tcol="chart_time"):
    """assign each event to the admission of the same patient whose [admission, discharge] window contains it"""
    e = events.dropna(subset=[tcol]).sort_values(tcol)
    a = adm[["subject_id", "hadm_id", "admission_time", "discharge_time"]].sort_values("admission_time")
    m = pd.merge_asof(e, a, left_on=tcol, right_on="admission_time", by="subject_id", direction="backward")
    inside = m.hadm_id.notna() & (m[tcol] <= m.discharge_time)
    m.loc[~inside, "hadm_id"] = np.nan
    return m, inside

sec("3. DIAGNOSES (ICD-10-CM; no admission id -> linked by time)")
dx = rd("diagnosis.csv.gz")
dx["code"] = dx.icd10_cm.astype(str).str.replace(".", "", regex=False).str.strip()
print(f"rows {len(dx):,} | patients {dx.subject_id.nunique():,} | unique codes {dx.code.nunique():,} | code length:",
      dx.code.str.len().value_counts().sort_index().to_dict())
cm = CrossMap.load("ICD10CM", "CCSCM")
u = dx.code.unique(); mp = {c: (lambda r: r[0] if r else None)(_safe(cm, c)) for c in u}
dx["ccs"] = dx.code.map(mp)
print(f"codes mapped to CCS: {pct(sum(v is not None for v in mp.values()), len(mp))} of codes, {pct(dx.ccs.notna().sum(), len(dx))} of rows")
unm = dx[dx.ccs.isna()].code.value_counts().head(10); print("most frequent unmapped codes:", unm.to_dict())
m, inside = link(dx)
print(f"diagnosis rows inside an admission window: {pct(inside.sum(), len(m))} (the rest are outpatient/before/after)")
dxp = m[inside & m.ccs.notna()][["hadm_id", "ccs"]].drop_duplicates()
print(f"admission-CCS pairs {len(dxp):,} ({len(dxp)/len(adm):.2f} per admission; MIMIC-IV 9.91) | CCS categories {dxp.ccs.nunique()}"
      f" | pairs known to the MIMIC-IV graph {pct(dxp.ccs.isin(R['dx_ccs']).sum(), len(dxp))}")
has_dx = adm.hadm_id.isin(set(dxp.hadm_id))

sec("4. PROCEDURES (ICD-10-PCS, one per operation)")
op["pcs"] = op.icd10_pcs.astype(str).str.replace(".", "", regex=False).str.strip()
print(f"unique codes {op.pcs.nunique():,} | code length:", op.pcs.str.len().value_counts().sort_index().to_dict(),
      "| missing", pct(op.icd10_pcs.isna().sum(), len(op)))
cp = CrossMap.load("ICD10PROC", "CCSPROC")
mp = {c: (lambda r: r[0] if r else None)(_safe(cp, c)) for c in op.pcs.unique()}
op["ccs"] = op.pcs.map(mp)
print(f"codes mapped to CCS: {pct(sum(v is not None for v in mp.values()), len(mp))} of codes, {pct(op.ccs.notna().sum(), len(op))} of operations")
print("most frequent unmapped codes:", op[op.ccs.isna()].pcs.value_counts().head(10).to_dict())
pxp = op.dropna(subset=["ccs"])[["hadm_id", "ccs"]].drop_duplicates()
print(f"admission-CCS pairs {len(pxp):,} | categories {pxp.ccs.nunique()} | known to the MIMIC-IV graph {pct(pxp.ccs.isin(R['px_ccs']).sum(), len(pxp))}")
has_px = adm.hadm_id.isin(set(pxp.hadm_id))

sec("5. MEDICATIONS (drug names + WHO ATC codes; linked to admissions by time)")
md = rd("medications.csv.gz")
print(f"rows {len(md):,} | patients {md.subject_id.nunique():,} | unique drug names {md.drug_name.nunique():,} | rows with ATC {pct(md.atc_code.notna().sum(), len(md))}")
dist(md.route, "route", top=6)
m, inside = link(md)
print(f"medication rows inside an admission window: {pct(inside.sum(), len(m))}")
mi = m[inside].copy()
mi["atc4"] = mi.atc_code.astype(str).str[:5].where(mi.atc_code.notna())
ap_ = mi.dropna(subset=["atc4"])[["hadm_id", "atc4"]].drop_duplicates()
ap_ = ap_[~ap_.atc4.isin(BAD_ATC)]
print(f"drug-label pairs (ATC-4) {len(ap_):,} ({ap_.groupby('hadm_id').size().mean():.1f} per admission with drugs; MIMIC-IV ~22 after cleaning)"
      f" | classes {ap_.atc4.nunique()} | pairs inside MIMIC-IV's {len(R['atc4'])} v2 classes {pct(ap_.atc4.isin(R['atc4']).sum(), len(ap_))}")
mi["name"] = norm_drug(mi.drug_name)
npairs = mi.dropna(subset=["name"])[["hadm_id", "name"]].drop_duplicates()
print(f"v2 drug nodes by name: pairs whose name is a MIMIC-IV v2 drug node {pct(npairs.name.isin(R['drug_names']).sum(), len(npairs))}"
      f" | distinct names known {pct(len(set(npairs.name) & R['drug_names']), npairs.name.nunique())}")
print("most frequent drug names (normalized):", npairs.name.value_counts().head(15).to_dict())
has_rx = adm.hadm_id.isin(set(ap_.hadm_id))

sec("6. LABS (by name) vs the 16 MIMIC lab tests")
items, acc, subj = {}, {}, {}
for ch in rd("labs.csv.gz", chunksize=5_000_000):
    for it, gch in ch.dropna(subset=["value"]).groupby("item_name"):
        items[it] = items.get(it, 0) + len(gch); acc.setdefault(it, []).append(gch.value.sample(min(len(gch), 20000), random_state=0).values)
        subj.setdefault(it, set()).update(gch.subject_id.unique())
lt = pd.DataFrame([(it, n, len(subj[it]), *np.nanpercentile(np.concatenate(acc[it]), [5, 50, 95])) for it, n in items.items()],
                  columns=["item_name", "rows", "patients", "p5", "median", "p95"]).sort_values("rows", ascending=False)
ref_path = f"{BASE}/logs/iv_lab_ref.csv"
print(lt.round(2).to_string(index=False))
if os.path.exists(ref_path):
    print("-- MIMIC-IV reference for our 16 labs (median, unit):")
    print(pd.read_csv(ref_path)[["lab", "median", "unit"]].round(2).to_string(index=False))

sec("7. VITALS (item names only)")
for f in ["ward_vitals.csv.gz", "vitals.csv.gz"]:
    cnt = {}
    for ch in rd(f, usecols=["item_name"], chunksize=10_000_000):
        for k, c in ch.item_name.value_counts().items(): cnt[k] = cnt.get(k, 0) + c
    print(f"-- {f}: {len(cnt)} items | rows {sum(cnt.values()):,}"); print(pd.Series(cnt).sort_values(ascending=False).head(30).to_string())

sec("8. TASK COHORTS UNDER OUR RULES")
elig = has_dx & has_px & has_rx
e_next = elig & has_next
ec = adm[elig].groupby("subject_id").size()
print(f"admissions with dx {pct(has_dx.sum(), len(adm))} | px {pct(has_px.sum(), len(adm))} | drugs {pct(has_rx.sum(), len(adm))} | all three {pct(elig.sum(), len(adm))}")
print(f"paper rule -> length of stay {int(elig.sum()):,} | mortality/readmission (needs a next admission) {int(e_next.sum()):,}"
      f" | drug rec. (patients with >= 2 eligible admissions) {int(adm[elig].subject_id.map(ec).ge(2).sum()):,}")
print(f"labels in that cohort: next-admission death {100*adm.next_died[e_next].astype(float).mean():.2f}% | readmission<15d {100*(gap_days[e_next] < 15).mean():.2f}%")
print(f"same-admission alternative -> in-hospital mortality on all {int(elig.sum()):,} eligible admissions: {100*adm.died[elig].mean():.2f}% positive")
print(f"\nanalysis finished in {(time.time()-T0)/60:.1f} min")
