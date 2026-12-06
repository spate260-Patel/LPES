"""After the repo's convert_mimic3.py: keep adult admissions only (age >= 18 at admission and type != NEWBORN).
MIMIC-IV hosp has no newborns, and V2 clips age to 18, so newborn admissions would enter as 18-year-olds.
Filters admissions and every hadm-keyed table in the converted MIMIC-IV-layout folder in place
(the folder is a derived copy, never the original MIMIC-III files). Prints counts only."""
import sys, os, pandas as pd, numpy as np, gzip
D = sys.argv[1]
rd = lambda n, **k: pd.read_csv(f"{D}/{n}.csv.gz", **k)
wr = lambda df, n: df.to_csv(f"{D}/{n}.csv.gz", index=False, compression={"method": "gzip", "compresslevel": 1})
adm = rd("admissions", parse_dates=["admittime"]); pat = rd("patients")
src_pat = pd.read_csv(sys.argv[2], usecols=["SUBJECT_ID", "DOB"], parse_dates=["DOB"]).rename(columns=str.lower)
a = adm.merge(src_pat, on="subject_id", how="left")
age = a.admittime.dt.year - a.dob.dt.year - ((a.admittime.dt.month * 100 + a.admittime.dt.day) < (a.dob.dt.month * 100 + a.dob.dt.day))
keep = (age >= 18) & a.admission_type.ne("NEWBORN")
print(f"admissions {len(adm):,} -> adults {int(keep.sum()):,} (dropped {int((~keep).sum()):,} newborn/child admissions)")
adm = adm[keep.values]; H = set(adm.hadm_id); Sb = set(adm.subject_id)
wr(adm, "admissions")
# anchor_age / anchor_year from the first ADULT admission (convert used the first admission overall)
first = adm.groupby("subject_id").admittime.min()
p2 = src_pat.set_index("subject_id").dob
f = pd.to_datetime(first); d = p2.reindex(first.index)
ag = (f.dt.year - d.dt.year - ((f.dt.month * 100 + f.dt.day) < (d.dt.month * 100 + d.dt.day))).clip(0, 91)
pat = pat[pat.subject_id.isin(Sb)].copy()
pat["anchor_age"] = pat.subject_id.map(ag).astype(int).values; pat["anchor_year"] = pat.subject_id.map(f.dt.year).astype(int).values
wr(pat, "patients"); print(f"patients -> {len(pat):,}")
for n in ["diagnoses_icd", "procedures_icd", "prescriptions"]:
    x = rd(n, dtype={"icd_code": str, "ndc": str}, low_memory=False); n0 = len(x); x = x[x.hadm_id.isin(H)]; wr(x, n); print(f"{n}: {n0:,} -> {len(x):,}")
n0 = n1 = 0; tmp = f"{D}/labevents.tmp.csv.gz"
with gzip.open(tmp, "wt", compresslevel=1) as fh:
    for i, ch in enumerate(pd.read_csv(f"{D}/labevents.csv.gz", chunksize=5_000_000, dtype={"value": str, "valueuom": str, "flag": str})):
        n0 += len(ch); ch = ch[ch.subject_id.isin(Sb) & (ch.hadm_id.isna() | ch.hadm_id.isin(H))]; n1 += len(ch)
        ch.to_csv(fh, index=False, header=(i == 0))
os.replace(tmp, f"{D}/labevents.csv.gz"); print(f"labevents: {n0:,} -> {n1:,}")
open(f"{D}/.adults_only", "w").write("ok")
