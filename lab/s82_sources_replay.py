"""Replay coverage counts from privacy-minimized row-level membership and masks."""

import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
from pathlib import Path

from .s77_windows import gz_records
from .s82_sources import ANCHORS, TRENDS, bind, identity_index, source_rows
from .selection_policy import encoded


def alias(values):
    return hashlib.sha256(encoded(values)).hexdigest()


def metadata(report, remove):
    return {k: v for k, v in report.items() if k not in remove}


def project(folder, public):
    agg = {
        topic: json.loads((public / ("sources-" + topic + ".json")).read_bytes())
        for topic in ("gap", "gap-finals", "publisher", "editorial")
    }
    inputs = json.loads(
        gzip.decompress((folder / "schedule-roster.json.gz").read_bytes())
    )
    date, ids = identity_index(
        inputs, source_rows(folder / "gap-identities.body.gz", TRENDS)
    )
    raw = []
    for r in source_rows(folder / "gap-nfl.body.gz", ANCHORS):
        if not r["player_id"].startswith("nfl:"):
            raw.append(None)
            continue
        _, reason = bind(r, date, ids)
        raw.append([r["market"], not bool(r["game_id"]), reason])
    normalized = []
    for r in gz_records(folder / "odds-gap-terms.ndjson.gz"):
        t = alias(
            [
                r[k]
                for k in (
                    "event",
                    "athlete",
                    "category",
                    "period",
                    "book",
                    "side",
                    "line",
                )
            ]
        )
        normalized.append(
            [
                r["season"],
                r["week"],
                r["book"],
                r["category"],
                r["period"],
                t,
                alias(r["athlete"]),
                alias(r["event"]),
            ]
        )
    labels = [
        [r["reason"], r["supplier_check"]]
        for r in gz_records(folder / "odds-gap-labels.ndjson.gz")
    ]
    display = []
    for r in gz_records(folder / "publisher-display-audit.ndjson.gz"):
        display.append(
            [
                r["display"],
                r["market"],
                r.get("position"),
                r.get("period"),
                r.get("week"),
                r["threshold"] is not None,
                alias(r["event"]) if r.get("event") else None,
                alias([r["event"], r["athlete"]]) if r.get("event") else None,
                r.get("sensitivity"),
            ]
        )
    edit = [
        [
            r["article"],
            r["market"],
            r["tier"] or "unmarked",
            alias([r["game"], r["player"], r["market"], r["threshold"]]),
            alias(r["game"]) if r["game"] else None,
            alias(r["player"]) if r["player"] else None,
        ]
        for r in json.loads((folder / "editorial-bindings.json").read_bytes())
    ]
    obj = dict(
        gap=metadata(
            agg["gap"],
            ("raw_stage", "raw_nfl_markets", "exclusion_funnel", "qualified", "matrix"),
        ),
        final=metadata(
            agg["gap-finals"],
            ("unique_athlete_game_targets", "dispositions", "supplier_crosscheck"),
        ),
        display=metadata(agg["publisher"], ("visible_by_table", "coverage")),
        edit=metadata(
            agg["editorial"],
            (
                "articles",
                "published_rows",
                "per_market",
                "tagged_variants",
                "unique_terms",
                "unique_athletes",
                "unique_games",
                "bound_before_official_kickoff",
            ),
        ),
        raw=raw,
        normalized=normalized,
        outcomes=labels,
        publisher=display,
        editorial=edit,
    )
    (folder / "source-counts-projection.json.gz").write_bytes(
        gzip.compress(encoded(obj), mtime=0)
    )


def replay(folder, out):
    obj = json.loads(
        gzip.decompress((folder / "source-counts-projection.json.gz").read_bytes())
    )
    gap = obj["gap"]
    market = Counter()
    scope = Counter()
    excluded = Counter()
    for r in obj["raw"]:
        scope["all_sports_source_rows"] += 1
        if r:
            m, blank, reason = r
            scope["NFL_raw_anchors"] += 1
            scope["NFL_missing_native_game_id"] += blank
            market[m] += 1
            if reason:
                excluded[reason] += 1
            else:
                scope["matched_source_anchor_rows"] += 1

    def shape(rs):
        return dict(
            observations=len(rs),
            distinct_terms=len({r[5] for r in rs}),
            athletes=len({r[6] for r in rs}),
            games=len({r[7] for r in rs}),
            weeks=sorted({r[1] for r in rs}),
            observed_under_prices=0,
            simultaneous_price_pairs=0,
        )

    g = defaultdict(list)
    for row in obj["normalized"]:
        g[tuple(row[:5])].append(row)
    gap.update(
        raw_stage=scope,
        raw_nfl_markets=market,
        exclusion_funnel=excluded,
        qualified=shape(obj["normalized"]),
        matrix=[
            dict(season=s, week=w, book=b, category=c, period=p, **shape(rs))
            for (s, w, b, c, p), rs in sorted(g.items())
        ],
    )
    final = obj["final"]
    final.update(
        unique_athlete_game_targets=len(obj["outcomes"]),
        dispositions=Counter(r[0] for r in obj["outcomes"]),
        supplier_crosscheck=Counter(r[1] for r in obj["outcomes"]),
    )

    def cell(rs):
        return dict(
            rows=len(rs),
            numeric=sum(r[5] for r in rs),
            event_bound=sum(r[6] is not None for r in rs),
            distinct_games=len({r[6] for r in rs if r[6]}),
            athlete_games=len({r[7] for r in rs if r[7]}),
            full_game_stat_sensitivity=Counter(r[8] for r in rs if r[8]),
            confirmed_source_specific_offer_contracts=0,
            confirmed_settlements=0,
        )

    show = obj["publisher"]
    agg = obj["display"]
    matrix = defaultdict(list)
    for r in show:
        matrix[tuple(r[:5])].append(r)
    agg.update(
        visible_by_table={
            d: cell([r for r in show if r[0] == d])
            for d in sorted({r[0] for r in show})
        },
        coverage=[
            dict(display=d, market=m, position=p, period=t, week=w, **cell(rs))
            for (d, m, p, t, w), rs in sorted(matrix.items(), key=lambda i: str(i[0]))
        ],
    )
    edit = obj["edit"]
    e = obj["editorial"]
    edit.update(
        articles=Counter(r[0] for r in e),
        published_rows=len(e),
        per_market=Counter(r[1] for r in e),
        tagged_variants=Counter(r[2] for r in e),
        unique_terms=len({r[3] for r in e if r[4]}),
        unique_athletes=len({r[5] for r in e if r[5]}),
        unique_games=len({r[4] for r in e if r[4]}),
        bound_before_official_kickoff=sum(bool(r[4]) for r in e),
    )
    out.mkdir(parents=True, exist_ok=True)
    for name, summary in (
        ("gap", gap),
        ("gap-finals", final),
        ("publisher", agg),
        ("editorial", edit),
    ):
        (out / ("sources-" + name + ".json")).write_bytes(encoded(summary))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=("project", "replay"))
    p.add_argument("folder", type=Path)
    p.add_argument("public", type=Path)
    a = p.parse_args()
    (project if a.stage == "project" else replay)(a.folder, a.public)
