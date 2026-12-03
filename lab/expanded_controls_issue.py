"""Issue or reopen a separately timed Week 13 frozen statistical research comparison."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import gzip
from hashlib import sha256
import json
from pathlib import Path
from urllib.request import Request, urlopen

from . import expanded_controls as model
from . import expanded_controls_sources as src
from .evaluate import instant

ROOT = model.ROOT
ADD = "a39a90da93430bea987ac3d0dbfddd2ba02809f8"
ADD_SHA = "e279fde233d002c9aaadb4478705f84f19f600d65186e008ea47b3dc97b7404a"
PRED = "8ca7917d6c61c3bc417a682538b6d42e8011fb1a"
PARENT = ROOT / "evidence-public/play-distribution/2026-w13-v1.json"
PARENT_SHA = "cb8be32169c693a20fcca24a4c75c076525c6bf271e684e6c975248489c03e91"
REL = Path("reports/audit4/expanded-w13-issue.json")


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def witness():
    u = (
        "https://raw.githubusercontent.com/NickNicky19/NFL-matchup-context-lab/"
        + PRED
        + "/reports/audit4/support-w13-issue.json"
    )
    with urlopen(
        Request(u, headers={"User-Agent": "NFL Lab expanded-control origin readback"}), timeout=30
    ) as response:
        body = response.read()
    if body != (ROOT / "reports/audit4/support-w13-issue.json").read_bytes():
        raise ValueError("Earlier GitHub pregame witness differs")
    return dict(
        url=u,
        source_commit=PRED,
        sha256=sha256(body).hexdigest(),
        observed_at=datetime.now(timezone.utc).isoformat(),
    )


def schedule(inputs):
    payload = PARENT.read_bytes()
    if sha256(payload).hexdigest() != PARENT_SHA:
        raise ValueError("Original schedule reference changed")
    source = json.loads(payload)
    games = {}
    for r in source["team_forecasts"]:
        key = r["nflverse_game"]
        record = dict(
            event=key, espn=r["event"], kickoff=r["kickoff"], teams=sorted([r["team"], r["opponent"]])
        )
        if record != games.setdefault(key, record):
            raise ValueError("Earlier frozen side conflict")
    official = {}
    for r in src.read_csv(inputs, "games"):
        if r["season"] == "2026" and r["game_type"] == "REG" and int(r["week"]) == 13:
            if r["home_score"] or r["away_score"]:
                raise ValueError("Final score in original pregame schedule")
            official[r["game_id"]] = (r["espn"], sorted((src.team(r["home_team"]), src.team(r["away_team"]))))
    if (
        len(games) != 14
        or {g: (v["espn"], v["teams"]) for g, v in games.items()} != official
        or len({t for r in games.values() for t in r["teams"]}) != 28
    ):
        raise ValueError("Mismatched Week 13 games")
    return games


def forecast_rows(players, teams, games, *, old_counts=None, earlier_pools=None):
    if any(r["season"] > 2026 or r["season"] == 2026 and r["week"] >= 13 for r in players + teams):
        raise ValueError("Future information in frozen features")
    earlier = [p for p in players if p["season"] == 2026]
    tg = [t for t in teams if t["season"] == 2026 and model.team_punt(t) is not None]
    league = {r: model.role_state([p for p in earlier if p["position"] == r]) for r in model.CATS}
    if old_counts is None:
        old_qb = model.half_law(
            [r for r in players if r["season"] == 2025 and r["position"] == "QB"], (1, 1, 1)
        )
    else:
        old_qb = [(v + 1) / (sum(old_counts) + 3) for v in old_counts]
    sides = {
        t: (g, next(o for o in rec["teams"] if o != t)) for g, rec in games.items() for t in rec["teams"]
    }
    for t, role, pid, prior in model.allowed_targets(13, earlier, sides):
        g, o = sides[t]
        hist = prior[-8:]
        keys = dict(
            season=2026,
            week=13,
            event=g,
            espn=games[g]["espn"],
            team=t,
            opponent=o,
            player=pid,
            role=role,
            latest_feature_week=12,
            prior_player_events=[r["event"] for r in hist],
        )
        pool = None if earlier_pools is None else earlier_pools[t, role, pid]
        rules = model.player_predictions(13, hist, role, league[role], old_qb, historical_pool=pool)
        for target in model.CATS[role]:
            yield dict(keys, target=target, period="GAME", forecasts=rules.get(target, {}))
        periods = model.period_predictions(hist, role, league[role])
        for target in model.PERIOD_FIELDS[role]:
            for per in (*model.QTR, "H1", "H2", "REG", "FULL", "OT"):
                yield dict(keys, target=target, period=per, forecasts=periods.get((target, per), {}))
    for team, (g, opp) in sorted(sides.items()):
        own, defense = [r for r in tg if r["team"] == team], [r for r in tg if r["opponent"] == opp]
        forecasts = {}
        if min(len(own), len(defense)) >= 3:
            a = model.mean(model.team_punt(r) for r in own)
            b = model.mean(model.team_punt(r) for r in defense)
            forecasts = {
                "team_history": model.point(a),
                "offense_defense_mixture": model.point((a + b) / 2),
                "league_history": model.point(model.mean(model.team_punt(r) for r in tg)),
            }
        yield dict(
            season=2026,
            week=13,
            event=g,
            espn=games[g]["espn"],
            team=team,
            opponent=opp,
            player=None,
            role="team",
            latest_feature_week=12,
            prior_player_events=None,
            target="punts",
            period="GAME",
            forecasts=forecasts,
        )


def case_key(r):
    return [r[k] for k in ("season", "week", "event", "team", "player", "role", "target", "period")]


def pack(rows, games, clock, prior_readback):
    if (
        not instant(prior_readback["observed_at"])
        <= instant(clock)
        < min(instant(r["kickoff"]) for r in games.values())
    ):
        raise ValueError("Late or inconsistent original issuance")
    if (
        prior_readback["source_commit"] != PRED
        or sha256((ROOT / "reports/audit4/support-w13-issue.json").read_bytes()).hexdigest()
        != prior_readback["sha256"]
    ):
        raise ValueError("Incorrect older independent witness")
    ids, raw_hash, id_hash = set(), sha256(), sha256()
    counts, available, arms = Counter(), Counter(), Counter()
    for r in rows:
        key = tuple(case_key(r))
        if key in ids or "actual" in r or "outcome_state" in r:
            raise ValueError("Duplicate or outcome-bearing issue")
        ids.add(key)
        b = r["forecasts"]
        group = r["target"] + "." + r["period"]
        if (
            r["espn"] != games[r["event"]]["espn"]
            or sorted([r["team"], r["opponent"]]) != games[r["event"]]["teams"]
        ):
            raise ValueError("Forecast schedule identity mismatch")
        id_hash.update(canonical(key))
        raw_hash.update(canonical(r))
        counts[group] += 1
        available[group] += any(v is not None for v in b.values())
        for arm, pred in b.items():
            if pred is not None:
                arms[arm] += 1
    return dict(
        schema="expanded-controls-W13-issue/1",
        season=2026,
        week=13,
        registration=model.REGISTRATION_COMMIT,
        registration_sha256=model.REGISTERED,
        operational_addendum=ADD,
        addendum_sha256=ADD_SHA,
        source_lock_sha256=sha256(src.LOCK.read_bytes()).hexdigest(),
        parent_schedule_sha256=PARENT_SHA,
        previous_github_readback=prior_readback,
        cutoff_utc=clock,
        issued_utc=clock,
        games=sorted(games.values(), key=lambda r: r["event"]),
        first_kickoff=min((r["kickoff"] for r in games.values()), key=instant),
        case_keys_sha256=id_hash.hexdigest(),
        case_ndjson_sha256=raw_hash.hexdigest(),
        case_records=len(ids),
        supported_cases=sum(available.values()),
        abstentions=sum(counts.values()) - sum(available.values()),
        available_arm_predictions=sum(arms.values()),
        distinct_players=len({r["player"] for r in rows if r["player"] is not None}),
        by_target_period={
            k: dict(eligible=n, supported=available[k], abstained=n - available[k])
            for k, n in sorted(counts.items())
        },
        available_by_model=dict(sorted(arms.items())),
        scope="Independent late pregame statistical research; original outcomes, action and venue settlement pending",
    )


def check_protocol():
    a = ROOT / "docs/registrations/expanded-fixed-controls-w13-issue-v1.json"
    if (
        sha256(a.read_bytes()).hexdigest() != ADD_SHA
        or sha256(model.REG.read_bytes()).hexdigest() != model.REGISTERED
    ):
        raise ValueError("Forecast issue registration differs")


def validate_file(path, public):
    with gzip.open(path, "rt") as inp:
        rows = [json.loads(line) for line in inp]
    games = {r["event"]: r for r in public["games"]}
    if pack(rows, games, public["issued_utc"], public["previous_github_readback"]) != public:
        raise ValueError("Expanded pregame receipt, memberships or forecast values differ")
    return rows


def build(inputs, private_file, public_file, create=False):
    check_protocol()
    if create and (private_file.exists() or public_file.exists()):
        raise ValueError("Expanded issue already exists")
    if private_file.resolve().is_relative_to(ROOT):
        raise ValueError("Use an owner-only directory for the forecast body")
    players, teams, _, _ = src.sources(inputs)
    games = schedule(inputs)
    rows = sorted(
        forecast_rows(players, teams, games),
        key=lambda r: (r["event"], r["team"], r["player"] or "", r["target"], r["period"]),
    )
    if create:
        observed = witness()
        clock = datetime.now(timezone.utc).isoformat()
        report = pack(rows, games, clock, observed)
        with private_file.open("xb") as f:
            with gzip.GzipFile(filename="", fileobj=f, mode="wb", mtime=0) as out:
                for r in rows:
                    out.write(canonical(r))
        with public_file.open("xb") as f:
            f.write(canonical(report))
    else:
        report = json.loads(public_file.read_bytes())
        if pack(rows, games, report["issued_utc"], report["previous_github_readback"]) != report:
            raise ValueError("Cold pregame replay changed issue")
    validate_file(private_file, report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", required=True, type=Path)
    parser.add_argument("--private-file", required=True, type=Path)
    parser.add_argument("--public-file", type=Path, default=ROOT / REL)
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    r = build(args.inputs, args.private_file, args.public_file, args.create)
    print(
        json.dumps(
            {
                k: r[k]
                for k in (
                    "issued_utc",
                    "first_kickoff",
                    "case_records",
                    "supported_cases",
                    "abstentions",
                    "available_arm_predictions",
                    "distinct_players",
                    "case_ndjson_sha256",
                )
            }
        )
    )
