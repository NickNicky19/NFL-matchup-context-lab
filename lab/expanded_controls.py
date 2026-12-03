"""Run preregistered, strictly prior-week statistical controls for expanded NFL targets."""

import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path
from random import Random
from statistics import fmean

from . import expanded_controls_sources as src
from .period_stats import rating

ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "docs/registrations/expanded-fixed-controls-v1.json"
REGISTERED = "9950d986075b280a045465d605b7051a4f931f685ca06589d5b4d009bfc8d228"
REGISTRATION_COMMIT = "b1373d42a825bf26a9ca481caced4f8585501fac"
PRIMARY = {
    "halves_100": ("player_league_shrink3", "player_recent8", "brier"),
    "passer_rating": ("joint_game_rating", "pooled_component_rating", "mae"),
    "first_five_qualified": ("qualified_game_mean", "five_times_pooled_carry_rate", "mae"),
    "longest_completion": ("count_mixture_max", "earlier_game_max_mean", "mae"),
    "longest_reception": ("count_mixture_max", "earlier_game_max_mean", "mae"),
    "longest_rush": ("count_mixture_max", "earlier_game_max_mean", "mae"),
    "sacks_taken": ("prior_dropback_rate", "player_recent8", "mae"),
    "punts": ("offense_defense_mixture", "team_history", "mae"),
}
PERIOD_FIELDS = {
    "QB": ("pass_yd", "pass_att", "pass_cmp", "pass_td", "sacks_taken"),
    "RB": ("rush_att", "rush_yd"),
    "TE": ("rec", "rec_yd"),
    "WR": ("rec", "rec_yd"),
}
CATS = {
    "QB": ("halves_100", "passer_rating", "longest_completion", "sacks_taken"),
    "RB": ("first_five_reach", "first_five_qualified", "longest_rush"),
    "WR": ("longest_reception",),
    "TE": ("longest_reception",),
}
QTR = ("Q1", "Q2", "Q3", "Q4")
RATING_FIELDS = ("pass_cmp", "pass_att", "pass_yd", "pass_td", "pass_int")


