"""HiRID extras for the combined graph (CPU, DuckDB, ~10-20 min).
Writes $MIGHTEHR_BASE/processed/combined/hirid/:
  stays.parquet   hadm_id (= HiRID patientid, one ICU stay), icu_los_days, apache2, apache4, apache_group (benchmark 18-group code)
  pharma.parquet  hadm_id, pharmaid, name      (administered drugs/fluids, one row per stay x pharmaid)
Rules
  ICU length of stay = last valid observation time - ICU admission time (HiRID covers ICU admission to discharge;
  the general table has no discharge time, so this is the standard proxy).
  APACHE group: earliest recorded APACHE II group (9990002); fall back to APACHE IV (9990004). Mapped to the
  unified 18 groups of the HiRID-ICU-Benchmark (Yeche et al. 2021, Table 7).
  Pharma: records with the 'invalidated' (2) or 'notified, not administered' (32) bit are dropped; only
  administrations between ICU admission and the last observation are kept.
HiRID cannot link stays to one person, so every stay is its own patient (no history, no readmission/next-visit labels).
"""
import os, time, json
import duckdb, pandas as pd

BASE = os.path.expanduser(os.environ.get("MIGHTEHR_BASE", "~/lpes/mightehr"))
HR = os.environ.get("HIRID_ROOT", f"/scratch/{os.environ['USER']}/lpes/datasets/hirid")
T = f"{HR}/tables"
OUT = f"{BASE}/processed/combined/hirid"; os.makedirs(OUT, exist_ok=True)
OBS = f"{T}/observation_tables_parquet/observation_tables/parquet/*.parquet"
PHA = f"{T}/pharma_records_parquet/pharma_records/parquet/*.parquet"
GEN = f"{T}/reference_data/general_table.csv"
REF = f"{T}/reference_data/hirid_variable_reference.csv"
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)

# HiRID-ICU-Benchmark Table 7: APACHE II / IV group code -> unified group (1..18)
APACHE2 = {98: 1, 99: 2, 100: 3, 101: 4, 102: 6, 106: 6, 103: 7, 104: 8, 105: 9, 107: 11, 108: 12, 109: 13,
           110: 14, 111: 15, 112: 16, 113: 17, 114: 17}
APACHE4 = {190: 1, 191: 2, 192: 3, 193: 4, 197: 6, 198: 6, 206: 6, 194: 7, 195: 8, 196: 9, 199: 11, 201: 12,
           200: 13, 202: 14, 203: 15, 204: 16, 205: 17}

con = duckdb.connect(); con.sql("SET enable_progress_bar=false")
con.sql(f"SET threads={os.cpu_count() or 4}")
con.sql(f"CREATE TABLE g AS SELECT patientid, admissiontime::TIMESTAMP AS adm FROM read_csv_auto('{GEN}')")
log("general:", con.sql("SELECT count(*) FROM g").fetchone()[0], "stays")

log("ICU length of stay (last valid observation)")
con.sql(f"""CREATE TABLE los AS SELECT o.patientid, max(o.datetime) AS last_obs
            FROM '{OBS}' o JOIN g USING(patientid)
            WHERE o.datetime >= g.adm AND (coalesce(o.status, 0)::BIGINT & 2) = 0 GROUP BY 1""")

log("APACHE groups")
ap = con.sql(f"""SELECT patientid, variableid, arg_min(value, datetime) AS v FROM '{OBS}'
                 WHERE variableid IN (9990002, 9990004) AND value IS NOT NULL GROUP BY 1, 2""").df()
ap = ap.pivot(index="patientid", columns="variableid", values="v").rename(columns={9990002: "apache2", 9990004: "apache4"})

st = con.sql("SELECT g.patientid, g.adm, l.last_obs FROM g LEFT JOIN los l USING(patientid) ORDER BY 1").df()
st["icu_los_days"] = (st.last_obs - st.adm).dt.total_seconds() / 86400
st = st.join(ap, on="patientid")
for c in ["apache2", "apache4"]:
    if c not in st: st[c] = pd.NA
g2 = st.apache2.map(lambda x: APACHE2.get(int(x)) if pd.notna(x) else None)
g4 = st.apache4.map(lambda x: APACHE4.get(int(x)) if pd.notna(x) else None)
st["apache_group"] = g2.where(g2.notna(), g4).astype("Int64")
st = st.rename(columns={"patientid": "hadm_id"})[["hadm_id", "icu_los_days", "apache2", "apache4", "apache_group"]]
st.to_parquet(f"{OUT}/stays.parquet", index=False)

log("pharma administrations")
ref = pd.read_csv(REF, encoding="utf-8-sig"); ref.columns = ["src", "id", "name", "unit", "info"]
ref = ref[ref.src == "Pharma"][["id", "name"]].drop_duplicates("id")
con.register("ref", ref)
ph = con.sql(f"""SELECT DISTINCT p.patientid AS hadm_id, p.pharmaid FROM '{PHA}' p
                 JOIN g USING(patientid) LEFT JOIN los l USING(patientid)
                 WHERE (coalesce(p.recordstatus, 0)::BIGINT & 34) = 0
                   AND p.givenat >= g.adm AND (l.last_obs IS NULL OR p.givenat <= l.last_obs)""").df()
ph = ph.merge(ref, left_on="pharmaid", right_on="id", how="left").drop(columns="id")
ph.to_parquet(f"{OUT}/pharma.parquet", index=False)

S = {"stays": int(len(st)), "with_los": int(st.icu_los_days.notna().sum()),
     "icu_los_days_median": float(st.icu_los_days.median()),
     "apache_group_coverage_pct": float(100 * st.apache_group.notna().mean()),
     "apache_group_counts": {str(k): int(v) for k, v in st.apache_group.value_counts().sort_index().items()},
     "pharma_pairs": int(len(ph)), "pharma_ids": int(ph.pharmaid.nunique()),
     "stays_with_pharma_pct": float(100 * st.hadm_id.isin(set(ph.hadm_id)).mean())}
json.dump(S, open(f"{OUT}/summary.json", "w"), indent=1)
log(json.dumps(S, indent=1))
log("DONE ->", OUT)
