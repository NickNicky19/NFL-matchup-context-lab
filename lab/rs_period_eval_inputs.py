"""Read the registered, retained cases and assemble all-position official rushing sequences."""

from collections import Counter, defaultdict
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path

from .outcome_repairs_inputs import rds_file
from .tactical_credits import team

ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "reports/ranking-supplement/period-registration.json"
REG_SHA = "857c3e3a7ed8e3a557c3b06fcf44266d030f5b7fc10e4374d199e005611927cd"
METHOD_COMMIT = "fa6954bf38fb07d429fc4847fa53af70be610a27"
ISSUE_REG_SHA = "10db4e1e1d9531f08e1cdef4671181f250ce360f108e04b29b9df6f6856e2f95"
ISSUE_REG_COMMIT = "85df9ffe2f280b4791b04174919a4b7adb33c761"


def canonical(data):
    return (
        json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def load_inputs(root):
    if digest(REG) != REG_SHA:
        raise ValueError("Changed method registration")
    specs = json.loads(REG.read_bytes())["inputs"]
    paths = {
        name: root / name
        for name in (
            "derived_players.json",
            "derived_teams.json",
            "derived_schedule.json",
        )
    }
    for name, path in paths.items():
        if digest(path) != specs[name]:
            raise ValueError(f"Changed parent input {name}")
    spec = json.loads((ROOT / specs["manifest"]).read_bytes())["files"]
    needed = [
        "play_stats_2025.rds",
        "play_by_play_2025.csv.gz",
        "period_credit_plays.json",
        "provider_cases.json",
        "games.csv.gz",
    ]
    for name in needed:
        if digest(root / "inputs" / name) != spec[name]["sha256"]:
            raise ValueError(f"Changed parent input {name}")
    if (
        digest(root / "results/case-forecasts.ndjson.gz")
        != specs["previous_case_forecasts_gzip"]
    ):
        raise ValueError("Changed immutable Audit 4 historical case stream")
    return [json.loads(path.read_bytes()) for path in paths.values()]


def projected_2025(inputs, event_ids):
    """Use official statistical credit IDs 10–13 and the documented chronological play key."""
    date_key = {}
    seqs = set()
    with gzip.open(inputs / "play_by_play_2025.csv.gz", "rt") as source:
        for row in csv.DictReader(source):
            event = row["game_id"]
            if event not in event_ids:
                continue
            play, seq, q = (
                int(row["play_id"]),
                int(row["order_sequence"]),
                int(row["qtr"]),
            )
            if (event, play) in date_key or (event, seq) in seqs:
                raise ValueError("Duplicate chronological play")
            date_key[event, play] = seq, q
            seqs.add((event, seq))
    credits = defaultdict(lambda: defaultdict(Counter))
    for row in rds_file(inputs / "play_stats_2025.rds").itertuples(index=False):
        if row.game_id not in event_ids or row.stat_id not in (10, 11, 12, 13):
            continue
        event, play = row.game_id, int(row.play_id)
        date_key[event, play]
        person = row.gsis_player_id if isinstance(row.gsis_player_id, str) else None
        stats = credits[event, play][team(row.team_abbr), person]
        stats["rush_yd"] += int(row.yards)
        stats["rush_att"] += int(row.stat_id in (10, 11))
    for (event, play), players in sorted(credits.items()):
        seq, q = date_key[event, play]
        yield event, play, seq, q, [(t, p, stats) for (t, p), stats in players.items()]


def first_five(team_rows, play_rows):
    """Use team rushing credit on an attempt play, including separately credited lateral recipients."""
    sides = {(r["event"], r["team"]): r for r in team_rows}
    if len(sides) != len(team_rows):
        raise ValueError("Duplicate team side")
    seqs, ids = set(), set()
    rows = defaultdict(list)
    orphan = defaultdict(list)
    for event, play, seq, q, credits in play_rows:
        if (event, play) in ids or (event, seq) in seqs or q < 1:
            raise ValueError("Ambiguous first-five sequence")
        seqs.add((event, seq))
        ids.add((event, play))
        by_side = defaultdict(list)
        if len({(t, p) for t, p, _ in credits}) != len(credits):
            raise ValueError(
                "Duplicate statistical-credit participant on one official play"
            )
        for t, p, st in credits:
            if "rush_att" in st or "rush_yd" in st:
                if (event, t) not in sides:
                    raise ValueError("Unknown rushing side")
                by_side[t].append((p, st.get("rush_att", 0), st.get("rush_yd", 0)))
        for t, credited in by_side.items():
            n = sum(a for _, a, _ in credited)
            y = sum(v for _, _, v in credited)
            if n != 1:
                if n or y or any(v for _, _, v in credited):
                    orphan[event, t].append([play, n, y])
                continue
            players = sorted(credited, key=lambda row: (row[0] or "", row[1], row[2]))
            rows[event, t].append(
                dict(order=seq, play=play, quarter=q, yards=y, credits=players)
            )
    out = {}
    for key, side in sorted(sides.items()):
        chron = sorted(rows[key], key=lambda r: r["order"])
        box = side["periods"]["FULL"]
        observed_attempts = len(chron) + sum(a for _, a, _ in orphan[key])
        observed_yards = sum(r["yards"] for r in chron) + sum(
            y for _, _, y in orphan[key]
        )
        n = (
            box.get("rush_att", 0)
            if side["qualified"].get("rush_att") is True
            else None
        )
        y = box.get("rush_yd", 0) if side["qualified"].get("rush_yd") is True else None
        qualified = (observed_attempts, observed_yards) == (n, y) and not orphan[key]
        first = chron[:5]
        part = sum(r["yards"] for r in first) if first else None
        value = part if qualified and len(first) == 5 else None
        out[key] = dict(
            season=side["season"],
            week=side["week"],
            event=side["event"],
            team=side["team"],
            opponent=side["opponent"],
            qualified=qualified,
            count=len(first),
            partial=part,
            actual=value,
            official_full_carries=n,
            official_full_yards=y,
            credit_carries=observed_attempts,
            credit_yards=observed_yards,
            first=first,
            unbound_or_ambiguous_credits=orphan[key],
        )
    return out


def all_sequences(root, rows):
    from itertools import chain

    events = {r["event"] for r in rows if r["season"] == 2025}
    old = projected_2025(root / "inputs", events)
    new = json.loads((root / "inputs/period_credit_plays.json").read_bytes())
    return first_five(rows, chain(old, new))


def write_gzip(path, rows, mode="wb"):
    with path.open(mode) as stream:
        with gzip.GzipFile(filename="", fileobj=stream, mode="wb", mtime=0) as zipped:
            for row in rows:
                zipped.write(canonical(row))
