"""Turn an unseen hospital's data into inputs the MIMIC-IV-trained v2 model can read (CPU).
   python build_external.py --data mimic3     (~15-20 min, ~16 GB RAM)
   python build_external.py --data inspire    (~10-15 min)
Everything follows prep_v2.py; whatever is dataset-specific is mapped onto the MIMIC-IV vocabularies:
  diagnoses/procedures -> CCS (MIMIC-III: ICD-9 directly; INSPIRE: 3-/5-character prefix maps from mapping_check.py)
  drugs -> v2 drug nodes (name; INSPIRE also same ATC-5)   drug labels -> ATC-4 (cleaned as in prep_v2)
  63 visit features scaled with MIMIC-IV TRAIN statistics (feat_stats_v2.json)
  128-d leak-free TransE visit vector by fold-in (transe_foldin_leakfree.pt)
Labels and cohorts use the paper's definitions (next-admission death, readmission < 15 days, LoS classes, ATC-4).
Output: $MIGHTEHR_BASE/external/<data>/ (patient-level, git-ignored; stays on Sol)."""
import os, sys, time, json, argparse, numpy as np, pandas as pd, torch
from pyhealth.medcode import CrossMap
ap = argparse.ArgumentParser(); ap.add_argument("--data", required=True, choices=["mimic3", "inspire"])
ap.add_argument("--dx_window_days", type=float, default=30, help="INSPIRE: diagnoses recorded up to this many days before admission")
args = ap.parse_args()
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr")); P = f"{BASE}/processed"; P2 = f"{P}/v2"
MAPS = f"{BASE}/external/maps"; OUT = f"{BASE}/external/{args.data}"; os.makedirs(OUT, exist_ok=True)
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
def norm_drug(s):
    s = s.astype(str).str.lower().str.replace("*nf*", "", regex=False).str.replace(r"[^a-z0-9]+", " ", regex=True).str.strip()
    return s.where(~s.str.contains(r"\bflush\b", regex=True) & (s != "") & (s != "nan"))
BAD_ATC = ["G01AF", "V04CC", "C05BB"]
LABS = {50912: "creatinine", 50983: "sodium", 50971: "potassium", 50902: "chloride", 50882: "bicarbonate",
        51006: "bun", 50931: "glucose", 51222: "hemoglobin", 51301: "wbc", 51265: "platelets",
        50885: "bilirubin", 50862: "albumin", 50813: "lactate", 51237: "inr", 50960: "magnesium", 50893: "calcium"}
INSPIRE_LABS = {"creatinine": "creatinine", "sodium": "sodium", "potassium": "potassium", "chloride": "chloride",
                "hco3": "bicarbonate", "bun": "bun", "glucose": "glucose", "hb": "hemoglobin", "wbc": "wbc",
                "platelet": "platelets", "total_bilirubin": "bilirubin", "albumin": "albumin", "lacate": "lactate",
                "ptinr": "inr", "calcium": "calcium"}          # no magnesium in INSPIRE -> always 'missing'
ST = json.load(open(f"{P2}/feat_stats_v2.json")); NAMES = ST["feature_names"]
voc_dx = pd.read_csv(f"{P}/vocab_dx.csv", dtype=str); voc_px = pd.read_csv(f"{P}/vocab_px.csv", dtype=str)
voc_rx = pd.read_csv(f"{P2}/vocab_drug_v2.csv", dtype=str)
HUB = set(voc_dx.dx_ccs[voc_dx.text.str.contains("Residual codes", na=False)])
CAT = json.load(open(f"{MAPS}/category_maps.json"))
T0 = time.time(); S = {"data": args.data}

