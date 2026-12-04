import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lab import rs_period_eval as research
from lab import rs_period_eval_grade as grades
from lab import rs_period_eval_market as markets
from lab import rs_period_eval_market_grade as owner_grades
from lab import rs_period_eval_model as model
from lab.rs_period_eval_inputs import first_five


def box(event, week, club, opponent, y=20, n=5):
    values = [(y, n), (0, 0), (0, 0), (0, 0)]
    p = {}
    for idx, per in enumerate(model.PERIODS):
        q = idx if idx < 4 else (0 if per in ("H1", "REG") else 1)
        v, c = values[q]
        p[per] = dict(pass_yd=v, rush_yd=v, pass_att=c, rush_att=c)
    p["FULL"] = p["REG"].copy()
    return dict(
        event=event,
        season=2026,
        week=week,
        team=club,
        opponent=opponent,
        periods=p,
        qualified={k: True for k in p["FULL"]},
    )


def player(r, pid="pid"):
    row = {k: v for k, v in r.items() if k != "qualified"}
    return dict(
        row, gsis_id=pid, position="QB", appearance="Positive offensive participation"
    )


class PeriodEngineering(unittest.TestCase):
    def test_official_signed_first_five_includes_laterals_and_team_credits(self):
        side = box("G", 1, "A", "B", 19, 6)
        plays = [
            [
                "G",
                100 + i,
                10 + i,
                1,
                [["A", "p" + str(i % 2), {"rush_att": 1, "rush_yd": n}]],
            ]
            for i, n in enumerate((-2, 5, 0, 10, -1, 5))
        ]
        plays[4][4].append(["A", "p3", {"rush_yd": 2}])
        z = first_five([side], reversed(plays))["G", "A"]
        self.assertEqual(
            (5, 14, [100, 101, 102, 103, 104]),
            (z["count"], z["actual"], [r["play"] for r in z["first"]]),
        )
        short = box("G", 1, "A", "B", 3, 2)
        self.assertEqual(
            (3, None),
            tuple(
                first_five([short], plays[:2])["G", "A"][k]
                for k in ("partial", "actual")
            ),
        )
        side["qualified"]["rush_att"] = False
        self.assertIsNone(first_five([side], plays)["G", "A"]["actual"])
        with self.assertRaises(ValueError):
            first_five([short], plays[:2] + plays[:1])

    def test_sparse_team_zero_requires_verified_box_and_played_period(self):
        r = box("G", 1, "A", "B")
        r["periods"]["Q1"].pop("pass_yd")
        self.assertEqual(model.period_value(r, "Q1", "pass_yd"), 0)
        self.assertIsNone(model.period_value(r, "Q5", "pass_yd"))
        r["qualified"]["pass_yd"] = False
        self.assertIsNone(model.period_value(r, "Q1", "pass_yd"))
        z = player(r)
        self.assertIsNone(model.period_value(z, "Q1", "pass_yd"))

    def test_equal_game_league_and_joint_thresholds(self):
        ds = []
        for i, y in enumerate((10, 30, 50, 70)):
            ds.append(
                model.Donor(
                    ("G1", "G1", "G2", "G3")[i],
                    (1, 1, 2, 3)[i],
                    "A",
                    "B",
                    str(i),
                    (y, y, 0, 0),
                    (1, 1, 0, 0),
                )
            )
        x = model.empirical(ds, "qb_pass")
        self.assertAlmostEqual(x["point"][0], (20 + 50 + 70) / 3)
        self.assertAlmostEqual(x["point"][4], sum(x["point"][:2]))
        self.assertEqual(x["games"], 3)
        self.assertAlmostEqual(x["raw"][4], 2 / 3)
        self.assertEqual(x, model.empirical(list(reversed(ds)), "qb_pass"))
        with self.assertRaises(ValueError):
            model.empirical(ds + [ds[0]], "qb_pass")
        with self.assertRaises(ValueError):
            model.empirical(ds, "qb_pass", cutpoints=[1])

    def test_unchanged_on_future_inputs_and_row_permutation(self):
        schedule = {}
        teams = []
        people = []
        seq = {}
        for w in range(1, 8):
            e = f"2026_{w:02d}_ARI_BUF"
            schedule[e] = dict(home_team="ARI", away_team="BUF", season=2026, week=w)
            for t, o in (("ARI", "BUF"), ("BUF", "ARI")):
                r = box(e, w, t, o, 20 + w, 5)
                teams.append(r)
                people.append(player(r, t + "QB"))
                seq[e, t] = dict(actual=20 + w, count=5, qualified=True)

        def six(ps, clubs):
            return [
                r
                for r in research.historical(ps, clubs, schedule, seq)
                if r["week"] == 6
            ]

        earlier = six(people, teams)
        p2, t2 = copy.deepcopy(people), copy.deepcopy(teams)
        for r in p2 + t2:
            if r["week"] == 7:
                for per in r["periods"].values():
                    for k in ("pass_yd", "rush_yd"):
                        per[k] = 991
        self.assertEqual(earlier, six(list(reversed(p2)), list(reversed(t2))))
        with self.assertRaisesRegex(ValueError, "future"):
            list(model.week_forecasts(2026, 6, {}, people, teams, seq))

    def test_offensive_role_is_outcome_eligibility(self):
        f = dict(
            week=1,
            event="G",
            team="A",
            opponent="B",
            player="p",
            period="Q1",
            target="qb_pass",
        )
        r = player(box("G", 1, "A", "B", 0, 0), "p")
        self.assertEqual(research.grade_row(f, {("G", "A", "p"): r}, {}, {})[0], 0)
        r["position"] = "TE"
        self.assertIsNone(research.grade_row(f, {("G", "A", "p"): r}, {}, {})[0])

    def test_actual_grade_reopens_frozen_research_only_projection(self):
        data = dict(
            events={},
            period_player_games=[],
            period_team_games=[],
            period_credit_plays=[],
        )
        out = grades.grade(
            data, observed_at="2026-12-04T00:10:00Z", source_revision="no-finals"
        )
        self.assertEqual((out["known"], out["total"]), (0, 1274))
        with TemporaryDirectory() as td:
            path = Path(td) / "altered.gz"
            path.write_bytes(grades.FROZEN.read_bytes() + b"x")
            with self.assertRaises(ValueError):
                grades.read_frozen(path)

    def test_period_ledger_monotone_corrected_and_zero_protected(self):
        frozen = [
            dict(
                event="G",
                team="A",
                player="p",
                target="qb_pass",
                period="Q1",
                threshold=50,
                forecasts={"own8": {"p": 0.3, "point": 10}},
            )
        ]
        first = "2026-12-04T03:00:00Z"

        def example(value):
            return {
                "statistical_grades": [
                    dict(
                        identity=("G", "A", "p", "qb_pass", "Q1"),
                        actual=value,
                        outcome_state="waiting"
                        if value is None
                        else "qualified official period",
                    )
                ],
                "qualified_final_games": ["G"],
                "outcome_states": {},
            }

        def feed(root, src, clock, value):
            with (
                patch.object(grades, "grade", return_value=example(value)),
                patch.object(
                    grades,
                    "read_frozen",
                    return_value=(frozen, {"first_local_persistence_utc": first}),
                ),
            ):
                return grades.persist(root, {}, source_revision=src, observed_at=clock)

        with TemporaryDirectory() as td:
            r = Path(td)
            a = feed(r, "first", first, 0)
            self.assertEqual(a["zero_outcomes"], 1)
            b = feed(r, "partial", "2026-12-05T03:00:00Z", None)
            self.assertEqual(b["known"], 1)
            c = feed(r, "correction", "2026-12-06T03:00:00Z", 5)
            self.assertEqual((c["known"], c["zero_outcomes"]), (1, 0))
            self.assertEqual(feed(r, "first", "2026-12-07T03:00:00Z", 0), c)
            with self.assertRaises(ValueError):
                feed(r, "first", "2026-12-07T03:00:00Z", 3)
            with self.assertRaises(ValueError):
                feed(r, "earlier", first, 0)
            folder = r / "releases/period-prediction-grades/2026-w13"
            record = json.loads((folder / (c["revision"] + ".json")).read_bytes())
            self.assertEqual(record["corrected_previously_known"], 1)
            self.assertEqual(len(list(folder.glob("*.json"))), 4)

    def test_market_selection_ambiguous_anchors_ties_and_unique_players(self):
        def row(offer, p, player, per):
            return {
                "target": "qb_pass",
                "contract": "normal half-line statistical",
                "source": {
                    "market_id": offer,
                    "event": "G",
                    "gsis": player,
                    "period": per,
                },
                "forecasts": {
                    a: {"p": p if a != "neutral" else 0.5} for a in model.ARMS
                },
            }

        rows = [
            row("a", 0.8, "1", "Q1"),
            row("b", 0.9, "1", "H1"),
            row("c", 0.75, "2", "Q1"),
            row("d", 0.1, "2", "Q1"),
            row("e", 0.1, "3", "Q1"),
            row("f", 0.5, "4", "H1"),
        ]
        a = markets.memberships(rows)
        self.assertEqual(a, markets.memberships(list(reversed(rows))))
        self.assertEqual(a["ambiguous_groups"], 1)
        self.assertEqual(
            a["by_arm"]["mix"]["over"]["6"], dict(capacity=6, order=["b"], unfilled=5)
        )
        self.assertEqual(a["by_arm"]["mix"]["under"]["6"]["order"], ["e"])
        self.assertEqual(a["by_arm"]["neutral"]["over"]["12"]["unfilled"], 12)

    def test_owner_threshold_grader_separates_inclusive_and_partial_tickets(self):
        def obs(k, cut):
            return {
                "target": "qb_pass",
                "contract": "inclusive milestone statistical",
                "statistical_event_cut": cut,
                "source": {"market_id": k, "period": "H1"},
                "forecasts": {"mix": {"p": 0.8}},
            }

        body = dict(
            rows=[obs("a", 100), obs("b", 125)],
            statistical_rankings={
                "by_arm": {
                    "mix": {
                        "over": {
                            "1": {"order": ["a"], "unfilled": 0},
                            "3": {"order": ["a", "b"], "unfilled": 1},
                        }
                    }
                }
            },
        )
        z = owner_grades.report(body, {"a": 100}, {})
        self.assertEqual(z["matched_scoring"], 1)
        self.assertAlmostEqual(z["score_panels"][0]["binary_brier"], 0.04)
        self.assertEqual(
            [p["ticket"] for p in z["statistical_ordered_capacities"]],
            ["all statistical legs hit", "unfilled capacity"],
        )
        self.assertEqual(z["venue_settlements"], 0)


