"""Stage 1 (CPU): per-dataset source tables in one common schema, with mapping provenance. No graph statistics here.

  python extract_sources.py [--datasets mimic4,mimic3,inspire,hirid] [--scan_limit N]
Writes $V3_OUT/stage1_sources/<ds>/:
  visits.parquet   one row per admission / ICU stay: subject (namespaced), hadm_id, t_admit / t_disch (days since the
                   patient's first admission), v2-compatible labels and masks, next-admission planned flag, subgroup
  dx.parquet       hadm_id, code_system, source_code, concept, method, confidence, is_primary
  px.parquet       hadm_id, code_system, source_code, concept, method, confidence
  rx.parquet       hadm_id, source_name, generic, merge_class, atc_src (ATC code from the source record, if any)
  dl.parquet       hadm_id, atc4                 (drug-recommendation labels, exactly as the v2/external pipelines)
  feats.pt         x [n, 63] (v2 feature order, MIMIC-IV-train scaling), observed [n, 63], transe [n, 128] or None
  report.json      aggregate coverage / QC numbers only
Reuses: processed/{visits,labels_v2,...} (MIMIC-IV v2), external/{mimic3,inspire} (v2 external converters),
HiRID v2_external conversion (labs in MIMIC units). Codes and drugs are re-derived from the raw tables so every
mapping carries provenance and confidence.
--scan_limit only limits the two large lab scans (development runs)."""
import os, sys, json, argparse
import numpy as np, pandas as pd, torch, duckdb
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C
from hirid_brands_v3 import lookup as brand_lookup
sys.path.insert(0, os.path.join(C.HERE, "..", "combined"))
from drug_names import norm                                      # v2 drug-name normalisation (reused)
from pyhealth.medcode import CrossMap

ap = argparse.ArgumentParser()
ap.add_argument("--datasets", default=",".join(C.DATASETS)); ap.add_argument("--scan_limit", type=int, default=0)
args = ap.parse_args()
log = C.log
FST = json.load(open(f"{C.P2}/feat_stats_v2.json")); NAMES = FST["feature_names"]
LAB16 = list(FST["labs"])                                         # 16 v2 lab names, MIMIC-IV item ids inside
voc_dx = pd.read_csv(f"{C.P}/vocab_dx.csv", dtype=str); voc_px = pd.read_csv(f"{C.P}/vocab_px.csv", dtype=str)
CCS_DX, CCS_PX = set(voc_dx.dx_ccs), set(voc_px.px_ccs)
voc_rx = pd.read_csv(f"{C.P2}/vocab_drug_v2.csv", dtype=str); V2DRUG = set(voc_rx.name)
con = duckdb.connect(); con.sql("SET enable_progress_bar=false"); con.sql(f"SET threads={os.cpu_count() or 4}")

def crossmap(codes, src, dst):
    cm = CrossMap.load(src, dst); out = {}
    for c in pd.unique(codes):
        try: r = cm.map(c); out[c] = r[0] if r else None
        except Exception: out[c] = None
    return out

def icd_pairs(df, version_col, code_col, systems, valid):
    """df: hadm_id, version, code (+ seq_num) -> provenance rows. systems = {version: (src, dst, label)}"""
    rows = []
    for ver, (src, dst, label) in systems.items():
        x = df[df[version_col] == ver] if version_col else df
        x = x.assign(code=x[code_col].astype(str).str.strip().str.upper())
        mp = crossmap(x.code, src, dst); ccs = x.code.map(mp)
        ok = ccs.notna() & ccs.isin(valid)
        rows.append(pd.DataFrame({"hadm_id": x.hadm_id.values, "code_system": label, "source_code": x.code.values,
                                  "concept": np.where(ok, ccs.fillna(""), label + ":" + x.code.values),
                                  "method": np.where(ok, f"pyhealth CrossMap {src}->{dst} (AHRQ CCS)", "unmapped, source namespace kept"),
                                  "confidence": np.where(ok, "official_crosswalk", "unmapped"),
                                  "is_primary": (x.seq_num.values == 1) if "seq_num" in x else False}))
    return pd.concat(rows, ignore_index=True)

def unplanned(V):
    """Proposed separate label: readmission < 15 days whose next admission is not planned/elective. Same mask as y_readm."""
    r = pd.to_numeric(V.y_readm, errors="coerce").fillna(0).eq(1) & V.next_planned.eq(False)
    return pd.Series(r.astype(int).values).where(V.m_mr.values.astype(bool) & V.next_planned.notna().values)

