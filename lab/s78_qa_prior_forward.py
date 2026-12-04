"""Check a pregame carryover issue by reconstructing every personal history and order."""

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
import json
import math
from pathlib import Path

from .s77_qa import check, instant, packed, unique
from .s78_qa_grid import rows, digest
from .s78_qa_mixtures import side
from .s78_qa_forward import token


def verify(base, pub):
    private = json.loads(
        gzip.decompress((base / "forward-issued.json.gz").read_bytes())
    )
    source = json.loads(gzip.decompress((base / "forward-input.json.gz").read_bytes()))
    meta = json.loads((base / "forward-manifest.json").read_text())
    reg = json.loads((pub / "carryover-forward-registration.json").read_text())
    check(
        token(source) == private["source_sha256"]
        and token(private) == meta["private_content_sha256"],
        "Different private source or issue",
    )
    check(
        digest(base / "history.ndjson.gz") == reg["source"]["carryover_donors_sha256"],
        "Unbound prior credits",
    )
    original = unique(source["cases"], lambda r: r["offer_id"])
    cases = unique(private["cases"], lambda r: r["offer_id"])
    check(list(original) == list(cases), "Changed membership")
    history = defaultdict(list)
    for h in rows(base / "history.ndjson.gz"):
        history[h["player"], h["role"]].append(h)
    pool = defaultdict(list)
    tally = Counter()
    changed = Counter()
    for oid, c in cases.items():
        o = original[oid]
        check(
            all(c[k] == v for k, v in o.items())
            and instant(o["source_observed"])
            <= instant(private["issued_at"])
            < instant(o["kickoff"]),
            "Late/corrupt issue",
        )
        season = o["season"]
        wk = o["week"]
        cat = o["category"]
        cut = o["line"]
        team = {"LA": "LAR", "WSH": "WAS", "OAK": "LV"}.get(o["team"], o["team"])
        eligible = [
            h for h in history[o["gsis"], o["role"]] if h["values"].get(cat) is not None
        ]
        current = [
            h["values"][cat]
            for h in eligible
            if h["season"] == season and h["team"] == team and h["week"] < wk
        ]
        older = [h["values"][cat] for h in eligible if h["season"] == season - 1]
        n = len(current)
        m = len(older)
        check(
            (n, m) == (c["current_known"], c["previous_known"]),
            "Different role or credits",
        )
        now = sum(i > cut for i in current)
        old = sum(i > cut for i in older)
        for arm in ("current", "shrink4_1", "neutral"):
            q = Fraction(1, 2)
            mu = ess = None
            if arm == "current":
                q, mu, ess = (
                    (Fraction(now, n), Fraction(sum(current), n), n)
                    if n >= 4
                    else (None, None, None)
                )
            elif arm == "shrink4_1":
                q, mu, ess = (
                    (
                        (now + Fraction(4 * old, m)) / (n + 4),
                        (sum(current) + Fraction(4 * sum(older), m)) / (n + 4),
                        Fraction((n + 4) ** 2, n + Fraction(16, m)),
                    )
                    if n >= 4 and m >= 4
                    else (None, None, None)
                )
            a = c["methods"][arm]
            name = side(q)
            check(
                a["side"] == (None if name == "abstain" else name),
                "Changed prior direction",
            )
            for want, got in (
                (q, a["p_over"]),
                (mu, a["point"]),
                (ess, a["effective_n"]),
            ):
                check(
                    got is None
                    if want is None
                    else got is not None
                    and math.isclose(float(want), got, rel_tol=1e-12, abs_tol=1e-12),
                    "Prior predictive value differs",
                )
            if name != "abstain":
                pool[arm, name].append(
                    (oid, c["gsis"], max(a["p_over"], a["p_under"]), max(q, 1 - q))
                )
            tally["forecast_rows"] += 1
    for r in private["lists"]:
        arm, s, cap = (r[k] for k in ("arm", "side", "capacity"))
        group = sum(
            (
                pool[arm, side_]
                for side_ in (("over", "under") if s == "mixed" else (s,))
            ),
            [],
        )
        for col in (2, 3):
            ranks = {}
            for x in sorted(group, key=lambda x: (-x[col], x[0])):
                ranks.setdefault(x[1], x[0])
            ordered = list(ranks.values())[:cap]
            if col == 2:
                check(ordered == r["ordered"], "Original carryover order differs")
                tally["source_orders"] += 1
            elif ordered != r["ordered"]:
                changed["order"] += 1
                changed["membership"] += int(set(ordered) != set(r["ordered"]))
    return dict(
        issued_cases=len(cases),
        counts=dict(tally),
        rational_tie_sensitivity=dict(changed),
        scope="Reconstructed every original W13 carryover probability, point and effective sample and every saved ranking. No scores or private selection/offer identities are published.",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private", type=Path, required=True)
    p.add_argument("--public", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    v = verify(a.private, a.public)
    a.out.write_bytes(packed(v) + b"\n")
    print(v)
