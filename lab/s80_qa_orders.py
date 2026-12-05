"""Independent Section 80 rank reconstruction using retained producer rows and outcome-free laws."""
from collections import Counter, defaultdict
from fractions import Fraction
import json

from .s79_qa import keyed, offer_identity, rational, require, rows

PRIMARY = ("raw-provider", "contracted-residual")
RISK_STATUSES = {"Out", "IR", "PUP", "Suspended", "NA", "Doubtful", "COV", "DNR"}
MINIMUM = {"QB": 10, "RB": 6, "WR": 6, "TE": 6}


def point_side(row, value):
    difference = value - row["line"]
    if abs(difference) > row["lean_margin"] and abs(difference / row["scale"]) >= 0.35:
        return "over" if difference > 0 else "under"
    return None


def native_order(entries, column):
    """Within an athlete, compare the new unrounded magnitude to the previous stored score."""
    athletes = defaultdict(list)
    for row, side in entries:
        athletes[row["athlete"]].append((row, side))
    choices = []
    for options in athletes.values():
        incumbent = None
        for row, side in options:
            value = (row[column] - row["line"]) / row["scale"]
            if incumbent is None or abs(value) > incumbent[0]:
                incumbent = (abs(round(value, 2)), row["case_id"], side)
        choices.append(incumbent)
    return [(oid, side) for _, oid, side in sorted(choices, key=lambda x: -x[0])]


def alternative_order(entries, method, scope, prob):
    if method == "website" or method == "raw-provider" and scope == "complete-policy":
        return native_order(entries, "issued" if method == "website" else "literal")
    levels = defaultdict(list)
    by_id = {}
    for r, side in entries:
        i = r["case_id"]
        by_id[i] = r["athlete"]
        if method == "raw-provider":
            key = (rational(r["literal"]) - rational(r["line"])) / rational(r["scale"])
            key = key if side == "over" else -key
        else:
            key = prob[i] if side == "over" else 1 - prob[i]
        levels[key].append((r, side))
    members = []
    seen = set()
    for key in sorted(levels, reverse=True):
        for i, side in native_order(levels[key], "issued"):
            if by_id[i] not in seen:
                members.append((i, side))
                seen.add(by_id[i])
    return members


def qualified_native(r):
    if r["injury"] in RISK_STATUSES or r["games_played"] < 2 or (r["snap_share"] or 0) < .5:
        return False
    if (r["projected_ppr"] or 0) < MINIMUM[r["position"]] or r["raw"] is None:
        return False
    return r["line"] >= r["min_line"] and (r["line"] <= 0 or .4 <= r["raw"] / r["line"] <= 2.5)


def primitives(s78, s79, require_two_sides):
    original = keyed((r for r in rows(s78 / "input/section77/retained/windows/offer-index.ndjson.gz")
                      if r["edition"] == "original_preslate"), lambda r: r["case_id"])
    require(all(i == offer_identity(o) for i, o in original.items()), "Original offer identity differs")
    raw = sorted(rows(s79 / "selection/native-inputs.ndjson.gz"), key=lambda r: (r["week"], r["player_index"], r["prop_index"]))
    require(len({(r["week"], r["player_index"], r["prop_index"]) for r in raw}) == len(raw), "Duplicate native source position")
    frame, native = defaultdict(list), defaultdict(list)
    for r in raw:
        if not qualified_native(r):
            continue
        native[r["week"]].append(dict(r, athlete=(r["event"], r["player"])))
        o = original.get(r["case_id"])
        if not o or (require_two_sides and o["price_type"] != "Source multiplier") or rational(r["line"]).denominator != 2 or r["issued"] is None:
            continue
        require(o["primary"] and o["slate_clock_qualified"] and r["position"] == o["role"] and
                o["period"] == "player_game" and all(o[k] == r[k] for k in ("week","event","player","category","book","line")),
                "Offer, source, role, event or threshold disagreement")
        frame[r["week"]].append(dict(r, athlete=o["gsis"] or o["player"], game=o["game"]))
    meta = json.loads((s79/"selection/native-meta.json").read_bytes())
    original_lists = 0
    for vintage in meta["weeks"]:
        for side, members in vintage["original_order"].items():
            pool = [(r, side) for r in native[vintage["week"]] if point_side(r, r["issued"]) == side]
            recovered = [x for x, _ in native_order(pool, "issued")[:12]]
            require(recovered == members, "Intact published Top 12 changed")
            original_lists += 1
    probabilities = {}
    for r in rows(s79/"residual/residual-forecasts.ndjson.gz"):
        law = r["laws"].get("s79-local-residual-half-v1")
        if law is None:
            continue
        i = r["case_id"]
        require(i in original and i not in probabilities, "Missing or duplicate original residual case")
        o = original[i]
        require(all(o[k] == r[k] for k in ("game","category","week","source_revision","line")), "Residual join changed")
        require(law[1] > 0 and 0 <= law[0] <= law[1], "Invalid residual probability")
        probabilities[i] = Fraction(*law[:2])
    return frame, probabilities, original_lists


