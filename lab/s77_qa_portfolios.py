"""Independent deterministic portfolio order, exposure and statistical ticket reference."""

import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

from .s77_qa import ROOT, check, checked_json, outcome, packed, sha

POLICIES = ("U", "P3", "S2", "G1", "G4", "C6", "P3S2", "P3S2G1G4", "P3S2G1G4C6")
FIELDS = (
    "entries",
    "slots",
    "selected",
    "unfilled",
    "full",
    "full_decisive",
    "full_all_numeric",
    "all_hit",
    "guaranteed_loss",
    "unresolved",
    "unfilled_entries",
    "loss_with_other_unresolved",
    "incomplete_with_known_loss",
    "wins",
    "losses",
    "push",
    "dnp",
    "unknown",
    "void",
)
METHODS = {
    "original-website-selection",
    "pilot-w05-realized",
    "saved-c-1_cal",
    "window-c08-combined-rank",
    "window-c08-player",
}
WEEKS = (5, 9, 12)


def lines(path):
    with gzip.open(path, "rt") as f:
        for s in f:
            yield json.loads(s)


def ticket_reference(pool, offers, sizes, policy):
    """Each eligible ordinal is considered in order for each new requested ticket."""
    usage = Counter()
    late = Counter()
    games = Counter()
    cats = Counter()
    direction = {}
    complete = set()
    bodies = []
    for entry, desired in enumerate(sizes):
        keys = []
        athletes = set()
        egames = set()
        selected = []
        for i, side, _, _ in pool:
            o = offers[i]
            p = o["gsis"]
            g = o["game"]
            cat = o["category"]
            underlying = (g, p, cat, o["period"])
            economic = (underlying, o["line"], side)
            if p in athletes or direction.get(underlying, side) != side:
                continue
            if ("P3" in policy and usage[p] >= 3) or (
                "S2" in policy and entry >= 3 and late[p] >= 2
            ):
                continue
            if (
                ("G4" in policy and games[g] >= 4)
                or ("G1" in policy and g in egames)
                or ("C6" in policy and cats[cat] >= 6)
            ):
                continue
            if len(keys) == desired - 1 and frozenset([*keys, economic]) in complete:
                continue
            keys.append(economic)
            selected.append(i)
            athletes.add(p)
            egames.add(g)
            direction[underlying] = side
            usage[p] += 1
            late[p] += entry >= 3
            games[g] += 1
            cats[cat] += 1
            if len(keys) == desired:
                complete.add(frozenset(keys))
                break
        bodies.append(selected)
    return bodies


def ticket_count(bodies, sizes, grades, offers, sides):
    res = Counter()
    for ids, cap in zip(bodies, sizes, strict=True):
        slot = Counter()
        for i in ids:
            state, val = grades[i]
            val = float(val) if state == "number" else val
            grade = (
                "void"
                if state == "void"
                else outcome(sides[i], val, offers[i]["line"], state)
            )
            slot[
                {"win": "wins", "loss": "losses", "statistical_dnp": "dnp"}.get(
                    grade, grade
                )
            ] += 1
        full = len(ids) == cap
        loss = slot["losses"] > 0
        dec = slot["wins"] + slot["losses"] == cap
        res.update(slot)
        res["entries"] += 1
        res["slots"] += cap
        res["selected"] += len(ids)
        res["unfilled"] += cap - len(ids)
        res["full"] += full
        res["unfilled_entries"] += not full
        res["all_hit"] += full and slot["wins"] == cap
        res["guaranteed_loss"] += full and loss
        res["unresolved"] += full and not loss and slot["wins"] != cap
        res["full_decisive"] += full and dec
        res["full_all_numeric"] += (
            full and slot["wins"] + slot["losses"] + slot["push"] == cap
        )
        res["loss_with_other_unresolved"] += full and loss and not dec
        res["incomplete_with_known_loss"] += not full and loss
    return [res[k] for k in FIELDS]


