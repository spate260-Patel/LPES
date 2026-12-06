"""MIMIC-III parts (B1, B2) of the repo's src/analysis/mapping_check.py, unchanged logic, without the INSPIRE
sections (INSPIRE is not available in this account). Writes $MIGHTEHR_BASE/external/maps/{mimic3_era.csv,
category_maps.json} as needed by the repo's src/external/build_external.py --data mimic3."""
import os, json, pandas as pd, torch
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr")); M3 = f"{BASE}/dataset/mimic-iii-1.4"
OUT = f"{BASE}/external/maps"; os.makedirs(OUT, exist_ok=True)
icu = pd.read_csv(f"{M3}/ICUSTAYS.csv.gz", usecols=["HADM_ID", "DBSOURCE"])
era = icu.groupby("HADM_ID").DBSOURCE.agg(lambda s: s.iloc[0] if s.nunique() == 1 else "both")
a3 = pd.read_csv(f"{M3}/ADMISSIONS.csv.gz", usecols=["SUBJECT_ID", "HADM_ID", "ADMITTIME", "ADMISSION_TYPE", "HOSPITAL_EXPIRE_FLAG"], parse_dates=["ADMITTIME"])
p3 = pd.read_csv(f"{M3}/PATIENTS.csv.gz", usecols=["SUBJECT_ID", "DOB"], parse_dates=["DOB"]); a3 = a3.merge(p3, on="SUBJECT_ID")
a3["age"] = a3.ADMITTIME.dt.year - a3.DOB.dt.year
a3 = a3[(a3.age >= 18) & (a3.ADMISSION_TYPE != "NEWBORN")].sort_values(["SUBJECT_ID", "ADMITTIME"])
a3["era"] = a3.HADM_ID.map(era).fillna("no ICU stay")
pe = a3.groupby("SUBJECT_ID").era.agg(lambda s: s.iloc[0] if s.nunique() == 1 else "mixed"); a3["patient_era"] = a3.SUBJECT_ID.map(pe)
a3[["HADM_ID", "era", "patient_era"]].to_csv(f"{OUT}/mimic3_era.csv", index=False)
print(a3.groupby("patient_era").agg(patients=("SUBJECT_ID", "nunique"), admissions=("HADM_ID", "size")).to_string())
TYPE = {"EMERGENCY": "EW EMER.", "URGENT": "URGENT", "ELECTIVE": "ELECTIVE"}
LOC = {"EMERGENCY ROOM ADMIT": "EMERGENCY ROOM", "PHYS REFERRAL/NORMAL DELI": "PHYSICIAN REFERRAL", "CLINIC REFERRAL/PREMATURE": "CLINIC REFERRAL",
       "TRANSFER FROM HOSP/EXTRAM": "TRANSFER FROM HOSPITAL", "TRANSFER FROM SKILLED NUR": "TRANSFER FROM SKILLED NURSING FACILITY",
       "** INFO NOT AVAILABLE **": "INFORMATION NOT AVAILABLE", "HMO REFERRAL/SICK": "PHYSICIAN REFERRAL", "TRANSFER FROM OTHER HEALT": "TRANSFER FROM HOSPITAL",
       "TRSF WITHIN THIS FACILITY": "TRANSFER FROM HOSPITAL"}
cols = set(torch.load(f"{BASE}/processed/v2/visit_feats_v2.pt", weights_only=False)["names"])
for k, m in [("adm_type", TYPE), ("adm_loc", LOC)]:
    print(k, "target columns missing from the model:", [v for v in m.values() if f"{k}={v}" not in cols] or "none")
json.dump({"mimic3": {"adm_type": TYPE, "adm_loc": LOC}, "inspire": {}}, open(f"{OUT}/category_maps.json", "w"), indent=1)
print("written", OUT)
