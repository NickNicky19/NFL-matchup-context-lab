import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from lab.derived_store import partition_source
from lab.store import open_store


class DerivedPartitions(unittest.TestCase):
    def test_partition_revision_conflict_and_replay(self):
        db = open_store(':memory:')
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)
                table=root/'table.json'
                table.write_text('[{"p": 0}]')
                source,rows=partition_source(db,table,root,'edition-a')
                self.assertTrue(source)
                self.assertEqual(rows,[{'p':0}])
                self.assertEqual(partition_source(db,table,root,'edition-a'),(None,[]))
                table.write_text('[{"p": null}]')
                with self.assertRaises(ValueError):partition_source(db,table,root,'edition-a')
                self.assertEqual(partition_source(db,table,root,'edition-b')[1],[{'p':None}])
        finally:
            db.close()

    def test_original_cannot_be_replaced(self):
        db=open_store(':memory:')
        try:
            db.execute("INSERT INTO source_file VALUES(1,'x','revision','p','blob','hash',1)")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT OR REPLACE INTO source_file VALUES(1,'x','revision','p','new','new',1)")
        finally:
            db.close()
