"""Summarize signed, ordered rushes and credited catches on explicitly scoped denominators."""

from collections import Counter, defaultdict
from math import ceil

from .reproduce_rates import TEAMS
from .rs_ranks_sources import FAMILIES, RECEIVING, prepare

THRESHOLDS = (20, 30, 40, 50)


def ratio(n, d):
    return n / d if n is not None and d else None


def qtile(values, p):
    return sorted(values)[ceil(len(values) * p) - 1] if values else None


def rank(rows, fields):
    bins = defaultdict(list)
    for row in rows:
        bins[tuple(row.get(k) for k in ("season", "week", "side", "position", "threshold"))].append(row)
    for group in bins.values():
        for field, name in fields:
            scores = sorted(
                (r[field] for r in group if r.get(field) is not None),
                reverse=group[0].get("side") != "defense",
            )
            lookup = {}
            for i, value in enumerate(scores, 1):
                lookup.setdefault(value, i)
            for r in group:
                r[name] = lookup.get(r.get(field))


def per_club(sides, people, groups, roles, team_plays, counters, nonbound):
    players = defaultdict(list)
    for (game, t, p), r in people.items():
        players[game, t, r["position"]].append(r)
    extra = defaultdict(Counter)
    for (game, club, pid), (pos, state) in roles.items():
        extra[game, club][state] += 1
        if pos == "Unknown" and state == "offense":
            extra[game, club]["unresolved_offensive_roles"] += 1
    unbound = defaultdict(Counter)
    for r in nonbound:
        if (r.get("off") or 0) > 0:
            unbound[r["event"], r["team"]][r.get("role") or "Unknown"] += 1
    cases = {"rush": [], "catch": []}
    for (event, club), side in sorted(sides.items()):
        base = dict(event=event, team=club, opponent=side["opponent"], week=int(side["week"]))
        counters[event, club].update(extra[event, club])
        counters[event, club]["unbound_positive_offensive_snap_rows"] = sum(unbound[event, club].values())
        for fam, (n, yards) in FAMILIES.items():
            rows = team_plays.get((event, club, fam), [])
            missing = sum(
                roles.get((event, club, pid), ("Unknown", None))[0] == "Unknown" for *_, pid in rows
            )
            counters[event, club][fam + "_unresolved_role_opportunities"] += missing
            for pos in ("ALL", "RB") if fam == "rush" else ("ALL", *RECEIVING):
                enabled = all(side["qualified"].get(k, False) for k in (n, yards))
                complete_appearances = True
                if pos == "ALL":
                    if fam == "rush":
                        series = [[r[:3] for r in sorted(rows)]]
                    else:
                        catchers = defaultdict(list)
                        for seq, play, yd, pid in rows:
                            catchers[pid].append((seq, play, yd))
                        series = list(catchers.values())
                        complete_appearances = all(r[3] for r in rows)
                else:
                    group = groups.get((event, club, pos, n), {})
                    series = [r[fam] for r in players[event, club, pos]]
                    # The positional box can have a qualified zero even if nobody in the group caught a pass.
                    enabled = (
                        enabled and group.get("actual") is not None and all(s is not None for s in series)
                    )
                    if enabled and group["actual"] != sum(map(len, series)):
                        raise ValueError(
                            "Position-group official opportunities disagree with the exact eligible participants"
                        )
                    complete_appearances = not (
                        extra[event, club]["unresolved_offensive_roles"]
                        or unbound[event, club][pos]
                        or unbound[event, club]["Unknown"]
                    )
                cases[fam].append(
                    dict(
                        base,
                        position=pos,
                        lists=series if enabled else None,
                        appearance_complete=complete_appearances,
                    )
                )
    return cases


def base_counts(records):
    known = [r for r in records if r["lists"] is not None]
    total = len(records)
    return known, dict(
        games=total,
        known_games=len(known),
        unknown_games=total - len(known),
        status=(
            "No completed game in this week"
            if not total
            else "Unknown"
            if not known
            else "Partial coverage"
            if total != len(known)
            else "Descriptive"
        ),
    )


