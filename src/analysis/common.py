"""Shared helpers for the dataset analyses (MIMIC-IV reference vocabularies, drug-name rule, printing)."""
import os, re, json, warnings, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr"))
P4, P4V2 = f"{BASE}/processed", f"{BASE}/processed/v2"
pd.set_option("display.width", 220); pd.set_option("display.max_columns", 40); pd.set_option("display.max_colwidth", 40)
LABS = {50912: "creatinine", 50983: "sodium", 50971: "potassium", 50902: "chloride", 50882: "bicarbonate",
        51006: "bun", 50931: "glucose", 51222: "hemoglobin", 51301: "wbc", 51265: "platelets",
        50885: "bilirubin", 50862: "albumin", 50813: "lactate", 51237: "inr", 50960: "magnesium", 50893: "calcium"}
BAD_ATC = ["G01AF", "V04CC", "C05BB"]

def sec(t): print("\n" + "=" * 100 + "\n" + t + "\n" + "=" * 100, flush=True)
def pct(a, b): return f"{100 * a / max(b, 1):.1f}%"
def dist(s, name, top=15):
    vc = s.value_counts(dropna=False)
    out = pd.DataFrame({"n": vc, "%": (100 * vc / vc.sum()).round(1)}).head(top)
    print(f"-- {name} ({s.nunique(dropna=False)} distinct)"); print(out.to_string())
def peek(df, name, n=3):
    print(f"-- {name}: {df.shape[1]} columns"); print(df.head(n).to_string(index=False))
def norm_drug(s):
    s = s.astype(str).str.lower().str.replace("*nf*", "", regex=False).str.replace(r"[^a-z0-9]+", " ", regex=True).str.strip()
    return s.where(~s.str.contains(r"\bflush\b", regex=True) & (s != ""))
def los_bucket(days):
    d = np.floor(days)
    return pd.Series(np.select([d < 1, d <= 7, d <= 14], [0, d, 8], default=9), index=days.index).where(days.notna())

def ref():
    """MIMIC-IV reference: vocabularies the trained models know + label rates."""
    R = {}
    R["dx_ccs"] = set(pd.read_csv(f"{P4}/vocab_dx.csv", dtype=str).dx_ccs)
    R["px_ccs"] = set(pd.read_csv(f"{P4}/vocab_px.csv", dtype=str).px_ccs)
    R["ndc"] = set(pd.read_csv(f"{P4}/vocab_rx.csv", dtype=str).ndc)
    R["drug_names"] = set(pd.read_csv(f"{P4V2}/vocab_drug_v2.csv", dtype=str).name)
    R["atc4"] = set(json.load(open(f"{P4V2}/drug_vocab_v2.json")))
    try:
        import torch
        R["feat_names"] = list(torch.load(f"{P4V2}/visit_feats_v2.pt", weights_only=False)["names"])
    except Exception as e:
        R["feat_names"] = []; print("(could not load visit feature names:", e, ")")
    v = pd.read_parquet(f"{P4}/visits.parquet", columns=["subject_id", "hadm_id", "n_visits", "hospital_expire_flag", "los_days"])
    l = pd.read_parquet(f"{P4}/labels.parquet")
    R["iv"] = {"patients": v.subject_id.nunique(), "visits": len(v),
               "pct_patients_2plus": 100 * (v.groupby("subject_id").size() >= 2).mean(),
               "inhosp_mort": 100 * v.hospital_expire_flag.mean(),
               "next_mort": 100 * l.y_mort.dropna().astype(float).mean(),
               "readm15": 100 * l.y_readm.dropna().astype(float).mean(),
               "los_dist": (100 * l.y_los.dropna().astype(int).value_counts(normalize=True)).sort_index().round(1),
               "median_los": v.los_days.median()}
    print(f"MIMIC-IV reference loaded: {len(R['dx_ccs'])} dx CCS | {len(R['px_ccs'])} px CCS | {len(R['ndc']):,} NDC (v1) | "
          f"{len(R['drug_names']):,} drug names (v2) | {len(R['atc4'])} ATC-4 labels (v2) | {len(R['feat_names'])} visit features")
    return R

def compare_rates(name, d, R):
    iv = R["iv"]
    rows = [("patients", f"{iv['patients']:,}", f"{d['patients']:,}"), ("visits/admissions", f"{iv['visits']:,}", f"{d['visits']:,}"),
            ("patients with >= 2 visits", f"{iv['pct_patients_2plus']:.1f}%", f"{d['pct_patients_2plus']:.1f}%"),
            ("median length of stay (days)", f"{iv['median_los']:.1f}", f"{d['median_los']:.1f}"),
            ("in-hospital death (per visit)", f"{iv['inhosp_mort']:.2f}%", f"{d['inhosp_mort']:.2f}%"),
            ("death in NEXT admission (paper label)", f"{iv['next_mort']:.2f}%", f"{d['next_mort']:.2f}%"),
            ("readmission < 15 days (paper label)", f"{iv['readm15']:.2f}%", f"{d['readm15']:.2f}%")]
    print(pd.DataFrame(rows, columns=["quantity", "MIMIC-IV (training data)", name]).to_string(index=False))
    if "los_dist" in d:
        t = pd.DataFrame({"MIMIC-IV %": iv["los_dist"], f"{name} %": d["los_dist"]}).fillna(0)
        t.index.name = "LoS class"; print("-- length-of-stay classes (0: <1 day, 1-7: days, 8: 8-14 days, 9: >14 days)"); print(t.T.to_string())
