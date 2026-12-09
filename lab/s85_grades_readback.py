"""Replay frozen Sleeper grades and audit recipient Sunday and native grade editions."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from . import s83_future_grade, s85_grades as g
from .selection_policy import digest, encoded


def portable(bundle, destination):
    issue, pub, w = s83_future_grade.witnessed(
        bundle / "issue.json.gz",
        g.REPORT / "section83/future-issue.json",
        g.REPORT / "section83/future-issue-readback.json",
    )
    previous = None
    for name in ("grade-sleeper", "grade-reconciled"):
        edition = g.read(bundle / (name + ".json.gz"))
        if previous:
            g.require(edition["prior"] == previous, "Missing grade predecessor")
        projected = g.report_grade(issue, pub, w, edition)
        (destination / (name + ".json")).write_bytes(encoded(projected))
        previous = projected["grade_sha256"]
    return issue, edition


def site(report):
    rows = []
    for row in report["ordinary_by_category_side"]:
        rows.append(
            dict(
                row,
                mode="ordinary",
                stage="ordinary",
                edition="Full week with final role reconciliation",
                study="Section 83 Sleeper",
                games=row["unique_games"],
                athletes=row["unique_athletes"],
                wins_per_requested=None,
                period="FULL",
                week=13,
            )
        )
    for row in report["first_six"]:
        rows.append(
            dict(
                row,
                category="all",
                method=row["method"],
                stage=row["mode"] + " first six",
                edition="Full week with final role reconciliation",
                study="Section 83 Sleeper",
                eligible=row["common"],
                supported=row["common"],
                games=row["unique_games"],
                athletes=row["unique_athletes"],
                wins_per_requested=row["confirmed_wins_per_requested"],
                period="FULL",
                week=13,
            )
        )
    return rows


def independent_sunday(issue, grade, recipient, private_dest):
    old = g.read(recipient / "grades/s83_first6_private.json")
    by = {r["offer_id"]: r for r in issue["cases"]}
    comparison = []
    for r in old["case_audit"]:
        c = by[r["offer_id"]]
        g.require(
            all(
                c[k] == r[k]
                for k in ("game", "gsis", "kickoff", "team", "line", "category")
            ),
            "Wrong recipient offer or player",
        )
        st, y = grade["units"][r["offer_id"]]
        status = r["status"]
        if status == "numerical":
            g.require(
                r["actual"] == y and st == r["relation"],
                "Recipient numerical grade disagrees",
            )
            why = "Same numerical statistical credit"
        elif status == "pending_monday":
            g.require(
                r["game"] == "2026_13_DAL_SEA" and st in g.NUMERIC,
                "Monday case remains pending",
            )
            why = "Monday completed"
        elif status == "unresolved_offensive_participation":
            g.require(
                c["gsis"] == "00-0036980" and st == "under" and y == 0,
                "Unexpected recipient unresolved outcome",
            )
            why = "Positive offensive snaps, reconciled zero receptions"
        elif status == "dnp_inactive":
            g.require(
                st == "statistical DNP" and y is None, "Inactive differs from official"
            )
            why = "Explicit inactive confirmed"
        else:
            raise ValueError("Unrecognized recipient state")
        comparison.append(
            dict(
                offer_id=r["offer_id"],
                reason=why,
                recipient_state=status,
                owner_state=st,
                owner_actual=y,
            )
        )
    lists = []
    for i, order in enumerate(old["lists_with_positions"]):
        original = issue["lists"][i]
        g.require(
            [p["offer_id"] for p in order["positions"]] == original["first6"],
            "Recipient changed original first-six",
        )
        counts = Counter()
        for p in order["positions"]:
            result = grade["units"][p["offer_id"]][0]
            counts[
                "win"
                if result == original["side"]
                else "loss"
                if result in ("over", "under")
                else result
            ] += 1
        lists.append(
            dict(
                index=i,
                method=original["method"],
                side=original["side"],
                mode=original["mode"],
                comparator=original["comparator"],
                Sunday_wins=order["wins"],
                Sunday_losses=order["losses"],
                Monday_then=order["monday_pending"],
                full_week=dict(counts),
            )
        )
    g.save(private_dest / "sunday-reconciliation.json", comparison)
    return dict(
        unique_offers=len(comparison),
        possible=len(by),
        positions=sum(len(o["first6"]) for o in issue["lists"]),
        classifications=dict(Counter(r["reason"] for r in comparison)),
        lists=lists,
    )


def native(root):
    boards = []
    src = root / "releases/2026/w13"
    for directory in sorted((root / "releases/grades/2026/w13").iterdir()):
        grades = []
        for f in directory.glob("*.json"):
            b = f.read_bytes()
            g.require(f.stem == sha256(b).hexdigest(), "Changed point-grade receipt")
            d = json.loads(b)
            g.require(directory.name == d["forecast_revision"], "Foreign point issue")
            grades.append(
                (max(r["outcome_first_observed_at"] for r in d["rows"]), f.stem, d)
            )
        at, revision, last = max(grades)
        issue = g.read(src / directory.name / "origin.json")
        first_s = Counter(r[-1] for r in issue["points"])
        boards.append(
            dict(
                forecast=directory.name,
                issued=issue["issued_at"],
                first_capture=issue["first_captured_at"],
                origin_sha256=sha256(
                    (src / directory.name / "origin.json").read_bytes()
                ).hexdigest(),
                issued_points=len(issue["points"]),
                forecast_status=dict(first_s),
                observation=at,
                grade_sha256=revision,
                known=sum(r["known"] for r in last["rows"]),
                categories=last["rows"],
                native_grade_editions=len(grades),
            )
        )
    rows = {}
    for name, path in (
        ("statistical_threshold", "releases/statistical-thresholds/2026/w13/grades"),
        ("support_aware", "releases/support-aware/2026/w13/grades"),
    ):
        files = list((root / path).glob("*.json"))
        for f in files:
            value = g.read(f)
            g.require(
                (
                    digest(value["inputs"])
                    if name == "statistical_threshold"
                    else sha256(f.read_bytes()).hexdigest()
                )
                == f.stem,
                "Wrong published score identity",
            )
            if name == "statistical_threshold":
                panel = dict(
                    inputs=value["inputs"],
                    masks=value["masks"],
                    category_panels=value["rows"],
                    known=len(value["known_case_hashes"]),
                    eligible=sum(value["masks"].values()),
                )
            else:
                panel = {
                    k: value[k]
                    for k in (
                        "model",
                        "known",
                        "known_fallback",
                        "frozen_cases",
                        "issued_at",
                        "prospective",
                        "late",
                        "outcome_states",
                        "by_category_and_base",
                    )
                }
            rows.setdefault(name, []).append(
                dict(
                    edition=f.stem,
                    grade_sha256=sha256(f.read_bytes()).hexdigest(),
                    **panel,
                )
            )
    return dict(points=sorted(boards, key=lambda r: r["issued"]), **rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("bundle", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    portable(a.bundle, a.out)
    (a.out / "grade-site.json").write_bytes(
        encoded(site(g.read(a.out / "grade-reconciled.json")))
    )
