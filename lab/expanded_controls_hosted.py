"""Reopen the signed private Week 13 forecasts using public pregame history only, in memory."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from . import expanded_controls as model, expanded_controls_issue as issue
from . import expanded_controls_sources as src
from .outcome_repairs_inputs import CREDIT_CODES, YARD_FIELDS, rds_file
from . import tactical_inputs

BASE = "820ea95885c53cb35ffe8e3cce0bc2a408a37976"
PERIOD_SHA = "63b95e39386b9dc38df69e4e6734c9b813dd0aa5903ff9fe8979a59c8aacd86d"
CONTROL = Path("reports/audit4/expanded-earlier-controls.json")
ROLES = dict(QB="longest_completion", RB="longest_rush", WR="longest_reception", TE="longest_reception")


def snapshot(root, path, digest):
    f = root / path
    if f.exists() and sha256(f.read_bytes()).hexdigest() == digest:
        data = f.read_bytes()
    else:
        data = subprocess.check_output(["git", "-C", str(root), "show", f"{BASE}:{path}"])
    if sha256(data).hexdigest() != digest:
        raise ValueError("Public historical pregame partition digest differs")
    return json.loads(data)


def earlier(root):
    ix = snapshot(root, "site/data/periods/index.json", PERIOD_SHA)
    loaded = {}
    for dataset in ix["datasets"]:
        if dataset["id"] in ("period_players", "expanded_player_stats", "special_team_games"):
            rows = []
            for part in dataset["partitions"]:
                d = snapshot(root, "site/data/periods/" + part["path"], part["sha256"])
                chunk = d if isinstance(d, list) else d["rows"]
                if len(chunk) != part["rows"]:
                    raise ValueError("Invalid historical partition count")
                rows.extend(chunk)
            loaded[dataset["id"]] = rows
    players = loaded["expanded_player_stats"]
    groups = src.unique_index(players, lambda r: (r["event"], r["team"], r["gsis_id"]))
    for r in players:
        r["periods"] = {}
    for period in loaded["period_players"]:
        k = period["event"], period["team"], period["gsis_id"]
        if period["period"] in groups[k]["periods"]:
            raise ValueError("Repeated historical player period")
        groups[k]["periods"][period["period"]] = period
    for r in players:
        full = r["periods"]["FULL"]
        if r["interception_rate"] is not None:
            n = round(r["interception_rate"] * full["pass_att"])
            if round(n / full["pass_att"], 5) != r["interception_rate"]:
                raise ValueError("Ambiguous public interception count")
            full["pass_int"] = n
        else:
            full["pass_int"] = 0 if full["pass_att"] == 0 else None
    teams = [
        dict(
            season=r["season"],
            week=r["week"],
            event=r["event"],
            team=r["team"],
            opponent=r["opponent"],
            qualified={"punts": r["punts"] is not None},
            periods={"FULL": {"punts": r["punts"]}},
        )
        for r in loaded["special_team_games"]
        if r["period"] == "FULL"
    ]
    if (
        len(players) != 4209
        or len(teams) != 358
        or any(r["season"] != 2026 or r["week"] > 12 for r in players + teams)
    ):
        raise ValueError("Wrong pregame history edition")
    return players, teams


def make_controls(root, rds, counts):
    spec = tactical_inputs.REVISIONS["play_stats_2026.rds"]
    if sha256(rds.read_bytes()).hexdigest() != spec["sha256"]:
        raise ValueError("Wrong source credit SHA")
    if len(counts) != 3 or min(counts) < 0:
        raise ValueError("Wrong prior-season halftime counts")
    frame = rds_file(rds)
    fields = defaultdict(list)
    for field, codes in CREDIT_CODES.items():
        for code in codes:
            fields[code].append(field)
    pooled = defaultdict(Counter)
    for play in frame.itertuples(index=False):
        if not isinstance(play.gsis_player_id, str) or play.stat_id not in fields:
            continue
        k = play.game_id, src.team(play.team_abbr), play.gsis_player_id, int(play.play_id)
        for field in fields[play.stat_id]:
            pooled[k][field] += int(play.yards) if field in YARD_FIELDS else 1
    games = defaultdict(lambda: defaultdict(list))
    for (event, team, p, _), data in pooled.items():
        for cat, (count, yards) in src.MAXIMA.items():
            if data[count] > 1:
                raise ValueError("Repeated credited opportunity")
            if data[count]:
                games[team, p, event][cat].append(data[yards])
    players, _ = earlier(root)
    groups = defaultdict(list)
    for r in players:
        groups[r["team"], r["position"], r["gsis_id"]].append(r)
    derivatives = []
    for (team, role, player), rows in sorted(groups.items()):
        if len(rows) < 3:
            continue
        hist = sorted(rows, key=lambda r: (r["week"], r["event"]))[-8:]
        cat = ROLES[role]
        values = [games[team, player, r["event"]][cat] for r in hist]
        counts_check = [r["periods"]["FULL"][src.MAXIMA[cat][0]] for r in hist]
        if [len(v) for v in values] != counts_check or [max(v, default=None) for v in values] != [
            r[cat] for r in hist
        ]:
            raise ValueError("Public positive opportunity counts or maximum player credit differs")
        acts = sum(bool(v) for v in values)
        control = dict(
            team=team,
            role=role,
            player=player,
            prior_games_sha256=sha256(issue.canonical([r["event"] for r in hist])).hexdigest(),
        )
        if acts >= 3 and sum(map(len, values)) >= 10:
            control["signed_yard_frequencies"] = sorted(Counter(x for v in values for x in v).items())
        reached = [v for r, v in zip(hist, values, strict=True) if r["first_five_qualified"] is not None]
        if role == "RB" and len(reached) >= 3:
            control["qualified_carry_pool"] = [sum(sum(v) for v in reached), sum(map(len, reached))]
        derivatives.append(control)
    return dict(
        schema="earlier-player-opportunity-frequencies/1",
        season=2026,
        through_week=12,
        history_commit=BASE,
        source_rds=spec["sha256"],
        source_url=spec["url"],
        source_asset_id=spec["asset_id"],
        history_index_sha256=PERIOD_SHA,
        earlier_2025_qb_halves_counts=counts,
        definition="Historical per-player/role/team last eight positive-offense games. Signed yard frequencies require at least three positive-opportunity games and ten individual opportunities. Five-carry pool requires three games reaching five carries. No future event, quote, outcome or individual play sequence is present.",
        attribution="nflverse and NFL GSIS official individual credits; public derived earlier statistics only",
        groups=derivatives,
    )


def rebuild(root, public):
    players, teams = earlier(root)
    controls = json.loads((root / CONTROL).read_bytes())
    if (
        controls["history_index_sha256"] != PERIOD_SHA
        or controls["source_rds"] != tactical_inputs.REVISIONS["play_stats_2026.rds"]["sha256"]
    ):
        raise ValueError("Unbound public ensemble of earlier controls")
    pool = src.unique_index(controls["groups"], lambda r: (r["team"], r["role"], r["player"]))
    sides = {r["event"]: r for r in public["games"]}
    for t, role, person, history in model.allowed_targets(
        13, players, {k for v in sides.values() for k in v["teams"]}
    ):
        events = [r["event"] for r in history[-8:]]
        if sha256(issue.canonical(events)).hexdigest() != pool[t, role, person]["prior_games_sha256"]:
            raise ValueError("Earlier game assignments diverged")
    rows = sorted(
        issue.forecast_rows(
            players, teams, sides, old_counts=controls["earlier_2025_qb_halves_counts"], earlier_pools=pool
        ),
        key=lambda r: (r["event"], r["team"], r["player"] or "", r["target"], r["period"]),
    )
    if issue.pack(rows, sides, public["issued_utc"], public["previous_github_readback"]) != public:
        raise ValueError("Public reconstruction disagrees with the source-bound pregame issue")
    return rows


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--from-rds", type=Path)
    cli.add_argument("--owner-inputs", type=Path)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    if args.from_rds:
        if not args.owner_inputs or not args.out:
            cli.error("Supply the locked earlier-season inputs and output path")
        src.checked(args.owner_inputs)
        old, _, _ = src.source_2025(args.owner_inputs, src.schedule(args.owner_inputs))
        c = Counter(r["halves_100"] for r in old if r["position"] == "QB")
        model.dump(args.out, make_controls(model.ROOT, args.from_rds, [c[i] for i in range(3)]))
    else:
        p = json.loads((model.ROOT / issue.REL).read_bytes())
        rows = rebuild(model.ROOT, p)
        print(
            json.dumps(
                dict(
                    keys=len(rows),
                    identical_original_sha256=p["case_ndjson_sha256"],
                    private_case_bytes_published=0,
                )
            )
        )
