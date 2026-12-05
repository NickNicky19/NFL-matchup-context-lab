"""Independent weekly-component arithmetic and real-case checks against the private scoring slice."""

import argparse
import gzip
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

from .s81a_scoring import digest, emit, encode

D = Decimal


def rows(path):
    with gzip.open(path, "rt") as f:
        return [json.loads(s) for s in f]


def verify(inputs, results, report):
    incoming = rows(inputs / "component-inputs.ndjson.gz")
    history = rows(results / "statistical-edition-1.ndjson.gz")
    raw = {(r["game"], r["player"]): r for r in incoming}
    if len(raw) != len(incoming):
        raise ValueError("Ambiguous scoring identities")
    counts = Counter()
    boundary = Counter()
    for x in history:
        r = raw[x["game"], x["player"]]
        b = r["box"]
        events = r["credits"]
        ctx = r["rare_play_context"]
        if x["score"] is None:
            if x["score_bounds"] is None or D(x["score_bounds"][0]) >= D(x["score_bounds"][1]):
                raise ValueError("Unexplained partial or non-increasing uncertainty bounds")
            counts["bounded_partials"] += 1
        if x["product"] == "kicker":
            subtotal = (
                3 * sum(b[f] for f in ("fg_made_0_19", "fg_made_20_29", "fg_made_30_39"))
                + 4 * b["fg_made_40_49"]
                + 5 * (b["fg_made_50_59"] + b["fg_made_60_"])
                + b["pat_made"]
                - b["fg_missed"]
                - b["pat_missed"]
            )
            expected = [subtotal - b["fg_blocked"] - b["pat_blocked"], subtotal]
            if [D(s) for s in x["score_bounds"]] != expected:
                raise ValueError("Independent kicker weekly arithmetic mismatch")
            for play, code, yards in events:
                if code == 70 and yards in (39, 40, 49, 50, 60):
                    if int(ctx[str(play)]["kick_distance"]) != yards:
                        raise ValueError("Mismatched credited FG distance")
                    boundary[str(yards)] += 1
            counts["weekly_kicker_checks"] += 1
            continue
        # Recompute unambiguous terms directly from weekly fields in decimal chart units.
        subtotal = (
            D(".04") * b["passing_yards"]
            + 4 * b["passing_tds"]
            - b["passing_interceptions"]
            + D(".1") * (b["rushing_yards"] + b["receiving_yards"])
            + 6 * (b["rushing_tds"] + b["receiving_tds"])
            + b["receptions"]
        )
        counts["weekly_base_points_checks"] += 1
        lo = hi = subtotal
        for play, code, yards in events:
            c = ctx.get(str(play)) or {}
            if code in (75, 104):
                if c.get("two_point_conv_result") != "success":
                    raise ValueError("Unconfirmed conversion")
                lo += 2
                hi += 2
            if code == 77:
                hi += 2
            if code == 106:
                team = {"JAC": "JAX", "LA": "LAR", "WSH": "WAS"}.get(c.get("posteam"), c.get("posteam"))
                if c.get("special_teams_play") == "0" and team == r["team"]:
                    lo -= 1
                    hi -= 1
                elif c.get("special_teams_play") != "0" or c.get("play_type") not in ("run", "pass"):
                    lo -= 1
            if code in (34, 36, 46, 48):
                if c.get("td_player_id") != r["player"]:
                    raise ValueError("Unconfirmed score attribution")
                lo += 6
                hi += 6
            if code in (56, 58, 60, 62):
                if c.get("special_teams_play") == "0":
                    if c.get("posteam") == c.get("td_team"):
                        lo += 6
                        hi += 6
                else:
                    hi += 6
            if code in (64, 108):
                hi += 6
        if [lo, hi] != [D(s) for s in x["score_bounds"]] or ((lo == hi) != (x["score"] is not None)):
            raise ValueError("Independent offense interval mismatch")
        if x["score"] is not None and D(x["score"]) != lo:
            raise ValueError("Independent final score mismatch")
        if x["score"] is not None and lo % 1 in (D(".5"), D("-.5")):
            counts["offensive_scores_on_exact_half_points"] += 1
        if x["score"] is not None and lo < 0:
            counts["negative_offensive_scores"] += 1
    if set(boundary) != {"39", "40", "49", "50", "60"}:
        raise ValueError("Missing observed boundary kicks")
    cases = [
        ("2025_01_MIN_CHI", "00-0034827", 4400, 23, 11),
        ("2025_15_ARI_HOU", "00-0040583", 653, 56, 1),
        ("2025_02_CAR_ARI", "00-0036933", 114, 60, 3),
        ("2025_02_NE_MIA", "00-0036328", 3418, 46, 90),
        ("2025_01_MIA_IND", "00-0036212", 3196, 77, 0),
        ("2025_01_MIA_IND", "00-0038720", 3196, 104, 0),
        ("2025_02_LA_TEN", "00-0039750", 3855, 74, 0),
        ("2025_01_ARI_NO", "00-0038567", 3903, 71, 46),
    ]
    for game, pid, play, code, yards in cases:
        if [play, code, yards] not in raw[game, pid]["credits"]:
            raise ValueError("Named play-level audit sample missing")
    counts["physical_named_play_samples"] = len(cases)
    out = dict(
        scope="Separate decimal weekly calculation and event reconciliation, internal producer verification.",
        checked=dict(counts),
        observed_made_fg_boundary_counts=dict(boundary),
        ledger_sha256=digest((results / "statistical-edition-1.ndjson.gz").read_bytes()),
        independent_venue_settlements=0,
    )
    emit(report, encode(out))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for name in ("inputs", "results", "report"):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    verify(args.inputs, args.results, args.report)
