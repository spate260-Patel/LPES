"""Convert raw HiRID to the existing v2 external format, with explicit missing inputs.

Reads existing source-fitted statistics; never estimates scaling or labels on HiRID.
This prepares a diagnostic forward pass, not a four-task performance benchmark.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import tempfile

from common import ROOT, connect, discover, literal, reader, write_json
from frozen_contract import (ALL_LABS, LABS, BLOCKERS, UNAVAILABLE, build_features,
                             sha256, unit, validate_dictionary, validate_stats)


def file_signature(path):
    s = path.stat()
    return {'path': str(path.resolve()), 'bytes': s.st_size, 'mtime_ns': s.st_mtime_ns}


def validate_target_units(rows):
    """The original prep script did not save units; verify the original itemids on disk."""
    grouped = {itemid: [] for itemid in ALL_LABS.values()}
    for row in rows:
        grouped[int(row['itemid'])].append(row)
    result = {}
    for name, itemid in ALL_LABS.items():
        expected = LABS[name][3] if name in LABS else 'meq/l'
        rr = grouped[itemid]
        actual = {unit(r['valueuom']) for r in rr if r['rows'] > 0}
        if not actual or actual - {'', expected} or (expected and expected not in actual):
            raise ValueError(f'Original MIMIC unit mismatch for {name}/{itemid}: {sorted(actual)}; expected {expected!r}')
        result[name] = {'itemid': itemid, 'target_unit': expected, 'unit_counts': rr,
                        'missing_unit_rows': sum(r['rows'] for r in rr if not unit(r['valueuom']))}
    return result


def target_units(con, root, base, stats_hash):
    path = base / 'dataset/mimic-iv-3.1/hosp/labevents.csv.gz'
    if not path.is_file():
        raise FileNotFoundError(f'Need original MIMIC lab units (not new statistics): {path}')
    signature = {'source': file_signature(path), 'saved_stats_sha256': stats_hash,
                 'itemids': sorted(ALL_LABS.values())}
    cache = root / 'reports/v2_target_units.json'
    if cache.is_file():
        previous = json.loads(cache.read_text())
        if previous.get('signature') == signature:
            validate_target_units(previous['rows'])
            return previous
    print('Checking original MIMIC valueuom for the 16 saved lab itemids (one source scan; cached).', flush=True)
    ids = ','.join(str(n) for n in ALL_LABS.values())
    frame = con.execute(f'''SELECT itemid::BIGINT AS itemid, valueuom, count(*)::BIGINT AS rows
        FROM {reader([path])} WHERE hadm_id IS NOT NULL AND valuenum IS NOT NULL
        AND itemid IN ({ids}) GROUP BY itemid, valueuom ORDER BY itemid, valueuom''').fetchdf()
    rows = json.loads(frame.to_json(orient='records'))
    checks = validate_target_units(rows)
    result = {'signature': signature, 'rows': rows, 'checks': checks,
              'purpose': 'Verify native source units only; no normalization, embeddings or parameters estimated.'}
    cache.parent.mkdir(parents=True, exist_ok=True)
    write_json(cache, result)
    return result


def select_last_labs(con, mapping):
    """Resolve corrections before validity filtering, then select last measured value.

    No early-prediction horizon is claimed: source v2 summarizes whole encounters.
    Arterial/venous/bedside assays are retained as cross-dataset assay differences.
    """
    rows = ','.join(f"({r['variableid']},{literal(r['lab'])},{r['factor']!r})" for r in mapping)
    con.execute(f'''CREATE TEMP TABLE lab_mapping AS SELECT * FROM (VALUES {rows})
        AS m(variableid,lab,factor)''')
    con.execute('''CREATE TEMP TABLE candidate_lab_rows AS
        SELECT o.patientid, o.variableid, m.lab, o.datetime, o.entertime, o.status, o.type,
               o.value::DOUBLE AS source_value, o.value::DOUBLE*m.factor AS target_value,
               g.admissiontime
        FROM observations o JOIN lab_mapping m USING(variableid)
        JOIN general g ON o.patientid=g.patientid''')
    con.execute('''CREATE TEMP TABLE corrected_lab_rows AS SELECT * EXCLUDE(rn) FROM (
        SELECT *, row_number() OVER(PARTITION BY patientid,variableid,datetime
            ORDER BY entertime DESC NULLS LAST,
            CASE upper(type) WHEN 'C' THEN 2 WHEN 'F' THEN 1 ELSE 0 END DESC,
            status DESC NULLS LAST, source_value DESC NULLS LAST) AS rn
        FROM candidate_lab_rows) WHERE rn=1''')
    # 1=out of range; 2=invalidated; 32=not measured; 64/128=censored bounds.
    # Unknown status, preliminary labs and unknown result type are excluded explicitly.
    valid = ("datetime IS NOT NULL AND admissiontime IS NOT NULL AND datetime>=admissiontime "
             "AND isfinite(target_value) AND status IS NOT NULL AND (status::BIGINT & 227)=0 "
             "AND (type IS NULL OR upper(trim(type)) IN ('','C','F'))")
    con.execute(f'''CREATE TEMP TABLE last_labs AS SELECT * EXCLUDE(rn) FROM (
        SELECT *,row_number() OVER(PARTITION BY patientid,lab
        ORDER BY datetime DESC,entertime DESC NULLS LAST,variableid,source_value DESC) AS rn
        FROM corrected_lab_rows WHERE {valid}) WHERE rn=1''')
    counts = con.execute(f'''SELECT lab, count(*) AS corrected_rows,
        count(*) FILTER(WHERE {valid}) AS valid_rows,
        count(*) FILTER(WHERE status IS NULL) AS unknown_status_rows,
        count(*) FILTER(WHERE (status::BIGINT & 227)!=0) AS excluded_status_rows,
        count(*) FILTER(WHERE upper(trim(type))='P') AS preliminary_rows,
        count(*) FILTER(WHERE type IS NOT NULL AND upper(trim(type)) NOT IN ('','C','F','P')) AS unknown_result_type_rows,
        count(*) FILTER(WHERE datetime<admissiontime) AS before_icu_admission_rows,
        count(*) FILTER(WHERE datetime IS NULL OR admissiontime IS NULL) AS unknown_time_rows,
        count(*) FILTER(WHERE target_value IS NULL OR NOT isfinite(target_value)) AS nonfinite_rows
        FROM corrected_lab_rows GROUP BY lab ORDER BY lab''').fetchdf()
    return json.loads(counts.to_json(orient='records'))


def visits_query():
    return '''SELECT patientid::BIGINT AS hadm_id, patientid::BIGINT AS source_stay_id,
        NULL::BIGINT AS subject_id, admissiontime AS admittime,
        age AS source_age, sex AS source_sex, discharge_status AS source_icu_discharge_status,
        0::BIGINT AS visit_idx, 0::FLOAT AS t_rel_days,
        NULL::INTEGER AS y_mort,NULL::INTEGER AS y_readm,NULL::INTEGER AS y_los,
        false AS m_mr,false AS elig2,false AS m_drug,
        false AS core_mr,false AS core_los,false AS core_drug
        FROM general ORDER BY patientid'''


def convert(root, base, out=None):
    import numpy as np
    import torch
    root, base = Path(root).resolve(), Path(base).resolve()
    out = Path(out or root / 'processed/v2_external').resolve()
    # Derived records never overwrite the source checkpoint directory or extracted data.
    if not out.is_relative_to(root / 'processed'):
        raise ValueError('Output must be a new directory under HIRID_ROOT/processed')
    if out.exists():
        raise FileExistsError(f'Output already exists; keep it or choose a new --out: {out}')
    stats_path = base / 'processed/v2/feat_stats_v2.json'
    digest = sha256(stats_path)
    stats = json.loads(stats_path.read_text())
    names = validate_stats(stats)
    con = connect(root)
    work = None
    try:
        groups = discover(con, root)
        for table in ('general', 'observations', 'reference_hirid_variable_reference'):
            if table not in groups:
                raise ValueError(f'Missing required table {table}')
        dictionary = con.execute('SELECT * FROM reference_hirid_variable_reference').fetchdf()
        dictionary = dictionary.rename(columns={c: {'source table': 'Source Table', 'id': 'ID',
            'variable name': 'Variable Name', 'unit': 'Unit'}.get(c, c) for c in dictionary.columns})
        mapping = validate_dictionary(json.loads(dictionary.to_json(orient='records')))
        n, unique, null_ids, null_times = con.execute('''SELECT count(*),count(DISTINCT patientid),
            count(*) FILTER(WHERE patientid IS NULL),count(*) FILTER(WHERE admissiontime IS NULL) FROM general''').fetchone()
        if not n or n != unique or null_ids or null_times:
            raise ValueError('General table must contain unique nonnull stay IDs and admission times')
        units = target_units(con, root, base, digest)
        print(f'Mapping {n:,} stays using raw measured labs and saved MIMIC statistics.', flush=True)
        exclusions = select_last_labs(con, mapping)
        general = con.execute('SELECT patientid,age,sex FROM general ORDER BY patientid').fetchdf()
        last = con.execute('SELECT patientid,lab,target_value FROM last_labs ORDER BY patientid,lab').fetchdf()
        x, observed, coverage = build_features(
            json.loads(general.to_json(orient='records')), json.loads(last.to_json(orient='records')), stats)
        out.parent.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix='.v2_external_incomplete_', dir=out.parent))
        def parquet(query, name):
            con.execute(f'COPY ({query}) TO {literal(work / name)} (FORMAT PARQUET, COMPRESSION ZSTD)')
        parquet(visits_query(), 'visits.parquet')
        parquet('SELECT * FROM last_labs ORDER BY patientid,lab', 'last_labs.parquet')
        for name in ('dx', 'prim', 'px', 'rx', 'dl'):
            key = 'name' if name == 'rx' else 'atc4' if name == 'dl' else 'ccs'
            parquet(f'SELECT NULL::BIGINT AS hadm_id,NULL::VARCHAR AS {key} WHERE false', f'{name}.parquet')
        torch.save({'x': torch.from_numpy(x), 'names': names,
                    'transe': torch.zeros((n, 128), dtype=torch.float32)}, work / 'feats.pt')
        np.savez_compressed(work / 'feature_observed.npz', observed=observed,
                            source_stay_id=general.patientid.to_numpy(), names=np.array(names))
        manifest = {'complete': True, 'mode': 'frozen_missing_input_diagnostic', 'stays': n,
            'clinical_features': len(names), 'transe_dimensions': 128, 'feature_names': names,
            'source_stats': str(stats_path), 'source_stats_sha256': digest,
            'source_base': str(base), 'source_units': units, 'mapping': mapping,
            'lab_coverage': coverage, 'lab_row_exclusions': exclusions,
            'source_files': {k: [file_signature(p) for p in groups[k]] for k in
                             ('general', 'observations', 'reference_hirid_variable_reference')},
            'observed_features_per_column': dict(zip(names, observed.sum(0).tolist())),
            'input_limitations': UNAVAILABLE, 'scoring_blockers': BLOCKERS,
            'scorable_stays': {k: 0 for k in ('mort', 'readm', 'los', 'drug')},
            'history': 'visit_idx/t_rel_days=0 only for sampler; subject_id NULL means unknown person identity.',
            'timing': 'Last valid measurement over observed ICU encounter, not a prospective/24-hour test; '
                      'original v2 used last hospital-encounter labs. ICU and hospital windows differ.',
            'assay_differences': 'Blood/serum and bedside/central assays, and arterial/venous lactate may differ; '
                                 'this is an explicit missing-input diagnostic, not verified clinical equivalence.',
            'lab_absence': 'Missing flags mean no accepted mapped measurement, including exclusions; '
                           'no_labs is source-mean imputed because all original hospital lab events are unavailable.',
            'graph_edges_added': 0, 'external_isolated_stays': n, 'fitted_parameters': 0}
        manifest['converter_code_sha256'] = {p.name: sha256(p) for p in
            (Path(__file__), Path(__file__).with_name('frozen_contract.py'),
             Path(__file__).with_name('common.py'))}
        if sha256(stats_path) != digest:
            raise RuntimeError('Source statistics changed during conversion')
        manifest['files_sha256'] = {p.name: sha256(p) for p in sorted(work.iterdir()) if p.is_file()}
        write_json(work / 'conversion.json', manifest)
        # Publish only once all artifacts and integrity checks succeed.
        os.rename(work, out)
        work = None
        root.joinpath('reports').mkdir(parents=True, exist_ok=True)
        write_json(root / 'reports/frozen_conversion.json', {'output': str(out), **manifest})
        print('CONVERSION COMPLETE:', out, flush=True)
        print('All original-task scoring masks are false; graph diagnostic only. No training.', flush=True)
        return manifest
    finally:
        con.close()
        if work is not None:
            shutil.rmtree(work)


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--base', type=Path, default=Path(os.environ.get('MIGHTEHR_BASE', '~/lpes/mightehr')).expanduser())
    parser.add_argument('--out', type=Path)
    a = parser.parse_args()
    convert(a.root, a.base, a.out)
