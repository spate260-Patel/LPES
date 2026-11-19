"""Explicit HiRID -> existing v2 input contract. No parameters are estimated here."""
import hashlib
import json
import math
from pathlib import Path


# Analyte-specific physical unit conversions, applied BEFORE the saved clipping/scaling.
# Creatinine: NIDDK eGFR adult equations (umol/L / 88.4).
# Other SI factors: clinicaltrials.gov NCT02963493/SAP_002.pdf, SI conversion table.
# Urea -> BUN is nitrogen mass, not total urea mass (two N atoms: 28.0134 g/mol).
LABS = {
    'creatinine': (50912, (20000600,), 'umol/l', 'mg/dl', 1 / 88.4),
    'sodium': (50983, (20000400,), 'mmol/l', 'meq/l', 1.0),
    'potassium': (50971, (20000500,), 'mmol/l', 'meq/l', 1.0),
    'chloride': (50902, (24000439,), 'mmol/l', 'meq/l', 1.0),
    'bun': (51006, (20004100,), 'mmol/l', 'mg/dl', 2.80134),
    'glucose': (50931, (20005110, 24000523, 24000585), 'mmol/l', 'mg/dl', 18.0156),
    'hemoglobin': (51222, (20000900, 24000836), 'g/l', 'g/dl', 0.1),
    'wbc': (51301, (20000700,), 'giga/l', 'k/ul', 1.0),
    'platelets': (51265, (20000110,), 'giga/l', 'k/ul', 1.0),
    'bilirubin': (50885, (20004300,), 'umol/l', 'mg/dl', 1 / 17.1037),
    'albumin': (50862, (24000605,), 'g/l', 'g/dl', 0.1),
    'lactate': (50813, (24000524, 24000732, 24000485), 'mmol/l', 'mmol/l', 1.0),
    'inr': (51237, (24000567,), '', '', 1.0),
    'magnesium': (50960, (24000230,), 'mmol/l', 'mg/dl', 1 / 0.4114),
    'calcium': (50893, (20005100,), 'mmol/l', 'mg/dl', 1 / 0.2495),
}
ALL_LABS = {**{k: v[0] for k, v in LABS.items()}, 'bicarbonate': 50882}
HISTORY = ('log_days_since_prev', 'first_visit', 'log_n_prev_visits',
           'log_visits_prev_365d', 'log_prev_los')
CODES = ('log_n_dx', 'log_n_px', 'has_px')
BLOCKERS = {
    'mort': 'Original head predicts next-admission hospital death; no linked next admission in HiRID.',
    'readm': 'HiRID stay IDs do not identify repeat admissions of the same person.',
    'los': 'No matching hospital discharge time; last ICU measurement is not hospital LOS.',
    'drug': 'No verified prescription/ATC label mapping or original longitudinal eligibility.',
    'non_graph': 'No reusable fitted non-graph model and complete saved preprocessing contract found.',
}
UNAVAILABLE = ('Admission type/location, diagnosis/procedure counts, person-level history, '
               'all-lab abnormal fraction and all-lab absence use saved MIMIC training means. '
               'No CCS/drug edges or person links are fabricated. TransE inputs are zero. '
               'Arterial bicarbonate 20004200 is not substituted for serum bicarbonate 50882.')


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def unit(value):
    # Case matters: G/l is giga-counts/litre; g/l is grams/litre.
    s = '' if value is None else str(value).strip()
    s = s.replace('\u00b5', 'u').replace('\u03bc', 'u').replace(' ', '')
    if s in ('G/l', 'G/L'):
        return 'giga/l'
    s = s.lower()
    return {'10^9/l': 'giga/l', '10*9/l': 'giga/l', '10^3/ul': 'k/ul',
            'none': '', 'nan': '', 'null': '', 'ratio': '', '1': ''}.get(s, s)


def validate_stats(stats):
    names = stats['feature_names']
    required = {'age', 'male', *CODES, *HISTORY, 'lab_abnormal_fraction', 'no_labs'}
    required |= {f'lab_{n}{suffix}' for n in ALL_LABS for suffix in ('', '_missing')}
    if len(names) != len(set(names)) or not required <= set(names):
        raise ValueError('Saved source feature names are incomplete or duplicated')
    if any(n not in required and not n.startswith(('adm_type=', 'adm_loc=')) for n in names):
        raise ValueError('Unknown saved feature; extend the explicit mapping before conversion')
    if set(stats['labs']) != set(ALL_LABS):
        raise ValueError('Saved source lab contract differs from the original 16 v2 labs')
    for name, itemid in ALL_LABS.items():
        s = stats['labs'][name]
        if int(s['itemid']) != itemid:
            raise ValueError(f'Source itemid mismatch for {name}')
        if not all(math.isfinite(float(s[k])) for k in ('lo', 'hi', 'mu', 'sd')):
            raise ValueError(f'Nonfinite saved normalization for {name}')
        if s['lo'] > s['hi'] or s['sd'] <= 0:
            raise ValueError(f'Invalid saved normalization for {name}')
    if not all(n in stats['train_means'] and math.isfinite(float(stats['train_means'][n])) for n in names):
        raise ValueError('Saved training means missing or nonfinite; no HiRID fitting is allowed')
    return list(names)


