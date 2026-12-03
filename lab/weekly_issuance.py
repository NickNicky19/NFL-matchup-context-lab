"""Prepare, witness and grade registered weekly research inside the existing canonical writer."""

import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
import tempfile

from . import opportunity_allocation, tactical_inputs as src, sources
from . import weekly_issuance_evidence as ev
from .chart_amendment import FLAGS
from .evaluate import instant
from .external_store import records
from .period_stats import RATING_EXACT_V2, rating_exact_v2, build as build_periods
from .play_distribution import game_vectors, make_packet
from .play_grade_extended import acquire
from .play_grade_integrity import ASSETS, targets
from .tactical_credits import Ledger, num, team
from .tactical_ranks import position_games
from .environment_db import start_utc


def choose_board(root, cache):
    status = json.loads((root / "site/data/status.json").read_bytes())
    season, week = status["season"], status["week"]
    if status["state"] != "Current":
        raise ValueError("The verified producer intake is stale or degraded")
    run = os.getenv("GITHUB_RUN_ID")
    if run and status.get("lab_run_url") != f"https://github.com/{ev.REPO}/actions/runs/{run}":
        raise ValueError("Canonical producer check comes from a different workflow run")
    rev = sources.immutable_revision(status["source_revision"])
    rel = Path("releases") / str(season) / f"w{week:02}" / rev
    manifest = json.loads((root / rel / "sources.json").read_bytes())
    origin = json.loads((root / rel / "origin.json").read_bytes())
    if (
        manifest["source_repository"] != sources.REPO
        or manifest["revision"] != rev
        or origin["revision"] != rev
        or (origin["season"], origin["week"]) != (season, week)
    ):
        raise ValueError("Unbound canonical producer origin")
    (spec,) = [r for r in manifest["files"] if r["path"] == sources.BOARD_PATH]
    path = cache / rev / sources.BOARD_PATH
    if not path.is_file():
        sources.immutable_write(
            path, src.check(sources.read_url(f"{sources.RAW_ROOT}/{rev}/{sources.BOARD_PATH}"), spec)
        )
    raw = src.check(path.read_bytes(), spec)
    board = json.loads(raw)
    if (
        sources.git_blob(raw) != spec["git_blob"]
        or spec["git_blob"] != origin["board_blob"]
        or (board["season"], board["week"]) != (season, week)
    ):
        raise ValueError("Canonical board bytes or slate identity do not match")
    return board, dict(
        source_board=rev,
        board_sha256=spec["sha256"],
        board_blob=spec["git_blob"],
        producer_issued_utc=origin["issued_at"],
        producer_first_capture=origin["first_captured_at"],
        producer_checked_utc=status["checked_at"],
    )


def bindings(roster, season, week):
    matches = defaultdict(set)
    clubs = set()
    for r in roster:
        if (
            r["season"] == str(season)
            and int(r["week"]) == week
            and r["game_type"] == "REG"
            and r["gsis_id"]
        ):
            club = team(r["team"])
            clubs.add(club)
            if r["sleeper_id"]:
                matches[club, str(r["sleeper_id"])].add(r["gsis_id"])
    return {k: next(iter(v)) for k, v in matches.items() if len(v) == 1}, clubs


