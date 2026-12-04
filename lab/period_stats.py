"""Credited player and team period statistics. No parsing of human play descriptions."""

from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import argparse
import json

from . import tactical_inputs as src
from .outcome_repairs_inputs import rds_file
from .tactical_credits import Ledger, DEN, FIELDS, divide, num, team
from .tactical_plays import depth, gapside, flag

PERIODS = ("Q1", "Q2", "Q3", "Q4", "H1", "H2", "REG", "OT", "FULL")
EXTRA = {
    "sacks_taken": "sacks_suffered",
    "sack_yards": "sack_yards_lost",
    "def_sacks": "def_sacks",
    "punts": "pt_att",
    "punts_blocked": "pt_blocked",
}
GROUPS = {
    "QB": ("pass_yd", "pass_att", "pass_cmp", "pass_td", "pass_int", "sacks_taken", "rush_yd", "rush_att"),
    "RB": ("rush_yd", "rush_att", "rush_td", "rec", "rec_tgt", "rec_yd"),
    "WR": ("rec", "rec_tgt", "rec_yd", "rec_td"),
    "TE": ("rec", "rec_tgt", "rec_yd", "rec_td"),
}
PER_DEN = {
    **DEN,
    "rush_td": "rush_att",
    "rec_td": "rec_tgt",
    "sacks_taken": "dropback_credit",
    "rec_tgt": "team_target",
    "pass_att": None,
    "rush_att": None,
}
EXCLUSIVE = (
    "pass_play",
    "sack_play",
    "scramble_play",
    "other_rush",
    "spike_play",
    "kneel_play",
    "other_scrimmage",
)


RATING_RETAINED_V1 = "nfl-passer-rating-decimal-half-up-v1"
RATING_EXACT_V2 = "nfl-passer-rating-rational-half-up-v2"


def rating_exact_v2(c, a, y, td, i):
    """Grade the registered four-component statistic with an exact rational half-up tie.

    Each component is represented over 8 × official attempts until its bound
    has been applied. Publishing to one decimal is the only rounding operation.
    """
    if any(x is None for x in (c, a, y, td, i)) or a <= 0:
        return None
    if not 0 <= c <= a or not 0 <= td <= c or not 0 <= i <= a or c + i > a:
        raise ValueError("Inconsistent credited passing components")
    numerators = (40*c - 12*a, 2*(y - 3*a), 160*td, 19*a - 200*i)
    bounded_sum = sum(min(19*a, max(0, numerator)) for numerator in numerators)
    denominator = 48*a
    return (2000*bounded_sum + denominator) // (2*denominator) / 10


def rating(c, a, y, td, i):
    """Reproduce the immutable v1 decimal series, including its five known QB midpoint differences."""
    if any(x is None for x in (c, a, y, td, i)) or a <= 0:
        return None
    if not 0 <= c <= a or not 0 <= td <= c or not 0 <= i <= a or c + i > a:
        raise ValueError("Inconsistent credited passing components")
    c, a, y, td, i = map(Decimal, (c, a, y, td, i))
    values = [(c / a - Decimal(".3")) * 5, (y / a - 3) / 4, td / a * 20, Decimal("2.375") - i / a * 25]
    points = sum(min(Decimal("2.375"), max(Decimal(0), v)) for v in values) * 100 / 6
    return float(points.quantize(Decimal(".1"), rounding=ROUND_HALF_UP))


def periods(q):
    if type(q) != int or q < 1:
        raise ValueError("Unknown official quarter")
    return ("OT", "FULL") if q > 4 else ("Q" + str(q), "H1" if q <= 2 else "H2", "REG", "FULL")


def ordered_carries(carries):
    ordered = sorted(carries)
    if len({seq for seq, play, yd in carries}) != len(carries):
        raise ValueError("Ambiguous chronological carry")
    sample = ordered[:5]
    partial = sum(y for s, p, y in sample) if sample else None
    return dict(
        first_five_qualified=partial if len(sample) == 5 else None,
        first_five_partial=partial,
        first_five_count=len(sample),
        carry_sequence=[p for s, p, y in sample],
        longest_rush=max((y for s, p, y in ordered), default=None),
    )


