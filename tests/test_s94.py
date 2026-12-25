import copy
import hashlib
import json
import unittest
from pathlib import Path
from lab import s94_market as m
from lab.s94_context import validate, collect


class Comparison(unittest.TestCase):
    def setUp(self):
        self.r = dict(book=sorted(m.rules.SPORTSBOOKS)[0], line="15/2", law_threshold="7.5",
                      variant="over-under", cutoff="2026-09-20T13:00:00Z", scheduled_kickoff="2026-09-20T17:00:00Z",
                      laws={m.rules.MARKET:["1/2","0","1/2"]},observations={
                          s:dict(price_american=-110,quote_at="2026-09-20T12:00:00Z") for s in ("over","under")})

    def test_exact(self):
        self.assertIsNotNone(m.pair(self.r))
        for k,x in [("law_threshold","8.5"),("line","7"),("variant","tier"),("cutoff",self.r["scheduled_kickoff"]),
                    ("cutoff","2026-09-20T11:59:59Z")]:
            with self.assertRaises(ValueError):
                m.pair(dict(self.r,**{k:x}))
        self.r["observations"]["under"]["quote_at"]="2026-09-20T12:00:01Z"
        with self.assertRaises(ValueError):
            m.pair(self.r)
        self.r["laws"]={}
        self.assertIsNone(m.pair(self.r))

    def test_changes(self):
        later=copy.deepcopy(self.r)
        later.update(cutoff="2026-09-20T16:30:00Z",line="8.5",law_threshold="8.5")
        self.assertEqual(m.movement({1:self.r},{1:later})["no_strictly_newer_quote"],1)
        for a in later["observations"].values():
            a["quote_at"]=later["cutoff"]
        self.assertEqual(m.movement({1:self.r},{1:later})["higher_line"],1)
        self.assertEqual(m.movement({1:self.r},{2:later})["no_later_frame_pair"],1)

    def test_safety(self):
        raw=b"a,b\n1,2"
        at=self.r["cutoff"]
        a=dict(size=len(raw),digest="sha256:"+hashlib.sha256(raw).hexdigest(),updated_at=at,name="foo.csv")
        self.assertEqual(validate(a,raw,at),a["digest"][7:])
        with self.assertRaises(ValueError):
            validate(a,raw[:-1]+b"3",at)
        with self.assertRaises(ValueError):
            validate(a,raw,"2026-09-20T12:59:59Z")
        with self.assertRaises(ValueError):
            collect(Path(__file__).parent/"unsafe")

    def test_denominators(self):
        b=json.loads(Path("reports/section94/market.json").read_bytes())
        for row in b["lists"]:
            self.assertEqual(row["filled"],sum(row[k] for k in ("wins","loss","unknown","dnp")))
            self.assertEqual(row["filled"]+row["empty"],row["requested"])
        for s in b["scores"]:
            if s["week"]==0 and s["category"]=="all":
                a=[i for i in b["pricing"]["reliability"] if i["method"]==s["method"]]
                self.assertAlmostEqual(sum(r["outcome_weight"] for r in a),s["outcomes"])
                self.assertEqual(sum(r["terms"] for r in a),s["terms"])
