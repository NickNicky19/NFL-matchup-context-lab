"""Independent exact-rational reference of Section 77 production/allowance bands."""

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

from .s77_qa import ROOT, check, checked_json, packed, read_ndjson, unique


def reference(q):
    m = {k: sum(v, Fraction()) / len(v) for k, v in q.items() if len(v) >= 3}
    order = sorted(m.values())
    return {
        k: (
            v,
            (
                Fraction(bisect_left(order, v) + bisect_right(order, v), 2 * len(order))
                if len(order) >= 16
                else None
            ),
        )
        for k, v in m.items()
    }


def label(p):
    return (
        "unsupported"
        if p is None
        else "low"
        if p <= Fraction(1, 4)
        else "high"
        if p >= Fraction(3, 4)
        else "middle"
    )


def run(evidence, receipt=None):
    pub = ROOT / "reports/section77"
    registry = checked_json(receipt or pub / "intake.json")["private_projections"]
    get = lambda n: read_ndjson(
        evidence / "section77/intake" / (n + ".ndjson.gz"), registry[n]["gzip_sha256"]
    )
    report = checked_json(pub / "matchup-bands-results.json")
    history = get("history")
    offers = get("offers")
    records = unique(
        read_ndjson(
            evidence / "section77/windows/bands-predictions.ndjson.gz",
            report["private_predictions_sha256"],
        ),
        lambda r: r["offer_id"],
    )

    @lru_cache(maxsize=None)
    def previous(w, role, cat):
        player = defaultdict(list)
        defgame = defaultdict(list)
        defense = defaultdict(list)
        for h in history:
            if (
                h["season"] != 2026
                or h["week"] >= w
                or h["role"] != role
                or h["appearance"] != "Positive offensive participation"
            ):
                continue
            v = h["stats"].get(cat)
            if v is None:
                continue
            player[h["gsis"], h["team"]].append(v)
            defgame[h["opponent"], h["game"]].append(v)
        for (team, _), ys in defgame.items():
            defense[team].append(Fraction(sum(ys), len(ys)))
        return player, reference(player), defense, reference(defense)

    linked = []
    differences = []
    for o in offers:
        r = records[o["offer_id"]]
        w = o["week"]
        role = o["role"]
        k = o["category"]
        c = o["line"]
        check(c % 1 == 0.5, "Non-half point outside registration")
        own, player, df, defense = previous(w, role, k)
        pk = o["gsis"], o["team"]
        _, pr = player.get(pk, (None, None))
        _, dr = defense.get(o["opponent"], (None, None))
        pb, db = label(pr), label(dr)
        if (r["player_band"], r["defense_band"]) != (pb, db):
            differences.append(
                [
                    o["offer_id"],
                    w,
                    role,
                    k,
                    o["opponent"],
                    str(pr),
                    str(dr),
                    r["player_percentile"],
                    r["defense_percentile"],
                    pb,
                    db,
                    r["player_band"],
                    r["defense_band"],
                ]
            )
        a = own.get(pk, []) if pk in player else []
        ng = len(df[o["opponent"]]) if o["opponent"] in defense else 0
        hits = sum(y > c for y in a)
        misses = sum(y < c for y in a)
        signal = "over" if hits > misses else "under" if hits < misses else "abstain"
        z = o["literal_provider"]
        ref = (
            "over"
            if z is not None and z > c
            else "under"
            if z is not None and z < c
            else "abstain"
        )
        check(
            (
                r["player_observations"],
                r["defense_games"],
                r["player_direction"],
                r["provider_direction"],
            )
            == (len(a), ng, signal, ref),
            "Different eligible prior sample or unchanged baseline",
        )
        linked.append((o, pb, db, signal, ref))
    labs = unique(get("labels"), lambda l: l["offer_id"])
    cells = defaultdict(Counter)
    prim = defaultdict(Counter)
    for o, pb, db, signal, ref in linked:
        l = labs[o["offer_id"]]
        out = l["actual"]
        x = o["line"]
        state = (
            "over"
            if l["offensive_appearance"] and out is not None and out > x
            else "under"
            if l["offensive_appearance"] and out is not None and out < x
            else "other"
        )
        for split, v in [
            ("all", "all"),
            ("category", o["category"]),
            ("role", o["role"]),
            ("week", o["week"]),
            ("line_signal", signal),
        ]:
            key = (o["edition"], split, v, pb, db)
            cells[key]["offers"] += 1
            cells[key][state] += 1
        if pb == db and pb in ("high", "low") and state != "other":
            side = "over" if pb == "high" else "under"
            for name, value in (
                ("player_direction", signal),
                ("provider_direction", ref),
            ):
                q = prim[o["edition"], side, name]
                if value != "abstain":
                    q["matched"] += 1
                    q["band_wins"] += int(side == state)
                    q["baseline_wins"] += int(value == state)
    if differences:
        print(
            "differing rows", len(differences), "first differing field", differences[0]
        )
        print(
            "exact raw directional sums",
            [(k, dict(v)) for k, v in prim.items() if k[0] == "original_preslate"],
        )
        raise ValueError(
            "Earlier position/category quartile differs on exact arithmetic"
        )
    check(
        len(cells) == len(report["panels"]),
        "Directional coverage cell population differs",
    )
    for r in report["panels"]:
        c = cells[r["edition"], r["split"], r["value"], r["player"], r["defense"]]
        check(
            (c["offers"], c["over"], c["under"])
            == (r["offers"], r["overs"], r["unders"]),
            "Directional frequency differs",
        )
    outcomes = []
    for r in report["primary"]:
        c = prim[r["edition"], r["direction"], r["baseline"]]
        check(
            all(r[k] == c[k] for k in ("matched", "band_wins", "baseline_wins")),
            "Paired primary comparison differs",
        )
        outcomes.append(
            {
                k: r[k]
                for k in (
                    "edition",
                    "direction",
                    "baseline",
                    "matched",
                    "band_wins",
                    "baseline_wins",
                )
            }
        )
    return dict(
        earlier_cases=len(linked),
        earlier_quartile_partitions=previous.cache_info().currsize,
        exact_directional_cells=len(cells),
        paired_comparisons=outcomes,
        arithmetic="Exact rational player means, game-equal population means and tied percentile boundaries. Labels opened after forecast checks.",
        uncertainty_scope="Tests case membership, directional counts and paired point estimates. Bootstrap intervals are in the original report.",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence", required=True, type=Path)
    p.add_argument("--intake-receipt", type=Path)
    p.add_argument("--public", required=True, type=Path)
    a = p.parse_args()
    v = run(a.evidence, a.intake_receipt)
    a.public.write_bytes(packed(v) + b"\n")
    print(v["earlier_cases"], v["exact_directional_cells"])
