"""Observed statistics in eligible abstentions, independent of forecast availability."""

import json

from . import play_grade_integrity as integrity
from .period_stats import RATING_EXACT_V2, rating_exact_v2
from .statistical_grades import event_status
from .evaluate import instant


def available_targets(packet, allocation):
    from .weekly_issuance_results import categories
    from .opportunity_allocation import CATEGORIES

    by = {(r["event"], r["team"], r["player_id"]): r for r in packet["player_forecasts"]}
    if len(by) != len(packet["player_forecasts"]):
        raise ValueError("Duplicate eligible player")
    sides = {(r["event"], r["team"]): r for r in packet["team_forecasts"] if r["category"] == "plays"}
    out = {}

    def add(r, cat, model):
        game = sides[r["event"], r["team"]]
        row = dict(
            event=r["event"],
            team=r["team"],
            player_id=r["player_id"],
            position=r["position"],
            category=cat,
            model=model,
        )
        if r.get("gsis"):
            key = integrity.identity(row)
            if key in out:
                raise ValueError("Duplicate forecast-independent target")
            out[key] = (row, game, r["gsis"])

    for p in by.values():
        for k in categories(p["position"]):
            if p["forecasts"].get(k) is None:
                add(p, k, packet["version"])
    for p in allocation.get("abstentions", []):
        member = by.get((p["event"], p["team"], p["player_id"]))
        if member is None or member["position"] != p["position"]:
            raise ValueError("Unknown original allocation abstention")
        for k in CATEGORIES:
            add(member, k, allocation["version"])
    return out


def value(player, cat, model):
    per = player["periods"]
    if model == "coherent-opportunity-allocation-v1":
        return per.get("FULL", {}).get(cat)
    if "." in cat:
        stat, quarter = cat.split(".")
        return per.get(quarter, {}).get(stat)
    if cat == "expected_passer_rating":
        full = per.get("FULL", {})
        return rating_exact_v2(
            *(full.get(k) for k in ("pass_cmp", "pass_att", "pass_yd", "pass_td", "pass_int"))
        )
    if cat == "first_five_mean_given_five":
        return player.get("first_five_qualified")
    if cat == "p_five_given_appearance":
        n = player.get("first_five_count")
        return None if n is None else int(n == 5)
    if cat == "longest_given_qualifying_play":
        return player.get(
            {
                "QB": "longest_completion",
                "RB": "longest_rush",
                "WR": "longest_reception",
                "TE": "longest_reception",
            }[player["position"]]
        )
    n = player.get("halves_100")
    if n is None:
        return None
    if cat == "halves_100_joint":
        return n
    if cat == "both_ge100":
        return int(n == 2)
    if cat in ("h1_ge100", "h2_ge100"):
        yards = per.get(cat[:2].upper(), {}).get("pass_yd")
        return None if yards is None else int(yards >= 100)
    raise ValueError("Unknown prospective abstention statistic")


def observe(expected, final_games, players):
    index = {(r["event"], r["team"], r["gsis_id"]): r for r in players}
    if len(index) != len(players):
        raise ValueError("Ambiguous qualified player actual")
    out = []
    for identity, (member, game, gsis) in sorted(expected.items()):
        if game["nflverse_game"] not in final_games:
            continue
        player = index.get((game["nflverse_game"], member["team"], gsis))
        if not player or player["position"] != member["position"]:
            continue
        y = value(player, member["category"], member["model"])
        if y is not None:
            r = dict(member, actual=y)
            if member["category"] == "expected_passer_rating":
                r["outcome_rule"] = RATING_EXACT_V2
            out.append(r)
    return out


def validate(rows, expected, source, batches, season, week):
    seen = set()
    clock = min((source["assets"][k]["updated_at"] for k in integrity.CREDIT_CLOCKS), key=instant)
    prefix = batches[: len(source["outcome_receipts"])]
    for row in rows:
        key = integrity.identity(row)
        if key in seen or key not in expected or not integrity.number(row.get("actual")):
            raise ValueError("Unknown or duplicated forecast-independent outcome")
        seen.add(key)
        member, game, _ = expected[key]
        extra = {"actual"}
        if member["category"] == "expected_passer_rating":
            extra.add("outcome_rule")
            if row.get("outcome_rule") != RATING_EXACT_V2:
                raise ValueError("Unexpected passer rating target")
        if set(row) != set(member) | extra or any(row.get(k) != v for k, v in member.items()):
            raise ValueError("Unqualified player or fields in forecast-independent outcome")
        if member["category"] in {"h1_ge100", "h2_ge100", "both_ge100", "p_five_given_appearance"} and row[
            "actual"
        ] not in (0, 1):
            raise ValueError("Invalid binary observed class")
        if member["category"] == "halves_100_joint" and row["actual"] not in (0, 1, 2):
            raise ValueError("Invalid observed regulation half class")
        if member["model"] == "coherent-opportunity-allocation-v1" and (
            row["actual"] < 0 or row["actual"] != int(row["actual"])
        ):
            raise ValueError("Invalid observed opportunity count")
        case = dict(
            espn=member["event"],
            game=game["nflverse_game"],
            team=game["team"],
            opponent=game["opponent"],
            kickoff=game["kickoff"],
        )
        if event_status(case, prefix, clock, season=season, week=week) != "Qualified final":
            raise ValueError("An abstention's observed outcome has no authenticated final")


def read_active(directory, final_sides):
    """Read records already validated by play_grade; incomplete revisions retain last known observations."""
    receipts = {}
    for file in directory.glob("*.json"):
        raw = file.read_bytes()
        if integrity.digest(raw) != file.stem:
            raise ValueError("Invalid observed-label receipt address")
        receipts[file.stem] = json.loads(raw)
    if not receipts:
        return {}
    tails = set(receipts) - {r["previous"] for r in receipts.values()}
    if len(tails) != 1:
        raise ValueError("Conflicting observed-label histories")
    tip = tails.pop()
    chain = []
    while tip is not None:
        if tip not in receipts:
            raise ValueError("Missing observed-label predecessor")
        row = receipts.pop(tip)
        chain.append(row)
        tip = row["previous"]
    if receipts:
        raise ValueError("Unlinked observed-label history")
    final_events = {event for event, _ in final_sides}
    out = {}
    for rec in reversed(chain):
        for r in rec.get("abstention_outcomes", []):
            if r["event"] in final_events:
                out[integrity.identity(r)] = (r["actual"], rec["revision"])
    return out
