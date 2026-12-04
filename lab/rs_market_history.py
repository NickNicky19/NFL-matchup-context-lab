"""Inventory original expanded-market evidence separately from modern reads of completed games."""

import argparse
from collections import Counter
import gzip
import hashlib
import json
import lzma
from pathlib import Path
import re

from .rs_market import MARKETS, ROOT, canon, dump, numeric, sha, ts


def expanded(category, period=""):
    c = re.sub("[^a-z0-9]+", "_", str(category).lower()).strip("_")
    p = str(period).lower().replace(" ", "_")
    if c in {
        "longest_reception",
        "reception_longest",
        "player_reception_longest",
        "receiving_long",
        "first_five",
        "first_five_qualified",
        "team_first_five",
        "first_five_carries",
        "rb_first_five_carries",
    }:
        return True
    return c in {
        "pass_yd",
        "rush_yd",
        "passing_yards",
        "rushing_yards",
        "rec_yd",
        "receiving_yards",
    } and p in {
        "q1",
        "q2",
        "q3",
        "q4",
        "h1",
        "h2",
        "first_half",
        "second_half",
        "overtime",
        "ot",
    }


def summarize(rows):
    by = Counter()
    qual = Counter()
    phases = Counter()
    owners = Counter()
    matching = 0
    for category, period, source, count in rows:
        if not isinstance(count, int) or count < 0:
            raise ValueError("invalid case multiplicity")
        by[str(category)] += count
        phases[str(period)] += count
        owners[str(source)] += count
        if expanded(category, period):
            qual[(str(category), str(period))] += count
            matching += count
    return dict(
        rows=sum(by.values()),
        category=dict(sorted(by.items())),
        period=dict(sorted(phases.items())),
        source=dict(sorted(owners.items())),
        expanded_labels=matching,
        expanded_breakdown=[
            {"target": k[0], "period": k[1], "rows": n} for k, n in sorted(qual.items())
        ],
    )


def tally(records):
    return [list(k) + [v] for k, v in sorted(Counter(records).items())]


def read(path):
    if path.suffix == ".xz":
        return json.load(lzma.open(path))
    if path.suffix == ".gz":
        return json.load(gzip.open(path))
    return json.loads(path.read_bytes())


def git_check(path, expected):
    data = path.read_bytes()
    if hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest() != expected:
        raise ValueError("public Git blob differs: " + path.name)


def source_file(p, name, ref, items, extra=None):
    return dict(
        name=name,
        revision=ref,
        source_sha256=sha(p.read_bytes()),
        fields=tally(items),
        details=extra or {},
    )


def from_board(path, kind, ref):
    src = read(path)
    rows = []
    selections = []
    for p in src["players"]:
        if kind == "historical weekly":
            for c, line in (p.get("lines") or {}).items():
                if numeric(line):
                    rows.append(
                        (
                            c,
                            "player_game",
                            "weekly source threshold; book and original clock unestablished",
                        )
                    )
        else:
            for f in p.get("props") or []:
                if numeric(f.get("line")):
                    rows.append(
                        (
                            str(f.get("key") or "unknown"),
                            str(f.get("period") or "player_game"),
                            str(f.get("line_from") or "unknown"),
                        )
                    )
    for side, side_rows in (src.get("picks") or {}).items():
        for v in side_rows:
            if numeric(v.get("line")):
                selections.append(
                    (
                        str(v.get("key") or "unknown"),
                        str(v.get("period") or "player_game"),
                        side,
                    )
                )
    return source_file(
        path,
        kind + "/" + path.name,
        ref,
        rows,
        dict(
            week=src["week"],
            games=len(src["games"]),
            roster_rows=len(src["players"]),
            recorded_selected=tally(selections),
            board_time=src.get("generated_at") or src.get("saved_at"),
            price_scope="retain source attribution, years/periods and internal House/fallback lines separately",
        ),
    )


