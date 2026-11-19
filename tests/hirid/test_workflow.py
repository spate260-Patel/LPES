"""Synthetic integrity, leakage, split, SQL integration and optional DGL smoke tests."""
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import struct
import sys
import tarfile
import tempfile
import unittest
import zipfile
import numpy as np
import pandas as pd

HERE=Path(__file__).resolve().parents[2]/'src'/'hirid'
sys.path.insert(0,str(HERE))
from recover import recover_zip, verify_manifest, unpack_tar
from prepare import normalize, split_indices, VARIABLES
from benchmark import benchmark, metrics

HAS_DUCKDB=importlib.util.find_spec('duckdb') is not None
HAS_TORCH=importlib.util.find_spec('torch') is not None
HAS_DGL=importlib.util.find_spec('dgl') is not None
if os.environ.get('HIRID_REQUIRE_FULL_TESTS') == '1' and not (HAS_DUCKDB and HAS_TORCH and HAS_DGL):
    raise RuntimeError('Full workflow needs duckdb, torch and dgl in this interpreter')


class Recovery(unittest.TestCase):
    def test_replaces_same_length_corrupt_existing_file_and_ignores_root(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); archive=root/'test.zip'; out=root/'out'; out.mkdir()
            (out/'data.bin').write_bytes(b'wrong')
            with zipfile.ZipFile(archive,'w') as z:
                z.writestr('/',b''); z.writestr('data.bin',b'right')
            recover_zip(archive,out)
            self.assertEqual((out/'data.bin').read_bytes(),b'right')
            recover_zip(archive,out)

    def test_zip_traversal_rejected_before_any_file_is_written(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); archive=root/'test.zip'; out=root/'out'
            with zipfile.ZipFile(archive,'w') as z:
                z.writestr('good.txt',b'ok'); z.writestr('../escape',b'bad')
            with self.assertRaises(ValueError): recover_zip(archive,out)
            self.assertFalse((out/'good.txt').exists())
            self.assertFalse((root/'escape').exists())

    def test_native_overlap_checks_remain_enabled(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); archive=root/'test.zip'
            with zipfile.ZipFile(archive,'w') as z:
                z.writestr('first',b'111'); z.writestr('second',b'222')
            data=bytearray(archive.read_bytes()); central=data.index(b'PK\x01\x02')
            struct.pack_into('<I',data,central+20,100)
            archive.write_bytes(data)
            with self.assertRaises(zipfile.BadZipFile): recover_zip(archive,root/'out')

    def test_manifest_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'data').write_bytes(b'actual')
            (root/'SHA256SUMS.txt').write_text(hashlib.sha256(b'other').hexdigest()+'  data\n')
            with self.assertRaises(ValueError): verify_manifest(root)

    def test_tar_symlinks_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); archive=root/'test.tar.gz'
            with tarfile.open(archive,'w:gz') as z:
                info=tarfile.TarInfo('link'); info.type=tarfile.SYMTYPE; info.linkname='../../escape'
                z.addfile(info)
            with self.assertRaises(ValueError): unpack_tar(archive,root/'out','synthetic')


