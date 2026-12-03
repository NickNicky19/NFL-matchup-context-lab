"""Replay saved H1 residual laws with outcome-blind tactical recentering and list construction."""

from bisect import bisect_left
from collections import defaultdict
from math import floor, log
from pathlib import Path
from random import Random
from statistics import mean
import argparse
import json

from .evaluate import c_action_law
from .law_evidence import Evidence
from .probability_audit import CAPTURE, LOCK, unpack, verify_scope
from .probability_audit_selectors import prepare_cases, verify_frozen_lists, bind_outcomes, tallies
from .tactical_credits import Ledger, team
from .tactical_inputs import digest, put, private
from .tactical_study import History, CATEGORIES

ARMS = ("0_raw", "0_cal", "1_cal", "neutral", "tactical")
BINS = ((0, 0.5), (0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.0))
SIDES = ("over", "under")


def probability(bank, line, point):
    if line < 0.5 or line % 1 != 0.5:
        raise ValueError("The saved law requires an exact positive half point")
    errors = bank["e_cents"]
    if len(errors) < 30 or bank["games"] < 5:
        return None
    cut = 100 * (floor(line) + 1) - 50 - int(round(100 * point))
    return (len(errors) - bisect_left(errors, cut)) / len(errors)


def over(r, arm):
    if arm == "tactical":
        return r["tactical_over"]
    law = c_action_law(r["probs"][arm])
    return law.over if law else None


def forecasts(rows, banks, plays, ledger):
    hist = History()
    home = {g: team(r["home_team"]) for g, r in ledger.games.items()}
    prior = defaultdict(list)
    for play in plays:
        prior[play[0]].append(play)
    subjects = defaultdict(list)
    for r in rows:
        subjects[r["week"]].append(r)
    for wk in range(1, 13):
        for r in subjects[wk]:
            bank = banks["|".join((r["k"], r["source"], "0"))]
            point = r["points"]["0"]
            original = probability(bank, r["line"], point)
            if original != over(r, "0_raw"):
                raise ValueError("Saved raw C marginal differs on original point")
            r.update(
                tactical_over=original, tactical_point=point, tactical_applied=False, feature_week=wk - 1
            )
            if r["source"] != "literal_saved_provider_projection" or r["k"] not in CATEGORIES:
                continue
            g = ledger.espn.get(r["g"])
            t, o = team(r["team"]), team(r["opp"])
            if not g or ledger.games[g]["week"] != str(wk) or not ledger.side(g, t, o):
                raise ValueError("Historical H1 case disagrees with event and teams")
            player = ledger.sleeper.get((wk, t, r["p"]))
            if player and original is not None:
                f = hist.issue(wk, player, t, o, r["k"], "home" if home[g] == o else "away")
                if "tactical_factor" in f:
                    point = round(point * f["tactical_factor"], 2)
                    r.update(
                        tactical_applied=True,
                        tactical_point=point,
                        tactical_over=probability(bank, r["line"], point),
                        gsis=player,
                        **f,
                    )
        hist.learn_week(wk, prior[wk], home)


def order_lists(rows):
    groups = defaultdict(list)
    for r in rows:
        p = r["tactical_over"]
        if p is None:
            continue
        side = r["selector"]["webside"]
        if side:
            groups[r["week"], "tactical_website_mask", side].append(
                (-(p if side == "over" else 1 - p), r["id"])
            )
        if r["selector"]["arms"]["0"] and p != 0.5:
            groups[r["week"], "tactical_c0_mask", "over" if p > 0.5 else "under"].append(
                (-max(p, 1 - p), r["id"])
            )
    lists = []
    for week in range(9, 13):
        for method in ("tactical_website_mask", "tactical_c0_mask"):
            for side in SIDES:
                seen = set()
                ids = []
                pool = sorted(groups[week, method, side])
                for _, i in pool:
                    player = rows[i]["p"]
                    if player not in seen:
                        ids.append(i)
                        seen.add(player)
                    if len(ids) == 12:
                        break
                lists.append(dict(week=week, method=method, side=side, ids=ids, pool=len(pool)))
    return lists


def block_interval(rows, values, unit):
    by = defaultdict(list)
    for r, v in zip(rows, values, strict=True):
        by[r[unit]].append(v)
    groups = [(sum(by[k]), len(by[k])) for k in sorted(by)]
    if len(groups) < 2:
        return None, None
    rng = Random(20261203)
    draws = []
    for _ in range(1000):
        sample = rng.choices(groups, k=len(groups))
        draws.append(sum(v for v, n in sample) / sum(n for v, n in sample))
    draws.sort()
    return draws[8], draws[-9]


def score(rows, arm):
    issued = [r for r in rows if over(r, arm) is not None]
    matched = [r for r in issued if r["y"] is not None]
    probs = [over(r, arm) for r in matched]
    y = [r["y"] for r in matched]
    mass = [p if v else 1 - p for p, v in zip(probs, y)]
    return dict(
        eligible=len(rows),
        available=len(issued),
        abstained=len(rows) - len(issued),
        outcome_known=sum(r["y"] is not None for r in rows),
        scored=len(matched),
        coverage=len(matched) / len(rows) if rows else None,
        unknown=sum(r["verdict"] == "UNKNOWN" for r in rows),
        dnp=sum(r["verdict"] == "DNP" for r in rows),
        push=sum(r["verdict"] == "PUSH" for r in rows),
        decisive_ties=sum(over(r, arm) == 0.5 for r in issued),
        games=len({r["g"] for r in matched}),
        weeks=len({r["week"] for r in matched}),
        players=len({r["p"] for r in matched}),
        brier=mean((p - v) ** 2 for p, v in zip(probs, y)) if y else None,
        log_loss=mean(-log(p) for p in mass) if mass and min(mass) > 0 else None,
        infinite_log_loss=0 in mass,
        probability_bias=mean(p - v for p, v in zip(probs, y)) if y else None,
        correct=sum(p != 0.5 and (p > 0.5) == bool(v) for p, v in zip(probs, y)),
        decided=sum(p != 0.5 for p in probs),
    )


