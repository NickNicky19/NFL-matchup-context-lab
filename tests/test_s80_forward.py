import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lab import (
    s80_forward as f,
    s80_forward_grade as grade,
    s80_forward_review as review,
)
from lab.selection_policy import digest, encoded
from lab.sources import git_blob


def row(i, *, athlete=None, full=12, raw=12, p=(3, 4)):
    return dict(
        offer_id=str(i),
        athlete=str(i) if athlete is None else athlete,
        game="game",
        category="rec",
        index=[i, 0],
        line=10.5,
        scale=1.2,
        lean=0.1,
        raw=raw,
        full=full,
        half=full,
        probabilities={f.s79_residual.PRIMARY: p},
    )


def scenario(rows, states, finals=("game",)):
    cases = [
        dict(
            offer_id=r["offer_id"],
            game="game",
            gsis=r["athlete"],
            kickoff="2026-12-13T18:00Z",
            line=r["line"],
        )
        for r in rows
    ]
    frozen = dict(
        season=2026,
        week=14,
        model=f.MODEL,
        registration_sha256=f.REG,
        registration_commit=f.REG_COMMIT,
        issued_at="2026-12-10T19:00Z",
        source={"s79_issue_sha256": "a" * 64},
        cases=cases,
        native=rows,
        trials=f.selections(rows),
        original=[],
    )
    issue = f.public_issue(frozen)
    labels = [
        dict(offer_id=r["offer_id"], state=s, actual=v)
        for r, (s, v) in zip(rows, states, strict=True)
    ]
    parent = dict(
        forecast_issue_sha256="a" * 64,
        grade_labels_sha256=digest(labels),
        case_identity_sha256=issue["case_identity_sha256"],
        observed_at="2026-12-14T00:00Z",
        qualified_final_games=list(finals),
        source_revision="b" * 64,
        source_assets={},
    )
    return frozen, issue, parent, labels


def score(scenario):
    return grade.scored(*scenario, at="2026-12-14T01:00Z")


