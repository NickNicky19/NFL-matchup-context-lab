"""Score preserved exact terms and publish aggregate historical outcomes only."""

from collections import Counter, defaultdict
from fractions import Fraction
from itertools import groupby
import json
import gzip
import math

import numpy as np

from .s77_windows import digest, encode, gz_records, put
from .s79_residual_scores import binary_auc
from .s81a_recovered_score import list_panel, scopes
from .s82_eval import (
    MARKET,
    MILESTONE,
    MODELS,
    PROTOCOL,
    WEEKLY,
    direction,
)
from .s82_eval_inference import brier_pair, brier_summary, cross_book, list_pair


def canonical_team(code):
    return "LA" if code == "LAR" else code


PARTICIPATION_SHA = "f1ab3492a388c162881cd171b023eeb060c17deb6a2082e31c928f2282041c45"


def participation_table(path):
    if digest(path) != PARTICIPATION_SHA:
        raise ValueError("Changed participation witness")
    with gzip.open(path, "rt") as stream:
        data = json.load(stream)
    if (
        data["original_labels_sha256"]
        != "b70f944a2722b51d77fd3a93ceeae40e87d06db7ebfa0daab6ebe93c83a86fb7"
    ):
        raise ValueError("Incorrect grade parent")
    table = {(x["event"], x["athlete"]): x for x in data["cases"]}
    if len(table) != len(data["cases"]):
        raise ValueError("Duplicate participation witness")
    return table


def check_recovered(raw, record, q):
    cat = record["category"]
    required = ("event", "athlete", "team", "opponent", "position")
    if (
        not q
        or any(q[k] != record[k] or raw[k] != record[k] for k in required)
        or q["espn_player"] != raw["espn_player"]
    ):
        raise ValueError(
            "Independent historical witness does not identify this participant"
        )
    if q["terminal_event"] != "STATUS_FINAL":
        raise ValueError("Postgame participation witness is not a terminal final")
    plays = q["source_plays"]
    pfr = q["pfr"] or {}
    if raw["state"] == "dnp":
        m = q.get("terminal_roster_member") or {}
        if (
            not m.get("did_not_play")
            or m.get("starter")
            or any(pfr.values())
            or q["weekly_exist"]
            or plays
        ):
            raise ValueError(
                "DNP contradicts a terminal roster or received participation evidence"
            )
        return None
    role = q.get("role_receipt") or {}
    if (
        role.get("event") != record["event"]
        or role.get("player") != record["athlete"]
        or role.get("confirmed") != record["position"]
        or role.get("strict_v3") != record["position"]
        or q["weekly_position"] != record["position"]
        or role.get("off_snap") != pfr.get("offense_snaps")
        or pfr.get("offense_snaps", 0) <= 0
        or canonical_team(q["pfr_team"]) != canonical_team(record["team"])
    ):
        raise ValueError("Missing or inconsistent offense/role evidence")
    if any(canonical_team(t) != canonical_team(record["team"]) for _, t, _ in plays):
        raise ValueError("Player-play credits assigned to a different team")
    weekly = q["weekly"][cat]
    total = sum(Fraction(str(credits.get(cat, 0))) for _, _, credits in plays)
    if weekly in (None, "") or not total == Fraction(str(weekly)) == Fraction(
        str(raw["actual"])
    ) == Fraction(str(role["official_credits"].get(cat, 0))):
        raise ValueError("Official weekly, play, reported or role totals differ")
    return dict(
        role=record["position"],
        team=record["team"],
        opponent=record["opponent"],
        full={cat: total},
    )