def rush_summary(records):
    known, out = base_counts(records)
    seqs = [sorted(s) for r in known for s in r["lists"]]
    fives = [sum(x[2] for x in s[:5]) for s in seqs if len(s) >= 5]
    partials = [sum(x[2] for x in s) for s in seqs if 0 < len(s) < 5]
    short_n = sum(min(len(s), 5) for s in seqs if len(s) < 5)
    eligible = [s for r in known if r["appearance_complete"] for s in r["lists"]]
    all_yards = sum(fives) + sum(partials)
    out.update(
        appearances=len(seqs) if known else None,
        carries=sum(len(s) for s in seqs) if known else None,
        reached_five=len(fives) if known else None,
        partial_appearances=len(partials) if known else None,
        zero_carry_appearances=sum(not s for s in seqs) if known else None,
        reach_rate=ratio(sum(len(s) >= 5 for s in eligible), len(eligible)),
        rate_eligible_appearances=len(eligible) if known else None,
        qualified_yards=sum(fives) if fives else None,
        mean_qualified_yards=ratio(sum(fives), len(fives)),
        median_qualified_yards=qtile(fives, 0.5),
        qualified_yards_per_carry=ratio(sum(fives), 5 * len(fives)),
        partial_yards=sum(partials) if partials else None,
        partial_carries=short_n if known else None,
        partial_yards_per_carry=ratio(sum(partials), short_n),
        sequence_yards=all_yards if known else None,
        sequence_carries=5 * len(fives) + short_n if known else None,
        sequence_yards_per_game=ratio(all_yards, len(known)),
        sequence_yards_per_carry=ratio(all_yards, 5 * len(fives) + short_n),
    )
    if len(records) == 1 and known and len(seqs) == 1:
        prefix = seqs[0][:5]
        out.update(
            ordered_yards=", ".join(str(x[2]) for x in prefix),
            ordered_play_ids=", ".join(str(x[1]) for x in prefix),
        )
    return out


def catch_summary(records):
    known, out = base_counts(records)
    bygame = [[[v[2] for v in s] for s in r["lists"]] for r in known]
    pooled = [s for g in bygame for s in g]
    player_max = [max(s) for s in pooled if s]
    game_max = [max(y for s in g for y in s) for g in bygame if any(g)]
    denominator = [s for r in known if r["appearance_complete"] for s in r["lists"]]
    catch_count = sum(map(len, pooled))
    longest = dict(
        out,
        receptions=catch_count if known else None,
        appearances=len(pooled) if known else None,
        receiver_games=len(player_max) if known else None,
        zero_reception_appearances=len(pooled) - len(player_max) if known else None,
        games_with_catch=len(game_max) if known else None,
        longest=max(player_max, default=None),
        mean_player_longest=ratio(sum(player_max), len(player_max)),
        median_player_longest=qtile(player_max, 0.5),
        p90_player_longest=qtile(player_max, 0.90),
        mean_game_longest=ratio(sum(game_max), len(game_max)),
        median_game_longest=qtile(game_max, 0.5),
        p90_game_longest=qtile(game_max, 0.90),
        negative_player_maxima=sum(y < 0 for y in player_max) if known else None,
        zero_yard_player_maxima=sum(y == 0 for y in player_max) if known else None,
    )
    if len(known) == len(records) == 1 and game_max:
        longest["tied_longest_play_ids"] = ", ".join(
            str(p) for s in known[0]["lists"] for _, p, y in sorted(s) if y == game_max[0]
        )
    thresholds = []
    for t in THRESHOLDS:
        hits = sum(y >= t for s in pooled for y in s)
        game_hits = sum(y >= t for y in game_max)
        app_hits = sum(any(v[2] >= t for v in s) for s in denominator)
        thresholds.append(
            dict(
                out,
                threshold=t,
                receptions=catch_count if known else None,
                qualifying_receptions=hits if known else None,
                reception_frequency=ratio(hits, catch_count),
                per_game=ratio(hits, len(known)),
                eligible_appearances=len(denominator) if known else None,
                hit_appearances=app_hits if known else None,
                appearance_frequency=ratio(app_hits, len(denominator)),
                hit_games=game_hits if known else None,
                game_frequency=ratio(game_hits, len(known)),
                appearances_with_catch=len(player_max) if known else None,
                hit_receivers=sum(y >= t for y in player_max) if known else None,
                receiver_frequency=ratio(sum(y >= t for y in player_max), len(player_max)),
            )
        )
    return longest, thresholds