# =========================================================================================== loaders
def load_mimic3():
    M = f"{BASE}/dataset/mimic-iii-1.4"; rd = lambda n, **k: pd.read_csv(f"{M}/{n}.csv.gz", **k)
    a = rd("ADMISSIONS", usecols=["SUBJECT_ID", "HADM_ID", "ADMITTIME", "DISCHTIME", "ADMISSION_TYPE", "ADMISSION_LOCATION",
                                  "HOSPITAL_EXPIRE_FLAG"], parse_dates=["ADMITTIME", "DISCHTIME"])
    p = rd("PATIENTS", usecols=["SUBJECT_ID", "GENDER", "DOB"], parse_dates=["DOB"])
    a = a.merge(p, on="SUBJECT_ID")
    yrs = a.ADMITTIME.dt.year - a.DOB.dt.year - ((a.ADMITTIME.dt.month * 100 + a.ADMITTIME.dt.day) < (a.DOB.dt.month * 100 + a.DOB.dt.day))
    t0 = pd.Timestamp("2100-01-01")
    adm = pd.DataFrame({"subject_id": a.SUBJECT_ID, "hadm_id": a.HADM_ID,
                        "t_admit": (a.ADMITTIME - t0).dt.total_seconds() / 86400, "t_disch": (a.DISCHTIME - t0).dt.total_seconds() / 86400,
                        "expire": a.HOSPITAL_EXPIRE_FLAG.astype(int), "age": yrs.clip(0, 91), "male": a.GENDER.eq("M"),
                        "adm_type": a.ADMISSION_TYPE.map(CAT["mimic3"]["adm_type"]), "adm_loc": a.ADMISSION_LOCATION.map(CAT["mimic3"]["adm_loc"])})
    newborn = (adm.age < 18) | a.ADMISSION_TYPE.eq("NEWBORN")
    S["dropped_newborn_or_child_admissions"] = int(newborn.sum()); adm = adm[~newborn]
    era = pd.read_csv(f"{MAPS}/mimic3_era.csv").set_index("HADM_ID")
    adm["era"] = adm.hadm_id.map(era.patient_era).fillna("no ICU stay")
    keep = set(adm.hadm_id)
    def icd(n, cm):
        x = rd(n, usecols=["HADM_ID", "SEQ_NUM", "ICD9_CODE"], dtype={"ICD9_CODE": str}).dropna(subset=["ICD9_CODE"])
        x = x[x.HADM_ID.isin(keep)]; u = x.ICD9_CODE.str.strip().unique(); c = CrossMap.load(*cm); mp = {}
        for k in u:
            try: r = c.map(k); mp[k] = r[0] if r else None
            except Exception: mp[k] = None
        x["ccs"] = x.ICD9_CODE.str.strip().map(mp); return x.dropna(subset=["ccs"]).rename(columns={"HADM_ID": "hadm_id"})
    d = icd("DIAGNOSES_ICD", ("ICD9CM", "CCSCM")); pr = icd("PROCEDURES_ICD", ("ICD9PROC", "CCSPROC"))
    dx = d[["hadm_id", "ccs"]].drop_duplicates(); prim = d[d.SEQ_NUM == 1][["hadm_id", "ccs"]].drop_duplicates()
    px = pr[["hadm_id", "ccs"]].drop_duplicates()
    rx = rd("PRESCRIPTIONS", usecols=["HADM_ID", "DRUG", "NDC"], dtype={"NDC": str, "DRUG": str}).rename(columns=str.lower)
    rx = rx[rx.hadm_id.isin(keep) & rx.ndc.notna() & rx.drug.notna()].copy(); rx["ndc"] = rx.ndc.str.strip(); rx = rx[rx.ndc != "0"]
    u = pd.Series(rx.drug.unique()); rx["name"] = rx.drug.map(dict(zip(u, norm_drug(u))))
    rxp = rx.dropna(subset=["name"])[["hadm_id", "name"]].drop_duplicates()
    cx = CrossMap.load("NDC", "ATC"); nd = rx[["hadm_id", "ndc"]].drop_duplicates(); am = {}
    for c in nd.ndc.unique():
        try: am[c] = cx.map(c)
        except Exception: am[c] = []
    atc = pd.DataFrame([(c, x[:5]) for c, al in am.items() for x in al], columns=["ndc", "atc4"]).drop_duplicates()
    per = atc.groupby("ndc").atc4.nunique(); atc = atc[atc.ndc.isin(per[per <= 4].index) & ~atc.atc4.isin(BAD_ATC)]
    dl = nd.merge(atc, on="ndc")[["hadm_id", "atc4"]].drop_duplicates()
    # labs: last value per admission (same item ids as MIMIC-IV), abnormal fraction from FLAG
    parts, ab = [], []
    for ch in rd("LABEVENTS", usecols=["HADM_ID", "ITEMID", "CHARTTIME", "VALUENUM", "FLAG"], chunksize=5_000_000):
        ch = ch[ch.HADM_ID.notna()]; ch = ch[ch.HADM_ID.astype("int64").isin(keep)]
        ab.append(pd.DataFrame({"hadm_id": ch.HADM_ID.astype("int64").values, "n": 1, "nab": (ch.FLAG == "abnormal").values.astype(int)})
                  .groupby("hadm_id").sum())
        c = ch[ch.ITEMID.isin(list(LABS)) & ch.VALUENUM.notna()]
        parts.append(pd.DataFrame({"hadm_id": c.HADM_ID.astype("int64").values, "lab": c.ITEMID.map(LABS).values,
                                   "t": c.CHARTTIME.values, "value": c.VALUENUM.values}))
    ab = pd.concat(ab).groupby(level=0).sum()
    last = pd.concat(parts).sort_values("t").groupby(["hadm_id", "lab"]).value.last().unstack()
    return adm, dx, prim, px, rxp, dl, last, ab.n, ab.nab

