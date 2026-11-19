"""Reference CSV regression cases; preserve every source record and original bytes."""
import hashlib
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'src'/'hirid'))
from common import reader
from reference_csv import COLUMNS, FILENAME, parse_reference


class ReferenceCSV(unittest.TestCase):
    def parse_fixture(self, body):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name)/FILENAME
        path.write_bytes(body)
        return path

    def test_bom_crlf_and_quoted_source_ids_preserve_records(self):
        path=self.parse_fixture(b'\xef\xbb\xbfVariable id,Name,Type,raw variable ids,Unit\r\n'
            b'vm1,Heart rate,double,200,/min\r\nvm20,SpO2,double,"4000,8280",%\r\n')
        before=hashlib.sha256(path.read_bytes()).hexdigest()
        rows, info=parse_reference(path)
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[1][3],'4000,8280')
        self.assertTrue(info['utf8_bom'])
        self.assertEqual(info['reconstructed_id_lists'],[])
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),before)
        con=sqlite3.connect(':memory:')
        relation=con.execute('SELECT * FROM '+reader([path]))
        self.assertEqual([x[0] for x in relation.description],COLUMNS)
        self.assertEqual(relation.fetchall(),[tuple(r) for r in rows])
        con.close()

    def test_only_numeric_middle_field_can_be_reconstructed(self):
        path=self.parse_fixture(b'Variable id,Name,Type,raw variable ids,Unit\n'
            b'vm20,SpO2,double,4000,8280,%\n'
            b'vm174,Glucose,double,[20005110,24000523,24000585],mmol/l\n')
        rows,info=parse_reference(path)
        self.assertEqual(rows[0][3],'4000,8280')
        self.assertEqual(rows[1][3],'[20005110,24000523,24000585]')
        self.assertEqual(len(info['reconstructed_id_lists']),2)

    def test_comma_in_unquoted_name_is_ambiguous_and_rejected(self):
        path=self.parse_fixture(b'Variable id,Name,Type,raw variable ids,Unit\n'
            b'vm13,Cardiac, output,double,1000,l/min\n')
        with self.assertRaisesRegex(ValueError,'Ambiguous'): parse_reference(path)

    def test_missing_fields_are_rejected(self):
        path=self.parse_fixture(b'Variable id,Name,Type,raw variable ids,Unit\nvm1,Heart rate,double,200\n')
        with self.assertRaisesRegex(ValueError,'Expected five fields'): parse_reference(path)

    def test_invalid_quotes_are_rejected(self):
        path=self.parse_fixture(b'Variable id,Name,Type,raw variable ids,Unit\nvm1,"Unclosed,double,200,/min\n')
        with self.assertRaisesRegex(ValueError,'Invalid CSV quoting'): parse_reference(path)

    def test_reference_text_is_escaped_in_relation(self):
        path=self.parse_fixture(b'Variable id,Name,Type,raw variable ids,Unit\n'
            b'vm1,Patient\'s heart rate,double,200,/min\n')
        con=sqlite3.connect(':memory:')
        self.assertEqual(con.execute('SELECT * FROM '+reader([path])).fetchone()[1],"Patient's heart rate")
        con.close()


if __name__=='__main__': unittest.main()
