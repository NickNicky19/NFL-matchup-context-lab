"""Independently compare weekly public first-five, catch-maximum and threshold rows with original GSIS credit codes."""

import argparse
from collections import Counter, defaultdict
import csv
import gzip
import json
from pathlib import Path

from .outcome_repairs_inputs import rds_file
from .release import validate_pack
from .reproduce_rates import team_code
from .rs_ranks_checks import check_players, check_ranks
from .tactical_inputs import check


def audit(source, edition_path, public):
    edition = json.loads(edition_path.read_bytes())
    season = edition["season"]
    events = set(edition["events"])
    files = {}
    for base in ("play_stats_{}.rds", "play_by_play_{}.csv.gz"):
        name = base.format(season)
        ref = edition["assets"][name]
        paths = [source / name, source / ref["sha256"] / name]
        path = next(p for p in paths if p.is_file())
        check(path.read_bytes(), ref)
        files[base] = path
    order = {}
    with gzip.open(files["play_by_play_{}.csv.gz"], "rt", encoding="utf-8", newline="") as fp:
        for r in csv.DictReader(fp):
            if r["game_id"] in events:
                key = (r["game_id"], int(r["play_id"]))
                if key in order:
                    raise ValueError("Repeated original play")
                order[key] = int(r["order_sequence"])
    credited_runners = {}
    person_rushing_yards = Counter()
    rushes, catches, lateral = defaultdict(dict), defaultdict(dict), Counter()
    rush_yards, catch_yards = Counter(), Counter()
    for r in rds_file(files["play_stats_{}.rds"]).itertuples(index=False):
        if r.game_id not in events or r.stat_id not in (10, 11, 12, 13, 21, 22, 23, 24):
            continue
        game, club, play = r.game_id, team_code(r.team_abbr), int(r.play_id)
        identity = r.gsis_player_id if isinstance(r.gsis_player_id, str) else None
        seq = order[game, play]
        if r.stat_id in (10, 11):
            if seq in rushes[game, club]:
                raise ValueError("Repeated official rushing attempt")
            rushes[game, club][seq] = play
            credited_runners[game, club, play] = identity
        if r.stat_id in (10, 11, 12, 13):
            rush_yards[game, club, play] += int(r.yards)
            person_rushing_yards[game, club, play, identity] += int(r.yards)
        else:
            if r.stat_id in (21, 22):
                if play in catches[game, club]:
                    raise ValueError("Repeated official reception")
                catches[game, club][play] = identity
            elif r.stat_id in (23, 24):
                lateral["lateral_credit_rows"] += 1
                lateral["lateral_credit_yards"] += int(r.yards)
            catch_yards[game, club, play, identity] += int(r.yards)
    idx = validate_pack(public / "index.json")
    public_source = idx["editions"][str(season)]
    hashes = {
        template.format(season): edition["assets"][template.format(season)]["sha256"] for template in files
    }
    if any(public_source["source_hashes"].get(name) != h for name, h in hashes.items()):
        raise ValueError("Public season and independent replay use different play or credit editions")

    def rows(name):
        ds = next(x for x in idx["datasets"] if x["id"] == name)
        for pt in ds["partitions"]:
            if pt["season"] == season and pt["week"]:
                yield from json.loads((public / pt["path"]).read_bytes())

    checked = Counter()
    seen = set()
    for id in ("rush_five_teams", "reception_long_teams", "reception_threshold_teams"):
        for row in rows(id):
            if row["position"] != "ALL" or row["games"] == 0:
                continue
            game, team = row["event"], row["team"] if row["side"] == "offense" else row["opponent"]
            key = (id, game, row["team"], row["side"], row.get("threshold"))
            if key in seen or (
                id == "reception_threshold_teams" and row.get("threshold") not in (20, 30, 40, 50)
            ):
                raise ValueError("Repeated or unexpected public threshold/opportunity identity")
            seen.add(key)
            if game not in events:
                raise ValueError("Exported game outside credited final cohort")
            if not row["known_games"]:
                checked[id + "_unqualified"] += 1
                continue
            if id == "rush_five_teams":
                seq = sorted(rushes[game, team])[:5]
                plays = [rushes[game, team][s] for s in seq]
                first = [rush_yards[game, team, p] for p in plays]
                expected = (
                    sum(first) if len(first) == 5 else None,
                    ", ".join(map(str, first)),
                    ", ".join(map(str, plays)),
                )
                if expected != (row["qualified_yards"], row["ordered_yards"], row["ordered_play_ids"]):
                    raise ValueError("First-five public row differs from original credited sequence")
            else:
                yards = [catch_yards[game, team, pl, p] for pl, p in catches[game, team].items()]
                if len(yards) != row["receptions"]:
                    raise ValueError("Reception denominator mismatch")
                if id == "reception_long_teams" and max(yards, default=None) != row["longest"]:
                    raise ValueError("Original individual catch maximum differs")
                if (
                    id == "reception_threshold_teams"
                    and sum(y >= row["threshold"] for y in yards) != row["qualifying_receptions"]
                ):
                    raise ValueError("Original per-play threshold count differs")
            checked[id] += 1
    expected = 2 * len(events) * 2
    for id, n in (
        ("rush_five_teams", expected),
        ("reception_long_teams", expected),
        ("reception_threshold_teams", expected * 4),
    ):
        if sum(v for k, v in checked.items() if k.startswith(id)) != n:
            raise ValueError("Incomplete source parity on offense and defense")
    individual_runs = defaultdict(list)
    for (game, team, play), pid in credited_runners.items():
        individual_runs[game, team, pid].append(
            (order[game, play], play, person_rushing_yards[game, team, play, pid])
        )
    individual_catches = defaultdict(list)
    for (game, team), plays in catches.items():
        for play, pid in plays.items():
            individual_catches[game, team, pid].append(
                (order[game, play], play, catch_yards[game, team, play, pid])
            )
    return dict(
        season=season,
        player_checks=check_players(public, idx, season, individual_runs, individual_catches),
        rank_checks=check_ranks(public, idx, season),
        received_asset_edition=edition["revision"],
        published_asset_edition=public_source["revision"],
        verified_play_and_credit_hashes=hashes,
        games=len(events),
        checks=dict(checked),
        **lateral,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--edition", type=Path, required=True)
    parser.add_argument("--public", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(audit(args.source, args.edition, args.public), sort_keys=True))
