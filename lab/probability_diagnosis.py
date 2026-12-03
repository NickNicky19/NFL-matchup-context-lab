"""Replay fixed earlier-frequency controls, named-side reliability and original Under list robustness."""

import argparse
from collections import Counter, defaultdict
from gzip import GzipFile, decompress
from hashlib import sha256
from pathlib import Path
from statistics import fmean
import json

from .evaluate import c_action_law
from .law_evidence import Evidence
from .probability_audit import LOCK
from .probability_diagnosis_stats import paired, populations, reliability_rows, score
from .selection_sensitivity import ARMS_ALL, canonical_hash
from .tactical_inputs import private as outside, put
from .tactical_study import locked

REG_ID = "lab-h1-diagnostics-audit4-v1"
REG_SHA = "e958a590af20bfc23481d2e896b652041a4f581bce0e69679ccac53549feabea"
H1_SHA = "bd595dcec4d68284dee91725e08b92c877f0cecc0d9e3109c7af3c589d11bc52"
SELECTION_SHA = "c8caca272945147dae25a3d0959128ae3bbd16e11073f3c65e7ece556a416888"
NUMERIC = (
    "pass_yd",
    "pass_td",
    "pass_cmp",
    "pass_att",
    "pass_int",
    "rush_yd",
    "rush_att",
    "rec",
    "rec_yd",
    "rush_rec_yd",
)
EXCLUDED = {
    "anytime_td": "No saved H1 binary anytime-score law or action/TD contract in this exact offer frame.",
    "chart_ppr": "No identically settled chart-PPR score, case or saved H1 law in this offer frame.",
}
KINDS = ("pooled", "category", "category_line")
PAIRS = (
    ("website", "1"),
    ("website", "1_rank_only"),
    ("alpha_1", "alpha_0"),
    ("alpha_1", "alpha_0.5"),
    ("website", "tactical_website_mask"),
    ("website", "tactical_c0_mask"),
)
CONTROLS = [f"prior_w6_{week}_{kind}" for week in (7, 8) for kind in KINDS]


def load_exact(path, expected):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"Unexpected source bytes {path.name}")
    return json.loads(raw)


