"""Advance weekly private research on the owner machine, using the existing canonical publication writer."""

import argparse
import json
from pathlib import Path
from urllib.error import HTTPError

from . import s77_grade, s77_owner_refresh as github
from . import (
    s78_forward_grade,
    s78_forward_grid,
    s78_forward_grid_grade,
    s78_forward_witness,
    s78_linked_grades,
)
from . import s79_forward as forward, s79_forward_grade as grader
from .evaluate import instant
from .selection_policy import digest, encoded
from .sources import immutable_write


def published(path, head):
    rel = path.relative_to(forward.ROOT).as_posix()
    try:
        raw, _ = github.get_file(rel, head, github.fetch)
    except HTTPError as err:
        if err.code == 404:
            return False
        raise
    if raw != path.read_bytes():
        raise ValueError(
            "Public GitHub bytes differ from the retained weekly commitment"
        )
    return True


def original_grades(evidence):
    """Use the same final label ledger for all four overlapping S78 issues."""
    old = evidence / "section77/forward"
    root = evidence / "section78/forward"
    pub = forward.ROOT / "reports/section78"
    cache = old / "grading-assets"
    a = github.local_run(old / "grade-capsule.b64", old / "owner-live", cache=cache)
    primary = s78_forward_grade.run(
        root / "issued.json.gz",
        pub / "forward-issue.json",
        pub / "forward-witness.json",
        root / "ledger",
        cache,
    )
    linked = {}
    for model, out in (
        ("transport", root / "transport-grades"),
        ("carryover", root.parent / "carryover/witness-bound-grades"),
    ):
        linked[model] = s78_linked_grades.run(
            root, model, root / "ledger", out, current_parent=True
        )
    grid = s78_forward_grid_grade.run(
        root / "issued.json.gz",
        pub / "forward-issue.json",
        pub / "forward-witness.json",
        root / "grid",
        pub / "forward-grid-issue.json",
        pub / "forward-grid-witness.json",
        root / "ledger",
        root / "grid/grades",
        live=False,
    )
    if (
        not a["canonical_source_revision"]
        == primary["source_revision"]
        == grid["source_revision"]
        == linked["transport"]["source_revision"]
        == linked["carryover"]["source_revision"]
    ):
        raise ValueError(
            "Canonical source advanced during the check; retry the owner tick"
        )
    # The prefinal checkpoint is already published. Later source revisions add distinct
    # public aggregate statistical grade receipts, never private grading inputs.
    if a["source_final_games_in_original_scope"]:
        first = old / "owner-live/grades" / (a["grade_sha256"] + ".json")
        packets = {
            "s77": json.loads(first.read_bytes()),
            "s78-mixture": primary,
            "s78-transport": linked["transport"],
            "s78-carryover": linked["carryover"],
            "s78-grid": grid,
        }
        release = forward.public_dir(2026, 13) / "existing-issues"
        heads = {}
        for name, record in packets.items():
            value = {
                k: v
                for k, v in record.items()
                if k not in ("known_case_commitments", "source_assets")
            }
            value["private_grade_sha256"] = digest(record)
            key = digest(value)
            immutable_write(release / name / (key + ".json"), encoded(value))
            heads[name] = key
        github.write_pointer(
            release / "current.json",
            {
                "source_revision": primary["source_revision"],
                "eligible_unique_offers": primary["eligible"],
                "issues": heads,
            },
        )
    return dict(
        s77=a["graded_known"],
        primary=primary["known"],
        grid=grid["known"],
        transport=linked["transport"]["known"],
        carryover=linked["carryover"]["known"],
        source_revision=primary["source_revision"],
    )


def tick(evidence, season, week):
    # One owner writer and one canonical public Git writer; secrets never enter a public artifact.
    evidence = forward.parent.private(evidence)
    p = forward.public_dir(season, week, 78)
    here = forward.public_dir(season, week)
    old = evidence / "section78/forward/weekly" / str(season) / f"w{week:02d}"
    with s77_grade.locked_folder(evidence / "section79/forward/owner-tick"):
        if not (p / "issue.json").exists():
            return forward.stage(season, week, evidence)
        head = grader.main_head()
        if not published(p / "issue.json", head):
            return {"state": "Parent issue awaits canonical publication"}
        new_witness = p / "witness.json"
        if not new_witness.exists():
            s78_forward_witness.observe(head, p / "issue.json", new_witness)
        if not published(new_witness, head):
            return {"state": "Parent witness awaits canonical publication"}
        info = json.loads((p / "issue.json").read_bytes())
        remaining = instant(forward.parent.now()) < instant(
            info["cohort_first_kickoff"]
        )
        # Preserve each prespecified issue's separate actual clock. A missed exploratory
        # witness cannot prevent grading an independently qualified primary issue.
        operations = {}
        if (here / "issue.json").exists() or remaining:
            operations["confirmation"] = forward.stage(season, week, evidence)
        if remaining and not (p / "grid-issue.json").exists():
            grid = old / "grid"
            s78_forward_grid.register_check(grid)
            forward.s77_observe.capture(
                grid, "espn-scoreboard", info["schedule_receipt"]["url"]
            )
            prepared = json.loads((grid / "prepared.json").read_bytes())
            packet = s78_forward_grid.issue(
                old / prepared["source_path"],
                old / "issued.json.gz",
                p / "issue.json",
                new_witness,
                grid,
                p / "grid-issue.json",
            )
            operations["grid"] = {
                "designs": packet["designs"],
                "issue_sha256": digest(packet),
            }
        for issue, witness, section in [
            (here / "issue.json", here / "witness.json", 79),
            (p / "grid-issue.json", p / "grid-witness.json", 78),
        ]:
            if (
                remaining
                and issue.exists()
                and not witness.exists()
                and published(issue, head)
            ):
                if section == 79:
                    grader.witness_now(season, week)
                else:
                    s78_forward_witness.observe(head, issue, witness)
        if (here / "witness.json").exists() and published(here / "witness.json", head):
            grade = grader.grade(season, week, evidence)
            operations["s79_grade"] = {
                "known": grade["known"],
                "eligible": grade["eligible"],
                "source_revision": grade["source_revision"],
            }
        main = s78_forward_grade.run(
            old / "issued.json.gz",
            p / "issue.json",
            new_witness,
            old / "ledger",
            evidence / "section77/forward/grading-assets",
        )
        operations["s78_grade"] = {
            "known": main["known"],
            "eligible": main["eligible"],
            "source_revision": main["source_revision"],
        }
        if (p / "grid-witness.json").exists() and published(
            p / "grid-witness.json", head
        ):
            g = s78_forward_grid_grade.run(
                old / "issued.json.gz",
                p / "issue.json",
                new_witness,
                old / "grid",
                p / "grid-issue.json",
                p / "grid-witness.json",
                old / "ledger",
                old / "grid/grades",
                live=False,
            )
            operations["s78_grid_grade"] = {
                "known": g["known"],
                "designs": g["designs"],
                "panels": g["panels"],
            }
        operations["state"] = "Owner-local source, issues and eligible grades checked"
        return operations


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("evidence", type=Path)
    p.add_argument("--season", type=int, default=2026)
    p.add_argument("--week", type=int, default=14)
    p.add_argument("--original-w13", action="store_true")
    a = p.parse_args()
    print(
        json.dumps(
            original_grades(a.evidence)
            if a.original_w13
            else tick(a.evidence, a.season, a.week),
            sort_keys=True,
        )
    )
