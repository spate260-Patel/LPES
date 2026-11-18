"""Mapping checks before zero-shot testing (CPU, ~10-15 min).  python mapping_check.py
Fixes the problems found by analyze_inspire.py / analyze_mimic3.py and measures how much each fix recovers:
  A1  INSPIRE diagnoses are 3-character ICD-10-CM  -> prefix map to CCS (majority, weighted by MIMIC-IV use)
  A2  INSPIRE procedures are 5-character ICD-10-PCS -> prefix map to CCS-PR (same idea)
  A3  INSPIRE diagnoses have no admission id        -> compare linkage windows
  A4  INSPIRE drug names (Korean formulary)          -> v2 drug node by name, else by WHO ATC-5 code
  A5  INSPIRE cohorts and labels after the fixes; admission-type proxy; age format
  B1  MIMIC-III era (CareVue 2001-08 = before MIMIC-IV; MetaVision 2008-12 = may overlap MIMIC-IV)
  B2  MIMIC-III category mapping to the MIMIC-IV one-hot columns
Writes code-level maps (no patient data) to $MIGHTEHR_BASE/external/maps/."""
import os, sys, time, json, glob, numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from pyhealth.medcode import CrossMap

T0 = time.time(); R = ref()
OUT = f"{BASE}/external/maps"; os.makedirs(OUT, exist_ok=True)
IV = f"{BASE}/dataset/mimic-iv-3.1/hosp"; INS = f"{BASE}/dataset/inspire-1.4.2"; M3 = f"{BASE}/dataset/mimic-iii-1.4"
UNIT = 1440.0   # INSPIRE times are minutes (analyze_inspire.py section 1)

def table_of(cm, src, dst):
    """full source->targets table of a pyhealth CrossMap"""
    for a in ("mapping", "_mapping", "map_dict"):
        m = getattr(cm, a, None)
        if isinstance(m, dict) and len(m):
            return pd.DataFrame([(str(k), str(t)) for k, v in m.items() for t in (v if isinstance(v, (list, tuple, set)) else [v])],
                                columns=["code", "ccs"])
    fs = glob.glob(os.path.expanduser(f"~/.cache/pyhealth/medcode/{src}_to_{dst}.csv"))
    if fs:
        t = pd.read_csv(fs[0], dtype=str); return t.iloc[:, :2].set_axis(["code", "ccs"], axis=1)
    raise RuntimeError(f"cannot list the {src}->{dst} table; attributes: {list(vars(cm))}")

def prefix_map(full, n, weights, name):
    """full: code->ccs table of complete codes; weights: Series code->MIMIC-IV count. Returns prefix->ccs, purity."""
    f = full.copy(); f["code"] = f.code.str.replace(".", "", regex=False).str.upper()
    f["p"] = f.code.str[:n]; f["w"] = 1.0 + f.code.map(weights).fillna(0)
    s = f.groupby(["p", "ccs"]).w.sum().reset_index().sort_values(["p", "w"], ascending=[True, False])
    tot = s.groupby("p").w.sum(); top = s.drop_duplicates("p").set_index("p")
    out = pd.DataFrame({"ccs": top.ccs, "purity": (top.w / tot).round(3), "n_ccs": s.groupby("p").size()})
    direct = f[f.code.str.len() == n].drop_duplicates("code").set_index("code").ccs   # a prefix that is itself a full code keeps its own CCS
    out.loc[direct.index, "ccs"] = direct; out.loc[direct.index, "purity"] = 1.0
    out.index.name = f"prefix{n}"
    print(f"{name}: {len(full):,} complete codes -> {len(out):,} {n}-character prefixes | prefixes whose codes all share one CCS "
          f"{pct((out.n_ccs == 1).sum(), len(out))} | mean purity {out.purity.mean():.2f}")
    return out

