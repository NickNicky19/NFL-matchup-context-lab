"""Statistical reconciliation of original issues under the separately identified full-week source."""

import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from . import (
    a5_expanded,
    a5_expanded_issue,
    expanded_controls_grade,
    expanded_controls_issue,
)
from . import opportunity_allocation, play_distribution, play_grade, play_grade_extended
from . import rs_source, s77_grade, s78_forward_grade, s82_shadow_grade, s85_grades as g
from .evaluate import instant
from .selection_policy import digest


def dnp_monday(r, records, folder):
    # Original SEA weekly RB matches the official Not Active section by team, role, jersey and name.
    if (r["game"], r["gsis"], r["role"], r["team"]) != (
        "2026_13_DAL_SEA",
        "00-0041512",
        "RB",
        "SEA",
    ):
        return False
    (reg,) = [
        q
        for q in records
        if q["gsis_id"] == r["gsis"]
        and (q["week"], q["season"], q["team"], q["game_type"])
        == ("13", "2026", "SEA", "REG")
    ]
    g.require(
        (reg["jersey_number"], reg["full_name"], reg["position"])
        == ("8", "Jadarian Price", "RB"),
        "Conflicting frozen SEA RB identity",
    )
    proof = g.read(folder / r["game"] / "receipt.json")
    path = folder / r["game"] / "gamebook.pdf"
    g.require(
        proof["event"] == r["game"]
        and proof["espn"] == r["event"]
        and proof["pdf"]["sha256"] == sha256(path.read_bytes()).hexdigest(),
        "Unbound official Monday gamebook",
    )
    text = subprocess.check_output(["pdftotext", "-layout", str(path), "-"]).decode()
    header = text.split("Not Active", 2)
    g.require(
        len(header) == 3
        and re.search(
            r"\bRB\s+8 J\.Price,",
            header[2].split("Field Goals")[0].splitlines()[1][68:],
        ),
        "Explicit Seattle inactive missing",
    )
    return True


def earlier(owner, source, stage, data, at, src, assets):
    s77 = owner / "section77/forward"
    rows, packet = s77_grade.unpack((s77 / "grade-capsule.b64").read_text())
    roster = g.records(assets, rs_source.src.ROLE)
    sked = g.schedule_for(assets)
    raw, finals, held = s77_grade.outcome_units(data, sked, rows, at)
    for i, (c, (state, value)) in enumerate(zip(rows, raw, strict=True)):
        if state == "unresolved" and c["game"] in finals:
            side = dict(
                team=c["team"],
                opponent=c["opponent"],
                home=c["team"] == sked[c["game"]]["home_team"],
            )
            if s82_shadow_grade.inactive_evidence(
                source / "inactive",
                roster,
                dict(game=side, player=c["gsis"]),
                at,
                role=c["role"],
            ) or dnp_monday(c, roster, source / "gamebooks"):
                raw[i] = ("dnp", None)
    pub = g.REPORT / "section78"
    p78 = owner / "section78/forward"
    g77 = s77_grade.score(
        rows,
        packet,
        raw,
        finals,
        held,
        revision=src["revision"],
        clock=at,
        sources=src["assets"],
    )
    original78, issue, _ = s78_forward_grade.verified_issue(
        p78 / "issued.json.gz", pub / "forward-issue.json", pub / "forward-witness.json"
    )
    g.require(
        [r["offer_id"] for r in rows] == [c["offer_id"] for c in original78["cases"]],
        "Earlier origins differ",
    )
    g78, labels = s78_forward_grade.score(original78, issue, raw, finals, held, src, at)
    g.compressed(stage / "reviewed-earlier-labels.json.gz", labels)
    return dict(
        eligible=len(rows),
        overlap_issues=5,
        qualified_final_games=len(finals),
        states=dict(Counter(s for s, _ in raw)),
        trace_sha256=digest(labels),
        s77=dict(
            ordered_lists=g77["ordered_lists"],
            ordinary=g77["ordinary"],
            primary=g77["primary_paired"],
        ),
        s78=dict(lists=g78["lists"], ordinary=g78["ordinary"], primary=g78["primary"]),
        scope="Secondary full-week gamebook and role reconciliation; original grade heads remain separately identified.",
    )


def audit_five_issue(owner):
    public = g.read(g.ROOT / a5_expanded_issue.ISSUE)
    witness = g.read(g.ROOT / a5_expanded_issue.HOST)
    raw = gzip.decompress(
        (owner / "audit5/expanded/w13-case-forecasts.ndjson.gz").read_bytes()
    )
    g.require(
        sha256((g.ROOT / a5_expanded_issue.ISSUE).read_bytes()).hexdigest()
        == a5_expanded_issue.PUBLIC_SHA
        == witness["issue_sha256"]
        and sha256(raw).hexdigest()
        == witness["source_case_sha256"]
        == public["case_ndjson_sha256"]
        and witness["github_commit"] == a5_expanded_issue.FIRST_COMMIT
        and instant(public["issued_utc"])
        <= instant(witness["observed_utc"])
        < instant(public["first_kickoff"]),
        "Expanded secondary frozen results or witness changed",
    )
    return public, [json.loads(row) for row in raw.splitlines()]


