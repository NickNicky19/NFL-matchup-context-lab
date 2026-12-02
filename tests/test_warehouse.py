import sqlite3
import unittest
from lab.store import open_store, write_board, native_actual

class WarehouseTests(unittest.TestCase):
    def test_zero_shortened_unknown_and_exact_scoring(self):
        self.assertEqual(native_actual({'pass_yd':20,'pass_att':5},'pass_yd',True),(20,'NATIVE_KNOWN'))
        self.assertEqual(native_actual({'pass_int':0},'pass_int',True),(0,'NATIVE_KNOWN'))
        self.assertIsNone(native_actual({},'pass_int',True)[0])
        self.assertIsNone(native_actual({'pass_int':0},'pass_int',False)[0])
        self.assertIsNone(native_actual({'pts_ppr':20},'fpts',True)[0])
        self.assertIsNone(native_actual({'rush_yd':0},'rush_rec_yd',True)[0])

    def test_original_and_clock_immutability(self):
        db=open_store(':memory:')
        db.execute("INSERT INTO source_file VALUES(1,'website','rev','file','blob','hash',120)")
        body={'season':2026,'week':2,'games':[{'id':'100','home':'NYG','away':'LAR','kickoff':'2026-09-01T00:00Z'}],
              'players':[{'id':'42','name':'example','game_id':'100','team':'NYG','opp':'LAR','st':{'off_snp':5,'pass_yd':20}}]}
        write_board(db,body,1,'2026-12-02T10:00Z',False)
        self.assertEqual(db.execute("SELECT value FROM actual WHERE category_id='pass_yd'").fetchone(),(20,))
        self.assertEqual(db.execute("SELECT issued_at,available_at FROM evidence_clock LIMIT 1").fetchone(),(None,None))
        with self.assertRaises(sqlite3.IntegrityError):db.execute("UPDATE actual SET value=50")
        with self.assertRaises(sqlite3.IntegrityError):db.execute("DELETE FROM source_file")
        db.close()