# =====================================================================================================
sec("A1. INSPIRE DIAGNOSES: 3-character ICD-10-CM -> CCS")
ivdx = pd.read_csv(f"{IV}/diagnoses_icd.csv.gz", usecols=["icd_code", "icd_version"], dtype={"icd_code": str})
w10 = ivdx[ivdx.icd_version == 10].icd_code.str.strip().value_counts()
dmap = prefix_map(table_of(CrossMap.load("ICD10CM", "CCSCM"), "ICD10CM", "CCSCM"), 3, w10, "ICD-10-CM")
dx = pd.read_csv(f"{INS}/diagnosis.csv.gz")
dx["code"] = dx.icd10_cm.astype(str).str.replace(".", "", regex=False).str.strip().str.upper()
dx["ccs"] = dx.code.map(dmap.ccs); dx["purity"] = dx.code.map(dmap.purity)
print(f"INSPIRE rows mapped: {pct(dx.ccs.notna().sum(), len(dx))} (was 10.2%) | codes mapped {pct(dx[dx.ccs.notna()].code.nunique(), dx.code.nunique())}"
      f" | row-weighted purity {dx.purity.mean():.2f} | rows whose CCS is in the MIMIC-IV graph {pct(dx.ccs.isin(R['dx_ccs']).sum(), len(dx))}")
print("still unmapped:", dx[dx.ccs.isna()].code.value_counts().head(10).to_dict())
top = dx.code.value_counts().head(12).index
print(dmap.loc[[c for c in top if c in dmap.index]].assign(rows=dx.code.value_counts()[[c for c in top if c in dmap.index]]).to_string())
dmap.to_csv(f"{OUT}/icd10cm3_to_ccs.csv")

sec("A2. INSPIRE PROCEDURES: 5-character ICD-10-PCS -> CCS-PR")
ivpx = pd.read_csv(f"{IV}/procedures_icd.csv.gz", usecols=["icd_code", "icd_version"], dtype={"icd_code": str})
w10p = ivpx[ivpx.icd_version == 10].icd_code.str.strip().value_counts()
pmap = prefix_map(table_of(CrossMap.load("ICD10PROC", "CCSPROC"), "ICD10PROC", "CCSPROC"), 5, w10p, "ICD-10-PCS")
op = pd.read_csv(f"{INS}/operations.csv.gz")
op["pcs"] = op.icd10_pcs.astype(str).str.strip().str.upper()
op["ccs"] = op.pcs.map(pmap.ccs); op["purity"] = op.pcs.map(pmap.purity)
print(f"operations mapped: {pct(op.ccs.notna().sum(), len(op))} (was 0.0%) | row-weighted purity {op.purity.mean():.2f}"
      f" | CCS in the MIMIC-IV graph {pct(op.ccs.isin(R['px_ccs']).sum(), len(op))} | categories {op.ccs.nunique()}")
print("still unmapped:", op[op.ccs.isna()].pcs.value_counts().head(10).to_dict())
pmap.to_csv(f"{OUT}/pcs5_to_ccspr.csv")

# admissions (same aggregation as analyze_inspire.py)
adm = op.sort_values("admission_time").groupby("hadm_id").agg(
    subject_id=("subject_id", "first"), admission_time=("admission_time", "min"), discharge_time=("discharge_time", "max"),
    opdate=("opdate", "min"), inhosp_death_time=("inhosp_death_time", "min"), age=("age", "min"), emop=("emop", "max")).reset_index()
adm = adm.sort_values(["subject_id", "admission_time", "hadm_id"]).reset_index(drop=True)
g = adm.groupby("subject_id")
adm["died"] = adm.inhosp_death_time.notna(); adm["next_admit"] = g.admission_time.shift(-1); adm["next_died"] = g.died.shift(-1)
adm["has_next"] = adm.next_admit.notna(); adm["gap_days"] = (adm.next_admit - adm.admission_time) / UNIT
pxp = op.dropna(subset=["ccs"])[["hadm_id", "ccs"]].drop_duplicates()
has_px = adm.hadm_id.isin(set(pxp.hadm_id))

