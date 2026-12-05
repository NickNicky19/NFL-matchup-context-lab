"""Reconcile October publisher player-log IDs without changing earlier forecast membership."""

import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

from .s82_prop import dump_rows
from .s82_sources import (
    ANCHORS,
    MARKETS,
    NICK,
    TRENDS,
    bind,
    identity_index,
    sha,
    source_rows,
)
from .selection_policy import encoded

LOGS = "225e63880762289394e93255f054de1320e77382482041ad134353ad07b6e2e1"


def recover(folder, dest):
    inputs = json.loads(
        gzip.decompress((folder / "schedule-roster.json.gz").read_bytes())
    )
    old_dates, old_teams = identity_index(
        inputs, source_rows(folder / "gap-identities.body.gz", TRENDS)
    )
    logs = list(source_rows(folder / "gap-game-log-identities.body.gz", LOGS))
    assertions = defaultdict(set)
    venues = Counter()
    for r in logs:
        g = inputs["games"].get(r["espn_game_id"])
        venues[r["venue"]] += 1
        if not g:
            continue
        t = NICK.get(r["team"].split()[-1])
        # A neutral site still has an officially designated home and away team.
        r["home_away"] = "home" if g["home"] == t else "away"
        if r["venue"] != "neutral" and r["venue"] != r["home_away"]:
            raise ValueError("Inconsistent publisher location")
        assertions[r["espn_game_id"], r["player_id"]].add(r["espn_player_id"])
    new_dates, new_teams = identity_index(inputs, logs)
    seen = defaultdict(list)
    crosscheck = Counter()
    for number, r in enumerate(source_rows(folder / "gap-nfl.body.gz", ANCHORS), 2):
        if not r["player_id"].startswith("nfl:") or r["market"] not in MARKETS:
            continue
        before, _ = bind(r, old_dates, old_teams)
        after, _ = bind(r, new_dates, new_teams)

        def concordant(q):
            support = assertions[q["espn_game"], q["publisher_player"]]
            return (
                "missing"
                if not support
                else "matched"
                if support == {q["espn_player"]}
                else "conflict"
            )

        if before:
            crosscheck[concordant(before)] += 1
        if before or not after or concordant(after) != "matched":
            continue
        row = {k: v for k, v in after.items() if k != "origin_kind"}
        seen[encoded(row)].append((number, after["origin_kind"]))
    rows = []
    for packed, anchors in sorted(seen.items()):
        row = json.loads(packed)
        row["ids"] = [f"{ANCHORS}:{n}" for n, _ in sorted(anchors)]
        row["origin_kind"] = "+".join(sorted({a for _, a in anchors}))
        rows.append(row)
    if any(r["category"] != "anytime_td" for r in rows):
        raise ValueError(
            "A new predictive target requires a separate prospective definition"
        )
    private = folder / "supplemental-scorer-yes-observations.ndjson.gz"
    dump_rows(private, rows)
    total = len(rows)
    publication = dict(
        schema="s82-supplemental-numeric-player-crosswalk/1",
        identity_source_sha256=LOGS,
        anchor_source_sha256=ANCHORS,
        independently_bound_player_log_rows=len(logs),
        source_home_away_and_neutral=venues,
        original_matched_anchor_numeric_player_id_check=crosscheck,
        additional_matched_anchors=sum(map(len, seen.values())),
        additional_unique_versions=total,
        additional_book_specific_threshold_terms=len(
            {(r["book"], r["athlete"], r["event"], r["line"]) for r in rows}
        ),
        athlete_games=len({(r["athlete"], r["event"]) for r in rows}),
        athletes=len({r["athlete"] for r in rows}),
        games=len({r["event"] for r in rows}),
        weeks=sorted({r["week"] for r in rows}),
        new_raw_source_rows=0,
        additional_numeric_statistical_methods_scored=0,
        changes_to_original_orders=0,
        more_and_less_selection_policy_eligible=0,
        market="Anytime touchdown scorer, Yes only",
        source_read_clock=json.loads(
            (folder / "gap-game-log-identities.meta.json").read_bytes()
        )["captured"],
        coverage=sorted(
            [
                dict(book=b, week=w, versions=n)
                for (b, w), n in Counter((r["book"], r["week"]) for r in rows).items()
            ],
            key=lambda z: (z["book"], z["week"]),
        ),
        commitment=sha(private),
        qualification="Later private player-log metadata crosschecks numeric ESPN player and event IDs, as well as exact season-week roster role, canonical name, sides and scheduled game. Covers same old CSV, additional recovered attributed versions only. No source game outcomes, athlete production, scoring narrative or box-score grade establish native anytime-TD eligibility/settlement. No original or new forecasts graded for this addendum; all October fixed policies retain their original cohort.",
    )
    dest.write_bytes(encoded(publication))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("public", type=Path)
    a = p.parse_args()
    recover(a.folder, a.public)
