import copy
from fractions import Fraction as F
from pathlib import Path
import tempfile
import unittest

from lab import s79_forward as f, s79_forward_grade as g
from lab import s79_residual as r
from lab.selection_policy import digest


class Section79Forward(unittest.TestCase):
    def test_unavailable_canonical_board_creates_no_issue(self):
        with tempfile.TemporaryDirectory() as temp:
            owner = Path(temp)
            result = f.stage(
                2026,
                14,
                owner,
                probe=lambda *_: {"qualified": False, "observed_week": 13},
            )
            self.assertEqual(result["state"], "awaiting qualified board")
            self.assertFalse(list(owner.rglob("issued.json.gz")))
            for season, week in ((2026, 13), (2025, 14), (2027, 1)):
                with self.assertRaises(ValueError):
                    f.stage(
                        season,
                        week,
                        owner,
                        probe=lambda *_: self.fail(
                            "Past origin or unqualified season accessed"
                        ),
                    )

    def test_exact_ties_and_spare_slots_preserve_native_order(self):
        big = 2**70
        p = [F(1, 2), F(big - 1, 2 * big), F(1, 3), F(1, 3), None]
        cases = [
            dict(
                offer_id=str(i),
                gsis=str(i),
                probability={r.PRIMARY: f.parent.fraction_pair(v)},
            )
            for i, v in enumerate(p)
        ]
        order = [
            dict(offer_id=i, athlete=i, event="1", score=-1, unrounded=-1)
            for i in ["0", "1", "3", "2", "4"]
        ]
        x = f.membership(cases, order)
        self.assertEqual(x["common-residual-first-six-under"], ["3", "2", "1", "0"])
        self.assertEqual(x["common-website-first-six-under"], ["0", "1", "3", "2"])
        self.assertEqual(x, f.membership(list(reversed(cases)), order))
        for bad in (order + [order[0]], order + [dict(order[0], offer_id="5")]):
            with self.assertRaises(ValueError):
                f.membership(cases, bad)
        with self.assertRaises(ValueError):
            f.membership(cases + [cases[0]], order)

    def test_native_primary_eligibility_precedes_player_deduplication(self):
        cases = [
            dict(offer_id=str(i), gsis="same", probability={r.PRIMARY: s})
            for i, s in enumerate([None, [1, 4], [1, 5]])
        ]
        pool = [
            dict(
                offer_id=str(i), athlete="same", event="g", score=score, unrounded=score
            )
            for i, score in enumerate([-3, -2, -1])
        ]
        selected = f.membership(cases, pool)
        self.assertEqual(selected["common-website-first-six-under"], ["1"])
        self.assertEqual(selected["common-residual-first-six-under"], ["2"])

    def test_zero_true_prior_donor_and_deduplication(self):
        game = "2026_13_A_B"
        c = dict(
            season=2026,
            week=13,
            game=game,
            team="A",
            opponent="B",
            role="RB",
            gsis="P",
            category="rec",
            line=0.5,
            windows={"all": {"expected_snaps": 20}},
            decisions={"raw": {"point": 2}},
        )
        h = dict(
            event=game, gsis="P", team="A", opponent="B", role="RB", stats={"rec": 0}
        )
        result = f.recent_donors([c, c], [h])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].actual, F(0))
        self.assertEqual(result[0].prevalence, 0)
        self.assertEqual(f.recent_donors([c], [dict(h, role="WR")]), [])
        self.assertEqual(f.recent_donors([c], [dict(h, stats={"rec": None})]), [])
        with self.assertRaises(ValueError):
            f.recent_donors([c], [h, h])
        other = dict(c, decisions={"raw": {"point": 5}})
        self.assertEqual(f.recent_donors([c, other], [h]), [])
        with self.assertRaises(ValueError):
            r.ResidualBank(result).forecast(
                season=2026,
                week=13,
                person="P",
                role="RB",
                raw=F(2),
                line=F(1, 2),
                snaps=F(20),
            )

    def test_reception_shrinkage_needs_four_real_appearances(self):
        c = dict(gsis="P", team="BUF", role="WR", category="rec", line=2.5)
        p = ({("P", "WR", "BUF"): [1, 2, 3, 4]}, {("P", "WR"): [3, 4, 5, 6]})
        self.assertEqual(f.reception_control(c, p), F(3, 4))
        self.assertIsNone(f.reception_control(dict(c, team="NYG"), p))
        self.assertIsNone(f.reception_control(dict(c, category="rec_yd"), p))

    def example(self):
        c = dict(
            offer_id="offer",
            gsis="a",
            game="2026_14_A_B",
            category="rec",
            line=2.5,
            kickoff="2026-12-13T18:00:00Z",
            probability={r.PRIMARY: [1, 4], "neutral": [1, 2]},
            literal_provider=2,
            residual_point=[3, 2],
            classic={"full": 2},
        )
        pkt = dict(
            issued_at="2026-12-12T18:00:00Z",
            model=f.MODEL,
            season=2026,
            week=14,
            source={},
            cases=[c],
            lists=f.membership(
                [c],
                [
                    dict(
                        offer_id="offer", athlete="a", event="1", score=-1, unrounded=-1
                    )
                ],
            ),
            original_first_six=[dict(source_id="a", offer_id=None)],
        )
        return (
            pkt,
            f.public_issue(pkt),
            {"revision": "e" * 64, "assets": {}, "events": [c["game"]]},
        )

    def test_grade_checks_final_identity_cutoff_and_missingness(self):
        x, p, s = self.example()
        at = "2026-12-14T00:00:00Z"
        got, _ = g.scored(x, p, [("under", 0)], s, s["events"], {}, at)
        self.assertEqual(got["known"], 1)
        self.assertEqual(got["binary"]["candidate"], 1 / 16)
        self.assertEqual(got["binary"]["mean_difference"], -3 / 16)
        self.assertEqual(got["lists"][0]["wins_per_slot"], 1 / 6)
        self.assertEqual(got["lists"][-1]["unresolved"], 1)
        for units, finals, observed in [
            ([("over", 0)], s["events"], at),
            ([("under", 0)], [], at),
            ([("dnp", 0)], s["events"], at),
            ([("under", 0)], s["events"], x["issued_at"]),
        ]:
            with self.assertRaises(ValueError):
                g.scored(x, p, units, s, finals, {}, observed)
        unknown, _ = g.scored(x, p, [("unresolved", None)], s, [], {}, at)
        self.assertIsNone(unknown["binary"]["candidate"])
        self.assertEqual(unknown["lists"][0]["unfilled"], 5)

    def test_native_bound_terms_replay_valid_support_and_source_time(self):
        import json
        from test_s78_forward import source_case

        r0 = source_case("alpha")
        r0["player"] = "101"
        r0["windows"]["all"]["expected_snaps"] = 25
        r0["decisions"]["raw"] = {"point": 1, "side": "under", "rank_score": 0.5 / 1.2}
        reg = json.loads(
            (f.ROOT / "reports/selections-registration-v1.json").read_bytes()
        )
        prop = dict(
            key="rec",
            adj=1,
            proj=1,
            forecast_base=1,
            forecast_base_source="provider_projection",
            mf=1,
            line=1.5,
            line_from="sleeper",
            lean="under",
            sleeper={"line": 1.5, "over": 1.8, "under": 1.8},
        )
        player = dict(
            id=r0["player"],
            game_id=r0["event"],
            team="MIA",
            opp="NE",
            pos="WR",
            props=[prop],
            injury=None,
            games_this_season=5,
            snap_share=0.8,
            proj_ppr=10,
        )
        pick = dict(
            game_id=r0["event"],
            player_id=r0["player"],
            key="rec",
            line_from="sleeper",
            line=1.5,
            direction="under",
            reference_model=f.website.MODEL,
            adj=1,
            score=-0.42,
        )
        board = dict(
            season=2026,
            week=14,
            generated_at="2026-12-10T08:00Z",
            picks={"under": [pick], "over": []},
            categories={"rec": {"lean": 0.3}},
            players=[player],
            games=[{"id": r0["event"], "kickoff": r0["kickoff"]}],
            execution_model={
                "model": f.website.MODEL,
                "engine_sha256": {
                    "pull/build.py": reg["build_sha256"],
                    "pull/scoring.py": reg["scoring_sha256"],
                },
            },
        )
        donors = [
            r.Donor(
                2026,
                week,
                f"2026_{week:02d}_MIA_NE",
                f"P{i}",
                "rec",
                "WR",
                "MIA",
                F(1),
                F(0),
                F(25),
                F(0),
            )
            for i in range(5)
            for week in range(2, 6)
        ]
        inputs = ([r0], board, {"upstream_revision": "a" * 40}, donors, ({}, {}))
        rows, lists, original = f.calculate(*inputs)
        self.assertEqual(len(rows), 1)
        self.assertEqual(lists["common-website-first-six-under"], [r0["offer_id"]])
        self.assertEqual(lists["common-residual-first-six-under"], [r0["offer_id"]])
        self.assertEqual(original[0]["offer_id"], r0["offer_id"])
        self.assertEqual(tuple(rows[0]["probability"]["p50d50"]), (15, 28))
        self.assertEqual(rows[0]["support"]["donors"], 20)
        r0["source_updated_ms"] = f.instant("2026-12-10T08:45Z").timestamp() * 1000
        later = f.calculate(*inputs)
        self.assertEqual(later[1]["common-website-first-six-under"], [])
        self.assertIsNone(later[2][0]["offer_id"])
        self.assertEqual(later[0][0]["probability"], rows[0]["probability"])
        pick["adj"] = 999
        with self.assertRaises(ValueError):
            f.calculate(*inputs)

    def test_modified_issue_late_receipt_and_wrong_week(self):
        x, i, _ = self.example()
        w = {
            k: i[k]
            for k in (
                "issued_at",
                "case_identity_sha256",
                "private_packet_sha256",
                "ordered_membership_sha256",
            )
        }
        w.update(
            schema="s79-github-pregame-witness/1",
            public_sha256=digest(i),
            blob=g.git_blob(g.encoded(i)),
            commit="1" * 40,
            path="releases/section79/forward/2026/w14/issue.json",
            observed_at="2026-12-12T18:01Z",
            github_contents_date="Sat, 12 Dec 2026 18:01:00 GMT",
            github_raw_date="Sat, 12 Dec 2026 18:01:00 GMT",
        )
        g.bound(i, w)
        for ww in (
            dict(w, observed_at=x["cases"][0]["kickoff"]),
            dict(w, path="releases/section79/forward/2026/w15/issue.json"),
            dict(w, private_packet_sha256="a" * 64),
            dict(w, github_raw_date="Sun, 13 Dec 2026 19:00:00 GMT"),
        ):
            with self.assertRaises(ValueError):
                g.bound(i, ww)
        y = copy.deepcopy(x)
        y["cases"][0]["literal_provider"] = 999
        with self.assertRaises(ValueError):
            g.bound(f.public_issue(y), w)
