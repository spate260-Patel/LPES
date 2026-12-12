"""Synthetic archive integrity tests; no model fitting or clinical data."""
import hashlib
from pathlib import Path
import struct
import sys
import tarfile
import tempfile
import unittest
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'src'/'hirid'))
from recover import recover_zip, verify_manifest, unpack_tar


class Recovery(unittest.TestCase):
    def test_replaces_corrupt_file_and_ignores_root_directory(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); archive=root/'test.zip'; out=root/'out'; out.mkdir()
            (out/'data.bin').write_bytes(b'wrong')
            with zipfile.ZipFile(archive,'w') as z:
                z.writestr('/',b''); z.writestr('data.bin',b'right')
            recover_zip(archive,out)
            self.assertEqual((out/'data.bin').read_bytes(),b'right')
            recover_zip(archive,out)

    def test_zip_traversal_rejected_before_extracting(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); archive=root/'test.zip'; out=root/'out'
            with zipfile.ZipFile(archive,'w') as z:
                z.writestr('good.txt',b'ok'); z.writestr('../escape',b'bad')
            with self.assertRaises(ValueError): recover_zip(archive,out)
            self.assertFalse((out/'good.txt').exists())
            self.assertFalse((root/'escape').exists())

    def test_overlap_checks_remain_enabled(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); archive=root/'test.zip'
            with zipfile.ZipFile(archive,'w') as z:
                z.writestr('first',b'111'); z.writestr('second',b'222')
            data=bytearray(archive.read_bytes()); central=data.index(b'PK\x01\x02')
            struct.pack_into('<I',data,central+20,100); archive.write_bytes(data)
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


if __name__=='__main__': unittest.main()