def readm_discharge_mimic4(v, L, V):
    """PROPOSED separate label y_readm15_disch (MIMIC-IV only): a RECORDED readmission to the same source (this hospital's
    MIMIC-IV records; admissions elsewhere are not observed) starting within 15 days after THIS admission's discharge.
    Cohort, decided BEFORE looking at the outcome: elig2, discharged alive, and discharge + 15 d no later than the
    conservative administrative boundary (enough calendar time before the database end; NOT proof of complete follow-up).
    Boundary: MIMIC-IV v3.x ends 2022-12-31 (real time); a patient's anchor_year lies in some real year of its
    anchor_year_group [g_start, g_end]. Worst case (latest real calendar) is g_end, giving a shifted end of Dec 31 of
    anchor_year + 2022 - g_end. Because the date shift is not documented as aligned to calendar years, one more year is
    subtracted: boundary = Dec 31 of (anchor_year + 2022 - g_end - 1).
    Deaths (dod; out-of-hospital deaths recorded for 1 year after discharge) within the window WITHOUT a recorded
    readmission are EXCLUDED from the cohort (not a competing-risk model)."""
    pt = pd.read_csv(f"{C.RAW['mimic4']}/hosp/patients.csv.gz", usecols=["subject_id", "anchor_year", "anchor_year_group", "dod"],
                     parse_dates=["dod"]).set_index("subject_id")
    gend = pt.anchor_year_group.str.split("-").str[1].astype(int)
    assert gend.max() == C.MIMIC4_DB_END_YEAR, f"anchor_year_group ends {gend.max()}, expected {C.MIMIC4_DB_END_YEAR}"
    by = (pt.anchor_year + C.MIMIC4_DB_END_YEAR - gend - C.READM_SHIFT_MARGIN_YEARS).reindex(v.subject_id).values
    bound = pd.to_datetime(pd.Series(by).astype(int).astype(str) + "-12-31 23:59:59").values
    W = pd.Timedelta(days=C.READM_WINDOW_DAYS)
    gap = (v.next_admittime - v.dischtime).dt.total_seconds().values / 86400
    e2 = L.elig2.values.astype(bool); alive = v.hospital_expire_flag.values == 0
    admin_ok = (v.dischtime + W).values <= bound
    cohort = e2 & alive & admin_ok                                    # outcome-independent
    has_next = v.next_admittime.notna().values
    pos = has_next & (gap >= 0) & (gap <= C.READM_WINDOW_DAYS)
    overlap = has_next & (gap < 0)
    dod = pt.dod.reindex(v.subject_id).values
    died = ~pd.isna(dod) & (dod <= (v.dischtime + W).values) & ~pos
    mask = cohort & ~overlap & ~died
    r = np.select([~e2, ~alive, ~admin_ok, overlap, died],
                  ["not eligible (v2 rule)", "died in hospital (not at risk)",
                   "discharge + 15 d after the conservative administrative boundary (insufficient time before database end)",
                   "next admission starts before discharge (overlapping record)",
                   "excluded: died within 15 d after discharge without a recorded readmission"], default="eligible")
    V["y_readm15_disch"] = pd.Series(pos.astype(int)).where(mask).values
    V["m_readm15_disch"] = mask; V["r_readm15_disch"] = r
    age = (v.anchor_age + (v.admittime.dt.year - v.anchor_year)).values
    return {"eligible_discharged_alive": int((e2 & alive).sum()), "after_admin_boundary": int((e2 & alive & ~admin_ok).sum()),
            "cohort_within_boundary": int(cohort.sum()), "excluded_overlap": int((cohort & overlap).sum()),
            "excluded_death_without_readmission": int((cohort & died).sum()), "labelled": int(mask.sum()),
            "positive_pct": round(100 * float(pos[mask].mean()), 2),
            "positive_pct_if_deaths_counted_negative_NOT_USED": round(100 * float(pos[cohort & ~overlap].mean()), 2),
            "median_age_labelled": float(np.median(age[mask])), "median_age_death_excluded": float(np.median(age[cohort & died])) if (cohort & died).any() else None,
            "boundary": f"Dec 31 of anchor_year + {C.MIMIC4_DB_END_YEAR} - end(anchor_year_group) - {C.READM_SHIFT_MARGIN_YEARS}"}

def rel_times(v, subj, t_admit, t_disch):
    first = v.groupby(subj)[t_admit].transform("min")
    return (v[t_admit] - first).values, (v[t_disch] - first).values

def coverage(df, key="concept", ok=lambda d: d.confidence != "unmapped"):
    """Coverage under four clearly named denominators."""
    m = ok(df)
    return {"unique_source_codes": int(df.source_code.nunique()),
            "unique_source_codes_mapped_pct": round(100 * df[m].source_code.nunique() / max(df.source_code.nunique(), 1), 2),
            "visit_code_pairs": int(len(df)), "visit_code_pairs_mapped_pct": round(100 * m.mean(), 2) if len(df) else None,
            "visits_with_any": int(df.hadm_id.nunique()),
            "visits_with_any_mapped": int(df[m].hadm_id.nunique())}