class PeriodMarketBoundary(unittest.TestCase):
    def market(self, mid, kind, threshold, updated="2026-12-03T23:00:00Z"):
        return dict(
            market_id=mid,
            season=2026,
            week=13,
            source="ESPN_DraftKings_100",
            category="rush_yd",
            role="RB",
            gsis="gsis1",
            event="e",
            team="A",
            opponent="B",
            game="game",
            period="Q1",
            kind=kind,
            threshold=threshold,
            comparator=">=" if kind == "milestone" else "over/under/equal",
            source_body_sha256=["test"],
            source_rows=[["page", 1, 0]],
            offered_sides=["at_least"] if kind == "milestone" else [],
            source_payout_multipliers={},
            source_update_utc=[updated],
            observed_utc="2026-12-03T23:05:00Z",
            kickoff="2026-12-04T01:15:00Z",
        )

    def test_exact_observed_operator_keeps_milestones_distinct(self):
        page = {"page": dict(observed="2026-12-03T23:05:00Z")}

        def query(_row, _target, _cut):
            return {"mix": {"p": 0.51}}

        a = markets.candidates(
            [
                self.market("half", "normal", 4.5),
                self.market("mile", "milestone", 5),
                self.market("int", "normal", 5),
            ],
            query,
            page,
        )
        self.assertEqual([r["statistical_event_cut"] for r in a], [5, 5, None])
        self.assertEqual(
            [r["ordinary_statistical_direction"] for r in a], [{"mix": "over"}, {}, {}]
        )
        self.assertTrue(all(not r["qualified_priced_market"] for r in a))
        with self.assertRaises(ValueError):
            markets.candidates(
                [self.market("late", "normal", 4.5, "2026-12-03T23:20:00Z")],
                query,
                page,
            )
        with self.assertRaises(ValueError):
            markets.candidates([self.market("double", "normal", 4.5)] * 2, query, page)

    def test_foreign_or_future_final_does_not_grade_current_frozen_rows(self):
        _, issue = grades.read_frozen()
        g = issue["games"][0]
        e = g["event"]
        data = dict(
            events={
                e: dict(
                    game_id=e,
                    espn="foreign",
                    home_team=g["teams"][0],
                    away_team=g["teams"][1],
                    week=13,
                )
            },
            period_team_games=[],
            period_player_games=[],
            period_credit_plays=[],
        )
        with self.assertRaisesRegex(ValueError, "identity"):
            grades.grade(
                data, source_revision="revision", observed_at="2026-12-10T00:00:00Z"
            )
        data["events"][e]["espn"] = g["espn"]
        with self.assertRaisesRegex(ValueError, "premature"):
            grades.grade(
                data, source_revision="revision", observed_at="2026-12-03T23:59:00Z"
            )
        with self.assertRaisesRegex(ValueError, "Missing one side"):
            grades.grade(
                data, source_revision="revision", observed_at="2026-12-10T00:00:00Z"
            )

    def test_owner_retains_known_zero_after_partial_and_regrades_only_later_revision(
        self,
    ):
        fixture = {
            "rows": [
                {
                    "source": self.market("k", "normal", 4.5),
                    "target": "rb_rush",
                    "contract": "normal half-line statistical",
                    "statistical_event_cut": 5,
                    "forecasts": {"mix": {"p": 0.6}},
                }
            ],
            "statistical_rankings": {
                "by_arm": {"mix": {"under": {"1": {"order": ["k"], "unfilled": 0}}}}
            },
        }
        receipt = {"first_independent_local_persistence_utc": "2026-12-04T00:00:00Z"}

        def produce(path, src, clock, known):
            with (
                patch.object(owner_grades, "reopen", return_value=(fixture, receipt)),
                patch.object(
                    owner_grades, "labels", return_value=(known, {"known": len(known)})
                ),
            ):
                return owner_grades.persist(Path("private"), path, {}, src, clock)

        with TemporaryDirectory() as td:
            path = Path(td)
            a = produce(path, "one", "2026-12-04T04:00:00Z", {"k": 0})
            self.assertEqual(a["statistical_ordered_capacities"][0]["wins"], 1)
            b = produce(path, "two", "2026-12-04T05:00:00Z", {})
            self.assertEqual(
                (b["prior_known_retained_after_gap"], b["matched_scoring"]), (1, 1)
            )
            c = produce(path, "three", "2026-12-04T06:00:00Z", {"k": 7})
            self.assertEqual(
                (
                    c["statistical_ordered_capacities"][0]["losses"],
                    c["corrected_known"],
                ),
                (1, 1),
            )
            self.assertEqual(produce(path, "one", "2026-12-04T07:00:00Z", {"k": 0}), c)
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                produce(path, "three", "2026-12-04T08:00:00Z", {"k": 8})