def history_features(assets, board, cache, cutoff):
    season, week = board["season"], board["week"]

    def read(_dir, name):
        with records(assets[name][1], src.LOCK[name]) as rows:
            yield from rows

    schedules = [
        r for r in read(None, src.SCHEDULE) if r["season"] == str(season) and r["game_type"] == "REG"
    ]
    upcoming = [r for r in schedules if int(r["week"]) == week]
    target = {r["espn"]: r for r in upcoming}
    board_games = {str(g["id"]) for g in board["games"]}
    if not target or "" in target or len(target) != len(upcoming) or set(target) != board_games:
        raise ValueError("Incomplete target season-week schedule or verified producer board")
    known, clubs = bindings(read(None, src.ROLE), season, week)
    if not {team(r[k]) for r in upcoming for k in ("home_team", "away_team")} <= clubs:
        raise ValueError("Target-week roster coverage is incomplete")
    eligible = {}
    for r in schedules:
        if int(r["week"]) >= week:
            continue
        if all(num(r[k]) is not None for k in ("home_score", "away_score")):
            kick = start_utc(r)
            if not kick or instant(kick) >= instant(cutoff):
                raise ValueError("Prior source claims a final before its kickoff")
            eligible[r["game_id"]] = r
    if not eligible or max(int(r["week"]) for r in eligible.values()) != week - 1:
        raise ValueError("No qualified prior-week official schedule finals yet")
    keys = defaultdict(set)
    quarters = defaultdict(set)
    end = set()
    for r in read(None, src.PLAY):
        g = r["game_id"]
        if g not in eligible:
            continue
        pid = int(r["play_id"])
        if pid in keys[g]:
            raise ValueError("Duplicate historical official play")
        keys[g].add(pid)
        quarters[g].add(int(r["qtr"]))
        if r.get("game_end") == "1" or r.get("desc", "").strip().upper() == "END GAME":
            end.add(g)
    if any(g not in end or not {1, 2, 3, 4} <= quarters[g] for g in eligible):
        raise ValueError("Final schedule has incomplete play coverage; waiting for the official revision")
    with tempfile.TemporaryDirectory(dir=cache) as td:
        path = Path(td)
        credit = "play_stats_2026.rds"
        os.link(assets[credit][1], path / credit)
        ledger = Ledger(
            path, path / credit, read=read, event_ids=set(eligible), credit_spec=assets[credit][0]
        )
        if (
            set(ledger.games) != set(eligible)
            or len(ledger.team_box) != 2 * len(eligible)
            or not all(ledger.valid.values())
        ):
            raise ValueError("Earlier official player and team credits are incomplete")
        if any(pid not in keys[g] for g, pid in ledger.full_credit_keys):
            raise ValueError("Official credit lacks its individual source play")
        group, _ = position_games(ledger)
        reference = build_periods(path, path, path, ledger=ledger, read=read, group_rows=group)
        if reference["exceptions"]:
            raise ValueError("Official period totals do not reconcile")
        result = {
            k: json.loads((path / (k + ".json")).read_bytes())
            for k in (
                "period_player_games",
                "period_position_games",
                "period_team_games",
                "period_credit_plays",
            )
        }
    refs = {k: dict(v[0], observed_at=cutoff) for k, v in assets.items()}
    return result, target, known, refs


def make_issue(
    root, board, origin, inputs, schedule, ids, refs, issued, allocation_time=None, *, test_fixture=False
):
    season, week = board["season"], board["week"]
    ev.folder(season, week)
    game_ids = [str(g["id"]) for g in board["games"]]
    if not game_ids or len(game_ids) != len(set(game_ids)) or set(game_ids) != set(schedule):
        raise ValueError("Verified board does not contain the complete unique scheduled slate")
    if instant(origin["producer_checked_utc"]) > instant(issued):
        raise ValueError("Research cutoff precedes source verification")
    teams = [r for r in inputs["period_team_games"] if r["week"] < week]
    positions = [r for r in inputs["period_position_games"] if r["week"] < week]
    vectors = game_vectors(teams, positions, ordinary_chart=True)
    prior_players = []
    for r in inputs["period_player_games"]:
        if r["week"] >= week:
            continue
        if r["position"] == "QB":
            full = r["periods"]["FULL"]
            values = [full.get(k) for k in ("pass_cmp", "pass_att", "pass_yd", "pass_td", "pass_int")]
            r = dict(
                r, passer_rating=rating_exact_v2(*values) if all(x is not None for x in values) else None
            )
        prior_players.append(r)
    t = make_packet(
        vectors,
        prior_players,
        board,
        schedule,
        issued,
        ids,
        board_revision=origin["source_board"],
        source_revisions=refs,
        retain_laws=True,
    )
    chart_rows = [r for r in t["team_forecasts"] if r["category"] in FLAGS]
    t["team_forecasts"] = [r for r in t["team_forecasts"] if r["category"] not in FLAGS]
    tsha = ev.digest(ev.encode(t))
    reg = ev.specs(root)
    actual_time = allocation_time or ev.utc()
    c = dict(
        version="play-distribution-ftn-ordinary-v2",
        season=season,
        week=week,
        issued_utc=issued,
        cutoff_utc=issued,
        parent_sha256=tsha,
        chart_sha256=refs[src.CHART]["sha256"],
        team_forecasts=chart_rows,
    )
    a = opportunity_allocation.allocation_document(
        t, inputs["period_team_games"], inputs["period_credit_plays"], actual_time, tsha, reg["allocation"]
    )
    issue = dict(team_player=t, chart=c, allocation=a)
    deadline = min((r["kickoff"] for r in t["team_forecasts"]), key=instant)
    prior = {r["week"] for r in vectors if r["week"] < week}
    if not prior or (not test_fixture and max(prior) != week - 1):
        raise ValueError("Immediately prior-week final observations are missing")
    issue["meta"] = dict(
        schema="weekly-play-research-v1",
        authority="TEST_ONLY" if test_fixture else "OPERATIONAL",
        latest_qualified_prior_week=max(prior),
        target_rules={"expected_passer_rating": RATING_EXACT_V2},
        origin_id=ev.digest(ev.encode((f"{season}-w{week:02}", origin["source_board"], issued))),
        season=season,
        week=week,
        issued_utc=issued,
        cutoff_utc=issued,
        expected_first_kickoff=deadline,
        registrations=reg,
        asset_revisions=refs,
        **origin,
        packet_sha256={ev.FILES[k]: ev.digest(ev.encode(v)) for k, v in issue.items()},
        supported_grade_components=len(targets(t, c, a)),
        team_sides=len(t["sampling_support"]),
        eligible_players=len(t["player_forecasts"]),
        supported_players=sum(bool(r["forecasts"]) for r in t["player_forecasts"]),
        prior_completed_games=len({v["event"] for v in vectors if v["week"] < week}),
    )
    return ev.validate_issue(
        root, ev.bodies(issue), expected_week=(season, week), allow_fixture=test_fixture
    )