def official_labels(rows, outcomes, census, participation=None):
    if outcomes is None:
        raise ValueError("An independent positive-use outcome edition is required")
    vendor = {}
    for o in gz_records(outcomes):
        k = o["event"], o["athlete"], o["category"]
        if k in vendor:
            raise ValueError("Duplicate qualified outcome")
        vendor[k] = o
    final = {}
    for r in gz_records(census):
        if r["season"] == 2026 and r["role"] != "Team":
            k = r["event"], r["player"]
            if k in final:
                raise ValueError("Repeated athlete-game in original census")
            final[k] = r
    labels = {}
    for r in rows:
        key = r["event"], r["athlete"], r["category"]
        raw = vendor.get(key, {})
        value = raw.get("actual")
        old = final.get(key[:2])
        if raw.get("external_credit_witness"):
            if participation is None:
                raise ValueError("Missing independent participation edition")
            recovered = check_recovered(raw, r, participation.get(key[:2]))
            if recovered is not None:
                if old is not None and old["full"].get(r["category"]) not in (
                    None,
                    recovered["full"][r["category"]],
                ):
                    raise ValueError("Contradictory first-edition known result")
                old = recovered
        if value is None:
            state = "dnp" if raw.get("state") == "dnp" else "unknown"
        else:
            if (
                old is None
                or old["role"] != r["position"]
                or canonical_team(old["team"]) != canonical_team(r["team"])
                or canonical_team(old["opponent"]) != canonical_team(r["opponent"])
            ):
                raise ValueError(
                    "Official final identity differs from normalized offer"
                )
            actual = Fraction(str(value))
            if old["full"].get(r["category"]) is None or actual != Fraction(
                str(old["full"][r["category"]])
            ):
                raise ValueError(
                    "Official final value differs from positive-use independent census"
                )
            if r["frame"] == MILESTONE:
                state = "attained" if actual >= Fraction(r["line"]) else "missed"
            else:
                line = Fraction(r["line"])
                state = (
                    "over" if actual > line else "under" if actual < line else "push"
                )
            value = str(actual)
        labels[r["case"]] = dict(
            case=r["case"],
            actual=value,
            state=state,
            source=raw.get(
                "reason", raw.get("statistical_source", "unresolved official outcome")
            ),
        )
    return labels


def numerical(rows, method, labels):
    unique = {}
    for r in rows:
        if method not in r["points"]:
            continue
        key = (r["athlete"], r["event"], r["category"])
        value = (r["points"][method], labels[r["case"]]["actual"])
        if key in unique and unique[key][0] != value:
            raise ValueError(
                "Point or final differs across terms of one statistical event"
            )
        unique[key] = (value, r)
    known = [
        (float(Fraction(p) - Fraction(v)), r)
        for (p, v), r in unique.values()
        if v is not None
    ]
    errors = [e for e, r in known]
    return dict(
        eligible_terms=len(rows),
        issued_stat_events=len(unique),
        known=len(known),
        unknown=len(unique) - len(known),
        mae=float(np.mean(np.abs(errors))) if errors else None,
        rmse=float(np.sqrt(np.mean(np.square(errors)))) if errors else None,
        bias=float(np.mean(errors)) if errors else None,
        **scopes([r for _, r in known]),
    )


def probability(rows, method, labels):
    states = Counter()
    bins = defaultdict(list)
    ordinary = defaultdict(Counter)
    ys = []
    ps = []
    binary_log = []
    multi = []
    logs = []
    graded = []
    issued = direct = 0
    for r in rows:
        binary = Fraction(r["law_threshold"]).denominator != 1
        law = (
            ([Fraction(1, 2), Fraction(0), Fraction(1, 2)] if binary else None)
            if method == "neutral"
            else r["laws"].get(method)
        )
        if law is None:
            continue
        law = [Fraction(x) for x in law]
        if sum(law) != 1 or min(law) < 0 or binary and law[1]:
            raise ValueError("Incoherent law")
        issued += 1
        direct += method != MODELS[1] or not r["personal_fallback"]
        st = labels[r["case"]]["state"]
        states[st] += 1
        chosen = direction(law)
        if r["frame"] == MILESTONE:
            chosen = "at_least" if chosen == "over" else None
        if chosen in r["sides"]:
            flag = st
            if st in ("attained", "missed"):
                flag = "wins" if st == "attained" else "losses"
            elif st in ("under", "over"):
                flag = "wins" if chosen == st else "losses"
            ordinary[chosen][flag] += 1
        if st in ("unknown", "dnp"):
            continue
        y = {"attained": 2, "missed": 0, "over": 2, "under": 0, "push": 1}[st]
        graded.append(r)
        ll = -math.log(float(law[y])) if law[y] else math.inf
        multi.append(float(sum((p - int(i == y)) ** 2 for i, p in enumerate(law))))
        logs.append(ll)
        if binary:
            if y == 1:
                raise ValueError("Impossible statistical tie")
            ps.append(float(law[2]))
            ys.append(int(y == 2))
            binary_log.append(ll)
            bins[min(9, int(10 * law[2]))].append((float(law[2]), ys[-1], r["event"]))

    def avg(a):
        return float(np.mean(a)) if a else None

    def log_score(ls):
        inf = sum(math.isinf(x) for x in ls)
        return dict(
            value=None if inf else avg(ls),
            state="infinite" if inf else "finite" if ls else "unavailable",
            zero_mass=inf,
        )

    brier = avg([(p - y) ** 2 for p, y in zip(ps, ys)])
    score = dict(
        eligible=len(rows),
        issued=issued,
        abstained=len(rows) - issued,
        direct=direct,
        fallback=issued - direct,
        graded=len(graded),
        states=dict(states),
        binary_graded=len(ps),
        binary_brier=brier,
        binary_log_loss=log_score(binary_log),
        multiclass_sum_brier=avg(multi),
        log_loss=log_score(logs),
        binary_auc=binary_auc(np.array(ps), np.array(ys)) if ys else None,
        mean_more=avg(ps),
        observed_more=avg(ys),
        calibration_bias=avg(ps) - avg(ys) if ps else None,
        **scopes(graded),
    )
    rates = [
        dict(
            binary_bin=k,
            graded=len(z),
            observed_more=avg([y for _, y, _ in z]),
            mean_more=avg([p for p, _, _ in z]),
            games=len({g for _, _, g in z}),
        )
        for k, z in sorted(bins.items())
    ]
    complete = []
    for side in ("all", *sorted({s for r in rows for s in r["sides"]})):
        tally = sum(ordinary.values(), Counter()) if side == "all" else ordinary[side]
        eligible = len(rows) if side == "all" else sum(side in r["sides"] for r in rows)
        n = sum(tally.values())
        dec = tally["wins"] + tally["losses"]
        complete.append(
            dict(
                side=side,
                eligible=eligible,
                issued=n,
                abstained=eligible - n,
                wins=tally["wins"],
                losses=tally["losses"],
                pushes=tally["push"],
                dnp=tally["dnp"],
                unknown=tally["unknown"],
                wins_per_eligible=tally["wins"] / eligible if eligible else None,
                decided=dec,
                decided_accuracy=tally["wins"] / dec if dec else None,
            )
        )
    return score, rates, complete