class TestForward80(unittest.TestCase):
    def test_shared_side_masks_dir_conflicts_and_exact_rational(self):
        big = 2**70
        rows = [
            row(0, raw=5, p=[big + 1, 2 * big]),
            row(1, raw=20, p=[big + 2, 2 * big]),
            row(2, raw=None, p=None),
            row(3, full=8, raw=13, p=[1, 2]),
        ]
        t = f.selections(rows)
        self.assertEqual(
            t["ranking/raw/over/all"]["challenger"], [["1", "over"], ["0", "over"]]
        )
        self.assertEqual(t["ranking/raw/over/all"]["challenger_disagreements"], 1)
        self.assertEqual(t["complete/raw/under/all"]["challenger"], [["0", "under"]])
        self.assertEqual(t["complete/raw/under/all"]["website"], [["3", "under"]])
        self.assertEqual(
            t["complete/residual/over/all"]["challenger"],
            [["1", "over"], ["0", "over"]],
        )
        self.assertEqual(t["complete/residual/under/all"]["challenger"], [])
        self.assertEqual(t["complete/raw/over/all"]["available"], 3)
        with self.assertRaises(ValueError):
            f.selections(rows[::-1])
        with self.assertRaises(ValueError):
            f.selections(rows + [rows[0]])
        with self.assertRaises(ValueError):
            f.selections([row(1, p=[3, 2])])

    def test_same_player_rounding_differs_from_exact_point_sort(self):
        rows = [
            row(0, athlete="one", full=12.001, raw=12.001),
            row(1, athlete="one", full=12.002, raw=12.002),
        ]
        data = f.selections(rows)
        self.assertEqual(len(data["complete/raw/mixed/all"]["challenger"]), 1)
        self.assertEqual(data["ranking/raw/over/all"]["challenger"], [["1", "over"]])
        self.assertEqual(data["complete/raw/over/all"]["website"], [["1", "over"]])

    def test_canonical_serialization_preserves_primary_and_membership_hashes(self):
        packet, issue, _, _ = scenario(
            [row(0), row(1, raw=None, p=None)], [("under", 2), ("dnp", None)]
        )
        self.assertEqual(f.public_issue(json.loads(encoded(packet))), issue)
        self.assertEqual(len(issue["primary"]), 4)
        self.assertNotIn("cases", issue)
        self.assertNotIn("trials", issue)
        empty = f.selections([])
        for t in empty.values():
            self.assertEqual(
                (t["available"], t["website"], t["challenger"]), (0, [], [])
            )

    def test_grade_bounds_for_zero_dnp_unknown_and_missing_slots(self):
        rows = [
            row(0, full=7, raw=7, p=[1, 3]),
            row(1, full=7, raw=12, p=[1, 3]),
            row(2, full=7, raw=7, p=[1, 3]),
        ]
        sc = scenario(rows, [("under", 0), ("unresolved", None), ("dnp", None)])
        out = score(sc)
        r = next(
            x for x in out["primary"] if (x["pair"], x["side"]) == ("raw", "under")
        )
        self.assertEqual(
            [
                r["website"][k]
                for k in (
                    "win",
                    "dnp",
                    "loss",
                    "unfilled",
                    "unresolved",
                    "final_qualifiable",
                )
            ],
            [1, 1, 0, 3, 1, 2],
        )
        self.assertEqual(
            [r["unknown_challenger_exclusive"], r["unknown_website_exclusive"]], [0, 1]
        )
        group = review.report([out])
        self.assertEqual(
            next(
                x
                for x in group["primary"]
                if (x["pair"], x["side"]) == ("raw", "under")
            )["bounds"],
            [-1 / 6, 0],
        )
        self.assertFalse(group["qualifies_for_first_look"])
        with self.assertRaises(ValueError):
            review.report([out, out])
        for attack in ("order", "terminal", "time", "source", "value"):
            packet, issue, parent, labels = copy.deepcopy(sc)
            if attack == "order":
                labels.reverse()
            if attack == "terminal":
                parent["qualified_final_games"] = []
            if attack == "time":
                packet["cases"][0]["kickoff"] = "2027-01-01T00:00Z"
            if attack == "source":
                parent["forecast_issue_sha256"] = "c" * 64
            if attack == "value":
                labels[0]["actual"] = 18
                parent["grade_labels_sha256"] = digest(labels)
            with self.subTest(attack=attack), self.assertRaises(ValueError):
                score((packet, issue, parent, labels))

    def test_dual_service_witness_binds_registration_dates_and_membership(self):
        _, issue, _, _ = scenario([row(0)], [("under", 2)])
        c = "1" * 40
        path = "releases/section80/forward/2026/w14/issue.json"
        w = dict(
            schema="s80-github-pregame-witness/1",
            commit=c,
            path=path,
            blob=git_blob(encoded(issue)),
            public_sha256=digest(issue),
            raw_url=f"https://raw.githubusercontent.com/NickNicky19/NFL-matchup-context-lab/{c}/{path}",
            contents_url=f"{grade.github.API}/contents/{path}?ref={c}",
            raw_date="Thu, 10 Dec 2026 20:00:00 GMT",
            contents_date="Thu, 10 Dec 2026 20:00:01 GMT",
            observed_at="2026-12-10T20:00:02Z",
        )
        for k in (
            "issued_at",
            "private_packet_sha256",
            "ordered_membership_sha256",
            "case_identity_sha256",
        ):
            w[k] = issue[k]
        grade.check_witness(issue, w)
        for k, val in (
            ("public_sha256", "a"),
            ("observed_at", issue["cohort_first_kickoff"]),
            ("contents_date", "Sun, 13 Dec 2026 18:00:00 GMT"),
            ("path", "other"),
            ("raw_url", "wrong"),
        ):
            with self.subTest(k=k), self.assertRaises(ValueError):
                grade.check_witness(issue, {**w, k: val})

    def test_full_gate_bootstrap_game_and_week_and_unfilled_denominator(self):
        grades = []
        for n in range(8):
            counts = dict(
                requested=6,
                filled=6,
                win=6,
                loss=0,
                dnp=0,
                push=0,
                unresolved=0,
                unfilled=0,
                final_qualifiable=6,
                fully_graded=1,
                all_hit=1,
            )
            p = [
                dict(
                    pair=m,
                    side=s,
                    challenger=counts,
                    website={**counts, "win": 0, "loss": 6, "all_hit": 0},
                    game_wins_difference={f"game-{n}-{i}": 1 for i in range(6)},
                    unknown_challenger_exclusive=0,
                    unknown_website_exclusive=0,
                )
                for m in f.PRIMARY
                for s in f.SIDES
            ]
            grades.append(
                dict(season=2027, week=n + 1, primary=p, fully_observed_week=True)
            )
        self.assertFalse(review.report(grades[:7])["qualifies_for_first_look"])
        good = review.report(grades)
        self.assertTrue(
            all(
                x["gate_passed"] and x["intervals"]["game"]["4"] == [1, 1]
                for x in good["primary"]
            )
        )
        self.assertFalse(
            review.report(grades, missing=["pending"])["qualifies_for_first_look"]
        )
        grades[0]["primary"][0]["website"]["final_qualifiable"] = 0
        self.assertFalse(review.report(grades)["qualifies_for_first_look"])

    def test_published_first_look_prevents_second_inference_after_private_cache_loss(
        self,
    ):
        with TemporaryDirectory() as root, TemporaryDirectory() as owner:
            root = Path(root)
            reports = root / "reports/section80"
            reports.mkdir(parents=True)
            first = dict(
                registration_sha256=f.REG, qualifies_for_first_look=True, primary=[]
            )
            dest = (
                root / "releases/section80/forward/family" / (digest(first) + ".json")
            )
            f.immutable_write(dest, encoded(first))
            with (
                patch.object(f, "ROOT", root),
                patch.object(f, "REPORT", reports),
                patch.object(
                    review, "report", side_effect=AssertionError("second look")
                ),
            ):
                value = review.update(Path(owner))
                self.assertEqual(value["first_look_sha256"], digest(first))
                f.immutable_write(dest.parent / "bad.json", encoded(first))
                with self.assertRaises(ValueError):
                    review.update(Path(owner))

    def test_unavailable_board_no_issue_and_earlier_week_refused(self):
        with (
            TemporaryDirectory() as root,
            patch.object(
                f.previous.weekly,
                "preflight",
                return_value={"qualified": False, "observed_week": 13},
            ),
        ):
            self.assertEqual(
                f.stage(Path(root), 2026, 14)["state"],
                "Awaiting matching producer board",
            )
            self.assertFalse(list(Path(root).rglob("issued.json.gz")))
            with self.assertRaises(ValueError):
                f.stage(Path(root), 2026, 13)
