"""Enforce no fitting and verify read-only checkpoint/format diagnostics."""
import ast
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO=Path(__file__).resolve().parents[2]
CODE=REPO/'src'/'hirid'
sys.path.insert(0,str(CODE))
from common import describe_files
from inspect_frozen import inspect


class FakeConnection:
    def execute(self, query):
        if 'broken.csv' in query: raise ValueError('Synthetic CSV dialect failure')
        return self
    def fetchall(self):
        return [('patientid','BIGINT'),('age','BIGINT')]


class FrozenPreparation(unittest.TestCase):
    def test_hirid_workflow_has_no_fitting_or_optimizer_calls(self):
        for path in CODE.glob('*.py'):
            tree=ast.parse(path.read_text())
            for node in ast.walk(tree):
                if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute):
                    self.assertNotIn(node.func.attr,('fit','partial_fit','backward','step'),str(path))
                if isinstance(node,ast.ImportFrom):
                    self.assertNotIn(node.module,('benchmark','prepare','flat_external'))
        for name in ('benchmark.py','prepare.py','run_models.sh'):
            self.assertFalse((CODE/name).exists())

    def test_schema_errors_identify_the_exact_file(self):
        with self.assertRaisesRegex(RuntimeError,'broken.csv'):
            describe_files(FakeConnection(),[Path('/synthetic/broken.csv')])

    def test_nested_generic_baseline_checkpoint_is_reported_without_loading(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'hirid'; base=Path(d)/'existing_model'
            (root/'tables').mkdir(parents=True)
            folder=base/'results'/'flat'/'saved_models'/'seed612'
            folder.mkdir(parents=True)
            checkpoint=folder/'model.pth'
            checkpoint.write_bytes(b'unloadable saved baseline placeholder')
            with patch('inspect_frozen.connect',return_value=FakeConnection()):
                result=inspect(root,base)
            self.assertEqual(len(result['non_graph_checkpoint_candidates']),1)
            self.assertEqual(result['non_graph_checkpoint_candidates'][0]['path'],str(checkpoint))
            self.assertEqual(checkpoint.read_bytes(),b'unloadable saved baseline placeholder')

    def test_inventory_does_not_load_or_modify_saved_model_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'hirid'; base=Path(d)/'existing_model'
            (root/'tables').mkdir(parents=True); (base/'ckpt').mkdir(parents=True)
            checkpoint=base/'ckpt'/'v2_best.pt'; checkpoint.write_bytes(b'not loadable model bytes')
            (root/'tables'/'broken.csv').write_text('variableid;value\n1;2\n')
            (root/'tables'/'general.csv').write_text('patientid,age\n1,40\n')
            with patch('inspect_frozen.connect',return_value=FakeConnection()):
                result=inspect(root,base)
            self.assertEqual(checkpoint.read_bytes(),b'not loadable model bytes')
            self.assertEqual(len(result['graph_checkpoint_candidates']),1)
            self.assertEqual(len(result['schema_failures']),1)
            self.assertEqual(result['non_graph_checkpoint_candidates'],[])
            self.assertFalse(result['ready_for_conversion'])
            self.assertEqual(json.loads((root/'reports'/'frozen_readiness.json').read_text())['tables'][0]['header_bytes'],
                             repr(b'variableid;value\n'))


if __name__=='__main__': unittest.main()
