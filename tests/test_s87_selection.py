"""Offline checks of paired public commitments and the original-order follow-up."""
from email.utils import parsedate_to_datetime
import hashlib
import json
import unittest

from lab import s87_selection as panel
from lab.evaluate import instant


def read(p):
    return json.loads(p.read_bytes())


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def picks():
    return [dict(id=str(i), athlete=i, week=15, category="rec", side="under",
                 full=4, line=5.5, rank=i, raw=x, label=y)
            for i, (x, y) in enumerate([(5, "win"), (None, "loss"), (5.5, "unknown"),
                                      (7, "win"), (3, "dnp"), (1, "win"), (0, "win")], 1)]


class SelectionPanelTests(unittest.TestCase):
    def test_missing_tied_and_opposite_abstain_in_place(self):
        self.assertEqual(panel.slots(picks(), "under", 6, True),
                         ["1", None, None, None, "5", "6"])
        self.assertEqual(panel.slots(picks(), "over", 6, True), [None]*6)
        self.assertEqual(panel.slots(picks(), "under", 6, False), list("123456"))
        table = panel.summarize(picks(), [15])
        a, b = [g for g in table if g["side"]=="under" and g["capacity"]==6]
        self.assertEqual((a["wins"], a["losses"], a["unknown"], a["dnp"]), (3, 1, 1, 1))
        self.assertEqual((b["wins_per_slot"], b["abstained"], b["accuracy"]), (2/6, 3, 1))
        self.assertEqual(b["all_hit"], 0)

    def test_reordering_duplicate_and_wrong_week(self):
        a = picks()
        with self.assertRaises(ValueError):
            panel.slots(a[::-1], "under", 6, True)
        with self.assertRaises(ValueError):
            panel.summarize(a, [15, 16])
        a[2]["athlete"] = 1
        with self.assertRaises(ValueError):
            panel.slots(a, "under", 6, False)

    def test_grade_states(self):
        t = picks()[0]
        self.assertEqual(panel.label(t, 0, "known"), "win")
        self.assertEqual(panel.label(t, -1, "known"), "win")
        self.assertEqual(panel.label(t, 5.5, "known"), "push")
        self.assertEqual(panel.label(t, None, "statistical DNP"), "dnp")
        self.assertEqual(panel.label(t, None, "unresolved"), "unknown")
        with self.assertRaises(ValueError):
            panel.label(t, 0, "dnp")

    def test_panel_cannot_drop_or_backfill_lists(self):
        issue = read(panel.ROOT87/"2026-w15-issue.json")
        a = picks()
        packet = dict(issue, ranked=a, receptions=a, lists=[
            dict(side=s, capacity=k, selective=f, ordered=panel.slots(a,s,k,f))
            for s in panel.SIDES for k in panel.CAPS for f in (False,True)])
        self.assertEqual(len(panel.commit(packet)["lists"]), 24)
        last = packet["lists"].pop()
        with self.assertRaises(ValueError):
            panel.commit(packet)
        packet["lists"].append(last)
        last["ordered"][1] = "2"
        with self.assertRaises(ValueError):
            panel.commit(packet)

    def test_week_15_readback_and_adversarial_origin(self):
        d = panel.ROOT87
        doc = read(d/"2026-w15-issue.json")
        w = read(d/"2026-w15-witness.json")
        reg = read(d/"registration-readback.json")
        self.assertEqual(sha(d/"registration.json"), panel.REG)
        self.assertEqual(reg["sha256"], panel.REG)
        self.assertLess(instant(reg["raw"]["read_completed"]), instant(doc["issued_at"]))
        panel.validate_witness(doc, w)
        with self.assertRaises(ValueError):
            panel.validate_witness(dict(doc, reception_terms=169), w)
        with self.assertRaises(ValueError):
            panel.validate_witness(doc, dict(w, raw=dict(w["raw"], read_completed=doc["first_kickoff"])))
        with self.assertRaises(ValueError):
            panel.validate_witness(doc, dict(w, contents=dict(w["contents"], url="https://invalid/")))
        self.assertEqual([(v["side"],v["receptions"]) for v in doc["lists"]
                          if v["requested"]==6 and not v["agreement_only"]], [("over",0),("under",2)])

    def test_prior_studies_one_board_five_distinct_commits_to_forecasts(self):
        ids = set()
        bodies = set()
        for section, prefix in [(78,""),(78,"grid-"),(79,""),(80,""),(84,"")]:
            d = panel.ROOT / f"releases/section{section}/forward/2026/w15"
            path = d/(prefix+"issue.json")
            issue = read(path)
            proof = read(d/(prefix+"witness.json"))
            self.assertEqual(proof["path"], path.relative_to(panel.ROOT).as_posix())
            self.assertEqual(proof.get("public_sha256", proof.get("sha256")), sha(path))
            self.assertEqual(proof["private_packet_sha256"], issue["private_packet_sha256"])
            bodies.add(sha(path))
            ids.add(issue["case_identity_sha256"])
            self.assertEqual(issue.get("case_count",issue.get("eligible")), 631)
            cutoff = instant(issue["cohort_first_kickoff"])
            for k in ("contents_date", "raw_date"):
                t = parsedate_to_datetime(proof.get("github_"+k, proof.get(k)))
                self.assertLessEqual(instant(issue["issued_at"]), t)
                self.assertLess(t, cutoff)
            self.assertLess(instant(proof["observed_at"]),cutoff)
        self.assertEqual(len(bodies),5)
        self.assertEqual(ids,{read(panel.ROOT87/"eligibility.json")["case_identity_sha256"]})

    def test_nonempty_joint_eligibility_preserves_missing_slots(self):
        path = panel.ROOT/"releases/section80/forward/2026/w15/issue.json"
        s = read(path)
        c = read(panel.ROOT87/"eligibility.json")["population"]["all"]["counts"]
        self.assertEqual(c["native"], c["matched"]+c["different_line_or_no_original"])
        self.assertEqual(c["matched"], c["timely"]+c["updated_after_forecast"])
        self.assertEqual(c["timely"], c["failed_other_gates"]+c["qualified"])
        self.assertEqual(s["pre_direction_eligible"],c["qualified"])
        self.assertEqual([(g["pair"],g["side"],g["website_filled"],g["challenger_filled"])
                          for g in s["primary"]], [("raw","over",3,2),("raw","under",0,0),
                          ("residual","over",3,1),("residual","under",0,2)])

    def test_historical_selected_credits_and_order(self):
        review=read(panel.ROOT87/"original-prefix-review.json")
        for j,r in enumerate(review["results"]):
            for k in ["wins","losses","abstained","dnp","unknown","push","original_unfilled","all_hit"]:
                self.assertEqual(r[k],sum(v[j][k] for v in review["weekly"].values()))
            self.assertEqual(r["requested"],r["filled"]+r["original_unfilled"]+r["abstained"])
            self.assertEqual(r["filled"],r["decided"]+r["push"]+r["unknown"]+r["dnp"])
        match=read(panel.ROOT87/"paired-receptions.json")["w5_14"]
        self.assertEqual((match["direction"]["n"],match["ranked"]["under"]["n"]),(1101,25))
        self.assertEqual(sum(g["full"]["correct"]-g["raw"]["correct"] for g in match["flips"].values()),
                         match["direction"]["full"]["correct"]-match["direction"]["raw"]["correct"])

    def test_full_week_native_append_and_supplemental_isolation(self):
        folder = panel.ROOT87/"grades"
        receipt = read(folder/"receipt.json")
        for n,row in receipt["native_chain"].items():
            path = panel.ROOT/f"releases/section{n}/forward/2026/w14/grades"
            chain = {v["private_grade_sha256"]:v for v in map(read,path.glob("*.json"))}
            prior = chain[row["previous"]]
            final = chain[row["staged"]]
            self.assertEqual(final["previous_grade_sha256"],row["previous"])
            self.assertEqual(final["known"]-prior["known"],receipt["newly_graded_terms"])
            self.assertEqual(final["forecast_issue_sha256"],receipt["issues"][n]["issue_sha256"])
            self.assertEqual(final["grade_input_sha256"],prior["grade_input_sha256"])
        for name, expected in [("native",(482,0,31)),("supplemental",(490,23,0))]:
            d = read(folder/(name+".json"))
            self.assertEqual(tuple(d["summary"][k] for k in ("decided","dnp","unknown")),expected)
            self.assertEqual(d["summary"]["pending"],0)
            older = read(panel.ROOT/f"reports/section86/{name}.json")
            for key in ("s78_lists","s84_lists"):
                self.assertEqual([m["ordered_membership_sha256"] for m in older[key]],
                                 [m["ordered_membership_sha256"] for m in d[key]])
        self.assertEqual(sha(folder/"grid-panels.ndjson.gz"),read(folder/"grid.json")["panels_sha256"])
        self.assertEqual(read(folder/"grid.json")["parent_grade_sha256"],receipt["native_chain"]["78"]["staged"])