sec("A3. INSPIRE DIAGNOSIS LINKAGE: where do diagnosis times fall, and which window to use")
du = dx.dropna(subset=["ccs"])[["subject_id", "chart_time", "ccs"]].drop_duplicates()
j = du.merge(adm[["subject_id", "hadm_id", "admission_time", "discharge_time"]], on="subject_id")
j["rel_days"] = (j.chart_time - j.admission_time) / UNIT
near = j.assign(a=j.rel_days.abs()).sort_values("a").drop_duplicates(["subject_id", "chart_time", "ccs"])
bins = [-1e9, -365, -90, -30, -7, -1, 0, 1e-9, 1e9]
lab_ = ["<-365d", "-365..-90", "-90..-30", "-30..-7", "-7..-1", "-1..0", "admission day", "after admission"]
print("diagnosis time relative to the NEAREST admission of the same patient (each row once):")
print((100 * pd.cut(near.rel_days, bins, labels=lab_, right=False).value_counts(normalize=True)).reindex(lab_).round(1).to_string())
print(f"diagnosis rows at chart_time 0 exactly: {pct((dx.chart_time == 0).sum(), len(dx))}")
WIN = {}
for W in [0, 7, 30, 90, 365, None]:
    lo = -1e12 if W is None else j.admission_time - W * UNIT
    k = j[(j.chart_time >= lo) & (j.chart_time <= j.discharge_time)][["hadm_id", "ccs"]].drop_duplicates()
    WIN[W] = k
    cov = adm.hadm_id.isin(set(k.hadm_id))
    print(f"window [admission - {('all history' if W is None else f'{W}d'):>11s}, discharge]: admissions with >=1 dx {pct(cov.sum(), len(adm)):>6s}"
          f" | CCS per covered admission {k.groupby('hadm_id').size().mean():5.2f} | categories {k.ccs.nunique()}")

sec("A4. INSPIRE DRUGS -> v2 drug nodes (name, else same WHO ATC-5 code)")
rx = pd.read_csv(f"{IV}/prescriptions.csv.gz", usecols=["drug", "ndc"], dtype={"ndc": str, "drug": str})
rx = rx[rx.ndc.notna() & rx.drug.notna()]; rx["ndc"] = rx.ndc.str.strip(); rx = rx[rx.ndc != "0"]
rx["name"] = norm_drug(rx.drug); rx = rx[rx.name.isin(R["drug_names"])]
nn = rx.groupby(["name", "ndc"]).size().reset_index(name="n"); del rx
cx = CrossMap.load("NDC", "ATC"); am = {}
for c in nn.ndc.unique():
    try: am[c] = [a[:7] for a in cx.map(c) if len(a) >= 7]
    except Exception: am[c] = []
na = pd.DataFrame([(r.name, a, r.n) for r in nn.itertuples() for a in am[r.ndc]], columns=["name", "atc5", "n"])
na = na.groupby(["name", "atc5"]).n.sum().reset_index().sort_values("n", ascending=False)
name_atc = na.drop_duplicates("name")                      # each MIMIC-IV drug node -> its main ATC-5
atc_node = na.drop_duplicates("atc5")[["atc5", "name"]]    # each ATC-5 -> most used MIMIC-IV drug node
print(f"MIMIC-IV v2 drug nodes with an ATC-5 code: {pct(name_atc.name.nunique(), len(R['drug_names']))} | ATC-5 codes covered {len(atc_node):,}")
md = pd.read_csv(f"{INS}/medications.csv.gz", usecols=["drug_name", "atc_code"])
dn = md.groupby(["drug_name", "atc_code"], dropna=False).size().reset_index(name="rows"); del md
dn["name"] = norm_drug(dn.drug_name); dn["atc5"] = dn.atc_code.astype(str).str[:7].where(dn.atc_code.notna())
dn["by_name"] = dn.name.where(dn.name.isin(R["drug_names"]))
dn["by_atc"] = dn.atc5.map(atc_node.set_index("atc5").name)
dn["node"] = dn.by_name.fillna(dn.by_atc)
dn["how"] = np.where(dn.by_name.notna(), "name", np.where(dn.by_atc.notna(), "ATC-5", "none"))
s = dn.groupby("how").rows.sum()
print("INSPIRE medication rows matched to a MIMIC-IV v2 drug node: " + " | ".join(f"{k} {pct(s.get(k, 0), s.sum())}" for k in ["name", "ATC-5", "none"]))
print(f"distinct INSPIRE names: {dn.drug_name.nunique()} | matched {pct(dn[dn.how != 'none'].drug_name.nunique(), dn.drug_name.nunique())}")
print("largest unmatched names:", dn[dn.how == "none"].groupby("drug_name").rows.sum().sort_values(ascending=False).head(12).to_dict())
print("examples matched by ATC-5:", dn[dn.how == "ATC-5"].sort_values("rows", ascending=False).head(8)[["drug_name", "atc5", "by_atc"]].values.tolist())
dn[["drug_name", "atc_code", "node", "how", "rows"]].to_csv(f"{OUT}/inspire_drug_to_v2node.csv", index=False)
name_atc.to_csv(f"{OUT}/iv_v2node_atc5.csv", index=False)

