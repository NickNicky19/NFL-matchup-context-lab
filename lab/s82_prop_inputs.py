"""Build the reusable owner-only raw file and official source projections for PropLine v1."""

import gzip
import hashlib
import json
import shutil
from pathlib import Path

from .s77_windows import gz_records
from .s81a_licensed import CSV_SHA, HF_REF, STAT, table
from .selection_policy import encoded

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def gzip_bytes(path, contents):
    with path.open("wb") as out:
        with gzip.GzipFile(
            filename="", fileobj=out, mode="wb", mtime=0, compresslevel=6
        ) as packed:
            packed.write(contents)


def extract(root, destination):
    destination.mkdir(exist_ok=True, parents=True)
    previous = root / "section81a/archive-check"
    csv_path = previous / "nfl_graded_props_14d.csv"
    official = ROOT / "reports/section81a/licensed-archive.json"
    locks = json.loads(official.read_bytes())["canonical_source_sha256"]
    source = json.loads((previous / "kaggle-dataset.metadata").read_bytes())
    hf = json.loads((previous / "hf-propline.metadata").read_bytes())
    if (
        digest(csv_path) != CSV_SHA
        or hf["sha"] != HF_REF
        or hf["cardData"]["license"] != "cc-by-4.0"
        or source["currentVersionNumber"] != 1
        or "CC BY 4.0" not in source["licenseName"]
    ):
        raise ValueError("PropLine source or rights changed")
    # Preserve the original release fields including supplier grades and genuine book prices.
    with (destination / "nfl-v1.csv.gz").open("wb") as out:
        with (
            gzip.GzipFile(
                filename="", fileobj=out, mtime=0, compresslevel=6, mode="wb"
            ) as packed,
            csv_path.open("rb") as raw,
        ):
            shutil.copyfileobj(raw, packed)
    external = root / "external"
    schedule = external / "games.csv.gz"
    roster = external / "roster_weekly_2026.csv.gz"
    weekly = external / "stats_player_week_2026.csv.gz"
    plays = root / "ranking-supplement/2026/inputs.json.gz"
    for p in (schedule, roster, weekly, plays):
        if locks[p.name] != digest(p):
            raise ValueError("Official edition changed: " + p.name)
    games = {
        r["game_id"]: {
            k: r[k]
            for k in (
                "week",
                "home_team",
                "away_team",
                "gameday",
                "gametime",
                "home_score",
                "away_score",
            )
        }
        for r in table(schedule)
        if r["season"] == "2026" and r["week"] in ("2", "3") and r["game_type"] == "REG"
    }
    official_ids = external / "players.csv.gz"
    ids_hash = "b9769e24682296eee80c8309b61540c851003246e82e161c354e250ab2cd588b"
    if digest(official_ids) != ids_hash:
        raise ValueError("Locked nflverse name and identity release changed")
    names = {}
    for r in table(official_ids):
        if r["gsis_id"] and r["espn_id"]:
            names[r["gsis_id"], r["espn_id"]] = sorted(
                {
                    r["display_name"],
                    *[
                        r[k] + " " + r["last_name"]
                        for k in ("first_name", "football_name", "common_first_name")
                        if r[k]
                    ],
                }
            )
    roles = [
        {
            k: r[k]
            for k in ("week", "team", "position", "gsis_id", "espn_id", "full_name")
        }
        for r in table(roster)
        if r["game_type"] == "REG"
        and r["week"] in ("2", "3")
        and r["espn_id"]
        and r["gsis_id"]
    ]
    for role in roles:
        role["authenticated_names"] = names.get((role["gsis_id"], role["espn_id"]), [])
    locks = dict(locks, **{official_ids.name: ids_hash})
    gzip_bytes(
        destination / "identities.json.gz",
        encoded({"games": games, "roles": roles, "source_sha256": locks}),
    )
    graded = {
        (r["game_id"], r["player_id"]): r
        for r in table(weekly)
        if r["game_id"] in games
    }
    lines = []
    for r in json.loads(gzip.decompress(plays.read_bytes()))["period_player_games"]:
        if r["event"] not in games:
            continue
        bx = graded.get((r["event"], r["gsis_id"]))
        lines.append(
            {
                "event": r["event"],
                "athlete": r["gsis_id"],
                "team": r["team"],
                "opponent": r["opponent"],
                "position": r["position"],
                "offense_snaps": r["offense_snaps"],
                "credited": {k: r["periods"]["FULL"][k] for k in STAT},
                "weekly": {k: bx[v] for k, v in STAT.items()} if bx else None,
            }
        )
    gzip_bytes(destination / "official-label-reference.json.gz", encoded(lines))
    native = root / "section81a/market/projections/native-terms.ndjson.gz"
    prior = [
        {
            "event": r["event"],
            "athlete": r["player"],
            "team": r["team"],
            "opponent": r["opponent"],
            "target": r["target"],
            "line": r["line"],
            "time": r["decision_time"],
            "offer_id": r["offer_id"],
            "period": r["period"],
            "week": r["week"],
            "variant": r["variant"],
            "sides": r["sides"],
        }
        for r in gz_records(native)
        if r["week"] in (2, 3)
        and r["source_scope"] == "C native offer editions"
        and r["venue"] == "Pinnacle"
    ]
    gzip_bytes(destination / "previous-pinnacle.json.gz", encoded(prior))
    previous_pp = previous / "qualified-terms.json.gz"
    pp = sorted(
        {
            (r["event"], r["athlete"], r["category"], r["line"])
            for r in json.loads(gzip.decompress(previous_pp.read_bytes()))
        }
    )
    gzip_bytes(destination / "previous-prizepicks.json.gz", encoded(pp))
    ref = json.loads((ROOT / "reports/section81a/licensed-archive.json").read_bytes())
    meta = {
        "source": "PropLine NFL v1, CC BY 4.0. Normalization, deduplication and crosswalk by NFL Matchup & Context Lab.",
        "license": "https://creativecommons.org/licenses/by/4.0/",
        "publisher": "PropLine",
        "catalog": ref["source_catalog"],
        "release": ref["release"],
        "source_sha256": CSV_SHA,
        "source_bytes": csv_path.stat().st_size,
        "rights_receipts": {
            "kaggle": digest(previous / "kaggle-dataset.metadata"),
            "huggingface": digest(previous / "hf-propline.metadata"),
        },
        "source_documentation": (previous / "hf-propline-readme.metadata").read_text(),
        "source_documentation_sha256": digest(previous / "hf-propline-readme.metadata"),
        "underlying_official_sha256": locks,
        "previous_native_projection_sha256": digest(native),
        "previous_prizepicks_projection_sha256": digest(previous_pp),
        "private_inputs": {
            n: digest(destination / n)
            for n in (
                "nfl-v1.csv.gz",
                "identities.json.gz",
                "official-label-reference.json.gz",
                "previous-pinnacle.json.gz",
                "previous-prizepicks.json.gz",
            )
        },
    }
    (destination / "source-lock.json").write_bytes(encoded(meta))