def collect(directory, website, origins, h1):
    # All external/restricted bodies are read privately. Cold replay uses only field inventories and exact hashes.
    private = directory / "bodies"
    segments = []
    base = "c218236cc3a5ddeeb449828f11ea382caa35db1e"
    trees = {k: read(directory / "trees" / (k + ".json")) for k in ("A", "B", "C", "W")}
    bound = {r["path"]: r["sha"] for r in trees["W"]["tree"] if r["type"] == "blob"}
    for p in sorted((website / "output/data/weeks").glob("2026_w*.json")):
        git_check(p, bound[str(p.relative_to(website))])
        segments.append(from_board(p, "historical weekly", base))
    for p in sorted((website / "output/data/archive").glob("2026_w*.json")):
        git_check(p, bound[str(p.relative_to(website))])
        segments.append(from_board(p, "saved Website weekly archive", base))
    archive = private / "W_output__data__archive__2026_w13.json"
    git_check(archive, bound["output/data/archive/2026_w13.json"])
    segments.append(from_board(archive, "saved W13 archive", base))
    for rev in (
        "6894e30222fd6523c31a4bcc726deadd91375fb3",
        "f6238136ac4ea4c9d5c0e94d8244eba7e4ddbb0f",
        base,
    ):
        p = (
            (website / "output/data/week.json")
            if rev == base
            else origins / rev / "output/data/week.json"
        )
        git_check(
            p, read(ROOT / "releases/2026/w13" / rev / "origin.json")["board_blob"]
        )
        segments.append(from_board(p, "witnessed current issue", rev))
    git_check(
        h1,
        read(ROOT / "registry/probability-audit-inputs.json")[
            "H1_WEBSITE_REFERENCE.json.gz"
        ]["git_blob"],
    )
    h1_rows = read(h1)
    segments.append(
        source_file(
            h1,
            "Website seven H1 source references",
            "26bc41c5fa47b143da47fb4964ff52662fc7455f",
            [
                (r["category"], r["period"], str(r.get("book") or "unknown"))
                for w in h1_rows
                for r in w["offers"]
            ],
            {
                "weeks": [w["week"] for w in h1_rows],
                "original_selected": tally(
                    (str(s.get("key")), str(s.get("period") or "player_game"), side)
                    for w in h1_rows
                    for side in ("over", "under")
                    for s in w["ordered"].get(side, [])
                ),
            },
        )
    )
    for p in sorted(private.glob("C_artifacts*")):
        rs = read(p)
        segments.append(
            source_file(
                p,
                "C native actual-offer replay/" + p.name,
                trees["C"]["sha"],
                [
                    (
                        str(r["category"]),
                        str(r.get("period") or "full-game registered scoring contract"),
                        str(r["product"]),
                    )
                    for r in rs
                ],
                {
                    "unique_offer_ids": len({r["offer_id"] for r in rs}),
                    "rows_with_selected_direction": sum(
                        r.get("selected_side")
                        in ("over", "under", "OVER", "UNDER", "Over", "Under")
                        for r in rs
                    ),
                },
            )
        )
    # Contemporary examination of historical data is independent of the original archived evidence.
    historical = []
    for r in read(directory / "historical-sample-intake.json"):
        if r.get("unavailable"):
            historical.append(dict(unavailable=r["unavailable"], receipt=r))
            continue
        p = private / (r["name"] + ".gz")
        with gzip.open(p) as f:
            raw = f.read()
        if sha(raw) != r["sha256"]:
            raise ValueError("historical source changed")
        d = json.loads(raw)
        if d["pageIndex"] != 1 or d["pageCount"] != 1 or d["count"] != len(d["items"]):
            raise ValueError("historical event not exhaustively read")
        after = ts(r["observed"]) >= ts(r["kickoff"])
        if not after:
            raise ValueError("invalid historical-sample time")
        values = Counter(
            (
                o["type"]["name"],
                "reported prior to kickoff"
                if ts(o.get("lastUpdated")) and ts(o["lastUpdated"]) < ts(r["kickoff"])
                else "dated at/after kickoff or missing",
            )
            for o in d["items"]
        )
        historical.append(
            {
                "name": r["name"],
                "event": r["event"],
                "kickoff": r["kickoff"],
                "examined": r["observed"],
                "sha256": r["sha256"],
                "url": r["url"],
                "all_source_rows": len(d["items"]),
                "labels": [[a, b, c] for (a, b), c in sorted(values.items())],
            }
        )
    arch = read(private / "C_INVENTORY.json")["historical"]
    a = read(private / "A_research.json")["targets"]
    c = read(private / "C_SOURCE_GATE_RESULTS.json")
    inventory = {}
    for k, t in trees.items():
        if t["truncated"]:
            raise ValueError("truncated public tree")
        files = [r["path"] for r in t["tree"] if r["type"] == "blob"]
        inventory[k] = {
            "commit_tree": t["sha"],
            "public_file_paths": len(files),
            "tree_sha256": sha((directory / "trees" / (k + ".json")).read_bytes()),
            "explicit_expanded_candidate_paths": [
                p
                for p in files
                if re.search(r"longest|first[_-]?(five|5)|quarter", p, re.I)
            ],
        }
    sources = read(directory / "source-intake.json") + read(
        directory / "extra-owner-source-intake.json"
    )
    sourceinfo = [
        {
            k: r.get(k)
            for k in (
                "name",
                "owner",
                "url",
                "revision",
                "git_blob",
                "sha256",
                "bytes",
                "observed",
            )
        }
        for r in sources
    ]
    return dict(
        segments=segments,
        historical=historical,
        owner_tree_inventory=inventory,
        owner_bindings=sourceinfo,
        A_registered_targets=a,
        C_source_gate={
            "historical_candidate_views": c["historical_candidate_views"],
            "historical_qualified_offers": c["historical_qualified_offers"],
            "explicit_ESPN_native": c["historical_candidate_ESPN_native_subset"],
            "unique_games": arch["games"],
            "paper_offers": c["current_qualified_paper_offers"],
        },
    )


