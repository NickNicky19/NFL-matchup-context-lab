"""Bound the exposed historical comparison where original peer certificates are absent."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from . import tactical_inputs as src
from .reproduce_inputs import Inputs, PANEL_REF
from .support_adjustment import ARMS, MODEL, decision, gate, metrics, side
from .support_adjustment_issue import PARENT_REPORT, checked_json
from .tactical_credits import DEN

ROLE_SHA = "1fdc9042ac9c8a8802595b95cc9f6cca38f1ad896f07ab2dc63a5f516519da8d"


def identity(r):
    return tuple(r[k] for k in ("week", "event", "player_id", "category"))


def bounds(rows):
    known = [r for r in rows if r["actual"] is not None]
    if not known:
        return dict(known=0, lower=None, upper=None, raw_mae=None)
    lo = hi = raw = 0.0
    for r in known:
        y = r["actual"]
        possibilities = [r["candidate"]] if r["candidate"] is not None else [r["none"], r["half"]]
        errors = [abs(p - y) for p in possibilities]
        lo += min(errors)
        hi += max(errors)
        raw += abs(r["none"] - y)
    n = len(known)
    return dict(
        known=n,
        unknown_decisions=sum(r["candidate"] is None for r in known),
        lower=lo / n,
        upper=hi / n,
        raw_mae=raw / n,
        lower_minus_raw_mae=(lo - raw) / n,
        upper_minus_raw_mae=(hi - raw) / n,
    )


def run(root, website, previous, role_cases, original, out, report):
    src.private(out)
    prior = checked_json(root / "reports/audit3/factor-support.json", PARENT_REPORT)
    rows = checked_json(
        previous / "historical-grade-cases.json", prior["receipt"]["historical-grade-cases.json"]
    )
    roles = checked_json(role_cases, ROLE_SHA)
    proxy = {identity(r): r for r in roles}
    if len(proxy) != len(roles):
        raise ValueError("Duplicate role-peer case identity")
    original_inputs = Inputs(original)
    input_schemas = {}
    points = {}
    for week in range(6, 13):
        name = f"W{week:02d}_POINTS.json"
        literal = original_inputs.read(PANEL_REF, name)
        archive = next(
            r for r in src.NATIVE["files"] if r["path"] == f"output/data/archive/2026_w{week:02}.json"
        )
        p = json.loads(src.check((website / archive["path"]).read_bytes(), archive))
        fields = sorted({k for player in p["players"] for prop in player.get("props", []) for k in prop})
        if any(k in fields for k in ("factor_binding_sha256", "mf_n", "factor_trace_sha256")):
            raise ValueError("Additional historical support fields require source qualification")
        if any(len(point) != 11 for point in literal if point[3] == "ok"):
            raise ValueError("Changed historical literal schema; reassess trace availability")
        input_schemas[week] = dict(
            point_sha256=original_inputs.record(PANEL_REF, name)["sha256"],
            literal_columns=11,
            archive_sha256=archive["sha256"],
            archive_prop_fields=fields,
            historical_source_model=prior["historical_model_by_week"][str(week)],
        )
        for p in literal:
            if p[3] != "ok":
                continue
            key = (week, *p[:3])
            if key in points:
                raise ValueError("Ambiguous historical point")
            points[key] = p
    cases = []
    bands = defaultdict(list)
    for case in rows:
        r = dict(case)
        key = identity(r)
        p = points.pop(key)
        if (
            p[5] != r["factor"]
            or p[6:9] != [r["none"], r["half"], r["full"]]
            or p[9:] != [r["book"], r["line"]]
        ):
            raise ValueError("Historical source/control mismatch")
        role = proxy.pop(key)
        if role["actual"] != r["actual"] or role["grade"] != r["grade"]:
            raise ValueError("Role evidence does not use the same grade view")
        n = role.get("distinct_peer_games")
        if n is not None and (
            role.get("last_feature_week") != r["week"] - 1 or not isinstance(n, int) or n < 0
        ):
            raise ValueError("Future or invalid role-peer support")
        proxy_state = "unknown" if n is None else "0–2" if n < 3 else "3–7" if n < 8 else "8+"
        alpha, reason = decision(r["category"], r["factor"], gate(r["factor"], None))
        if alpha not in (0, None):
            raise ValueError("Archived factor alone cannot authorize an adjustment")
        r.update(
            candidate=r["none"] if alpha == 0 else None,
            candidate_alpha=alpha,
            reason=reason,
            original_support="original_trace_unavailable",
            direction=side(r["factor"]),
            earlier_role_proxy=proxy_state,
            earlier_role_games=n,
            last_proxy_week=role.get("last_feature_week"),
        )
        cases.append(r)
        bands[r["category"], r["direction"], proxy_state].append(r)
    if points or proxy or len(cases) != 8664:
        raise ValueError("Incomplete historical panel")
    src.put(out / "historical-cases.json", cases)
    scores = []
    for category in sorted(DEN):
        group = [r for r in cases if r["category"] == category]
        scores.append(
            dict(
                category=category,
                **metrics(group, ARMS),
                complete_baselines=metrics(group, ("none", "half", "full")),
                identification=bounds(group),
                reasons=dict(Counter(r["reason"] for r in group)),
            )
        )
    strata = [
        dict(
            category=cat,
            direction=direct,
            prior_proxy_games=proxy_state,
            **metrics(
                bands[cat, direct, proxy_state], ("none", "half", "full"), level=0.95, week_check=False
            ),
        )
        for cat in sorted(DEN)
        for direct in ("decrease", "neutral", "increase")
        for proxy_state in ("unknown", "0–2", "3–7", "8+")
    ]
    result = dict(
        model=MODEL,
        registered_source_panel=PANEL_REF,
        scope="Development-exposed W6–12. Unfitted. Original historical gate unavailable.",
        original_schemas_by_week=input_schemas,
        section57_reference_sha256=PARENT_REPORT,
        role_proxy_input_sha256=ROLE_SHA,
        historical_cases_sha256=src.digest((out / "historical-cases.json").read_bytes()),
        eligible=len(cases),
        known=sum(r["actual"] is not None for r in cases),
        statistical_dnp=sum(r["grade"] == "dnp" for r in cases),
        unknown=sum(r["actual"] is None and r["grade"] != "dnp" for r in cases),
        known_players=len({r["player_id"] for r in cases if r["actual"] is not None}),
        weeks=sorted({r["week"] for r in cases}),
        available=sum(r["candidate"] is not None for r in cases),
        matched=sum(r["candidate"] is not None and r["actual"] is not None for r in cases),
        reasons=dict(Counter(r["reason"] for r in cases)),
        distinct_games=len({r["event"] for r in cases}),
        players=len({r["player_id"] for r in cases}),
        scores=scores,
        descriptive_support_strata=strata,
        original_support_qualified=0,
        interval_interpretation="Category-level candidate minus raw uses paired NFL-game and week resampling at 99.5%, 2000 draws. Earlier-role proxy strata use pointwise 95% game intervals. Multiple exposed contrasts cannot admit a policy. The proxy has different membership and source clocks.",
        identification="For each graded case with an unknown original gate, compute the minimum and maximum absolute error over its two possible registered predictions (raw or half). Average these limits in native category units. The endpoints use labels and are not scores earned by an executable historic selector.",
        scipy_or_fits_used=False,
    )
    src.put(report, result)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=src.ROOT)
    for key in ("website", "previous", "role-cases", "original", "out", "report"):
        p.add_argument("--" + key, type=Path, required=True)
    result = run(**vars(p.parse_args()))
    print(
        {
            k: result[k]
            for k in (
                "eligible",
                "available",
                "matched",
                "original_support_qualified",
                "historical_cases_sha256",
            )
        }
    )
