"""Reopen original grades and stage their existing, unchanged statistical scorers."""

import argparse
import json
import shutil
from hashlib import sha256
from pathlib import Path

from . import rs_extremes_public_grade, rs_period_eval_grade, rs_refresh
from . import (
    s77_grade,
    s77_owner_refresh,
    s78_forward_grade,
    s78_forward_grid_grade,
    s78_linked_grades,
)
from . import s82_editorial_grade, s82_shadow_grade, s85_grades as base
from .selection_policy import digest
from .sources import immutable_write

REPORT = base.REPORT
ROOT = base.ROOT


def copy_folder(src, dest):
    if not dest.exists():
        shutil.copytree(src, dest)


def collect(owner, src_dir, dest, public):
    src, at, assets, data = base.observed(src_dir)
    schedule = base.schedule_for(assets)
    output = {}
    for folder in (
        "section77/forward",
        "section78/forward",
        "section78/carryover",
        "section82/capture",
        "section82/editorial-shadow",
    ):
        copy_folder(owner / folder, dest / folder)
    p77 = dest / "section77/forward"
    g77 = s77_grade.hosted(
        ROOT,
        data,
        assets,
        source_revision=src["revision"],
        observed_at=at,
        capsule_b64=(p77 / "grade-capsule.b64").read_text(),
        output=p77 / "owner-live/grades",
    )
    output["s77"] = public_head(g77)
    p78 = dest / "section78/forward"
    origin = REPORT / "section78"
    pub = origin / "forward-issue.json"
    witness = origin / "forward-witness.json"
    s78_forward_grade.authenticate_documents(pub, witness)
    packet, issue, _ = s78_forward_grade.verified_issue(
        p78 / "issued.json.gz", pub, witness
    )
    labels, finals, withheld = s77_grade.outcome_units(
        data, schedule, packet["cases"], at
    )
    candidate, labels = s78_forward_grade.score(
        packet, issue, labels, finals, withheld, src, at
    )
    ledger = p78 / "ledger"
    base.compressed(
        ledger / "labels" / (candidate["labels_sha256"] + ".json.gz"), labels
    )
    parent = s77_grade.persist(
        ledger / "grades",
        candidate,
        issue_sha=digest(issue),
        input_sha=issue["private_packet_sha256"],
    )
    output["s78"] = public_head(parent)
    pointer = dict(revision=src["revision"], receipt_sha256=digest(src))
    # This is an owner-local observed source. Do not invent a GitHub request or publication receipt.
    sub = ledger / "intakes" / src["revision"]
    base.save(sub / "source.json", src)
    base.save(sub / "pointer.json", pointer)
    s77_owner_refresh.write_pointer(ledger / "last-source.json", pointer)
    for method, folder in (
        ("transport", p78 / "transport-grades"),
        ("carryover", dest / "section78/carryover/witness-bound-grades"),
    ):
        grade = s78_linked_grades.run(p78, method, ledger, folder, current_parent=True)
        output["s78-" + method] = public_head(grade)
    grid = s78_forward_grid_grade.run(
        p78 / "issued.json.gz",
        pub,
        witness,
        p78 / "grid",
        origin / "forward-grid-issue.json",
        origin / "forward-grid-witness.json",
        ledger,
        p78 / "grid/grades",
        live=False,
    )
    output["s78-grid"] = public_head(grid)
    cached = {(src["revision"], at): (assets, data)}
    p = dest / "section82/capture"
    pkt, seal, w = s82_shadow_grade.frozen(p / "publisher-issue.json")
    units, final, inactive = s82_shadow_grade.labels(
        pkt["cases"], src, at, src_dir / "asset-cache", src_dir / "inactive", cached
    )
    directory = p / "shadow-grades/editions"
    _, parent, _ = s77_grade.reopen(
        directory,
        issue_sha=s82_shadow_grade.COMMITMENT,
        input_sha=seal["private_issue_sha256"],
    )
    candidate = s82_shadow_grade.assemble(
        pkt, seal, src, at, units, final, inactive, parent
    )
    result = s77_grade.persist(
        directory,
        candidate,
        issue_sha=s82_shadow_grade.COMMITMENT,
        input_sha=seal["private_issue_sha256"],
    )
    output["s82-publisher"] = s82_shadow_grade.public_grade(result)
    p = dest / "section82/editorial-shadow"
    pkt, seal, w = s82_editorial_grade.frozen(p)
    units, final, inactive = s82_editorial_grade.graded_units(
        pkt["predictions"],
        src,
        at,
        src_dir / "asset-cache",
        src_dir / "inactive",
        cached,
    )
    directory = p / "grades/editions"
    _, parent, _ = s77_grade.reopen(
        directory,
        issue_sha=s82_editorial_grade.COMMITMENT,
        input_sha=seal["private_issue_sha256"],
    )
    candidate = s82_editorial_grade.assemble(
        pkt,
        s82_editorial_grade.COMMITMENT,
        seal["private_issue_sha256"],
        src,
        at,
        units,
        final,
        inactive,
        parent,
    )
    result = s77_grade.persist(
        directory,
        candidate,
        issue_sha=s82_editorial_grade.COMMITMENT,
        input_sha=seal["private_issue_sha256"],
    )
    output["s82-editorial"] = s82_editorial_grade.public(result)
    # Re-open the published final views and original statistical issue; stage their successors.
    rel = Path("reports/ranking-supplement")
    public.mkdir(exist_ok=True, parents=True)
    for file in ("extremes-w13-issue.json", "extremes-w13-public.ndjson.gz"):
        immutable_write(public / rel / file, (ROOT / rel / file).read_bytes())
    frozen = {
        r["event"]: r
        for r in base.read(ROOT / rel / "period-eval-w13-issue.json")["games"]
    }
    allowed, held = rs_refresh.gradeable_events(schedule, frozen, data["events"], at)
    data = dict(data, events=allowed)
    for name, folder, grader, idkey in (
        ("sequence", rs_extremes_public_grade.OUT, rs_extremes_public_grade, "sha256"),
        (
            "period",
            Path("releases/period-prediction-grades/2026-w13"),
            rs_period_eval_grade,
            "revision",
        ),
    ):
        copy_folder(ROOT / folder, public / folder)
        prior = base.read(ROOT / folder / "current.json")[idkey]
        grader.persist(public, data, source_revision=src["revision"], observed_at=at)
        view = base.read(public / folder / "current.json")
        tip = view[idkey]
        body = (public / folder / (tip + ".json")).read_bytes()
        base.require(sha256(body).hexdigest() == tip, "Broken staged aggregate grade")
        record = json.loads(body)
        output[name] = dict(
            grade_sha256=tip,
            prior_grade_sha256=prior,
            held=held,
            eligible=view.get("eligible", record.get("eligible")),
            known=view.get("known", record.get("known")),
            source_revision=record["source_revision"],
            final_games=len(allowed),
            summary=view.get("score_panels", view.get("summary")),
            outcome_states=record.get(
                "outcome_states", record.get("current_source_states")
            ),
            original_issue_sha256=view.get(
                "original_issue_sha256", record.get("original_forecast_sha256")
            ),
        )
    return dict(
        schema="s85-earlier-original-score-readback/1",
        observation=at,
        source_revision=src["revision"],
        source_sha256=digest(src),
        provenance="Owner-local eight-asset final read; original GitHub source clock is tracked independently",
        sections=output,
    )


def public_head(grade):
    return {
        k: grade[k]
        for k in (
            "eligible",
            "known",
            "observed_at",
            "source_revision",
            "forecast_issue_sha256",
            "previous_grade_sha256",
            "grade_input_sha256",
            "outcome_states",
            "qualified_final_games",
            "parent_grade_sha256",
            "designs",
        )
        if k in grade
    } | dict(grade_sha256=digest(grade))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("owner", "sources", "staging", "public_staging", "output"):
        p.add_argument(key, type=Path)
    a = p.parse_args()
    base.require(
        not a.staging.resolve().is_relative_to(ROOT)
        and not a.public_staging.resolve().is_relative_to(ROOT),
        "Private staged execution required",
    )
    base.save(a.output, collect(a.owner, a.sources, a.staging, a.public_staging))
