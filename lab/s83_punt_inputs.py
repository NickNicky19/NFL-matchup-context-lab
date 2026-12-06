"""Recover registered team-game punt credits and earlier-week EPA/drive source components."""

from collections import Counter, defaultdict
import csv
import gzip
import json
from pathlib import Path

from .expanded_controls import team_punt
from .reproduce_rates import team_code
from .s77_windows import digest, encode, gz_records
from .tactical_credits import num
from .tactical_plays import flag

ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "reports/section83/punt-registration.json"
EXPECTED_REG = "3736d733e8292757ac393e811b81c2727cdae57771a9bc330d2d23890000abb1"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def write_compressed(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as out:
            out.write(encode(body))


def pbp_components(rows, slate):
    """One dated row per team-game, sufficient for the audited tactical definition."""
    accum = defaultdict(Counter)
    drive_results = defaultdict(lambda: defaultdict(set))
    seen = set()
    for play in rows:
        game = play["game_id"]
        if game not in slate or play["season_type"] != "REG":
            continue
        pid = game, int(play["play_id"])
        require(pid not in seen, "Duplicate play identity")
        seen.add(pid)
        if play["play_type"] not in ("pass", "run", "qb_kneel", "qb_spike") or any(
            flag(play, name)
            for name in ("play_deleted", "two_point_attempt", "qb_kneel", "qb_spike")
        ):
            continue
        own, opp = team_code(play["posteam"]), team_code(play["defteam"])
        teams, week = slate[game]
        require(
            {own, opp} == teams and int(play["week"]) == week,
            "Scrimmage side/week differs from schedule",
        )
        key = game, own
        c = accum[key]
        c["plays"] += 1
        epa = num(play["epa"])
        if epa is not None:
            c["epa_known"] += 1
            c["epa_sum"] += epa
        sid = play["fixed_drive"] or play["drive"]
        if sid:
            labels = drive_results[key][sid]
            label = play["fixed_drive_result"].strip()
            if play["fixed_drive"] and label and label != "NA":
                labels.add(label)
    result = {}
    for key, c in accum.items():
        drives = drive_results[key]
        endings = Counter(next(iter(v)) for v in drives.values() if len(v) == 1)
        result[key] = dict(
            plays=c["plays"],
            epa_known=c["epa_known"],
            epa_sum=c["epa_sum"],
            drives=len(drives),
            drive_endings=dict(sorted(endings.items())),
            unknown_endings=len(drives) - sum(endings.values()),
        )
    return result


def snapshot(evidence, assets, destination):
    require(digest(REG) == EXPECTED_REG, "Registration changed")
    locks = json.loads(REG.read_bytes())["inputs_sha256"]

    def pinned(path, key):
        require(digest(path) == locks[key], f"Changed source: {key}")
        return path

    original = pinned(
        evidence / "audit4/expanded/results/case-forecasts.ndjson.gz",
        "audit4_original_cases",
    )
    refs = {}
    for row in gz_records(original):
        if row["target"] == "punts":
            key = row["season"], row["event"], row["team"]
            require(
                key not in refs and row["period"] == "GAME" and row["role"] == "team",
                "Original case conflict",
            )
            refs[key] = row
    credits_path = pinned(
        evidence / "section81a/expanded/credited-games.json.gz", "s81a_credited_games"
    )
    with gzip.open(credits_path, "rt") as raw:
        credits = json.load(raw)
    credit_map = {
        (r["season"], r["event"], r["team"]): r
        for r in credits["cases"]
        if r["target"] == "team_punts"
    }
    named = defaultdict(Counter)
    for r in credits["cases"]:
        if r["target"] == "named_punts":
            c = named[str(r["season"])]
            c["rows"] += 1
            c["role_" + r["position"]] += 1
            c["state_" + r["state"]] += 1
            if r["value"] is not None:
                c["known_credits"] += r["value"]
                c["other_role_credits"] += r["value"] if r["position"] != "P" else 0
    frames, rows, checked_refs = {}, [], set()
    for season in (2025, 2026):
        base = evidence / "ranking-supplement" / str(season)
        ed = json.loads((base / "edition.json").read_bytes())
        frames[str(season)] = dict(
            edition_revision=ed["revision"],
            retained_at=ed["as_of"],
            team_credit_verification=credits["punts"][str(season)],
            named_punter_frame=dict(named[str(season)]),
        )
        teams = json.loads(
            pinned(
                base / "period/period_team_games.json", f"{season}_team_games"
            ).read_bytes()
        )
        games = {
            g: ({team_code(r["home_team"]), team_code(r["away_team"])}, int(r["week"]))
            for g, r in ed["events"].items()
        }
        pbp = pinned(
            assets / str(season) / f"play_by_play_{season}.csv.gz", f"{season}_pbp"
        )
        with gzip.open(pbp, "rt") as raw:
            components = pbp_components(csv.DictReader(raw), games)
        for t in teams:
            game, team, week = t["event"], t["team"], t["week"]
            identity = season, game, team
            actual = team_punt(t)
            require(
                games[game] == ({team, t["opponent"]}, week),
                "Team-game and schedule disagree",
            )
            require(
                actual == credit_map[identity]["value"],
                "Disagreement with the Section 81A credit audit",
            )
            ref = refs.get(identity)
            issuable = week >= 6
            require((ref is not None) == issuable, "Different original target identity")
            if issuable:
                require(
                    ref["opponent"] == t["opponent"]
                    and ref["week"] == week
                    and ref["actual"] == actual
                    and ref["latest_feature_week"] == week - 1,
                    "Different original outcome or clock",
                )
                checked_refs.add(identity)
            rows.append(
                dict(
                    season=season,
                    week=week,
                    event=game,
                    team=team,
                    opponent=t["opponent"],
                    actual=actual,
                    original={k: v["point"] for k, v in ref["forecasts"].items()}
                    if ref
                    else None,
                    **components[game, team],
                )
            )
    require(
        set(refs) == checked_refs and len(credit_map) == len(rows),
        "Original source population did not reconcile",
    )
    write_compressed(
        destination,
        dict(
            registration=EXPECTED_REG,
            sources=locks,
            frames=frames,
            rows=sorted(
                rows, key=lambda r: (r["season"], r["week"], r["event"], r["team"])
            ),
        ),
    )
