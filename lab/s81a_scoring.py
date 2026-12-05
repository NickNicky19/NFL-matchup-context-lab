"""Score the owner chart in integer hundredths with an independent statistical and settlement ledger."""

import argparse
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from .reproduce_rates import team_code

RULE = "owner-prizepicks-nfl-fantasy-20261205-v1"
BASE = dict(
    passing_yards="passing_yards",
    passing_touchdowns="passing_tds",
    interceptions_thrown="passing_interceptions",
    rushing_yards="rushing_yards",
    rushing_touchdowns="rushing_tds",
    receiving_yards="receiving_yards",
    receiving_touchdowns="receiving_tds",
    receptions="receptions",
)
OFF = dict(zip(BASE, (4, 400, -100, 10, 600, 10, 600, 100), strict=True))
OFF.update(
    fumbles_lost=-100,
    credited_two_point_conversions=200,
    offensive_fumble_recovery_touchdowns=600,
    kick_punt_field_goal_return_touchdowns=600,
)
KICK = dict(
    made_field_goals_0_39=300,
    made_field_goals_40_49=400,
    made_field_goals_50_plus=500,
    made_pats=100,
    qualified_missed_field_goals=-100,
    qualified_missed_pats=-100,
)
EXTRA = [
    "fumbles_lost_total",
    "sack_fumbles_lost",
    "rushing_fumbles_lost",
    "receiving_fumbles_lost",
    "passing_2pt_conversions",
    "receiving_2pt_conversions",
    "rushing_2pt_conversions",
    "fumble_recovery_tds",
    "def_tds",
    "special_teams_tds",
    "pt_return_tds",
]
KBOX = [
    "fg_made_0_19",
    "fg_made_20_29",
    "fg_made_30_39",
    "fg_made_40_49",
    "fg_made_50_59",
    "fg_made_60_",
    "fg_made",
    "fg_att",
    "fg_missed",
    "fg_blocked",
    "pat_att",
    "pat_made",
    "pat_missed",
    "pat_blocked",
]
CODES = dict(
    passing_yards=(15, 16),
    passing_touchdowns=(16,),
    interceptions_thrown=(19,),
    rushing_yards=(10, 11, 12, 13),
    rushing_touchdowns=(11, 13),
    receiving_yards=(21, 22, 23, 24),
    receiving_touchdowns=(22, 24),
    receptions=(21, 22),
)
TRACK = set().union(
    *CODES.values(), {34, 36, 46, 48, 56, 58, 60, 62, 64, 75, 77, 104, 106, 108}, range(69, 75)
)
IMAGES = [
    ("IMG_5114.jpeg", 196800, "f66922ba111a644ea2bfcab56e548cb47d3f0dab3a2aa9f8eeee9988974a6142"),
    ("IMG_5115.jpeg", 86532, "4598c7740925619afd0611f2a911f0f17cccee80714dbae37d3345dee44d940b"),
]
CHART = "NFL_LAB_PRIZEPICKS_SCORING_CONTRACT_20261205.json"
CHART_HASH = "633a31d8ceb34bc96a2b9535f8012a0cdeda5c69e6a61a43045876b159c51ca5"


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def emit(path, data):
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"An existing edition must be preserved: {path.name}")
    else:
        with path.open("xb") as out:
            out.write(data)
    return digest(data)


def write_ndjson(path, rows):
    return emit(path, gzip.compress(b"".join(map(encode, rows)), compresslevel=9, mtime=0))


def verify_chart(folder):
    for name, length, checksum in IMAGES:
        body = (folder / name).read_bytes()
        if len(body) != length or digest(body) != checksum:
            raise ValueError("Owner chart bytes mismatch")
    body = (folder / CHART).read_bytes()
    chart = json.loads(body)
    if digest(body) != CHART_HASH or RULE != chart["contract_id"]:
        raise ValueError("Owner chart transcription edition mismatch")
    for key, weights in (("offensive_score", OFF), ("kicker_score", KICK)):
        if {r["key"]: Decimal(r["weight"]) * 100 for r in chart[key]["components"]} != weights:
            raise ValueError("Statistical weights disagree with transcribed chart")