def save(ds, V, dx, px, rx, dl, x, observed, transe, rep):
    o = f"{C.STAGE}/{ds}"; os.makedirs(o, exist_ok=True)
    assert V.hadm_id.is_unique, f"{ds}: duplicate hadm_id"
    assert len(V) == len(x) == len(observed), f"{ds}: feature/visit length mismatch"
    for c in ["y_mort", "y_readm", "y_los", "y_readm_unplanned", "y_icu_los", "y_readm15_disch"]:
        if c in V: V[c] = pd.to_numeric(V[c], errors="coerce").astype("Int64")
    V.to_parquet(f"{o}/visits.parquet", index=False)
    for n, d in [("dx", dx), ("px", px), ("rx", rx), ("dl", dl)]:
        d = d[d.hadm_id.isin(set(V.hadm_id))].drop_duplicates(); d.to_parquet(f"{o}/{n}.parquet", index=False)
        rep.setdefault("rows", {})[n] = int(len(d))
    torch.save({"x": torch.from_numpy(np.asarray(x, np.float32)), "observed": torch.from_numpy(np.asarray(observed, bool)),
                "names": NAMES, "transe": None if transe is None else torch.as_tensor(transe, dtype=torch.float32)}, f"{o}/feats.pt")
    rep["visits"] = int(len(V)); rep["patients"] = int(V.subject.nunique())
    rep["longitudinal_patients"] = int((V.groupby("subject").size() >= 2).sum())
    C.dump(rep, f"{o}/report.json"); log(f"   saved {o}: {len(V):,} visits")

def lab_ref_ranges_mimic4(train_hadm):
    """Median reference range per v2 lab item over TRAIN admissions (lab-system metadata in MIMIC-IV labevents)."""
    path = f"{C.RAW['mimic4']}/hosp/labevents.csv.gz"; C.need(path)
    ids = ",".join(str(FST["labs"][n]["itemid"]) for n in LAB16)
    con.register("tr", pd.DataFrame({"hadm_id": np.asarray(train_hadm, dtype=np.int64)}))
    lim = f"LIMIT {args.scan_limit}" if args.scan_limit else ""
    q = f"""SELECT itemid, valueuom, count(*) n, median(ref_range_lower) lo, median(ref_range_upper) hi,
              count(ref_range_lower) n_lo, count(ref_range_upper) n_hi
            FROM (SELECT hadm_id, itemid, valuenum, valueuom, TRY_CAST(ref_range_lower AS DOUBLE) ref_range_lower,
                    TRY_CAST(ref_range_upper AS DOUBLE) ref_range_upper
                  FROM read_csv_auto('{path}', header=true, sample_size=100000) {lim}) l
            JOIN tr USING(hadm_id) WHERE itemid IN ({ids}) AND valuenum IS NOT NULL GROUP BY 1, 2 ORDER BY 1, n DESC"""
    df = con.sql(q).df()
    out = {}
    for n in LAB16:
        it = FST["labs"][n]["itemid"]; d = df[df.itemid == it]
        if d.empty: out[n] = None; continue
        top = d.iloc[0]
        out[n] = {"itemid": it, "unit": top.valueuom, "rows_train": int(d.n.sum()), "unit_share": round(float(top.n / d.n.sum()), 4),
                  "ref_lower": None if pd.isna(top.lo) else float(top.lo), "ref_upper": None if pd.isna(top.hi) else float(top.hi),
                  "rows_with_range": int(top.n_lo)}
    return out

