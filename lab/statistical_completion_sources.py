"""Project only final scoreboard, event roster and targeted NFL receiving-stat assertions."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import gzip
from hashlib import sha256
import csv
import json
from pathlib import Path
import re
import time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from .reproduce_rates import team_code
from .tactical_inputs import put


CLUB = dict(
    zip(
        "ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LAC LAR LV MIA MIN NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS".split(),
        "cardinals falcons ravens bills panthers bears bengals browns cowboys broncos lions packers texans colts jaguars chiefs chargers rams raiders dolphins vikings patriots saints giants jets eagles steelers seahawks 49ers buccaneers titans commanders".split(),
        strict=True,
    )
)
CORE = "https://sports.core.api.espn.com/v2/sports/football/leagues/nfl"
SITE = "https://site.api.espn.com/apis/site/v2/sports/football/nfl"


def digest(body):
    return sha256(body).hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def load_url(url, directory, name):
    directory.mkdir(parents=True, exist_ok=True)
    receipt = directory / (name + ".receipt.json")
    dest = directory / name
    if dest.exists() and receipt.exists():
        meta = read(receipt)
        body = dest.read_bytes()
        if meta["url"] != url or meta["sha256"] != digest(body):
            raise ValueError("Retained source binding changed")
        return body, meta
    for attempt in range(3):
        try:
            request = Request(
                url, headers={"User-Agent": "NFL Matchup and Context Lab public source verification"}
            )
            with urlopen(request, timeout=25) as resp:
                body = resp.read()
                meta = dict(
                    url=url,
                    observed=dt.datetime.now(dt.timezone.utc).isoformat(),
                    updated_at=resp.headers.get("Last-Modified"),
                    response_date=resp.headers.get("Date"),
                    final_url=resp.url,
                    sha256=digest(body),
                    bytes=len(body),
                )
            if not body or resp.status != 200:
                raise ValueError("Empty source or unsuccessful status")
            dest.write_bytes(body)
            put(receipt, meta)
            time.sleep(0.35)
            return body, meta
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2**attempt)


def roster_rows(body, event, team_id):
    d = json.loads(body)
    competition = f"/events/{event}/competitions/{event}"
    team = f"/seasons/2026/teams/{team_id}"
    if (
        urlsplit(d["competition"]["$ref"]).path.split("/nfl")[-1] != competition
        or urlsplit(d["team"]["$ref"]).path.split("/nfl")[-1] != team
    ):
        raise ValueError("Unbound ESPN event/side")
    result = {}
    for a in d["entries"]:
        pid = str(a["playerId"])
        stat = urlsplit(a.get("statistics", {}).get("$ref", "")).path
        if (
            pid in result
            or a["period"] != 0
            or type(a.get("valid")) is not bool
            or type(a.get("didNotPlay")) is not bool
            or type(a.get("starter")) is not bool
            or not urlsplit(a["athlete"]["$ref"]).path.endswith("/athletes/" + pid)
            or (stat and not stat.endswith(f"{competition}/competitors/{team_id}/roster/{pid}/statistics/0"))
        ):
            raise ValueError("Ambiguous ESPN roster member")
        position = urlsplit(a["position"]["$ref"]).path.split("/")[-1] if a.get("position") else None
        result[pid] = dict(
            did_not_play=a["didNotPlay"],
            valid=a["valid"],
            starter=a["starter"],
            position=position,
            jersey=a.get("jersey"),
            label=a.get("displayName"),
        )
    return result


def league_box(body, home, away, slug):
    script = []
    for z in re.findall(r"<script[^>]*>(.*?)</script>", body.decode(), re.S):
        pre = "self.__next_f.push("
        if z.startswith(pre):
            value = json.JSONDecoder().raw_decode(z[len(pre) :])[0]
            if len(value) > 1 and isinstance(value[1], str):
                script.append(value[1])
    payload = "".join(script)
    if f'"slug":"{slug}"' not in payload:
        raise ValueError("Unexpected NFL event slug")
    results = {}
    for m in re.finditer(r'\{"table":\{"columns":', payload):
        table = json.JSONDecoder().raw_decode(payload[m.start() :])[0]
        title = table.get("title", "")
        if not title.endswith(" RECEIVING"):
            continue
        side = team_code(title.split()[0])
        if side not in (home, away):
            continue
        t = table["table"]
        names = [c["title"] for c in t["columns"]]
        if not {"PLAYER", "REC", "YDS", "TGTS"} <= set(names):
            raise ValueError("Changed NFL receiving schema")
        value = []
        for row in t["rows"]:
            text = {k: v.get("text") for k, v in zip(names, row, strict=True)}
            value.append(
                dict(
                    label=text["PLAYER"],
                    image_token=row[names.index("PLAYER")].get("image", "").split("/")[-1],
                    rec=text["REC"],
                    rec_yd=text["YDS"],
                    rec_tgt=text["TGTS"],
                )
            )
        if side in results and results[side] != value:
            raise ValueError("Inconsistent duplicated NFL table")
        results[side] = value
    if set(results) != {home, away}:
        raise ValueError("Incomplete NFL receiving box")
    return results


def collect(previous, external, dest, bios):
    raw = dest.parent / "source-cache"
    dest.mkdir(parents=True, exist_ok=True)
    with gzip.open(external / "games.csv.gz", "rt") as f:
        games = {
            r["game_id"]: r
            for r in csv.DictReader(f)
            if r["season"] == "2026" and r["game_type"] == "REG" and int(r["week"]) <= 12
        }
    by_espn = {g["espn"]: g for g in games.values()}
    provider = [r for r in read(previous / "result/provider_cases.json") if r["grade"] in ("unknown", "dnp")]
    defense = [
        r for r in read(previous / "supplement-ranks/rank-support-cases.json") if r["qualified"] is None
    ]
    role = read(previous / "supplement-ranks/rank-support-role-claims.json")
    targets = [
        r
        for r in read(previous / "result/period_independent_assertions.json")
        if r["state"] == "Disagreement"
    ]
    from .tactical_run import verified_archives

    archive = verified_archives(previous / "website")
    sides = set()
    for r in provider:
        e = str(r["event"])
        v = archive.get((r["week"], e, r["player_id"]))
        sides.update(
            (e, team_code(t)) for t in ((v[0],) if v else (by_espn[e]["home_team"], by_espn[e]["away_team"]))
        )
    sides.update((str(r["event"]), r["team"]) for r in defense)
    sides.update((games[r["event"]]["espn"], r["team"]) for r in role if not r["confirmed"])
    meta = {}
    final = {}
    for week in range(1, 13):
        key = f"scores-w{week:02}"
        url = f"{SITE}/scoreboard?dates=2026&seasontype=2&week={week}&limit=80"
        body, meta[key] = load_url(url, raw, key)
        for event in json.loads(body)["events"]:
            e = str(event["id"])
            comp = event["competitions"][0]
            if e not in by_espn or int(event["week"]["number"]) != week:
                continue
            if str(comp["id"]) != e or not comp["status"]["type"]["completed"]:
                continue
            g = by_espn[e]
            info = {}
            for side in comp["competitors"]:
                t = team_code(side["team"]["abbreviation"])
                kind = side["homeAway"]
                if t != team_code(g[kind + "_team"]) or int(side["score"]) != int(g[kind + "_score"]):
                    raise ValueError("Final score or event is inconsistent")
                info[t] = str(side["id"])
            if len(info) != 2:
                raise ValueError("Incomplete final scoreboard")
            final[e] = dict(
                teams=info,
                status=comp["status"]["type"]["name"],
                kickoff=comp["date"],
                source=key,
                game=g["game_id"],
            )
    if any(e not in final for e, t in sides):
        raise ValueError("Missing final competition qualification")
    url = f"{CORE}/positions?limit=100"
    body, meta["positions"] = load_url(url, raw, "positions")

    # Position enumeration has link-only entries. Resolve only position IDs observed in the final roster.
    def one(pair):
        e, t = pair
        team_id = final[e]["teams"][t]
        key = f"roster-{e}-{team_id}"
        url = f"{CORE}/events/{e}/competitions/{e}/competitors/{team_id}/roster?limit=150"
        try:
            b, receipt = load_url(url, raw, key)
            return key, receipt, dict(event=e, team=t, source=key, members=roster_rows(b, e, team_id))
        except (ValueError, KeyError) as exc:
            return (
                key,
                read(raw / (key + ".receipt.json")),
                dict(event=e, team=t, source=key, members={}, excluded=str(exc)),
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        rosters = list(pool.map(one, sorted(sides)))
    pos = set()
    for key, r, value in rosters:
        meta[key] = r
        pos.update(v["position"] for v in value["members"].values() if v["position"])
    positions = {}
    for k in sorted(pos):
        key = "position-" + k
        b, meta[key] = load_url(f"{CORE}/positions/{k}", raw, key)
        d = json.loads(b)
        if str(d["id"]) != k:
            raise ValueError("Incorrect ESPN position")
        positions[k] = d.get("abbreviation")
    league = {}
    for event in sorted({q["event"] for q in targets}):
        g = games[event]
        h = team_code(g["home_team"])
        a = team_code(g["away_team"])
        slug = f"{CLUB[a]}-at-{CLUB[h]}-2026-reg-{int(g['week'])}"
        key = "nfl-" + event
        b, meta[key] = load_url("https://www.nfl.com/games/" + slug, raw, key)
        league[event] = dict(teams=league_box(b, h, a, slug), source=key)
    from .tactical_inputs import ROOT

    spec = read(ROOT / "registry/repair-inputs.json")["inputs"]["sleeper-players.json"]
    body = bios.read_bytes()
    if len(body) != spec["bytes"] or digest(body) != spec["sha256"]:
        raise ValueError("Unpinned Sleeper identities")
    meta["sleeper-identities"] = spec
    live = json.loads(body)
    known = {str(r["player_id"]) for r in provider + defense}
    keys = (
        "player_id",
        "first_name",
        "last_name",
        "full_name",
        "birth_date",
        "college",
        "weight",
        "height",
        "gsis_id",
        "espn_id",
        "rotowire_id",
        "sportradar_id",
        "fantasy_data_id",
        "yahoo_id",
    )
    bio_projection = {i: {k: live[i].get(k) for k in keys} for i in sorted(known) if i in live}
    for name, data in (
        ("final-events", final),
        ("rosters", [v for _, _, v in rosters]),
        ("position-types", positions),
        ("target-boxes", league),
        ("sleeper-bios", bio_projection),
    ):
        put(dest / (name + ".json"), data)
    put(
        dest / "input-receipts.json",
        dict(
            sources=meta,
            projection_sha256={
                p.name: digest(p.read_bytes())
                for p in sorted(dest.glob("*.json"))
                if p.name != "input-receipts.json"
            },
        ),
    )
    return len(final), len(rosters), len(league)


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    for k in ("previous", "external", "dest", "bios"):
        a.add_argument("--" + k, required=True, type=Path)
    print(collect(**vars(a.parse_args())))