def retain_unpublished(stage):
    if not stage.is_dir() or any(
        not f.is_file() or f.name not in (*ev.FILES.values(), "manifest.json") for f in stage.iterdir()
    ):
        raise ValueError("Research staging path contains unrelated files")
    inventory = {f.name: ev.digest(f.read_bytes()) for f in sorted(stage.iterdir())}
    previous = stage.parent / (stage.name + "-unissued-" + ev.digest(ev.encode(inventory)))
    if previous.exists():
        raise ValueError("Staging history conflict")
    stage.rename(previous)


def prepare(root, cache, stage, output=None):
    status = json.loads((root / "site/data/status.json").read_bytes())
    season, week = status["season"], status["week"]
    if (season, week) == (2026, 13):
        return "Authenticated producer still covers the previously frozen Week 13"
    if season != 2026 or not ev.FIRST_WEEK <= week <= 18:
        return "Current board is outside the registered 2026 regular-season scope"
    for earlier in range(ev.FIRST_WEEK, week):
        if not (root / ev.folder(season, earlier) / "witness.json").is_file():
            try:
                saved = ev.artifacts(season, earlier)
                if saved:
                    raw, w = ev.witness_archive(root, saved[0], season, earlier)
                    ev.persist(root, season, earlier, raw, w)
            except (OSError, ValueError) as error:
                # The next full slate has its own deadline. Preserve a separate,
                # visible unresolved recovery and continue the independent issue.
                detail = f"W{earlier} independent archive recovery pending: {error}"
                src.put(cache / f"weekly-recovery-{earlier}.json", dict(checked_at=ev.utc(), detail=detail))
                print(detail)
                if output:
                    with output.open("a") as stream:
                        stream.write("degraded=true\n")
    rel = ev.folder(season, week)
    references = ev.artifacts(season, week)
    if references:
        if (root / rel / "witness.json").exists():
            issue = ev.local_issue(root, rel)
            ev.admitted(root, rel, issue)
            proof = json.loads((root / rel / "witness.json").read_bytes())
            first = references[0]
            if (
                first["id"] != proof["artifact_id"]
                or first["digest"] != "sha256:" + proof["archive_sha256"]
                or first["updated_at"] != proof["artifact_updated_at"]
            ):
                raise ValueError("Earlier independent weekly issue conflicts with canonical history")
        else:
            raw, proof = ev.witness_archive(root, references[0], season, week)
            ev.persist(root, season, week, raw, proof)
        return "Recovered or verified the first independently persisted weekly issue"
    if (root / rel).exists():
        # Expired or deleted server artifacts cannot redefine an archived issue.
        issue = ev.local_issue(root, rel)
        ev.admitted(root, rel, issue)
        return "Retained previously authenticated issue; no new research issue"
    board, origin = choose_board(root, cache)
    if any(g["state"] != "pre" or instant(g["kickoff"]) <= instant(ev.utc()) for g in board["games"]):
        return "Passed full-slate deadline; no retrospective issue"
    if (stage / "manifest.json").exists():
        existing = ev.validate_issue(
            root,
            {f: (stage / f).read_bytes() for f in (*ev.FILES.values(), "manifest.json")},
            expected_week=(season, week),
        )
        if instant(ev.utc()) >= instant(existing["meta"]["expected_first_kickoff"]):
            return "Original staged issue missed its deadline"
        if existing["meta"]["source_board"] == origin["source_board"]:
            if output:
                with output.open("a") as stream:
                    stream.write(f"issue=true\nname={ev.name(season, week)}\n")
            return "Retrying exact original staged bytes"
        # A different producer revision arrived before independent persistence.
        # Preserve that earlier unissued stage before calculating the later issue.
        retain_unpublished(stage)
    elif stage.exists():
        retain_unpublished(stage)
    assets = {n: acquire(n, cache) for n in sorted(ASSETS)}
    collected = ev.utc()
    inputs, schedule, bound, refs = history_features(assets, board, cache, collected)
    issue = make_issue(root, board, origin, inputs, schedule, bound, refs, ev.utc())
    if instant(ev.utc()) >= instant(issue["meta"]["expected_first_kickoff"]):
        return "Deadline elapsed during calculation; no issue"
    stage.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=stage.parent) as scratch:
        ready = Path(scratch) / "ready"
        for file, data in ev.bodies(issue).items():
            sources.immutable_write(ready / file, data)
        ready.rename(stage)
    if output:
        with output.open("a") as stream:
            stream.write(f"issue=true\nname={ev.name(season, week)}\n")
    return "Staged a fresh weekly issue for independent pregame persistence"


