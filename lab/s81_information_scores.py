"""Paired probability, fixed-side ordering and complete policies on frozen S81 predictions."""

from collections import Counter, defaultdict
from fractions import Fraction as F
import math
import numpy as np

from .s79_residual import grade_eligible
from .s79_residual_scores import binary_auc
from .s81_information_inputs import CATEGORIES, instant


def bounds(v):
    lo, hi = np.quantile(v, (0.025, 0.975))
    return [float(lo), float(hi)]


def intervals(blocks, denominator=None):
    if len(blocks) < 2:
        return None
    data = np.asarray([blocks[k] for k in sorted(blocks)], dtype=float)
    rng = np.random.default_rng(8104)
    samples = rng.integers(len(data), size=(10000, len(data)))
    sums = data[samples].sum(axis=1)
    if denominator is None:
        return bounds(sums[:, 0] / sums[:, 1])
    return bounds(sums[:, 0] / denominator)


def probability(rows, mask, cat, population):
    good = [r for r in rows if "base" in r and r["qualifies"]]
    stats = []
    for method in ("neutral", "earlier", "base", "changed"):
        scores = [(float(r.get(method, F(1, 2))), float(r["state"] == "over")) for r in good]
        p = np.array([s[0] for s in scores])
        y = np.array([s[1] for s in scores])
        n = len(good)
        support = sum("base" in r for r in rows)
        c = dict(
            method=method,
            category=cat,
            mask=mask,
            population=population,
            eligible=len(rows),
            law_available=support,
            no_law=len(rows) - support,
            qualified=n,
            athletes=len({r["person"] for r in good}),
            games=len({r["game"] for r in good}),
            weeks=sorted({r["week"] for r in good}),
            known=sum(r["state"] in ("over", "under", "push") for r in rows),
            statistical_dnp=sum(r["state"] == "dnp" for r in rows),
            unknown=sum(r["state"] == "unknown" for r in rows),
            known_unconfirmed_use=sum(
                not r["qualifies"] and r["state"] in ("over", "under") for r in rows
            ),
            brier=None,
            multiclass_sum_brier=None,
            log_loss=None,
            bias=None,
            auc=None,
            reliability=[],
        )
        if n:
            c["brier"] = float(np.mean((p - y) ** 2))
            c["multiclass_sum_brier"] = 2 * c["brier"]
            c["log_loss"] = float(np.mean(-np.log(np.where(y == 1, p, 1 - p))))
            c["bias"] = float((p - y).mean())
            c["auc"] = binary_auc(p, y)
            for decile in range(10):
                keep = np.minimum((p * 10).astype(int), 9) == decile
                if keep.any():
                    c["reliability"].append(
                        dict(
                            lower=decile / 10,
                            upper=(decile + 1) / 10,
                            count=int(keep.sum()),
                            mean_over=float(p[keep].mean()),
                            observed_over=float(y[keep].mean()),
                        )
                    )
        stats.append(c)
    effects = {}
    for metric in ("brier", "log_loss"):
        week, game = defaultdict(lambda: [0.0, 0]), defaultdict(lambda: [0.0, 0])
        for r in good:
            y = int(r["state"] == "over")
            p = float(r["changed"])
            p0 = float(r["base"])
            delta = (
                (p - y) ** 2 - (p0 - y) ** 2
                if metric == "brier"
                else math.log((p0 if y else 1 - p0) / (p if y else 1 - p))
            )
            for block, key in ((week, r["week"]), (game, r["game"])):
                block[key][0] += delta
                block[key][1] += 1
        effects[metric] = dict(
            delta=stats[-1][metric] - stats[-2][metric] if good else None,
            week_interval=intervals(week),
            game_interval=intervals(game),
        )
    points = {}
    for name in ("point", "literal_provider", "full"):
        vals = [float(r[name]) - r["actual"] for r in good if r.get(name) is not None]
        points[name] = dict(
            n=len(vals),
            mae=float(np.mean(np.abs(vals))) if vals else None,
            rmse=float(np.sqrt(np.mean(np.square(vals)))) if vals else None,
            bias=float(np.mean(vals)) if vals else None,
        )
    return stats, dict(
        mask=mask,
        category=cat,
        population=population,
        n=len(good),
        metrics=effects,
        point_sources=points,
        point_law_shared=True,
    )


def direction(mass):
    if mass == F(1, 2):
        return None
    return "over" if mass > F(1, 2) else "under"


