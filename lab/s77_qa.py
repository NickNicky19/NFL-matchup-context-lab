"""Independent exact-source checks for Section 77. Never publishes line-level data."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = "6894e30222fd6523c31a4bcc726deadd91375fb3"
ARCHIVE_W5 = "6eaa1900be68bec5b274e7da96d91d6969d7113e5e3c99a50e8efb86ce76e6a7"
W5_BOARD = "c493015a72c804fde8dfd9bd52922588dfebcc439ee944dde034f30d0eb98e08"
W5_COMMIT = "50c3852cf39ea8334893535d3b1568a85bf6990b"
SIDES = ("over", "under")
EARLY = "original_preslate"
LATE = "later_week_archive"
EDITIONS = (EARLY, LATE)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def packed(value):
    return json.dumps(
        value, separators=(",", ":"), sort_keys=True, allow_nan=False
    ).encode()


def check(condition, message):
    if not condition:
        raise ValueError(message)


def checked(path, digest=None):
    b = path.read_bytes()
    check(digest is None or sha(b) == digest, f"SHA-256 mismatch for {path.name}")
    return b


def checked_json(path, digest=None):
    b = checked(path, digest)
    return json.loads(gzip.decompress(b) if path.suffix == ".gz" else b)


def read_ndjson(path, digest):
    return [json.loads(i) for i in gzip.decompress(checked(path, digest)).splitlines()]


def unique(rows, identity):
    items = {}
    for row in rows:
        k = identity(row)
        check(k not in items, "Duplicate case identity")
        items[k] = row
    return items


def instant(clock):
    parsed = datetime.fromisoformat(clock.replace("Z", "+00:00"))
    check(parsed.utcoffset() is not None, "Missing time zone")
    return parsed


def exact(event, person, category, book, line, period):
    check(
        all(isinstance(v, str) and v for v in (event, person, category, book, period)),
        "Unbound selected contract",
    )
    check(type(line) in (int, float) and math.isfinite(line), "Invalid selected line")
    return event, person, category, book, line, period


def source_contract(p):
    return exact(
        str(p["game_id"]),
        str(p["player_id"]),
        p["key"],
        p["line_from"],
        p["line"],
        "player_game",
    )


def outcome(side, actual, line, state):
    check(side in SIDES, "Invalid selection direction")
    if actual is None:
        return "statistical_dnp" if state in ("dnp", "statistical DNP") else "unknown"
    check(type(actual) in (int, float) and math.isfinite(actual), "Invalid actual")
    check(state not in ("dnp", "statistical DNP"), "Conflicting DNP and actual")
    if actual == line:
        return "push"
    return "win" if (actual > line) == (side == "over") else "loss"


def compare(a, b, capacity):
    """Order, exact membership and first-n use the actual sequence, without replacements."""
    a, b = a[:capacity], b[:capacity]
    check(len(set(a)) == len(a) and len(set(b)) == len(b), "Duplicate ranked contract")
    return {
        "left_slots": len(a),
        "right_slots": len(b),
        "exact_membership": len(set(a) & set(b)),
        "same_ordinal": sum(x == y for x, y in zip(a, b)),
    }


def tally(rows, capacity):
    check(len(rows) <= capacity, "More selections than slots")
    c = Counter(rows)
    states = ("win", "loss", "push", "statistical_dnp", "unknown")
    check(set(c) <= set(states), "Invalid statistical state")
    if len(rows) < capacity:
        joint = "unfilled"
    elif c["loss"]:
        joint = "known_loss"
    elif c["win"] == capacity:
        joint = "all_hit"
    else:
        joint = "unresolved"
    return dict(
        {k: c[k] for k in states},
        selected=len(rows),
        unfilled=capacity - len(rows),
        whole=joint,
        venue_settled=0,
    )


def load_origins(repo, evidence):
    registry = checked_json(repo / "registry/shared-evidence-v1.json")
    directory = evidence / "ranking-supplement/extremes/provider-boards"
    rec = unique(checked_json(directory / "receipts.json"), lambda r: r["week"])
    all_boards = {}
    bindings = []
    for w in range(5, 13):
        if w == 5:
            meta = checked_json(evidence / "section77/week5/receipt.json")
            check(
                meta["revision"] == W5_COMMIT and meta["board_sha256"] == W5_BOARD,
                "Week 5 origin differs",
            )
            path = evidence / "section77/week5/5.json.gz"
            prev = (
                meta["revision"],
                meta["board_blob"],
                meta["board_sha256"],
                meta["generated_at"],
                meta["commit_utc"],
                meta["cutoff_utc"],
            )
        else:
            s = registry["literal_provider_origin"]["weeks"][str(w)]
            path = directory / f"{w}.json.gz"
            check(
                rec[w]["revision"] == s["revision"]
                and rec[w]["git_blob"] == s["board_git_blob"],
                "Historical board source receipt differs",
            )
            prev = (
                s["revision"],
                s["board_git_blob"],
                rec[w]["sha256"],
                s["generated_utc"],
                s["git_commit_utc"],
                s["study_cutoff_utc"],
            )
        rev, blob, digest, issued, committed, cutoff = prev
        raw = gzip.decompress(checked(path))
        check(
            sha(raw) == digest
            and hashlib.sha1(
                b"blob " + str(len(raw)).encode() + b"\0" + raw
            ).hexdigest()
            == blob,
            "Original board bytes/Git ID differ",
        )
        original = json.loads(raw)
        check(
            original["season"] == 2026
            and original["week"] == w
            and original["generated_at"] == issued,
            "Original board issuance or season/week differs",
        )
        games = unique(original["games"], lambda g: str(g["id"]))
        check(
            instant(issued)
            <= instant(committed)
            <= instant(cutoff)
            < min(instant(g["kickoff"]) for g in games.values()),
            "Original board postdates decision or kickoff",
        )
        if w > 5:
            check(
                {k: g["kickoff"] for k, g in games.items()} == s["game_kickoffs"],
                "Game timetable differs from origin",
            )
        path_key = f"website/output/data/archive/2026_w{w:02}.json"
        archive_digest = ARCHIVE_W5 if w == 5 else registry["owner_inputs"][path_key]
        arc = checked_json(evidence / "audit3" / path_key, archive_digest)
        check(arc["season"] == 2026 and arc["week"] == w, "Archive season/week differs")
        all_boards[w, EARLY], all_boards[w, LATE] = original, arc
        bindings.append(
            dict(
                week=w,
                original_revision=rev,
                original_sha256=digest,
                original_blob=blob,
                generated=issued,
                committed=committed,
                cutoff=cutoff,
                first_kickoff=min(g["kickoff"] for g in original["games"]),
                archive_revision=ARCHIVE,
                archive_sha256=archive_digest,
                archive_saved=arc["saved_at"],
            )
        )
    return all_boards, bindings


def load_h1(repo, evidence):
    inputs = checked_json(repo / "registry/probability-audit-inputs.json")
    source = {}
    for name in ("ordered-lists", "probabilities"):
        spec = inputs[f"pregrade/{name}.json.gz"]
        source[name] = checked_json(
            evidence / "probability-audit" / spec["revision"] / spec["path"],
            spec["sha256"],
        )
    revision = checked_json(repo / "reports/audit5/probability-results.json")[
        "private_case_sha256"
    ]
    grades = unique(
        checked_json(evidence / "audit5/probability/fixed-cases.json.gz", revision),
        lambda r: r["id"],
    )
    pts = unique(source["probabilities"], lambda r: r["id"])
    check(set(pts) == set(grades), "H1 scoring denominator differs")
    by_offer = {}
    for ident, row in pts.items():
        bind = [
            row[k] for k in ("week", "g", "p", "k", "book", "line", "period", "origin")
        ]
        check(
            grades[ident]["offer_sha256"] == sha(packed(bind)),
            "Original H1 offer or origin changed",
        )
        key = (
            row["week"],
            row["origin"],
            exact(
                row["g"], row["p"], row["k"], row["book"], row["line"], row["period"]
            ),
        )
        check(key not in by_offer, "Duplicate H1 contract")
        by_offer[key] = ident
        for label in ("original", "later", "final"):
            actual, value = grades[ident]["actual_" + label], grades[ident][label]
            if actual is None:
                check(
                    value in ("unknown", "dnp"), "Missing H1 value with decisive state"
                )
            else:
                check(
                    actual != row["line"] and (value == int(actual > row["line"])),
                    "H1 grade differs from line",
                )
    return pts, grades, by_offer, source["ordered-lists"], revision


def archive_coverage(offers):
    book_counts = defaultdict(Counter)
    terms = defaultdict(set)
    for r in offers:
        c = book_counts[r["edition"], r["book"]]
        c["groups"] += 1
        c["primary"] += int(r["primary"])
        c["both_source_side_multipliers"] += int(
            r["over_price"] is not None and r["under_price"] is not None
        )
        c["no_source_side_prices"] += int(
            r["over_price"] is None and r["under_price"] is None
        )
        c["quote_update_clock"] += int(r["quote_at"] is not None)
        c["both_side_ids"] += int(
            r["over_source_id"] is not None and r["under_source_id"] is not None
        )
        terms[r["edition"]].add(
            tuple(
                r[k]
                for k in (
                    "week",
                    "event",
                    "player",
                    "category",
                    "book",
                    "line",
                    "period",
                )
            )
        )
    a, b = terms[EARLY], terms[LATE]
    return dict(
        books_and_prices=[
            dict(edition=e, book=b, **v) for (e, b), v in sorted(book_counts.items())
        ],
        same_contract_across_different_sources=dict(
            both=len(a & b), early_only=len(a - b), later_only=len(b - a)
        ),
        population_hashes={e: sha(packed(sorted(v))) for e, v in terms.items()},
    )


def package(repo, evidence, out):
    check(
        not out.resolve().is_relative_to(repo.resolve()),
        "Private ledger must be outside public checkout",
    )
    boards, bindings = load_origins(repo, evidence)
    pts, h1_grades, lookup, orders, grade_sha = load_h1(repo, evidence)
    reg = checked_json(repo / "reports/section77/intake.json")["private_projections"]
    idir = evidence / "section77/intake"
    offers = read_ndjson(idir / "offers.ndjson.gz", reg["offers"]["gzip_sha256"])
    labels = unique(
        read_ndjson(idir / "labels.ndjson.gz", reg["labels"]["gzip_sha256"]),
        lambda r: r["offer_id"],
    )
    expected_offers = {}
    mapped = {}
    for r in offers:
        w, edition = r["week"], r["edition"]
        ref = bindings[w - 5]
        rev = ref["original_revision"] if edition == EARLY else ref["archive_revision"]
        check(rev == r["source_revision"], "Normalized case has wrong revision")
        k = exact(
            r["event"], r["player"], r["category"], r["book"], r["line"], r["period"]
        )
        check(
            r["offer_id"] == sha(packed([edition, rev, w, *k]) + b"\n"),
            "Normalized offer commitment differs",
        )
        key = w, edition, k
        check(key not in expected_offers, "Repeated exact source key")
        expected_offers[key] = r["offer_id"]
        if r["website_rank"] is not None:
            mapped[key] = r
    check(
        set(expected_offers.values()) == set(labels),
        "Offer and outcome populations diverge",
    )
    archive_source = archive_coverage(offers)
    history_note = checked_json(
        repo / "reports/section77/originals-pilot-provenance.json"
    )
    check(
        all(archive_source[k] == history_note[k] for k in archive_source),
        "Observed archive quote or price-preservation counts differ",
    )
    raw_lists, c_lists, source_legs, all_rows, comparisons = {}, {}, [], [], []
    for (w, edition), board in boards.items():
        source = bindings[w - 5]
        origin = f"{w}/COMMON/{source['original_revision']}/ORIGINAL_INPUT"
        for side in SIDES:
            ranks = board["picks"][side]
            ordered = []
            for ordinal, pick in enumerate(ranks, 1):
                k = source_contract(pick)
                match = mapped[w, edition, k]
                check(
                    pick["direction"] == match["website_side"] == side
                    and match["website_rank"] == ordinal
                    and pick["score"] == match["website_score"],
                    "Original order, side or score differs",
                )
                check(
                    match["source_board_sha256"]
                    == source[
                        "original_sha256" if edition == EARLY else "archive_sha256"
                    ],
                    "Case source unexpectedly differs",
                )
                ident = match["offer_id"]
                lab = labels[ident]
                res = outcome(side, lab["actual"], k[-2], lab["state"])
                hid = lookup.get((w, origin, k)) if edition == EARLY else None
                records = {}
                if hid is not None:
                    for label in ("original", "later", "final"):
                        g = h1_grades[hid]
                        records[label] = outcome(
                            side, g["actual_" + label], k[-2], g[label]
                        )
                ordered.append((k, res, records))
                source_legs.append(
                    dict(
                        week=w,
                        edition=edition,
                        direction=side,
                        ordinal=ordinal,
                        contract=k,
                        offer_id=ident,
                        actual=lab["actual"],
                        grade=res,
                        grading_revision=lab["revision"],
                        official_state=lab["state"],
                        original_h1_id=hid,
                        h1_grades=records,
                        issued=match["issued_at"],
                        cutoff=match["cutoff"],
                        kickoff=match["kickoff"],
                        source_revision=match["source_revision"],
                        source_score=pick["score"],
                        source_model=pick.get("reference_model"),
                        source_projection=pick.get("adj"),
                        venue_settlement=None,
                    )
                )
            check(
                len(ordered) == len({a[0] for a in ordered}) and len(ordered) <= 12,
                "Original duplicate or over capacity",
            )
            raw_lists[w, edition, side] = [a[0] for a in ordered]
            for n in (6, 12):

                def record(method, grade, values):
                    all_rows.append(
                        dict(
                            week=w,
                            method=method,
                            edition=grade,
                            side=side,
                            capacity=n,
                            **tally(values, n),
                        )
                    )

                record(
                    edition,
                    "section77_statistical_outcomes",
                    [r[1] for r in ordered[:n]],
                )
                if edition == EARLY and w >= 9:
                    for g in ("original", "later", "final"):
                        check(
                            all(g in r[2] for r in ordered),
                            "Genuine original Website pick missing in C outcome panel",
                        )
                        record(edition, "C_" + g, [r[2][g] for r in ordered[:n]])
    check(
        len(mapped) == len(source_legs),
        "Nonexistent published pick present in case table",
    )
    for o in orders:
        w, side, method = o["week"], o["side"], o["method"]
        origin = f"{w}/COMMON/{bindings[w - 5]['original_revision']}/ORIGINAL_INPUT"
        selected = [pts[i] for i in o["ids"]]
        check(
            len(set(o["ids"])) == len(o["ids"])
            and all(r["week"] == w and r["origin"] == origin for r in selected),
            "C order includes a duplicate or another slate",
        )
        keys = [
            exact(p["g"], p["p"], p["k"], p["book"], p["line"], p["period"])
            for p in selected
        ]
        if method == "website":
            c_lists[w, side] = keys
        for n in (6, 12):
            for label in ("original", "later", "final"):
                states = [
                    outcome(
                        side,
                        h1_grades[r["id"]]["actual_" + label],
                        r["line"],
                        h1_grades[r["id"]][label],
                    )
                    for r in selected[:n]
                ]
                all_rows.append(
                    dict(
                        week=w,
                        method="C_pregrade_" + method,
                        edition="C_" + label,
                        side=side,
                        capacity=n,
                        **tally(states, n),
                    )
                )
    for w in range(5, 13):
        for side in SIDES:
            early = raw_lists[w, EARLY, side]
            for name, other in [(LATE, raw_lists[w, LATE, side])] + (
                [("C_pregrade_website", c_lists[w, side])] if w >= 9 else []
            ):
                for n in (6, 12):
                    comparisons.append(
                        dict(
                            week=w,
                            side=side,
                            comparison=name,
                            capacity=n,
                            **compare(early, other, n),
                        )
                    )
    grouped = defaultdict(list)
    for row in all_rows:
        grouped[
            (
                row["method"],
                row["edition"],
                row["side"],
                row["capacity"],
                "W9-12" if row["week"] >= 9 else "W5-8",
            )
        ].append(row)
    summaries = []
    for (method, edition, side, n, window), group in sorted(grouped.items()):
        summaries.append(
            dict(
                method=method,
                edition=edition,
                side=side,
                capacity=n,
                window=window,
                weeks=sorted(r["week"] for r in group),
                whole_weeks=dict(sorted(Counter(r["whole"] for r in group).items())),
                **{
                    k: sum(r[k] for r in group)
                    for k in (
                        "win",
                        "loss",
                        "push",
                        "statistical_dnp",
                        "unknown",
                        "selected",
                        "unfilled",
                        "venue_settled",
                    )
                },
            )
        )
    out.mkdir(parents=True, exist_ok=True)
    private_file = out / "website-ordered-selections.ndjson.gz"
    raw = b"".join(packed(r) + b"\n" for r in source_legs)
    private_file.write_bytes(gzip.compress(raw, mtime=0))
    safe_panel = []
    for ident, q in sorted(pts.items()):
        fields = {
            k: q[k]
            for k in ("id", "week", "g", "p", "k", "book", "line", "period", "origin")
        }
        fields["grades"] = {
            k: [h1_grades[ident][k], h1_grades[ident]["actual_" + k]]
            for k in ("original", "later", "final")
        }
        safe_panel.append(fields)
    projected = {
        "owner-h1-contracts.ndjson.gz": b"".join(packed(c) + b"\n" for c in safe_panel),
        "owner-h1-orders.json.gz": packed(orders) + b"\n",
    }
    for name, data in projected.items():
        (out / name).write_bytes(gzip.compress(data, mtime=0))
    projections = {name: sha(data) for name, data in projected.items()}
    return dict(
        schema="s77-independent-source-memberships/1",
        season=2026,
        sources=bindings,
        ordered_website_picks=len(source_legs),
        all_published_orders_reproduced=len(raw_lists),
        selected_contracts_verified=len(mapped),
        checked_external_contracts=len(offers),
        archive_coverage_checked=True,
        H1_frozen_offers_verified=len(pts),
        H1_final_grade_file_sha256=grade_sha,
        minimized_source_commitments=projections,
        original_private_sha256=sha(raw),
        private_gzip_sha256=sha(private_file.read_bytes()),
        exact_selection_comparisons=comparisons,
        weekly=all_rows,
        aggregates=summaries,
        definitions=dict(
            original_preslate="Producer's exact published order in the registered pre-slate board.",
            later_week_archive="Exact order in a later saved edition; these are distinct selections.",
            C_pregrade_website="Session C's separately frozen reconstruction of the Website selector at the same decision horizon.",
            comparisons="Exact event, source player ID, category, book, threshold and full-game period. Counts compare the same direction within a week; ordered positions additionally require the original ordinal.",
            scoring="All outcomes are statistical. For C grades, each selected original source line must match the complete frozen offer including its original revision. The Section 77 outcome view is bound separately to each original or archived offer.",
            scopes="W9–12 and W5–8 summary blocks are disjoint; weekly rows show all eight weeks. Venue settlement and joint probabilities remain unqualified.",
        ),
    )


def replay_minimized(directory, reference):
    """Verify selected statistics from the permitted ordinal/threshold projections."""

    def rows(name, expected):
        b = gzip.decompress((directory / name).read_bytes())
        check(sha(b) == expected, "Owner-safe source projection digest differs")
        return [json.loads(x) for x in b.splitlines()]

    original = rows(
        "website-ordered-selections.ndjson.gz", reference["original_private_sha256"]
    )
    proj = reference["minimized_source_commitments"]
    panel = unique(
        rows("owner-h1-contracts.ndjson.gz", proj["owner-h1-contracts.ndjson.gz"]),
        lambda c: c["id"],
    )
    orders = rows("owner-h1-orders.json.gz", proj["owner-h1-orders.json.gz"])[0]
    result = {}
    for r in original:
        side = r["direction"]
        w = r["week"]
        key = tuple(r["contract"])
        s = outcome(side, r["actual"], key[-2], r["official_state"])
        check(s == r["grade"], "Retained outcome and grade differ")
        bucket = result.setdefault(
            (w, side, r["edition"], "section77_statistical_outcomes"), []
        )
        check(
            r["ordinal"] == len(bucket) + 1 and key not in [x[0] for x in bucket],
            "Changed producer ranking",
        )
        bucket.append((key, s))
        if r["original_h1_id"] is not None:
            c = panel[r["original_h1_id"]]
            check(
                key == exact(c["g"], c["p"], c["k"], c["book"], c["line"], c["period"])
                and c["week"] == w
                and c["origin"] == f"{w}/COMMON/{r['source_revision']}/ORIGINAL_INPUT",
                "Incompatible H1 horizon or contract",
            )
            for edition, (state, actual) in c["grades"].items():
                result.setdefault((w, side, r["edition"], "C_" + edition), []).append(
                    (key, outcome(side, actual, key[-2], state))
                )
    for r in orders:
        for edition in ("original", "later", "final"):
            selected = []
            for ident in r["ids"]:
                c = panel[ident]
                key = (c["g"], c["p"], c["k"], c["book"], c["line"], c["period"])
                state, actual = c["grades"][edition]
                check(c["week"] == r["week"], "Ordered H1 case outside forecast week")
                selected.append((key, outcome(r["side"], actual, c["line"], state)))
            result[
                r["week"], r["side"], "C_pregrade_" + r["method"], "C_" + edition
            ] = selected
    for r in reference["weekly"]:
        group = result[r["week"], r["side"], r["method"], r["edition"]]
        actual = tally([s for _, s in group[: r["capacity"]]], r["capacity"])
        check(
            all(r[k] == v for k, v in actual.items()),
            "Statistical grades, slots or complete tickets differ",
        )
    for r in reference["exact_selection_comparisons"]:
        g = lambda method: [
            x[0]
            for x in result[
                r["week"],
                r["side"],
                method,
                "C_final"
                if method == "C_pregrade_website"
                else "section77_statistical_outcomes",
            ]
        ]
        actual = compare(g(EARLY), g(r["comparison"]), r["capacity"])
        check(
            all(r[k] == v for k, v in actual.items()),
            "Ordered contract crosswalk differs",
        )
    return dict(
        ordered_slots=len(original),
        H1_projection_cases=len(panel),
        weekly_panels=len(reference["weekly"]),
        exact_selection_comparisons=len(reference["exact_selection_comparisons"]),
        scope="Replays all permitted ordered memberships and statistical results. Original provider bodies and line-source pricing require the authorized origin cache.",
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--evidence", type=Path)
    src.add_argument("--minimized", type=Path)
    p.add_argument("--private", type=Path)
    p.add_argument(
        "--reference",
        type=Path,
        default=ROOT / "reports/section77/originals-website.json",
    )
    p.add_argument("--public", type=Path, required=True)
    a = p.parse_args()
    if a.minimized:
        report = replay_minimized(a.minimized, checked_json(a.reference))
    else:
        check(a.private is not None, "Private destination required")
        report = package(ROOT, a.evidence, a.private)
    a.public.write_bytes(packed(report) + b"\n")
    print(json.dumps({k: v for k, v in report.items() if type(v) is int}))


if __name__ == "__main__":
    main()
