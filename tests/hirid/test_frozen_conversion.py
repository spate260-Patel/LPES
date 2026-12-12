"""Scientific input-contract checks. No models, scalers or embeddings are fitted."""
import copy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / 'src/hirid'))
from frozen_contract import (ALL_LABS, LABS, CODES, HISTORY, build_features,
                             check_complete, sha256, unit, validate_dictionary, validate_stats)
from convert_frozen import select_last_labs, validate_target_units, visits_query
from infer_frozen import infer, import_file, retained_columns, summarize


def synthetic_stats():
    # Deliberately artificial source statistics, different from external observations.
    names = ['age', 'male', 'adm_type=EW EMER.', 'adm_loc=EMERGENCY ROOM', *CODES, *HISTORY]
    for lab in ALL_LABS:
        names += [f'lab_{lab}', f'lab_{lab}_missing']
    names += ['lab_abnormal_fraction', 'no_labs']
    return {'feature_names': names, 'labs': {
        n: {'itemid': itemid, 'lo': 0., 'hi': 10., 'mu': 2., 'sd': 2.}
        for n, itemid in ALL_LABS.items()}, 'train_means': {n: .25 for n in names}}


def synthetic_dictionary():
    rows = []
    for n, (_, ids, source_unit, _, _) in LABS.items():
        label = {'wbc': 'Leukocytes', 'bun': 'Urea'}.get(n, n)
        for varid in ids:
            rows.append({'Source Table': 'Observation', 'ID': varid, 'Variable Name': label,
                         'Unit': 'G/l' if source_unit == 'giga/l' else source_unit})
    return rows


