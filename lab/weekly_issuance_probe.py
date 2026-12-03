"""Verify live board and official feature sources without creating a forecast or modifying the release."""

import argparse
import json
import os
from pathlib import Path

from . import outcome_feed, play_grade_extended, tactical_inputs as src
from . import weekly_issuance as weekly, weekly_issuance_evidence as ev
from .external_store import records


def seed(cache, file):
    if not file.is_file():
        return
    data = file.read_bytes()
    destination = cache / ev.digest(data) / file.name
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        try:
            os.link(file, destination)
        except OSError:
            src.sources.immutable_write(destination, data)


def run(root, retained, out, recorded=None):
    out = src.private(out)
    cache = out / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    if recorded:
        if retained is None:
            raise ValueError("Offline replay requires the sealed source bodies")
        record_bytes = recorded.read_bytes()
        original = json.loads(record_bytes)
        observed = original["checked_utc"]
        start = original["start_utc"]
        if set(original["assets"]) != weekly.ASSETS or not ev.instant(start) <= ev.instant(
            observed
        ) <= ev.instant(original["completed_utc"]):
            raise ValueError("Invalid source receipt scope or clocks")
        origin = original["origin"]
        raw = next(
            (
                p.read_bytes()
                for p in (
                    retained / "website" / src.sources.BOARD_PATH,
                    retained / "cache" / origin["source_board"] / src.sources.BOARD_PATH,
                )
                if p.is_file()
            ),
            None,
        )
        if (
            not raw
            or ev.digest(raw) != origin["board_sha256"]
            or src.sources.git_blob(raw) != origin["board_blob"]
        ):
            raise ValueError("Offline producer board differs from original capture")
        board = json.loads(raw)
        games = [dict(event=str(g["id"]), kickoff=g["kickoff"]) for g in board["games"]]
        ev.verify_producer(root, dict(origin, season=board["season"], week=board["week"]), games)
        manifest = (
            root
            / "releases"
            / str(board["season"])
            / f"w{board['week']:02}"
            / origin["source_board"]
            / "producer.json"
        )
        producer_at = json.loads(manifest.read_bytes())["source_commit_at"]
        assets = {}
        for name, spec in original["assets"].items():
            if spec["observed_at"] != observed or ev.instant(spec["updated_at"]) > ev.instant(observed):
                raise ValueError("Invalid upstream observation clock")
            candidates = [
                retained / "recorded" / name,
                retained / "revised" / name,
                retained / "cache" / spec["sha256"] / name,
                retained / spec["sha256"] / name,
            ]
            file = next(
                (p for p in candidates if p.is_file() and ev.digest(p.read_bytes()) == spec["sha256"]), None
            )
            if not file:
                raise ValueError("Missing previously observed source " + name)
            src.check(file.read_bytes(), spec)
            assets[name] = (spec, file)
    else:
        if retained:
            for name in weekly.ASSETS:
                seed(cache, retained / "revised" / name)
        start = ev.utc()
        board, origin = weekly.choose_board(root, cache)
        url = f"https://api.github.com/repos/{src.sources.REPO}/commits?path={src.sources.BOARD_PATH}&per_page=1"
        latest = json.loads(src.sources.read_url(url))[0]
        if latest["sha"] != origin["source_board"]:
            raise ValueError(
                "Live producer advanced beyond the frozen source; run the canonical collector first"
            )
        producer_at = latest["commit"]["committer"]["date"]
        assets = {name: play_grade_extended.acquire(name, cache) for name in sorted(weekly.ASSETS)}
        observed = ev.utc()
    inputs, upcoming, roster, refs = weekly.history_features(assets, board, cache, observed)
    season, week = board["season"], board["week"]
    with records(assets[src.SCHEDULE][1], src.LOCK[src.SCHEDULE]) as rows:
        regular = [g for g in rows if g["season"] == str(season) and g["game_type"] == "REG"]
    finals = [g for g in regular if g["week"] == str(week) and g["away_score"] and g["home_score"]]
    future = [g for g in regular if g["week"] == str(week + 1)]
    hist = outcome_feed.history(root / "releases/outcomes" / str(season) / f"w{week:02}")
    report = dict(
        schema="weekly-source-check-v1",
        checked_utc=observed,
        start_utc=start,
        completed_utc=original["completed_utc"] if recorded else ev.utc(),
        source_repository=src.sources.REPO,
        producer_commit_clock=producer_at,
        origin=origin,
        assets=refs,
        week=week,
        official_target_week_scheduled=len(upcoming),
        official_following_week_scheduled=len(future),
        target_week_schedule_finals=len(finals),
        first_kickoff=min((g["kickoff"] for g in board["games"]), key=ev.instant),
        board_slate_states=sorted({g["state"] for g in board["games"]}),
        prior_complete_qualified_games=len({r["event"] for r in inputs["period_team_games"]}),
        prior_official_team_sides=len(inputs["period_team_games"]),
        prior_offensive_player_games=len(inputs["period_player_games"]),
        prior_credited_plays=len(inputs["period_credit_plays"]),
        target_roster_bindings=len(roster),
        independent_outcome_revision=[
            {k: r[k] for k in ("file_revision", "observed_head", "state", "first_observed_at")}
            for r in hist
            if ev.instant(r["first_observed_at"]) <= ev.instant(observed)
        ],
        scope="Read-only public-source qualification at the recorded UTC observation. This check cannot issue or grade forecasts.",
    )
    if recorded:
        # The first 21:41 UTC probe used slate-specific field names. Its original
        # bytes and observation clocks are a separate immutable receipt.
        if "official_w13_scheduled" in original:
            if (season, week) != (2026, 13):
                raise ValueError("Unexpected historical probe scope")
            report["official_w13_scheduled"] = report.pop("official_target_week_scheduled")
            report["official_w14_scheduled"] = report.pop("official_following_week_scheduled")
            report["w13_schedule_finals"] = report.pop("target_week_schedule_finals")
            report.pop("scope")
            report["decision"] = (
                "Retained pregame Week 13. Awaiting subsequent qualified producer board and completed prior-week observations."
            )
        if report != original:
            raise ValueError("Cold source reconstruction differs from recorded live observation")
        check = dict(
            original_receipt_sha256=ev.digest(record_bytes),
            verified_source_bodies=len(assets),
            observed_utc=observed,
            scope="Offline exact reconstruction using original observation clocks",
        )
        src.put(out / "recorded-replay.json", check)
        return check
    src.put(out / "source-check.json", report)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--source", type=Path, help="Optional private audit directory with revised/ assets to reuse by hash"
    )
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument(
        "--recorded",
        type=Path,
        help="Replay a captured receipt and content hashes without the network or a new clock",
    )
    args = cli.parse_args()
    print(json.dumps(run(src.ROOT, args.source, args.out, args.recorded), sort_keys=True))
