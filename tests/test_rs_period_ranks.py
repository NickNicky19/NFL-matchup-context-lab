from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from fractions import Fraction
from lab import rs_period_ranks as pr
from lab import rs_period_ranks_reference as ref
from lab.rs_period_ranks_roles import contributions
from lab import rs_period_ranks_players as individuals


def example(year=2025):
    game = f"{year}_01_DAL_NYG"
    people = [
        ("DAL", "p1", "QB"),
        ("DAL", "p2", "RB"),
        ("DAL", "p3", "WR"),
        ("NYG", "a", "QB"),
        ("NYG", "b", "RB"),
    ]
    plays = [
        [game, 101, 1, 1, [["DAL", "p1", {"pass_att": 1, "pass_yd": 12}]]],
        [
            game,
            102,
            2,
            1,
            [
                ["DAL", "p2", {"rush_att": 1, "rush_yd": -5}],
                ["DAL", None, {"rush_yd": 3}],
            ],
        ],
        [game, 103, 3, 2, [["DAL", "p3", {"pass_att": 1, "pass_yd": 6}]]],
        [game, 104, 4, 3, [["DAL", "p1", {"rush_att": 1, "rush_yd": -1}]]],
    ]
    avail = [p for p in pr.PERIODS if p != "OT"]
    rows = []
    profiles = []
    positions = []
    full = []
    pc = {(s, p): pos for s, p, pos in people}
    for side, opp in [("DAL", "NYG"), ("NYG", "DAL")]:
        ps = {}
        sums = {}
        for per in avail:
            nums = {}
            bypos = {}
            for _, _, _, q, owners in plays:
                if per not in pr.periods(q):
                    continue
                for t, p, a in owners:
                    if t != side:
                        continue
                    for k, v in a.items():
                        nums[k] = nums.get(k, 0) + v
                        key = pc.get((t, p), "other"), k
                        bypos[key] = bypos.get(key, 0) + v
            ps[per] = nums
            sums[per] = bypos
        qual = {k: True for k in ["pass_yd", "rush_yd", "pass_att", "rush_att"]}
        rows.append(
            dict(
                event=game, week=1, team=side, opponent=opp, periods=ps, qualified=qual
            )
        )
        for pos, cat, den in [
            ("RB", "rush_yd", "rush_att"),
            ("QB", "pass_yd", "pass_att"),
        ]:
            for k in [cat, den]:
                full.append(
                    dict(
                        event=game,
                        team=side,
                        position=pos,
                        category=k,
                        group_total=sums["FULL"].get((pos, k), 0),
                    )
                )
                for per in avail:
                    positions.append(
                        dict(
                            event=game,
                            team=side,
                            week=1,
                            opponent=opp,
                            position=pos,
                            period=per,
                            category=k,
                            actual=sums[per].get((pos, k), 0),
                            exposure=sums[per].get((pos, den), 0) if k == cat else None,
                        )
                    )
    for t, p, pos in people:
        personal = {
            per: {
                field: sum(
                    st.get(field, 0)
                    for _, _, _, q, owners in plays
                    if per in pr.periods(q)
                    for club, pid, st in owners
                    if (club, pid) == (t, p)
                )
                for field in ("rush_att", "rush_yd", "pass_att", "pass_yd")
            }
            for per in avail
        }
        profiles.append(
            dict(
                event=game,
                team=t,
                gsis_id=p,
                player=p,
                periods=personal,
                position=pos,
                appearance="Positive offensive participation",
            )
        )
    return dict(
        period_team_games=rows,
        period_credit_plays=plays,
        period_position_games=positions,
        position_games=full,
        period_player_games=profiles,
        sequence_personnel=[[game, t, p, pos, "offense"] for t, p, pos in people],
    )


