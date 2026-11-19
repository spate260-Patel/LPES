"""Scan every extracted table: exact counts/nulls, schema, per-variable and per-drug summaries.

Distinct estimates and reservoir quantiles are explicitly approximate. No row samples
or admission IDs are written to the aggregate report. All outputs stay under HIRID_ROOT.
"""
import argparse
import json
from pathlib import Path
from common import ROOT, connect, discover, ident, write_json


def records(df):
    return json.loads(df.to_json(orient='records', date_format='iso'))


def audit(root):
    con = connect(root); groups = discover(con, root)
    out = root / 'reports'; out.mkdir(parents=True, exist_ok=True)
    inventory, profiles = [], []
    for name, paths in groups.items():
        table = ident(name)
        schema = con.execute(f'DESCRIBE {table}').fetchall()
        n = con.execute(f'SELECT count(*) FROM {table}').fetchone()[0]
        inventory.append({'table': name, 'rows': n, 'partitions': len(paths),
                          'columns': [{'name': c[0], 'type': c[1]} for c in schema]})
        print(f'{name}: {n:,} rows, {len(schema)} columns, {len(paths)} files', flush=True)
        for col, dtype, *_ in schema:
            q = ident(col)
            numeric = any(t in dtype.upper() for t in ('INT', 'DOUBLE', 'FLOAT', 'DECIMAL', 'REAL'))
            expr = f'count(*)-count({q}) AS nulls, approx_count_distinct({q}) AS approx_distinct'
            if numeric:
                v = f'try_cast({q} AS DOUBLE)'
                expr += (f', count(*) FILTER (WHERE {q} IS NOT NULL AND NOT isfinite({v})) AS nonfinite'
                         f', min({v}) FILTER (WHERE isfinite({v})) AS minimum'
                         f', max({v}) FILTER (WHERE isfinite({v})) AS maximum'
                         f', avg({v}) FILTER (WHERE isfinite({v})) AS mean'
                         f', stddev_samp({v}) FILTER (WHERE isfinite({v})) AS stddev'
                         f', reservoir_quantile({v}, [0.01,0.25,0.5,0.75,0.99], 8192)'
                         f' FILTER (WHERE isfinite({v})) AS approximate_quantiles')
            elif any(t in dtype.upper() for t in ('TIMESTAMP', 'DATE')):
                expr += f', cast(min({q}) AS VARCHAR) AS minimum, cast(max({q}) AS VARCHAR) AS maximum'
            frame = con.execute(f'SELECT {expr} FROM {table}').fetchdf()
            row = records(frame)[0]
            profiles.append({'table': name, 'column': col, 'type': dtype, 'rows': n, **row})
            if col in ('sex','discharge_status','status','recordstatus','doseunit','route','type','typeid','subtypeid'):
                dist = con.execute(f'SELECT {q}, count(*) AS rows FROM {table} GROUP BY {q} ORDER BY rows DESC').fetchdf()
                dist.to_csv(out / f'{name}_{col}_counts.csv', index=False)
    write_json(out / 'inventory.json', inventory)
    write_json(out / 'column_profiles.json', profiles)

    obs_cols = set()
    if 'observations' in groups:
        obs_cols = {r[0] for r in con.execute('DESCRIBE observations').fetchall()}
        status = ('count(*) FILTER (WHERE (try_cast(status AS BIGINT) & 2)!=0) AS invalidated_rows,'
                  'count(*) FILTER (WHERE (try_cast(status AS BIGINT) & 32)!=0) AS not_measured_rows,'
                  if 'status' in obs_cols else '')
        frame = con.execute(f'''SELECT variableid, count(*) AS rows,
            count(DISTINCT patientid) AS admissions_with_any_row, count(value) AS nonnull_values,
            {status}
            min(try_cast(value AS DOUBLE)) FILTER(WHERE isfinite(try_cast(value AS DOUBLE))) AS minimum,
            max(try_cast(value AS DOUBLE)) FILTER(WHERE isfinite(try_cast(value AS DOUBLE))) AS maximum,
            avg(try_cast(value AS DOUBLE)) FILTER(WHERE isfinite(try_cast(value AS DOUBLE))) AS mean,
            reservoir_quantile(try_cast(value AS DOUBLE), [0.01,0.25,0.5,0.75,0.99], 8192)
              FILTER(WHERE isfinite(try_cast(value AS DOUBLE))) AS approximate_quantiles
            FROM observations GROUP BY variableid ORDER BY variableid''').fetchdf()
        frame.to_csv(out / 'observation_variables.csv', index=False)
        if 'entertime' in obs_cols:
            lag = con.execute('''SELECT count(*) AS rows,
                count(*) FILTER(WHERE entertime IS NULL) AS missing_entrytime,
                count(*) FILTER(WHERE entertime < datetime) AS negative_entry_lag_rows,
                reservoir_quantile(epoch(try_cast(entertime AS TIMESTAMP)-try_cast(datetime AS TIMESTAMP))/3600,
                  [0.01,0.5,0.9,0.99],8192) AS approximate_entry_lag_hours FROM observations''').fetchdf()
            write_json(out / 'availability_lags.json', records(lag))
    if 'pharma' in groups:
        cols = {r[0] for r in con.execute('DESCRIBE pharma').fetchall()}
        extra = ', doseunit' if 'doseunit' in cols else ''
        con.execute(f'''SELECT pharmaid{extra}, count(*) AS rows,
            count(DISTINCT patientid) AS admissions_with_any_row
            FROM pharma GROUP BY pharmaid{extra} ORDER BY pharmaid''').fetchdf().to_csv(out / 'pharma_variables.csv', index=False)
    general = next((r for r in inventory if r['table'] == 'general'), None)
    have_mort = general and any(c['name'] == 'discharge_status' for c in general['columns'])
    tasks = {
      'original_v2_checkpoint_zero_shot': {'ready': False, 'reason': 'ICD/CCS graph inputs and longitudinal visit histories do not match HiRID; original mortality target is next-admission hospital death.'},
      'readmission': {'ready': False, 'reason': 'HiRID identifiers do not link repeat ICU stays to the same person.'},
      'next_admission_mortality': {'ready': False, 'reason': 'No cross-admission identity or next-admission label.'},
      'true_icu_length_of_stay': {'ready': False, 'reason': 'No verified discharge time in standard general table; last observation is a proxy.'},
      'icu_discharge_mortality_retraining': {'ready': bool(have_mort and {'entertime','status'} <= obs_cols), 'reason': 'Separate HiRID-only task, using documented 24-hour HR-supported cohort; not external validation of existing MIMIC weights.'},
      'drug_recommendation': {'ready': False, 'reason': 'Needs ingredient/ATC mapping and a specified future administration window; current prescriptions labels do not transfer directly.'}}
    write_json(out / 'task_compatibility.json', tasks)
    text = ['# HiRID full-table audit', '', 'All table rows are scanned. Row counts and null counts are exact.',
            'Distinct column counts and reservoir quantiles are approximate. Per-variable admission counts are exact.',
            'No patient-level examples are included. Each patientid denotes a stay; person-disjointness cannot be established.', '',
            '| Table | Rows | Columns | Files |', '|---|---:|---:|---:|']
    text += [f"| {r['table']} | {r['rows']:,} | {len(r['columns'])} | {r['partitions']} |" for r in inventory]
    text += ['', '## Task compatibility', ''] + [f"- {k}: {'READY' if v['ready'] else 'BLOCKED'} — {v['reason']}" for k,v in tasks.items()]
    text += ['', 'Files: inventory.json, column_profiles.json, observation_variables.csv, pharma_variables.csv,',
             'availability_lags.json, categorical count CSVs, and task_compatibility.json.',
             'Raw dictionary/reference tables remain in tables/reference_data/. Review units there before any cross-dataset mapping.']
    (out / 'audit.md').write_text('\n'.join(text) + '\n')
    print('AUDIT COMPLETE:', out / 'audit.md', flush=True)


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root', type=Path, default=ROOT)
    audit(p.parse_args().root)
