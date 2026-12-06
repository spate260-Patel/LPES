"""V3 features and labels on top of an existing V2 preparation (processed/ and processed/v2/ are read, never written).
Writes <out>/ (default $MIGHTEHR_BASE/experiments/readmission_v3/processed/<data>/):

  hist_feats.pt   ADMISSION-TIME features from strictly earlier admissions of the same patient (shared visit input):
                  admissions in the previous 30/90 days, days since previous discharge, this admission is a 15-day
                  (admit-to-admit) / 30-day (discharge-to-admit) return, number of earlier returns, earlier emergency /
                  elective / observation admissions, earlier ICU stays and ICU days, comorbidity flags from earlier
                  admissions' CCS diagnoses, number of distinct earlier CCS diagnoses.
  disch_feats.pt  DISCHARGE-TIME features of the target admission itself (readmission / mortality adapters ONLY;
                  never an input of the shared encoder, the length-of-stay head or the drug head): current length of
                  stay, discharge destination, ICU use in this stay, ward transfers, number of drugs and new drugs vs the
                  previous admission, lab trajectories (first / min / max / last - first / count / hours since the last
                  result) for 8 high-coverage labs, using only results available (storetime, else charttime) by discharge.
  labels_v3.parquet  Track A labels = V2 labels (copied, unchanged); Track B discharge-based readmission:
                  y_rb30 / y_rb15 on alive discharges of the V2 cohort, positive = next admission 0..H days after discharge,
                  negative only with observed follow-up (MIMIC-IV conservative data-end bound) and no out-of-hospital
                  death within H days; masks m_rb30 / m_rb15.
All scaling statistics come from TRAIN visits (V2 patient-level split) only.
  python prep_v3.py --data mimic4
  python prep_v3.py --data mimic3 --icustays <ICUSTAYS.csv.gz> --transfers <TRANSFERS.csv.gz>   (MIMIC-III base)"""
import os, json, time, argparse, re
import numpy as np, pandas as pd, torch
ap = argparse.ArgumentParser()
ap.add_argument("--data", required=True, choices=["mimic4", "mimic3"])
ap.add_argument("--icustays"); ap.add_argument("--transfers"); ap.add_argument("--out")
args = ap.parse_args()
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr")); P = f"{BASE}/processed"; P2 = f"{P}/v2"
H = f"{BASE}/dataset/mimic-iv-3.1/hosp"
OUT = args.out or f"{BASE}/experiments/readmission_v3/processed/{args.data}"; os.makedirs(OUT, exist_ok=True)
if args.data == "mimic4":
    args.icustays = args.icustays or f"{BASE}/dataset/mimic-iv-3.1/icu/icustays.csv.gz"
    args.transfers = args.transfers or f"{H}/transfers.csv.gz"
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
S = {"data": args.data}

v = pd.read_parquet(f"{P}/visits.parquet"); lab2 = pd.read_parquet(f"{P2}/labels_v2.parquet")
assert (v.hadm_id.values == lab2.hadm_id.values).all(), "visits / labels_v2 order mismatch"
V = len(v); split = lab2.split.values; is_tr = split == "train"
pid = pd.factorize(v.subject_id)[0]; first_row = np.arange(V) - v.visit_idx.values
assert (np.diff(pid) >= 0).all() and (v.groupby("subject_id").admittime.apply(lambda s: s.is_monotonic_increasing)).all()
log(f"{args.data}: visits {V:,} | train {is_tr.sum():,}")

def prior_cumsum(x):
    """sum of x over STRICTLY earlier admissions of the same patient (rows sorted by patient, time)"""
    x = np.asarray(x, dtype=np.float64); c = np.cumsum(x); before = np.r_[0.0, c[:-1]]
    base = np.where(first_row > 0, np.r_[0.0, c][first_row], 0.0)
    return before - base
def window_count(days):
    """number of earlier admissions of the same patient that STARTED within `days` before this admission"""
    t = (v.admittime - v.admittime.min()).dt.total_seconds().values / 86400
    key = pid.astype(np.float64) * 1e6 + t
    return np.arange(V) - np.searchsorted(key, key - days, side="left")
F, names = [], []
def add(x, nm): F.append(np.asarray(x, dtype=np.float32).reshape(V, -1)); names.extend(nm if isinstance(nm, list) else [nm])

