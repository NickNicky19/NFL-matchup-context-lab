"""Project the accepted ranking archive to a small, offline scoring replay input."""

import argparse
import csv
import gzip
import hashlib
from collections import Counter, defaultdict
from pathlib import Path

from .outcome_repairs_inputs import rds_file
from .reproduce_rates import team_code
from .s81a_scoring import BASE, EXTRA, KBOX, TRACK, emit, encode, write_ndjson

HASHES = {
    2025: (
        "52c86b8b9a1f6046afe6448c8028c739f2644375f841cf639a543875c4c9d61a",
        "ad847cdaa9bccb89b70116ab0174bf57c6f75abc1268885009e106ca98955b76",
        "c5d8ea60b5b9163a6db133a0a7a868fb4a325cda03a22e9e1cf620a6868ac280",
        "102324d19880f43230b1c3fb10b10eb25b63e8675b0b9517e26d68e54d52b210",
        "f3fbe6bb1b56a0f51c4b6d5793f8bc3b46da2d54c070572144b8771912eeaaec",
        "66e3e0ff4c61856101718c770a6378112ad0788b10587d25cb574a6bfa17d6a8",
    ),
    2026: (
        "a5807eb81a4dc8fcf740cf1c23bdee73b8a214f5b1a96fd691b5e3bd992ab548",
        "82efd6799566f99c0e8e6c85ebe7e594d6cddb9f63e2f5d622e72b1ee969dd3d",
        "c0693dbdc1d1fa0b3a0f723361918afaf778b295594fa377517cf7f94bcdffa2",
        "6985d265e6e67d546c24d4f5ce8c135a07aceae5795080a1f149e911ee10c5b0",
        "829906fbb5d4e4ccf0254571258545e2b497f2c445a7f56e12d531acfd5f1ccf",
        "0430d1ab75ff536bb6b793a4ef932a2dcd5eaf16f02f6ff0aa88718724410b57",
    ),
}
CONTEXT = (
    "posteam",
    "td_team",
    "td_player_id",
    "play_type",
    "play_deleted",
    "two_point_conv_result",
    "passer_player_id",
    "receiver_player_id",
    "rusher_player_id",
    "field_goal_result",
    "extra_point_result",
    "kick_distance",
    "special_teams_play",
    "touchdown",
)
RARE = {34, 36, 46, 48, 56, 58, 60, 62, 64, 75, 77, 104, 106, 108, *range(69, 75)}


def read(path):
    with gzip.open(path, "rt", newline="") as stream:
        yield from csv.DictReader(stream)