class Protocol(unittest.TestCase):
    def test_test_values_cannot_change_training_normalization(self):
        raw=np.arange(24,dtype=float).reshape(6,2,2); train=np.array([0,1,2])
        a,sa=normalize(raw,train); raw[3:]=1e9; b,sb=normalize(raw,train)
        self.assertEqual(sa,sb); np.testing.assert_array_equal(a[train],b[train])

    def test_stays_do_not_cross_splits(self):
        y=np.arange(120)%2; train,val,test=split_indices(y)
        self.assertEqual(len(set(train)|set(val)|set(test)),120)
        self.assertFalse(set(train)&set(val) or set(train)&set(test) or set(val)&set(test))
        for ix in (train,val,test): self.assertEqual(set(y[ix]),{0,1})

    def test_native_units_no_cross_variable_merge(self):
        self.assertEqual(len(VARIABLES),len(set(VARIABLES.values())))
        self.assertIn(20000600,VARIABLES)

    def test_hgb_end_to_end_on_synthetic_stays(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); out=root/'processed'/'icu_mortality'; out.mkdir(parents=True)
            rng=np.random.default_rng(4); y=np.arange(120)%2
            X=rng.normal(size=(120,2,4)).astype(np.float32); X[:,:,0]+=y[:,None]*3
            train,val,test=split_indices(y)
            np.savez(out/'features.npz',x=X,y=y,stay_id=np.arange(120),train=train,val=val,test=test)
            (out/'protocol.json').write_text(json.dumps({'synthetic':True,'landmark_hours':24.}))
            benchmark(root,models=['hgb'],seeds=[612],device='cpu')
            report=json.loads((out/'models'/'comparison.json').read_text())
            self.assertEqual(report['results']['hgb_s612']['test']['n'],len(test))
            self.assertTrue((out/'models'/'hgb_s612_predictions.npz').exists())

    @unittest.skipUnless(HAS_TORCH and HAS_DGL,'requires the Sol torch/DGL environment')
    def test_graph_and_mlp_can_train_one_epoch_on_cpu(self):
        from benchmark import train_neural
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'models'; out.mkdir(); (out.parent/'protocol.json').write_text(json.dumps({'landmark_hours':24.}))
            rng=np.random.default_rng(6); X=rng.normal(size=(40,3,5)).astype(np.float32); y=np.arange(40)%2
            for kind in ('mlp','graph'):
                pv,pt,epoch=train_neural(kind,612,X,y,np.arange(24),np.arange(24,32),np.arange(32,40),out,1,1,'cpu')
                self.assertEqual(epoch,1); self.assertEqual(len(pt),8)
                self.assertTrue(np.isfinite(pt).all()); self.assertTrue(np.isfinite(pv).all())


@unittest.skipUnless(HAS_DUCKDB,'requires duckdb; run again on Sol after requirements install')
class SQLIntegration(unittest.TestCase):
    def test_full_audit_and_no_late_entry_or_future_value_in_predictors(self):
        from audit import audit
        from prepare import prepare
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); tables=root/'tables'; tables.mkdir()
            n=120
            general=pd.DataFrame({'patientid':np.arange(n),'admissiontime':['2150-01-01']*n,
                'age':[40]*n,'sex':['M']*n,'discharge_status':['dead' if i%3==0 else 'alive' for i in range(n)]})
            general.to_csv(tables/'general.csv',index=False)
            rows=[]
            for i in range(n):
                for var,measured,entered,value in [(200,'02:00','02:00',80.),(200,'25:00','25:00',85.),
                        (20000600,'05:00','05:00',float(i%7+1)),(20000600,'10:00','26:00',1e8),
                        (20000600,'30:00','30:00',1e8)]:
                    def time(h): return str(pd.Timestamp('2150-01-01')+pd.Timedelta(hours=int(h[:2])))
                    rows.append({'patientid':i,'variableid':var,'datetime':time(measured),'entertime':time(entered),'status':0,'value':value})
            pd.DataFrame(rows).to_csv(tables/'observations.csv',index=False)
            audit(root); prepare(root)
            inventory=json.loads((root/'reports'/'inventory.json').read_text())
            self.assertEqual(next(r['rows'] for r in inventory if r['table']=='observations'),n*5)
            z=np.load(root/'processed'/'icu_mortality'/'features.npz')
            vi=list(VARIABLES).index(20000600); logcount_col=len(VARIABLES)*5+vi
            counts=z['x'][:,:,logcount_col]
            np.testing.assert_allclose(counts.sum(1),np.log(2.),rtol=1e-6)
            original=z['x'].copy()
            late=pd.read_csv(tables/'observations.csv')
            late.loc[late.value==1e8,'value']=-1e8
            late.to_csv(tables/'observations.csv',index=False)
            prepare(root)
            np.testing.assert_array_equal(original,np.load(root/'processed'/'icu_mortality'/'features.npz')['x'])


if __name__=='__main__': unittest.main()
