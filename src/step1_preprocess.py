"""
Step 1 - MiGHT-EHR preprocessing (MIMIC-IV 3.1)
Outputs (in ~/lpes/mightehr/processed):
  visits.parquet      one row per admission (+ time, prev/next links, eligibility flags)
  dx_ccs.parquet      unique (hadm_id, dx_ccs)       -> 'diagnosed' edges
  px_ccs.parquet      unique (hadm_id, px_ccs)       -> 'treated' edges
  rx_ndc.parquet      unique (hadm_id, ndc)          -> 'prescribed' edges
  vocab_dx.csv / vocab_px.csv / vocab_rx.csv         code -> text (for ClinicalBERT)
  step1_summary.json
"""
import os, json, time
import numpy as np, pandas as pd
from pyhealth.medcode import CrossMap, InnerMap

# ----------------------------- config -----------------------------
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr") + "")
H    = f"{BASE}/dataset/mimic-iv-3.1/hosp"
OUT  = f"{BASE}/processed"
os.makedirs(OUT, exist_ok=True)
KEEP_NDC_ZERO = True     # faithful = True (paper's 6,588 drugs include NDC '0'); clean = False

def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)

summary = {}

# ----------------------------- 1. admissions -----------------------------
log("1. admissions + patients")
adm = pd.read_csv(f"{H}/admissions.csv.gz",
                  usecols=["subject_id", "hadm_id", "admittime", "dischtime", "deathtime",
                           "admission_type", "discharge_location", "hospital_expire_flag"],
                  parse_dates=["admittime", "dischtime", "deathtime"])
pat = pd.read_csv(f"{H}/patients.csv.gz",
                  usecols=["subject_id", "gender", "anchor_age", "anchor_year", "dod"],
                  parse_dates=["dod"])
adm = adm.merge(pat, on="subject_id", how="left")

adm = adm.sort_values(["subject_id", "admittime", "hadm_id"]).reset_index(drop=True)
g = adm.groupby("subject_id")
adm["visit_idx"]      = g.cumcount()
adm["n_visits"]       = g.hadm_id.transform("size")
adm["prev_hadm_id"]   = g.hadm_id.shift(1).astype("Int64")
adm["next_hadm_id"]   = g.hadm_id.shift(-1).astype("Int64")
adm["next_admittime"] = g.admittime.shift(-1)
adm["next_expire"]    = g.hospital_expire_flag.shift(-1)

# time encodings
tmin, tmax = adm.admittime.min(), adm.admittime.max()
adm["t_global"]   = (adm.admittime - tmin) / (tmax - tmin)            # paper (Def. 2)
first             = g.admittime.transform("min")
adm["t_rel_days"] = (adm.admittime - first).dt.total_seconds() / 86400  # ours (per patient)
adm["los_days"]   = (adm.dischtime - adm.admittime).dt.total_seconds() / 86400

summary["n_visits"]   = int(len(adm))
summary["n_patients"] = int(adm.subject_id.nunique())
log(f"   visits={len(adm):,} patients={adm.subject_id.nunique():,}")

# ----------------------------- helper: map codes -----------------------------
def map_codes(df, cmaps):
    """df has icd_version, icd_code -> adds 'ccs'. cmaps = {9: CrossMap, 10: CrossMap}"""
    uniq = df[["icd_version", "icd_code"]].drop_duplicates().reset_index(drop=True)
    out, multi = [], 0
    for v, c in zip(uniq.icd_version, uniq.icd_code):
        try:
            r = cmaps[v].map(c)
        except Exception:
            r = []
        if len(r) > 1:
            multi += 1
        out.append(r[0] if len(r) else None)
    uniq["ccs"] = out
    n_un = int(uniq.ccs.isna().sum())
    df = df.merge(uniq, on=["icd_version", "icd_code"], how="left")
    row_un = int(df.ccs.isna().sum())
    return df, dict(unique_codes=len(uniq), unmapped_codes=n_un,
                    unmapped_rows=row_un, multi_mapped_codes=multi)

# ----------------------------- 2. diagnoses -----------------------------
log("2. diagnoses -> CCSCM")
dx = pd.read_csv(f"{H}/diagnoses_icd.csv.gz", usecols=["hadm_id", "icd_code", "icd_version"],
                 dtype={"icd_code": str, "icd_version": int})
dx["icd_code"] = dx.icd_code.str.strip()
dx, st = map_codes(dx, {9: CrossMap.load("ICD9CM", "CCSCM"), 10: CrossMap.load("ICD10CM", "CCSCM")})
summary["dx_map"] = st
log("  ", st)
dx_ccs = dx.dropna(subset=["ccs"])[["hadm_id", "ccs"]].drop_duplicates().rename(columns={"ccs": "dx_ccs"})
summary["dx_n_ccs"] = int(dx_ccs.dx_ccs.nunique())
summary["dx_pairs"] = int(len(dx_ccs))
log(f"   CCS categories={dx_ccs.dx_ccs.nunique()} (paper 280) | pairs={len(dx_ccs):,} (paper 5,410,351)"
    f" | per visit={len(dx_ccs)/len(adm):.2f} (paper 9.91)")
dx_ccs.to_parquet(f"{OUT}/dx_ccs.parquet", index=False)
del dx

# ----------------------------- 3. procedures -----------------------------
log("3. procedures -> CCSPROC")
px = pd.read_csv(f"{H}/procedures_icd.csv.gz", usecols=["hadm_id", "icd_code", "icd_version"],
                 dtype={"icd_code": str, "icd_version": int})