def summarize(predictions, orders, labels):
    lookup = {r["case"]: r for r in predictions}
    if len(lookup) != len(predictions) or set(labels) != set(lookup):
        raise ValueError("Changed or duplicate forecast IDs")
    base = dict(
        schema="s82-comparison-results/1",
        registration=PROTOCOL,
        probability=[],
        reliability=[],
        ordinary=[],
        points=[],
        population=[],
        brier_pairs=[],
        cross_book=[],
        selection=[],
        selection_pairs=[],
    )
    strata = defaultdict(list)
    for r in predictions:
        for cat in ("all", r["category"]):
            strata[r["frame"], r["book"], cat].append(r)
    pooled = defaultdict(list)
    for (frame, book, cat), terms in sorted(strata.items()):
        d = dict(frame=frame, book=book, category=cat)
        base["population"].append(
            d
            | dict(
                eligible=len(terms),
                states=dict(Counter(labels[r["case"]]["state"] for r in terms)),
                **scopes(terms),
            )
        )
        for mask, subset, methods in (
            ("full", terms, (*MODELS, "neutral")),
            (
                "paired-price",
                [
                    r
                    for r in terms
                    if MARKET in r["laws"] and all(m in r["laws"] for m in MODELS)
                ],
                (*MODELS, "neutral", MARKET),
            ),
            (
                "player-supported",
                [
                    r
                    for r in terms
                    if MODELS[1] in r["laws"] and not r["personal_fallback"]
                ],
                (*MODELS, "neutral"),
            ),
            (
                "league-fallback",
                [r for r in terms if r["personal_fallback"]],
                (*MODELS, "neutral"),
            ),
        ):
            if mask != "full" and not subset:
                continue
            for method in methods:
                key = d | dict(mask=mask, method=method)
                p, b, o = probability(subset, method, labels)
                base["probability"].append(key | p)
                if mask in ("full", "paired-price"):
                    base["reliability"].extend(key | row for row in b)
                    base["ordinary"].extend(key | row for row in o)
                if cat != "all" and method in MODELS:
                    base["points"].append(key | numerical(subset, method, labels))
            if mask not in ("full", "paired-price"):
                continue
            refs = [MODELS[0], "neutral"] if mask == "full" else [MARKET]
            for ref in refs:
                multiple = (
                    3
                    if (frame, book, cat, ref)
                    == (WEEKLY, "draftkings", "all", MODELS[0])
                    else 1
                )
                contrib = brier_pair(subset, labels, ref, MODELS[1], multiple)
                base["brier_pairs"].append(
                    d
                    | dict(mask=mask, reference=ref, challenger=MODELS[1])
                    | brier_summary(contrib, multiple)
                )
                if mask == "paired-price" and frame == WEEKLY:
                    pooled[cat].extend(contrib)
    base["cross_book"] = [
        dict(
            category=cat,
            frame=WEEKLY,
            mask="paired-price",
            reference=MARKET,
            challenger=MODELS[1],
        )
        | cross_book(c)
        for cat, c in sorted(pooled.items())
    ]
    by_order = defaultdict(list)
    for o in orders:
        by_order[
            tuple(o[k] for k in ("book", "category", "mask", "comparison", "side"))
        ].append(o)
    for k, group in sorted(by_order.items()):
        d = dict(zip(("book", "category", "mask", "comparison", "side"), k))
        for m, individual in groupby(
            sorted(group, key=lambda o: o["method"]), key=lambda o: o["method"]
        ):
            pack = list(individual)
            base["selection"].append(
                d | dict(method=m) | list_panel(pack, labels, lookup)
            )
        refs = [MODELS[0]] if d["mask"] == "full" else [MARKET]
        for ref in refs:
            multiple = (
                3
                if k[0] == "draftkings"
                and k[1] == "all"
                and k[2] == "full"
                and k[3] == "complete-policy"
                and k[4] != "mixed"
                else 1
            )
            base["selection_pairs"].append(
                d
                | dict(reference=ref, challenger=MODELS[1])
                | list_pair(group, labels, lookup, ref, MODELS[1], multiple)
            )
    return base


