"""Independently verify Section 80 case accounting, cutoff support, and capacity results."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import json
from pathlib import Path

from .s79_qa import keyed, require, rows, sha
from .s80_qa_orders import PRIMARY, independently_rank

CAPACITIES = (1, 2, 3, 4, 5, 6, 10, 12, 20)


def score(choices, labels, capacity):
    require(capacity > 0 and len(set(i for i, _ in choices)) == len(choices), "Duplicate case or invalid capacity")
    result = Counter()
    for i, side in choices[:capacity]:
        require(side in ("over", "under"), "Invalid chosen side")
        state = labels[i]
        if state in ("over", "under"):
            state = "wins" if state == side else "losses"
        require(state in ("wins", "losses", "dnp", "unknown", "pushes"), "Invalid outcome")
        result[state] += 1
    result["filled"] = sum(result.values())
    result["unfilled"] = capacity - result["filled"]
    result["fully_graded"] = int(result["wins"] + result["losses"] + result["pushes"] == capacity)
    result["all_hit"] = int(result["wins"] == capacity)
    return result


def source_labels(s78):
    base = s78 / "input/section77/materials/section77/intake"
    offers = keyed(rows(base/"offers.ndjson.gz"), lambda o:o["offer_id"])
    raw = keyed(rows(base/"labels.ndjson.gz"),lambda g:g["offer_id"])
    labels = {}
    for i, o in offers.items():
        g = raw[i]
        y = g["actual"]
        if g["state"] == "statistical DNP":
            require(y is None, "DNP carries a numeric credit")
            state = "dnp"
        elif y is None or not g["offensive_appearance"]:
            state = "unknown"
        else:
            d = Fraction(str(y)) - Fraction(str(o["line"]))
            state = "over" if d > 0 else "under" if d < 0 else "pushes"
        labels[i] = state
    return offers, labels


def validate_histories(s78, private, public):
    offers, grades = source_labels(s78)
    mass = {}
    for clock, length, i, n, d in rows(private/"exact-window-masses.ndjson.gz"):
        key = clock, length, i
        require(key not in mass and d > 0 and 0 <= n <= d and offers[i]["edition"] == "original_preslate", "Bad frozen window law")
        if length and clock == "calendar":
            require(offers[i]["week"] > length, "Calendar window exceeds earlier available weeks")
        mass[key] = Fraction(n,d)
    by_key = {}
    firstsix = {}
    for r in rows(private/"window-orders.ndjson.gz"):
        side = r["side"]
        picks = r["selection"]
        actors = [offers[i]["gsis"] for i,_ in picks]
        require(len(actors) == len(set(actors)) and len(picks) <= 20, "Window order changed athlete capacity")
        prev = None
        for i, s in picks:
            p = mass[r["clock"],r["arm"],i]
            require(s in ("over","under") and (s == "over") == (p > Fraction(1,2)) and p != Fraction(1,2),
                    "Window side or exact neutral handling differs")
            require(side in (s,"mixed") and r["week"] == offers[i]["week"], "Window scope mismatch")
            if r["ref"] is not None:
                require((r["clock"], r["window"], i) in mass and (r["clock"],r["ref"],i) in mass,
                        "Selected an offer outside matched support")
            key = (-max(p,1-p),i)
            require(prev is None or prev < key, "Wrong exact window rank")
            prev = key
        if r["contrast"] == "own":
            key = tuple(r[k] for k in ("clock","window","mask","week","category","side"))
            require(key not in by_key, "Duplicate own week")
            by_key[key] = r
        if (r["contrast"],r["clock"],r["window"],r["ref"],r["week"],r["mask"],r["category"]) == (
            "adjacent","calendar",11,10,12,"reported-both-sides","all"):
            firstsix[r["arm"],side] = dict(score(picks,grades,6))
    weekly = 0
    for r in rows(public/"history-weekly.ndjson.gz"):
        key = tuple(r[k] for k in ("clock","window","mask","week","category","side"))
        private_row = by_key[key]
        metrics = score(private_row["selection"],grades,r["capacity"])
        keys = ("wins","losses","dnp","unknown","pushes","fully_graded","all_hit","unfilled","filled")
        require(all(r[k] == metrics[k] for k in keys) and r["requested"] == r["capacity"] and
                r["correct_per_slot"] == metrics["wins"]/r["requested"] and
                r["possible_correct_per_slot"] == (metrics["wins"]+metrics["unknown"])/r["requested"],
                "Weekly historical denominator, counts, bounds or list success differs")
        weekly += 1
    return dict(exact_mass_records=len(mass), verified_own_weekly_capacity_rows=weekly,
                independently_regraded_w12_10_vs_11={f"{n}-{s}":v for (n,s),v in sorted(firstsix.items())})


def verify_bridges(s78, policy, public):
    grade = {}
    for d in rows(s78/"evidence/mixtures/grade-join.ndjson.gz"):
        state = d["statistical_side"]
        grade[d["case_id"]] = {"push":"pushes","statistical_dnp":"dnp"}.get(state,state)
    ledger = defaultdict(Counter)
    for r in rows(policy/"orders.ndjson.gz"):
        if r["comparison"] not in PRIMARY or r["category"] != "all" or r["side"] == "mixed":
            continue
        for capacity in (6,12):
            wins = score(r["members"],grade,capacity)["wins"]
            for period in ("all",r["week"]):
                ledger[period,r["comparison"],r["side"],capacity][r["scope"],r["arm"]] += wins
    result = json.loads((public/"mechanism-results.json").read_bytes())
    checks = 0
    for r in result["bridges"]:
        if r["side"] == "mixed" or r["method"] not in PRIMARY:
            continue
        v = ledger[r["week"],r["method"],r["side"],r["capacity"]]
        native, fixed, complete = v["ranking-only","website"],v["ranking-only","challenger"],v["complete-policy","challenger"]
        expected = [native,fixed,complete,fixed-native,complete-fixed,complete-native]
        require(expected == [r[k] for k in ("reference_wins","fixed_ranking_wins","complete_policy_wins",
                     "ranking_delta","side_policy_delta","total_delta")], "Attribution or side-policy counts differ")
        checks += 1
    return dict(verified_both_side_attribution_bridges=checks)


def original_term_grades(s78, policy):
    intake = s78/"input/section77/materials/section77/intake/labels.ndjson.gz"
    source = keyed(rows(intake),lambda g:g["offer_id"])
    offers = keyed(rows(s78/"input/section77/retained/windows/offer-index.ndjson.gz"),lambda o:o["case_id"])
    published = keyed(rows(s78/"evidence/mixtures/grade-join.ndjson.gz"),lambda g:g["case_id"])
    results = Counter()
    for row in rows(policy/"case-identity.ndjson.gz"):
        i = row["case_id"]
        o = offers[i]
        source_grade = source[o["offer_id"]]
        y = source_grade["actual"]
        if y is None:
            state = "dnp" if source_grade["state"] == "statistical DNP" else "unknown"
        else:
            require(source_grade["state"] != "statistical DNP", "Nonappearance carries a numerical outcome")
            margin = Fraction(str(y))-Fraction(str(o["line"]))
            state = "over" if margin > 0 else "under" if margin < 0 else "push"
            if not source_grade["offensive_appearance"]:
                results["known_statistic_offensive_use_unconfirmed"] += 1
        require(published[i]["statistical_side"] == state, "Retained term, statistical grade and policy outcome differ")
        results["checked_source_terms"] += 1
        results[state] += 1
    return dict(sorted(results.items()))


def verify_paired(s78, policy, public):
    import numpy as np

    rows_by_case = keyed(rows(s78/"evidence/mixtures/grade-join.ndjson.gz"), lambda g:g["case_id"])
    grades = {i: g["statistical_side"].replace("push", "pushes") for i,g in rows_by_case.items()}
    cases = keyed(rows(policy/"case-identity.ndjson.gz"),lambda r:r["case_id"])
    orders = {(r["comparison"],r["side"],r["week"],r["arm"]):r["members"][:6]
              for r in rows(policy/"orders.ndjson.gz") if r["scope"] == "complete-policy"
              and r["category"] == "all" and r["side"] != "mixed" and r["comparison"] in PRIMARY}
    summaries = []
    report = json.loads((public/"policy-primary.json").read_bytes())
    for record in report["primary"]:
        comp,side = record["comparison"],record["side"]
        weekly = []
        games = {}
        unknown_min = unknown_max = 0
        for w in record["weeks"]:
            a,b = (orders[comp,side,w,arm] for arm in ("challenger","website"))
            delta = 0
            for selections,sign in ((a,1),(b,-1)):
                for i, s in selections:
                    g = cases[i]["game"]
                    win = int(grades[i] == s)
                    games[g] = games.get(g,0) + sign*win
                    delta += sign*win
            weekly.append(delta)
            unknown_min -= sum(grades[i] == "unknown" for i,_ in set(map(tuple,b))-set(map(tuple,a)))
            unknown_max += sum(grades[i] == "unknown" for i,_ in set(map(tuple,a))-set(map(tuple,b)))
        n = len(weekly)*6
        confirmed = sum(weekly)
        require(weekly == record["week_differences"] and len(games) == record["distinct_selected_game_union"]
                and [confirmed+unknown_min,confirmed+unknown_max] == record["paired_unknown_bounds"],
                "Paired whole-block count or cancellation mismatch")
        for axis, values in (("week",weekly),("game",list(games.values()))):
            engine = np.random.default_rng(8001)
            data = np.asarray(values)
            indexes = engine.integers(len(data), size=(20000,len(data)))
            scores = data[indexes].sum(axis=1)/n
            for family in (4,6):
                tail = .05/(2*family)
                ci = [round(float(v),8) for v in np.quantile(scores,[tail,1-tail])]
                require(ci == record["intervals"][axis][str(family)], "Wrong adjusted game/week interval")
        for arm in ("challenger","website"):
            tally = Counter()
            for w in record["weeks"]:
                tally.update(score(orders[comp,side,w,arm],grades,6))
            observed = record["arms"][arm]
            for k in ("filled","unfilled","wins","losses","unknown","dnp","all_hit"):
                require(tally[k] == observed[k], "Primary arm grading differs")
            require(observed["requested"] == n and observed["correct_per_slot"] == round(tally["wins"]/n,8)
                    and observed["qualified_per_requested"] == round((tally["filled"]-tally["unknown"])/n,8),
                    "Incorrect denominator or treatment of unfilled/unknown slots")
        summaries.append({"comparison":comp,"side":side,"requested":n,"games":len(games),
                          "net_confirmed_wins":confirmed,"paired_unknown_bounds":record["paired_unknown_bounds"]})
    require(len(summaries) == 4, "Incomplete primary comparison family")
    return summaries


def main():
    args = argparse.ArgumentParser(description=__doc__)
    for arg in ("archive", "previous", "private", "public", "out"):
        args.add_argument("--"+arg,type=Path,required=True)
    a=args.parse_args()
    result = {"schema":"section80-codex-independent-reference/1",
              "protocol_sha256":sha(a.public/"qa-protocol.json"),
              "strict_term_grades":original_term_grades(a.archive,a.private/"policy"),
              "statistical_only_term_grades":original_term_grades(a.archive,a.private/"policy/statistical"),
              "primary_orders":independently_rank(a.archive,a.previous,a.private/"policy"),
              "statistical_only_orders":independently_rank(a.archive,a.previous,a.private/"policy/statistical",False),
              "strict_paired_statistics":verify_paired(a.archive,a.private/"policy",a.public),
              "statistical_only_paired_statistics":verify_paired(a.archive,a.private/"policy/statistical",a.public/"policy-statistical"),
              "history":validate_histories(a.archive,a.private/"history",a.public),
              "attribution":verify_bridges(a.archive,a.private/"policy",a.public),
              "scope":"Historical source, fixed-side and own-policy rank and grading checks performed by Codex. Private recipient scientific replay and prospective validation require distinct receipts."}
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True,allow_nan=False)+"\n")


if __name__ == "__main__":
    main()
