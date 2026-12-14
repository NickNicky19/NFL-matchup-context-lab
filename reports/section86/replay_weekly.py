"""Recompute the first Week 14 play grades from retained private inputs, with network disabled.

Run from the Lab root at this checkpoint with PYTHONPATH=. and the pinned RDS reader.
The argument is a private source directory outside the repository. See weekly.md.
"""

import argparse
import json
from pathlib import Path
import sys


def offline(event, args):
    if event.startswith("socket."):
        raise RuntimeError("Network disabled for weekly replay")


sys.addaudithook(offline)

from lab import origin_audit, outcome_feed, play_grade_extended, play_grade_integrity as integrity
from lab import tactical_inputs as src, weekly_issuance_evidence as ev
from lab import weekly_issuance_labels as labels, weekly_issuance_results as results
from lab.weekly_play_finals import project


ROOT = Path(__file__).resolve().parents[2]
RECEIPT = "6503401ce53e0741b4a4fdd659546c40fb4e0648c361c9741d7e4e47cad030d7"
OUTCOMES = "4746007d651dd804ce757f7dd14957ccd866d36af01e9e553051d5397b03e048"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def replay(cache):
    require(not cache.is_relative_to(ROOT), "Use a private cache outside the checkout")
    location = ROOT / "releases"
    raw = (location / "weekly-play-grades/2026/w14" / (RECEIPT + ".json")).read_bytes()
    rec = json.loads(raw)
    require(ev.digest(raw) == RECEIPT and raw == ev.encode(rec), "Original grade receipt changed")
    source, observed, rev = rec["source"], rec["observed_at"], rec["revision"]
    rel = ev.folder(2026, 14)
    issue = ev.local_issue(ROOT, rel)
    artifact = (cache / "weekly-artifact.json").read_bytes()

    def lookup(path):
        require(path == "/actions/artifacts/16290208374", "Unexpected witness")
        return json.loads(artifact)

    proof = ev.remote_grade_gate(ROOT, rel, issue, observed, fetch=lookup)
    require(proof == "VERIFIED_PREGAME", "Original weekly witness did not verify")
    first = outcome_feed.history(location / "outcomes/2026/w14")[0]
    require(first["state"] == "FILE_ABSENT", "Wrong native prefix")
    supplemental = (location / "weekly-play-finals/2026/w14" / (OUTCOMES + ".json")).read_bytes()
    require(ev.digest(supplemental) == OUTCOMES, "Wrong event receipt")
    later = project(
        ROOT, cache, 2026, 14, json.loads(supplemental)["file_revision"],
        ev.digest(ev.encode(first)), observed,
    )
    require(ev.encode(later.receipt) == supplemental, "Event projection changed")
    batches = [outcome_feed.Week(first, {}, {}), later]
    require(source["outcome_receipts"] == [ev.digest(ev.encode(first)), OUTCOMES], "Final prefix changed")
    assets = {}
    for name, ref in source["assets"].items():
        path = cache / ref["sha256"] / name
        src.check(path.read_bytes(), ref)
        assets[name] = (ref, path)
    packet, chart, allocation = (issue[k] for k in ("team_player", "chart", "allocation"))
    missing = labels.available_targets(packet, allocation)
    extra = []

    def observe(games, players, teams, refs):
        extra.extend(labels.observe(missing, games, players))

    rows, refs = play_grade_extended.collect(
        ROOT, packet, batches, cache, acquired=assets, amended=chart, allocated=allocation,
        on_qualified=observe,
    )
    require(refs == source["assets"], "Source mismatch")
    complete = []
    for row in sorted(rows, key=integrity.identity):
        grade = "reconciled_chart" if row["category"] in integrity.CHART_FLAGS else "reconciled_plays"
        complete.append(dict(
            row, season=2026, week=14, stat_revision=rev, grade_source=grade,
            status="Authenticated final statistic", graded=1,
        ))
    integrity.validate_rows(
        complete, source, rev, observed, integrity.targets(packet, chart, allocation),
        batches, issue["hashes"], season=2026, week=14,
    )
    labels.validate(extra, missing, source, batches, 2026, 14)
    regenerated = integrity.record(source, complete, observed, None)
    regenerated["abstention_outcomes"] = extra
    require(ev.encode(regenerated) == raw, "Grade receipt failed byte comparison")
    observations = {integrity.identity(r): (r["actual"], rev) for r in extra}
    cases = results.emit_cases(issue, complete, 2026, 14, observations)
    scores = origin_audit.encode(results.evaluate(cases, {rev: observed}))
    expected = (ROOT / "reports/section86/weekly-grade-evaluation.json").read_bytes()
    require(scores == expected, "Target-by-period scores changed")
    return dict(
        scope="Producer offline replay of the first Week 14 weekly statistical receipt and score table",
        observed_at=ev.utc(), network="Python socket operations denied", registration_hashes=ev.PINNED_REGISTRATIONS,
        archive_metadata_sha256=ev.digest(artifact), manifest_sha256=ev.digest(ev.encode(issue["meta"])),
        event_receipt_sha256=OUTCOMES, exact_grade_sha256=RECEIPT, target_scores_sha256=ev.digest(scores),
        official_assets_sha256={k: ref["sha256"] for k, ref in refs.items()},
        grade_rows=len(complete), observed_abstention_targets=len(extra),
        forecast_targets_graded=sum(r["_supported"] and r["actual"] is not None for r in cases),
        score_cells=len(json.loads(scores)), byte_differences=0,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    sys.stdout.buffer.write(ev.encode(replay(parser.parse_args().cache.resolve())))