def load_inspire():
    I = f"{BASE}/dataset/inspire-1.4.2"; rd = lambda n, **k: pd.read_csv(f"{I}/{n}.csv.gz", **k); U = 1440.0
    op = rd("operations")
    pmap = pd.read_csv(f"{MAPS}/pcs5_to_ccspr.csv", dtype=str).set_index("prefix5").ccs
    dmap = pd.read_csv(f"{MAPS}/icd10cm3_to_ccs.csv", dtype=str).set_index("prefix3").ccs
    # Korean-only / retired ICD-10 categories (no US ICD-10-CM codes under them): E14 unspecified diabetes -> CCS 49,
    # I64 stroke not specified as haemorrhage or infarction -> CCS 109 (acute cerebrovascular disease)
    dmap = pd.concat([dmap, pd.Series({"E14": "49", "I64": "109"})]); dmap = dmap[~dmap.index.duplicated(keep="first")]
    a = op.sort_values("admission_time").groupby("hadm_id").agg(
        subject_id=("subject_id", "first"), admission_time=("admission_time", "min"), discharge_time=("discharge_time", "max"),
        opdate=("opdate", "min"), death=("inhosp_death_time", "min"), age=("age", "min"), sex=("sex", "first"), emop=("emop", "max")).reset_index()
    emer = a.emop.eq(1); same_day = (a.opdate - a.admission_time) / U < 1
    kind = np.where(emer, "emergency operation", np.where(same_day, "elective, surgery on admission day", "elective, admitted before surgery"))
    adm = pd.DataFrame({"subject_id": a.subject_id, "hadm_id": a.hadm_id, "t_admit": a.admission_time / U, "t_disch": a.discharge_time / U,
                        "expire": a.death.notna().astype(int), "age": a.age.clip(0, 91), "male": a.sex.eq("M"),
                        "adm_type": pd.Series(kind).map(CAT["inspire"]["adm_type"]).values,
                        "adm_loc": np.where(emer, CAT["inspire"]["adm_loc"]["emergency operation"], CAT["inspire"]["adm_loc"]["elective"]),
                        "era": "INSPIRE"})
    win = adm[["subject_id", "hadm_id", "t_admit", "t_disch"]]
    def link(ev, before_days=0.0):
        """events (subject_id, t in days) -> admissions whose [admit - before_days, discharge] contains t (may hit >1 admission)"""
        j = ev.merge(win, on="subject_id")
        return j[(j.t >= j.t_admit - before_days) & (j.t <= j.t_disch)]
    op["ccs"] = op.icd10_pcs.astype(str).str.strip().str.upper().map(pmap)
    px = op.dropna(subset=["ccs"])[["hadm_id", "ccs"]].drop_duplicates()
    d = rd("diagnosis"); d["ccs"] = d.icd10_cm.astype(str).str.replace(".", "", regex=False).str.strip().str.upper().map(dmap)
    d = d.dropna(subset=["ccs"]).assign(t=lambda x: x.chart_time / U)[["subject_id", "t", "ccs"]].drop_duplicates()
    dx = link(d, args.dx_window_days)[["hadm_id", "ccs"]].drop_duplicates()
    prim = dx.iloc[:0]                                              # INSPIRE has no diagnosis order -> no 'primary' edges
    dm = pd.read_csv(f"{MAPS}/inspire_drug_to_v2node.csv")
    md = rd("medications", usecols=["subject_id", "chart_time", "drug_name", "atc_code"])
    md = md.merge(dm[["drug_name", "atc_code", "node"]], on=["drug_name", "atc_code"], how="left")
    md["t"] = md.chart_time / U; md["atc4"] = md.atc_code.astype(str).str[:5].where(md.atc_code.notna())
    rxp = link(md.dropna(subset=["node"])[["subject_id", "t", "node"]].drop_duplicates())[["hadm_id", "node"]].drop_duplicates().rename(columns={"node": "name"})
    dl = link(md.dropna(subset=["atc4"])[["subject_id", "t", "atc4"]].drop_duplicates())[["hadm_id", "atc4"]].drop_duplicates()
    dl = dl[~dl.atc4.isin(BAD_ATC)]
    parts, cnt = [], []
    for ch in rd("labs", chunksize=5_000_000):
        ch = ch.dropna(subset=["value"]).assign(t=lambda x: x.chart_time / U)
        l = link(ch[["subject_id", "t", "item_name", "value"]])
        cnt.append(l.groupby("hadm_id").size())
        l = l[l.item_name.isin(INSPIRE_LABS)]
        parts.append(pd.DataFrame({"hadm_id": l.hadm_id.values, "lab": l.item_name.map(INSPIRE_LABS).values, "t": l.t.values, "value": l.value.values}))
    n = pd.concat(cnt).groupby(level=0).sum()
    last = pd.concat(parts).sort_values("t").groupby(["hadm_id", "lab"]).value.last().unstack()
    return adm, dx, prim, px, rxp, dl, last, n, None          # no abnormal flag in INSPIRE