def ranked(rows, side, mode, method):
    ordered = []
    abstentions = opposite = 0
    for r in rows:
        if "base" not in r:
            continue
        p = r[method]
        own = direction(p)
        full = r["full"]
        stated = None if full is None or full == r["line"] else "over" if full > r["line"] else "under"
        requested = stated if mode == "fixed-website-side" else own
        if requested is None:
            abstentions += 1
            continue
        if side != "mixed" and requested != side:
            continue
        opposite += own is not None and own != requested
        mass = p if requested == "over" else 1 - p
        ordered.append((-mass, r["case_id"], requested, r))
    seen = set()
    selected = []
    for _, _, s, r in sorted(ordered, key=lambda z: z[:2]):
        if r["person"] in seen:
            continue
        seen.add(r["person"])
        selected.append((r, s))
        if len(selected) == 6:
            break
    return selected, abstentions, opposite, len(ordered)


def verdict(r, side):
    if r["state"] in ("over", "under"):
        return "win" if side == r["state"] else "loss"
    return r["state"]


def selection(rows, mask, cat, population):
    out, orders = [], []
    for mode in ("fixed-website-side", "complete-policy"):
        for side in ("over", "under", "mixed"):
            totals = {m: Counter() for m in ("base", "changed")}
            groups = {m: defaultdict(set) for m in totals}
            weekdelta, gamedelta = {}, defaultdict(lambda: [0, 0])
            shared = switched = 0
            for wk in range(5, 13):
                weekly_wins = {}
                weekly = [r for r in rows if r["week"] == wk]
                selections = {}
                for method, t in totals.items():
                    pairs, abst, against, pool = ranked(weekly, side, mode, method)
                    gr = [verdict(r, s) for r, s in pairs]
                    keys = [(r["case_id"], s) for r, s in pairs]
                    selections[method] = set(keys)
                    weekly_wins[method] = gr.count("win")
                    t.update(gr)
                    t["unfilled"] += 6 - len(gr)
                    t["filled"] += len(gr)
                    t["abstentions"] += abst
                    t["discordant_preference"] += against
                    t["candidate_side_pool"] += pool
                    t["complete_decided_lists"] += len(gr) == 6 and all(v in ("win", "loss") for v in gr)
                    t["all_hit_lists"] += gr.count("win") == 6
                    t["complete_qualified_lists"] += len(gr) == 6 and "unknown" not in gr
                    orders.append(
                        dict(
                            mask=mask,
                            population=population,
                            category=cat,
                            week=wk,
                            mode=mode,
                            method=method,
                            side=side,
                            members=keys,
                        )
                    )
                    for r, s in pairs:
                        g = groups[method]
                        g["athletes"].add(r["person"])
                        g["games"].add(r["game"])
                        g["weeks"].add(wk)
                        gamedelta[r["game"]][0] += (1 if method == "changed" else -1) * int(
                            verdict(r, s) == "win"
                        )
                a, b = selections["base"], selections["changed"]
                shared += len(a & b)
                switched += sum((case, ("under" if d == "over" else "over")) in b for case, d in a)
                weekdelta[wk] = [weekly_wins["changed"] - weekly_wins["base"], 0]
            for method, t in totals.items():
                t.update(
                    {
                        k: 0
                        for k in (
                            "win",
                            "loss",
                            "unknown",
                            "dnp",
                            "push",
                            "filled",
                            "unfilled",
                            "all_hit_lists",
                            "abstentions",
                        )
                    }
                )
                n = t["win"] + t["loss"]
                out.append(
                    dict(
                        mask=mask,
                        population=population,
                        category=cat,
                        mode=mode,
                        side=side,
                        method=method,
                        capacity=6,
                        requested=48,
                        eligible=len(rows),
                        supported=sum("base" in r for r in rows),
                        **dict(t),
                        accuracy=t["win"] / n if n else None,
                        correct_per_slot=t["win"] / 48,
                        confirmed_bounds=[t["win"] / 48, (t["win"] + t["unknown"]) / 48],
                        athletes=len(groups[method]["athletes"]),
                        games=len(groups[method]["games"]),
                        weeks=sorted(groups[method]["weeks"]),
                        paired=dict(
                            shared_same_side=shared,
                            changed_side_same_offer=switched,
                            exclusive_filled=t["filled"] - shared,
                            win_difference=totals["changed"]["win"] - totals["base"]["win"],
                            week_interval=intervals(weekdelta, 48),
                            game_interval=intervals(gamedelta, 48),
                        ),
                    )
                )
    return out, orders