def dump(path, data):
    path.write_bytes(
        (json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
    )


def mean(values):
    vals = [v for v in values if v is not None]
    return fmean(vals) if vals else None


def half_law(hist, pseudo=(0, 0, 0)):
    counts = Counter(r["halves_100"] for r in hist if r["halves_100"] is not None)
    den = sum(counts.values()) + sum(pseudo)
    return [(counts[i] + pseudo[i]) / den for i in range(3)] if den else None


def law(values, weights=None):
    """Discrete empirical law on explicit values, with no smoothing or invented support."""
    if not values:
        return None
    if weights is None:
        weights = [1 / len(values)] * len(values)
    mass = defaultdict(float)
    for x, w in zip(values, weights, strict=True):
        if w < 0 or not math.isfinite(x) or not math.isfinite(w):
            raise ValueError("Invalid discrete distribution")
        mass[x] += w
    if abs(sum(mass.values()) - 1) > 1e-9:
        raise ValueError("Unnormalized empirical law")
    return sorted(mass.items())


def expected(distribution):
    return sum(x * p for x, p in distribution) if distribution else None


def max_law(games):
    """Mix conditional order statistics over earlier positive opportunity counts."""
    if len(games) < 3 or any(not g for g in games) or sum(map(len, games)) < 10:
        return None
    samples = Counter(y for g in games for y in g)
    counts = Counter(map(len, games))
    return max_from_counts(samples, counts)


def max_from_counts(samples, counts):
    n = sum(samples.values())
    games = sum(counts.values())
    if games < 3 or n < 10 or n != sum(k * f for k, f in counts.items()):
        raise ValueError("Invalid group-level opportunity distribution")
    previous = total = 0
    out = {}
    for y, freq in sorted(samples.items()):
        total += freq
        cdf = sum(times * (total / n) ** k for k, times in counts.items()) / games
        out[y] = cdf - previous
        previous = cdf
    return law(list(out), list(out.values()))


def discrete_forecast(distribution):
    if not distribution:
        return None
    return {"point": expected(distribution), "law": distribution}


def point(x):
    return None if x is None else {"point": x}


def classify(probs):
    if probs is None:
        return None
    if min(probs) < 0 or abs(sum(probs) - 1) > 1e-9:
        raise ValueError("Invalid categorical distribution")
    return {"p": list(probs), "point": sum(i * v for i, v in enumerate(probs))}


def earlier_player(week, recent, role):
    if any(r["week"] >= week or r["position"] != role for r in recent):
        raise ValueError("Wrong role or target-week player history")
    if len({(r["event"], r["gsis_id"]) for r in recent}) != len(recent):
        raise ValueError("Duplicate historical player-game")
    return sorted(recent, key=lambda r: (r["week"], r["event"]))[-8:]


def role_state(rows):
    ratings = [r["passer_rating"] for r in rows if r["passer_rating"] is not None]
    reached = [r["first_five_qualified"] for r in rows if r["first_five_qualified"] is not None]
    shares = {}
    for cat in set(f for fields in PERIOD_FIELDS.values() for f in fields):
        sample = [r for r in rows if all(r["periods"][q].get(cat) is not None for q in QTR)]
        totals = [sum(r["periods"][q][cat] for r in sample) for q in QTR]
        den = sum(totals)
        shares[cat] = [v / den for v in totals] if den > 0 and min(totals) >= 0 else None
    return dict(
        halves=half_law(rows, (1, 1, 1)),
        unshrunk=half_law(rows),
        rating=mean(ratings),
        reach=(len(reached) + 1) / (len(rows) + 2),
        five=mean(reached),
        shares=shares,
    )


def player_predictions(week, history, role, league, past_season_prevalence=None, *, historical_pool=None):
    hist = earlier_player(week, history, role)
    if len(hist) < 3:
        return {}
    out = {}
    if role == "QB":
        pool = [r for r in hist if r["halves_100"] is not None]
        out["halves_100"] = {
            "player_recent8": classify(half_law(pool)),
            "league_history": classify(league["unshrunk"]),
            "player_dirichlet1": classify(half_law(pool, (1, 1, 1))),
            "player_league_shrink3": classify(half_law(pool, [3 * v for v in league["halves"]])),
        }
        if past_season_prevalence:
            out["halves_100"]["prior_season_only"] = classify(past_season_prevalence)
        valid = [
            r
            for r in hist
            if r["passer_rating"] is not None
            and all(r["periods"]["FULL"][k] is not None for k in RATING_FIELDS)
        ]
        out["passer_rating"] = {}
        if len(valid) >= 3:
            totals = [sum(r["periods"]["FULL"][k] for r in valid) for k in RATING_FIELDS]
            out["passer_rating"] = {
                "joint_game_rating": discrete_forecast(law([r["passer_rating"] for r in valid])),
                "pooled_component_rating": point(rating(*totals)),
                "league_rating": point(league["rating"]),
            }
        valid = [
            r["periods"]["FULL"]
            for r in hist
            if r["periods"]["FULL"]["sacks_taken"] is not None
            and r["periods"]["FULL"]["pass_att"] is not None
        ]
        den = sum(r["sacks_taken"] + r["pass_att"] for r in valid)
        baseline = mean(r["sacks_taken"] for r in valid)
        rate = sum(r["sacks_taken"] for r in valid) / den if den else None
        recent_volume = mean(r["sacks_taken"] + r["pass_att"] for r in valid[-3:])
        out["sacks_taken"] = {
            "prior_dropback_rate": point(recent_volume * rate if rate is not None else None),
            "player_recent8": point(baseline),
        }
    if role == "RB":
        reached = [r for r in hist if r["first_five_qualified"] is not None]
        hits, n = len(reached), len(hist)
        shrink = (hits + 3 * league["reach"]) / (n + 3)
        simple = (hits + 1) / (n + 2)
        out["first_five_reach"] = {
            "player_beta11": classify([1 - simple, simple]),
            "player_league_shrink3": classify([1 - shrink, shrink]),
            "league_history": classify([1 - league["reach"], league["reach"]]),
        }
        out["first_five_qualified"] = {}
        if len(reached) >= 3:
            if historical_pool is None:
                historical_rate = fmean(y for r in reached for y in r["plays"]["longest_rush"])
            else:
                yard_sum, carry_count = historical_pool["qualified_carry_pool"]
                historical_rate = yard_sum / carry_count
            out["first_five_qualified"] = {
                "qualified_game_mean": discrete_forecast(law([r["first_five_qualified"] for r in reached])),
                "five_times_pooled_carry_rate": point(5 * historical_rate),
                "league_conditional": point(league["five"]),
            }
    cat = {
        "QB": "longest_completion",
        "RB": "longest_rush",
        "WR": "longest_reception",
        "TE": "longest_reception",
    }[role]
    if historical_pool is None:
        positive = [r["plays"][cat] for r in hist if r["plays"][cat]]
        mdist = max_law(positive)
        maxima = [max(y) for y in positive]
    else:
        source = historical_pool.get("signed_yard_frequencies")
        field = src.MAXIMA[cat][0]
        counts = Counter(r["periods"]["FULL"][field] for r in hist if r[cat] is not None)
        maxima = [r[cat] for r in hist if r[cat] is not None]
        mdist = max_from_counts(dict(source), counts) if source else None
    out[cat] = {}
    if mdist:
        out[cat] = {
            "count_mixture_max": discrete_forecast(mdist),
            "earlier_game_max_mean": discrete_forecast(law(maxima)),
        }
    return out


def period_predictions(hist, role, league):
    out = {}
    for cat in PERIOD_FIELDS[role]:
        population = [r for r in hist if all(r["periods"][p][cat] is not None for p in QTR)]
        if len(population) < 3:
            continue
        baseline = [fmean(r["periods"][p][cat] for r in population) for p in QTR]
        total = sum(baseline)
        shares = league["shares"][cat]
        values = [total * s for s in shares] if shares else None
        for arm, vector in (("player_quarters", baseline), ("role_period_shares", values)):
            if vector is None:
                continue
            periods = dict(zip(QTR, vector)) | {
                "H1": sum(vector[:2]),
                "H2": sum(vector[2:]),
                "REG": sum(vector),
            }
            for period, estimate in periods.items():
                out.setdefault((cat, period), {})[arm] = point(estimate)
        for p in ("FULL", "OT"):
            vals = [
                r["periods"][p][cat]
                for r in population
                if p in r["periods"] and r["periods"][p][cat] is not None
            ]
            if vals:
                out[cat, p] = {"player_quarters": point(fmean(vals))}
    return out


def player_actual(r, cat):
    if r is None:
        return None, "appearance unresolved"
    if cat == "first_five_reach":
        return int(r["first_five_count"] == 5), "positive offensive appearance"
    if cat == "sacks_taken":
        value = r["periods"]["FULL"][cat]
    else:
        value = r[cat]
    return value, (
        "qualified statistical outcome" if value is not None else "conditional target undefined or incomplete"
    )


def team_punt(r):
    return r["periods"]["FULL"].get("punts", 0) if r["qualified"].get("punts") else None


def allowed_targets(week, history, games):
    pools = defaultdict(list)
    latest = defaultdict(set)
    latest_week = {}
    for r in history:
        if r["week"] >= week:
            raise ValueError("Future week in historical feature builder")
        k = r["gsis_id"]
        pools[r["team"], r["position"], k].append(r)
        if r["week"] > latest_week.get(k, -1):
            latest[k].clear()
            latest_week[k] = r["week"]
        if r["week"] == latest_week[k]:
            latest[k].add((r["team"], r["position"]))
    for (t, role, person), own in sorted(pools.items()):
        if t in games and latest[person] == {(t, role)} and week - latest_week[person] <= 4 and len(own) >= 3:
            yield t, role, person, sorted(own, key=lambda x: (x["week"], x["event"]))


def cases(players, teams, sched):
    all_players = src.unique_index(players, lambda x: (x["event"], x["team"], x["gsis_id"]))
    all_team = src.unique_index(teams, lambda x: (x["event"], x["team"]))
    seasons = sorted({r["season"] for r in players})
    prev_qb = None
    for season in seasons:
        p_season = [r for r in players if r["season"] == season]
        t_season = [r for r in teams if r["season"] == season]
        for week in sorted({r["week"] for r in t_season if r["week"] >= 6}):
            schedule = {}
            for g, s in sched.items():
                if (int(s["season"]), int(s["week"])) == (season, week):
                    h, a = src.team(s["home_team"]), src.team(s["away_team"])
                    if h in schedule or a in schedule:
                        raise ValueError("Ambiguous team-week")
                    schedule[h], schedule[a] = (g, a), (g, h)
            prior = [r for r in p_season if r["week"] < week]
            league = {role: role_state([r for r in prior if r["position"] == role]) for role in CATS}
            for t, role, player, history in allowed_targets(week, prior, schedule):
                hist = history[-8:]
                game, opp = schedule[t]
                identity = dict(
                    season=season,
                    week=week,
                    event=game,
                    team=t,
                    opponent=opp,
                    player=player,
                    role=role,
                    latest_feature_week=week - 1,
                    prior_player_events=[r["event"] for r in hist],
                )
                preds = player_predictions(week, hist, role, league[role], prev_qb)
                periods = period_predictions(hist, role, league[role])
                actual = all_players.get((game, t, player))
                if actual and actual["position"] != role:
                    actual = None
                for cat in CATS[role]:
                    y, status = player_actual(actual, cat)
                    yield dict(
                        identity,
                        target=cat,
                        period="GAME",
                        actual=y,
                        outcome_state=status,
                        forecasts=preds.get(cat, {}),
                    )
                for cat in PERIOD_FIELDS[role]:
                    for period in (*QTR, "H1", "H2", "REG", "FULL", "OT"):
                        y = actual["periods"].get(period, {}).get(cat) if actual else None
                        status = (
                            "qualified period"
                            if y is not None
                            else (
                                "appearance unresolved"
                                if not actual
                                else "period unplayed or credit unavailable"
                            )
                        )
                        yield dict(
                            identity,
                            target=cat,
                            period=period,
                            actual=y,
                            outcome_state=status,
                            forecasts=periods.get((cat, period), {}),
                        )
            prior_t = [r for r in t_season if r["week"] < week and team_punt(r) is not None]
            league_punt = mean(team_punt(r) for r in prior_t)
            for t, (game, opp) in sorted(schedule.items()):
                own = [r for r in prior_t if r["team"] == t]
                defense = [r for r in prior_t if r["opponent"] == opp]
                preds = {}
                if min(len(own), len(defense)) >= 3:
                    o, d = mean(team_punt(r) for r in own), mean(team_punt(r) for r in defense)
                    preds = {
                        "team_history": point(o),
                        "offense_defense_mixture": point((o + d) / 2),
                        "league_history": point(league_punt),
                    }
                y = team_punt(all_team[game, t])
                yield dict(
                    season=season,
                    week=week,
                    event=game,
                    team=t,
                    opponent=opp,
                    player=None,
                    role="team",
                    latest_feature_week=week - 1,
                    prior_player_events=None,
                    target="punts",
                    period="GAME",
                    actual=y,
                    outcome_state="qualified final team box" if y is not None else "unverified credit",
                    forecasts=preds,
                )
        prev_qb = half_law([r for r in p_season if r["position"] == "QB"], (1, 1, 1))


def scoring(pred, y):
    err = pred["point"] - y
    out = {"mae": abs(err), "squared_error": err * err, "bias": err}
    if "p" in pred:
        v = pred["p"]
        out["brier"] = (
            (v[1] - y) ** 2 if len(v) == 2 else sum((p - int(i == y)) ** 2 for i, p in enumerate(v))
        )
        out["log_loss"] = -math.log(v[int(y)]) if v[int(y)] else None
        out["class_correct"] = int(v.index(max(v)) == y)
    if "law" in pred:
        mass = moment = penalty = 0
        d = pred["law"]
        for x, p in d:
            penalty += p * (x * mass - moment)
            mass += p
            moment += p * x
        out["crps"] = sum(w * abs(x - y) for x, w in d) - penalty
        bounds = []
        for target in (0.1, 0.9):
            cumulative = 0
            for x, probability in d:
                cumulative += probability
                if cumulative + 1e-12 >= target:
                    bounds.append(x)
                    break
        out["covered_p10_p90"] = int(bounds[0] <= y <= bounds[1])
    return out


def add_paired(groups, key, event, value):
    item = groups[key].setdefault(event, [0, 0.0])
    item[0] += 1
    item[1] += value


def paired_ci(groups, draws=1600):
    events = [groups[k] for k in sorted(groups)]
    if len(events) < 2:
        return [None, None]
    rng = Random(20261203)
    boot = []
    for _ in range(draws):
        pick = rng.choices(events, k=len(events))
        n, s = zip(*pick)
        boot.append(sum(s) / sum(n))
    boot.sort()
    tail = 0.05 / (8 * 2)
    return [boot[math.floor((draws - 1) * tail)], boot[math.ceil((draws - 1) * (1 - tail))]]


class Book:
    def __init__(self):
        self.totals = defaultdict(Counter)
        self.pop = defaultdict(lambda: defaultdict(set))
        self.arms = defaultdict(Counter)
        self.mask = defaultdict(lambda: defaultdict(set))
        self.primary = defaultdict(dict)
        self.bins = defaultdict(Counter)
        self.reliability_games = defaultdict(set)

    def update(self, case):
        group = (case["season"], case["target"], case["period"])
        y, forecasts = case["actual"], case["forecasts"]
        totals = self.totals[group]
        totals["eligible"] += 1
        totals["known"] += y is not None
        if y is None:
            totals[case["outcome_state"]] += 1
        for k in ("event", "week", "player"):
            if case.get(k) is not None:
                self.pop[group][k].add(case[k])
        for arm, prediction in forecasts.items():
            if prediction is None:
                continue
            k = group + (arm,)
            a = self.arms[k]
            a["available"] += 1
            if y is None:
                continue
            a["scored"] += 1
            for feature in ("event", "week", "player"):
                if case.get(feature) is not None:
                    self.mask[k][feature].add(case[feature])
            measures = scoring(prediction, y)
            for m, v in measures.items():
                a["n_" + m] += 1
                if v is None:
                    a["infinite_" + m] += 1
                else:
                    a[m] += v
            if "p" in prediction:
                probs = prediction["p"]
                for c, prob in enumerate(probs):
                    band = min(9, int(prob * 10))
                    bkey = k + (c, band)
                    b = self.bins[bkey]
                    b["n"] += 1
                    b["sum_p"] += prob
                    b["hits"] += y == c
                    self.reliability_games[bkey].add(case["event"])
        if y is None:
            return
        if case["period"] == "GAME":
            choice = PRIMARY.get(case["target"], ("player_league_shrink3", "player_beta11", "brier"))
        else:
            choice = ("role_period_shares", "player_quarters", "mae")
        a, b, m = choice
        if forecasts.get(a) and forecasts.get(b):
            delta = scoring(forecasts[a], y)[m] - scoring(forecasts[b], y)[m]
            add_paired(self.primary, group + choice, case["event"], delta)

    def export(self):
        scores, paired, calibration = [], [], []
        for (s, cat, period, arm), stats in sorted(self.arms.items()):
            group = s, cat, period
            counts = self.totals[group]
            known = stats["scored"]
            row = dict(
                season=s,
                target=cat,
                period=period,
                model=arm,
                eligible=counts["eligible"],
                outcome_known=counts["known"],
                missing_outcome=counts["eligible"] - counts["known"],
                available=stats["available"],
                abstained=counts["eligible"] - stats["available"],
                scored=known,
                eligible_games=len(self.pop[group]["event"]),
                eligible_players=len(self.pop[group]["player"]),
                games=len(self.mask[group + (arm,)]["event"]),
                weeks=len(self.mask[group + (arm,)]["week"]),
                players=len(self.mask[group + (arm,)]["player"]),
                infinite_log_loss=stats["infinite_log_loss"],
            )
            for m in (
                "mae",
                "squared_error",
                "bias",
                "brier",
                "log_loss",
                "covered_p10_p90",
                "crps",
                "class_correct",
            ):
                n = stats["n_" + m]
                value = stats[m] / n if n and not stats["infinite_" + m] else None
                row["rmse" if m == "squared_error" else m] = (
                    math.sqrt(value) if value is not None and m == "squared_error" else value
                )
            scores.append(row)
        for k, groups in sorted(self.primary.items()):
            s, cat, per, arm, base, metric = k
            n = sum(x[0] for x in groups.values())
            primary = per == "GAME" and cat in PRIMARY
            lo, hi = paired_ci(groups) if primary else (None, None)
            paired.append(
                dict(
                    season=s,
                    target=cat,
                    period=per,
                    challenger=arm,
                    baseline=base,
                    metric=metric,
                    matched=n,
                    games=len(groups),
                    delta=sum(x[1] for x in groups.values()) / n,
                    ci_low=lo,
                    ci_high=hi,
                    family="eight primary" if primary else "secondary",
                )
            )
        for k, totals in sorted(self.bins.items()):
            s, cat, per, arm, cls, band = k
            n = totals["n"]
            calibration.append(
                dict(
                    season=s,
                    target=cat,
                    period=per,
                    model=arm,
                    observed_class=cls,
                    probability_from=band / 10,
                    probability_through=(band + 1) / 10,
                    n=n,
                    games=len(self.reliability_games[k]),
                    mean_p=totals["sum_p"] / n,
                    observed=totals["hits"] / n,
                    calibration_gap=(totals["sum_p"] - totals["hits"]) / n,
                )
            )
        return {"scores": scores, "paired": paired, "calibration": calibration}


def replay_original_halves(root, players):
    old = src.read_json(root, "halves_cases")
    index = src.unique_index(players, lambda r: (r["event"], r["team"], r["gsis_id"]))
    book = Book()
    out = []
    for r in old:
        matched = index[r["event"], r["team"], r["gsis_id"]]
        wk = r["week"]
        prior = [
            p
            for p in players
            if p["season"] == 2026
            and p["position"] == "QB"
            and p["week"] < wk
            and p["halves_100"] is not None
        ]
        own = sorted(
            [p for p in prior if p["gsis_id"] == r["gsis_id"] and p["team"] == r["team"]],
            key=lambda p: (p["week"], p["event"]),
        )[-8:]
        league = half_law(prior, (1, 1, 1))
        raw = half_law(own)
        if (
            raw != r["player_recent8"]
            or half_law(prior) != r["league_QB"]
            or matched["halves_100"] != r["halves_100"]
        ):
            raise ValueError("Original paired-half law or score identity mismatch")
        v = dict(
            season=2026,
            week=wk,
            event=r["event"],
            team=r["team"],
            player=r["gsis_id"],
            target="halves_100",
            period="GAME",
            actual=r["halves_100"],
            outcome_state="verified sourced positive appearance",
            forecasts={
                "player_recent8": classify(raw),
                "league_history": classify(r["league_QB"]),
                "player_league_shrink3": classify(half_law(own, [3 * x for x in league])),
                "player_dirichlet1": classify(half_law(own, (1, 1, 1))),
            },
        )
        book.update(v)
        out.append(v)
    return out, book.export()


def write_cases(stream, rows, book):
    h, count = sha256(), 0
    for case in rows:
        book.update(case)
        raw = (json.dumps(case, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
        stream.write(raw)
        h.update(raw)
        count += 1
    return count, h.hexdigest()


def evaluate(root, out):
    if sha256(REG.read_bytes()).hexdigest() != REGISTERED:
        raise ValueError("Registered expanded-control methods changed")
    players, teams, sched, checks = src.sources(root)
    if out.resolve().is_relative_to(ROOT):
        raise ValueError("Case-level expanded evidence must stay outside the public repository")
    out.mkdir(parents=True, exist_ok=True)
    book = Book()
    with (out / "case-forecasts.ndjson.gz").open("wb") as target:
        with gzip.GzipFile(fileobj=target, mode="wb", filename="", mtime=0, compresslevel=6) as stream:
            count, case_digest = write_cases(stream, cases(players, teams, sched), book)
    scores = book.export()
    original, original_scores = replay_original_halves(root, players)
    dump(out / "original-halves-cases.json", original)
    dump(out / "input-checks.json", checks)
    receipt = {
        "registration": REGISTRATION_COMMIT,
        "registration_sha256": REGISTERED,
        "source_lock_sha256": sha256(src.LOCK.read_bytes()).hexdigest(),
        "cases": count,
        "case_ndjson_sha256": case_digest,
        "original_cohort": original_scores,
        **scores,
        "input_checks": checks,
        "fit_count": 0,
        "prospective_new_issue": None,
    }
    dump(out / "results.json", receipt)
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    result = evaluate(args.inputs, args.out)
    print(json.dumps({k: result[k] for k in ("registration", "cases", "case_ndjson_sha256")}))