def independently_rank(s78, s79, policy, require_two_sides=True):
    frame, probability, original_lists = primitives(s78, s79, require_two_sides)
    pairs = {}
    for u in rows(policy/"universe.ndjson.gz"):
        if u["comparison"] not in PRIMARY:
            continue
        key = u["week"],u["comparison"]
        require(key not in pairs, "Duplicate weekly joint universe")
        base = frame[u["week"]]
        require([r["case_id"] for r in base] == u["source_ids"], "Differing source opportunity board")
        cases = [r for r in base if (r["literal"] is not None if key[1] == "raw-provider" else r["case_id"] in probability)]
        require([r["case_id"] for r in cases] == u["ids"], "Differing paired joint board")
        pairs[key] = cases
    require(len(pairs) == len(frame) * len(PRIMARY), "Missing primary universe")
    counts = Counter()
    seen = set()
    for d in rows(policy/"orders.ndjson.gz"):
        comp = d["comparison"]
        if comp not in PRIMARY:
            continue
        week, scope, arm, cat, side = [d[k] for k in ("week", "scope", "arm", "category", "side")]
        key = week,scope,comp,arm,cat,side
        require(key not in seen, "Duplicate list key")
        seen.add(key)
        method = comp if arm == "challenger" else "website"
        pool = []
        wrong_direction = neutral = support = abstentions = 0
        for row in pairs[week,comp]:
            if cat not in ("all", row["category"]):
                continue
            support += 1
            target = point_side(row,row["issued"])
            if method == "website":
                pref = target
            elif method == "raw-provider":
                pref = point_side(row,row["literal"])
            else:
                p = probability[row["case_id"]]
                pref = "over" if 2*p > 1 else "under" if 2*p < 1 else None
            abstentions += pref is None
            requested = target if scope == "ranking-only" else pref
            if requested is None or side not in ("mixed",requested):
                continue
            neutral += pref is None
            wrong_direction += pref is not None and pref != requested
            pool.append((row,requested))
        ordered = alternative_order(pool,method,scope,probability)
        expect = dict(joint_supported=support,own_abstained=abstentions,side_pool=len(pool),
                      disagreement=wrong_direction,preference_abstained=neutral,athlete_capacity=len(ordered),
                      members=[list(x) for x in ordered[:20]])
        require(all(d[k] == v for k,v in expect.items()), "Independent order, disagreement or coverage differs")
        counts[scope] += 1
        counts["selected_slots_across_prefixes_20"] += min(20,len(ordered))
        if scope == "ranking-only" and side != "mixed" and cat == "all" and arm == "challenger":
            counts["fixed_pool_opposing_preferences"] += wrong_direction
            counts["fixed_pool_abstaining_preferences"] += neutral
    require(counts["complete-policy"] == counts["ranking-only"] and counts["complete-policy"] > 0, "Unbalanced verification")
    return {"reconstructed_source_top12_lists":original_lists, "paired_universes":len(pairs),
            "weeks":sorted(frame), "source_eligible":sum(map(len,frame.values())), **dict(sorted(counts.items()))}
