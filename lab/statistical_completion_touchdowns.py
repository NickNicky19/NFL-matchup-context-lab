"""Retrospective component coverage for the separate touchdown event and exact chart-PPR targets."""

from collections import Counter
from . import tactical_inputs as source
from .tactical_credits import num, team


def touchdown_components(ledger, external):
    rows = []
    classes = Counter()
    scorer_game = Counter()
    week_fields = Counter()
    last_score = {}
    seen = set()
    six_increments = set()
    fields = (
        "game_id",
        "play_id",
        "order_sequence",
        "total_home_score",
        "total_away_score",
        "home_team",
        "away_team",
        "touchdown",
        "play_deleted",
        "two_point_attempt",
        "td_team",
        "td_player_id",
        "pass_touchdown",
        "rush_touchdown",
        "return_touchdown",
        "week",
        "qtr",
    )
    projected = [
        {key: r[key] for key in fields}
        for r in source.table(external, source.PLAY)
        if r["game_id"] in ledger.games
    ]
    order_keys = {(r["game_id"], int(r["order_sequence"])) for r in projected}
    if len(order_keys) != len(projected):
        raise ValueError("Duplicate official chronology")
    for r in sorted(projected, key=lambda r: (r["game_id"], int(r["order_sequence"]))):
        g = r["game_id"]
        k = g, int(r["play_id"])
        if k in seen:
            raise ValueError("Duplicate play while verifying the touchdown component")
        seen.add(k)
        new = tuple(map(int, (r["total_home_score"], r["total_away_score"])))
        before = last_score.get(g, (0, 0))
        last_score[g] = new
        clubs = (team(r["home_team"]), team(r["away_team"]))
        advances = [t for t, b, a in zip(clubs, before, new, strict=True) if a - b == 6]
        if advances:
            six_increments.add(k)
        if r["touchdown"] != "1" or r["play_deleted"] == "1" or r["two_point_attempt"] == "1":
            continue
        t, p = team(r["td_team"]), r["td_player_id"]
        form = (
            "receiving"
            if r["pass_touchdown"] == "1"
            else "rushing"
            if r["rush_touchdown"] == "1"
            else "return"
            if r["return_touchdown"] == "1"
            else "other"
        )
        sc = ledger.credit_by_play.get(k, {}).get((t, p), {})
        box = ledger.box.get((g, t, p), {})
        component_fields = {
            "receiving": ["receiving_tds"],
            "rushing": ["rushing_tds"],
            "return": ["def_tds", "special_teams_tds", "fumble_recovery_tds", "pt_return_tds"],
            "other": ["def_tds", "special_teams_tds", "fumble_recovery_tds", "pt_return_tds"],
        }[form]
        positive = [f for f in component_fields if (num(box.get(f)) or 0) > 0]
        field = {"receiving": "rec_td", "rushing": "rush_td"}.get(form)
        evidence = {
            "event": g,
            "week": int(r["week"]),
            "play": k[1],
            "quarter": int(r["qtr"]),
            "scorer": p,
            "team": t,
            "class": form,
            "positive_same_player_week_fields": positive,
            "six_point_scoreboard_change": advances == [t],
            "individual_credit_in_rush_or_rec_ledger": sc.get(field) == 1 if field else None,
        }
        if p and ledger.side(g, t, ledger.opponent(g, t)):
            scorer_game[g, t, p] += 1
        else:
            raise ValueError("Unbound score")
        rows.append(evidence)
        classes[form] += 1
        week_fields.update(positive)
    fields = {
        "passing": ["passing_yards", "passing_tds", "passing_interceptions", "passing_2pt_conversions"],
        "rushing": ["rushing_yards", "rushing_tds", "rushing_2pt_conversions", "rushing_fumbles_lost"],
        "receiving": [
            "receptions",
            "receiving_yards",
            "receiving_tds",
            "receiving_2pt_conversions",
            "receiving_fumbles_lost",
        ],
        "other": [
            "sack_fumbles_lost",
            "fumbles_lost_total",
            "special_teams_tds",
            "def_tds",
            "fumble_recovery_tds",
            "fantasy_points_ppr",
        ],
    }
    coverage = {
        f: sum(num(r.get(f)) is not None for r in ledger.box.values())
        for group in fields.values()
        for f in group
    }
    summary = dict(
        final_games=len(ledger.games),
        scoring_plays=len(rows),
        bound_scorer_games=len(scorer_game),
        types=dict(classes),
        six_point_scoring_changes=len(six_increments),
        scoreboard_matched=sum(q["six_point_scoreboard_change"] for q in rows),
        six_point_increments_without_named_td=len(six_increments - {(x["event"], x["play"]) for x in rows}),
        rush_or_receiving_matched_same_play=sum(
            q["individual_credit_in_rush_or_rec_ledger"] is True for q in rows
        ),
        positive_same_player_week_component=sum(bool(q["positive_same_player_week_fields"]) for q in rows),
        scorer_week_components=dict(week_fields),
        weekly_bound_player_game_rows=len(ledger.box),
        chart_candidate_field_coverage=coverage,
        admitted_offer_grades=0,
        scope="Observed attributed scoring events. Exact historical venue-eligible TD types, appearance, and chart fantasy weighting, bonuses and rounding remain unqualified. Return and recovery component columns may overlap.",
    )
    return summary, rows
