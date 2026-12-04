"""Reconstruct expanded sequence and longest-play windows from credited play values."""

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
from functools import lru_cache
import json
from pathlib import Path

import numpy as np

from .s77_qa import check, packed
from .s78_qa_grid import digest


def derive(raw, target):
    credits = {k: defaultdict(list) for k in ("player", "defense")}
    donors = defaultdict(list)
    outcomes = {}
    for r in raw:
        first = target == "rb_first_five"
        if r["position"] not in (("RB",) if first else ("RB", "WR", "TE")):
            continue
        key = r["season"], r["event"], r["team"], r["position"], r["gsis_id"]
        check(key not in outcomes, "Repeated player or game")
        if r["appearance"] != "Positive offensive participation":
            continue
        plays = r["plays"]["longest_rush" if first else "longest_reception"]
        count = r["periods"]["FULL"]["rush_att" if first else "rec"]
        if count is None or len(plays) != count:
            continue
        observed = (
            sum(plays[:5])
            if first and count >= 5
            else max(plays)
            if not first and count
            else None
        )
        check(
            observed == r["first_five_qualified" if first else "longest_reception"],
            "Credited play value differs",
        )
        unit = (
            observed if observed is not None else 0,
            int(observed is not None),
            int(observed is not None and observed >= 20),
        )
        outcomes[key] = unit
        credits["player"][key[0], key[2], key[3], key[4]].append(
            (r["week"], r["event"], unit)
        )
        donors[key[0], r["opponent"], key[3], r["week"], r["event"]].append(unit)
    for (s, opp, role, w, g), units in donors.items():
        value = tuple(Fraction(sum(a), len(a)) for a in zip(*units))
        credits["defense"][s, opp, role].append((w, g, value))
    return credits, outcomes


def run(raw_file, previous, private, public):
    reg = json.loads((public / "expanded-registration.json").read_text())
    lock = reg["source_locks"]
    check(
        digest(raw_file) == lock["audit4/expanded/derived_players.json"],
        "Unbound source",
    )
    raw = json.loads(raw_file.read_bytes())
    counts = Counter()
    prim = {}
    for target in ("receiver_longest", "rb_first_five"):
        history, actual = derive(raw, target)

        @lru_cache(maxsize=16000)
        def units(s, week, subject, kind, width, clock):
            old = sorted(
                hist for hist in history[kind].get(subject, ()) if hist[0] < week
            )
            if width:
                if clock == 0:
                    old = (
                        [r for r in old if week - width <= r[0]] if week > width else []
                    )
                else:
                    old = old[-width:] if len(old) >= width else []
            if len(old) < 3:
                return None
            return [
                float(Fraction(sum(r[2][j] for r in old), len(old))) for j in range(3)
            ] + [len(old)]

        for s in (2025, 2026):
            oldname = f"{s}-{target}-FULL.npz"
            newname = f"{s}-{target}.npz"
            check(
                digest(previous / oldname) == lock["section77/expanded/" + oldname],
                "Changed S77 cohort",
            )
            with np.load(previous / oldname, allow_pickle=False) as prev:
                orig = prev["keys"]
            with np.load(private / newname, allow_pickle=False) as new:
                ids = new["keys"]
                a = new["components"]
                widths = new["windows"].tolist()
            check(np.array_equal(orig, ids), "Changed original population/order")
            frame = {}
            for i, (sc, wc, event, team, opp, role, player) in enumerate(ids):
                week = int(wc)
                check(int(sc) == s, "Different season")
                counts["original_subjects"] += 1
                for c in range(2):
                    for j, k in enumerate(widths):
                        for index, (kind, subject) in enumerate(
                            [
                                ("player", (s, team, role, player)),
                                ("defense", (s, opp, role)),
                            ]
                        ):
                            v = units(s, week, subject, kind, k, c)
                            got = a[i, c, index, j]
                            if v is None:
                                check(
                                    np.isnan(got).all(), "Unqualified sequence history"
                                )
                            else:
                                check(
                                    np.allclose(got, v, rtol=1e-12, atol=1e-12),
                                    "Earlier window differs",
                                )
                            counts["component_windows"] += 1
                result = actual.get((s, event, team, role, player))
                if s == 2025 and result is not None:
                    for span in (13, 16):
                        vals = a[i, 0, :, widths.index(span), 2]
                        ref = a[i, 0, :, 0, 2]
                        if np.isfinite(vals).all() and np.isfinite(ref).all():
                            frame.setdefault(span, []).append(
                                (
                                    result[2],
                                    float(vals.mean()),
                                    float(ref.mean()),
                                    event,
                                    week,
                                )
                            )
            if s == 2025:
                for span, rows in frame.items():
                    z = next(
                        k
                        for k in json.loads(
                            (public / "expanded-summary.json").read_bytes()
                        )["primary"]
                        if k["target"] == target and k["player_window"] == span
                    )
                    n = len(rows)
                    b = sum((p - y) ** 2 for y, p, _, _, _ in rows) / n
                    ref = sum((r - y) ** 2 for y, _, r, _, _ in rows) / n
                    check(
                        n == z["matched"]
                        and len(set(r[3] for r in rows)) == z["games"]
                        and abs(b - z["brier"]) < 1e-12
                        and abs(ref - z["baseline_brier"]) < 1e-12,
                        "Changed primary scored population or Brier",
                    )
                    prim[f"{target}/{span}"] = dict(
                        matched=n, candidate=b, baseline=ref, games=z["games"]
                    )
    return dict(
        source_sha256=digest(raw_file),
        checks=dict(counts),
        primary=prim,
        scope="Independent complete component matrix and 2025 prespecified late-window Brier check from credited positive-appearance game statistics. No assumed observations from absent players.",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("raw", "previous", "private", "public", "out"):
        p.add_argument("--" + k, type=Path, required=True)
    a = p.parse_args()
    v = run(a.raw, a.previous, a.private, a.public)
    a.out.write_bytes(packed(v) + b"\n")
    print(v)
