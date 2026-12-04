"""Independent calendar-window, prior history and pregame empirical probability replay."""

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
from functools import lru_cache
import gzip
import json
from pathlib import Path
from statistics import median

from .s77_qa import ROOT, check, checked_json, packed, read_ndjson, sha, unique


def law(blocks, threshold):
    eligible = sum(len(v) for v in blocks)
    known = [[y for y in ys if y is not None] for ys in blocks]
    usable = [ys for ys in known if ys]
    if len(usable) < 3 or sum(map(len, known)) * 5 < 4 * eligible:
        return None
    return tuple(
        sum((Fraction(sum(f(y) for y in ys), len(ys)) for ys in usable), Fraction())
        / len(usable)
        for f in (
            lambda y: y,
            lambda y: y > threshold,
            lambda y: y < threshold,
            lambda y: y == threshold,
        )
    )


def run(evidence, intake_receipt=None, predictions=None):
    root = evidence / "section77"
    registry = checked_json(intake_receipt or ROOT / "reports/section77/intake.json")[
        "private_projections"
    ]
    get = lambda n: read_ndjson(
        root / "intake" / (n + ".ndjson.gz"), registry[n]["gzip_sha256"]
    )
    off = unique(get("offers"), lambda o: o["offer_id"])
    rows = [r for r in get("history") if r["season"] == 2026]
    schedule = [s for s in get("schedule") if s["season"] == 2026]
    timeline = defaultdict(list)
    byopp = defaultdict(list)
    snap = {}
    for r in sorted(rows, key=lambda x: (x["week"], x["event"], x["gsis"])):
        hist = timeline[r["gsis"], r["role"]]
        seq = [
            v["snaps"]
            for v in hist[-3:]
            if v["week"] < r["week"] and v["snaps"] is not None
        ]
        snap[r["game"], r["gsis"]] = median(seq) if len(seq) >= 2 else None
        hist.append(r)
        byopp[r["opponent"], r["role"]].append(r)
    with gzip.open(root / "windows/offer-index.ndjson.gz", "rt") as f:
        all_idx = unique((json.loads(s) for s in f), lambda r: r["case_id"])
    check(set(all_idx) == set(off), "Original window index population differs")
    gate_delta = 0
    for k, o in off.items():
        d = all_idx[k]
        seq = [x for x in timeline[o["gsis"], o["role"]] if x["week"] < o["week"]]
        n = sum(
            x["team"] == o["team"] and x["stats"].get(o["category"]) is not None
            for x in seq
        )
        check(
            (len(seq), n, n >= 4, n >= 5)
            == (
                d["prior_appearances"],
                d["same_team_group_known"],
                d["gate_4"],
                d["gate_5"],
            ),
            "Prior 4/5 qualifying cohort differs",
        )
        gate_delta += int((n >= 4, n >= 5) != (len(seq) >= 4, len(seq) >= 5))
    sample = {k for k in off if int(k[:8], 16) % 31 == 0}
    tests = [
        (span, component)
        for span in (4, 8, 12)
        for component in ("player", "combined", "combined-rank")
    ]
    method = {
        f"window-c{span:02}-{component}": (span, component) for span, component in tests
    }
    teams = sorted({s[k] for s in schedule for k in ("home", "away")})

    @lru_cache(maxsize=20000)
    def defense(week, role, cat, opp, n, work):
        blocks = defaultdict(list)
        for b in byopp[opp, role]:
            if not week - n <= b["week"] < week:
                continue
            if work is not None:
                prior = snap[b["game"], b["gsis"]]
                if prior is None or not work / 2 <= prior <= 2 * work:
                    continue
            blocks[b["game"]].append(b["stats"].get(cat))
        return list(blocks.values())

    @lru_cache(maxsize=8000)
    def percentile(w, role, k, op, n):
        vals = {}
        for t in teams:
            ys = law(defense(w, role, k, t, n, None), 0)
            if ys is not None:
                vals[t] = ys[0]
        if op not in vals or len(vals) < 16:
            return None
        v = vals[op]
        return float(
            (
                sum(x < v for x in vals.values())
                + 0.5 * sum(x == v for x in vals.values())
            )
            / len(vals)
        )

    done = Counter()
    unmet = Counter()
    near_boundary = 0
    all_percentiles = 0
    different = Counter()
    crossing = Counter()
    examples = []
    base = {}
    path = predictions or root / "windows-exact/window-predictions.ndjson.gz"
    if not path.exists() and predictions is None:
        path = root / "windows/window-predictions.ndjson.gz"
    with gzip.open(path, "rb") as f:
        for line in f:
            if not any(
                b in line for b in (b"window-c04-", b"window-c08-", b"window-c12-")
            ):
                continue
            r = json.loads(line)
            oid = r["case_id"]
            m = r["arm_id"]
            if m not in method:
                continue
            span, component = method[m]
            o = off[oid]
            w = o["week"]
            cat = o["category"]
            if w <= span:
                check(
                    all(r[k] is None for k in ("point", "p_over", "p_under", "p_push")),
                    "Short calendar window admitted",
                )
                unmet[span] += 1
            if component == "combined":
                base[oid, span] = (r["p_over"], r["p_under"])
            if r.get("rank_percentile") is not None:
                check(component == "combined-rank", "Unexpected percentile on this arm")
                all_percentiles += 1
                true = percentile(w, o["role"], cat, o["opponent"], span)
                if true is None or abs(true - r["rank_percentile"]) > 1e-9:
                    different[span] += 1
                    q, k = base[oid, span]
                    allowed = (
                        true is not None
                        and q is not None
                        and abs(q - k) >= 1e-12
                        and ((q > k and true >= 0.75) or (k > q and true <= 0.25))
                    )
                    if allowed != (r["point"] is not None):
                        crossing[span] += 1
                    if len(examples) < 6:
                        examples.append(
                            dict(
                                id_prefix=oid[:12],
                                span=span,
                                week=w,
                                category=cat,
                                role=o["role"],
                                opponent=o["opponent"],
                                empirical=r["rank_percentile"],
                                exact=true,
                                gate_changed=allowed != (r["point"] is not None),
                            )
                        )
            if oid not in sample:
                continue
            if w <= span or o["gsis"] is None or cat in ("anytime_td", "fpts"):
                out = None
                rank = None
            else:
                h = [z for z in timeline[o["gsis"], o["role"]] if z["week"] < w]
                es = [z["snaps"] for z in h[-3:] if z["snaps"] is not None]
                target = median(es) if len(es) >= 2 else None
                player = law(
                    [[z["stats"].get(cat)] for z in h if w - span <= z["week"]],
                    o["line"],
                )
                if component == "player":
                    out = player
                    rank = None
                else:
                    dy = (
                        law(
                            defense(w, o["role"], cat, o["opponent"], span, target),
                            o["line"],
                        )
                        if target is not None and target >= 15
                        else None
                    )
                    out = (
                        tuple((a + b) / 2 for a, b in zip(player, dy))
                        if player is not None and dy is not None
                        else None
                    )
                    rank = None
                    if component == "combined-rank" and out is not None:
                        rank = percentile(w, o["role"], cat, o["opponent"], span)
                        if rank is None or not (
                            (out[1] > out[2] and rank >= 0.75)
                            or (out[2] > out[1] and rank <= 0.25)
                        ):
                            out = None
            obs = [r[k] for k in ("point", "p_over", "p_under", "p_push")]
            if rank is not None and abs((r["rank_percentile"] or 0) - rank) > 1e-9:
                near_boundary += 1
            if out is None:
                check(
                    obs == [None] * 4, "Expected abstention on unqualified history/rank"
                )
            else:
                check(
                    all(
                        v is not None and abs(v - float(z)) < 1e-9
                        for v, z in zip(obs, out)
                    ),
                    "Different prior distribution or 50:50 blend",
                )
            done[m] += 1
    check(
        all(done[m] == len(sample) for m in method),
        "Missing or duplicate sampled window rows",
    )
    return dict(
        predictor_sha256=sha(path.read_bytes()),
        all_original_source_offers=len(off),
        checked_same_team_gate_disagreements_vs_total_appearances=gate_delta,
        audited_offer_sample=len(sample),
        sample_rule="First eight hexadecimal digits of original offer commitment modulo 31 equal zero.",
        sampled_point_probabilities_by_method=dict(done),
        complete_window_abstentions_by_span=dict(unmet),
        rank_value_roundoff_differences=near_boundary,
        all_available_rank_percentiles=all_percentiles,
        all_rational_value_differences_by_span=dict(different),
        all_rational_gate_crossings_by_span=dict(crossing),
        examples=examples,
        scope="The entire calendar-underfill population is checked. Earlier role/expected workload, equal-game credits, empirical three-way probabilities, player/defense blend and ranked support are replayed on the deterministic source sample.",
        interpretation="Window coverage and earlier credit support are distinct from issuer and source-quote chronology.",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence", required=True, type=Path)
    p.add_argument("--intake-receipt", type=Path)
    p.add_argument("--public", required=True, type=Path)
    p.add_argument("--predictions", type=Path)
    a = p.parse_args()
    v = run(a.evidence, a.intake_receipt, a.predictions)
    a.public.write_bytes(packed(v) + b"\n")
    print(v["audited_offer_sample"], v["rank_value_roundoff_differences"])