log(f"loading {args.data}")
adm, dx, prim, px, rxp, dl, last, lab_n, lab_nab = (load_mimic3 if args.data == "mimic3" else load_inspire)()

# =========================================================================================== visits, labels (prep_v2 rules)
adm = adm.sort_values(["subject_id", "t_admit", "hadm_id"]).reset_index(drop=True); E = len(adm)
g = adm.groupby("subject_id"); adm["visit_idx"] = g.cumcount()
adm["t_rel_days"] = adm.t_admit - g.t_admit.transform("min"); adm["los_days"] = adm.t_disch - adm.t_admit
adm["next_admit"] = g.t_admit.shift(-1); adm["next_expire"] = g.expire.shift(-1)
dx = dx[dx.ccs.isin(set(voc_dx.dx_ccs))]; px = px[px.ccs.isin(set(voc_px.px_ccs))]
prim = prim[prim.ccs.isin(set(voc_dx.dx_ccs)) & ~prim.ccs.isin(HUB)]
dx_v2 = dx[~dx.ccs.isin(HUB)]
rxp = rxp[rxp.name.isin(set(voc_rx.name))]
has_dx = adm.hadm_id.isin(set(dx_v2.hadm_id)).values; has_px = adm.hadm_id.isin(set(px.hadm_id)).values
has_rx = adm.hadm_id.isin(set(rxp.hadm_id)).values; has_dl = adm.hadm_id.isin(set(dl.hadm_id)).values
elig = has_dx & has_rx; core = has_dx & has_px & has_rx
d = np.floor(adm.los_days.values)
adm["y_los"] = pd.Series(np.select([d < 1, d <= 7, d <= 14], [0, d, 8], default=9)).where(pd.Series(elig)).astype("Int64")
nxt = adm.next_admit.notna().values
adm["elig2"], adm["core"] = elig, core
adm["m_mr"] = elig & nxt; adm["core_mr"] = core & nxt
adm["y_mort"] = adm.next_expire.where(adm.m_mr).astype("Int64")
adm["y_readm"] = (np.floor(adm.next_admit - adm.t_admit) < 15).astype(int).where(adm.m_mr).astype("Int64")
ec = adm[elig].groupby("subject_id").size(); cc = adm[core].groupby("subject_id").size()
adm["m_drug"] = elig & adm.subject_id.map(ec).fillna(0).ge(2).values & has_dl
adm["core_drug"] = core & adm.subject_id.map(cc).fillna(0).ge(2).values & has_dl
adm["core_los"] = core
adm["ext_id"] = np.arange(E)