def run(evidence, projection=None, portfolio_directory=None):
    root = portfolio_directory or evidence / "section77/portfolio-rational-v2/private"
    if portfolio_directory is None and not root.exists():
        root = evidence / "section77/portfolios"
    freeze = checked_json(root / "freeze.json")
    # Source prices do not enter this check. The owner replay can supply a signed price-free projection.
    hashes = freeze["files"] if projection is None else checked_json(projection)
    for n, h in hashes.items():
        check(
            sha((root / n).read_bytes()) == h, "Private portfolio input digest differs"
        )
    offers = {}
    counts = {}
    for i, r, gate in lines(root / "offers.ndjson.gz"):
        check(
            i not in offers and r["gsis"] and r["slate_clock_qualified"],
            "Invalid ranking offer/athlete scope",
        )
        offers[i] = r
        counts[i] = gate
    ranks = dict(lines(root / "ranks.ndjson.gz"))
    frames = freeze["frames"]
    for f in frames:
        rows = ranks[f["order"]]
        check(
            len({r[0] for r in rows}) == len(rows) == f["eligible"],
            "Repeated or wrong-size original forecast mask",
        )
        gate = {"min4": 4, "min5": 5, "all": 0}[f["gate"]]
        check(
            all(
                counts[i] >= gate
                and offers[i]["source_revision"] == f["origin"]
                and offers[i]["week"] == f["week"]
                for i, _, _, _ in rows
            ),
            "Portfolio ranking used wrong cohort, history gate or origin",
        )
    sample = [
        f
        for f in frames
        if f["week"] in WEEKS
        and f["gate"] == "all"
        and f["mask"] == "own"
        and f["method"] in METHODS
        and f["plan"] is not None
    ]
    selected = defaultdict(list)
    for f in sample:
        selected[f["plan"]].append(f)
    reg = checked_json(ROOT / "reports/section77/portfolio-registration.json")
    want = {}
    source_ordered = 0
    tickets = slots = 0
    pregrade = []
    for plan, side, schedule, refs, arr in lines(root / "tickets.ndjson.gz"):
        if plan not in selected:
            continue
        for f in selected[plan]:
            ordered = [r for r in ranks[f["order"]] if side == "mixed" or r[1] == side]
            if f["method"].startswith("pilot-"):
                people = set()
                ordered = [
                    r
                    for r in ordered
                    if offers[r[0]]["gsis"] not in people
                    and not people.add(offers[r[0]]["gsis"])
                ]
            if f["method"] == "original-website-selection":
                check(
                    side in ("over", "under")
                    and all(
                        offers[i]["website_rank"] == ord_
                        and offers[i]["website_side"] == s
                        for i, s, _, ord_ in ordered
                    )
                    and [r[3] for r in ordered] == list(range(1, len(ordered) + 1)),
                    "Original published ordinal differs",
                )
                source_ordered += 1
            sides = {r[0]: r[1] for r in ordered}
            sizes = reg["schedules"][schedule]
            for rule, ref in zip(POLICIES, refs, strict=True):
                expected = ticket_reference(ordered, offers, sizes, rule)
                check(
                    expected == arr[ref],
                    "Structural 38-slot, ranking-order, exposure or duplicate-ticket violation",
                )
                key = (
                    f["week"],
                    f["gate"],
                    f["method"],
                    f["mask"],
                    side,
                    schedule,
                    rule,
                    "all",
                )
                pregrade.append((key, expected, sizes, sides))
                tickets += len(expected)
                slots += sum(sizes)
    # Open statutory outcome joins only after reconstructing every tested order and ticket.
    grades = {}
    for i, oid, state, val in lines(root / "grade-join.ndjson.gz"):
        check(
            offers[i]["offer_id"] == oid and i not in grades,
            "Unbound statistical grade",
        )
        grades[i] = state, val
    for key, bodies, sizes, sides in pregrade:
        want[key] = ticket_count(bodies, sizes, grades, offers, sides)
    n = len(want)
    for row in lines(root / "portfolio-weekly.ndjson.gz"):
        key = tuple(row[:8])
        if key in want:
            check(
                want.pop(key) == row[8],
                "Statistical all-hit / losses / incomplete / unknown / DNP mismatch",
            )
    check(not want, "Missing matched weekly portfolio result")
    return dict(
        freeze_files={
            k: v for k, v in freeze["files"].items() if k != "offers.ndjson.gz"
        },
        statistical_offer_fields_sha256=sha(
            b"".join(
                packed(
                    [
                        i,
                        *[
                            r[k]
                            for k in (
                                "offer_id",
                                "edition",
                                "week",
                                "source_revision",
                                "source_board_sha256",
                                "issued_at",
                                "cutoff",
                                "kickoff",
                                "game",
                                "event",
                                "gsis",
                                "category",
                                "book",
                                "line",
                                "period",
                                "website_rank",
                                "website_side",
                            )
                        ],
                        counts[i],
                    ]
                )
                + b"\n"
                for i, r in sorted(offers.items())
            )
        ),
        complete_distinct_orders=len(ranks),
        all_week_method_masks=len(frames),
        confirmed_qualified_plans=n,
        requested_ticket_instances=tickets,
        requested_leg_slots=slots,
        source_order_crosschecks=source_ordered,
        structural_rules=list(POLICIES),
        sample_weeks=WEEKS,
        methods=sorted(METHODS),
        scope="Independently replayed every ordinal and registered cap for all schedules and policies in the indicated original, pilot, C and window samples. Verified every stored rank frame's scope before opening grades. Outcomes are exact statistical sides.",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence", required=True, type=Path)
    p.add_argument("--public", required=True, type=Path)
    p.add_argument("--projection-lock", type=Path)
    p.add_argument("--portfolio-directory", type=Path)
    a = p.parse_args()
    d = run(a.evidence, a.projection_lock, a.portfolio_directory)
    a.public.write_bytes(packed(d) + b"\n")
    print({k: v for k, v in d.items() if type(v) is int})
