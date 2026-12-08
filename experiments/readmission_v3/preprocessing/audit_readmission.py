"""Readmission label and cohort audit (Priority 1). Aggregates only (counts < 10 suppressed).
Runs on the raw tables (Parquet copies) of MIMIC-IV 3.1 and MIMIC-III 1.4.

Eligibility here is the raw-table approximation of the project cohorts:
  core (v1/paper) = admission has >= 1 diagnosis, >= 1 procedure and >= 1 prescription with NDC != 0
  v2              = >= 1 diagnosis and >= 1 prescription with NDC != 0
Exact cohort counts after CCS mapping come from labels_v2.parquet later; differences are < 1%.

Track A  (existing benchmark, PyHealth): next admission exists and (next.admittime - admittime).days < 15.
Track B  (clinical): discharged alive; positive = next admission starting 0..H days after discharge (H = 15, 30);
         negative only if follow-up of H days is observed (MIMIC-IV: conservative per-patient data-end bound
         from anchor_year / anchor_year_group) and the patient did not die out of hospital within H days.
"""
import duckdb, sys, pathlib, json
import pandas as pd
PQ = pathlib.Path(sys.argv[1]); OUT = pathlib.Path(sys.argv[2]); OUT.mkdir(parents=True, exist_ok=True)
con = duckdb.connect(); con.execute("SET threads=8; SET memory_limit='100GB'")
L = []
def out(s=""): L.append(s); print(s, flush=True)
def md(df, sup=None):
    if sup is not None: df = df[df[sup] >= 10]
    if not len(df): out("_(none)_"); return
    out("| " + " | ".join(map(str, df.columns)) + " |"); out("|" + "---|" * len(df.columns))
    for r in df.itertuples(index=False):
        out("| " + " | ".join(f"{x:,.2f}" if isinstance(x, float) else (f"{x:,}" if isinstance(x, int) else str(x)) for x in r) + " |")
q = lambda s: con.execute(s).fetchdf()