# ======================================================================= admission-time history features
log("history features")
add(np.log1p(window_count(30)), "h_log_adm_prev_30d"); add(np.log1p(window_count(90)), "h_log_adm_prev_90d")
prev_disch = v.groupby("subject_id").dischtime.shift(1)
dsd = (v.admittime - prev_disch).dt.total_seconds() / 86400
add(np.log1p(dsd.fillna(0).clip(lower=0).values), "h_log_days_since_prev_disch")
prev_adm = v.groupby("subject_id").admittime.shift(1)
is_ret15 = ((v.admittime - prev_adm).dt.days < 15).fillna(False).values          # this admission is a Track-A-type return
is_ret30 = ((dsd >= 0) & (dsd <= 30)).fillna(False).values
add(is_ret15, "h_this_is_return15_admit"); add(is_ret30, "h_this_is_return30_disch")
add(np.log1p(prior_cumsum(is_ret15)), "h_log_n_prior_returns15"); add(np.log1p(prior_cumsum(is_ret30)), "h_log_n_prior_returns30")
at = v.admission_type.fillna("").str.upper()
emer = at.str.contains("EMER") | at.eq("URGENT"); elect = at.isin(["ELECTIVE", "SURGICAL SAME DAY ADMISSION"]); obs = at.str.contains("OBSERVATION")
for nm, m in [("emergency", emer), ("elective", elect), ("observation", obs)]:
    add(np.log1p(prior_cumsum(m.values)), f"h_log_n_prior_{nm}")
icu = pd.read_csv(args.icustays, usecols=lambda c: c.lower() in ("hadm_id", "los")).rename(columns=str.lower)
ic = icu.groupby("hadm_id").agg(n_icu=("los", "size"), icu_days=("los", "sum"))
n_icu = v.hadm_id.map(ic.n_icu).fillna(0).values; icu_days = v.hadm_id.map(ic.icu_days).fillna(0).clip(lower=0).values
add(np.log1p(prior_cumsum(n_icu)), "h_log_n_prior_icu_stays"); add(np.log1p(prior_cumsum(icu_days)), "h_log_prior_icu_days")
prev_had_icu = np.where(v.visit_idx.values > 0, np.r_[0, n_icu[:-1]] > 0, False); add(prev_had_icu, "h_prev_adm_had_icu")
# comorbidities from earlier admissions (CCS diagnosis categories, as mapped by step1; names from vocab_dx.csv)
dx = pd.read_parquet(f"{P}/dx_ccs.parquet"); voc = pd.read_csv(f"{P}/vocab_dx.csv", dtype=str)
GROUPS = {"chf": r"congestive heart failure", "ckd": r"chronic kidney disease", "acute_renal": r"acute and unspecified renal failure",
          "diabetes": r"diabetes mellitus", "copd": r"chronic obstructive pulmonary", "cancer": r"^cancer of|malignan|leukemia|lymphoma|myeloma|chemotherapy",
          "liver": r"liver disease|liver; alcohol", "dementia": r"dementia|delirium", "sepsis": r"septicemia", "pneumonia": r"^pneumonia",
          "cad_ami": r"acute myocardial infarction|coronary atherosclerosis", "stroke": r"acute cerebrovascular", "dysrhythmia": r"cardiac dysrhythmias",
          "alcohol_substance": r"alcohol-related|substance-related", "mood_psych": r"mood disorders|schizophrenia", "fluid_electrolyte": r"fluid and electrolyte"}
vid = pd.Series(np.arange(V), index=v.hadm_id.values); dx = dx[dx.hadm_id.isin(vid.index)]
dx_row = vid[dx.hadm_id].values; txt = voc.set_index("dx_ccs").text.str.lower()
S["comorbidity_ccs"] = {}
for g, rx in GROUPS.items():
    codes = set(txt.index[txt.str.contains(rx, regex=True, na=False)]); S["comorbidity_ccs"][g] = sorted(codes, key=int)
    m = np.zeros(V); m[np.unique(dx_row[dx.dx_ccs.isin(codes).values])] = 1
    add(prior_cumsum(m) > 0, f"h_prior_{g}")
key = pd.DataFrame({"row": dx_row, "c": dx.dx_ccs.values, "p": pid[dx_row]}).sort_values("row").drop_duplicates(["p", "c"])
new_cats = np.bincount(key.row.values, minlength=V)
add(np.log1p(prior_cumsum(new_cats)), "h_log_n_distinct_prior_dx_ccs")
HX = np.concatenate(F, 1); HN = list(names); F, names = [], []
assert np.isfinite(HX).all()
# sanity: a patient's first admission must have all-zero history
assert np.abs(HX[v.visit_idx.values == 0][:, [i for i, n in enumerate(HN) if n not in ("h_this_is_return15_admit", "h_this_is_return30_disch")]]).max() == 0
torch.save({"x": torch.from_numpy(HX), "names": HN}, f"{OUT}/hist_feats.pt"); log(f"   {HX.shape[1]} history features")

