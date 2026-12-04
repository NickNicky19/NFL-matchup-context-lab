"""Publish versioned official rush-sequence and reception rankings from retained final-game evidence."""

import argparse
import gzip
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import shutil

from .release import validate_pack
from .rs_period_ranks_roles import correct_roles
from .rs_ranks_metrics import aggregate
from .rs_ranks_sources import supplemental  # noqa: F401 -- public API used by source builders
from .tactical_inputs import put

VERSION = "official-sequence-rank-v1"
SOURCE = "https://github.com/NickNicky19/NFL-matchup-context-lab/tree/main/reports/ranking-supplement"
RUSH = (
    "Official carries are sorted by play order, including signed losses. A completed sequence needs five attempts. "
    "The partial column covers one to four; zero attempts has its own count. Per-game sequence yards include both completed and partial starts. "
    "Ranks compare mean signed yards among complete sequences with competition ties. A season uses week 0."
)
LONG = (
    "A reception requires an official catch credit. Only yards credited to its catcher enter an individual maximum; separate lateral recipients have no catch on that play. "
    "Each receiver-game maximum requires at least one catch. A caught play can produce zero or negative yards. The team-game maximum takes the single largest credited catch in the indicated group. "
    "Median and 90th percentile use the nearest observed order statistic. Tied values share competition rank."
)
CUT = (
    "Thresholds are inclusive and cumulative. The play rate divides credited receptions at or above the threshold by all catches, including short and negative gains. "
    "Appearance frequency counts each positively participating role-bound player-game once, including zero catches. Receiver frequency conditions on at least one catch. "
    "Game frequency counts each complete team-game once. A zero-catch game has a known zero game indicator and no per-catch rate."
)
TEAM = (
    " Offense rank 1 produces most; defense rank 1 allows least. Each weekly view includes all 32 clubs, with a missing result for an unplayed week. Season totals and rates use the stated known games. "
    "Unknown positions can withhold a position group; the all-position pool still includes official non-skill credits."
)
PLAYER = " Player identity is GSIS. Rank 1 has the highest value within the same position, week and metric. Only verified offensive appearances enter the player frame."
PACKS = {
    "rush_five_players": ("Running backs’ first five carries", RUSH + PLAYER),
    "rush_five_teams": (
        "First five carries produced and allowed",
        RUSH
        + TEAM
        + " RB measures individual backs’ first five; ALL measures a single chronological team sequence across ball carriers, including credited kneels, scrambles and any lateraled rushing yards.",
    ),
    "reception_long_players": ("Individual longest receptions", LONG + PLAYER),
    "reception_long_teams": (
        "Longest receptions produced and allowed",
        LONG
        + TEAM
        + " Mean player maximum gives equal weight to catcher appearances. Mean game maximum gives equal weight to team games with a catch.",
    ),
    "reception_threshold_players": ("Individual receptions of 20–50 yards or longer", CUT + PLAYER),
    "reception_threshold_teams": (
        "Explosive receptions produced and allowed",
        CUT
        + TEAM
        + " For ALL positions, the appearance frame is credited catchers; role-specific rows additionally include verified zero-catch appearances. Ambiguous appearance frames are withheld from the appearance rate.",
    ),
    "sequence_coverage": (
        "Official sequence and participation coverage",
        "Source-bound count by week and season. Zero offensive snaps and absence of a bound snap observation are separate. Neither establishes a verified DNP. "
        "Yards on a lateral with no catch by that player are kept separate from individual catch opportunities.",
    ),
}
LABELS = {
    "rank": "Primary rank",
    "gsis_id": "GSIS player ID",
    "week": "Week · 0 = season",
    "mean_qualified_yards": "Mean yards on five",
    "mean_player_longest": "Mean player-game longest",
    "mean_game_longest": "Mean team-game longest",
    "rank_maximum": "Maximum rank",
    "threshold": "Minimum yards",
    "reception_frequency": "Share of catches",
    "appearance_frequency": "Share of eligible appearances",
    "game_frequency": "Share of games",
    "per_game": "Qualifying catches per game",
    "reached_five": "Reached five",
    "reach_rate": "Share reaching five",
    "rate_eligible_appearances": "Complete-frame appearances",
    "partial_yards": "Signed 1–4 carry yards",
    "position": "Position · ALL = entire offense",
    "zero_reception_appearances": "Zero-catch appearances",
    "missing": "Unknown",
    "verified_dnp": "Verified DNP (source unavailable)",
}
FIRST = "rank team player position side season week threshold reached_five mean_qualified_yards mean_player_longest mean_game_longest longest qualifying_receptions receptions reception_frequency game_frequency games known_games".split()


def fields_for(rows):
    keys = set().union(*(r.keys() for r in rows))
    return [k for k in FIRST if k in keys] + sorted(keys - set(FIRST))