SRC = {
 "MIMIC-IV 3.1": dict(A=f"'{PQ}/iv/hosp_admissions.parquet'", P=f"'{PQ}/iv/hosp_patients.parquet'", D=f"'{PQ}/iv/hosp_diagnoses_icd.parquet'",
                      X=f"'{PQ}/iv/hosp_procedures_icd.parquet'", R=f"'{PQ}/iv/hosp_prescriptions.parquet'", I=f"'{PQ}/iv/icu_icustays.parquet'",
                      dod="p.dod", end="make_date(p.anchor_year + 2020 - CAST(left(p.anchor_year_group, 4) AS INT), 1, 1)",
                      age="(p.anchor_age + year(a.admittime) - p.anchor_year)"),
 "MIMIC-III 1.4": dict(A=f"'{PQ}/iii/admissions.parquet'", P=f"'{PQ}/iii/patients.parquet'", D=f"'{PQ}/iii/diagnoses_icd.parquet'",
                       X=f"'{PQ}/iii/procedures_icd.parquet'", R=f"'{PQ}/iii/prescriptions.parquet'", I=f"'{PQ}/iii/icustays.parquet'",
                       dod="p.dod", end="NULL", age="date_diff('year', p.dob, a.admittime)"),
}
summary = {}
for name, s in SRC.items():
    out(f"\n## {name}\n")
    con.execute(f"""CREATE OR REPLACE TEMP TABLE v AS
      WITH a AS (SELECT subject_id, hadm_id, admittime, dischtime, hospital_expire_flag::INT died, admission_type, discharge_location FROM read_parquet({s['A']})),
      el AS (SELECT a.*,
         hadm_id IN (SELECT hadm_id FROM read_parquet({s['D']})) hd,
         hadm_id IN (SELECT hadm_id FROM read_parquet({s['X']})) hp,
         hadm_id IN (SELECT hadm_id FROM read_parquet({s['R']}) WHERE ndc IS NOT NULL AND trim(ndc) <> '0') hr,
         hadm_id IN (SELECT hadm_id FROM read_parquet({s['I']})) hicu FROM a)
      SELECT a.*, {s["age"]} AS age, {s['dod']} AS dod, {s['end']} AS data_end,
         lead(admittime) OVER w nadm, lead(admission_type) OVER w ntype, lead(died) OVER w ndied,
         lead(hadm_id IN (SELECT hadm_id FROM read_parquet({s['I']}))) OVER w nicu,
         row_number() OVER w - 1 vidx
      FROM el a JOIN read_parquet({s['P']}) p USING (subject_id)
      WINDOW w AS (PARTITION BY subject_id ORDER BY admittime, hadm_id)""")
    con.execute("""CREATE OR REPLACE TEMP TABLE v2 AS SELECT *,
        hd AND hp AND hr AS core, hd AND hr AS elig, nadm IS NOT NULL AS has_next,
        date_diff('day', admittime, nadm) AS gap_admit_days,
        epoch(nadm - dischtime) / 86400.0 AS gap_disch_days,
        epoch(dischtime - admittime) / 86400.0 AS los
        FROM v WHERE age >= 18 AND coalesce(admission_type, '') <> 'NEWBORN'""")
    n = con.execute("SELECT count(*), sum(elig::INT), sum(core::INT), count(DISTINCT subject_id) FROM v2").fetchone()
    out(f"Adult admissions {n[0]:,} (patients {n[3]:,}) | v2-eligible {int(n[1]):,} | core (v1) eligible {int(n[2]):,}  (newborns/children excluded)")

    out("\n### Track A (existing benchmark): who is in the readmission cohort?\n")
    for coh in ["core", "elig"]:
        r = con.execute(f"""SELECT count(*) n, sum(has_next::INT) nxt, sum((NOT has_next AND died=1)::INT) died_here,
              sum((NOT has_next AND died=0)::INT) never_back, sum((has_next AND gap_admit_days < 15)::INT) pos FROM v2 WHERE {coh}""").fetchone()
        out(f"- **{'core cohort (v1/test_core)' if coh == 'core' else 'v2 cohort'}**: {r[0]:,} eligible admissions -> "
            f"**{int(r[1]):,} in the readmission task** ({100*r[1]/r[0]:.1f}%); excluded: {int(r[3]):,} with no later admission "
            f"(discharged alive, never seen again), {int(r[2]):,} died in this admission. "
            f"Positives (admit-to-admit < 15 d) {int(r[4]):,} = **{100*r[4]/r[1]:.2f}%** of the task")
        summary[(name, coh, "A")] = dict(n=int(r[1]), pos=int(r[4]))

    out("\nTrack A positive rate by length of the CURRENT stay (admit-to-admit < 15 d is impossible once a stay lasts >= 15 d):\n")
    md(q("""SELECT CASE WHEN los < 1 THEN 'a) <1 d' WHEN los < 3 THEN 'b) 1-3 d' WHEN los < 7 THEN 'c) 3-7 d' WHEN los < 14 THEN 'd) 7-14 d'
              WHEN los < 15 THEN 'e) 14-15 d' ELSE 'f) >=15 d' END AS current_los, count(*) n,
              round(100*avg((gap_admit_days < 15)::INT), 2) AS trackA_pos_pct,
              round(100*avg((gap_disch_days <= 15)::INT), 2) AS disch15_pos_pct
            FROM v2 WHERE elig AND has_next GROUP BY 1 ORDER BY 1"""), "n")

    out("\n### Track B (clinical, discharge-based) cohort with follow-up / competing-death handling\n")
    for H in (15, 30):
        con.execute(f"""CREATE OR REPLACE TEMP TABLE b{H} AS SELECT *,
            (has_next AND gap_disch_days >= 0 AND gap_disch_days <= {H}) AS pos,
            (dod IS NOT NULL AND dod <= CAST(dischtime AS DATE) + INTERVAL {H} DAY) AS died_out,
            (data_end IS NOT NULL AND CAST(dischtime AS DATE) + INTERVAL {H} DAY > data_end) AS maybe_censored
            FROM v2 WHERE elig AND died = 0""")
        r = con.execute(f"""SELECT count(*), sum(pos::INT), sum((NOT pos AND died_out)::INT), sum((NOT pos AND NOT died_out AND maybe_censored)::INT),
              sum((has_next AND gap_disch_days < 0)::INT) FROM b{H}""").fetchone()
        kept = r[0] - r[2] - r[3]
        out(f"- **{H}-day**: {r[0]:,} v2-eligible alive discharges | positives {int(r[1]):,} | excluded: died out of hospital within {H} d "
            f"without readmission {int(r[2]):,}, follow-up not guaranteed (possible administrative censoring) {int(r[3]):,} | "
            f"overlapping next stay (gap < 0, not counted positive) {int(r[4]):,} -> **{kept:,} labelled, prevalence {100*r[1]/kept:.2f}%**")
        summary[(name, "elig", f"B{H}")] = dict(n=int(kept), pos=int(r[1]))
    out("\nShare of 30-day readmissions that are observation / elective / emergency stays (next admission type):\n")
    md(q("SELECT ntype AS next_admission_type, count(*) n, round(100*count(*)/sum(count(*)) OVER (), 1) pct FROM b30 WHERE pos GROUP BY 1 ORDER BY 2 DESC"), "n")

    out("\n### Label disagreement on the Track A cohort (v2 cohort, alive discharges with a next admission)\n")
    md(q("""SELECT (gap_admit_days < 15)::INT AS trackA_admit15, (gap_disch_days BETWEEN 0 AND 15)::INT AS disch15,
              (gap_disch_days BETWEEN 0 AND 30)::INT AS disch30, count(*) n FROM v2 WHERE elig AND has_next AND died = 0 GROUP BY ALL ORDER BY ALL"""), "n")

    out("\n### Time from discharge to next admission (v2 cohort, alive discharges with a next admission)\n")
    md(q("""SELECT CASE WHEN g < 0 THEN 'a) overlapping (<0)' WHEN g < 1 THEN 'b) <1 d' WHEN g <= 7 THEN 'c) 1-7 d' WHEN g <= 15 THEN 'd) 8-15 d'
              WHEN g <= 30 THEN 'e) 16-30 d' WHEN g <= 90 THEN 'f) 31-90 d' WHEN g <= 365 THEN 'g) 91-365 d' ELSE 'h) >1 y' END AS gap, count(*) n,
              round(100*count(*)/sum(count(*)) OVER (), 2) pct FROM (SELECT gap_disch_days g FROM v2 WHERE elig AND has_next AND died = 0) GROUP BY 1 ORDER BY 1"""), "n")

    out("\n### Repeat admissions and frequent readmitters (v2 cohort, Track A)\n")
    md(q("""WITH t AS (SELECT subject_id, count(*) n, sum((gap_admit_days < 15)::INT) pos FROM v2 WHERE elig AND has_next GROUP BY 1)
            SELECT CASE WHEN n = 1 THEN '1' WHEN n <= 3 THEN '2-3' WHEN n <= 10 THEN '4-10' ELSE '>10' END AS task_rows_per_patient,
                   count(*) patients, sum(n) task_rows, sum(pos) positives, round(100*sum(pos)/sum(n), 2) pos_pct,
                   round(100*sum(pos)/(SELECT sum(pos) FROM t), 1) pct_of_all_positives FROM t GROUP BY 1 ORDER BY 1"""), "patients")
    out("\nTrack A positive rate by prior hospitalisation history (the signal V2's history features only partly capture):\n")
    md(q("""WITH h AS (SELECT *, count(*) OVER (PARTITION BY subject_id ORDER BY admittime RANGE BETWEEN INTERVAL 365 DAY PRECEDING AND INTERVAL 1 SECOND PRECEDING) prev365,
                 lag(gap_admit_days) OVER (PARTITION BY subject_id ORDER BY admittime) prev_gap FROM v2)
            SELECT CASE WHEN prev365 = 0 THEN 'a) 0' WHEN prev365 = 1 THEN 'b) 1' WHEN prev365 <= 3 THEN 'c) 2-3' WHEN prev365 <= 6 THEN 'd) 4-6' ELSE 'e) 7+' END AS admissions_prev_365d,
                   count(*) n, round(100*avg((gap_admit_days < 15)::INT), 2) trackA_pos_pct,
                   round(100*avg((prev_gap < 15)::INT), 2) pct_whose_previous_admission_was_a_readmission
            FROM h WHERE elig AND has_next GROUP BY 1 ORDER BY 1"""), "n")
    out("\nTrack A positive rate by discharge location (available at discharge; not a V2 feature):\n")
    md(q("""SELECT coalesce(discharge_location, '(missing)') discharge_location, count(*) n, round(100*avg((gap_admit_days < 15)::INT), 2) trackA_pos_pct
            FROM v2 WHERE elig AND has_next GROUP BY 1 ORDER BY 2 DESC LIMIT 12"""), "n")

json.dump({f"{k[0]}|{k[1]}|{k[2]}": v for k, v in summary.items()}, open(OUT / "readmission_audit_summary.json", "w"), indent=1)
(OUT / "readmission_audit.md").write_text("# Readmission label and cohort audit\n\n" + __doc__ + "\n" + "\n".join(L) + "\n")