def fmt(n):
    return format(Decimal(n).scaleb(-2), "f")


def grade(score, line):
    """Statistical comparison to an actual caller-supplied decimal threshold."""
    if score is None:
        return "unknown"
    if not isinstance(score, str) or not Decimal(score).is_finite():
        raise ValueError("Exact finite decimal score required")
    if not isinstance(line, str) or not Decimal(line).is_finite():
        raise ValueError("Exact finite decimal line required")
    return {1: "greater", 0: "equal", -1: "less"}[int(Decimal(score).compare(Decimal(line)))]


def threshold_mass(distribution, line):
    """Distribution of a coherent total score; preserve mass at the offered line."""
    mass = dict.fromkeys(("greater", "equal", "less"), Fraction(0))
    for score, probability in distribution.items():
        if probability < 0 or not isinstance(probability, Fraction):
            raise ValueError("Exact nonnegative probability required")
        mass[grade(score, line)] += probability
    if sum(mass.values()) != 1:
        raise ValueError("Score law must carry unit mass")
    return mass


def bound(value, upper=None, reason=None):
    return [value, value if upper is None and reason is None else upper, reason]


def reconcile(value, other):
    if other is None or value != other:
        return bound(None, None, "weekly_box_credit_disagreement_or_missing")
    return bound(value)


def sum_box(box, keys):
    return sum(box[k] for k in keys) if all(box[k] is not None for k in keys) else None


def offense(r):
    box = r["box"]
    by_code = defaultdict(list)
    touchdowns = set()
    for play, code, yards in r["credits"]:
        # The scoring athlete can reach the end zone once per play. Passing TD
        # credits belong to a distinct statistical component and are checked separately.
        if code in (11, 13, 22, 24, 34, 36, 46, 48, 56, 58, 60, 62, 64, 108):
            if play in touchdowns:
                raise ValueError("Overlapping end-zone credits for one athlete and play")
            touchdowns.add(play)
        by_code[code].append((play, yards))

    components = {}
    for field, codes in CODES.items():
        values = [yards for code in codes for _, yards in by_code[code]]
        components[field] = reconcile(
            sum(values) if field.endswith("_yards") else len(values), box[BASE[field]]
        )
    exceptional = Counter()
    reasons = defaultdict(list)

    def track(key, play, code, outcome):
        reasons[key].append([play, code, outcome])
        exceptional[key, outcome] += 1

    for play, code, _ in r["credits"]:
        if code not in {34, 36, 46, 48, 56, 58, 60, 62, 64, 75, 77, 104, 106, 108}:
            continue
        context = r["rare_play_context"].get(str(play)) or {}
        scorer = context.get("td_player_id") == r["player"] and context.get("touchdown") == "1"
        # Posteam and td_team are compared in the source alias namespace.
        possession_scores = context.get("posteam") == context.get("td_team")
        ordinary = context.get("special_teams_play") == "0"
        live = (
            bool(context) and context.get("play_deleted") != "1" and context.get("play_type") != "no_play"
        )
        if code in (75, 77, 104):
            key = "credited_two_point_conversions"
            identity_field = {75: "rusher_player_id", 77: "passer_player_id", 104: "receiver_player_id"}[
                code
            ]
            clean = (
                live
                and context.get("two_point_conv_result") == "success"
                and context.get(identity_field) == r["player"]
            )
            outcome = "qualified" if clean and code != 77 else "possible"
        elif code == 106:
            key = "fumbles_lost"
            clean = live and ordinary and team_code(context.get("posteam")) == r["team"]
            if clean:
                outcome = "qualified"
            elif (
                live and ordinary and context.get("play_type") in ("pass", "run") and context.get("posteam")
            ):
                outcome = "excluded_defensive"
            else:
                outcome = "possible"
        elif code in (56, 58, 60, 62):
            key = "offensive_fumble_recovery_touchdowns"
            if live and scorer and ordinary:
                outcome = "qualified" if possession_scores else "excluded_defensive"
            else:
                outcome = "possible"
        else:
            key = "kick_punt_field_goal_return_touchdowns"
            family = {34: "punt", 36: "punt", 46: "kickoff", 48: "kickoff"}.get(code)
            clean = live and scorer and family is not None and context.get("play_type") == family
            outcome = "qualified" if clean else "possible"
        track(key, play, code, outcome)
    counts = dict(
        fumbles_lost=("fumbles_lost_total", (106,)),
        offensive_fumble_recovery_touchdowns=("fumble_recovery_tds", (56, 58, 60, 62)),
    )
    for key in (
        "fumbles_lost",
        "credited_two_point_conversions",
        "offensive_fumble_recovery_touchdowns",
        "kick_punt_field_goal_return_touchdowns",
    ):
        if key in counts:
            column, codes = counts[key]
            ok = sum(len(by_code[c]) for c in codes) == box[column]
        elif key == "credited_two_point_conversions":
            ok = all(
                len(by_code[c]) == box[column]
                for c, column in [
                    (75, "rushing_2pt_conversions"),
                    (77, "passing_2pt_conversions"),
                    (104, "receiving_2pt_conversions"),
                ]
            )
        else:
            ok = sum(len(by_code[c]) for c in (34, 36, 46, 48, 64, 108)) == box["special_teams_tds"]
        qualified, possible = exceptional[key, "qualified"], exceptional[key, "possible"]
        if not ok:
            components[key] = bound(None, None, "weekly_box_credit_disagreement_or_missing")
        elif possible:
            components[key] = bound(qualified, qualified + possible, "rare_credit_mapping")
        else:
            components[key] = bound(qualified)
    return components, dict(reasons)


