"""Restrict accepted two-season credit totals and role evidence to the registered cohort."""

from collections import Counter, defaultdict
import csv
import gzip
import json
from pathlib import Path

from .peer_identity import team
from .s77_windows import digest, gz_records, put

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports/section81a"
REG = REPORT / "tactical-registration.json"
PIN = "c103e9bfcb85aeaa14aa01e95a88505bee31ea8fa1392fe3d47a837773e1ac35"
TACTIC = (
    "pass_play",
    "sack_play",
    "scramble_play",
    "other_rush",
    "neutral",
    "neutral_dropback",
    "recorded_dropbacks",
    "plays",
)
CREDIT = ("rec_tgt", "pass_att", "rush_att", "sacks_taken")
PHASE = ("spike_play", "kneel_play", "other_scrimmage")


def pinned(path, sha):
    if digest(path) != sha:
        raise ValueError(f"Changed source bytes for {path.name}")


def situation(path, games, season):
    buckets = defaultdict(Counter)
    with gzip.open(path, "rt") as handle:
        for r in csv.DictReader(handle):
            if (
                r["game_id"] not in games
                or r["play_type"] not in ("run", "pass")
                or r["two_point_attempt"] == "1"
                or r["play_deleted"] == "1"
            ):
                continue

            def number(name):
                v = r[name]
                return float(v) if v not in ("", "NA") else None

            down, distance, field, clock, score = [
                number(k)
                for k in (
                    "down",
                    "ydstogo",
                    "yardline_100",
                    "game_seconds_remaining",
                    "score_differential",
                )
            ]
            key = (
                int(down) if down else 0,
                "unknown"
                if distance is None
                else "1-3"
                if distance <= 3
                else "4-7"
                if distance <= 7
                else "8+",
                "unknown" if field is None else "red-zone" if field <= 20 else "other",
                "unknown"
                if clock is None
                else "first-half"
                if clock > 1800
                else "second-half-or-OT",
                "unknown"
                if score is None
                else "within-seven"
                if abs(score) <= 7
                else "outside-seven",
            )
            bucket = buckets[key]
            bucket["plays"] += 1
            bucket["recorded_dropbacks"] += r["qb_dropback"] == "1"
            mode = "pass" if r["qb_dropback"] == "1" else "rush"
            for var in ("epa", "pass_oe"):
                x = number(var)
                if x is not None:
                    bucket[mode + "_" + var + "_sum"] += x
                    bucket[mode + "_" + var + "_known"] += 1
    return [
        dict(
            season=season,
            down=k[0],
            distance=k[1],
            field=k[2],
            clock=k[3],
            score=k[4],
            **v,
        )
        for k, v in sorted(buckets.items())
    ]


def prepare(evidence, out):
    pinned(REG, PIN)
    protocol = json.loads(REG.read_bytes())["source_sha256"]
    teams, players, situations = [], [], []
    lineage = {}
    for season in (2025, 2026):
        parent = evidence / "ranking-supplement" / str(season)
        edition = json.loads((parent / "edition.json").read_bytes())
        lineage[season] = dict(
            revision=edition["revision"],
            observation=edition["as_of"],
            assets={k: v["sha256"] for k, v in edition["assets"].items()},
        )
        for name in ("teams", "players"):
            kind = "team" if name == "teams" else "player"
            src = parent / "period" / f"period_{kind}_games.json"
            pinned(src, protocol[f"{season}_{name}"])
            for r in json.loads(src.read_bytes()):
                v = r["periods"]["FULL"]
                base = dict(
                    season=season,
                    week=r["week"],
                    event=r["event"],
                    team=team(r["team"]),
                    opponent=team(r["opponent"]),
                )
                if name == "teams":
                    if v["plays"] != sum(v.get(k, 0) for k in (*TACTIC[:4], *PHASE)):
                        raise ValueError("Unconserved tactical snap partition")
                    teams.append(
                        dict(
                            **base,
                            **{k: v.get(k, 0) for k in (*TACTIC, *PHASE)},
                            **{
                                k: v.get(k, 0) if r["qualified"][k] else None
                                for k in CREDIT
                            },
                        )
                    )
                elif season == 2026:
                    if r["appearance"] != "Positive offensive participation":
                        raise ValueError("Unqualified offensive appearance")
                    players.append(
                        dict(
                            **base,
                            person="gsis:" + r["gsis_id"],
                            role=r["position"],
                            snaps=r["offense_snaps"],
                            targets=v["rec_tgt"],
                            receptions=v["rec"],
                        )
                    )
        pbp = (
            evidence
            / ("audit4/expanded/inputs" if season == 2025 else "audit3/revised")
            / f"play_by_play_{season}.csv.gz"
        )
        pinned(pbp, edition["assets"][pbp.name]["sha256"])
        situations.extend(situation(pbp, edition["events"], season))
    out.mkdir(parents=True, exist_ok=True)
    locks = {}
    for name, rows in (
        ("teams", teams),
        ("players", players),
        ("situations", situations),
    ):
        p = out / f"{name}.ndjson.gz"
        put(p, rows, immutable=True)
        locks[name] = dict(rows=len(rows), sha256=digest(p))
    (REPORT / "tactical-inputs.json").write_text(
        json.dumps(
            dict(registration_sha256=PIN, seasons=lineage, minimized=locks),
            sort_keys=True,
            indent=2,
        )
        + "\n"
    )


def reopen(path):
    pinned(REG, PIN)
    locks = json.loads((REPORT / "tactical-inputs.json").read_bytes())
    if locks["registration_sha256"] != PIN:
        raise ValueError("Method revision mismatch")
    data = []
    for k in ("teams", "players", "situations"):
        src = path / f"{k}.ndjson.gz"
        pinned(src, locks["minimized"][k]["sha256"])
        data.append(list(gz_records(src)))
    return data
