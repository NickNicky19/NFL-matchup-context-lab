"""Bind two retrospective seasons to credited stats, completed periods and positive offensive use."""

from collections import Counter, defaultdict
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path

from .outcome_repairs_inputs import CREDIT_CODES, YARD_FIELDS, rds_file
from .period_stats import EXTRA, GROUPS, ordered_carries, periods, rating
from .tactical_credits import FIELDS, num, role, team

LOCK = Path(__file__).resolve().parents[1] / "reports/audit4/expanded-inputs.json"
STATS = FIELDS | EXTRA
MAXIMA = {
    "longest_completion": ("pass_cmp", "pass_yd"),
    "longest_rush": ("rush_att", "rush_yd"),
    "longest_reception": ("rec", "rec_yd"),
}


def checked(root):
    spec = json.loads(LOCK.read_bytes())["files"]
    for name, row in spec.items():
        path = root / name
        if path.stat().st_size != row["bytes"] or sha256(path.read_bytes()).hexdigest() != row["sha256"]:
            raise ValueError(f"Expanded target input mismatch {name}")
    return spec


def read_csv(root, name):
    with gzip.open(root / (name + ".csv.gz"), "rt", encoding="utf-8", newline="") as f:
        yield from csv.DictReader(f)


def read_json(root, name):
    return json.loads((root / (name + ".json")).read_bytes())


def unique_index(rows, key):
    out = {}
    for row in rows:
        k = key(row)
        if k in out:
            raise ValueError("Duplicate source identity")
        out[k] = row
    return out


def opportunities(credit_rows):
    plays = defaultdict(lambda: defaultdict(list))
    seen = set()
    for game, play, seq, q, players in credit_rows:
        if (game, play) in seen or q < 1:
            raise ValueError("Repeated play or unqualified period")
        seen.add((game, play))
        for team_id, person, stats in players:
            if not person:
                continue
            for cat, (field, yards) in MAXIMA.items():
                if stats.get(field, 0) == 1:
                    plays[game, team_id, person][cat].append((seq, play, stats.get(yards, 0)))
                elif stats.get(field, 0):
                    raise ValueError("Ambiguous single-play opportunity")
    return plays


def attach_plays(rows, by_person, season):
    checks = Counter()
    for r in rows:
        r["season"] = season
        values = by_person[r["event"], r["team"], r["gsis_id"]]
        r["plays"] = {}
        for cat, seqs in ((k, values[k]) for k in MAXIMA):
            yards = [y for _, _, y in sorted(seqs)]
            if max(yards, default=None) != r[cat]:
                raise ValueError("Maximum diverged from original credited game")
            r["plays"][cat] = yards
            checks["maximum_play_checks"] += 1
        signed = r["plays"]["longest_rush"][:5]
        if r["first_five_qualified"] != (sum(signed) if len(signed) == 5 else None):
            raise ValueError("Ordered five-carry attribution diverged")
        checks["first_five_checks"] += 1
        for field in STATS:
            ps = r["periods"]
            if ps["REG"][field] is not None and (
                ps["H1"][field] + ps["H2"][field] != ps["REG"][field]
                or sum(ps["Q" + str(q)][field] for q in range(1, 5)) != ps["REG"][field]
                or ps["REG"][field] + ps.get("OT", {}).get(field, 0) != ps["FULL"][field]
            ):
                raise ValueError("Quarter, half, regulation or OT credit mismatch")
    return dict(checks)


def schedule(root):
    return unique_index(
        (
            r
            for r in read_csv(root, "games")
            if r["season"] in ("2025", "2026")
            and r["game_type"] == "REG"
            and r["home_score"]
            and r["away_score"]
            and (r["season"] == "2025" or int(r["week"]) <= 12)
        ),
        lambda x: x["game_id"],
    )


