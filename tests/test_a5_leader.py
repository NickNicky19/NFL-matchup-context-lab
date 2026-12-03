import copy
import json
from pathlib import Path
import tempfile
import unittest

from lab import a5_leader as leader
from lab.a5_leader_mixed import v9
from lab.a5_leader_policies import selectors

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "site/data/audit5_leader"


def records(name, **criteria):
    rows = [
        r
        for path in (PACK / name).glob("*.json")
        for r in json.loads(path.read_bytes())
    ]
    return [r for r in rows if all(r.get(k) == v for k, v in criteria.items())]


class Leaderboard(unittest.TestCase):
    def test_full_rebuild_and_sha_locks(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            summary = leader.build(ROOT, base / "pack", base / "report")
            self.assertEqual(
                summary,
                json.loads((ROOT / "reports/audit5/leaderboard.json").read_bytes()),
            )
            self.assertEqual(
                {p.relative_to(PACK): p.read_bytes() for p in PACK.rglob("*.json")},
                {
                    p.relative_to(base / "pack"): p.read_bytes()
                    for p in (base / "pack").rglob("*.json")
                },
            )
            damaged = base / "sample"
            damaged.write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "Changed leaderboard source"):
                leader.loaded(damaged, "0" * 64)

    def test_panel_keys_do_not_pool_controls_sides_editions_or_origins(self):
        base = dict(
            model="a",
            value=0.4,
            direction="higher",
            category="rec",
            view="final",
            origin="C",
            mask="own",
            side="under",
            capacity=6,
            objective="wins",
        )
        rows = [
            base,
            dict(base, model="b", value=0.3),
            dict(base, model="c", value=0.3 + 1e-14),
        ]
        for key, value in [
            ("view", "original"),
            ("origin", "B"),
            ("category", "pass_td"),
            ("side", "over"),
            ("capacity", 12),
            ("mask", "fixed"),
            ("objective", "proper score"),
        ]:
            rows.append(dict(base, **{key: value}))
        self.assertEqual(leader.assign_ranks(rows), 8)
        self.assertEqual([r["rank"] for r in rows], [1, 2, 2] + [None] * 7)
        with self.assertRaisesRegex(ValueError, "Duplicate method"):
            leader.assign_ranks([dict(base), dict(base)])

    def test_probability_classes_direct_availability_and_log_zero(self):
        result = records(
            "leader_distributions",
            category="all",
            view="final",
            origin="Session C frozen H1 retrospective replay",
            objective="Binary Over Brier",
        )
        direct = next(r for r in result if r["model"] == "direct")
        neutral = next(
            r for r in result if r["mask"] == direct["mask"] and r["model"] == "neutral"
        )
        self.assertEqual(
            (direct["scored"], neutral["scored"], neutral["value"]), (564, 564, 0.25)
        )
        full = next(r for r in result if r["model"] == "1_cal")
        self.assertEqual(full["scored"], 2242)
        self.assertNotEqual(full["panel_id"], direct["panel_id"])
        inf = records(
            "leader_distributions",
            season=2026,
            category="halves_100",
            objective="Three-class natural-log loss",
            model="player_recent8",
        )[0]
        self.assertEqual(
            (inf["value"], inf["value_state"], inf["rank"]),
            (None, "Positive infinity", 2),
        )
        self.assertGreater(inf["zero_mass_cases"], 0)

    def test_rank_selection_and_ticket_are_different_objectives(self):
        args = dict(
            view="final",
            model="website",
            side="under",
            mask="Same Website eligibility and side",
        )
        top = records("leader_selections", capacity=12, **args)[0]
        first = records("leader_tickets", capacity=6, **args)[0]
        self.assertEqual(
            (top["wins"], top["losses"], top["dnp"], top["scheduled_slots"]),
            (37, 9, 2, 48),
        )
        self.assertEqual(
            (first["tickets_won"], first["tickets_lost"], first["weeks"]), (1, 3, 4)
        )
        self.assertNotEqual(top["panel_id"], first["panel_id"])
        self.assertFalse(records("leader_selections", model="alpha_1"))
        self.assertFalse(records("leader_tickets", side="mixed"))

    def test_v9_mixed_and_receiving_scopes_and_source_witnesses(self):
        scope = dict(capacity=6, side="mixed", book="pinnacle")
        case = records(
            "leader_selections",
            source="c_pooled",
            category="all",
            model="P3_DIRECT",
            **scope,
        )[0]
        self.assertEqual(
            (case["wins"], case["losses"], case["weeks"], case["scored"]),
            (10, 2, 2, 12),
        )
        self.assertEqual(len(case["membership_sha256"]), 64)
        rc = records(
            "leader_selections",
            source="c_lookback",
            position="WR_TE",
            model="CHOSEN_LAW",
            **scope,
        )[0]
        self.assertEqual((rc["wins"], rc["losses"], rc["unknown"]), (5, 7, 0))
        self.assertNotEqual(case["panel_id"], rc["panel_id"])
        b = records(
            "leader_selections",
            source="b_scores",
            capacity=6,
            side="mixed",
            category="pass_yd",
            model="original",
        )[0]
        self.assertEqual((b["wins"], b["losses"], b["weeks"]), (4, 2, 1))
        self.assertNotEqual(case["panel_id"], b["panel_id"])

    def test_coverage_and_unsupported_states(self):
        high = records(
            "leader_confidence",
            origin="Audit 5 fixed historical H1 replay",
            view="final",
            category="all",
            model="1_cal",
            side="chosen",
            minimum_probability=0.9,
        )[0]
        self.assertEqual(
            (high["wins"], high["scored"], high["eligible"], high["rank"]),
            (7, 21, 2303, None),
        )
        self.assertAlmostEqual(high["coverage"], 21 / 2303)
        self.assertLess(high["ci_low"], high["value"])
        self.assertGreater(high["ci_high"], high["value"])
        ungraded = records(
            "leader_qualifications", objective="Verified exact venue settlements"
        )[0]
        self.assertEqual(
            (
                ungraded["eligible"],
                ungraded["scored"],
                ungraded["value"],
                ungraded["rank"],
            ),
            (2303, 0, None, None),
        )

    def test_duplicate_frozen_aggregates_and_membership_tamper_rejected(self):
        r = dict(view="final", week=None, side="under", capacity=6, model="website")
        with self.assertRaisesRegex(ValueError, "Repeated source selection key"):
            list(selectors({"selection_grades": [r, copy.copy(r)]}))
        week = dict(
            book="example",
            method="registered",
            scope="GLOBAL",
            category="ALL",
            side_variant="MIXED",
            K=6,
            diagnostic_id="d",
            week=2,
            selected_count=1,
            states={"WIN": 1},
        )
        memb = dict(diagnostic_id="d", rank=2, player_id="x", statistical_status="WIN")
        with self.assertRaisesRegex(ValueError, "ordered membership"):
            list(
                v9(
                    dict(
                        c_protocol=dict(K=[6], weeks=[2, 3]),
                        c_members=[memb],
                        c_weekly=[week],
                        c_pooled=[],
                    )
                )
            )
