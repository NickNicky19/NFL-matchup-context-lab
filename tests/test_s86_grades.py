"""Frozen grade and public projection invariants without owner records or solvers."""

from unittest import TestCase
import gzip
import json
from lab import s86_grades as grades, s86_shadow as fit
from lab.s86_grades import ROOT, read, digest

REPORT = ROOT / "reports/section86"


class FrozenChecks(TestCase):
    def test_editions(self):
        for name, expected in [
            ("native", (464, 0, 31)),
            ("supplemental", (472, 23, 0)),
        ]:
            doc = read(REPORT / (name + ".json"))
            summary = doc["summary"]
            self.assertEqual(
                tuple(summary[k] for k in ("decided", "dnp", "unknown")), expected
            )
            self.assertEqual((summary["pending"], summary["verified_zeros"]), (18, 44))
            self.assertEqual(sum(v["eligible"] for v in doc["categories"]), 513)
            for n, count in ((78, 72), (84, 32)):
                rows = doc[f"s{n}_lists"]
                self.assertEqual(len(rows), count)
                for r in rows:
                    self.assertEqual(
                        sum(
                            r[k]
                            for k in (
                                "wins",
                                "losses",
                                "dnp",
                                "unknown",
                                "pending",
                                "push",
                                "unfilled",
                            )
                        ),
                        r["requested"],
                    )
                    self.assertEqual(r["all_hit"], r["wins"] == r["requested"])
                    self.assertEqual(r["wins_per_slot"], r["wins"] / r["requested"])
            self.assertEqual(doc["s79"]["paired"], expected[0] - 11)
            self.assertEqual(doc["s79"]["reference"], 0.25)
            self.assertNotIn("offer_id", str(doc))
        for n in (78, 84):
            lists = lambda name: [
                r["ordered_membership_sha256"]
                for r in read(REPORT / (name + ".json"))[f"s{n}_lists"]
            ]
            self.assertEqual(lists("native"), lists("supplemental"))

    def test_clean_checkout(self):
        from lab.publication import check_projection_index, STATISTICAL_PROJECTIONS
        files = {p.relative_to(ROOT).as_posix() for p in STATISTICAL_PROJECTIONS}
        check_projection_index(files)
        files.remove("reports/section86/grid-panels.ndjson.gz")
        with self.assertRaisesRegex(ValueError, "grid-panels"):
            check_projection_index(files)

    def test_grid(self):
        path = REPORT / "grid-panels.ndjson.gz"
        receipt = read(REPORT / "grid14.json")
        self.assertEqual(
            grades.ledger.hashed(path.read_bytes()), receipt["panels_sha256"]
        )
        with gzip.open(path) as stream:
            rows = [json.loads(l) for l in stream]
        self.assertEqual(len(rows), 459 * 2 * 13)
        self.assertTrue(
            all(
                r["support_games"] <= 14
                and r["scored"] <= r["supported"]
                and r["week_interval"] is None
                for r in rows
            )
        )
        self.assertFalse(any("offer_id" in r or "gsis" in r for r in rows))

    def test_identity(self):
        x = {k: "same" for k in grades.KEYS}
        one = {"cases": [x]}
        grades.align(one, [one])
        for k in grades.KEYS:
            with self.assertRaises(ValueError):
                grades.align(one, [{"cases": [dict(x, **{k: "changed"})]}])
        with self.assertRaises(ValueError):
            grades.align({"cases": [x, x]}, [])

    def test_exact_line(self):
        at = "2026-12-14T11:00:00Z"
        row = dict(
            season=2026, week=14,
            offer_id="a",
            option_commitment="a",
            game="g",
            gsis="p",
            line=-0.5,
            category="rush_yd",
            directions={"raw": "over"},
            kickoff="2026-12-13T17:00:00Z",
        )

        def observe(unit, finals=("g",)):
            return fit.score(
                dict(season=2026, week=14, cases=[row], lists=[]),
                dict(season=2026, week=14, private_packet_sha256="a", ordered_membership_sha256="x"),
                [unit],
                dict(revision="source", assets={}),
                finals,
                at,
            )[0]

        self.assertEqual(observe(("under", -1))["ordinary"][0]["losses"], 1)
        self.assertEqual(observe(("over", 0))["categories"][0]["verified_zeros"], 1)
        self.assertEqual(observe(("dnp", None))["ordinary"][0]["losses"], 0)
        self.assertEqual(
            observe(("unresolved", None), ())["categories"][0]["pending"], 1
        )
        for bad in [
            ("under", 0),
            ("dnp", 0),
            ("unresolved", 0),
            ("over", None),
            ("over", False),
            ("push", 0),
        ]:
            with self.assertRaises(ValueError):
                observe(bad)
        with self.assertRaises(ValueError):
            observe(("over", 0), ())

    def test_reconcile(self):
        x = read(REPORT / "website.json")
        self.assertEqual(x["w13_rows_changed"], 22)
        self.assertEqual(len(x["lists"]), 68)
        for r in x["lists"]:
            self.assertEqual(r["venue_unknown"], r["selected"])
            self.assertEqual(
                r["selected"],
                sum(
                    r[k]
                    for k in (
                        "wins",
                        "losses",
                        "dnp",
                        "push",
                        "unknown",
                        "pending",
                        "did_not_play",
                    )
                ),
            )
        self.assertEqual(
            {
                (r["mask"], r["side"]): (r["raw_wins"], r["website_wins"])
                for r in x["s80"]
            },
            {
                ("strict", "over"): (12, 9),
                ("statistical", "over"): (24, 21),
                ("strict", "under"): (6, 7),
                ("statistical", "under"): (29, 32),
            },
        )

    def test_no_interim_admission(self):
        a = read(REPORT / "combined.json")
        self.assertFalse(a["minimum_support_met"])
        self.assertFalse(a["prespecified_paired_improvement_met"])
        self.assertEqual(a["distinct_scheduled_weeks"], 2)
        self.assertEqual({v["distinct_games"] for v in a["primary"]}, {27})
        for r in read(REPORT / "native.json")["s84"]:
            if r["method"] == "ridge":
                self.assertIsNone(r.get("binary_brier"))
            if r["method"] == "neutral":
                self.assertEqual(r["binary_brier"], 0.25)
            if r["method"] == "calibration_over":
                self.assertEqual(sum(b["n"] for b in r["reliability"]), r["known"])