# ======================================================================================= MIMIC-IV
def do_mimic4():
    log("MIMIC-IV"); H = f"{C.RAW['mimic4']}/hosp"; C.need(f"{H}/diagnoses_icd.csv.gz", f"{C.P2}/labels_v2.parquet")
    v = pd.read_parquet(f"{C.P}/visits.parquet"); L = pd.read_parquet(f"{C.P2}/labels_v2.parquet")
    assert (v.hadm_id.values == L.hadm_id.values).all()
    nxt_type = v.groupby("subject_id").admission_type.shift(-1)
    planned = nxt_type.isin(["ELECTIVE", "SURGICAL SAME DAY ADMISSION"])
    ta = (v.admittime - v.groupby("subject_id").admittime.transform("min")).dt.total_seconds() / 86400
    V = pd.DataFrame({"subject": "mimic4:" + v.subject_id.astype(str), "hadm_id": v.hadm_id.values,
                      "t_admit": ta.values, "t_disch": (ta + v.los_days).values, "split_source": L.split.values,
                      "y_mort": L.y_mort, "y_readm": L.y_readm, "y_los": L.y_los, "m_mr": L.m_mr.values,
                      "m_los": (L.elig2 & L.y_los.notna()).values, "m_drug": L.m_drug.values, "core_mr": L.core_mr.values,
                      "core_los": L.core_los.values, "core_drug": L.core_drug.values, "elig2": L.elig2.values,
                      "next_planned": planned.where(v.next_hadm_id.notna()).values, "subgroup": "all"})
    V["y_readm_unplanned"] = unplanned(V)
    V["expire_current"] = v.hospital_expire_flag.values.astype(int)
    rd_rep = readm_discharge_mimic4(v, L, V)
    d = pd.read_csv(f"{H}/diagnoses_icd.csv.gz", usecols=["hadm_id", "seq_num", "icd_code", "icd_version"], dtype={"icd_code": str})
    dx = icd_pairs(d, "icd_version", "icd_code", {9: ("ICD9CM", "CCSCM", "ICD9CM"), 10: ("ICD10CM", "CCSCM", "ICD10CM")}, CCS_DX)
    p = pd.read_csv(f"{H}/procedures_icd.csv.gz", usecols=["hadm_id", "icd_code", "icd_version"], dtype={"icd_code": str})
    px = icd_pairs(p, "icd_version", "icd_code", {9: ("ICD9PROC", "CCSPROC", "ICD9PCS"), 10: ("ICD10PROC", "CCSPROC", "ICD10PCS")}, CCS_PX)
    import dgl
    g = dgl.load_graphs(f"{C.P2}/graph_v2.bin")[0][0]; s, t = g.edges(etype="prescribed_in")
    rx = pd.DataFrame({"hadm_id": L.hadm_id.values[t.numpy()], "source_name": voc_rx.name.values[s.numpy()]})
    rx = rx.assign(generic=rx.source_name, merge_class="source_name_v2", atc_src=None)
    dl = pd.read_parquet(f"{C.P2}/drug_labels_v2.parquet")
    vf = torch.load(f"{C.P2}/visit_feats_v2.pt", weights_only=False); assert list(vf["names"]) == NAMES
    rep = {"dx": coverage(dx), "px": coverage(px), "readm15_disch": rd_rep,
           "dx_by_version": {k: coverage(g_) for k, g_ in dx.groupby("code_system")},
           "lab_ref_ranges_train": lab_ref_ranges_mimic4(L.hadm_id[L.split == "train"].values),
           "labels_reused_from": "processed/v2/labels_v2.parquet", "features_reused_from": "processed/v2/visit_feats_v2.pt"}
    save("mimic4", V, dx, px, rx, dl, vf["x"].numpy(), np.ones((len(V), len(NAMES)), bool), None, rep)