def aggregate(inputs, season):
    sides, people, groups, roles, team_plays, counters = prepare(inputs, season)
    club_cases = per_club(
        sides, people, groups, roles, team_plays, counters, inputs.get("unbound_snaps", [])
    )
    result = defaultdict(list)
    weeks = sorted({r["week"] for r in sides.values()})
    for family, lookup in (("rush", "rush_five"), ("catch", "reception_long")):
        subjects = defaultdict(list)
        for r in people.values():
            if family not in r:
                continue
            rec = dict(r, lists=None if r[family] is None else [r[family]], appearance_complete=True)
            for week in (0, r["week"]):
                subjects["players", week, r["gsis_id"], r["position"], "player"].append(rec)
        for r in club_cases[family]:
            for week in (0, r["week"]):
                for side, subject in (("offense", r["team"]), ("defense", r["opponent"])):
                    subjects["teams", week, subject, r["position"], side].append(r)
        for w in [0, *weeks]:
            for t in TEAMS:
                for pos in ("ALL", "RB") if family == "rush" else ("ALL", *RECEIVING):
                    for side in ("offense", "defense"):
                        subjects["teams", w, t, pos, side]
        for (kind, w, subject, pos, side), rg in sorted(subjects.items()):
            common = dict(season=season, week=w, position=pos, side=side)
            if kind == "players":
                clubs = sorted({r["team"] for r in rg})
                common.update(
                    gsis_id=subject,
                    player=rg[-1]["player"],
                    team=clubs[0] if len(clubs) == 1 else "Multiple teams",
                    teams=", ".join(clubs),
                )
            else:
                common.update(team=subject)
            if w and rg:
                if len(rg) != 1:
                    raise ValueError("More than one game per team/player-week identity")
                common.update(
                    event=rg[0]["event"], opponent=rg[0]["team" if side == "defense" else "opponent"]
                )
            if family == "rush":
                summary = rush_summary(rg)
                if not w:
                    for field in ("ordered_yards", "ordered_play_ids"):
                        summary.pop(field, None)
                result[lookup + "_" + kind].append(common | summary)
            else:
                mx, cuts = catch_summary(rg)
                if not w:
                    mx.pop("tied_longest_play_ids", None)
                result[lookup + "_" + kind].append(common | mx)
                result["reception_threshold_" + kind].extend(common | v for v in cuts)
    for k, rows in result.items():
        if k.startswith("rush"):
            rank(
                rows,
                (
                    ("mean_qualified_yards", "rank"),
                    ("sequence_yards_per_game", "per_game_rank"),
                    ("reach_rate", "reach_rank"),
                    ("sequence_yards_per_carry", "per_carry_rank"),
                ),
            )
        elif k.startswith("reception_long"):
            rank(
                rows,
                (
                    ("mean_player_longest", "rank"),
                    ("mean_game_longest", "team_max_rank"),
                    ("longest", "maximum_rank"),
                ),
            )
        else:
            rank(
                rows,
                (
                    ("reception_frequency", "rank"),
                    ("game_frequency", "game_rate_rank"),
                    ("per_game", "per_game_rank"),
                    ("qualifying_receptions", "count_rank"),
                ),
            )
    for week in [0, *weeks]:
        partial = [key for key, r in sides.items() if not week or r["week"] == week]
        c = Counter()
        for side in partial:
            c.update(counters[side])
        for key in (
            "rush_lateral_only_credits",
            "rush_lateral_only_yards",
            "catch_lateral_only_credits",
            "catch_lateral_only_yards",
            "rush_missing_player_opportunities",
            "catch_missing_player_opportunities",
            "rush_unresolved_role_opportunities",
            "catch_unresolved_role_opportunities",
        ):
            c.setdefault(key, 0)
        result["sequence_coverage"].append(
            dict(
                season=season,
                week=week,
                games=len(partial) // 2,
                role_census_supplied="sequence_personnel" in inputs,
                unbound_snap_census_supplied="unbound_snaps" in inputs,
                verified_dnp=None,
                **c,
            )
        )
    return dict(result)
