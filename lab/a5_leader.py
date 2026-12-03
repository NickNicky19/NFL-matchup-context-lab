"""Generate objective-specific research leaderboards from immutable, independently audited score editions."""

import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path

from . import a5_leader_scores as scores
from . import a5_leader_policies as policies
from .release import validate_pack
from .tactical_inputs import put

ROOT = Path(__file__).resolve().parents[1]
PIN = "634199d63bff19cbb1c42af1994e87ff4d4f6567"
REPO = "https://github.com/NickNicky19/NFL-matchup-context-lab"
FILES = {
    "integrity-summary": "b07f3ea64c0ea04102ff17b8bb12c3fd02b774837d3b520197c638034912fcf0",
    "opportunity-dependence": "06f091715503b79fe31a89468948b39cf51fc617b970f33041b8b868c2ace564",
    "expanded-common-scores": "28ffda2d2b72b6088b605343900e452c819bb00ad41d65b27c5754e60042b524",
    "probability-final-labels": "222877ccd225b309b29d5b7180454c2d97039dd14f83367135cbd3382060e29b",
}
MIXED_SHA = "3d0bea7734f560472498107e20f02fd81b92f101cdede4f4b46a2583527d0ea0"
EXTERNAL_SHA = "adf3c6ae12534c948cacce8a44a669375bc37068bd8c6fc85becb6a3501a8589"
TABLES = {
    "leader_points": (
        "Point forecast error",
        "MAE, RMSE and absolute signed bias are separate objectives measured on matched source cases. Signed bias retains forecast minus actual in the category’s own units.",
    ),
    "leader_distributions": (
        "Distribution and probability scores",
        "Binary Over Brier, natural-log loss, three-class half-count Brier and CRPS have different contracts. A zero-mass miss makes log loss infinite. A missing distribution receives no score.",
    ),
    "leader_ordinary": (
        "Ordinary Over and Under decisions",
        "Compare wins per eligible offer within a shared outer frame. Each procedure can choose its own sides and abstain. Decided hit rate and issued coverage have different denominators.",
    ),
    "leader_selections": (
        "Ranked selection policies",
        "Weekly prefix capacity, source origin, side, grade and mask identify the comparison. Slot yield divides wins by scheduled places. The Website baseline participates in distinct fixed-mask and own-policy comparisons.",
    ),
    "leader_confidence": (
        "High-confidence accuracy and coverage",
        "The 80%, 85% and 90% minimums overlap. Each model selects different cases. Read the observed rate, game-cluster interval, issued coverage and graded size together.",
    ),
    "leader_tickets": (
        "Ordered whole-ticket results",
        "A statistical all-hit result requires wins in every original slot. Each source week contributes one ticket at the displayed capacity. Book action and settlement require their own evidence.",
    ),
    "leader_qualifications": (
        "Offer and settlement qualification",
        "Each row records whether the supplied cohort supports an independently graded venue contract, a comparable event law or an expanded statistical outcome.",
    ),
}
DIMS = (
    "origin",
    "window",
    "view",
    "category",
    "period",
    "position",
    "book",
    "objective",
    "mask",
    "side",
    "capacity",
    "minimum_probability",
)
FIRST = (
    "rank",
    "model",
    "value",
    "value_state",
    "eligible",
    "issued",
    "scored",
    "wins",
    "losses",
    "observed_hit",
    "coverage",
    "signed_bias",
    "games",
    "weeks",
    "objective",
    "category",
    "origin",
    "window",
    "view",
    "mask",
    "side",
    "capacity",
    "book",
)
LABELS = {
    "rank": "Rank within panel",
    "value": "Objective value",
    "scored": "Scored cases",
    "issued": "Issued or selected",
    "eligible": "Eligible frame",
    "observed_hit": "Hit rate on decided",
    "value_state": "Score state",
    "coverage": "Issued coverage or filled capacity",
    "signed_bias": "Signed bias",
    "mask": "Eligibility and comparison",
    "source_record": "Source row pointer",
    "window": "Evaluation window",
    "view": "Grade edition",
    "panel_id": "Comparison ID",
    "ci_low": "Interval lower",
    "ci_high": "Interval upper",
    "paired_delta": "Paired change",
    "side_eligible": "Eligible for policy or side",
}


def loaded(path, expected):
    body = path.read_bytes()
    if hashlib.sha256(body).hexdigest() != expected:
        raise ValueError("Changed leaderboard source: " + path.name)
    return json.loads(body)