sec("A5. INSPIRE COHORTS AFTER THE FIXES (labels as in the paper; drug labels = ATC-4 of linked medications)")
ma = pd.read_csv(f"{INS}/medications.csv.gz", usecols=["subject_id", "chart_time", "atc_code"]).dropna()
ma = ma.assign(atc4=ma.atc_code.str[:5])[["subject_id", "chart_time", "atc4"]].drop_duplicates()
ma = ma[~ma.atc4.isin(BAD_ATC)].sort_values("chart_time")
a_ = adm[["subject_id", "hadm_id", "admission_time", "discharge_time"]].sort_values("admission_time")
mm = pd.merge_asof(ma, a_, left_on="chart_time", right_on="admission_time", by="subject_id", direction="backward")
mm = mm[mm.hadm_id.notna() & (mm.chart_time <= mm.discharge_time)]
dlp = mm[["hadm_id", "atc4"]].drop_duplicates(); has_rx = adm.hadm_id.isin(set(dlp.hadm_id))
print(f"admissions with drug labels {pct(has_rx.sum(), len(adm))} | labels per admission {dlp.groupby('hadm_id').size().mean():.1f}"
      f" | inside the 501 v2 classes {pct(dlp.atc4.isin(R['atc4']).sum(), len(dlp))}")
rows = []
for W in [0, 30, 365, None]:
    has_dx = adm.hadm_id.isin(set(WIN[W].hadm_id))
    for rule, el in [("v1: dx & px & rx", has_dx & has_px & has_rx), ("v2: dx & rx", has_dx & has_rx)]:
        mr = el & adm.has_next; ec = adm[el].groupby("subject_id").size()
        rows.append(("all history" if W is None else f"{W}d", rule, int(el.sum()), int(mr.sum()),
                     f"{100 * adm.next_died[mr].astype(float).mean():.2f}%", int(adm.next_died[mr].astype(float).sum()),
                     f"{100 * (adm.gap_days[mr] < 15).mean():.2f}%", int(adm[el].subject_id.map(ec).ge(2).sum())))
print(pd.DataFrame(rows, columns=["dx window", "rule", "LoS cohort", "mort/readm cohort", "next death", "deaths", "readm<15d",
                                  "drug-rec cohort"]).to_string(index=False))
same_day = ((adm.opdate - adm.admission_time) / UNIT < 1)
print(f"\nadmission-type proxy: emergency operation {pct(adm.emop.eq(1).sum(), len(adm))} | elective, surgery on admission day "
      f"{pct((~adm.emop.eq(1) & same_day).sum(), len(adm))} | elective, admitted before surgery {pct((~adm.emop.eq(1) & ~same_day).sum(), len(adm))}")
print(f"age values: {adm.age.nunique()} distinct; multiples of 10: {pct((adm.age % 10 == 0).sum(), len(adm))} "
      f"-> {'10-year bins' if (adm.age % 10 == 0).mean() > 0.95 else 'exact years'}; values {sorted(adm.age.dropna().unique().tolist())[:12]}")

# =====================================================================================================
sec("B1. MIMIC-III ERA: CareVue (2001-2008, before MIMIC-IV) vs MetaVision (2008-2012, may also be in MIMIC-IV)")
icu = pd.read_csv(f"{M3}/ICUSTAYS.csv.gz", usecols=["HADM_ID", "DBSOURCE"])
era = icu.groupby("HADM_ID").DBSOURCE.agg(lambda s: s.iloc[0] if s.nunique() == 1 else "both")
a3 = pd.read_csv(f"{M3}/ADMISSIONS.csv.gz", usecols=["SUBJECT_ID", "HADM_ID", "ADMITTIME", "ADMISSION_TYPE", "HOSPITAL_EXPIRE_FLAG"],
                 parse_dates=["ADMITTIME"])
