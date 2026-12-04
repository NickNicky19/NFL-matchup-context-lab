"""Shared source qualification for official completed-game ranking updates."""

from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from . import tactical_inputs as src
from .environment_db import start_utc
from .evaluate import instant
from .external_store import records, verify_file
from .period_stats import build as periods
from .play_grade_extended import acquire
from .tactical_credits import Ledger, num
from .tactical_ranks import position_games

CREDIT = "play_stats_2026.rds"
NAMES = (
    src.SCHEDULE,
    src.PLAY,
    src.SNAP,
    src.ROLE,
    src.PLAYER,
    src.TEAM,
    "players.csv.gz",
    CREDIT,
)
PERIOD_FILES = (
    "period_team_games",
    "period_player_games",
    "period_credit_plays",
    "period_position_games",
)


def canonical(data):
    return (
        json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()


def digest(data):
    return hashlib.sha256(canonical(data)).hexdigest()


def load_assets(season, cache, captured=None, directory=None):
    assets = {}
    for template in NAMES:
        name = template.replace("2026", str(season))
        if captured is None:
            spec, path = acquire(name, cache, template=template)
        else:
            spec = dict(captured[name])
            spec["updated_at"] = next(
                (
                    spec[k]
                    for k in ("updated_at", "asset_updated_at", "source_updated_at")
                    if spec.get(k)
                ),
                None,
            )
            if not spec["updated_at"]:
                raise ValueError(f"Missing original source revision clock for {name}")
            if not (
                spec["url"].endswith("/" + name)
                or spec["url"]
                == f"https://api.github.com/repos/nflverse/nflverse-data/releases/assets/{spec['asset_id']}"
            ):
                raise ValueError("Source filename or release mismatch")
            candidates = [directory / name, directory / spec["sha256"] / name]
            path = next((p for p in candidates if p.is_file()), None)
            if path is None:
                raise ValueError(f"Missing retained source {name}")
            verify_file(path, spec)
        assets[template] = spec, path
    return assets


def edition(assets, season):
    return {
        k.replace("2026", str(season)): {
            f: spec[f] for f in ("asset_id", "url", "updated_at", "bytes", "sha256")
        }
        for k, (spec, _) in assets.items()
    }


def complete_events(read, season, observed_at):
    wanted = {}
    for r in read(None, src.SCHEDULE):
        if r["season"] != str(season) or r["game_type"] != "REG":
            continue
        if any(num(r[k]) is None for k in ("home_score", "away_score")):
            continue
        gid = r["game_id"]
        kickoff = start_utc(r)
        if not kickoff or instant(kickoff) >= instant(observed_at) or gid in wanted:
            raise ValueError("Duplicate or premature official final")
        wanted[gid] = r
    if not wanted:
        raise ValueError("No eligible regular-season finals")
    play_ids = defaultdict(set)
    quarters = defaultdict(set)
    ended = set()
    for r in read(None, src.PLAY):
        gid = r["game_id"]
        if gid not in wanted:
            continue
        play = int(r["play_id"])
        if play in play_ids[gid]:
            raise ValueError("Duplicate official play identity")
        play_ids[gid].add(play)
        quarters[gid].add(int(r["qtr"]))
        if r.get("game_end") == "1" or r.get("desc", "").strip().upper() == "END GAME":
            ended.add(gid)
    if any(g not in ended or not {1, 2, 3, 4} <= quarters[g] for g in wanted):
        raise ValueError(
            "Schedule final lacks four regulation periods and official game end"
        )
    return wanted, play_ids


def prepare(assets, season, observed_at, out):
    from .rs_ranks_sources import supplemental

    def read(_, name):
        if name == src.CHART:
            return
        with records(assets[name][1], src.LOCK[name]) as rows:
            yield from rows

    if any(instant(s["updated_at"]) > instant(observed_at) for s, _ in assets.values()):
        raise ValueError("Source revision after collection clock")
    events, plays = complete_events(read, season, observed_at)
    spec, credit_file = assets[CREDIT]
    out.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(
        out,
        credit_file,
        read=read,
        season=season,
        event_ids=set(events),
        credit_spec=spec,
    )
    if set(ledger.games) != set(events) or len(ledger.team_box) != 2 * len(events):
        raise ValueError("Incomplete official team sides")
    if any(play not in plays[game] for game, play in ledger.full_credit_keys):
        raise ValueError("Official credit is not bound to a play")
    groups, _ = position_games(ledger)
    quality = periods(
        out,
        out,
        out,
        ledger=ledger,
        read=read,
        group_rows=groups,
        credit_file=credit_file,
    )
    data = {k: json.loads((out / (k + ".json")).read_bytes()) for k in PERIOD_FILES}
    data.update(position_games=groups, unbound_snaps=ledger.unbound_snaps)
    data.update(supplemental(ledger))
    # Full game schedule corrections and any explicit credit/box disagreements
    # must remain available to the target-specific qualification layers.
    data["source_quality"] = quality
    data["unfinished_targets"] = [
        list(k) for k, valid in ledger.valid.items() if not valid
    ]
    data["events"] = {
        g: {
            k: r[k]
            for k in ("game_id", "week", "home_team", "away_team", "espn", "gameday")
        }
        for g, r in sorted(events.items())
    }
    return data