def kicker(r):
    box, counts, issues = r["box"], Counter(), set()
    for play, code, yards in r["credits"]:
        if code not in range(69, 75):
            continue
        kind = "fg" if code <= 71 else "pat"
        status = {69: "missed", 70: "made", 71: "blocked", 72: "good", 73: "failed", 74: "blocked"}[code]
        play_info = r["rare_play_context"].get(str(play)) or {}
        if play_info.get("field_goal_result" if kind == "fg" else "extra_point_result") != status:
            issues.add((kind, code))
        if code == 70:
            if yards < 0 or str(yards) != str(play_info.get("kick_distance")):
                issues.add(("fg", 70))
            counts["short" if yards < 40 else "mid" if yards < 50 else "long"] += 1
        counts[code] += 1
    components = {}
    for key, label, fields in [
        ("made_field_goals_0_39", "short", ("fg_made_0_19", "fg_made_20_29", "fg_made_30_39")),
        ("made_field_goals_40_49", "mid", ("fg_made_40_49",)),
        ("made_field_goals_50_plus", "long", ("fg_made_50_59", "fg_made_60_")),
    ]:
        components[key] = reconcile(counts[label], sum_box(box, fields))
        if ("fg", 70) in issues or counts[70] != box["fg_made"]:
            components[key] = bound(None, None, "made_fg_reconciliation")
    components["made_pats"] = reconcile(counts[72], box["pat_made"])
    if ("pat", 72) in issues:
        components["made_pats"] = bound(None, None, "made_pat_reconciliation")
    for key, kind, miss, block in [
        ("qualified_missed_field_goals", "fg", 69, 71),
        ("qualified_missed_pats", "pat", 73, 74),
    ]:
        status_codes = (69, 70, 71) if kind == "fg" else (72, 73, 74)
        total = sum(counts[c] for c in status_codes)
        if (
            counts[miss] != box[kind + "_missed"]
            or counts[block] != box[kind + "_blocked"]
            or total != box[kind + "_att"]
            or (kind, miss) in issues
            or (kind, block) in issues
        ):
            components[key] = bound(None, None, "miss_reconciliation")
        elif counts[block]:
            components[key] = bound(
                counts[miss], counts[miss] + counts[block], "blocked_kick_venue_mapping"
            )
        else:
            components[key] = bound(counts[miss])
    return components, {
        "blocked_fg": counts[71],
        "blocked_pat": counts[74],
        "ordinary_missed_fg": counts[69],
        "ordinary_missed_pat": counts[73],
    }


