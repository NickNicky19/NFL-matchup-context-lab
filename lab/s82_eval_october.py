"""Evaluate the separately registered over-only October source without borrowing another platform's sides."""

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import json
from pathlib import Path

from .s77_windows import ROOT, digest, encode, gz_records, put
from .s81a_recovered import MODELS, TRAIN, direction
from .s81a_recovered_score import list_panel
from .s81_saved_scores import group_loss_bounds
from .s82_eval import CLOCK, attach_laws, board
from .s82_eval_inference import brier_pair, brier_summary, cross_book, interval
from .s82_eval_score import numerical, official_labels, probability

PROTOCOL = "0ccb5fd912da7b6eb352200be8b77d350a310109bb6aeb119d50ec04b0242839"
SOURCE = "e55e0d547e318a7614311abc6cd50f2f9a6ae5604255056a39ddccc26c3e07e7"
ORDINARY = (
    "pass_yd",
    "pass_td",
    "pass_cmp",
    "pass_att",
    "pass_int",
    "rec",
    "rec_yd",
    "rush_att",
    "rush_yd",
    "rush_rec_yd",
)
MAXIMA = {
    "longest_completion": {"QB"},
    "longest_reception": {"WR", "RB", "TE"},
    "longest_rush": {"QB", "RB"},
}
CATS = (*ORDINARY, *MAXIMA)


def donors(census):
    if digest(census) != TRAIN:
        raise ValueError("Unrecognized earlier-outcome source")
    values = defaultdict(list)
    games = defaultdict(set)
    seen = set()
    for r in gz_records(census):
        if r["season"] != 2025 or r["role"] == "Team":
            continue
        event = r["event"], r["player"]
        if event in seen:
            raise ValueError("Repeated donor appearance")
        seen.add(event)
        for c in CATS:
            value = r["full"].get(c)
            if value is None or c in MAXIMA and r["role"] not in MAXIMA[c]:
                continue
            n = Fraction(str(value))
            if n.denominator != 1:
                raise ValueError("Unexpected noninteger football statistic")
            for key in ((r["role"], c), (r["player"], r["role"], c)):
                values[key].append(n.numerator)
                games[key].add(r["event"])
    return {k: sorted(v) for k, v in values.items()}, games


def select(rows, boards):
    by = defaultdict(list)
    result = []
    for r in rows:
        if all(m in r["laws"] for m in MODELS):
            by[r["book"], r["event"], r["week"]].append(r)
    for b, g, w in sorted(boards):
        for method in MODELS:
            for comparison in ("fixed-side", "complete-policy"):
                cands = []
                for r in by[b, g, w]:
                    law = [Fraction(p) for p in r["laws"][method]]
                    if comparison == "complete-policy" and direction(law) != "over":
                        continue
                    cands.append(
                        (
                            -law[2],
                            r["athlete"],
                            r["category"],
                            Fraction(r["line"]),
                            r["case"],
                        )
                    )
                seen = set()
                members = []
                for _, a, _, _, i in sorted(cands):
                    if a not in seen:
                        seen.add(a)
                        members.append((i, "over"))
                    if len(members) == 6:
                        break
                result.append(
                    dict(
                        book=b,
                        event=g,
                        week=w,
                        method=method,
                        comparison=comparison,
                        side="over",
                        members=members,
                        candidates=len(cands),
                    )
                )
    return result


def freeze(terms, census, private):
    if digest(ROOT / "reports/section82/eval-october-registration.json") != PROTOCOL:
        raise ValueError("Changed October registration")
    obs = []
    boards = set()
    reasons = Counter()
    for r in gz_records(terms):
        if any(k in r for k in ("actual", "resolved_at", "grade", "result")):
            raise ValueError("Outcome contamination in blind stream")
        if r["source_sha256"] != SOURCE or r["side"] != "over":
            raise ValueError("Unregistered publisher or undocumented side")
        if r["exchange"]:
            reasons["exchange_separate"] += 1
            continue
        if (
            r["category"] not in CATS
            or r["category"] in MAXIMA
            and r["position"] not in MAXIMA[r["category"]]
        ):
            reasons["target_or_role_outside_law"] += 1
            continue
        boards.add((r["book"], r["event"], r["week"]))
        obs.append(r | dict(origin_kind=[r["origin_kind"]]))
    funnel = Counter()
    rows = board(obs, CLOCK, {}, funnel, categories=CATS)
    if any(r["sides"] != ["over"] for r in rows):
        raise ValueError("Unobserved side added")
    attach_laws(rows, census, donors(census))
    orders = select(rows, boards)
    private.mkdir(parents=True, exist_ok=True)
    put(private / "october-predictions.ndjson.gz", rows, immutable=True)
    put(private / "october-orders.ndjson.gz", orders, immutable=True)
    lock = dict(
        protocol=PROTOCOL,
        source=digest(terms),
        donors=digest(census),
        predictions=digest(private / "october-predictions.ndjson.gz"),
        orders=digest(private / "october-orders.ndjson.gz"),
        held=dict(reasons),
        funnel=[
            dict(book=b, week=w, reason=k, n=n)
            for (_, b, w, k), n in sorted(funnel.items())
        ],
    )
    (private / "october-freeze.json").write_bytes(encode(lock))