def confidence(rows):
    result = []
    for side in SIDES:
        for low, high in BINS:
            issued = []
            for r in rows:
                p = r["tactical_over"]
                if p is None:
                    continue
                p = p if side == "over" else 1 - p
                if low <= p and (p < high or high == 1 and p == 1):
                    issued.append((r, p))
            known = [(r, p) for r, p in issued if r["y"] is not None]
            outcomes = [int(r["verdict"] == side.upper()) for r, p in known]
            hit = mean(outcomes) if known else None
            bounds = block_interval([r for r, p in known], outcomes, "g") if known else (None, None)
            result.append(
                dict(
                    side=side,
                    group=f"{low:.0%}–{high:.0%}",
                    available=len(issued),
                    known=len(known),
                    hit=hit,
                    prediction=mean(p for r, p in known) if known else None,
                    gap=hit - mean(p for r, p in known) if known else None,
                    lower=bounds[0],
                    upper=bounds[1],
                    games=len({r["g"] for r, p in known}),
                    weeks=len({r["week"] for r, p in known}),
                    coverage=len(issued) / len(rows),
                    status="Exposed statistical side reliability",
                    season=2026,
                )
            )
    return result


def selection_grades(rows, lists):
    result = []
    for model in sorted({s["method"] for s in lists}):
        for side in SIDES:
            matching = [s for s in lists if s["method"] == model and s["side"] == side]
            for k in (1, 3, 6, 12):
                for wk in (9, 10, 11, 12, None):
                    periods = [s for s in matching if wk is None or wk == s["week"]]
                    values = [tallies([rows[i] for i in s["ids"][:k]], side) for s in periods]
                    counts = {
                        key: sum(t[key] for t in values)
                        for key in ("selected", "decided", "wins", "losses", "unknown", "dnp", "push")
                    }
                    counts.update(
                        tickets_won=sum(t["wins"] == k for t in values),
                        tickets_lost=sum(t["losses"] > 0 and t["selected"] == k for t in values),
                        tickets_unresolved=sum(
                            t["selected"] == k and t["wins"] != k and t["losses"] == 0 for t in values
                        ),
                    )
                    result.append(
                        dict(
                            week=wk,
                            season=2026,
                            model=model,
                            side=side,
                            capacity=k,
                            unfilled=k * len(periods) - counts["selected"],
                            games=len({rows[i]["g"] for s in periods for i in s["ids"][:k]}),
                            weeks=len(periods),
                            status="Statistical grades only",
                            **counts,
                        )
                    )
    return result


def run(source, external, inputs, out):
    private(out)
    e = Evidence(source, registry=LOCK)
    receipt = verify_scope(e)
    rows = unpack(e, CAPTURE)
    ref = unpack(e, "H1_WEBSITE_REFERENCE.json.gz")
    orig = unpack(e, "ordered-lists.json.gz")
    verify_frozen_lists(rows, orig, ref, prepare_cases(rows, ref))
    ledger = Ledger(external, external / "play_stats_2026.rds")
    forecasts(
        rows,
        unpack(e, "fit.json.gz")["banks"],
        json.loads((inputs / "efficiency_cases.json").read_bytes()),
        ledger,
    )
    planned = order_lists(rows)
    members = [*orig, *planned]
    put(out / "h1_lists_pregrade.json", members)
    receipt["order_sha256"] = digest((out / "h1_lists_pregrade.json").read_bytes())
    bind_outcomes(rows, unpack(e, "outcomes.json.gz"))
    scores = []
    for cohort, subset in [("all", rows)] + [
        (k, [r for r in rows if r["k"] == k and r["tactical_applied"]]) for k in CATEGORIES
    ]:
        for arm in ARMS:
            s = dict(
                category=cohort, model=arm, season=2026, status="Development-exposed", **score(subset, arm)
            )
            if arm == "tactical":
                matched = [
                    r
                    for r in subset
                    if r["y"] is not None and r["tactical_over"] is not None and over(r, "0_raw") is not None
                ]
                diff = [
                    (r["tactical_over"] - r["y"]) ** 2 - (over(r, "0_raw") - r["y"]) ** 2 for r in matched
                ]
                if diff:
                    s["delta_raw"] = mean(diff)
                    for label, field in [("game", "g"), ("week", "week")]:
                        s[label + "_low"], s[label + "_high"] = block_interval(matched, diff, field)
            scores.append(s)
    summary = dict(scores=scores, confidence=confidence(rows), selections=selection_grades(rows, members))
    put(out / "h1_tables.json", summary)
    put(out / "h1_cases_private.json", rows)
    receipt.update(
        cases=len(rows),
        modified=sum(r["tactical_applied"] for r in rows),
        saved_lists=len(orig),
        new_lists=len(planned),
        known=sum(r["y"] is not None for r in rows),
        new_fits=0,
        venue_settlements=0,
    )
    put(out / "h1_receipt.json", receipt)
    return receipt


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "external", "inputs", "out"):
        cli.add_argument("--" + name, type=Path, required=True)
    print(json.dumps(run(**vars(cli.parse_args())), sort_keys=True))
