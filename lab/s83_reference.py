"""Independent checks on the frozen October thresholds and the four historical punt forecasts."""

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from fractions import Fraction
import argparse
import gzip
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from statistics import fmean

from .expanded_controls_sources import team as canonical_team


def records(path):
    with gzip.open(path, "rt") as stream:
        return [json.loads(line) for line in stream]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def maximum_check(history_path, forecast_path, grades_path):
    history = {(r["event"], r["gsis_id"]): r for r in json.loads(history_path.read_bytes()) if r["season"] == 2026}
    grades = {r["case"]: r for r in records(grades_path)}
    forecasts = records(forecast_path)
    if set(grades) != {r["case"] for r in forecasts} or len(grades) != len(forecasts):
        raise ValueError("Original exact-line identity or multiplicity changed")
    events, terms, supported = defaultdict(lambda: defaultdict(list)), Counter(), Counter()
    zero_games = negative_games = qualified = 0
    for r in forecasts:
        category, role = r["category"], r["position"]
        threshold = Fraction(r["line"])
        if r["sides"] != ["over"] or threshold.denominator != 2:
            raise ValueError("Unexpected market or threshold")
        kickoff, cutoff = map(datetime.fromisoformat, [r["scheduled_kickoff"], r["cutoff"]])
        observation = datetime.fromisoformat(r["observations"]["over"]["quote_at"])
        if kickoff - cutoff != timedelta(minutes=30) or not cutoff - timedelta(days=1) <= observation <= cutoff:
            raise ValueError("Quote outside the registered game-specific clock")
        label = grades[r["case"]]
        if label["actual"] is not None:
            expected_grade = "over" if Fraction(label["actual"]) > threshold else "under"
            if expected_grade != label["state"]:
                raise ValueError("Incorrect signed exact-line outcome")
        terms[role] += 1
        if r["support"] != "qualified":
            continue
        earlier = [history[g, r["athlete"]] for g in r["prior_games"]]
        if any(p["week"] >= r["week"] or canonical_team(p["team"]) != canonical_team(r["team"]) or p["position"] != role for p in earlier):
            raise ValueError("Wrong earlier team, role or cutoff")
        series = [p["plays"][category] for p in earlier if p["plays"][category]]
        values = [x for seq in series for x in seq]
        if len(series) < 3 or len(values) < 10:
            raise ValueError("Insufficient original maximum support")
        zero_games += int(0 in values)
        negative_games += int(min(values) < 0)
        below = Fraction(sum(x <= threshold for x in values), len(values))
        control = Fraction(sum(max(seq) > threshold for seq in series), len(series))
        # Each earlier game contributes one count. Keep exact arithmetic through the comparison.
        count_law = 1 - sum(below ** len(seq) for seq in series) / len(series)
        if count_law != Fraction(r["prob"]["count-mixture-max"]) or control != Fraction(r["prob"]["earlier-game-max"]):
            raise ValueError("Threshold probability differs from the credited-play reconstruction")
        qualified += 1
        supported[role] += 1
        if role in ("WR", "TE") and label["state"] in ("over", "under"):
            outcome = int(label["state"] == "over")
            for method, probability in r["prob"].items():
                error = float(Fraction(probability)) - outcome
                events[method][r["athlete"], r["event"], category].append(error * error)
    return dict(terms=len(forecasts), supported=qualified, by_role=dict(terms),
                supported_by_role=dict(supported), supported_terms_with_signed_negative_history=negative_games,
                supported_terms_with_zero_history=zero_games,
                primary_event_weighted_brier={m: fmean(fmean(xs) for xs in blocks.values()) for m, blocks in events.items()},
                primary_graded_events=len(events["count-mixture-max"]))


def punt_check(path):
    with gzip.open(path, "rt") as stream:
        body = json.load(stream)
    database = sqlite3.connect(":memory:")
    database.execute("CREATE TABLE punts(season, week, game, team, opponent, actual, PRIMARY KEY(game,team))")
    database.executemany("INSERT INTO punts VALUES(?,?,?,?,?,?)", [
        (r["season"], r["week"], r["event"], r["team"], r["opponent"], r["actual"]) for r in body["rows"]])
    original = {(r["event"], r["team"]): r["original"] for r in body["rows"] if r["original"] is not None}
    seen = set()
    errors = defaultdict(list)
    sql = """
    SELECT p.season,p.game,p.team,p.actual,
           AVG(h.actual),
           AVG(CASE WHEN h.team=p.team THEN h.actual END),
           AVG(CASE WHEN h.opponent=p.opponent THEN h.actual END)
    FROM punts p JOIN punts h ON h.season=p.season AND h.week < p.week
    WHERE p.week >= 6
    GROUP BY p.season,p.game,p.team
    HAVING COUNT(CASE WHEN h.team=p.team THEN h.actual END) >= 3
       AND COUNT(CASE WHEN h.opponent=p.opponent THEN h.actual END) >= 3
    """
    for season, game, team, actual, league, offense, defense in database.execute(sql):
        seen.add((game, team))
        predictions = dict(league_history=league, team_history=offense,
                           offense_defense_mixture=(offense+defense)/2,
                           offense_league_mixture=(offense+league)/2)
        for model, point in original[game, team].items():
            if not math.isclose(predictions[model], point, abs_tol=1e-12):
                raise ValueError("Earlier-only SQL reconstruction differs from an original point")
        if actual is not None:
            for model, point in predictions.items():
                errors[season, model].append(abs(point - actual))
    database.close()
    if seen != set(original):
        raise ValueError("Original eligible population changed")
    return dict(source_team_games=len(body["rows"]), frozen_qualified_cases=len(seen),
                mean_absolute_errors=[dict(season=season, method=m, cases=len(vals), mae=fmean(vals))
                                      for (season,m),vals in sorted(errors.items())])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ["history", "forecasts", "grades", "punt", "output"]:
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    document = dict(schema="s83-independent-fixed-method-reference/1",
                    inputs={k: digest(getattr(args,k)) for k in ("history","forecasts","grades","punt")},
                    maximum=maximum_check(args.history,args.forecasts,args.grades),
                    punts=punt_check(args.punt),
                    scope="Exact-line grades, the two original conditional laws at all supported October terms, event-weighted main Brier, and independent SQL reconstruction of both-season team-punt controls. Upstream source authentication, future grades and recipient replay have separate scopes.")
    args.output.write_text(json.dumps(document,indent=2,sort_keys=True)+"\n")


if __name__ == "__main__":
    main()