def scoring_summary(weights, components):
    if components.keys() != weights.keys():
        raise ValueError("Incomplete component declaration")
    known, low, high, bounded = 0, 0, 0, True
    missing = []
    for name, (minimum, maximum, why) in components.items():
        if minimum is not None:
            known += minimum * weights[name]
        if minimum is None or maximum is None:
            bounded = False
        else:
            vals = [minimum * weights[name], maximum * weights[name]]
            low += min(vals)
            high += max(vals)
        if why is not None:
            missing.append(name)
    return dict(
        score=None if missing else fmt(known),
        established_contribution=fmt(known),
        score_bounds=[fmt(low), fmt(high)] if bounded else None,
        missing=missing,
    )


def run(owner, data, output):
    verify_chart(owner)
    projection = json.loads((data / "source-projection.json").read_bytes())
    body = (data / "component-inputs.ndjson.gz").read_bytes()
    if digest(body) != projection["input_projection_sha256"]:
        raise ValueError("Projection hash mismatch")
    cases = []
    seen = set()
    for line in gzip.decompress(body).splitlines():
        r = json.loads(line)
        k = r["season"], r["game"], r["team"], r["player"]
        if k in seen:
            raise ValueError("Duplicate scoring input")
        seen.add(k)
        products = []
        if r["position"] in {"QB", "RB", "FB", "WR", "TE"} or any(
            c not in range(69, 75) for _, c, _ in r["credits"]
        ):
            products.append(("offense", OFF, offense))
        if r["position"] == "K" or any(c in range(69, 75) for _, c, _ in r["credits"]):
            products.append(("kicker", KICK, kicker))
        for product, weights, calculator in products:
            comp, detail = calculator(r)
            cases.append(
                {
                    k: r[k]
                    for k in (
                        "season",
                        "week",
                        "game",
                        "team",
                        "opponent",
                        "player",
                        "position",
                        "basis",
                        "snap",
                    )
                }
                | dict(
                    product=product, components=comp, qualified_credit_details=detail, statistical_rule=RULE
                )
                | scoring_summary(weights, comp)
            )
    output.mkdir(parents=True, exist_ok=True)
    statistics = write_ndjson(output / "statistical-edition-1.ndjson.gz", cases)
    # No genuine venue settlement record was supplied for any member of this statistical calculation.
    settlements = write_ndjson(output / "settlement-edition-1.ndjson.gz", [])
    rows = []
    for season in (2025, 2026):
        for product in ("offense", "kicker"):
            subset = [r for r in cases if r["season"] == season and r["product"] == product]
            missing = Counter(n for r in subset for n in r["missing"])
            partial = sum(r["score"] is None for r in subset)
            rows.append(
                dict(
                    season=season,
                    product=product,
                    player_games=len(subset),
                    players=len({r["player"] for r in subset}),
                    games=len({r["game"] for r in subset}),
                    complete=len(subset) - partial,
                    partial=partial,
                    settled=0,
                    rule_id=RULE,
                    non_primary_position=sum(
                        r["position"]
                        not in ({"QB", "RB", "FB", "WR", "TE"} if product == "offense" else {"K"})
                        for r in subset
                    ),
                    recovered_snap_only=sum(
                        r["basis"] == "positive_snaps_no_scoring_credits_no_weekly_box" for r in subset
                    ),
                    no_snap_join=sum(r["snap"] is None for r in subset),
                    known_zero_scores=sum(r["score"] == "0.00" for r in subset),
                    missing_components=dict(missing),
                    partially_bounded=sum(
                        r["score"] is None and r["score_bounds"] is not None for r in subset
                    ),
                )
            )
    report = dict(
        rule=RULE,
        rows=rows,
        inputs=projection,
        statistical_ledger=statistics,
        settlement_ledger=settlements,
        chart_json_sha256=CHART_HASH,
        photo_sha256=[i[2] for i in IMAGES],
        evidence_class="Historical statistical application of the owner's 2026-12-05 chart; original offer, prior rule edition, venue eligibility and action require separate evidence.",
        probability_laws_issued=0,
        settlement_entries=0,
    )
    emit(output / "scoring.json", encode(report))
    return report


def main():
    p = argparse.ArgumentParser()
    for name in ("owner", "data", "output"):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    run(args.owner, args.data, args.output)


if __name__ == "__main__":
    main()