def list_effect(orders, labels):
    pairs = defaultdict(dict)
    for o in orders:
        pairs[o["week"], o["event"]][o["method"]] = set(map(tuple, o["members"]))
    games = {}
    weeks = defaultdict(lambda: [0, 0])
    low = high = overlap = 0
    for (w, g), p in pairs.items():
        a, b = p[MODELS[1]], p[MODELS[0]]
        d, lower, upper = group_loss_bounds(
            a, b, {i: labels[i]["state"] for i, _ in a | b}
        )
        games[g] = [d, 6]
        weeks[w][0] += d
        weeks[w][1] += 6
        low += lower
        high += upper
        overlap += len(a & b)
    slots = 6 * len(games)
    net = sum(d for d, n in games.values())
    return dict(
        requested=slots,
        net_wins=net,
        delta=net / slots if slots else None,
        unknown_bounds=[low, high],
        overlap=overlap,
        game_interval=interval(games),
        week_interval=interval(weeks),
        games=len(games),
        weeks=sorted(weeks),
    )


def score(terms, census, outcomes, private, public):
    lock = json.loads((private / "october-freeze.json").read_bytes())
    if (
        lock["protocol"] != PROTOCOL
        or lock["source"] != digest(terms)
        or lock["donors"] != digest(census)
        or lock["orders"] != digest(private / "october-orders.ndjson.gz")
        or lock["predictions"] != digest(private / "october-predictions.ndjson.gz")
    ):
        raise ValueError("Changed October offer, donors or frozen decisions")
    rows = list(gz_records(private / "october-predictions.ndjson.gz"))
    orders = list(gz_records(private / "october-orders.ndjson.gz"))
    labels = official_labels(rows, outcomes, census)
    put(
        private / "october-labels.ndjson.gz",
        [labels[k] for k in sorted(labels)],
        immutable=True,
    )
    locks = lock | dict(
        official=digest(outcomes), labels=digest(private / "october-labels.ndjson.gz")
    )
    result = summarize(rows, orders, labels, locks)
    (public / "eval-october.json").write_bytes(encode(result))


def summarize(rows, orders, labels, locks):
    lookup = {r["case"]: r for r in rows}
    groups = defaultdict(list)
    pooled = defaultdict(list)
    for r in rows:
        for cat, role in (
            ("all", "all"),
            (r["category"], "all"),
            (r["category"], r["position"]),
        ):
            groups[r["book"], cat, role].append(r)
    result = dict(
        probability=[],
        ordinary=[],
        reliability=[],
        points=[],
        pairs=[],
        cross_book=[],
        selection=[],
        selection_pairs=[],
    )
    for (book, cat, role), full in sorted(groups.items()):
        for mask, subset in (
            ("full", full),
            (
                "previous-player-supported",
                [r for r in full if r["laws"] and not r["personal_fallback"]],
            ),
            ("fallback", [r for r in full if r["personal_fallback"]]),
        ):
            if not subset:
                continue
            keys = dict(book=book, category=cat, role=role, mask=mask)
            for method in (*MODELS, "neutral"):
                k = keys | dict(method=method)
                p, rel, ordn = probability(subset, method, labels)
                result["probability"].append(k | p)
                result["ordinary"].extend(k | o for o in ordn if o["side"] == "over")
                if mask == "full":
                    result["reliability"].extend(k | v for v in rel)
                if cat != "all" and method in MODELS:
                    result["points"].append(k | numerical(subset, method, labels))
            for ref in (MODELS[0], "neutral"):
                c = brier_pair(subset, labels, ref, MODELS[1], 1)
                result["pairs"].append(
                    keys
                    | dict(reference=ref, challenger=MODELS[1])
                    | brier_summary(c, 1)
                )
                if mask == "full":
                    pooled[cat, role, ref].extend(c)
    result["cross_book"] = [
        dict(category=cat, role=role, reference=ref, challenger=MODELS[1])
        | cross_book(c)
        for (cat, role, ref), c in sorted(pooled.items())
    ]
    for book, comp in sorted({(o["book"], o["comparison"]) for o in orders}):
        group = [o for o in orders if o["book"] == book and o["comparison"] == comp]
        for m in MODELS:
            result["selection"].append(
                dict(book=book, comparison=comp, method=m, side="over")
                | list_panel([o for o in group if o["method"] == m], labels, lookup)
            )
        result["selection_pairs"].append(
            dict(book=book, comparison=comp, challenger=MODELS[1], reference=MODELS[0])
            | list_effect(group, labels)
        )
    result.update(
        schema="s82-october-over-actual-line/1",
        source_locks=locks,
        population=dict(
            terms=len(rows),
            athletes=len({r["athlete"] for r in rows}),
            games=len({r["event"] for r in rows}),
            weeks=sorted({r["week"] for r in rows}),
            states=dict(Counter(x["state"] for x in labels.values())),
            reasons=dict(Counter(x["source"] for x in labels.values())),
        ),
    )
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ("terms", "census", "private", "public"):
        ap.add_argument("--" + key, type=Path, required=True)
    ap.add_argument("--outcomes", type=Path)
    ap.add_argument("--stage", choices=["all", "freeze", "score"], default="all")
    a = ap.parse_args()
    if a.stage in ("all", "freeze"):
        freeze(a.terms, a.census, a.private)
    if a.stage in ("all", "score"):
        score(a.terms, a.census, a.outcomes, a.private, a.public)


if __name__ == "__main__":
    main()
