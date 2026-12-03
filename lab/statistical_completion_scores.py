"""Independent outcome-witness checks and fixed population comparisons. No forecasting fits."""

from collections import Counter, defaultdict
import hashlib
import json
from random import Random


def verify_case(r):
    """Only positive, category-specific credit certificates can support a numerical label."""
    if r["state"] == "unknown":
        if r["actual"] is not None:
            raise ValueError("Unknown case carries an actual")
        return
    if not all((r.get("gsis"), r.get("team"), r.get("game"), r.get("player_id"))):
        raise ValueError("Missing player/event binding")
    pos_snap = any((r.get(k) or 0) > 0 for k in ("offensive_snaps", "defensive_snaps", "special_teams_snaps"))
    positive = pos_snap or bool(r["official_credited_components"])
    if r["state"] == "dnp":
        if (
            r.get("roster_dnp") is not True
            or r["actual"] is not None
            or positive
            or r["previous_native_positive"]
            or r.get("roster_starter") is True
            or not r.get("source_roster")
            or not r.get("source_final_event")
        ):
            raise ValueError("DNP contradicts an appearance or lacks a final source")
        return
    if r["state"] != "numeric" or r.get("roster_dnp") is True:
        raise ValueError("Unsupported numeric disposition")
    if not (
        positive
        or (r.get("roster_starter") is True and r.get("roster_valid") is True)
        or (r["previous_native_positive"] and r.get("roster_valid") is True and r.get("roster_dnp") is False)
    ):
        raise ValueError("A false DNP flag alone cannot establish participation")
    expected = ["rush_yd", "rec_yd"] if r["category"] == "rush_rec_yd" else [r["category"]]
    claims = r["credit_witness"]
    if [x["field"] for x in claims] != expected:
        raise ValueError("Incorrect statistical components")
    for witness in claims:
        if (
            witness["team_weekly"] is None
            or witness["team_credit"] != witness["team_weekly"]
            or witness["anonymous_credit_present"]
            or witness["individual_credit"] is None
            or (
                witness["individual_weekly"] is not None
                and witness["individual_credit"] != witness["individual_weekly"]
            )
        ):
            raise ValueError("Incomplete, unassigned or conflicting component")
    if sum(x["individual_credit"] for x in claims) != r["actual"]:
        raise ValueError("Component total differs from grade")


def comparisons(grades):
    out = []
    for cat in sorted({r["key"][3] for r in grades}):
        pop = [r for r in grades if r["key"][3] == cat and r["new_actual"] is not None]
        for arm in ("half", "full"):
            by_game = defaultdict(list)
            for r in pop:
                diff = abs(r[arm] - r["new_actual"]) - abs(r["none"] - r["new_actual"])
                by_game[r["key"][1]].append(diff)
            # A deterministic paired game-block bootstrap covers the twenty descriptive
            # arm/category comparisons. Forecast origins and fixed observed rosters are held constant.
            game_contrib = [(round(sum(by_game[g]), 12), len(by_game[g])) for g in sorted(by_game)]
            n = len(pop)
            g = len(game_contrib)
            rng = Random(20261203)
            draws = []
            for _ in range(4000):
                sample = rng.choices(game_contrib, k=g)
                draws.append(sum(s for s, c in sample) / sum(c for s, c in sample))
            draws.sort()
            out.append(
                dict(
                    category=cat,
                    contrasted_arm=arm,
                    baseline="none",
                    matched=n,
                    games=g,
                    weeks=len({r["key"][0] for r in pop}),
                    mae_difference=round(sum(s for s, c in game_contrib) / n, 6),
                    marginal95_low=round(draws[99], 6),
                    marginal95_high=round(draws[-100], 6),
                    bonferroni_20_low=round(draws[4], 6),
                    bonferroni_20_high=round(draws[-5], 6),
                )
            )
    return out


def fixed_lists(previous, grades):
    p = previous / "supplement-selections/selection-private.json"
    raw = p.read_bytes()
    if hashlib.sha256(raw).hexdigest() != "c8caca272945147dae25a3d0959128ae3bbd16e11073f3c65e7ece556a416888":
        raise ValueError("Saved list provenance changed")
    source = json.loads(raw)
    prior = {r["id"]: r for r in source["crosswalk"]}
    panel = {tuple(r["key"]): r for r in grades}
    ordered = defaultdict(list)
    private = []
    for r in source["alpha_legs"]:
        f = r["source"]
        w, pid, e, cat = r["week"], str(f["player_id"]), str(f["game_id"]), f["key"]
        k = (w, e, pid, cat)
        known = panel.get(k)
        old = prior[r["id"]]
        side = r["side"]
        if (
            (old["week"], old["event"], old["player"], old["category"]) != k
            or old["line"] != f["line"]
            or old["book"] != f["line_from"]
            or old["origin"] != r["origin"]
        ):
            raise ValueError("Frozen membership or terms differ")
        if known and (known["line"] != f["line"] or known["book"] != f["line_from"]):
            raise ValueError("Different provider offer terms")
        before = old["reviewed"].lower()
        after = before
        if known and before == "unknown":
            v = known["new_actual"]
            after = (
                "dnp"
                if known["after"] == "dnp"
                else before
                if v is None
                else "over"
                if v > f["line"]
                else "under"
                if v < f["line"]
                else "push"
            )

        def outcome(state):
            return ("win" if state == side else "loss") if state in ("over", "under") else state

        b, a = outcome(before), outcome(after)
        name = (r["model"], side, w)
        ordered[name].append((r["rank"], b, a))
        private.append(
            dict(
                key=k,
                model=r["model"],
                rank=r["rank"],
                side=side,
                before=b,
                after=a,
                scope="Matched original literal provider" if known else "External original case retained",
                original_ordinal_id=r["id"],
                origin=r["origin"],
            )
        )
    if len(ordered) != 24 or len(private) != 288:
        raise ValueError("Incomplete 24 frozen weekly side/arm lists")
    summary = []
    for internal in sorted({(m, d) for m, d, w in ordered}):
        for capacity in (6, 12):
            for period in ("old", "new"):
                bins = Counter()
                tickets = Counter()
                changes = 0
                for w in (9, 10, 11, 12):
                    group = sorted(ordered[*internal, w])
                    if [i for i, b, a in group] != list(range(1, 13)):
                        raise ValueError("Changed ordered capacity")
                    relevant = group[:capacity]
                    vals = [b if period == "old" else a for i, b, a in relevant]
                    bins.update(vals)
                    changes += sum(b != a for i, b, a in relevant)
                    tickets[
                        "all_hit"
                        if all(v == "win" for v in vals)
                        else "any_loss"
                        if "loss" in vals
                        else "no_loss_unresolved"
                    ] += 1
                summary.append(
                    dict(
                        model=internal[0],
                        side=internal[1],
                        capacity=capacity,
                        weeks=4,
                        slots=capacity * 4,
                        edition=period,
                        states=dict(bins),
                        tickets=dict(tickets),
                        changed_slots=changes,
                    )
                )
    return summary, private