px["icd_code"] = px.icd_code.str.strip()
px, st = map_codes(px, {9: CrossMap.load("ICD9PROC", "CCSPROC"), 10: CrossMap.load("ICD10PROC", "CCSPROC")})
summary["px_map"] = st
log("  ", st)
px_ccs = px.dropna(subset=["ccs"])[["hadm_id", "ccs"]].drop_duplicates().rename(columns={"ccs": "px_ccs"})
summary["px_n_ccs"] = int(px_ccs.px_ccs.nunique())
summary["px_pairs"] = int(len(px_ccs))
log(f"   CCS categories={px_ccs.px_ccs.nunique()} (paper 231) | pairs={len(px_ccs):,} (paper 681,516)"
    f" | per visit={len(px_ccs)/len(adm):.2f} (paper 1.25)")
px_ccs.to_parquet(f"{OUT}/px_ccs.parquet", index=False)
del px

# ----------------------------- 4. prescriptions -----------------------------
log("4. prescriptions (NDC)")
rx = pd.read_csv(f"{H}/prescriptions.csv.gz", usecols=["hadm_id", "drug", "ndc"],
                 dtype={"ndc": str, "drug": str})
rx = rx[rx.ndc.notna()].copy()
rx["ndc"] = rx.ndc.str.strip()

pairs_all  = rx[["hadm_id", "ndc"]].drop_duplicates()
pairs_no0  = pairs_all[pairs_all.ndc != "0"]
log(f"   pairs WITH '0'={len(pairs_all):,} | WITHOUT '0'={len(pairs_no0):,} (paper 11,853,298)")
summary["rx_pairs_with0"] = int(len(pairs_all))
summary["rx_pairs_no0"]   = int(len(pairs_no0))

# text for each NDC = its most frequent drug name
rx["drug"] = rx.drug.fillna("").str.strip()
name_cnt = rx.groupby(["ndc", "drug"]).size().reset_index(name="n")
name_cnt = name_cnt.sort_values(["ndc", "n"], ascending=[True, False]).drop_duplicates("ndc")
vocab_rx = name_cnt[["ndc", "drug"]].rename(columns={"drug": "text"})
del rx, name_cnt

rx_ndc = pairs_all if KEEP_NDC_ZERO else pairs_no0
if not KEEP_NDC_ZERO:
    vocab_rx = vocab_rx[vocab_rx.ndc != "0"]
vocab_rx = vocab_rx[vocab_rx.ndc.isin(rx_ndc.ndc.unique())]
summary["rx_n_ndc"] = int(rx_ndc.ndc.nunique())
log(f"   drug nodes={rx_ndc.ndc.nunique():,} (paper 6,588) | per visit={len(rx_ndc)/len(adm):.2f} (paper 21.71)")
log(f"   text of NDC '0' = {vocab_rx.loc[vocab_rx.ndc=='0','text'].tolist()}")
rx_ndc.to_parquet(f"{OUT}/rx_ndc.parquet", index=False)

# ----------------------------- 5. concept vocab text -----------------------------
log("5. CCS names")
ccscm, ccsproc = InnerMap.load("CCSCM"), InnerMap.load("CCSPROC")
def name_of(imap, c):
    try:
        return imap.lookup(c)
    except Exception:
        return f"code {c}"
vocab_dx = pd.DataFrame({"dx_ccs": sorted(dx_ccs.dx_ccs.unique(), key=lambda x: int(x))})
vocab_dx["text"] = [name_of(ccscm, c) for c in vocab_dx.dx_ccs]
vocab_px = pd.DataFrame({"px_ccs": sorted(px_ccs.px_ccs.unique(), key=lambda x: int(x))})
vocab_px["text"] = [name_of(ccsproc, c) for c in vocab_px.px_ccs]
vocab_dx.to_csv(f"{OUT}/vocab_dx.csv", index=False)
vocab_px.to_csv(f"{OUT}/vocab_px.csv", index=False)
vocab_rx.to_csv(f"{OUT}/vocab_rx.csv", index=False)
print(vocab_dx.head(5).to_string(index=False))
print(vocab_px.head(5).to_string(index=False))
print(vocab_rx.head(5).to_string(index=False))

# ----------------------------- 6. eligibility flags + task preview -----------------------------
log("6. eligibility (PyHealth rule: current visit has dx & px & rx)")
adm["has_dx"] = adm.hadm_id.isin(set(dx_ccs.hadm_id))
adm["has_px"] = adm.hadm_id.isin(set(px_ccs.hadm_id))
adm["has_rx"] = adm.hadm_id.isin(set(rx_ndc.hadm_id))
adm["eligible"] = adm.has_dx & adm.has_px & adm.has_rx

n_los  = int(adm.eligible.sum())
n_next = int((adm.eligible & adm.next_hadm_id.notna()).sum())
elig_per_pat = adm[adm.eligible].groupby("subject_id").size()
n_drug = int(elig_per_pat[elig_per_pat >= 2].sum())
summary.update(task_preview=dict(los=n_los, mort_readm=n_next, drugrec=n_drug))
log(f"   LoS obs={n_los:,} (paper 277,438)")
log(f"   Mort/Readm obs (eligible & ANY next visit)={n_next:,} (paper 160,388)")
log(f"   DrugRec obs (eligible visits of patients with >=2 eligible)={n_drug:,} (paper 187,224)")

adm.to_parquet(f"{OUT}/visits.parquet", index=False)
with open(f"{OUT}/step1_summary.json", "w") as f:
    json.dump(summary, f, indent=2, default=str)
log("DONE ->", OUT)