class PeriodRankTests(unittest.TestCase):
    def by(self, data=None):
        return {
            (r["team"], r["dataset"], r["period"]): r
            for r in pr.cells(data or example(), 2025)
        }

    def test_trick_pass_kneel_and_lateral_keep_official_team_role_and_period_identity(
        self,
    ):
        v = self.by()
        self.assertEqual(
            (
                v["DAL", "period_team_pass_yards", "H1"]["y"],
                v["DAL", "period_qb_pass_yards", "H1"]["y"],
            ),
            (18, 12),
        )
        self.assertEqual(
            (
                v["DAL", "period_team_rush_yards", "FULL"]["y"],
                v["DAL", "period_rb_rush_yards", "FULL"]["y"],
            ),
            (-3, -5),
        )
        self.assertEqual(
            (
                v["DAL", "period_team_rush_yards", "Q1"]["unassigned_y"],
                v["DAL", "period_team_rush_yards", "Q1"]["n"],
            ),
            (3, 1),
        )
        self.assertEqual(v["NYG", "period_qb_pass_yards", "Q1"]["y"], 0)
        self.assertNotIn(("NYG", "period_qb_pass_yards", "OT"), v)

    def test_independent_official_attempt_mask_prevents_unqualified_rate_from_passing(
        self,
    ):
        d = example()
        for r in d["period_position_games"]:
            if (r["team"], r["category"]) == ("DAL", "pass_att"):
                r["actual"] = None
        r = self.by(d)["DAL", "period_qb_pass_yards", "Q1"]
        self.assertEqual(r["y"], 12)
        self.assertIsNone(r["n"])

    def test_unknown_yardage_qualified_zero_and_bye_are_three_states(self):
        d = example()
        for r in d["period_position_games"]:
            if r["team"] == "DAL" and r["category"] == "pass_yd":
                r["actual"] = None
                r["exposure"] = None
        output = pr.ranked(pr.augment(pr.cells(d, 2025)), 2025, "revision")[
            "period_qb_pass_yards"
        ]
        by = {
            r["team"]: r
            for r in output
            if r["week"] == 0 and r["period"] == "Q1" and r["side"] == "offense"
        }
        self.assertIsNone(by["DAL"]["total_yards"])
        self.assertEqual(by["DAL"]["unknown_games"], 1)
        self.assertEqual(by["NYG"]["verified_zeros"], 1)
        self.assertEqual(by["NYG"]["total_yards"], 0)
        self.assertIsNone(by["NYG"]["efficiency"])
        self.assertEqual(by["GB"]["games"], 0)
        self.assertIsNone(by["GB"]["coverage"])

    def test_correct_as_of_cohorts_direction_and_competition_tie(self):
        d = example()
        ranks = pr.ranked(pr.augment(pr.cells(d, 2025)), 2025, "revision")[
            "period_qb_pass_yards"
        ]
        for side, club in [("offense", "DAL"), ("defense", "DAL")]:
            r = next(
                r
                for r in ranks
                if r["week"] == 1
                and r["period"] == "H1"
                and r["side"] == side
                and r["team"] == club
            )
            self.assertEqual(r["production_rank"], 1)
            self.assertEqual(r["window"], "Week only")
            self.assertEqual(r["through_week"], 1)
        tie = [
            r["production_rank"]
            for r in ranks
            if r["week"] == 0
            and r["side"] == "defense"
            and r["period"] == "Q4"
            and r["team"] in ("DAL", "NYG")
        ]
        self.assertEqual(tie, [1, 1])

    def test_no_later_outcomes_or_input_order_in_opponent_residuals(self):
        row = self.by()["DAL", "period_qb_pass_yards", "FULL"]
        matches = [
            dict(row, event=f"event-{w}", week=w, y=10 * w, n=w) for w in range(1, 6)
        ]

        def v(rows):
            return {
                (r["event"], r["side"]): (r["adj_y"], r["adj_rate_y"])
                for r in pr.augment(rows)
                if r["week"] <= 4
            }

        altered = deepcopy(matches)
        altered[-1]["y"] = 900
        self.assertEqual(v(matches), v(altered[::-1]))
        self.assertEqual(v(matches)["event-4", "offense"], (Fraction(20), 0))
        self.assertEqual(v(matches)["event-3", "offense"], (None, None))

    def test_duplicate_credit_foreign_event_role_wrong_period_and_noninteger_rejected(
        self,
    ):
        d = example()
        d["period_credit_plays"].append(d["period_credit_plays"][0])
        self.assertRaisesRegex(ValueError, "Duplicate credited", pr.cells, d, 2025)
        d = example()
        d["sequence_personnel"].append(d["sequence_personnel"][0])
        self.assertRaisesRegex(ValueError, "Duplicate or unbound", pr.cells, d, 2025)
        d = example()
        d["sequence_personnel"][0][3] = "WR"
        self.assertRaisesRegex(ValueError, "Conflicting", pr.cells, d, 2025)
        d = example()
        del d["period_team_games"][0]["periods"]["Q4"]
        self.assertRaises(ValueError, pr.cells, d, 2025)
        self.assertRaises(
            ValueError,
            contributions,
            [["g", 1, 1, 1, [["DAL", "p", {"pass_att": 1.5}]]]],
        )

    def test_corrupted_known_role_or_official_period_rejected(self):
        d = example()
        d["period_team_games"][0]["periods"]["H2"]["pass_yd"] = 99
        self.assertRaisesRegex(ValueError, "credited play sum", pr.cells, d, 2025)
        d = example()
        r = next(
            r
            for r in d["period_position_games"]
            if r["team"] == "DAL" and r["category"] == "rush_yd"
        )
        r["actual"] += 2
        self.assertRaisesRegex(ValueError, "Historical role totals", pr.cells, d, 2025)

    def test_source_archive_order_and_merged_seasons_with_reference(self):
        with TemporaryDirectory() as staging:
            p = Path(staging)
            dirs = []
            for y in [2025, 2026]:
                d = example(y)
                dest = p / str(y)
                idx = pr.build(
                    d,
                    dest,
                    season=y,
                    evidence=dict(
                        revision=f"source-{y}",
                        as_of=f"{y}-12-01T20:00:00Z",
                        source_url="https://github.com/nflverse/nflverse-data",
                    ),
                )
                self.assertEqual(sum(x["rows"] for x in idx["datasets"]), 4672)
                dirs.append(dest)
            output = p / "merged"
            first = pr.merge(dirs, output)
            second = pr.merge([dirs[1]], output)
            self.assertEqual(first, second)
            check, _ = ref.check(example(), output, 2025)
            self.assertEqual(check["games"], 1)
            a = first["datasets"][0]["partitions"][0]
            sub = dirs[1] / a["path"]
            sub.write_bytes(b"[]\n")
            previous = (output / "index.json").read_bytes()
            with self.assertRaisesRegex(ValueError, "manifest"):
                pr.merge([dirs[1]], output)
            self.assertEqual(previous, (output / "index.json").read_bytes())

    def test_reference_uses_full_game_qualification_independently(self):
        d = example()
        row = next(
            r
            for r in d["position_games"]
            if r["category"] == "pass_att" and r["team"] == "DAL"
        )
        row["group_total"] = None
        cells, _, missing, _ = ref.reconstruct(d, 2025)
        one = next(
            r
            for r in cells
            if r["club"] == "DAL"
            and r["side"] == "offense"
            and r["target"] == "period_qb_pass_yards"
            and r["period"] == "Q1"
        )
        self.assertIsNone(one["n"])
        self.assertEqual(one["y"], 12)
        self.assertEqual(len(missing), 1)

    def test_individual_zero_trick_roles_label_and_tied_ranks(self):
        d = example()
        values, _ = individuals.calculate(d, 2025, "revision")
        q = {
            r["gsis_id"]: r
            for r in values["period_qb_player_yards"]
            if r["week"] == 0 and r["period"] == "H1"
        }
        self.assertEqual(q["p1"]["total_yards"], 12)
        self.assertEqual(q["p1"]["total_yards_rank"], 1)
        self.assertEqual(q["a"]["verified_zeros"], 1)
        self.assertIsNone(q["a"]["efficiency"])
        self.assertNotIn("p3", q)
        d["period_player_games"][0]["periods"]["Q1"]["pass_yd"] = 999
        self.assertRaisesRegex(
            ValueError,
            "exact credited play",
            individuals.calculate,
            d,
            2025,
            "revision",
        )

    def test_individual_traded_player_has_one_season_total_and_actual_week_club(self):
        d = example()
        other = deepcopy(d)
        g = "2025_02_NYG_DAL"
        for r in other["period_team_games"]:
            r["event"] = g
            r["week"] = 2
            r["team"], r["opponent"] = r["opponent"], r["team"]
        for row in other["period_credit_plays"]:
            row[0] = g
            for entry in row[4]:
                entry[0] = "NYG" if entry[0] == "DAL" else "DAL"
        for p in other["period_player_games"]:
            p["event"] = g
            p["team"] = "NYG" if p["team"] == "DAL" else "DAL"
        for key in ("period_credit_plays", "period_player_games", "period_team_games"):
            d[key].extend(other[key])
        vals, _ = individuals.calculate(d, 2025, "rev")
        rows = [
            r
            for r in vals["period_qb_player_yards"]
            if r["gsis_id"] == "p1" and r["period"] == "FULL"
        ]
        self.assertEqual(
            [(r["week"], r["total_yards"], r["team"]) for r in rows],
            [(0, 24, "NYG"), (1, 12, "DAL"), (2, 12, "NYG")],
        )
        self.assertEqual(rows[0]["teams"], "DAL, NYG")

    def test_reviewed_roles_are_event_and_credit_bound_with_contested_positions_retained(
        self,
    ):
        from hashlib import sha256
        from unittest.mock import patch
        from lab import rs_period_ranks_roles as roles

        d = example(2026)
        ev = "2026_01_DAL_NYG"
        d["period_player_games"] = [
            r for r in d["period_player_games"] if r["gsis_id"] != "p2"
        ]
        for r in d["period_position_games"]:
            if (r["team"], r["position"]) == ("DAL", "RB"):
                r["actual"] = None
                r["exposure"] = None
        template = dict(
            event=ev,
            team="DAL",
            credits_sha256=sha256(
                roles.packed(contributions(d["period_credit_plays"])[ev, "DAL"])
            ).hexdigest(),
            roles={"p2": "RB", "p3": None},
            new_group_totals=[["RB", "rush_att", 1], ["RB", "rush_yd", -5]],
        )
        with TemporaryDirectory() as staging:
            path = Path(staging) / "verified.json"
            path.write_text(
                json.dumps(
                    {"sides": [template], "known_player_labels": {"p2": "Known RB"}}
                )
            )
            with patch.object(roles, "LOCK", path):
                fixed = roles.correct_roles(d, season=2026)
                profiles = {r["gsis_id"]: r for r in fixed["period_player_games"]}
                self.assertEqual(profiles["p2"]["player"], "Known RB")
                self.assertEqual(profiles["p2"]["periods"]["H1"]["rush_yd"], -5)
                self.assertNotIn("p3", profiles)
                self.assertEqual(
                    next(r for r in fixed["sequence_personnel"] if r[2] == "p3")[3],
                    "Unknown",
                )
                self.assertIs(roles.correct_roles(fixed, season=2026), fixed)
                changed = deepcopy(d)
                changed["period_credit_plays"][1][4][0][2]["rush_yd"] = -4
                stale = roles.correct_roles(changed, season=2026)
                self.assertEqual(
                    stale["period_rank_role_counts"][
                        "side_credit_revisions_awaiting_requalification"
                    ],
                    1,
                )
                self.assertIsNone(
                    next(
                        r
                        for r in stale["period_position_games"]
                        if (r["team"], r["position"], r["period"])
                        == ("DAL", "RB", "H1")
                    )["actual"]
                )