# ======================================================================= discharge-time features (target admission)
log("discharge features")
los = ((v.dischtime - v.admittime).dt.total_seconds() / 86400).clip(lower=0).values
add(np.log1p(los), "d_log_los_days"); add(los >= 15, "d_los_ge15"); add((los >= 7) & (los < 15), "d_los_7_15")
DL = {"home": r"^home$", "home_health": r"home health|home with home iv", "snf": r"skilled nursing|^snf$|icf", "rehab": r"rehab",
      "ltac": r"chronic/long term|long term care", "hospice": r"hospice", "ama": r"against", "psych": r"psych", "acute_hosp": r"acute hospital|short term hospital",
      "other_fac": r"other facility|healthcare facility|assisted|cancer/chldrn"}
dloc = v.discharge_location.fillna("").str.lower()
for k, rx in DL.items(): add(dloc.str.contains(rx, regex=True).values, f"d_dest_{k}")
add(dloc.eq("").values, "d_dest_missing")
add(n_icu > 0, "d_icu_this_stay"); add(np.log1p(icu_days), "d_log_icu_days")
tr = pd.read_csv(args.transfers, usecols=lambda c: c.lower() in ("hadm_id", "eventtype", "curr_careunit", "careunit")).rename(columns=str.lower)
tr = tr[tr.eventtype.astype(str).str.lower().eq("transfer")]
add(np.log1p(v.hadm_id.map(tr.groupby("hadm_id").size()).fillna(0).values), "d_log_n_transfers")
rx = pd.read_csv(f"{H}/prescriptions.csv.gz", usecols=["hadm_id", "drug"], dtype={"drug": str}).dropna()
rx["name"] = rx.drug.str.lower().str.replace("*nf*", "", regex=False).str.replace(r"[^a-z0-9]+", " ", regex=True).str.strip()
rx = rx[(rx.name != "") & ~rx.name.str.contains(r"\bflush\b")][["hadm_id", "name"]].drop_duplicates()
rx = rx[rx.hadm_id.isin(vid.index)]; rx["row"] = vid[rx.hadm_id].values
n_drugs = np.bincount(rx.row.values, minlength=V)
prevset = rx.assign(row=rx.row + 1)                                   # drugs of the previous row ...
prevset = prevset[prevset.row < V]; prevset = prevset[pid[prevset.row.values] == pid[prevset.row.values - 1]]
new = rx.merge(prevset, on=["row", "name"], how="left", indicator=True)
n_new = np.bincount(new.row.values[new._merge.values == "left_only"], minlength=V)
add(np.log1p(n_drugs), "d_log_n_drugs"); add(np.log1p(n_new), "d_log_n_new_drugs_vs_prev")
add(np.where(v.visit_idx.values > 0, n_new / np.maximum(n_drugs, 1), 1.0), "d_frac_new_drugs")
# lab trajectories, results available by discharge
LT = {50912: "creatinine", 51006: "bun", 50983: "sodium", 50971: "potassium", 51222: "hemoglobin", 51301: "wbc", 51265: "platelets", 50931: "glucose"}
cols = pd.read_csv(f"{H}/labevents.csv.gz", nrows=0).columns
use = [c for c in ["hadm_id", "itemid", "charttime", "storetime", "valuenum"] if c in cols]
parts = []
for ch in pd.read_csv(f"{H}/labevents.csv.gz", usecols=use, chunksize=10_000_000):
    ch = ch[ch.hadm_id.notna() & ch.itemid.isin(list(LT)) & ch.valuenum.notna()]
    parts.append(ch)
lb = pd.concat(parts); del parts
lb["hadm_id"] = lb.hadm_id.astype("int64"); lb = lb[lb.hadm_id.isin(vid.index)]
lb["t"] = pd.to_datetime(lb.charttime); lb["avail"] = pd.to_datetime(lb.storetime) if "storetime" in lb else lb.t
lb["avail"] = lb.avail.fillna(lb.t); lb["row"] = vid[lb.hadm_id].values
lb = lb[lb.avail <= v.dischtime.values[lb.row.values]]
S["lab_availability_rule"] = "storetime <= dischtime (charttime when storetime missing)" if "storetime" in lb else "charttime <= dischtime"
lb = lb.sort_values(["row", "itemid", "t"])
g = lb.groupby(["row", "itemid"]).valuenum
agg = pd.DataFrame({"first": g.first(), "last": g.last(), "mn": g.min(), "mx": g.max(), "n": g.size(),
                    "tlast": lb.groupby(["row", "itemid"]).avail.max()}).reset_index()
