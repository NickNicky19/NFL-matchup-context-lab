"""Synthetic checks for preserving a separately reviewed grade chain."""

import unittest
from unittest.mock import patch

from lab import s87_closeout as close
from lab.selection_policy import digest


UNKNOWN = ("unresolved", None)
INACTIVE = ("dnp", None)


class FinalWeekTests(unittest.TestCase):
    def test_prior_zero_and_inactive_survive_missing_rows(self):
        cases = [{"game": "earlier"}, {"game": "earlier"}, {"game": close.GAME}]
        now = close.append_units(
            cases, [("under", 0), INACTIVE, UNKNOWN],
            [UNKNOWN, UNKNOWN, ("under", -2)]
        )
        self.assertEqual(now, [("under", 0), INACTIVE, ("under", -2)])

    def test_no_revision_in_silence_or_change_to_earlier_statistics(self):
        for old, new in [
            (INACTIVE, ("under", 0)), (("under", 0), ("under", -1)),
            (UNKNOWN, ("over", 7)),
        ]:
            with self.subTest(old=old, new=new), self.assertRaises(ValueError):
                close.append_units([{"game": "earlier"}], [old], [new])

    def test_missing_or_regraded_monday_is_an_error(self):
        for old, new in [(UNKNOWN, UNKNOWN), (UNKNOWN, INACTIVE),
                         (("over", 4), ("over", 5))]:
            with self.subTest(old=old, new=new), self.assertRaises(ValueError):
                close.append_units([{"game": close.GAME}], [old], [new])

    def test_cross_study_threshold_shift_rejected(self):
        row = {k: "x" for k in close.prior.KEYS}
        row["line"] = 3.5
        with self.assertRaises(ValueError):
            close.prior.align({"cases": [row]}, [{"cases": [dict(row, line=4.5)]}])

    def test_prior_commitments_and_clocks_remain_pinned(self):
        for n, (pub, witness) in close.LOCKS.items():
            base = close.prior.public(n)
            doc = close.read(base / "issue.json")
            trace = close.read(base / "witness.json")
            self.assertEqual((digest(doc), digest(trace)), (pub, witness))
            self.assertLess(close.instant(trace["observed_at"]),
                            close.instant(doc["cohort_first_kickoff"]))
        for edition, sha in close.PREDECESSORS.items():
            path = close.ROOT / "reports/section86" / (edition + ".json")
            self.assertEqual(digest(close.read(path)), sha)


class IndividualCreditTests(unittest.TestCase):
    def setUp(self):
        self.cases, self.roster, self.snaps, self.weekly, self.box = [], [], [], [], {}
        self.units = [("under", 0)] * 18
        for i in range(18):
            tag = str(i)
            self.cases.append(dict(
                offer_id=tag, game=close.GAME, team="PIT", opponent="JAX",
                gsis=tag, category="pass_int", player=tag, role="QB",
            ))
            self.roster.append(dict(
                season="2026", week="14", game_type="REG", sleeper_id=tag,
                team="PIT", gsis_id=tag, pfr_id=tag, position="QB",
            ))
            self.snaps.append(dict(
                game_id=close.GAME, team="PIT", opponent="JAX", pfr_player_id=tag,
                offense_snaps="1",
            ))
            self.weekly.append(dict(
                game_id=close.GAME, team="PIT", opponent_team="JAX", player_id=tag,
                player_name=tag, passing_interceptions="0", interceptions="1",
            ))
            self.box["PIT", tag, "pass_int"] = 0

    def verify(self):
        with patch.object(close, "records", side_effect=[self.roster, self.snaps, self.weekly]):
            return close.verify_monday(self.cases, self.units, {}, self.box)

    def test_positive_offense_and_explicit_zero_pass_interceptions(self):
        self.assertEqual(self.verify(), digest([str(i) for i in range(18)]))

    def test_zero_snaps_cannot_supply_zero_grade(self):
        self.snaps[0]["offense_snaps"] = "0"
        with self.assertRaises(ValueError):
            self.verify()

    def test_wrong_team_or_missing_participant(self):
        self.snaps[0]["team"] = "JAX"
        with self.assertRaises(ValueError):
            self.verify()

    def test_ambiguous_name_cannot_identify_owner(self):
        self.weekly[1]["player_name"] = self.weekly[0]["player_name"]
        with self.assertRaises(ValueError):
            self.verify()

    def test_changed_final_credit(self):
        self.box["PIT", "0", "pass_int"] = 1
        with self.assertRaises(ValueError):
            self.verify()

    def test_duplicated_offer(self):
        self.cases[1]["offer_id"] = "0"
        with self.assertRaises(ValueError):
            self.verify()


class AggregateCloseoutTests(unittest.TestCase):
    def test_separate_source_editions_and_original_eligibility(self):
        base = close.ROOT / "reports/section87/grades"
        receipt = close.read(base / "receipt.json")
        self.assertEqual(receipt["source_sha256"], close.SOURCE)
        self.assertEqual(receipt["prepared_sha256"], close.PREPARED)
        for k, v in receipt["official"].items():
            self.assertEqual(digest(v), close.OBSERVATIONS[k])
        for mode, expected in [("native", (482, 0, 31)), ("supplemental", (490, 23, 0))]:
            with self.subTest(mode=mode):
                file = mode + ".json"
                doc = close.read(base / file)
                previous = close.read(close.ROOT / "reports/section86" / file)
                self.assertEqual(doc["previous_report_sha256"], digest(previous))
                self.assertEqual(doc["previous_evidence_sha256"], previous["source_sha256"])
                self.assertEqual(digest(doc), receipt["editions"][mode])
                self.assertEqual(doc["source_revision"], receipt["source_revision"])
                self.assertNotIn("offer_id", str(doc))
                self.assertNotIn("known_case_commitments", str(doc))
                summary, old = doc["summary"], previous["summary"]
                self.assertEqual(tuple(summary[k] for k in ("decided", "dnp", "unknown")), expected)
                self.assertEqual(summary["pending"], 0)
                self.assertEqual(summary["decided"] - old["decided"], receipt["newly_graded_terms"])
                self.assertEqual(summary["above"] - old["above"], 10)
                self.assertEqual(summary["below"] - old["below"], 8)
                self.assertEqual(summary["verified_zeros"], 45)
                self.assertEqual(doc["s79"]["paired"], expected[0] - 11)
                self.assertEqual(len(doc["s80"]), 4)
                for trial in doc["s80"]:
                    for k in ("challenger", "website"):
                        arm = trial[k]
                        self.assertEqual((arm["filled"], arm["unfilled"]), (0, 6))
                for field, count in [("s78_lists", 72), ("s84_lists", 32)]:
                    self.assertEqual(len(doc[field]), count)
                    for r, orig in zip(doc[field], previous[field], strict=True):
                        for k in ("ordered_membership_sha256", "requested", "filled", "unfilled"):
                            self.assertEqual(r[k], orig[k])
                        self.assertEqual(r["pending"], 0)
                        self.assertEqual(sum(r[k] for k in ("wins", "losses", "unknown",
                                                            "push", "dnp")), r["filled"])
                        self.assertEqual(r["all_hit"], r["wins"] == r["requested"])