def source_2025(root, sched):
    games = {g: r for g, r in sched.items() if r["season"] == "2025"}
    sides = {g: {team(r["home_team"]), team(r["away_team"])} for g, r in games.items()}
    metadata = {}
    sequences = set()
    quarters = defaultdict(set)
    for r in read_csv(root, "play_by_play_2025"):
        game = r["game_id"]
        if game not in games:
            continue
        k, seq, q = (game, int(r["play_id"])), int(r["order_sequence"]), int(r["qtr"])
        if k in metadata or (game, seq) in sequences:
            raise ValueError("Ambiguous play ordering in 2025 official period archive")
        sequences.add((game, seq))
        quarters[game].add(q)
        metadata[k] = (seq, q)
    if any(not {1, 2, 3, 4} <= quarters[g] for g in games):
        raise ValueError("Missing regulation period")
    registry = defaultdict(set)
    pfr_ids = defaultdict(set)
    for r in read_csv(root, "roster_weekly_2025"):
        if r["game_type"] != "REG" or not r["gsis_id"]:
            continue
        wk, t = int(r["week"]), team(r["team"])
        registry[wk, t, r["gsis_id"]].add(role(r["position"]))
        if r["pfr_id"]:
            pfr_ids[wk, t, r["pfr_id"]].add(r["gsis_id"])
    static = defaultdict(set)
    for r in read_csv(root, "players"):
        if r["pfr_id"] and r["gsis_id"]:
            static[r["pfr_id"]].add(r["gsis_id"])
    snap, unbound = {}, 0
    for r in read_csv(root, "snap_counts_2025"):
        g, t = r["game_id"], team(r["team"])
        if g not in games:
            continue
        wk, pid = int(r["week"]), r["pfr_player_id"]
        ids = pfr_ids[wk, t, pid] | static[pid]
        if len(ids) != 1 or not registry[wk, t, next(iter(ids))]:
            unbound += 1
            continue
        k = (g, t, next(iter(ids)))
        if k in snap or sides[g] != {t, team(r["opponent"])}:
            raise ValueError("Ambiguous weekly snap role")
        snap[k] = r
    players = unique_index(
        (r for r in read_csv(root, "stats_player_week_2025") if r["game_id"] in games and r["player_id"]),
        lambda r: (r["game_id"], team(r["team"]), r["player_id"]),
    )
    boxes = unique_index(
        (r for r in read_csv(root, "stats_team_week_2025") if r["game_id"] in games),
        lambda r: (r["game_id"], team(r["team"])),
    )
    for (g, t), row in boxes.items():
        if sides[g] != {t, team(row["opponent_team"])}:
            raise ValueError("Incorrect team-box opponent")
    if len(boxes) != 2 * len(games):
        raise ValueError("Incomplete team-game population")
    codes = defaultdict(list)
    for field, ids in CREDIT_CODES.items():
        for c in ids:
            codes[c].append((field, None if field in YARD_FIELDS else 1))
    for c, l in {
        20: [("sacks_taken", 1), ("sack_yards", None)],
        83: [("def_sacks", 1)],
        84: [("def_sacks", 0.5)],
        29: [("punts", 1)],
        31: [("punts", 1)],
        32: [("punts", 1)],
        2: [("punts_blocked", 1)],
    }.items():
        codes[c].extend(l)
    byplay = defaultdict(lambda: defaultdict(Counter))
    for r in rds_file(root / "play_stats_2025.rds").itertuples(index=False):
        if r.game_id not in games or r.stat_id not in codes:
            continue
        g, t, p = (
            r.game_id,
            team(r.team_abbr),
            r.gsis_player_id if isinstance(r.gsis_player_id, str) else None,
        )
        k = g, int(r.play_id)
        if t not in sides[g] or k not in metadata:
            raise ValueError("Unbound credited game, side or play")
        for field, increment in codes[r.stat_id]:
            byplay[k][t, p][field] += int(r.yards) if increment is None else increment
    is_offense = set(FIELDS) | {"sacks_taken"}
    people, team_totals = defaultdict(Counter), defaultdict(Counter)
    credited_off = set()
    evidence = []
    for (g, pl), rows in sorted(byplay.items()):
        seq, q = metadata[g, pl]
        evidence.append([g, pl, seq, q, [(t, p, s) for (t, p), s in rows.items()]])
        for (t, p), st in rows.items():
            for per in periods(q):
                team_totals[g, t, per].update(st)
                if p:
                    people[g, t, p, per].update(st)
            if p and set(st) & is_offense:
                credited_off.add((g, t, p))
    plays = opportunities(evidence)
    teams, output, checks, mismatches = [], [], Counter(), []
    for (g, t), b in sorted(boxes.items()):
        ok = {}
        for field, column in STATS.items():
            valid = num(b[column]) == team_totals[g, t, "FULL"][field]
            checks["team_" + ("agree" if valid else "mismatch")] += 1
            if not valid:
                mismatches.append([g, t, field, num(b[column]), team_totals[g, t, "FULL"][field]])
            ok[field] = valid
        per = ["Q1", "Q2", "Q3", "Q4", "H1", "H2", "REG", "FULL"] + (["OT"] if max(quarters[g]) > 4 else [])
        w, opp = int(games[g]["week"]), next(s for s in sides[g] if s != t)
        teams.append(
            dict(
                season=2025,
                event=g,
                week=w,
                team=t,
                opponent=opp,
                qualified=ok,
                periods={a: {f: team_totals[g, t, a][f] if ok[f] else None for f in STATS} for a in per},
            )
        )
        # Keep one record per positively observed game, not one record per box appearance.
        participants = {p for gg, tt, p in credited_off if (gg, tt) == (g, t)}
        participants |= {
            p
            for (gg, tt, p), sr in snap.items()
            if (gg, tt) == (g, t) and (num(sr["offense_snaps"]) or 0) > 0
        }
        for p in sorted(participants):
            player = players.get((g, t, p), {})
            sr = snap.get((g, t, p), {})
            if player and sides[g] != {t, team(player["opponent_team"])}:
                raise ValueError("Incorrect player-box opponent")
            roles = {role(s) for s in (player.get("position"), sr.get("position")) if s} or registry[w, t, p]
            if len(roles) != 1 or next(iter(roles)) not in GROUPS:
                checks["excluded_other_or_unbound_role"] += 1
                continue
            valid = {}
            for f, col in STATS.items():
                value = num(player.get(col))
                agree = value is None or value == people[g, t, p, "FULL"][f]
                if value is not None:
                    checks["player_" + ("agree" if agree else "mismatch")] += 1
                valid[f] = ok[f] and agree
            st = {a: {f: people[g, t, p, a][f] if valid[f] else None for f in STATS} for a in per}
            count = [st[a]["pass_yd"] for a in ("H1", "H2")]
            pv = plays[g, t, p]
            output.append(
                dict(
                    season=2025,
                    event=g,
                    week=w,
                    team=t,
                    opponent=opp,
                    gsis_id=p,
                    position=next(iter(roles)),
                    appearance="Positive offensive participation",
                    periods=st,
                    halves_100=sum(v >= 100 for v in count) if None not in count else None,
                    passer_rating=rating(
                        *(st["FULL"][k] for k in ("pass_cmp", "pass_att", "pass_yd", "pass_td", "pass_int"))
                    ),
                    **ordered_carries(pv["longest_rush"]),
                    longest_completion=max((v for _, _, v in pv["longest_completion"]), default=None),
                    longest_reception=max((v for _, _, v in pv["longest_reception"]), default=None),
                )
            )
    checked_plays = attach_plays(output, plays, 2025)
    return (
        output,
        teams,
        dict(
            games=len(games),
            team_sides=len(teams),
            player_games=len(output),
            play_rows=len(metadata),
            unmatched_snap_rows=unbound,
            team_discrepancies=mismatches,
            **checks,
            **checked_plays,
        ),
    )


def sources(root):
    checked(root)
    sched = schedule(root)
    old_players, old_teams, old_checks = source_2025(root, sched)
    players = read_json(root, "period_player_games")
    teams = read_json(root, "period_team_games")
    new_checks = attach_plays(players, opportunities(read_json(root, "period_credit_plays")), 2026)
    for r in teams:
        r["season"] = 2026
    return (
        old_players + players,
        old_teams + teams,
        sched,
        {"2025": old_checks, "2026": dict(player_games=len(players), team_sides=len(teams), **new_checks)},
    )