def extract(root, season):
    names = (
        "games.csv.gz",
        f"stats_player_week_{season}.csv.gz",
        f"play_by_play_{season}.csv.gz",
        f"play_stats_{season}.rds",
        f"roster_weekly_{season}.csv.gz",
        f"snap_counts_{season}.csv.gz",
    )
    folder = root / str(season)
    locks = dict(zip(names, HASHES[season], strict=True))
    for name, expected in locks.items():
        if hashlib.sha256((folder / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Unrecognized input edition {season}/{name}")
    games = {
        r["game_id"]: (int(r["week"]), {team_code(r["home_team"]), team_code(r["away_team"])})
        for r in read(folder / names[0])
        if r["season"] == str(season)
        and r["game_type"] == "REG"
        and int(r["week"]) <= (18 if season == 2025 else 12)
        and r["home_score"]
        and r["away_score"]
    }
    events = defaultdict(list)
    needed_context = set()
    for row in rds_file(folder / names[3]).itertuples(index=False):
        if row.game_id not in games or row.stat_id not in TRACK:
            continue
        week, teams = games[row.game_id]
        if (
            row.week != week
            or row.season != season
            or team_code(row.team_abbr) not in teams
            or not isinstance(row.gsis_player_id, str)
        ):
            raise ValueError("Unassigned or mismatched official scoring credit")
        play, code, yard = int(row.play_id), int(row.stat_id), int(row.yards)
        events[row.game_id, team_code(row.team_abbr), row.gsis_player_id].append((play, code, yard))
        if code in RARE:
            needed_context.add((row.game_id, play))
    contexts = {}
    for r in read(folder / names[2]):
        k = r["game_id"], int(r["play_id"])
        if k in needed_context:
            if k in contexts or r["season_type"] != "REG" or int(r["week"]) != games[k[0]][0]:
                raise ValueError("Conflicting play identity")
            contexts[k] = {field: r[field] for field in CONTEXT if r[field] not in ("", "NA")}
    rows, seen, exclusions = [], set(), Counter()
    skill = {"QB", "RB", "FB", "WR", "TE", "K"}
    ids = defaultdict(set)
    for r in read(folder / names[4]):
        if r["game_type"] == "REG" and r["pfr_id"] and r["gsis_id"]:
            ids[int(r["week"]), team_code(r["team"]), r["pfr_id"]].add(r["gsis_id"])
    snaps = {}
    for r in read(folder / names[5]):
        gid, team = r["game_id"], team_code(r["team"])
        if gid not in games:
            continue
        week, clubs = games[gid]
        if {team, team_code(r["opponent"])} != clubs or int(r["week"]) != week or r["game_type"] != "REG":
            raise ValueError("Snap attribution disagrees with schedule")
        matches = ids[week, team, r["pfr_player_id"]]
        if len(matches) != 1:
            if r["position"] in skill:
                exclusions["unresolved snap GSIS bindings, skill or kicker"] += 1
            continue
        k = gid, team, next(iter(matches))
        if k in snaps:
            raise ValueError("Duplicate snap identity")
        snaps[k] = dict(
            pfr_id=r["pfr_player_id"],
            position=r["position"],
            offensive=int(r["offense_snaps"]),
            defensive=int(r["defense_snaps"]),
            special=int(r["st_snaps"]),
        )
    cols = list(BASE.values()) + EXTRA + KBOX
    for r in read(folder / names[1]):
        gid = r["game_id"]
        if gid not in games:
            continue
        week, clubs = games[gid]
        team, opp = team_code(r["team"]), team_code(r["opponent_team"])
        if r["season_type"] != "REG" or int(r["week"]) != week or {team, opp} != clubs:
            raise ValueError("Weekly row mismatches game")
        pid = r["player_id"]
        if not pid:
            exclusions["anonymous weekly rows"] += 1
            continue
        key = gid, team, pid
        if key in seen:
            raise ValueError("Duplicate weekly scoring identity")
        seen.add(key)
        codes = sorted(events.get(key, []))
        if not codes and r["position"] not in {"QB", "RB", "FB", "WR", "TE", "K"}:
            exclusions["other positions without relevant credits"] += 1
            continue
        box = {k: int(r[k]) if r[k] not in ("", "NA") else None for k in cols}
        plays = {str(play): contexts.get((gid, play)) for play, code, _ in codes if code in RARE}
        rows.append(
            dict(
                season=season,
                week=week,
                game=gid,
                team=team,
                opponent=opp,
                player=pid,
                position=r["position"],
                box=box,
                credits=codes,
                rare_play_context=plays,
                basis="weekly_box_and_official_credits",
                snap=snaps.get(key),
            )
        )
    # A positive, game-identified snap proves participation; a complete play-credit archive,
    # with no unassigned scoring credits, can prove individual statistical zeros without a weekly box.
    for (gid, team, pid), snap in snaps.items():
        if (
            (gid, team, pid) in seen
            or snap["position"] not in skill
            or not any(snap[k] for k in ("offensive", "defensive", "special"))
        ):
            continue
        if (gid, team, pid) in events:
            raise ValueError("Snap-only zero contradicts a play credit")
        week, clubs = games[gid]
        rows.append(
            dict(
                season=season,
                week=week,
                game=gid,
                team=team,
                opponent=next(iter(clubs - {team})),
                player=pid,
                position=snap["position"],
                box={k: 0 for k in cols},
                credits=[],
                rare_play_context={},
                basis="positive_snaps_no_scoring_credits_no_weekly_box",
                snap=snap,
            )
        )
    if events.keys() - seen:
        raise ValueError("Scoring credits without a named weekly box")
    return rows, dict(
        season=season,
        sources=locks,
        schedule_games=len(games),
        projected_rows=len(rows),
        missing_rare_play_joins=len(needed_context - contexts.keys()),
        exclusions=dict(exclusions),
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("assets", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    rows, metadata = [], []
    for season in HASHES:
        season_rows, source = extract(a.assets, season)
        rows.extend(season_rows)
        metadata.append(source)
    rows.sort(key=lambda r: (r["season"], r["week"], r["game"], r["team"], r["player"]))
    a.output.mkdir(parents=True, exist_ok=True)
    projection = write_ndjson(a.output / "component-inputs.ndjson.gz", rows)
    emit(
        a.output / "source-projection.json",
        encode(
            dict(
                source_editions=metadata,
                input_projection_sha256=projection,
                upstream_definition_sha256="e330116b1887be93df0702dd6d43de3cf901a3ed5e1d263fed881a4b5e45afac",
            )
        ),
    )


if __name__ == "__main__":
    main()
