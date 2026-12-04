"""Freeze or replay the entire Week 13 period and team-first-five shadow issue."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import gzip
from hashlib import sha256
import json
from pathlib import Path

from .expanded_controls_issue import schedule
from .rs_period_eval_inputs import (
    ROOT,
    ISSUE_REG_COMMIT,
    ISSUE_REG_SHA,
    METHOD_COMMIT,
    REG_SHA,
    first_five,
    canonical,
    digest,
    load_inputs,
    write_gzip,
)
from .rs_period_eval_model import TARGETS, week_forecasts


def key(row):
    return row["event"], row["team"], row["player"] or "", row["target"], row["period"]


def prior_comparison(prior_cases, forecasts):
    expected = {}
    for row in prior_cases:
        group = {"QB": "qb_pass", "RB": "rb_rush"}.get(row["role"])
        if (
            not group
            or row["target"] != TARGETS[group][1]
            or row["period"] not in ("Q1", "Q2", "Q3", "Q4", "H1", "H2", "REG")
        ):
            continue
        k = row["event"], row["team"], row["player"], group, row["period"]
        if k in expected:
            raise ValueError("Repeated original player issue")
        expected[k] = row["forecasts"].get("player_quarters", {}).get("point")
    rows = {key(row): row for row in forecasts if row["player"]}
    if rows.keys() != expected.keys():
        raise ValueError("Target identities differ from prior frozen roster")
    matched = 0
    for k, previous in expected.items():
        new = rows[k]["forecasts"].get("own8", {}).get("point")
        if new is not None and (previous is None or abs(previous - new) > 1e-9):
            raise ValueError("Earlier control point differs")
        matched += new is not None
    return dict(
        original_player_case_keys=len(expected),
        new_player_case_keys=len(rows),
        exactly_matched_keys=True,
        available_own8_points_matching_prior=matched,
        unavailable_shared_arm_frame=len(rows) - matched,
    )


def issue_outputs(expanded, private, receipt, create):
    reg = ROOT / "reports/ranking-supplement/period-eval-w13-registration.json"
    if digest(reg) != ISSUE_REG_SHA:
        raise ValueError("Changed prospective registration")
    frozen = json.loads(reg.read_bytes())["frozen_predecessor"]
    pred = ROOT / "reports/audit4/expanded-w13-issue.json"
    prev = expanded / "w13-case-forecasts.ndjson.gz"
    if (
        digest(prev) != frozen["owner_body_sha256"]
        or digest(pred) != frozen["reports/audit4/expanded-w13-issue.json"]
    ):
        raise ValueError("Changed Week 13 original precursor")
    if create and (private.exists() or receipt.exists()):
        raise FileExistsError("A frozen issue already exists")
    if private.resolve().is_relative_to(ROOT):
        raise ValueError(
            "Owner-only forecast body belongs outside the public source tree"
        )
    players, teams, _ = load_inputs(expanded)
    players = [r for r in players if r["season"] == 2026]
    teams = [r for r in teams if r["season"] == 2026]
    if any(r["week"] >= 13 for r in players + teams):
        raise ValueError("Future evidence in prospective period issue")
    new_credits = json.loads(
        (expanded / "inputs/period_credit_plays.json").read_bytes()
    )
    seqs = first_five(teams, new_credits)
    games = schedule(expanded / "inputs")
    sides = {
        t: (e, next(s for s in r["teams"] if s != t))
        for e, r in games.items()
        for t in r["teams"]
    }
    rows = sorted(week_forecasts(2026, 13, sides, players, teams, seqs), key=key)
    with gzip.open(prev, "rt") as stream:
        previous = prior_comparison((json.loads(a) for a in stream), rows)
    identities = [key(r) for r in rows]
    if len(set(identities)) != len(identities) or any("actual" in r for r in rows):
        raise ValueError("Duplicated or outcome-bearing prospective case")
    by_group = Counter()
    available = Counter()
    for r in rows:
        by_group[r["target"]] += 1
        if "own8" in r["forecasts"]:
            available[r["target"]] += 1
    if len(available) != len(TARGETS):
        raise ValueError("Missing prospective research target")
    packed = b"".join(canonical(r) for r in rows)
    if create:
        private.parent.mkdir(parents=True, exist_ok=True)
        if datetime.now(timezone.utc) >= min(
            datetime.fromisoformat(g["kickoff"].replace("Z", "+00:00"))
            for g in games.values()
        ):
            raise ValueError("First kickoff has passed")
        write_gzip(private, rows, "xb")
        issued = datetime.now(timezone.utc).isoformat()
    else:
        issued = json.loads(receipt.read_bytes())["first_local_persistence_utc"]
        with gzip.open(private) as stream:
            if stream.read() != packed:
                raise ValueError("Original prospective body differs")
    first = min(
        datetime.fromisoformat(g["kickoff"].replace("Z", "+00:00"))
        for g in games.values()
    )
    if datetime.fromisoformat(issued) >= first:
        raise ValueError("Late issue")
    data = dict(
        registration="period-opportunity-defense-prospective-w13-v1",
        registration_commit=ISSUE_REG_COMMIT,
        registration_sha256=ISSUE_REG_SHA,
        method_registration_commit=METHOD_COMMIT,
        method_registration_sha256=REG_SHA,
        first_local_persistence_utc=issued,
        earliest_kickoff_utc=first.isoformat(),
        feature_contract="Retained earlier 2026 W1–12 official statistical credits. All five registered target families and all fixed arms; no Week 13 outcomes.",
        cutoff_type="actual separately persisted pregame research origin",
        games=[games[g] for g in sorted(games)],
        targets=len(rows),
        by_target=dict(by_group),
        available_nonconstant_by_target=dict(available),
        unavailable_nonconstant=sum(by_group.values()) - sum(available.values()),
        case_id_sha256=sha256(b"".join(canonical(k) for k in identities)).hexdigest(),
        canonical_rows_sha256=sha256(packed).hexdigest(),
        owner_gzip_sha256=digest(private),
        prior_issue_binding=frozen,
        previous_player_controls=previous,
        unit="conditional statistical outcome on qualified offensive appearance for players; official team side for teams; no venue settlement",
    )
    if create:
        receipt.parent.mkdir(parents=True, exist_ok=True)
        with receipt.open("xb") as dest:
            dest.write(canonical(data))
    elif canonical(data) != receipt.read_bytes():
        raise ValueError("Frozen prospective receipt differs")
    return data


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--expanded", type=Path, required=True)
    a.add_argument("--private", type=Path, required=True)
    a.add_argument("--receipt", type=Path, required=True)
    a.add_argument("--create", action="store_true")
    p = a.parse_args()
    data = issue_outputs(p.expanded, p.private, p.receipt, p.create)
    print(
        data["targets"],
        data["first_local_persistence_utc"],
        data["canonical_rows_sha256"],
    )


if __name__ == "__main__":
    main()