p3 = pd.read_csv(f"{M3}/PATIENTS.csv.gz", usecols=["SUBJECT_ID", "DOB"], parse_dates=["DOB"])
a3 = a3.merge(p3, on="SUBJECT_ID")
a3["age"] = a3.ADMITTIME.dt.year - a3.DOB.dt.year
a3 = a3[(a3.age >= 18) & (a3.ADMISSION_TYPE != "NEWBORN")].sort_values(["SUBJECT_ID", "ADMITTIME"])
g3 = a3.groupby("SUBJECT_ID")
a3["next_admit"] = g3.ADMITTIME.shift(-1); a3["next_died"] = g3.HOSPITAL_EXPIRE_FLAG.shift(-1)
a3["era"] = a3.HADM_ID.map(era).fillna("no ICU stay")
pe = a3.groupby("SUBJECT_ID").era.agg(lambda s: s.iloc[0] if s.nunique() == 1 else "mixed")
a3["patient_era"] = a3.SUBJECT_ID.map(pe)
t = a3.groupby("patient_era").agg(patients=("SUBJECT_ID", "nunique"), admissions=("HADM_ID", "size"),
                                  with_next=("next_admit", lambda s: s.notna().sum()),
                                  next_death=("next_died", lambda s: f"{100 * s.dropna().mean():.1f}%"))
print("adults only (MIMIC-IV has no newborns); era of the patient's ICU stays:"); print(t.to_string())
a3[["HADM_ID", "era", "patient_era"]].to_csv(f"{OUT}/mimic3_era.csv", index=False)   # admission ids only, stays on Sol

sec("B2. MIMIC-III -> MIMIC-IV one-hot categories (used by the zero-shot adapter)")
TYPE = {"EMERGENCY": "EW EMER.", "URGENT": "URGENT", "ELECTIVE": "ELECTIVE"}
LOC = {"EMERGENCY ROOM ADMIT": "EMERGENCY ROOM", "PHYS REFERRAL/NORMAL DELI": "PHYSICIAN REFERRAL",
       "CLINIC REFERRAL/PREMATURE": "CLINIC REFERRAL", "TRANSFER FROM HOSP/EXTRAM": "TRANSFER FROM HOSPITAL",
       "TRANSFER FROM SKILLED NUR": "TRANSFER FROM SKILLED NURSING FACILITY", "** INFO NOT AVAILABLE **": "INFORMATION NOT AVAILABLE",
       "HMO REFERRAL/SICK": "PHYSICIAN REFERRAL", "TRANSFER FROM OTHER HEALT": "TRANSFER FROM HOSPITAL",
       "TRSF WITHIN THIS FACILITY": "TRANSFER FROM HOSPITAL"}
cols = set(R["feat_names"])
for k, m in [("adm_type", TYPE), ("adm_loc", LOC)]:
    bad = [v for v in m.values() if f"{k}={v}" not in cols]
    print(f"{k}: {len(m)} MIMIC-III values -> {len(set(m.values()))} MIMIC-IV columns | target columns missing from the model: {bad or 'none'}")
INSP = {"adm_type": {"emergency operation": "EW EMER.", "elective, surgery on admission day": "SURGICAL SAME DAY ADMISSION",
                     "elective, admitted before surgery": "ELECTIVE"},
        "adm_loc": {"emergency operation": "EMERGENCY ROOM", "elective": "PHYSICIAN REFERRAL"}}
json.dump({"mimic3": {"adm_type": TYPE, "adm_loc": LOC}, "inspire": INSP}, open(f"{OUT}/category_maps.json", "w"), indent=1)
print("INSPIRE proxy:", INSP)
print(f"\nmaps written to {OUT}: " + ", ".join(sorted(os.listdir(OUT))))
print(f"mapping check finished in {(time.time() - T0) / 60:.1f} min")