def grade_transitions(previous, labels):
    if set(previous) != set(labels):
        raise ValueError("A grade edition added or deleted a frozen case")
    changes = Counter()
    for case, old in previous.items():
        new = labels[case]
        if (old["actual"], old["state"]) == (new["actual"], new["state"]):
            continue
        if (
            old["state"] != "unknown"
            or old["actual"] is not None
            or new["state"]
            not in ("over", "under", "push", "attained", "missed", "dnp")
        ):
            raise ValueError(
                "This edition allows only independently qualified updates to formerly unresolved cases"
            )
        if (new["state"] == "dnp") != (new["actual"] is None):
            raise ValueError("Invalid recovered DNP or missing statistic")
        changes[new["state"]] += 1
    return dict(sorted(changes.items()))


def score(terms, census, outcomes, private, public, edition="v1", witness=None):
    lock = json.loads((private / "freeze.json").read_bytes())
    if (
        lock["registration"] != PROTOCOL
        or lock["blinded_source"] != digest(terms)
        or lock["training_source"] != digest(census)
        or lock["predictions"] != digest(private / "predictions.ndjson.gz")
        or lock["orders"] != digest(private / "orders.ndjson.gz")
    ):
        raise ValueError("Changed blinded inputs, forecasts or order")
    rows = list(gz_records(private / "predictions.ndjson.gz"))
    orders = list(gz_records(private / "orders.ndjson.gz"))
    if edition == "v2" and witness is None:
        raise ValueError(
            "Grade v2 needs an independently locked participation reference"
        )
    facts = participation_table(witness) if witness is not None else None
    labels = official_labels(rows, outcomes, census, facts)
    previous = None
    label_path = private / "labels.ndjson.gz"
    if edition == "v2":
        original = {r["case"]: r for r in gz_records(label_path)}
        changes = grade_transitions(original, labels)
        previous = dict(
            edition="v1",
            labels=digest(label_path),
            newly_qualified=changes,
            participation_witness=digest(witness),
        )
        label_path = private / "labels-v2.ndjson.gz"
    put(label_path, [labels[k] for k in sorted(labels)], immutable=True)
    report = summarize(rows, orders, labels)
    report["source_locks"] = {
        **{k: v for k, v in lock.items() if k != "funnel"},
        "grades": digest(outcomes),
        "labels": digest(label_path),
        "freeze": digest(private / "freeze.json"),
    }
    if previous is not None:
        report["source_locks"]["prior_grade_edition"] = previous
    report["scored_originals"] = dict(
        Website=0,
        A=0,
        B=0,
        C=0,
        native_entry_settlements=0,
        financial_return_observations=0,
        qualification="Newly recovered book snapshots and 2025-donor reconstructions. Original matched forecasts require the same venue/terms/action/issue; the prior Pinnacle crosswalk is audited separately.",
    )
    public.mkdir(parents=True, exist_ok=True)
    for key, parts in {
        "probability": ["probability", "reliability", "brier_pairs", "cross_book"],
        "selection": ["ordinary", "selection", "selection_pairs"],
        "coverage": ["population", "points"],
    }.items():
        out = {
            k: report[k]
            for k in (
                "schema",
                "registration",
                "source_locks",
                "scored_originals",
                *parts,
            )
        }
        (public / ("eval-" + key + ".json")).write_bytes(encode(out))
    return report