def extra_credits(frame, games):
    credits = defaultdict(lambda: defaultdict(Counter))
    for a in frame.itertuples(index=False):
        if a.game_id not in games or a.stat_id not in (2, 20, 29, 31, 32, 83, 84):
            continue
        who = a.gsis_player_id if isinstance(a.gsis_player_id, str) else None
        k = team(a.team_abbr) if isinstance(a.team_abbr, str) else None
        if not k:
            raise ValueError("Unassigned additional team credit")
        c = credits[a.game_id, int(a.play_id)][k, who]
        code = int(a.stat_id)
        if code == 20:
            c["sacks_taken"] += 1
            c["sack_yards"] += int(a.yards)
        elif code in (83, 84):
            c["def_sacks"] += 1 if code == 83 else 0.5
        elif code in (29, 31, 32):
            c["punts"] += 1
        elif code == 2:
            c["punts_blocked"] += 1
    return credits


def profile_rates(st, *, rating_rule=RATING_RETAINED_V1):
    methods = {RATING_RETAINED_V1: rating, RATING_EXACT_V2: rating_exact_v2}
    if rating_rule not in methods:
        raise ValueError("Unrecognized passer-rating version")
    a, c, y, td, i = (st.get(k, 0) for k in ("pass_att", "pass_cmp", "pass_yd", "pass_td", "pass_int"))
    return dict(
        completion_pct=100 * c / a if a else None,
        passer_rating=methods[rating_rule](c, a, y, td, i),
        pass_ypa=divide(y, a),
        pass_ypc=divide(y, c),
        pass_td_rate=divide(td, a),
        interception_rate=divide(i, a),
        rush_ypc=divide(st.get("rush_yd", 0), st.get("rush_att", 0)),
        rec_ypt=divide(st.get("rec_yd", 0), st.get("rec_tgt", 0)),
        rec_ypr=divide(st.get("rec_yd", 0), st.get("rec", 0)),
    )


def classify(record, credits):
    if flag(record, "qb_spike"):
        return "spike_play"
    if flag(record, "qb_kneel"):
        return "kneel_play"
    if credits["sacks_taken"]:
        return "sack_play"
    if flag(record, "qb_scramble"):
        return "scramble_play"
    if credits["pass_att"]:
        return "pass_play"
    if credits["rush_att"]:
        return "other_rush"
    return "other_scrimmage"