def validate_dictionary(rows):
    by_id = {}
    for row in rows:
        if str(row['Source Table']).lower() == 'observation':
            key = int(row['ID'])
            if key in by_id:
                raise ValueError(f'Duplicate observation dictionary ID {key}')
            by_id[key] = row
    result = []
    for name, (itemid, ids, source_unit, target_unit, factor) in LABS.items():
        for varid in ids:
            if varid not in by_id:
                raise ValueError(f'Missing dictionary ID {varid} ({name})')
            row = by_id[varid]
            if unit(row['Unit']) != source_unit:
                raise ValueError(f'Unexpected unit for {varid} ({name}): {row["Unit"]!r}')
            # Units alone cannot protect against mapping to a different analyte.
            word = {'bun': 'urea', 'wbc': 'leuko',
                    'inr': 'inr', 'sodium': 'sodium', 'potassium': 'potassium',
                    'hemoglobin': 'hemoglobin'}.get(name, name)
            label = str(row['Variable Name']).lower().replace('haemoglobin', 'hemoglobin')
            if word not in label:
                raise ValueError(f'Unexpected analyte label for {varid}: {label}')
            result.append({'lab': name, 'itemid': itemid, 'variableid': varid,
                           'source_name': row['Variable Name'], 'source_unit': row['Unit'],
                           'target_unit': target_unit, 'factor': factor})
    return result


def build_features(general, last_labs, stats):
    """Only stay-sized arrays are materialized; lab values are already in target units."""
    import numpy as np
    names = validate_stats(stats)
    ids = [int(r['patientid']) for r in general]
    if not ids or len(ids) != len(set(ids)):
        raise ValueError('General table has no stays or duplicate stay IDs')
    pos = {pid: i for i, pid in enumerate(ids)}
    x = np.tile(np.array([stats['train_means'][n] for n in names], dtype=np.float32), (len(ids), 1))
    col = {n: i for i, n in enumerate(names)}
    observed = np.zeros(x.shape, dtype=bool)
    coverage = {}
    for n in ALL_LABS:
        x[:, col[f'lab_{n}']] = 0
        x[:, col[f'lab_{n}_missing']] = 1
    for i, r in enumerate(general):
        a = r['age']
        if a is not None and math.isfinite(float(a)) and float(a) >= 0:
            x[i, col['age']] = min(91, max(18, float(a))) / 100
            observed[i, col['age']] = True
        sex = str(r['sex']).strip().upper()
        if sex in ('M', 'F', 'MALE', 'FEMALE'):
            x[i, col['male']] = float(sex in ('M', 'MALE'))
            observed[i, col['male']] = True
    seen = set()
    for row in last_labs:
        pid, name, val = int(row['patientid']), row['lab'], float(row['target_value'])
        if pid not in pos or name not in LABS or not math.isfinite(val) or (pid, name) in seen:
            raise ValueError('Invalid, nonfinite or duplicated last-lab record')
        seen.add((pid, name))
        s = stats['labs'][name]
        i = pos[pid]
        x[i, col[f'lab_{name}']] = (min(s['hi'], max(s['lo'], val)) - s['mu']) / s['sd']
        x[i, col[f'lab_{name}_missing']] = 0
        observed[i, col[f'lab_{name}']] = True
        observed[i, col[f'lab_{name}_missing']] = True
        rec = coverage.setdefault(name, {'present': 0, 'below_source_clip': 0, 'above_source_clip': 0})
        rec['present'] += 1
        rec['below_source_clip'] += int(val < s['lo'])
        rec['above_source_clip'] += int(val > s['hi'])
    for n in ALL_LABS:
        r = coverage.setdefault(n, {'present': 0, 'below_source_clip': 0, 'above_source_clip': 0})
        r.update(missing=len(ids) - r['present'], coverage_pct=100 * r['present'] / len(ids))
    if not np.isfinite(x).all():
        raise ValueError('Nonfinite converted features')
    return x, observed, coverage


def check_complete(folder):
    manifest = json.loads((Path(folder) / 'conversion.json').read_text())
    if manifest.get('mode') != 'frozen_missing_input_diagnostic' or not manifest.get('complete'):
        raise ValueError('No completed inference-only conversion manifest')
    for filename, digest in manifest['files_sha256'].items():
        if Path(filename).name != filename or sha256(Path(folder) / filename) != digest:
            raise ValueError(f'Converted artifact changed: {filename}')
    return manifest