def build(inputs, destination, *, season, evidence):
    """Write one fully isolated seasonal pack. The canonical writer validates then installs it."""
    destination = Path(destination)
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("Sequence destination must be an empty staging directory")
    if not evidence.get("revision") or not evidence.get("as_of"):
        raise ValueError("Rank issue needs an explicit source revision and observation time")
    inputs = correct_roles(inputs, season=season)
    if "season" in evidence and int(evidence["season"]) != season:
        raise ValueError("Source edition and ranking season disagree")
    evidence = {k: evidence[k] for k in ("revision", "as_of", "source_url") if k in evidence} | {
        "source_hashes": {k: v["sha256"] for k, v in sorted(evidence.get("assets", {}).items())},
        "role_edition": inputs.get("period_rank_role_edition", "Source game-specific role"),
    }
    tables = aggregate(inputs, season)
    datasets = []
    for name, (title, description) in PACKS.items():
        rows = tables[name]
        by_week = defaultdict(list)
        for r in rows:
            if type(r["season"]) is not int or r["season"] != season:
                raise ValueError("Unbound sequence season")
            by_week[r["week"]].append({k: round(v, 8) if type(v) is float else v for k, v in r.items()})
        parts = []
        for week, group in sorted(by_week.items()):
            for start in range(0, len(group), 512):
                cut = group[start : start + 512]
                rel = f"{name}/{season}-w{week:02}-{start // 512 + 1:03}.json"
                path = destination / rel
                put(path, cut)
                parts.append(
                    dict(
                        path=rel,
                        rows=len(cut),
                        season=season,
                        week=week,
                        source_url=evidence.get("source_url") or SOURCE,
                        as_of=evidence["as_of"],
                        sha256=sha256(path.read_bytes()).hexdigest(),
                    )
                )
        datasets.append(
            dict(
                id=name,
                title=title,
                description=description,
                denominator=description,
                source_url=evidence.get("source_url") or SOURCE,
                columns=[
                    dict(key=k, label=LABELS.get(k, k.replace("_", " ").capitalize()))
                    for k in fields_for(rows)
                ],
                rows=len(rows),
                partitions=parts,
                status="Retrospective descriptive research",
            )
        )
    index = dict(
        schema_version=1,
        model=VERSION,
        as_of=evidence["as_of"],
        revision=evidence["revision"],
        editions={str(season): evidence},
        datasets=datasets,
    )
    put(destination / "index.json", index)
    validate_pack(destination / "index.json")
    return index


def merge(packs, destination):
    """Compose complete, disjoint season editions; duplicate seasons/parts fail validation."""
    packs = [Path(p) for p in packs]
    destination = Path(destination)
    if not packs or (destination.exists() and any(destination.iterdir())):
        raise ValueError("Merge requires per-season packs and an empty destination")
    indexes = sorted(
        [(p, validate_pack(p / "index.json")) for p in packs], key=lambda x: min(x[1]["editions"])
    )
    editions = {}
    tables = {}
    columns = defaultdict(dict)
    for path, idx in indexes:
        if (
            idx["model"] != VERSION
            or editions.keys() & idx["editions"].keys()
            or {d["id"] for d in idx["datasets"]} != set(PACKS)
        ):
            raise ValueError("Duplicate season or incompatible sequence definitions")
        editions.update(idx["editions"])
        for ds in idx["datasets"]:
            name = ds["id"]
            if name not in tables:
                tables[name] = dict(ds, rows=0, partitions=[], columns=[], source_url=SOURCE)
            tables[name]["rows"] += ds["rows"]
            for c in ds["columns"]:
                columns[name][c["key"]] = c
            for part in ds["partitions"]:
                new = destination / part["path"]
                if new.exists() or str(part["season"]) not in idx["editions"]:
                    raise ValueError("Overlapping or stale season partition")
                new.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path / part["path"], new)
                tables[name]["partitions"].append(part)
    for k, ds in tables.items():
        ds["columns"] = [columns[k][c] for c in fields_for([columns[k]])]
    sums = {s: r["revision"] for s, r in sorted(editions.items())}
    revision = sha256(json.dumps(sums, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    index = dict(
        schema_version=1,
        model=VERSION,
        revision=revision,
        as_of=max(v["as_of"] for v in editions.values()),
        editions=editions,
        datasets=list(tables.values()),
    )
    put(destination / "index.json", index)
    validate_pack(destination / "index.json")
    return index


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--inputs", type=Path, help="Source-qualified private prepared JSON mapping")
    p.add_argument("--evidence", type=Path, help="Source revision, as_of and public provenance URL")
    p.add_argument("--season", type=int)
    p.add_argument("--merge", type=Path, nargs="+", help="Per-season staging packs to combine")
    p.add_argument("--destination", type=Path, required=True)
    a = p.parse_args()
    if a.merge:
        finish = merge(a.merge, a.destination)
    else:
        if not (a.inputs and a.evidence and a.season):
            p.error("Supply --inputs, --evidence and --season, or --merge")
        data = (
            json.loads(
                gzip.decompress(a.inputs.read_bytes())
                if a.inputs.suffix == ".gz"
                else a.inputs.read_bytes()
            )
            if a.inputs.is_file()
            else {
                k: json.loads((a.inputs / (k + ".json")).read_bytes())
                for k in (
                    "period_player_games",
                    "period_team_games",
                    "period_position_games",
                    "period_credit_plays",
                    "position_games",
                    "unbound_snaps",
                    "sequence_personnel",
                )
                if (a.inputs / (k + ".json")).exists()
            }
        )
        finish = build(data, a.destination, season=a.season, evidence=json.loads(a.evidence.read_bytes()))
    print(json.dumps({d["id"]: d["rows"] for d in finish["datasets"]}, sort_keys=True))
