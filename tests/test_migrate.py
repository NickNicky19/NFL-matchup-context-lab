import io
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
import zipfile

from lab.migrate import SCHEMA, columns, import_book, inventory, rows
from lab.migrate_reconcile import Reconciliation, prior_revision, provider_id, support_summary
from lab.migrate_verify import BOARD_BLOB, checked_json, unique_insert


XMLNS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'

def worksheet(body):
    return f'<worksheet xmlns="{XMLNS}"><sheetData>{body}</sheetData></worksheet>'.encode()


def create_test_book(path):
    """An actual ZIP/XML workbook with out-of-order relationship IDs and a formula cache."""
    with zipfile.ZipFile(path,'w') as z:
        z.writestr('xl/workbook.xml',
            f'<workbook xmlns="{XMLNS}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Private test" sheetId="4" r:id="source88"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels',
                   '<Relationships><Relationship Id="source88" Target="worksheets/data.xml"/></Relationships>')
        z.writestr('xl/sharedStrings.xml',f'<sst xmlns="{XMLNS}"><si><t>Player ID</t></si></sst>')
        z.writestr('xl/worksheets/data.xml', worksheet(
            '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="inlineStr"><is><t>Score</t></is></c></row>'
            '<row r="2"><c r="A2" t="inlineStr"><is><t>005</t></is></c><c r="C2"><f>1-1</f><v>0</v></c></row>'
            '<row r="3"><c r="A3" t="inlineStr"><is><t>005</t></is></c><c r="C3"><f>1-1</f></c></row>'
        ))


class WorkbookMigrationTests(unittest.TestCase):
    def test_complete_xlsx_roundtrip_relations_formulas_and_repeated_labels(self):
        with TemporaryDirectory() as tmp, sqlite3.connect(':memory:') as db:
            db.row_factory = sqlite3.Row
            path = Path(tmp)/'fixture.xlsx'
            create_test_book(path)
            db.executescript(SCHEMA)
            import_book(db,'primary',path)
            stored = db.execute('SELECT original_xlsx FROM workbook').fetchone()[0]
            self.assertEqual(stored,path.read_bytes())
            self.assertEqual([tuple(x) for x in db.execute(
                'SELECT "Player ID","Score" FROM wb_primary_private_test ORDER BY _row')],[('005',0),('005',None)])
            self.assertEqual([tuple(x) for x in db.execute(
                'SELECT expression,cached_lexeme,cache_present FROM formula_cell ORDER BY row_number')],
                [('1-1','0',1),('1-1',None,0)])
            summary = inventory(db)['sheets'][0]
            self.assertEqual(summary['exact_repeated_rows'],0)
            self.assertEqual(summary['rows_after_header'],2)
            self.assertEqual(summary['formula_cells'],2)

    def test_parser_rejects_duplicate_or_invalid_cell_coordinates(self):
        xml = worksheet('<row r="2"><c r="A2"><v>2</v></c><c r="A2"><v>3</v></c></row>')
        with self.assertRaises(ValueError):
            list(rows(io.BytesIO(xml),[]))
        for invalid in ('A3','XFE2','A0'):
            with self.assertRaises(ValueError):
                columns(invalid,2)

    def test_identity_domain_and_revision(self):
        self.assertEqual(provider_id(499.0),'499')
        self.assertEqual(provider_id('005'),'005')
        for x in ['Unknown',1.2,None,True,-1]:
            self.assertIsNone(provider_id(x))
        self.assertEqual(prior_revision('weekly:'+BOARD_BLOB),BOARD_BLOB)
        self.assertIsNone(prior_revision('no weekly row'))

    def test_reconciliation_requires_full_identity_and_keeps_conflicts(self):
        with sqlite3.connect(':memory:') as db:
            c = Reconciliation(db)
            r = {'_sheet_id':1,'_row':2}
            key = (2026,13,'123','2','rush_yd','abc','issue','v1')
            c.add('current_classic','primary',r,key,{'point':0})
            c.add('current_classic','comparison',r,key,{'point':None})
            c.add('current_classic','comparison',r,(*key[:-1],'v2'),{'point':0})
            c.add('current_classic','primary',r,(2026,13,None,'2','rush_yd','abc','issue','v1'),{'point':0})
            summary = c.summarize()['current_classic']
            self.assertEqual(summary['counts'],{'field_conflict':1,'comparison_only':1})
            self.assertEqual(summary['missing_key_rows'],{'primary':1})
            self.assertEqual(db.execute('SELECT COUNT(*) FROM source_assertion').fetchone()[0],4)

    def test_duplicate_identity_quarantined(self):
        with sqlite3.connect(':memory:') as db:
            c = Reconciliation(db)
            key = (2026,13,'123','2','rush_yd','abc','issue','v1')
            for i in (2,3):
                c.add('current_classic','primary',{'_sheet_id':1,'_row':i},key,{'point':10})
            self.assertEqual(c.summarize()['current_classic']['counts'],{'ambiguous_repeated_key':1})

    def test_independent_products_and_unknown_forecasts(self):
        pairs = [('rec',{'factor':1.1,'forecast':6},{'factor':1.1,'forecast':None}),
                 ('rec',{'factor':None,'forecast':None},{'factor':1.2,'forecast':None})]
        summary = support_summary(pairs)['ALL']
        self.assertEqual(summary['both'],1)
        self.assertEqual(summary['same_supported_factor'],1)
        self.assertEqual(summary['secondary_only'],1)
        self.assertEqual(summary['secondary_numerical_challenger'],0)

    def test_archival_source_revision_verified(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)
            (p/'sample.json').write_bytes(b'{"week":3}')
            with self.assertRaisesRegex(ValueError,'Git blob mismatch'):
                checked_json(p,{'sample.json':BOARD_BLOB},'sample.json')
            with self.assertRaisesRegex(ValueError,'Nonunique source identity'):
                unique_insert({('game','player'):'existing'},('game','player'),'new')


if __name__ == '__main__':
    unittest.main()