# ======================================================================================= MIMIC-III
def do_mimic3():
    log("MIMIC-III"); M = C.RAW["mimic3"]; E = f"{C.EXT}/mimic3"; C.need(f"{M}/DIAGNOSES_ICD.csv.gz", f"{E}/visits.parquet")
    v = pd.read_parquet(f"{E}/visits.parquet"); f = torch.load(f"{E}/feats.pt", weights_only=False); assert list(f["names"]) == NAMES
    a = pd.read_csv(f"{M}/ADMISSIONS.csv.gz", usecols=["HADM_ID", "ADMISSION_TYPE"]).set_index("HADM_ID").ADMISSION_TYPE
    nt = v.hadm_id.map(a).groupby(v.subject_id).shift(-1)
    era = pd.read_csv(f"{C.EXT}/maps/mimic3_era.csv").set_index("HADM_ID")
    ta, td = rel_times(v, "subject_id", "t_admit", "t_disch")
    V = pd.DataFrame({"subject": "mimic3:" + v.subject_id.astype(str), "hadm_id": v.hadm_id.values, "t_admit": ta, "t_disch": td,
                      "split_source": None, "y_mort": v.y_mort, "y_readm": v.y_readm, "y_los": v.y_los, "m_mr": v.m_mr.values,
                      "m_los": (v.elig2 & v.y_los.notna()).values, "m_drug": v.m_drug.values, "core_mr": v.core_mr.values,
                      "core_los": v.core_los.values, "core_drug": v.core_drug.values, "elig2": v.elig2.values,
                      "next_planned": nt.eq("ELECTIVE").where(nt.notna()).values, "subgroup": v.era.values,
                      "patient_era": v.hadm_id.map(era.patient_era).fillna("no ICU stay").values,
                      "mimic3_subject_id": v.subject_id.values})
    V["y_readm_unplanned"] = unplanned(V)
    V["expire_current"] = v.expire.values.astype(int)
    V["y_readm15_disch"] = np.nan; V["m_readm15_disch"] = False; V["r_readm15_disch"] = "MIMIC-III: no anchor to a database end date (per-patient date shift), follow-up cannot be verified"
    d = pd.read_csv(f"{M}/DIAGNOSES_ICD.csv.gz", usecols=["HADM_ID", "SEQ_NUM", "ICD9_CODE"], dtype={"ICD9_CODE": str}).dropna(subset=["ICD9_CODE"])
    d.columns = ["hadm_id", "seq_num", "icd"]
    dx = icd_pairs(d, None, "icd", {9: ("ICD9CM", "CCSCM", "ICD9CM")}, CCS_DX)
    p = pd.read_csv(f"{M}/PROCEDURES_ICD.csv.gz", usecols=["HADM_ID", "ICD9_CODE"], dtype={"ICD9_CODE": str}).dropna()
    p.columns = ["hadm_id", "icd"]
    px = icd_pairs(p, None, "icd", {9: ("ICD9PROC", "CCSPROC", "ICD9PCS")}, CCS_PX)
    r = pd.read_csv(f"{M}/PRESCRIPTIONS.csv.gz", usecols=["HADM_ID", "DRUG", "NDC"], dtype={"NDC": str, "DRUG": str})
    r = r[r.NDC.notna() & r.DRUG.notna() & (r.NDC.str.strip() != "0")]
    u = pd.Series(r.DRUG.unique()); nm = dict(zip(u, [norm(x) for x in u]))
    r["generic"] = r.DRUG.map(nm); r = r[(r.generic != "") & ~r.generic.str.contains(r"\bflush\b")]
    rx = pd.DataFrame({"hadm_id": r.HADM_ID.values, "source_name": r.generic.values, "generic": r.generic.values,
                       "merge_class": "source_name_v2", "atc_src": None})
    # MIMIC-III LABEVENTS units for the 16 v2 item ids (same item ids as MIMIC-IV)
    ids = ",".join(str(FST["labs"][n]["itemid"]) for n in LAB16)
    lim = f"LIMIT {args.scan_limit}" if args.scan_limit else ""
    un = con.sql(f"""SELECT ITEMID itemid, VALUEUOM unit, count(*) n FROM (SELECT * FROM read_csv_auto('{M}/LABEVENTS.csv.gz') {lim})
                     WHERE ITEMID IN ({ids}) AND VALUENUM IS NOT NULL GROUP BY 1, 2 ORDER BY 1, 3 DESC""").df()
    rep = {"dx": coverage(dx), "px": coverage(px), "lab_units": json.loads(un.to_json(orient="records")),
           "patient_era_admissions": V.patient_era.value_counts().to_dict(),
           "labels_reused_from": "external/mimic3 (build_external.py)", "features_reused_from": "external/mimic3/feats.pt"}
    save("mimic3", V, dx, px, rx, pd.read_parquet(f"{E}/dl.parquet"), f["x"].numpy(), np.ones((len(V), len(NAMES)), bool),
         f["transe"].numpy(), rep)