def assign_ranks(rows):
    groups = defaultdict(list)
    for r in rows:
        key = [r.get(d) for d in DIMS]
        panel = hashlib.sha256(
            json.dumps(key, ensure_ascii=False, separators=(",", ":")).encode()
        ).hexdigest()[:20]
        r["panel_id"] = panel
        groups[panel].append(r)
    for members in groups.values():
        if len({r["model"] for r in members}) != len(members):
            raise ValueError(
                "Duplicate method in scientific comparison: "
                + str({d: members[0].get(d) for d in DIMS})
            )
        direction = members[0]["direction"]
        if any(r["direction"] != direction for r in members):
            raise ValueError("Mixed objectives in one leaderboard")
        for r in members:
            r["rank"] = None
        if direction not in ("lower", "higher"):
            continue
        graded = [
            r
            for r in members
            if r["value"] is not None or r.get("value_state") == "Positive infinity"
        ]
        if len(graded) < 2:
            continue

        def value(r):
            return (
                math.inf if r.get("value_state") == "Positive infinity" else r["value"]
            )

        ordered = sorted(graded, key=value, reverse=direction == "higher")
        previous = None
        for i, r in enumerate(ordered, 1):
            if previous is None or not math.isclose(
                value(r), previous, rel_tol=1e-12, abs_tol=1e-12
            ):
                rank = i
                previous = value(r)
            r["rank"] = rank
    return len(groups)


def add_uncertainty(data, by_type):
    point = {
        (r["category"], r["contrasted_arm"]): r
        for r in data["integrity-summary"]["paired_game_uncertainty"]
    }
    probability = {
        (r["view"], r["category"], r["candidate"], r["reference"]): r
        for r in data["probability-final-labels"]["matched_paired_differences"]
    }
    for r in by_type["leader_points"] + by_type["leader_distributions"]:
        if (
            r["source"] == "integrity-summary"
            and r["view"] == "revised"
            and r["objective"] == "MAE"
            and (r["category"], r["model"]) in point
        ):
            p = point[r["category"], r["model"]]
            r.update(
                reference="none",
                paired_delta=p["mae_difference"],
                ci_low=p["bonferroni_20_low"],
                ci_high=p["bonferroni_20_high"],
                interval="Game blocks, 20-contrast Bonferroni",
            )
        if r["source"] == "expanded-common-scores":
            p = data["expanded-common-scores"]["comparisons"][
                int(r["source_record"].split("/")[2])
            ]
            if (
                r["model"] == p["challenger"]
                and r["objective"]
                == {"mae": "MAE", "brier": "Three-class Brier (sum)"}[p["metric"]]
            ):
                r.update(
                    reference=p["baseline"],
                    paired_delta=p["delta"],
                    ci_low=p["ci_low"],
                    ci_high=p["ci_high"],
                    interval="99.375% game-cluster interval, eight primary contrasts per season",
                )
        if r["source"] == "probability-final-labels" and r["model"] != "neutral":
            p = probability.get(
                (
                    "later" if r["view"] == "earlier_corrected" else r["view"],
                    r["category"],
                    r["model"],
                    "neutral",
                )
            )
            if p and p["cases"] == r["scored"]:
                brier = r["objective"] == "Binary Over Brier"
                ci = p["brier_game_ci95" if brier else "log_game_ci95"] or [None, None]
                r.update(
                    reference="neutral",
                    paired_delta=p[
                        "binary_brier_difference"
                        if brier
                        else "natural_log_loss_difference"
                    ],
                    ci_low=ci[0],
                    ci_high=ci[1],
                    interval="95% paired game-cluster interval",
                )