def receive(root, artifact_id):
    ref = ev.fetch_json(f"/actions/artifacts/{int(artifact_id)}")
    import re

    match = re.fullmatch(r"weekly-play-issue-([0-9]{4})-w([0-9]{2})-v1", ref["name"])
    if not match:
        raise ValueError("Unrecognized weekly research artifact")
    season, week = map(int, match.groups())
    candidates = ev.artifacts(season, week)
    if not candidates or candidates[0]["id"] != ref["id"]:
        raise ValueError("A predecessor artifact must be recovered before issuing a newer packet")
    raw, proof = ev.witness_archive(root, ref, season, week)
    ev.persist(root, season, week, raw, proof)
    return proof["state"]


def run(root, cache):
    from .weekly_issuance_results import publish

    return publish(root, cache)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cache", required=True, type=Path)
    modes = cli.add_mutually_exclusive_group()
    modes.add_argument("--prepare", type=Path)
    modes.add_argument("--artifact-id", type=int)
    args = cli.parse_args()
    cache = src.private(args.cache)
    cache.mkdir(parents=True, exist_ok=True)
    if args.prepare:
        try:
            note = prepare(
                src.ROOT,
                cache,
                src.private(args.prepare),
                Path(os.environ["GITHUB_OUTPUT"]) if os.getenv("GITHUB_OUTPUT") else None,
            )
        except (OSError, ValueError) as error:
            src.put(
                cache / "weekly-intake.json",
                dict(checked_at=ev.utc(), status="Weekly intake degraded", detail=str(error)),
            )
            print("Weekly research issuance degraded:", error)
            if out := os.getenv("GITHUB_OUTPUT"):
                with open(out, "a") as stream:
                    stream.write("degraded=true\n")
            raise SystemExit(2)
        src.put(cache / "weekly-intake.json", dict(checked_at=ev.utc(), status="Checked", detail=note))
        print(note)
    elif args.artifact_id:
        print(receive(src.ROOT, args.artifact_id))
    else:
        print(run(src.ROOT, cache))