class FrozenConversion(unittest.TestCase):
    def test_analyte_units_cannot_be_inferred_from_scale(self):
        rows = synthetic_dictionary()
        self.assertEqual(len(validate_dictionary(rows)), 20)
        rows[0]['Unit'] = 'mmol/l'
        with self.assertRaisesRegex(ValueError, 'Unexpected unit'):
            validate_dictionary(rows)
        self.assertNotEqual(unit('g/l'), unit('G/l'))
        self.assertNotEqual(unit('#/uL'), unit('K/uL'))
        self.assertEqual(unit('\u00b5mol/L'), 'umol/l')

    def test_analyte_specific_conversions_and_total_calcium(self):
        self.assertAlmostEqual(88.4 * LABS['creatinine'][4], 1)
        self.assertAlmostEqual(10 * LABS['bun'][4], 28.0134)
        self.assertAlmostEqual(5 * LABS['glucose'][4], 90.078)
        self.assertAlmostEqual(17.1037 * LABS['bilirubin'][4], 1)
        self.assertAlmostEqual(100 * LABS['hemoglobin'][4], 10)
        self.assertEqual(LABS['calcium'][1], (20005100,))
        self.assertNotIn('bicarbonate', LABS)

    def test_wrong_analyte_or_source_itemid_fails(self):
        rows = synthetic_dictionary()
        rows[0]['Variable Name'] = 'unrelated measurement'
        with self.assertRaisesRegex(ValueError, 'analyte label'):
            validate_dictionary(rows)
        stats = synthetic_stats()
        stats['labs']['creatinine']['itemid'] = 123
        with self.assertRaisesRegex(ValueError, 'itemid mismatch'):
            validate_stats(stats)

    def test_saved_source_units_checked_independently(self):
        rows = [{'itemid': itemid, 'valueuom': LABS[n][3] if n in LABS else 'mEq/L', 'rows': 7}
                for n, itemid in ALL_LABS.items()]
        self.assertEqual(len(validate_target_units(rows)), 16)
        rows[0]['valueuom'] = 'mmol/L'
        with self.assertRaisesRegex(ValueError, 'MIMIC unit mismatch'):
            validate_target_units(rows)

    def test_normalization_order_missing_stays_and_unavailable_history(self):
        stats = synthetic_stats()
        # Changing feature order must change matrix order, not semantics.
        stats['feature_names'].reverse()
        before = copy.deepcopy(stats)
        general = [{'patientid': 2, 'age': 90, 'sex': 'M'},
                   {'patientid': 3, 'age': None, 'sex': None},
                   {'patientid': 4, 'age': 70, 'sex': 'F'}]
        last = [{'patientid': 2, 'lab': 'creatinine', 'target_value': 100.},
                {'patientid': 4, 'lab': 'creatinine', 'target_value': 4.}]
        x, observed, coverage = build_features(general, last, stats)
        col = {n: i for i, n in enumerate(stats['feature_names'])}
        np.testing.assert_allclose(x[:, col['lab_creatinine']], [4, 0, 1])
        np.testing.assert_array_equal(x[:, col['lab_creatinine_missing']], [0, 1, 0])
        np.testing.assert_allclose(x[:, col['age']], [.9, .25, .7])
        np.testing.assert_array_equal(x[:, col['male']], [1, .25, 0])
        for n in (*HISTORY, *CODES, 'no_labs', 'lab_abnormal_fraction', 'adm_type=EW EMER.'):
            np.testing.assert_allclose(x[:, col[n]], .25)
            self.assertFalse(observed[:, col[n]].any())
        self.assertFalse(observed[:, col['lab_bicarbonate']].any())
        self.assertEqual(coverage['creatinine']['above_source_clip'], 1)
        self.assertEqual(coverage['creatinine']['missing'], 1)
        self.assertEqual(stats, before)

    def test_unknown_features_and_missing_source_means_block_conversion(self):
        stats = synthetic_stats()
        del stats['train_means']['no_labs']
        with self.assertRaisesRegex(ValueError, 'training means'):
            validate_stats(stats)
        stats = synthetic_stats()
        stats['feature_names'].append('unsupported_feature')
        with self.assertRaisesRegex(ValueError, 'Unknown saved feature'):
            validate_stats(stats)

    def test_changed_converted_files_cannot_be_inferred(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            f = folder / 'feats.pt'
            f.write_bytes(b'original converted features')
            manifest = {'complete': True, 'mode': 'frozen_missing_input_diagnostic',
                        'files_sha256': {'feats.pt': sha256(f)}}
            (folder / 'conversion.json').write_text(json.dumps(manifest))
            check_complete(folder)
            f.write_bytes(b'changed features')
            with self.assertRaisesRegex(ValueError, 'artifact changed'):
                check_complete(folder)

    def test_output_summary_reports_behavior_without_accuracy(self):
        r = summarize({'mort': np.array([[.8, .2], [.3, .7]]),
                       'drug': np.array([[.1, .4], [.2, .3]])})
        self.assertAlmostEqual(r['mort']['mean_class_1_probability'], .45)
        self.assertEqual(r['mort']['predicted_class_counts'], [1, 1])
        self.assertFalse(any(k in json.dumps(r) for k in ('auroc', 'accuracy')))
        with self.assertRaisesRegex(ValueError, 'Invalid output probabilities'):
            summarize({'mort': np.array([[np.nan, .1]])})

    def test_saved_ablation_keeps_original_column_order(self):
        names = ['age', 'lab_sodium', 'male', 'no_labs', 'log_n_dx']
        self.assertEqual(retained_columns(names, {'no_labs': True, 'drop_feats': 'codes'}), [0, 2])
        self.assertEqual(retained_columns(names, {'no_clinical': True}), [])


@unittest.skipUnless(importlib.util.find_spec('duckdb'), 'DuckDB integration runs on Sol')
class SQLConversion(unittest.TestCase):
    def test_corrections_invalidity_timing_and_absent_labels(self):
        import duckdb
        con = duckdb.connect()
        try:
            con.execute('''CREATE TABLE general(patientid BIGINT,admissiontime TIMESTAMP,
                age BIGINT,sex VARCHAR,discharge_status VARCHAR)''')
            con.execute("INSERT INTO general VALUES (1,'2200-01-01',65,'M','dead'),(2,'2200-01-01',80,'F','alive')")
            con.execute('''CREATE TABLE observations(patientid BIGINT,variableid BIGINT,
                datetime TIMESTAMP,entertime TIMESTAMP,status SMALLINT,type VARCHAR,value FLOAT)''')
            # A later invalidation must not resurrect the earlier value at that timestamp.
            con.execute("""INSERT INTO observations VALUES
                (1,20000600,'2200-01-01 01:00','2200-01-01 01:01',0,'F',88.4),
                (1,20000600,'2200-01-01 02:00','2200-01-01 02:01',0,'F',176.8),
                (1,20000600,'2200-01-01 02:00','2200-01-01 02:02',2,'C',176.8),
                (1,20000600,'2200-01-01 03:00','2200-01-01 03:01',64,'F',999),
                (1,20000600,'2200-01-01 04:00','2200-01-01 04:01',0,'P',999),
                (2,20000600,'2199-12-31 23:00','2200-01-01',0,'F',44.2)""")
            mapping = [r for r in validate_dictionary(synthetic_dictionary()) if r['lab'] == 'creatinine']
            select_last_labs(con, mapping)
            last = con.execute('SELECT patientid,target_value FROM last_labs').fetchall()
            self.assertEqual(len(last), 1)
            self.assertEqual(last[0][0], 1)
            self.assertAlmostEqual(last[0][1], 1, places=5)
            visits = con.execute(visits_query()).fetchdf()
            self.assertEqual(len(visits), 2)
            self.assertTrue(visits[['subject_id', 'y_mort', 'y_readm', 'y_los']].isna().all().all())
            self.assertFalse(visits[['m_mr', 'elig2', 'm_drug']].any().any())
            self.assertEqual(visits.source_icu_discharge_status.tolist(), ['dead', 'alive'])
        finally:
            con.close()


@unittest.skipUnless(all(importlib.util.find_spec(n) for n in ('torch', 'dgl', 'pyarrow')),
                     'Original-model inference integration runs on Sol')
class OriginalModelInference(unittest.TestCase):
    def test_disconnected_stays_use_original_model_and_preserve_checkpoint(self):
        import shutil
        import torch
        import pandas as pd
        import dgl
        # A tiny serialized fixture exercises inference only. There are no gradient updates.
        with tempfile.TemporaryDirectory() as d:
            root, base = Path(d) / 'hirid', Path(d) / 'base'
            data = root / 'processed/v2_external'
            p2 = base / 'processed/v2'
            data.mkdir(parents=True)
            p2.mkdir(parents=True)
            (base / 'ckpt').mkdir()
            code = base / 'src/newmodel'
            code.mkdir(parents=True)
            for name in ('model_v2.py', 'data_v2.py'):
                shutil.copyfile(REPO / 'src/newmodel' / name, code / name)
            edges = {
                ('visit', 'diagnosed', 'diagnosis'): ([0], [0]),
                ('diagnosis', 'diagnosed_in', 'visit'): ([0], [0]),
                ('visit', 'treated', 'procedure'): ([0], [0]),
                ('procedure', 'treated_in', 'visit'): ([0], [0]),
                ('visit', 'prescribed', 'drug'): ([0], [0]),
                ('drug', 'prescribed_in', 'visit'): ([0], [0]),
                ('visit', 'next_visit', 'visit'): ([], []),
            }
            graph = dgl.heterograph(edges, num_nodes_dict={t: 1 for t in
                                                        ('visit', 'diagnosis', 'procedure', 'drug')})
            graph.nodes['visit'].data['visit_idx'] = torch.zeros(1, dtype=torch.int64)
            graph.nodes['visit'].data['t_rel_days'] = torch.zeros(1)
            dgl.save_graphs(str(p2 / 'graph_v2.bin'), [graph])
            stats = synthetic_stats()
            names = stats['feature_names']
            (p2 / 'feat_stats_v2.json').write_text(json.dumps(stats))
            torch.save({'x': torch.zeros((1, len(names))), 'names': names}, p2 / 'visit_feats_v2.pt')
            torch.save({'visit': torch.zeros((1, 128))}, base / 'processed/feats_leakfree.pt')
            torch.save({t: torch.zeros((1, 128)) for t in ('diagnosis', 'procedure', 'drug')},
                       p2 / 'concept_feats_v2.pt')
            vocab = ['A00AA', 'B00BB']
            (p2 / 'drug_vocab_v2.json').write_text(json.dumps(vocab))
            original = import_file('hirid_test_original_model', code / 'model_v2.py')
            net = original.MiGHTv2(graph.canonical_etypes, graph.ntypes, 128 + len(names), len(vocab))
            checkpoint = base / 'ckpt/v2_best.pt'
            torch.save({'net': net.state_dict(), 'args': {'dropout': .3, 'temp_floor': .1,
                       'temp_epochs': 100}, 'vocab': vocab, 'epoch': 100}, checkpoint)
            before = sha256(checkpoint)
            torch.save({'x': torch.zeros((2, len(names))), 'names': names,
                        'transe': torch.zeros((2, 128))}, data / 'feats.pt')
            visits = pd.DataFrame({'hadm_id': [50, 51], 'subject_id': [None, None],
                'visit_idx': [0, 0], 't_rel_days': [0., 0.]})
            for name in ('y_mort', 'y_readm', 'y_los'):
                visits[name] = pd.NA
            for name in ('m_mr', 'elig2', 'm_drug', 'core_mr', 'core_los', 'core_drug'):
                visits[name] = False
            visits.to_parquet(data / 'visits.parquet', index=False)
            for name in ('dx', 'prim', 'px', 'rx', 'dl'):
                key = 'name' if name == 'rx' else 'atc4' if name == 'dl' else 'ccs'
                pd.DataFrame({'hadm_id': pd.Series(dtype='int64'), key: pd.Series(dtype='str')}).to_parquet(
                    data / f'{name}.parquet', index=False)
            meta = {'complete': True, 'mode': 'frozen_missing_input_diagnostic', 'stays': 2,
                'source_stats_sha256': sha256(p2 / 'feat_stats_v2.json'), 'feature_names': names,
                'scorable_stays': {t: 0 for t in ('mort', 'readm', 'los', 'drug')},
                'input_limitations': 'Synthetic missing-input fixture',
                'files_sha256': {p.name: sha256(p) for p in data.iterdir()}}
            (data / 'conversion.json').write_text(json.dumps(meta))
            report = infer(root, base, device='cpu', batch_size=1)
            self.assertEqual(report['external_isolated_stays'], 2)
            self.assertEqual(report['fitted_parameters'], 0)
            self.assertIsNone(report['scores'])
            self.assertEqual(sha256(checkpoint), before)
            pred = np.load(root / 'processed/v2_external_predictions/predictions.npz')
            self.assertEqual(pred['mort'].shape, (2, 2))
            # Identical missing-input stays must produce identical outputs in eval mode.
            np.testing.assert_allclose(pred['mort'][0], pred['mort'][1])


if __name__ == '__main__':
    unittest.main()