# =========================================================================================== 63 visit features
F = {}
F["age"] = adm.age.clip(18, 91).values / 100; F["male"] = adm.male.values.astype(float)
for n in NAMES:
    if n.startswith("adm_type="): F[n] = (adm.adm_type == n.split("=", 1)[1]).values.astype(float)
    if n.startswith("adm_loc="): F[n] = (adm.adm_loc == n.split("=", 1)[1]).values.astype(float)
cdx = dx_v2.groupby("hadm_id").size().reindex(adm.hadm_id).fillna(0).values
cpx = px.groupby("hadm_id").size().reindex(adm.hadm_id).fillna(0).values
F["log_n_dx"], F["log_n_px"], F["has_px"] = np.log1p(cdx), np.log1p(cpx), (cpx > 0).astype(float)
g = adm.groupby("subject_id")
pg = adm.t_admit - g.t_admit.shift(1)
F["log_days_since_prev"] = np.log1p(pg.fillna(0).clip(lower=0).values); F["first_visit"] = pg.isna().values.astype(float)
F["log_n_prev_visits"] = np.log1p(adm.visit_idx.values)
key = pd.factorize(adm.subject_id)[0].astype(np.float64) * 1e6 + (adm.t_admit - adm.t_admit.min()).values
F["log_visits_prev_365d"] = np.log1p(np.arange(E) - np.searchsorted(key, key - 365.0, side="left"))
F["log_prev_los"] = np.log1p(g.los_days.shift(1).fillna(0).clip(lower=0).values)
last = last.reindex(adm.hadm_id.values); n_lab = lab_n.reindex(adm.hadm_id.values)
cover = {}
for nm, s in ST["labs"].items():
    c = last[nm].values.astype(float) if nm in last.columns else np.full(E, np.nan)
    miss = np.isnan(c); x = np.clip(c, s["lo"], s["hi"])
    F[f"lab_{nm}"] = np.where(miss, 0.0, (x - s["mu"]) / s["sd"]); F[f"lab_{nm}_missing"] = miss.astype(float)
    cover[nm] = round(100 * (~miss[elig]).mean(), 1)
if lab_nab is not None:
    F["lab_abnormal_fraction"] = (lab_nab.reindex(adm.hadm_id.values) / n_lab).fillna(0).values
else:
    F["lab_abnormal_fraction"] = np.where(n_lab.notna().values, ST["lab_abnormal_fraction_train_mean"], 0.0)
F["no_labs"] = n_lab.isna().values.astype(float)
miss_cols = [n for n in NAMES if n not in F]; assert not miss_cols, f"features not built: {miss_cols}"
X = np.stack([np.asarray(F[n], dtype=np.float32) for n in NAMES], 1)
assert np.isfinite(X).all()

