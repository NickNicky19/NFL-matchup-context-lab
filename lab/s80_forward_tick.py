"""Run Section 80 at the existing owner-local source and canonical publication boundary."""

import argparse
import json
from pathlib import Path

from . import (
    s77_grade as ledger,
    s77_owner_refresh as github,
    s79_forward_review as w13,
)
from . import (
    s79_forward_tick as original,
    s80_forward as f,
    s80_forward_grade as grades,
    s80_forward_review as review,
)
from .selection_policy import encoded, digest
from .sources import git_blob, immutable_write


def tick(evidence, season, week):
    out = f.shared.private(evidence) / "section80/forward"
    with ledger.locked_folder(out / "owner-tick"):
        pre = f.previous.weekly.preflight(season, week)
        immutable_write(out / "checks" / (digest(pre) + ".json"), encoded(pre))
        path = f.public(season, week)
        if not (path / "issue.json").exists() and not pre["qualified"]:
            state = {"state": "Awaiting matching producer board"}
        else:
            if not (path / "issue.json").exists():
                # Resume the existing owner workflow; never create a second production source or trigger.
                original.tick(evidence, season, week)
            state = f.stage(evidence, season, week)
            if (path / "issue.json").exists():
                head = grades.original.main_head()
                if not (path / "witness.json").exists() and f.instant(
                    f.shared.now()
                ) >= f.instant(f.read(path / "issue.json")["cohort_first_kickoff"]):
                    state["state"] = (
                        "Pregame witness missed; excluded from confirmation"
                    )
                elif original.published(path / "issue.json", head):
                    w = grades.witness(season, week)
                    state["witness_sha256"] = digest(w)
                    if original.published(path / "witness.json", head):
                        grade = grades.grade(evidence, season, week)
                        state.update(
                            state="Witnessed and graded against authenticated final revision",
                            grade_sha256=digest(grade),
                            source_revision=grade["source_revision"],
                            known=grade["known"],
                        )
                    else:
                        state["state"] = (
                            "Witness observed; canonical publication pending"
                        )
        # Recheck earlier witnessed slates on rollover without issuing a later version or changing memberships.
        earlier_grades = []
        earlier = f.ROOT / "releases/section80/forward"
        for w in sorted(earlier.glob("*/w*/witness.json")):
            old_season, old_week = int(w.parent.parent.name), int(w.parent.name[1:])
            if (old_season, old_week) < (season, week):
                earlier_grade = grades.grade(evidence, old_season, old_week)
                earlier_grades.append(
                    dict(
                        season=old_season,
                        week=old_week,
                        grade_sha256=digest(earlier_grade),
                    )
                )
        aggregate = review.update(evidence)
        state.setdefault("source", pre)
        status = dict(
            schema="s80-forward-status/1",
            season=season,
            target_week=week,
            earlier_grades=earlier_grades,
            checked_at=f.shared.now(),
            **state,
            witnessed_weeks=aggregate["witnessed_weeks"],
            prospective_selected_slots=sum(
                r["challenger"].get("filled", 0) for r in aggregate["primary"]
            ),
            admission=aggregate["admission"],
            registration_commit=f.REG_COMMIT,
            registration_sha256=f.REG,
            hosted_grading="Existing owner-local private grader; no hosted private execution receipt.",
            unavailable_slates="Live missing-board checks are preflight observations. A missed pregame witness is irreversible.",
        )
        github.write_pointer(f.REPORT / "forward-current.json", status)
        immutable_write(out / "checks" / (digest(status) + ".json"), encoded(status))
        return status


def replay(evidence):
    evidence = f.shared.private(evidence) / "section80/forward"
    r = ledger.pinned(evidence / "registration-readback.json", f.REG_WITNESS_SHA)
    raw = (f.REPORT / "registration.json").read_bytes()
    if (
        ledger.hashed(raw) != f.REG
        or r["sha256"] != f.REG
        or r["commit"] != f.REG_COMMIT
        or r["raw"]["response_sha256"] != f.REG
        or r["contents"]["document_sha256"] != f.REG
        or r["git_blob"] != git_blob(raw)
        or r != f.read(f.REPORT / "forward-registration-readback.json")
    ):
        raise ValueError("Immutable public registration failed cold replay")
    original_report = f.read(evidence / "original-w13.json")
    if original_report["prospective_preflight"] != f.read(
        evidence / "board-preflight.json"
    ):
        raise ValueError("Original W14 preflight readback changed")
    proof = w13.verify_portable(evidence / "w13-replay", evidence / "original-w13.json")
    return dict(
        registration_sha256=f.REG,
        registration_commit=f.REG_COMMIT,
        preflight=original_report["prospective_preflight"],
        w13=proof,
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("tick", "replay"))
    ap.add_argument("evidence", type=Path)
    ap.add_argument("--season", type=int, default=2026)
    ap.add_argument("--week", type=int, default=14)
    a = ap.parse_args()
    print(
        json.dumps(
            replay(a.evidence)
            if a.action == "replay"
            else tick(a.evidence, a.season, a.week),
            sort_keys=True,
        )
    )
