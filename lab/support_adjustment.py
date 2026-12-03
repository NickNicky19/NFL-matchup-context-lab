"""Registered support-aware Classic numerical residual. No fit, prices or target-game inputs."""

from collections import defaultdict
from math import ceil, floor, sqrt
from random import Random
from statistics import fmean

from .factor_support import estimate
from .reproduce_evaluation import alpha_point
from .tactical_credits import DEN

MODEL = "support-aware-classic-v1"
REG = f"docs/registrations/{MODEL}.json"
REG_SHA = "f8ef9578edaf589978f4ab2ee48aad6ce6ea0f899d09eccb477563d7da75bc5f"
ORIGIN = "reports/audit4/support-w13-issue.json"
WITNESS = "reports/audit4/support-w13-git-witness.json"
ARMS = ("none", "half", "full", "candidate")


def side(factor):
    if not 0.75 <= factor <= 1.25 or round(factor, 3) != factor:
        raise ValueError("Unexpected published numerical factor")
    return "increase" if factor > 1 else "decrease" if factor < 1 else "neutral"


def gate(factor, peers):
    direction = side(factor)
    if peers is None:
        return dict(state="original_trace_unavailable", usable=None, peer_rows=None, games=None)
    seen, games = set(), set()
    for row in peers:
        key = row["player_id"], row["week"]
        if key in seen:
            raise ValueError("Repeated peer player-game in original factor")
        seen.add(key)
        if row["nflverse_game"]:
            games.add(row["nflverse_game"])
    if estimate(peers)[0] != factor:
        raise ValueError("Original membership disagrees with saved factor")
    result = dict(peer_rows=len(peers), games=len(games), loo_min=None, loo_max=None)
    if not peers:
        return dict(result, state="no_original_peers", usable=False)
    if any(not r["nflverse_game"] for r in peers):
        return dict(result, state="unresolved_peer_event", usable=None)
    if direction == "neutral":
        return dict(result, state="evidence_supported_rounded_neutral", usable=False)
    if len(games) < 3:
        return dict(result, state="fewer_than_three_distinct_games", usable=False)
    leave_one = [estimate([p for p in peers if p["nflverse_game"] != g])[0] for g in sorted(games)]
    passed = all(side(f) == direction for f in leave_one)
    return dict(
        result,
        state="stable_signed_evidence" if passed else "sign_not_stable_after_one_game",
        usable=passed,
        loo_min=min(leave_one),
        loo_max=max(leave_one),
    )


def decision(cat, factor, evidence):
    if cat not in DEN:
        raise ValueError("Unsupported numerical category")
    direction = side(factor)
    if direction == "neutral":
        if evidence["state"] == "no_original_peers":
            return 0, "unsupported_neutral"
        if evidence["state"] == "evidence_supported_rounded_neutral":
            return 0, "evidence_supported_neutral"
        return 0, "neutral_support_unknown"
    if cat not in ("pass_att", "pass_cmp") and direction == "increase":
        return 0, "original_direction_excluded_by_rule"
    if evidence["usable"] is None:
        return None, "abstained_missing_original_support"
    return (0.5, "qualified_half_adjustment") if evidence["usable"] else (0, "observed_support_gate_failed")


def predictions(cat, base, factor, evidence):
    alpha, reason = decision(cat, factor, evidence)
    vals = {k: alpha_point(cat, base, factor, a) for k, a in (("none", 0), ("half", 0.5), ("full", 1))}
    if any(v is None for v in vals.values()):
        raise ValueError("Ineligible numerical forecast base")
    return dict(
        vals,
        candidate=alpha_point(cat, base, factor, alpha) if alpha is not None else None,
        candidate_alpha=alpha,
        reason=reason,
    )


def paired(rows, arm, baseline, unit, level):
    groups = defaultdict(list)
    for row in rows:
        y = row["actual"]
        groups[row[unit]].append(abs(row[arm] - y) - abs(row[baseline] - y))
    if len(groups) < 2:
        return None
    pairs = [(sum(groups[k]), len(groups[k])) for k in sorted(groups)]
    rng = Random(20261203)
    samples = []
    for _ in range(2000):
        chosen = rng.choices(pairs, k=len(pairs))
        samples.append(sum(s for s, n in chosen) / sum(n for s, n in chosen))
    samples.sort()
    tail = (1 - level) / 2
    return [round(samples[floor(tail * 1999)], 6), round(samples[ceil((1 - tail) * 1999)], 6)]


def metrics(cases, arms, level=0.995, week_check=True):
    known = [r for r in cases if r["actual"] is not None and all(r.get(a) is not None for a in arms)]
    available = [r for r in cases if all(r.get(a) is not None for a in arms)]
    out = dict(
        eligible=len(cases),
        available=len(available),
        all_known=sum(r["actual"] is not None for r in cases),
        abstained=len(cases) - len(available),
        matched=len(known),
        players=len({r["player_id"] for r in known}),
        games=len({r["event"] for r in known}),
        weeks=sorted({r["week"] for r in known}),
        statistical_dnp=sum(r["grade"] == "dnp" for r in cases),
        unknown=sum(r["actual"] is None and r["grade"] != "dnp" for r in cases),
        scores={},
    )
    for arm in arms:
        errors = [r[arm] - r["actual"] for r in known]
        deltas = [abs(e) - abs(r["none"] - r["actual"]) for r, e in zip(known, errors, strict=True)]
        arm_result = dict(
            mae=fmean(map(abs, errors)) if errors else None,
            rmse=sqrt(fmean(e * e for e in errors)) if errors else None,
            signed_bias=fmean(errors) if errors else None,
            minus_raw_mae=fmean(deltas) if deltas else None,
        )
        # Compute uncertainty on the registered candidate for primary results, and
        # each saved comparison in the descriptive three-arm support strata.
        if (arm == "candidate" or ("candidate" not in arms and arm != "none")) and len(known) > 1:
            arm_result["game_interval"] = paired(known, arm, "none", "event", level)
            if week_check:
                arm_result["week_interval"] = paired(known, arm, "none", "week", level)
        decisions = defaultdict(int)
        for r in available:
            line = r.get("line")
            if line is None:
                decisions["no_threshold"] += 1
                continue
            point = r[arm]
            if point == line:
                decisions["abstained_on_threshold"] += 1
                continue
            direction = "over" if point > line else "under"
            y = r["actual"]
            state = (
                "dnp"
                if r["grade"] == "dnp"
                else "unknown"
                if y is None
                else "push"
                if y == line
                else "win"
                if (y > line) == (point > line)
                else "loss"
            )
            decisions[direction + "_" + state] += 1
        arm_result["statistical_directions"] = dict(decisions)
        out["scores"][arm] = arm_result
    return out