def make_pack(by_type, out, refs):
    tables = []
    stats = {}
    for name, (title, definition) in TABLES.items():
        rows = by_type[name]
        for r in rows:
            ref = refs[r["source"]]
            r.update(source_url=ref["url"], source_sha256=ref["sha256"])
            if "value_state" not in r:
                r["value_state"] = "Finite" if r["value"] is not None else "Unavailable"
        n = assign_ranks(rows)
        stats[name] = {
            "rows": len(rows),
            "panels": n,
            "ranked_rows": sum(r["rank"] is not None for r in rows),
        }
        rows.sort(
            key=lambda r: (
                r["season"],
                r["origin"],
                r["category"],
                r["view"],
                r["panel_id"],
                r["rank"] or 0,
                r["model"],
            )
        )
        parts = []
        for year in sorted({r["season"] for r in rows}):
            eligible = [r for r in rows if r["season"] == year]
            for start in range(0, len(eligible), 250):
                chunk = eligible[start : start + 250]
                rel = f"{name}/{year}-{start // 250 + 1:02}.json"
                p = out / rel
                put(p, chunk)
                parts.append(
                    {
                        "path": rel,
                        "rows": len(chunk),
                        "season": year,
                        "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                    }
                )
        keys = {k for r in rows for k in r}
        order = [k for k in FIRST if k in keys] + sorted(keys - set(FIRST))
        tables.append(
            dict(
                id=name,
                title=title,
                description=definition,
                denominator=definition,
                columns=[
                    dict(key=k, label=LABELS.get(k, k.replace("_", " ").capitalize()))
                    for k in order
                ],
                partitions=parts,
                rows=len(rows),
                status="Research qualification"
                if name == "leader_qualifications"
                else "Development-exposed retrospective",
                source_url=REPO + "/blob/main/reports/audit5/leaderboard.md",
            )
        )
    put(
        out / "index.json",
        dict(
            schema_version=1,
            revision="05eedd1d2a7caff70432c23b06cee87017cb3762",
            as_of="2026-12-03T23:32:37Z",
            source_edition="Audit 4, with separately attributed source and Audit 5 panels",
            datasets=tables,
        ),
    )
    validate_pack(out / "index.json")
    return stats


def build(checkout=ROOT, out=None, report=None):
    checkout = Path(checkout)
    out = out or checkout / "site/data/audit5_leader"
    report = report or checkout / "reports/audit5"
    root = checkout / "reports/audit4"
    a5 = checkout / "reports/audit5"
    data = {name: loaded(root / (name + ".json"), sha) for name, sha in FILES.items()}
    refs = {
        name: {"url": f"{REPO}/blob/{PIN}/reports/audit4/{name}.json", "sha256": sha}
        for name, sha in FILES.items()
    }
    mixed = loaded(a5 / "leaderboard-mixed-sources.json", MIXED_SHA)
    external = loaded(a5 / "leaderboard-external-sources.json", EXTERNAL_SHA)
    if mixed["sources_sha256"] != EXTERNAL_SHA:
        raise ValueError("External projection points to a different source lock")
    for key, entry in external.items():
        refs[key] = {
            "url": entry["url"]
            .replace("raw.githubusercontent.com", "github.com")
            .replace(
                "/" + entry["url"].split("/")[5] + "/",
                "/blob/" + entry["url"].split("/")[5] + "/",
                1,
            ),
            "sha256": entry["sha256"],
        }
    grade = data["probability-final-labels"]
    collected = defaultdict(list)
    producers = (
        scores.provider(data["integrity-summary"]),
        scores.opportunity(data["opportunity-dependence"]),
        scores.expanded(data["expanded-common-scores"]),
        scores.probabilities(grade),
        policies.confidence(grade),
        policies.selectors(grade),
        policies.chosen_accuracy(grade),
        policies.qualifications(grade),
    )
    for producer in producers:
        for group, row in producer:
            collected[group].append(row)
    collected["leader_selections"].extend(mixed["rows"])
    add_uncertainty(data, collected)
    from .a5_leader_new import extend

    extend(a5, collected, refs)
    stats = make_pack(collected, out, refs)
    summary = {
        "schema": "scientific-leaderboard-v1",
        "base_revision": PIN,
        "inputs": refs,
        "objective_dimensions": list(DIMS),
        "rank_contract": "Competition ranks within one objective, category, original source and forecast horizon, grading edition, mask, capacity and side. Suppress rank for a single method and for varying-confidence coverage. Treat values equal within 1e-12 absolute or relative tolerance as tied.",
        "unique_membership_policy": "Every identity is (panel_id, model). Weekly rows do not reenter pooled totals. Source aliases and the same baseline in overlapping matched panels do not add independent evidence.",
        "tables": stats,
        "external_c_weekly_orders": mixed["c_weekly_lists"],
        "external_c_verified_ordered_uses": mixed["c_ordered_slots"],
        "external_b_membership_file_sha256": mixed["b_order_commitment"],
        "public_pack_sha256": hashlib.sha256(
            (out / "index.json").read_bytes()
        ).hexdigest(),
    }
    put(report / "leaderboard.json", summary)
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--report", type=Path)
    a = p.parse_args()
    print(json.dumps(build(a.root, a.out, a.report)["tables"], sort_keys=True))