def expanded(owner, data):
    file = owner / "audit4/expanded/w13-case-forecasts.ndjson.gz"
    public, rows = expanded_controls_grade.validated_issue(g.ROOT, file)
    events = {r["event"] for r in public["games"]}
    teams = [r for r in data["period_team_games"] if r["event"] in events]
    people = [r for r in data["period_player_games"] if r["event"] in events]
    labels = expanded_controls_grade.labels(rows, events, people, teams)
    first = expanded_controls_grade.summarize(rows, labels)
    proto, receivers = audit_five_issue(owner)
    a5rows = [
        r for r in rows if r["target"] == "halves_100" and r["period"] == "GAME"
    ] + receivers
    local = expanded_controls_grade.labels(a5rows, events, people, teams)
    cases = []
    for row in a5rows:
        key = expanded_controls_issue.canonical(a5_expanded.key(row)).decode().rstrip()
        labels5 = local[key]
        cases.append(
            dict(row, actual=labels5["actual"], outcome_state=labels5["state"])
        )
    return dict(
        official_finals=len(events),
        original_w13_issue_sha256=expanded_controls_grade.ORIGIN,
        secondary_original_w13_issue_sha256=a5_expanded_issue.PUBLIC_SHA,
        original=first,
        secondary=dict(
            eligible=len(a5rows),
            supported=39 + proto["supported"],
            known=sum(c["actual"] is not None for c in cases),
            qualification=dict(Counter(c["outcome_state"] for c in cases)),
            scores=a5_expanded.summarize(cases, infer=False),
        ),
        scope="Frozen statistical targets. No external quote, settlement or decision admission implied.",
    )


def playoff_grades(data):
    packet, w = play_grade.load_packet(g.ROOT)
    amendment = play_grade_extended.load_amendment(g.ROOT, w["sha256"])
    allocation = opportunity_allocation.load(g.ROOT)
    teams = [r for r in data["period_team_games"] if r["week"] == 13]
    people = [r for r in data["period_player_games"] if r["week"] == 13]
    groups = [r for r in data["period_position_games"] if r["week"] == 13]
    vectors = play_distribution.game_vectors(teams, groups, ordinary_chart=False)
    scores = play_grade_extended.exact_grades(packet, amendment, vectors, people)
    # The independent eight-asset intake contains no FTN charting; never use placeholders for these cases.
    from .chart_amendment import FLAGS

    scores = [r for r in scores if r["category"] not in FLAGS]
    scores += opportunity_allocation.grade(
        allocation,
        teams,
        [r for r in data["period_credit_plays"] if r[0] in {t["event"] for t in teams}],
    )
    by = defaultdict(list)
    for r in scores:
        by[r["model"], r["category"]].append(r)
    panels = []
    for (model, category), rr in sorted(by.items()):
        errors = [r["error"] for r in rr if isinstance(r.get("error"), (int, float))]
        panels.append(
            dict(
                model=model,
                category=category,
                scored=len(rr),
                numeric=len(errors),
                mae=sum(map(abs, errors)) / len(errors) if errors else None,
                rmse=(sum(e * e for e in errors) / len(errors)) ** 0.5
                if errors
                else None,
                bias=sum(errors) / len(errors) if errors else None,
            )
        )
    return dict(
        original_issue=w["sha256"],
        scored=len(scores),
        panels=panels,
        excluded_ftn_flags=sorted(FLAGS),
        original_team_cases=len(packet["team_forecasts"]),
        original_player_rows=len(packet["player_forecasts"]),
        outcomes_commitment=digest(scores),
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("owner", "sources", "stage", "output"):
        p.add_argument(k, type=Path)
    a = p.parse_args()
    src, at, assets, data = g.observed(a.sources)
    data, role = g.reviewed_rb_credits(data, assets, a.sources / "gamebooks")
    at = max(
        (
            at,
            role["read_at"],
            g.read(a.sources / "gamebooks/2026_13_DAL_SEA/receipt.json")["pdf"]["end"],
        ),
        key=instant,
    )
    supplement = earlier(a.owner, a.sources, a.stage, data, at, src, assets)
    # Profile amendment only adds fields for scoped RB credits; do not invent the other target-specific components.
    raw = g.read(a.sources / "prepared.json.gz")
    ex = expanded(a.owner, raw)
    pg = playoff_grades(raw)
    g.save(
        a.output,
        dict(
            source_revision=src["revision"],
            observed=at,
            earlier=supplement,
            expanded=ex,
            team_player_allocation=pg,
        ),
    )


if __name__ == "__main__":
    main()
