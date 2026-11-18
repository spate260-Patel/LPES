"""Convert MIMIC-III 1.4 into the MIMIC-IV 'hosp' file layout our pipeline reads, so steps 1-5,
train.py and src/newmodel run on MIMIC-III unchanged (with MIGHTEHR_BASE pointing to a separate folder).

  python convert_mimic3.py --src ~/lpes/mightehr/dataset/mimic-iii-1.4 \
                           --out ~/lpes/mightehr_m3/dataset/mimic-iv-3.1/hosp

Notes
- All diagnosis/procedure codes get icd_version = 9; codes are read as text so leading zeros survive.
- MIMIC-IV has anchor_age/anchor_year instead of a date of birth: we set anchor_year = year of the
  patient's first admission and anchor_age = age then (0-91; MIMIC-III shifts ages > 89 to ~300).
- Only the columns our code reads are written. Patient rows are never printed, only counts."""
import os, gzip, time, argparse
import numpy as np, pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--src", default=os.path.expanduser("~/lpes/mightehr/dataset/mimic-iii-1.4"))
ap.add_argument("--out", default=os.path.expanduser("~/lpes/mightehr_m3/dataset/mimic-iv-3.1/hosp"))
ap.add_argument("--no_labs", action="store_true")
args = ap.parse_args()
S, O = os.path.expanduser(args.src), os.path.expanduser(args.out)
os.makedirs(O, exist_ok=True)
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
def rd(name, **kw): return pd.read_csv(f"{S}/{name}.csv.gz", **kw)
def wr(df, name):
    df.to_csv(f"{O}/{name}.csv.gz", index=False, compression={"method": "gzip", "compresslevel": 1})
    log(f"   wrote {name}.csv.gz: {len(df):,} rows, columns {list(df.columns)}")
low = lambda df: df.rename(columns=str.lower)

# ---- admissions ----
log("admissions")
adm = low(rd("ADMISSIONS", usecols=["SUBJECT_ID", "HADM_ID", "ADMITTIME", "DISCHTIME", "DEATHTIME", "ADMISSION_TYPE",
                                    "ADMISSION_LOCATION", "DISCHARGE_LOCATION", "HOSPITAL_EXPIRE_FLAG"]))
for c in ["admittime", "dischtime", "deathtime"]:
    adm[c] = pd.to_datetime(adm[c])
wr(adm, "admissions")

# ---- patients: anchor_age / anchor_year from DOB (year arithmetic avoids overflow for shifted DOBs) ----
log("patients")
pat = low(rd("PATIENTS", usecols=["SUBJECT_ID", "GENDER", "DOB", "DOD"]))
dob = pd.to_datetime(pat.dob, errors="coerce")
first = adm.groupby("subject_id").admittime.min().reindex(pat.subject_id).values
first = pd.to_datetime(pd.Series(first))
before_bday = (first.dt.month < dob.dt.month) | ((first.dt.month == dob.dt.month) & (first.dt.day < dob.dt.day))
age = (first.dt.year - dob.dt.year - before_bday.astype(int)).clip(0, 91)
out = pd.DataFrame({"subject_id": pat.subject_id, "gender": pat.gender,
                    "anchor_age": age.fillna(0).astype(int).values, "anchor_year": first.dt.year.values,
                    "dod": pd.to_datetime(pat.dod, errors="coerce").dt.date})
out = out[out.anchor_year.notna()]
out["anchor_year"] = out.anchor_year.astype(int)
wr(out, "patients")
log(f"   ages at first admission: newborn (0) {int((out.anchor_age == 0).sum()):,} | 1-17 {int(out.anchor_age.between(1, 17).sum()):,}"
    f" | 18-89 {int(out.anchor_age.between(18, 89).sum()):,} | 90+ {int((out.anchor_age >= 90).sum()):,}")

# ---- diagnoses / procedures ----
for src, dst in [("DIAGNOSES_ICD", "diagnoses_icd"), ("PROCEDURES_ICD", "procedures_icd")]:
    log(dst)
    d = low(rd(src, usecols=["SUBJECT_ID", "HADM_ID", "SEQ_NUM", "ICD9_CODE"], dtype={"ICD9_CODE": str}))
    d = d.rename(columns={"icd9_code": "icd_code"})
    d["icd_code"] = d.icd_code.str.strip()
    d["seq_num"] = d.seq_num.astype("Int64")
    d["icd_version"] = 9
    wr(d[["subject_id", "hadm_id", "seq_num", "icd_code", "icd_version"]], dst)
    log(f"   unique codes: {d.icd_code.nunique():,} | missing codes: {int(d.icd_code.isna().sum()):,}")
for src, dst in [("D_ICD_DIAGNOSES", "d_icd_diagnoses"), ("D_ICD_PROCEDURES", "d_icd_procedures")]:
    d = low(rd(src, usecols=["ICD9_CODE", "LONG_TITLE"], dtype={"ICD9_CODE": str})).rename(columns={"icd9_code": "icd_code"})
    d["icd_version"] = 9
    wr(d[["icd_code", "icd_version", "long_title"]], dst)

# ---- prescriptions ----
log("prescriptions")
rx = low(rd("PRESCRIPTIONS", usecols=["SUBJECT_ID", "HADM_ID", "STARTDATE", "ENDDATE", "DRUG", "NDC"],
            dtype={"NDC": str, "DRUG": str}))
rx = rx.rename(columns={"startdate": "starttime", "enddate": "stoptime"})
rx["ndc"] = rx.ndc.str.strip()
wr(rx, "prescriptions")
log(f"   unique NDC (incl. '0'): {rx.ndc.nunique():,} | rows without NDC: {int(rx.ndc.isna().sum()):,}")

# ---- labs ----
wr(low(rd("D_LABITEMS", usecols=["ITEMID", "LABEL", "FLUID", "CATEGORY"])), "d_labitems")
if not args.no_labs:
    log("labevents (streamed in chunks)")
    n = 0
    with gzip.open(f"{O}/labevents.csv.gz", "wt", compresslevel=1) as fh:
        for i, ch in enumerate(rd("LABEVENTS", usecols=["SUBJECT_ID", "HADM_ID", "ITEMID", "CHARTTIME", "VALUE",
                                                       "VALUENUM", "VALUEUOM", "FLAG"], chunksize=5_000_000)):
            ch = low(ch); ch["hadm_id"] = ch.hadm_id.astype("Int64")
            ch.to_csv(fh, index=False, header=(i == 0)); n += len(ch)
    log(f"   wrote labevents.csv.gz: {n:,} rows")

print("\nPaper (MiGHT-EHR, MIMIC-III): 46,520 patients | 58,976 visits | 6,984 dx codes | 2,032 px codes | 4,204 NDC")
print(f"Ours:                          {pat.subject_id.nunique():,} patients | {adm.hadm_id.nunique():,} visits")
open(f"{O}/.done", "w").write("ok")
log("DONE ->", O)