# =========================================================================================== TransE fold-in
fo = torch.load(f"{P2}/transe_foldin_leakfree.pt", weights_only=False); cf = torch.load(f"{P}/concept_feats.pt", weights_only=False)
assert cf["diagnosis"].shape[0] == len(voc_dx) and cf["procedure"].shape[0] == len(voc_px)
vid = pd.Series(np.arange(E), index=adm.hadm_id.values)
num = torch.zeros(E, cf["diagnosis"].shape[1]); deg = torch.zeros(E)
for pairs, ct, et, voc, colname in [(dx, "diagnosis", "diagnosed", voc_dx, "dx_ccs"), (px, "procedure", "treated", voc_px, "px_ccs")]:
    u = torch.tensor(vid[pairs.hadm_id].values); w = torch.tensor(pd.Series(np.arange(len(voc)), index=voc[colname].values)[pairs.ccs].values)
    num.index_add_(0, u, cf[ct].float()[w] - fo["rel"][et]); deg.index_add_(0, u, torch.ones(len(u)))
tre = torch.nn.functional.normalize(num / deg.clamp(min=1).unsqueeze(1), dim=1); tre[deg == 0] = 0

# =========================================================================================== save + summary
adm.drop(columns=["next_admit", "next_expire"]).to_parquet(f"{OUT}/visits.parquet", index=False)
for nm, df in [("dx", dx_v2), ("prim", prim), ("px", px), ("rx", rxp), ("dl", dl)]:
    df[df.hadm_id.isin(set(adm.hadm_id))].to_parquet(f"{OUT}/{nm}.parquet", index=False)
torch.save({"x": torch.from_numpy(X), "names": NAMES, "transe": tre}, f"{OUT}/feats.pt")
fr = lambda m, y: f"{int(m.sum()):,} visits, {100 * adm.loc[m, y].astype(float).mean():.2f}% positive ({int(adm.loc[m, y].astype(float).sum()):,})"
S.update(admissions=E, patients=int(adm.subject_id.nunique()), elig_v2=int(elig.sum()), core_v1=int(core.sum()),
         m_mr=int(adm.m_mr.sum()), m_drug=int(adm.m_drug.sum()), lab_coverage_pct=cover,
         dx_per_visit=float(cdx[elig].mean()), px_per_visit=float(cpx[elig].mean()),
         drugs_per_visit=float(rxp.groupby("hadm_id").size().reindex(adm.hadm_id[elig]).fillna(0).mean()),
         drug_labels_in_v2_vocab_pct=float(100 * dl.atc4.isin(set(json.load(open(f"{P2}/drug_vocab_v2.json")))).mean()),
         transe_zero_pct=float(100 * (deg == 0).float().mean()))
json.dump(S, open(f"{OUT}/summary.json", "w"), indent=1)
log(f"admissions {E:,} | patients {S['patients']:,} | v2 cohort (dx & drug) {int(elig.sum()):,} | v1 cohort (dx & px & drug) {int(core.sum()):,}")
log(f"mortality: {fr(adm.m_mr, 'y_mort')} | readmission<15d: {fr(adm.m_mr, 'y_readm')}")
log(f"length of stay: {int(adm.y_los.notna().sum()):,} visits | drug rec.: {int(adm.m_drug.sum()):,} visits")
log(f"per eligible visit: dx {S['dx_per_visit']:.2f} | px {S['px_per_visit']:.2f} | drug nodes {S['drugs_per_visit']:.2f} "
    f"| drug labels in v2 vocab {S['drug_labels_in_v2_vocab_pct']:.1f}% | visits with no TransE input {S['transe_zero_pct']:.1f}%")
log("lab coverage in the v2 cohort (%):", cover)
log("feature means, this data vs MIMIC-IV train (largest differences):")
dm_ = pd.DataFrame({"this": X[elig].mean(0), "MIMIC-IV train": [ST["train_means"][n] for n in NAMES]}, index=NAMES)
dm_["diff"] = dm_["this"] - dm_["MIMIC-IV train"]
print(dm_.reindex(dm_["diff"].abs().sort_values(ascending=False).index).head(15).round(3).to_string(), flush=True)
if args.data == "mimic3":
    print(adm[adm.m_mr].groupby("era").agg(visits=("hadm_id", "size"), deaths=("y_mort", lambda s: int(s.astype(float).sum())),
                                          readm=("y_readm", lambda s: int(s.astype(float).sum()))).to_string())
log(f"saved {OUT} in {(time.time() - T0) / 60:.1f} min")