# ======================================================================================= INSPIRE
def do_inspire():
    log("INSPIRE"); I = C.RAW["inspire"]; E = f"{C.EXT}/inspire"; MAPS = f"{C.EXT}/maps"; C.need(f"{I}/diagnosis.csv.gz", f"{E}/visits.parquet")
    v = pd.read_parquet(f"{E}/visits.parquet"); f = torch.load(f"{E}/feats.pt", weights_only=False); assert list(f["names"]) == NAMES
    op = pd.read_csv(f"{I}/operations.csv.gz", usecols=["hadm_id", "emop", "department", "icd10_pcs"])
    agg = op.groupby("hadm_id").agg(emop=("emop", "max"), dept=("department", "first"))
    nem = v.hadm_id.map(agg.emop).groupby(v.subject_id).shift(-1)
    ta, td = rel_times(v, "subject_id", "t_admit", "t_disch")
    dept = v.hadm_id.map(agg.dept)
    V = pd.DataFrame({"subject": "inspire:" + v.subject_id.astype(str), "hadm_id": v.hadm_id.values, "t_admit": ta, "t_disch": td,
                      "split_source": None, "y_mort": v.y_mort, "y_readm": v.y_readm, "y_los": v.y_los, "m_mr": v.m_mr.values,
                      "m_los": (v.elig2 & v.y_los.notna()).values, "m_drug": v.m_drug.values, "core_mr": v.core_mr.values,
                      "core_los": v.core_los.values, "core_drug": v.core_drug.values, "elig2": v.elig2.values,
                      "next_planned": nem.eq(0).where(nem.notna()).values,
                      "subgroup": np.where(dept.values == "OT", "ophthalmology", "non-ophthalmology")})
    V["y_readm_unplanned"] = unplanned(V)
    V["expire_current"] = v.expire.values.astype(int)
    V["y_readm15_disch"] = np.nan; V["m_readm15_disch"] = False; V["r_readm15_disch"] = "INSPIRE: times relative to the first operation, database end per patient unknown, follow-up cannot be verified"
    win = v[["subject_id", "hadm_id", "t_admit", "t_disch"]]
    # diagnoses: ICD-10-CM -> 3-character category -> CCS majority (purity >= PREFIX_MIN_PURITY), +E14/I64 (Korean/retired)
    dm = pd.read_csv(f"{MAPS}/icd10cm3_to_ccs.csv", dtype={"prefix3": str, "ccs": str}).set_index("prefix3")
    extra = {"E14": ("49", 1.0), "I64": ("109", 1.0)}
    d = pd.read_csv(f"{I}/diagnosis.csv.gz"); d["code"] = d.icd10_cm.astype(str).str.replace(".", "", regex=False).str.strip().str.upper()
    d["p3"] = d.code.str[:3]; d["t"] = d.chart_time / 1440.0
    j = d.merge(win, on="subject_id"); j = j[(j.t >= j.t_admit - 30) & (j.t <= j.t_disch)]
    cc = j.p3.map(dm.ccs); pu = j.p3.map(dm.purity)
    for k, (c_, p_) in extra.items(): cc[j.p3 == k] = c_; pu[j.p3 == k] = p_
    ok = cc.notna() & (pu >= C.PREFIX_MIN_PURITY) & cc.isin(CCS_DX)
    dx = pd.DataFrame({"hadm_id": j.hadm_id.values, "code_system": "ICD10CM", "source_code": j.code.values,
                       "concept": np.where(ok, cc.fillna(""), "ICD10CM3:" + j.p3.values),
                       "method": np.where(ok, "ICD-10-CM 3-char category -> CCS majority (mapping_check.py)", "category not mapped / purity below threshold"),
                       "confidence": np.where(ok, np.where(pu >= 0.999, "category_unique", "category_majority"), "unmapped"),
                       "is_primary": False, "purity": pu.values})
    pm = pd.read_csv(f"{MAPS}/pcs5_to_ccspr.csv", dtype={"prefix5": str, "ccs": str}).set_index("prefix5")
    o = op.dropna(subset=["icd10_pcs"]); code = o.icd10_pcs.astype(str).str.strip().str.upper(); p5 = code.str[:5]
    cc = p5.map(pm.ccs); pu = p5.map(pm.purity); ok = cc.notna() & (pu >= C.PREFIX_MIN_PURITY) & cc.isin(CCS_PX)
    px = pd.DataFrame({"hadm_id": o.hadm_id.values, "code_system": "ICD10PCS", "source_code": code.values,
                       "concept": np.where(ok, cc.fillna(""), "ICD10PCS5:" + p5.values),
                       "method": np.where(ok, "ICD-10-PCS 5-char prefix -> CCS majority (mapping_check.py)", "prefix not mapped / purity below threshold"),
                       "confidence": np.where(ok, np.where(pu >= 0.999, "category_unique", "category_majority"), "unmapped"),
                       "purity": pu.values})
    # drugs: exact normalised generic name; never prefix/fuzzy. Components of combinations are separate rows in INSPIRE.
    md = pd.read_csv(f"{I}/medications.csv.gz", usecols=["subject_id", "chart_time", "drug_name", "atc_code"])
    md["t"] = md.chart_time / 1440.0
    md = md[["subject_id", "t", "drug_name", "atc_code"]].drop_duplicates()
    j = md.merge(win, on="subject_id"); j = j[(j.t >= j.t_admit) & (j.t <= j.t_disch)]
    u = pd.Series(j.drug_name.dropna().unique()); nm = dict(zip(u, [norm(x) for x in u]))
    gen = j.drug_name.map(nm)
    rx = pd.DataFrame({"hadm_id": j.hadm_id.values, "source_name": j.drug_name.values, "generic": gen.values,
                       "merge_class": "source_generic_name", "atc_src": j.atc_code.values}).dropna(subset=["generic"])
    rx = rx[rx.generic != ""]
    # bicarbonate: INSPIRE 'hco3' is ARTERIAL BLOOD GAS HCO3 (parameters.csv); v2 item 50882 is serum bicarbonate -> not merged
    x = f["x"].numpy().copy(); obs = np.ones_like(x, bool)
    i, k = NAMES.index("lab_bicarbonate"), NAMES.index("lab_bicarbonate_missing")
    x[:, i] = 0.0; x[:, k] = 1.0; obs[:, i] = False
    par = pd.read_csv(f"{I}/parameters.csv"); par = par[par.Table == "labs"].set_index("Label").Unit.to_dict()
    rep = {"dx": coverage(dx), "px": coverage(px),
           "dx_purity_of_mapped_pairs": dx[dx.confidence != "unmapped"].purity.describe().round(3).to_dict(),
           "lab_units_parameters_csv": {k_: par.get(k_) for k_ in ["creatinine", "sodium", "potassium", "chloride", "hco3", "bun", "glucose",
                                                                    "hb", "wbc", "platelet", "total_bilirubin", "albumin", "lacate", "ptinr", "calcium"]},
           "bicarbonate": "set missing for all INSPIRE visits: hco3 is arterial blood gas, not serum (v2 external merged it)",
           "labels_reused_from": "external/inspire (build_external.py)", "features_reused_from": "external/inspire/feats.pt"}
    save("inspire", V, dx, px, rx, pd.read_parquet(f"{E}/dl.parquet"), x, obs, f["transe"].numpy(), rep)