def report(facts):
    historical = facts["historical"]
    supp = Counter()
    total = 0
    for r in historical:
        if "unavailable" in r:
            continue
        for label, clock, n in r["labels"]:
            total += n
            if label in MARKETS:
                supp["rows"] += n
                supp[clock] += n
    groups = []
    for v in facts["segments"]:
        extra = v["details"].copy()
        for k in ("recorded_selected", "original_selected"):
            if k in extra:
                extra[k] = summarize(extra[k])
        groups.append(
            {
                "name": v["name"],
                "revision": v["revision"],
                "sha256": v["source_sha256"],
                **summarize(v["fields"]),
                **extra,
            }
        )
    return dict(
        schema="expanded-historical-market-coverage/1",
        source_groups=groups,
        source_summary=facts["owner_tree_inventory"],
        owner_source_bindings=facts["owner_bindings"],
        native_A_registered_targets=facts["A_registered_targets"],
        C_published_historical_gate=facts["C_source_gate"],
        historical_check={
            "weekly_selection_rule": "Earliest scheduled game of each 2026 REG week 1–12, with ESPN event ID as tie break. All rows, one page per game. Read on December 4 after all 12 events.",
            "games": len(historical),
            "all_provider_rows": total,
            "requested_market_labels": dict(supp),
            "authenticated_originals_from_late_reads": 0,
            "receipts": [
                {
                    k: r.get(k)
                    for k in (
                        "event",
                        "kickoff",
                        "examined",
                        "sha256",
                        "url",
                        "all_source_rows",
                    )
                }
                for r in historical
            ],
        },
        facts_sha256=sha(canon(facts) + b"\n"),
        scope="Within-source counts. Revisions, methods, repeated replay identities and overlapping source bodies cannot be summed as independent offers or NFL games.",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("facts", "public"):
        p.add_argument("--" + k, required=True, type=Path)
    for k in ("collect", "website", "origins", "h1"):
        p.add_argument("--" + k, type=Path)
    a = p.parse_args()
    if a.collect:
        f = collect(a.collect, a.website, a.origins, a.h1)
        dump(a.facts, f)
    else:
        f = read(a.facts)
    out = report(f)
    dump(a.public, out)
    print(
        json.dumps(
            {
                "sources": len(out["source_groups"]),
                "history": out["historical_check"]["requested_market_labels"],
                "public_sha256": sha(a.public.read_bytes()),
            }
        )
    )