def evaluate(preds, grade_rows):
    grades = {g["case_id"]: g for g in grade_rows}
    if (
        set(grades) != {r["case_id"] for r in preds}
        or len(grades) != len(grade_rows)
        or len(preds) != len(grades)
    ):
        raise ValueError("Grade membership mismatch")
    rows = []
    for original in preds:
        r = original.copy()
        g = grades[r["case_id"]]
        a = g["actual"]
        state = g["statistical_side"]
        expected = (
            ("dnp" if g["source_state"] == "statistical DNP" else "unknown")
            if a is None
            else ("over" if a > r["line"] else "under" if a < r["line"] else "push")
        )
        if state != expected:
            raise ValueError("Exact threshold disagrees with saved outcome")
        r.update(actual=a, state=state, qualifies=grade_eligible(g) and state in ("over", "under"))
        rows.append(r)
    scores, effects, lists, trace, availability, strata = [], [], [], [], [], []
    for cat in CATEGORIES:
        cohort = [r for r in rows if r["category"] == cat]
        for field, fn, scope in [
            (
                "source_board_persisted_before_kickoff",
                lambda r: True,
                "Git evidence for exact source bytes",
            ),
            ("quote_update_clock", lambda r: bool(r["quote_at"]), "Independent original quote times"),
            (
                "provider_update_clock",
                lambda r: False,
                "Original underlying provider row update times unavailable",
            ),
            (
                "volume_reference",
                lambda r: r["ratio"] is not None,
                "Current same-board leading QB attempts and >=2 earlier offensive team-games",
            ),
            (
                "changed_qb_identity",
                lambda r: r["changed_qb"] and r["ratio"] is not None,
                "Earlier versus current projected leader; no starting-lineup inference",
            ),
            ("same_projected_volume", lambda r: r["ratio"] == 1, "Equal to prior median"),
            (
                "different_projected_volume",
                lambda r: r["ratio"] is not None and r["ratio"] != 1,
                "Different from prior median",
            ),
            (
                "clocked_player_status_report",
                lambda r: r["report_clock"] and instant(r["report_clock"]) <= instant(r["issued_at"]),
                "Earlier source report timestamp, not an authenticated workload restriction",
            ),
            ("source_injury_flag", lambda r: bool(r["injury"]), "Frozen same-board focal injury status"),
            (
                "independent_teammate_absence_and_provider_revision",
                lambda r: False,
                "No exact independently timestamped absence plus before/after provider update pair on this protocol",
            ),
            (
                "pregame_expected_routes_or_receiver_alignment",
                lambda r: False,
                "No verified current snap-level route, alignment or route-count input",
            ),
        ]:
            availability.append(
                dict(
                    category=cat,
                    source="original Website preslate board",
                    horizon="preslate",
                    feature_group=field,
                    eligible=len(cohort),
                    supported=sum(bool(fn(r)) for r in cohort),
                    status=scope,
                )
            )
        for name, condition in (
            ("unavailable-law", lambda x: "base" not in x),
            ("missing-volume-fallback", lambda x: "base" in x and x["ratio"] is None),
            (
                "stable-qb-volume",
                lambda x: "base" in x and x["ratio"] is not None and not x["changed_qb"],
            ),
            ("changed-qb-volume", lambda x: "base" in x and x["ratio"] is not None and x["changed_qb"]),
        ):
            values = [r for r in cohort if condition(r)]
            dec = [r for r in values if r["qualifies"] and "base" in r]
            strata.append(
                dict(
                    category=cat,
                    status=name,
                    eligible=len(values),
                    scored=len(dec),
                    different_probability=sum(r["changed"] != r["base"] for r in values if "base" in r),
                    different_side=sum(
                        direction(r["changed"]) != direction(r["base"]) for r in values if "base" in r
                    ),
                    brier={
                        m: float(
                            np.mean([(float(r[m]) - float(r["state"] == "over")) ** 2 for r in dec])
                        )
                        if dec
                        else None
                        for m in ("base", "changed")
                    },
                )
            )
        for mask in ("all-original-statistical", "native-strict-both", "native-broader-statistical"):
            pool = [
                r
                for r in cohort
                if mask == "all-original-statistical"
                or r["strict" if mask == "native-strict-both" else "statistical"]
            ]
            for pop in ("full-fallback", "matched-feature"):
                group = (
                    pool
                    if pop == "full-fallback"
                    else [r for r in pool if r["ratio"] is not None and "base" in r]
                )
                s, e = probability(group, mask, cat, pop)
                lm, tr = selection(group, mask, cat, pop)
                scores += s
                effects.append(e)
                lists += lm
                trace += tr
    return dict(
        availability=availability,
        volume_strata=strata,
        probabilities=scores,
        comparisons=effects,
        selections=lists,
    ), trace