# ======================================================================================= HiRID
def do_hirid():
    log("HiRID"); T = f"{C.HIRID_ROOT}/tables"; D = f"{C.HIRID_ROOT}/processed/v2_external"
    OBS = f"{T}/observation_tables_parquet/observation_tables/parquet/*.parquet"; PHA = f"{T}/pharma_records_parquet/pharma_records/parquet/*.parquet"
    GEN, REF = f"{T}/reference_data/general_table.csv", f"{T}/reference_data/hirid_variable_reference.csv"
    C.need(GEN, REF, f"{D}/feats.pt", f"{D}/feature_observed.npz", f"{D}/conversion.json")
    con.sql(f"CREATE OR REPLACE TABLE g AS SELECT patientid, admissiontime::TIMESTAMP adm, discharge_status FROM read_csv_auto('{GEN}')")
    log("   ICU LoS proxy + quality checks")
    q = con.sql(f"""WITH o AS (SELECT patientid, max(datetime) last_obs, max(datetime) FILTER (WHERE variableid = 200) last_hr,
                         count(*) n_obs FROM '{OBS}' JOIN g USING(patientid)
                         WHERE datetime >= g.adm AND (coalesce(status, 0)::BIGINT & 2) = 0 GROUP BY 1),
                     p AS (SELECT patientid, max(givenat) last_pharma FROM '{PHA}' WHERE (coalesce(recordstatus, 0)::BIGINT & 34) = 0 GROUP BY 1)
                    SELECT g.patientid hadm_id, g.adm, g.discharge_status, o.last_obs, o.last_hr, o.n_obs, p.last_pharma
                    FROM g LEFT JOIN o USING(patientid) LEFT JOIN p USING(patientid) ORDER BY 1""").df()
    los = (q.last_obs - q.adm).dt.total_seconds() / 86400
    hrgap = (q.last_obs - q.last_hr).dt.total_seconds() / 3600
    phgap = (q.last_pharma - q.last_obs).dt.total_seconds() / 3600
    log("   APACHE II/IV admission groups")
    ap_ = con.sql(f"""SELECT patientid hadm_id, variableid, arg_min(value, datetime) v, min(datetime) t FROM '{OBS}'
                     WHERE variableid IN (9990002, 9990004) AND value IS NOT NULL GROUP BY 1, 2""").df()
    a2 = ap_[ap_.variableid == 9990002].set_index("hadm_id"); a4 = ap_[ap_.variableid == 9990004].set_index("hadm_id")
    log("   pharma administrations")
    ref = pd.read_csv(REF, encoding="utf-8-sig"); ref.columns = ["src", "id", "name", "unit", "info"]
    con.register("ref", ref[ref.src == "Pharma"][["id", "name"]].drop_duplicates("id"))
    con.register("st", pd.DataFrame({"patientid": q.hadm_id, "last_obs": q.last_obs}))
    ph = con.sql(f"""SELECT DISTINCT p.patientid hadm_id, p.pharmaid, r.name FROM '{PHA}' p JOIN g USING(patientid)
                     JOIN st USING(patientid) LEFT JOIN ref r ON r.id = p.pharmaid
                     WHERE (coalesce(p.recordstatus, 0)::BIGINT & 34) = 0 AND p.givenat >= g.adm
                       AND (st.last_obs IS NULL OR p.givenat <= st.last_obs)""").df()
    nn = {n: norm(n) for n in ph.name.dropna().unique()}
    lk = {n: brand_lookup(nn[n]) for n in nn}
    gen = ph.name.map(lambda n: lk[n][0] if n in lk else None); cls = ph.name.map(lambda n: lk[n][1] if n in lk else "unmapped")
    rx = pd.DataFrame({"hadm_id": ph.hadm_id.values, "source_name": ph.name.fillna("pharmaid " + ph.pharmaid.astype(str)).values,
                       "generic": np.where(gen.notna(), gen, ph.name.map(lambda n: nn.get(n, "") if isinstance(n, str) else "").values),
                       "merge_class": cls.values, "atc_src": None, "pharmaid": ph.pharmaid.values})
    v = pd.read_parquet(f"{D}/visits.parquet"); f = torch.load(f"{D}/feats.pt", weights_only=False)
    ob = np.load(f"{D}/feature_observed.npz", allow_pickle=True)
    assert list(f["names"]) == NAMES and list(ob["names"]) == NAMES and (ob["source_stay_id"] == v.hadm_id.values).all()
    assert (v.hadm_id.values == q.hadm_id.values).all()
    x = f["x"].numpy().copy(); obs = ob["observed"].astype(bool)
    islab = np.array([n.startswith("lab_") and n != "lab_abnormal_fraction" for n in NAMES])
    x[:, ~islab] = np.where(obs[:, ~islab], x[:, ~islab], 0.0)          # unavailable non-lab fields -> 0 (+ flags in build)
    for n in LAB16:
        i, k = NAMES.index(f"lab_{n}"), NAMES.index(f"lab_{n}_missing")
        miss = ~obs[:, i]; x[miss, i] = 0.0; x[miss, k] = 1.0; obs[:, k] = True
    hid = q.hadm_id.values
    V = pd.DataFrame({"subject": "hirid:" + pd.Series(hid).astype(str), "hadm_id": hid, "t_admit": 0.0, "t_disch": los.values,
                      "split_source": None, "y_mort": pd.NA, "y_readm": pd.NA, "y_los": pd.NA, "m_mr": False, "m_los": False,
                      "m_drug": False, "core_mr": False, "core_los": False, "core_drug": False, "elig2": False,
                      "next_planned": None, "subgroup": "icu stay", "y_readm_unplanned": pd.NA, "expire_current": np.nan,
                      "y_readm15_disch": np.nan, "m_readm15_disch": False,
                      "r_readm15_disch": "HiRID: stays cannot be linked to a person; no readmission observable",
                      "icu_los_days": los.values, "icu_los_capped_28d": (los >= 27.99).values,
                      "apache2": a2.v.reindex(hid).values, "apache4": a4.v.reindex(hid).values,
                      "apache_hours_after_admission": ((pd.concat([a2.t, a4.t], axis=1).min(axis=1).reindex(hid).values - q.adm.values)
                                                       / np.timedelta64(1, "h"))})
    empty = pd.DataFrame({"hadm_id": pd.Series(dtype="int64"), "code_system": pd.Series(dtype=str), "source_code": pd.Series(dtype=str),
                          "concept": pd.Series(dtype=str), "method": pd.Series(dtype=str), "confidence": pd.Series(dtype=str)})
    cv = json.load(open(f"{D}/conversion.json"))
    rep = {"icu_los_proxy": {"definition": "last valid (not invalidated) observation time - ICU admission time",
                             "stays": int(len(q)), "stays_without_observations": int(q.last_obs.isna().sum()),
                             "median_days": float(np.nanmedian(los)), "p99_days": float(np.nanpercentile(los, 99)),
                             "stays_at_28d_cap": int((los >= 27.99).sum()),
                             "hours_last_heart_rate_before_last_obs_p50_p90_p99": [float(np.nanpercentile(hrgap, p)) for p in (50, 90, 99)],
                             "stays_with_drug_given_gt1h_after_last_obs": int((phgap > 1).sum()),
                             "stays_under_2h": int((los < 2 / 24).sum()), "icu_discharge_status_dead_pct": float(100 * (q.discharge_status == "dead").mean())},
           "apache": {"stays_with_apache2": int(a2.index.isin(hid).sum()), "stays_with_apache4": int(a4.index.isin(hid).sum()),
                      "first_record_hours_p50_p90_p99": [float(np.nanpercentile(V.apache_hours_after_admission, p)) for p in (50, 90, 99)],
                      "recorded_within_24h_pct": float(100 * (V.apache_hours_after_admission <= 24).mean())},
           "drug_records_by_class": rx.merge_class.value_counts().to_dict(),
           "lab_mapping": cv["mapping"], "lab_assay_note": cv["assay_differences"], "lab_timing_note": cv["timing"],
           "features_reused_from": f"{D}/feats.pt (hirid_workflow convert_frozen.py)"}
    save("hirid", V, empty.assign(is_primary=False), empty, rx, pd.DataFrame({"hadm_id": pd.Series(dtype="int64"), "atc4": pd.Series(dtype=str)}),
         x, obs, np.zeros((len(V), 128), np.float32), rep)

for ds in args.datasets.split(","):
    {"mimic4": do_mimic4, "mimic3": do_mimic3, "inspire": do_inspire, "hirid": do_hirid}[ds]()
C.dump({"stage": "extract_sources", "args": vars(args), "code": C.code_version()}, f"{C.STAGE}/manifest_{'_'.join(args.datasets.split(','))}.json")
log("DONE stage 1 ->", C.STAGE)