def gzip_rows(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as target, GzipFile(filename="", mode="wb", fileobj=target, mtime=0) as stream:
        stream.write(
            (json.dumps(rows, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n").encode()
        )
    return sha256(path.read_bytes()).hexdigest()


def training_controls(web, provider, end):
    if end not in (7, 8):
        raise ValueError("Unregistered training cutoff")
    grants = {}
    for r in provider:
        if 6 <= r["week"] <= end:
            key = r["week"], r["event"], r["player_id"], r["category"]
            if key in grants:
                raise ValueError("Repeated literal training identity")
            grants[key] = r
    totals = defaultdict(Counter)
    tally = Counter()
    cases = []
    seen = set()
    for w in sorted(web, key=lambda r: r["week"]):
        if not 6 <= w["week"] <= end:
            continue
        for row in w["offers"]:
            game, player, cat = row["game"], row["player"], row["category"]
            key = w["week"], game, player, cat
            if key in seen:
                raise ValueError("Duplicate player-game/category in H1 training evidence")
            seen.add(key)
            tally["h1_offers"] += 1
            ref = grants.get(key)
            if not ref:
                tally["outside_literal_provider"] += 1
                continue
            if (
                (ref["line"], ref["book"]) != (row["line"], row["book"])
                or row["period"] != "player_game"
                or row["line"] % 1 != 0.5
            ):
                raise ValueError("Ambiguous original threshold, book or period in earlier association")
            if ref["grade"] == "dnp":
                tally["dnp"] += 1
                continue
            if ref["actual"] is None:
                tally["missing_grade"] += 1
                continue
            if ref["actual"] == row["line"]:
                tally["push"] += 1
                continue
            y = int(ref["actual"] > row["line"])
            tally["known"] += 1
            for idx in (("all",), ("category", cat), ("line", cat, row["line"])):
                totals[idx][y] += 1
            cases.append(
                dict(
                    week=w["week"],
                    game=game,
                    player=player,
                    category=cat,
                    book=row["book"],
                    line=row["line"],
                    period=row["period"],
                    origin=w["origin"],
                    outcome=y,
                )
            )
    cases.sort(key=lambda r: (r["week"], r["game"], r["player"], r["category"], r["book"], r["line"]))
    if not cases or max(r["week"] for r in cases) > end:
        raise ValueError("No strictly earlier training evidence")
    return (
        totals,
        dict(
            producer_weeks=[r["week"] for r in sorted(web, key=lambda i: i["week"]) if 6 <= r["week"] <= end],
            issue_origins=[
                dict(
                    week=r["week"],
                    origin=r["origin"],
                    decision_at=r["decision_at"],
                    revision=r["source"]["revision"],
                )
                for r in sorted(web, key=lambda i: i["week"])
                if 6 <= r["week"] <= end
            ],
            source_sha256=canonical_hash(cases),
            players=len({r["player"] for r in cases}),
            games=len({r["game"] for r in cases}),
            by_category={
                cat: {"decided": sum(totals["category", cat].values()), "overs": totals["category", cat][1]}
                for cat in NUMERIC
            },
            counts=dict(tally),
        ),
        cases,
    )


def prior(counts, kind, category, line):
    pool = counts.get(("all",), {})
    if not sum(pool.values()):
        return None, "unavailable", 0
    pop = (pool.get(1, 0) + 0.5) / (sum(pool.values()) + 1)
    if kind == "pooled":
        return pop, "pooled", sum(pool.values())
    cats = counts.get(("category", category), {})
    n = sum(cats.values())
    cat = (cats.get(1, 0) + 0.5) / (n + 1) if n else pop
    if kind == "category":
        return cat, "category" if n else "pooled_fallback", n
    if kind != "category_line":
        raise ValueError("Unknown prior type")
    exact = counts.get(("line", category, line), {})
    den = sum(exact.values())
    return (
        (exact.get(1, 0) + 20 * cat) / (den + 20),
        "exact_line_shrunk" if den else "category_fallback" if n else "pooled_fallback",
        den,
    )


def case_key(c):
    return c["week"], c["g"], c["p"], c["k"], c["book"], c["line"], c["period"], c["origin"]


def status(v):
    return {"OVER": 1, "UNDER": 0, "PUSH": "push", "DNP": "dnp", "UNKNOWN": "unknown"}[v]


def bind_cases(raw, prior_count, web, overlay):
    byweb = {}
    for w in web:
        if w["week"] < 9:
            continue
        for a in w["offers"]:
            key = (
                w["week"],
                a["game"],
                a["player"],
                a["category"],
                a["book"],
                a["line"],
                a["period"],
                w["origin"],
            )
            if key in byweb:
                raise ValueError("Repeated evaluation reference")
            byweb[key] = (a, w["policy"]["categories"][a["category"]]["scale"])
    accepted = []
    if len(raw) != len(overlay) or len(raw) != len(byweb):
        raise ValueError("H1 evidence frame count differs")
    for i, (c, delta) in enumerate(zip(raw, overlay, strict=True)):
        wk = c["week"]
        source, scale = byweb[case_key(c)]
        copy = dict(
            week=wk,
            g=c["g"],
            p=c["p"],
            k=c["k"],
            pos=c["pos"],
            team=c["team"],
            opp=c["opp"],
            id=c["id"],
            origin=c["origin"],
            source=c["source"],
            team_role=c["pos"],
            original=status(c["verdict"]),
            later=status(delta["reviewed"]),
            actual_original=c["actual"],
            actual_later=delta["reviewed_actual"],
            label_evidence=delta["evidence"],
        )
        if (
            c["id"] != i
            or delta["id"] != i
            or c["verdict"] != delta["prior"]
            or c["actual"] != delta["prior_actual"]
        ):
            raise ValueError("Changed original H1 ordering or occurrence")
        if (wk, c["g"], c["p"], c["k"], c["book"], c["line"], c["period"], c["origin"]) != tuple(
            delta[f] for f in ("week", "event", "player", "category", "book", "line", "period", "origin")
        ):
            raise ValueError("Corrected H1 outcome key differs")
        if (source["position"], source["team"], source["opponent"]) != (c["pos"], c["team"], c["opp"]) or any(
            wk <= end for end in prior_count
        ):
            raise ValueError("Invalid historical role or forecast chronology")
        laws = {}
        for arm in ARMS_ALL:
            if arm == "tactical":
                laws[arm] = c["tactical_over"]
            else:
                law = c_action_law(c["probs"].get(arm))
                laws[arm] = law.over if law else None
                if law and law.push != 0:
                    raise ValueError("Push-capable law cannot enter H1 half-point score")
        bindings = {}
        for end, counts in prior_count.items():
            for kind in KINDS:
                key = f"prior_w6_{end}_{kind}"
                laws[key], basis, den = prior(counts, kind, c["k"], c["line"])
                bindings[key] = [basis, den]
        copy.update(
            laws=laws,
            prior_support=bindings,
            under_margin={key: (c["line"] - point) / scale for key, point in c["points"].items()},
            eligibility={
                key: g["static_and_point_ratio_eligible"]
                for key, g in source["reference_by_strength"].items()
            },
            website_side=c["selector"]["webside"],
            calibration=c["calibration"],
            offer_sha256=canonical_hash(case_key(c)),
        )
        accepted.append(copy)
    return accepted


def rate(wins, decided):
    return wins / decided if decided else None


def grade_list(rows, side):
    checked = [r for r in rows if r["later"] in (0, 1)]
    wins = sum((r["later"] == 1) == (side == "over") for r in checked)
    return dict(
        slots=len(rows),
        known=len(checked),
        wins=wins,
        losses=len(checked) - wins,
        rate=rate(wins, len(checked)),
        unknown=sum(r["later"] == "unknown" for r in rows),
        dnp=sum(r["later"] == "dnp" for r in rows),
        push=sum(r["later"] == "push" for r in rows),
        games=len({r["g"] for r in rows}),
        players=len({r["p"] for r in rows}),
        weeks=sorted({r["week"] for r in rows}),
    )


def selector_diagnosis(cases, orders):
    lists = {(o["week"], o["method"], o["side"]): o["ids"] for o in orders}
    if len(lists) != len(orders):
        raise ValueError("Duplicate order identity")
    results = []
    slots = []
    capture = []
    for wk in (9, 10, 11, 12):
        for method in sorted({m for pair in PAIRS for m in pair}):
            ids = lists[wk, method, "under"]
            if (
                len(ids) != 12
                or len({cases[i]["p"] for i in ids}) != 12
                or any(cases[i]["week"] != wk for i in ids)
            ):
                raise ValueError("Invalid fixed weekly Under list or repeat player")
            for rank, i in enumerate(ids, 1):
                c = cases[i]
                in_all = all(i in lists[wk, "alpha_" + a, "under"] for a in ("0", "0.5", "1"))
                min_margin = min(c["under_margin"].values())
                slots.append(
                    dict(
                        id=i,
                        week=wk,
                        method=method,
                        rank=rank,
                        source=c["source"],
                        position=c["pos"],
                        category=c["k"],
                        three_list_member=in_all,
                        all_points_under=min_margin > 0,
                        all_strength_gates=all(c["eligibility"].values()),
                        minimum_under_margin=min_margin,
                        grade=c["later"],
                        actual=c["actual_later"],
                    )
                )
            pool = []
            # Full Website mask and C rank-only share a saved eligible side. Other original procedures own their gates.
            for c in cases:
                if c["week"] != wk:
                    continue
                if method in ("website", "1_rank_only", "tactical_website_mask"):
                    if c["website_side"] == "under":
                        pool.append(c)
                elif method == "1":
                    p = c["laws"]["1_cal"]
                    if c["eligibility"]["1"] and p is not None and p < 0.5:
                        pool.append(c)
                elif method == "tactical_c0_mask":
                    p = c["laws"]["tactical"]
                    if c["eligibility"]["0"] and p is not None and p < 0.5:
                        pool.append(c)
            for cap in (6, 12):
                sub = [cases[i] for i in ids[:cap]]
                rec = dict(week=wk, method=method, capacity=cap, **grade_list(sub, "under"))
                rec["ticket_state"] = (
                    "all_hit" if rec["wins"] == cap else "known_loss" if rec["losses"] else "indeterminate"
                )
                if pool:
                    if not set(ids[:cap]) <= {r["id"] for r in pool}:
                        raise ValueError("Selected member falls outside saved comparator eligibility")
                    all_wins = sum(r["later"] == 0 for r in pool)
                    rec["pool"] = grade_list(pool, "under")
                    rec["share_of_pool_wins_captured"] = rate(rec["wins"], all_wins)
                capture.append(rec)
    for a, b in PAIRS:
        bygroup = defaultdict(list)
        for wk in (9, 10, 11, 12):
            x, y = lists[wk, a, "under"], lists[wk, b, "under"]
            for arm, order, other in ((a, x, y), (b, y, x)):
                for rank, i in enumerate(order, 1):
                    c = cases[i]
                    changes = "shared" if i in other else "exclusive"
                    sides = sum(m > 0 for m in c["under_margin"].values())
                    eligible = sum(c["eligibility"].values())
                    three_lists = sum(
                        i in lists[wk, "alpha_" + alpha, "under"] for alpha in ("0", "0.5", "1")
                    )
                    actual = c["actual_later"]
                    strs = (
                        ("total", "all"),
                        ("rank_band", "1–3" if rank <= 3 else "4–6" if rank <= 6 else "7–12"),
                        ("position", c["pos"]),
                        ("stat_category", c["k"]),
                        (
                            "zero_grade",
                            "unknown or DNP" if actual is None else "zero" if actual == 0 else "nonzero",
                        ),
                        ("source", c["source"]),
                        ("strengths_on_under_side", str(sides)),
                        ("three_alpha_list_count", str(three_lists)),
                        ("strengths_passing_gate", str(eligible)),
                    )
                    for dim, val in strs:
                        bygroup[arm, changes, dim, val].append(c)
        for (arm, grp, dim, val), sub in sorted(bygroup.items()):
            results.append(
                dict(
                    first=a,
                    second=b,
                    arm=arm,
                    membership=grp,
                    dimension=dim,
                    level=val,
                    mean_minimum_under_margin=fmean(min(c["under_margin"].values()) for c in sub)
                    if len(sub) >= 5
                    else None,
                    **grade_list(sub, "under"),
                )
            )
    return dict(decomposition=results, pool_and_tickets=capture, private_order=evidence_order(orders)), slots


def evidence_order(orders):
    return dict(orders=len(orders), sha256=canonical_hash(orders))


def run(result, selection, science, probability, out, private):
    outside(private)
    private.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    original = load_exact(result / "h1_cases_private.json", H1_SHA)
    protected = load_exact(selection, SELECTION_SHA)
    if (
        canonical_hash(protected["orders"])
        != "012fa04081a57ac2e6d631d07b0979f6d3aa3a0da2709db00398d86100572daf"
    ):
        raise ValueError("Unexpected ordered decision identity")
    web = json.loads(decompress(Evidence(probability, registry=LOCK).read("H1_WEBSITE_REFERENCE.json.gz")))
    panel = locked(science, "matched-panel.json")
    counts = {}
    history = []
    training = {}
    for w in (7, 8):
        counts[w], meta, c = training_controls(web, panel, w)
        history.append(dict(end=w, **meta))
        training[str(w)] = c
    rows = bind_cases(original, counts, web, protected["crosswalk"])
    rankings, protected_slots = selector_diagnosis(rows, protected["orders"])
    private_sha = gzip_rows(
        private / "diagnosis-cases.json.gz",
        dict(training=training, evaluation=rows, under_slots=protected_slots),
    )
    detail = []
    summaries = []
    comparisons = []
    for view in ("original", "later"):
        for cohort in ("all", *NUMERIC):
            subs = rows if cohort == "all" else [c for c in rows if c["k"] == cohort]
            for arm in [*ARMS_ALL, *CONTROLS]:
                summary = dict(view=view, category=cohort, arm=arm, **score(subs, arm, view))
                freq = Counter(c["prior_support"][arm][0] for c in subs) if arm in CONTROLS else None
                if freq is not None:
                    summary["prior_fallbacks"] = dict(freq)
                summaries.append(summary)
                detail.extend(
                    dict(view=view, category=cohort, arm=arm, **r) for r in reliability_rows(subs, arm, view)
                )
                for reference in ("neutral", "prior_w6_7_category"):
                    if arm != reference:
                        comparisons.append(
                            dict(view=view, category=cohort, **paired(subs, arm, reference, view))
                        )
    put(out / "probability-reliability.json", detail)
    rel_sha = sha256((out / "probability-reliability.json").read_bytes()).hexdigest()
    output = dict(
        registration=REG_ID,
        registration_sha256=REG_SHA,
        status="Exposed statistical diagnostic; zero new model fits or issued forecasts.",
        scientific_population=dict(
            season=2026, **populations(rows), saved_website_h1_cases=len(rows), exact_venue_settlements=0
        ),
        source_inputs=dict(
            saved_h1_sha256=H1_SHA, website_reference_sha256=reference_sha(), selection_sha256=SELECTION_SHA
        ),
        target_contracts=[
            dict(
                category=cat,
                state="qualified historical H1 offered half-points",
                eligible=sum(r["k"] == cat for r in rows),
            )
            for cat in NUMERIC
        ]
        + [dict(category=k, state=v, eligible=0) for k, v in EXCLUDED.items()],
        training=history,
        case_sha256=private_sha,
        score_panels=summaries,
        paired_binary_brier=comparisons,
        original_under_diagnosis=rankings,
        reliability_digest=dict(file="probability-reliability.json", rows=len(detail), sha256=rel_sha),
        uncertainty="2,000 game-block bootstrap draws with seed 20261203. A single game gives an unavailable interval. Four development-exposed weeks, no prospective or venue score.",
    )
    put(out / "probability-diagnosis.json", output)
    return output


def reference_sha():
    return json.loads(LOCK.read_bytes())["H1_WEBSITE_REFERENCE.json.gz"]["sha256"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("result", "selection", "science", "probability", "out", "private"):
        parser.add_argument("--" + name, type=Path, required=True)
    ret = run(**vars(parser.parse_args()))
    print(
        json.dumps(
            dict(
                cases=ret["scientific_population"],
                private=ret["case_sha256"],
                reliability=ret["reliability_digest"],
            ),
            sort_keys=True,
        )
    )