def build(external, prior_result, out, *, ledger=None, read=src.table, group_rows=None, rating_rule=RATING_RETAINED_V1, credit_file=None):
    src.private(out)
    credit_file = credit_file or external / "play_stats_2026.rds"
    ledger = ledger or Ledger(external, credit_file)
    extra = extra_credits(rds_file(credit_file), ledger.games)
    pg = (
        group_rows
        if group_rows is not None
        else json.loads((prior_result / "position_games.json").read_bytes())
    )
    verified = {(r["event"], r["team"], r["position"], r["category"]): r["group_total"] for r in pg}
    totals = defaultdict(Counter)
    individuals = defaultdict(Counter)
    group_actual = defaultdict(Counter)
    carries = defaultdict(list)
    maxima = defaultdict(list)
    seen = set()
    quarter = defaultdict(set)
    row_evidence = []
    active_period = defaultdict(set)
    offensive_credits = defaultdict(set)
    drives = defaultdict(set)
    chart = {(r["nflverse_game_id"], int(r["nflverse_play_id"])): r for r in read(external, src.CHART)}
    raw = sorted(
        (r for r in read(external, src.PLAY) if r["game_id"] in ledger.games),
        key=lambda r: (r["game_id"], int(r["order_sequence"])),
    )
    lastscore = defaultdict(lambda: [0, 0])
    for r in raw:
        g = r["game_id"]
        play = int(r["play_id"])
        seq = int(r["order_sequence"])
        q = int(r["qtr"])
        own = team(r["posteam"])
        opp = team(r["defteam"])
        if (g, seq) in seen:
            raise ValueError("Duplicated chronological play key")
        seen.add((g, seq))
        quarter[g].add(q)
        prs = periods(q)
        key = g, play
        play_credits = defaultdict(Counter)
        for ident, stats in ledger.credit_by_play.get(key, {}).items():
            play_credits[ident].update(stats)
        for ident, stats in extra.get(key, {}).items():
            play_credits[ident].update(stats)
        base = Counter()
        for (t, p), st in play_credits.items():
            for per in prs:
                totals[g, t, per].update(st)
                if p:
                    individuals[g, t, p, per].update(st)
                    pos = ledger.position(g, t, p)
                    group_actual[g, t, pos, per].update(st)
                    if any(k in st for k in (*FIELDS, "sacks_taken")):
                        active_period[g, t, pos, per].add(p)
            if p and any(k in st for k in (*FIELDS, "sacks_taken")):
                offensive_credits[g, t].add(p)
            if t == own:
                base.update(st)
            if p and st["rush_att"]:
                carries[g, t, p].append((seq, play, st["rush_yd"]))
            if p and st["pass_cmp"]:
                maxima[g, t, p, "longest_completion"].append((st["pass_yd"], play))
            if p and st["rec"]:
                maxima[g, t, p, "longest_reception"].append((st["rec_yd"], play))
        if play_credits:
            row_evidence.append([g, play, seq, q, [[t, p, dict(st)] for (t, p), st in play_credits.items()]])
        typ = r["play_type"]
        no = typ == "no_play" or flag(r, "play_deleted")
        two = flag(r, "two_point_attempt")
        scrimmage = typ in ("pass", "run", "qb_kneel", "qb_spike") and not no and not two
        sd = num(r["score_differential"])
        # Team scoreboard increments can include special teams, defensive returns or conversions.
        sides = [team(r["home_team"]), team(r["away_team"])]
        latest = [int(r[k]) for k in ("total_home_score", "total_away_score")]
        for idx, t in enumerate(sides):
            delta = latest[idx] - lastscore[g][idx]
            if delta:
                kind = (
                    "offense"
                    if scrimmage and t == own
                    else "defense"
                    if t == opp and (scrimmage or flag(r, "safety"))
                    else "special"
                    if typ in ("kickoff", "punt", "field_goal", "extra_point")
                    else "offense"
                    if two and t == own
                    else "unclassified"
                )
                if delta < 0:
                    kind = "unclassified"
                for per in prs:
                    totals[g, t, per]["score_points"] += delta
                    totals[g, t, per]["points_" + kind] += delta
        lastscore[g] = latest
        if own not in sides or opp not in sides or own == opp:
            continue
        if not no and typ == "punt":
            for per in prs:
                totals[g, own, per]["punt_opportunities"] += 1
        if flag(r, "aborted_play") and not no:
            for per in prs:
                totals[g, own, per]["aborted"] += 1
        if not scrimmage:
            continue
        group = classify(r, base)
        loc = r["run_location"] or "unknown"
        gap = gapside(r["run_location"], r["run_gap"])
        rush = group in ("scramble_play", "other_rush")
        targets = [p for (t, p), v in play_credits.items() if t == own and v["rec_tgt"]]
        red = num(r["yardline_100"])
        ftn = chart.get(key, {})
        for per in prs:
            b = totals[g, own, per]
            b["plays"] += 1
            b[group] += 1
            if r["fixed_drive"] or r["drive"]:
                drives[g, own, per].add(r["fixed_drive"] or r["drive"])
            b["recorded_dropbacks"] += flag(r, "qb_dropback")
            b["third_attempts"] += flag(r, "third_down_converted") or flag(r, "third_down_failed")
            b["third_converted"] += flag(r, "third_down_converted")
            b["first_downs_scrimmage"] += flag(r, "first_down")
            b["red_zone"] += red is not None and red <= 20
            b["goal_line"] += red is not None and red <= 5
            if sd is not None:
                state = "ahead" if sd > 0 else "behind" if sd < 0 else "tied"
                b["script_" + state] += 1
                if group in ("pass_play", "sack_play", "scramble_play", "spike_play"):
                    b["script_pass_" + state] += 1
                if q <= 3 and abs(sd) <= 7:
                    b["neutral"] += 1
                    b["neutral_dropback"] += group in (
                        "pass_play",
                        "sack_play",
                        "scramble_play",
                        "spike_play",
                    )
            if rush:
                b["rush_location_" + loc] += 1
                b["rush_gap_" + gap] += 1
            for p in targets:
                b["target_role_" + ledger.position(g, own, p)] += 1
                b["target_depth_" + depth(num(r["air_yards"]))] += 1
                b["target_location_" + (r["pass_location"] or "unknown")] += 1
            for k in ("is_motion", "is_play_action", "is_screen_pass", "is_rpo"):
                if ftn.get(k) in ("TRUE", "FALSE", "1", "0"):
                    b["known_" + k] += 1
                    b[k] += flag(ftn, k)
                    if group not in ("kneel_play", "spike_play"):
                        b["qualified_" + k] += 1
                        b["ordinary_" + k] += flag(ftn, k)
    extra_errors = []
    checks = Counter()
    profiles = []
    team_games = []
    position_games = []
    if set(quarter) != set(ledger.games) or any(not {1, 2, 3, 4}.issubset(q) for q in quarter.values()):
        raise ValueError("Missing regulation period")
    for (g, t), box in sorted(ledger.team_box.items()):
        game = ledger.games[g]
        w = int(game["week"])
        opp = ledger.opponent(g, t)
        full = totals[g, t, "FULL"]
        if full["plays"] != sum(full[k] for k in EXCLUSIVE):
            raise ValueError("Nonexclusive scrimmage partition")
        if full["score_points"] != int(game["home_score" if team(game["home_team"]) == t else "away_score"]):
            raise ValueError("Scoreboard differs from certified final")
        valid = {}
        for fld, col in {**FIELDS, **EXTRA}.items():
            actual = num(box.get(col))
            valid[fld] = actual == full[fld]
            checks[fld + "_checked"] += 1
            if valid[fld]:
                checks[fld + "_matched"] += 1
            else:
                extra_errors.append([g, t, fld, full[fld], actual])
        ps = ("Q1", "Q2", "Q3", "Q4", "H1", "H2", "REG", "FULL") + (
            ("OT",) if any(q > 4 for q in quarter[g]) else ()
        )
        for per in ps:
            totals[g, t, per]["drives"] = len(drives[g, t, per])
            if totals[g, t, per]["plays"] != sum(totals[g, t, per][k] for k in EXCLUSIVE):
                raise ValueError("Period partition differs")
        game_period = {per: dict(totals[g, t, per]) for per in ps}
        team_games.append(dict(event=g, team=t, opponent=opp, week=w, periods=game_period, qualified=valid))
        positions = {p: ledger.position(g, t, p) for p in ledger.people_by_side[g, t]}
        for pos, cats in GROUPS.items():
            own = [p for p, z in positions.items() if z == pos and (ledger.person_stats(g, t, p)[1] or 0) > 0]
            for cat in cats:
                complete = (
                    verified.get((g, t, pos, cat)) is not None
                    if (g, t, pos, cat) in verified
                    else valid.get(cat, False) and group_actual[g, t, "Unknown", "FULL"][cat] == 0
                )
                for per in ps:
                    st = group_actual[g, t, pos, per]
                    den = PER_DEN[cat]
                    n = (
                        st["pass_att"] + st["sacks_taken"]
                        if den == "dropback_credit"
                        else totals[g, t, per]["rec_tgt"]
                        if den == "team_target"
                        else st[den]
                        if den
                        else None
                    )
                    position_games.append(
                        dict(
                            event=g,
                            week=w,
                            team=t,
                            opponent=opp,
                            position=pos,
                            category=cat,
                            period=per,
                            actual=st[cat] if complete else None,
                            exposure=n if complete else None,
                            appearance_games=len(own),
                            observed_period_participants=len(active_period[g, t, pos, per]),
                        )
                    )
        for p, pos in positions.items():
            if pos not in GROUPS:
                continue
            st, off, share, present = ledger.person_stats(g, t, p)
            if not ((off or 0) > 0 or p in offensive_credits[g, t]):
                continue
            actual = individuals[g, t, p, "FULL"]
            valid_p = {
                fld: ok
                and (
                    num(ledger.box.get((g, t, p), {}).get(({**FIELDS, **EXTRA})[fld])) in (None, actual[fld])
                )
                for fld, ok in valid.items()
            }
            line = {fld: actual[fld] if ok else None for fld, ok in valid_p.items()}
            pr = {
                per: {fld: individuals[g, t, p, per][fld] if ok else None for fld, ok in valid_p.items()}
                for per in ps
            }
            if any(
                line[k] is not None
                and line[k]
                != sum(pr[per][k] for per in ("Q1", "Q2", "Q3", "Q4") + (("OT",) if "OT" in pr else ()))
                for k in line
            ):
                raise ValueError("Credited periods fail full-game conservation")
            carry = ordered_carries(carries[g, t, p])
            mx = {}
            for k in ("longest_completion", "longest_reception"):
                opt = maxima[g, t, p, k]
                best = max((y for y, play in opt), default=None)
                mx[k] = best
                mx[k + "_plays"] = [n for y, n in opt if y == best]
            mx["longest_rush_plays"] = [
                play for seq, play, y in carries[g, t, p] if y == carry["longest_rush"]
            ]
            h1, h2 = pr["H1"]["pass_yd"], pr["H2"]["pass_yd"]
            profiles.append(
                dict(
                    event=g,
                    week=w,
                    team=t,
                    opponent=opp,
                    player=ledger.labels.get(p, p),
                    gsis_id=p,
                    position=pos,
                    periods=pr,
                    offense_snaps=off,
                    appearance="Positive offensive participation",
                    halves_100=int(h1 >= 100) + int(h2 >= 100) if None not in (h1, h2) else None,
                    **profile_rates(line,rating_rule=rating_rule),
                    **carry,
                    **mx,
                )
            )
    receipt = dict(
        games=len(ledger.games),
        team_games=len(team_games),
        individual_games=len(profiles),
        game_position_periods=len(position_games),
        overtime_games=sum(any(q > 4 for q in v) for v in quarter.values()),
        unique_ordered_plays=len(seen),
        credited_plays=len(row_evidence),
        checks=dict(checks),
        exceptions=len(extra_errors),
        first_five_complete=sum(r["first_five_count"] == 5 and r["position"] == "RB" for r in profiles),
        rb_appearances=sum(r["position"] == "RB" for r in profiles),
        scoring_unclassified=sum(abs(r["periods"]["FULL"].get("points_unclassified", 0)) for r in team_games),
    )
    if rating_rule != RATING_RETAINED_V1:
        receipt["passer_rating_rule"] = rating_rule
    for n, body in [
        ("period_receipt", receipt),
        ("period_credit_plays", row_evidence),
        ("period_player_games", profiles),
        ("period_team_games", team_games),
        ("period_position_games", position_games),
        ("period_exceptions", extra_errors),
    ]:
        src.put(out / (n + ".json"), body)
    return receipt


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for k in ("external", "prior-result", "out"):
        cli.add_argument("--" + k, type=Path, required=True)
    print(json.dumps(build(**vars(cli.parse_args())), sort_keys=True))