S["lab_norm"] = {}
for it, nm in LT.items():
    a = agg[agg.itemid == it].set_index("row").reindex(np.arange(V)); miss = a["first"].isna().values
    tr_ok = is_tr & ~miss; lo, hi = np.percentile(a["first"].values[tr_ok], [1, 99]); mu = np.clip(a["first"].values[tr_ok], lo, hi).mean()
    sd = np.clip(a["first"].values[tr_ok], lo, hi).std() + 1e-6; S["lab_norm"][nm] = dict(lo=lo, hi=hi, mu=mu, sd=sd)
    z = lambda x: np.where(miss, 0.0, (np.clip(x, lo, hi) - mu) / sd)
    add(z(a["first"].values), f"d_lab_{nm}_first"); add(z(a["mn"].values), f"d_lab_{nm}_min"); add(z(a["mx"].values), f"d_lab_{nm}_max")
    add(np.where(miss, 0.0, (np.clip(a["last"].values, lo, hi) - np.clip(a["first"].values, lo, hi)) / sd), f"d_lab_{nm}_delta")
    add(np.log1p(a["n"].fillna(0).values), f"d_lab_{nm}_log_n")
    hrs = (v.dischtime.values - a["tlast"].values.astype("datetime64[ns]")) / np.timedelta64(1, "h")
    add(np.where(miss, 0.0, np.log1p(np.clip(np.nan_to_num(hrs, nan=0.0), 0, None))), f"d_lab_{nm}_log_hours_before_disch")
    add(miss, f"d_lab_{nm}_missing")
DX = np.concatenate(F, 1).astype(np.float32); DN = list(names)
assert np.isfinite(DX).all()
torch.save({"x": torch.from_numpy(DX), "names": DN}, f"{OUT}/disch_feats.pt"); log(f"   {DX.shape[1]} discharge features")

# ======================================================================= labels
log("labels")
L = lab2.copy()
nadm = v.next_admittime; gap = (nadm - v.dischtime).dt.total_seconds() / 86400
alive = v.hospital_expire_flag.values == 0; base = L.elig2.values & alive
pat = pd.read_csv(f"{H}/patients.csv.gz").rename(columns=str.lower)
dod = pd.to_datetime(v.subject_id.map(pat.set_index("subject_id").dod))
if "anchor_year_group" in pat:
    g0 = v.subject_id.map(pat.set_index("subject_id").anchor_year_group.str[:4].astype(int))
    end = pd.to_datetime((v.anchor_year + 2020 - g0).astype(int).astype(str) + "-01-01")
    S["censoring_rule"] = "negative only if discharge + H days <= Jan 1 of (anchor_year + 2020 - anchor_year_group start)"
else:
    end = pd.Series(pd.NaT, index=v.index); S["censoring_rule"] = "MIMIC-III: no per-patient data-end information; censoring not modelled (limitation)"
for Hd in (15, 30):
    pos = (gap >= 0) & (gap <= Hd)
    died_out = dod.notna() & (dod <= v.dischtime.dt.normalize() + pd.Timedelta(days=Hd)) & ~pos
    cens = end.notna() & (v.dischtime.dt.normalize() + pd.Timedelta(days=Hd) > end) & ~pos
    overlap = gap < 0
    m = base & ~died_out.values & ~cens.values & ~overlap.fillna(False).values
    L[f"m_rb{Hd}"] = m; L[f"y_rb{Hd}"] = pd.Series(pos.astype(int).values).where(m).astype("Int64")
    S[f"B{Hd}"] = {s: dict(n=int((m & (split == s)).sum()), pos=int((pos.values & m & (split == s)).sum())) for s in ["train", "val", "test"]}
    S[f"B{Hd}_excluded"] = dict(died_out_of_hospital=int((base & died_out.values).sum()), possibly_censored=int((base & cens.values).sum()),
                                overlapping=int((base & overlap.fillna(False).values).sum()))
    L[f"m_rb{Hd}_core"] = m & L.core.values
S["A"] = {s: dict(n=int((L.m_mr & (split == s)).sum()), pos=int((L.y_readm.fillna(0).astype(int).values * (L.m_mr & (split == s))).sum())) for s in ["train", "val", "test"]}
L.to_parquet(f"{OUT}/labels_v3.parquet", index=False)
S["hist_features"] = HN; S["disch_features"] = DN
json.dump(S, open(f"{OUT}/prep_v3_summary.json", "w"), indent=1, default=float)
for k in ["A", "B15", "B30"]: log(f"   track {k}: " + " | ".join(f"{s} {d['n']:,} ({100 * d['pos'] / max(d['n'], 1):.2f}% pos)" for s, d in S[k].items()))
log("DONE ->", OUT)
