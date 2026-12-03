"""Reopen Website reference and pregrade C selectors before joining their outcomes."""
from collections import Counter, defaultdict
from statistics import mean

from .evaluate import c_action_law
from .probability_audit_scores import STRENGTHS, direction, ratio


def offer_identity(week, origin, game, player, category, book, line, period):
    return week, origin, str(game), str(player), category, book, str(line), period


def prepare_cases(predictions, web):
    panel, board_candidates = {}, defaultdict(list)
    policies = {}
    for w in web:
        if w["week"] < 9:
            continue
        policies[w["week"]] = w["policy"]
        for offer in w["offers"]:
            key = offer_identity(w["week"], w["origin"], offer["game"], offer["player"], offer["category"],
                                 offer["book"], offer["line"], offer["period"])
            if key in panel:
                raise ValueError("Duplicate Website source identity")
            panel[key] = offer
    if len(panel) != len(predictions):
        raise ValueError("Different declared H1 source frames")
    used = set()
    for i, r in enumerate(predictions):
        if r["id"] != i:
            raise ValueError("Ordinal changed in frozen case file")
        key = offer_identity(r["week"], r["origin"], r["g"], r["p"], r["k"], r["book"], r["line"], r["period"])
        if key not in panel or key in used:
            raise ValueError("No unique exact Website offer and origin match")
        used.add(key)
        webrow = panel[key]
        if (r["line"] % 1 != .5 or r["pos"] != webrow["position"] or r["team"] != webrow["team"]
                or r["opp"] != webrow["opponent"] or r["classification"] != webrow["classification"]):
            raise ValueError("H1 source target metadata differs")
        entry = policies[r["week"]]["categories"][r["k"]]
        gap = r["points"]["1"] - r["line"]
        score = gap / entry["scale"]
        r["scaled_gap"] = score
        for strength in STRENGTHS:
            gate = webrow["reference_by_strength"][strength]
            if r["selector"]["arms"][strength] != gate["static_and_point_ratio_eligible"]:
                raise ValueError("Strength-specific eligibility differs from Website")
        if r["selector"]["webside"]:
            side = r["selector"]["webside"]
            if webrow["reference_by_strength"]["1"]["gap_side"] != side:
                raise ValueError("Scaled-gap side disagrees with Website")
            tie = (r["g"], r["p"], r["k"])
            board_candidates[r["week"], "website", side].append((-abs(score), tie, i))
        for s in STRENGTHS:
            probs = c_action_law(r["probs"].get(s + "_cal"))
            if probs is None:
                continue
            side = direction(probs.over)
            if r["selector"]["arms"][s] and side != "abstain":
                board_candidates[r["week"], s, side].append((-max(probs.over, 1-probs.over), i, i))
            webside = r["selector"]["webside"]
            if webside:
                value = probs.over if webside == "over" else 1-probs.over
                board_candidates[r["week"], s + "_rank_only", webside].append((-value, i, i))
    return board_candidates


def verify_frozen_lists(rows, selections, web, candidates):
    official = {(w["week"], side): identities for w in web if w["week"] >= 9 for side, identities in w["ordered"].items()}
    seen = set()
    for sel in selections:
        key = sel["week"], sel["method"], sel["side"]
        if key in seen:
            raise ValueError("Duplicate frozen list")
        seen.add(key)
        ids, selected_players = [], set()
        for _, _, i in sorted(candidates[key]):
            player = rows[i]["p"]
            if player not in selected_players:
                ids.append(i)
                selected_players.add(player)
            if len(ids) == 12:
                break
        if ids != sel["ids"]:
            raise ValueError("Outcome-free selector disagrees with the frozen membership")
        if sel["method"] == "website":
            picked = [(rows[i]["g"], rows[i]["p"], rows[i]["k"], rows[i]["book"], rows[i]["line"]) for i in ids]
            literal = [(r["game_id"], r["player_id"], r["key"], r["line_from"], r["line"]) for r in official[key[0], key[2]]]
            if picked != literal:
                raise ValueError("Independent ordered Website selection differs")


def bind_outcomes(rows, outcomes):
    if len(rows) != len(outcomes):
        raise ValueError("Target-to-outcome population changed")
    for r, o in zip(rows, outcomes):
        if r["id"] != o["id"]:
            raise ValueError("Outcome ordinal mismatch")
        actual, line = o["actual"], r["line"]
        if o["participation"] == "dnp":
            disposition = "DNP"
        elif o["participation"] == "played" and actual is not None:
            disposition = "PUSH" if actual == line else "OVER" if actual > line else "UNDER"
        else:
            disposition = "UNKNOWN"
        y = int(disposition == "OVER") if disposition in ("OVER", "UNDER") else None
        state = {"OVER": "known", "UNDER": "known", "PUSH": "push", "UNKNOWN": "unknown", "DNP": "void"}[disposition]
        if state != o["state"] or y != o["over_result"]:
            raise ValueError("Saved statistical outcome conflicts with native participation or actual")
        r.update(verdict=disposition, participation=o["participation"], y=y, actual=actual)


def tallies(rows, side):
    c = Counter(r["verdict"] for r in rows)
    wins = c[side.upper()]
    n = c["OVER"] + c["UNDER"]
    return {"selected": len(rows), "decided": n, "wins": wins, "losses": n - wins,
            "unknown": c["UNKNOWN"], "dnp": c["DNP"], "push": c["PUSH"], "hit_rate": ratio(wins, n),
            "games": len({r["g"] for r in rows}), "weeks": len({r["week"] for r in rows})}


def direction_on_mask(rows, model):
    count = Counter()
    for r in rows:
        if model == "website":
            side = r["selector"]["margin_side"]
        elif model.endswith("_rank_only"):
            side = r["selector"]["webside"] or "abstain"
        else:
            probs = c_action_law(r["probs"].get(model + "_cal"))
            side = direction(probs.over) if probs else "unavailable"
        if side in ("abstain", "unavailable"):
            count[side] += 1
        elif r["y"] is not None:
            count["win" if r["verdict"] == side.upper() else "loss"] += 1
    return count


def selection_tables(rows, selections, source_grades, lookup_members, candidates):
    selected = {(r["week"], r["method"], r["side"]): r["ids"] for r in selections}
    groups, masks, membership, tickets = defaultdict(list), defaultdict(list), [], []
    refgr = {(r["week"], r["method"], r["side"]): r for r in source_grades}
    if len(lookup_members) != sum(len(r["ids"]) for r in selections):
        raise ValueError("Unreconciled membership CSV size")
    for (week, model, side), ids in selected.items():
        original = selected[week, "website", side]
        saved = refgr[week, model, side]
        if saved["ids"] != ids:
            raise ValueError("Graded list differs from frozen selection")
        for index, ordinal in enumerate(ids, 1):
            r = rows[ordinal]
            record = lookup_members[(week, model, side, index)]
            grade = {"OVER": "hit" if side == "over" else "miss", "UNDER": "hit" if side == "under" else "miss",
                     "DNP": "void", "PUSH": "push", "UNKNOWN": "unknown"}[r["verdict"]]
            if (int(record["case_ordinal"]) != ordinal or record["grade"] != grade
                    or (record["game_id"], record["player_id"], record["category"], record["book"], float(record["line"]))
                    != (r["g"], r["p"], r["k"], r["book"], r["line"])):
                raise ValueError("Membership, offer or grade differs from the pinned record")
            membership.append({"season": 2026, "week": week, "model": model, "side": side, "rank": index,
                               "player": record["player"], "player_id": r["p"], "event": r["g"], "team": r["team"],
                               "category": r["k"], "ordinal": ordinal, "grade": "DNP" if grade == "void" else grade,
                               "scope": "Statistical replay"})
        for k in (1, 3, 6, 12):
            ids_at = ids[:k]
            web_at = original[:k]
            for period in (str(week), "all"):
                groups[period, model, side, k].append((week, ids_at, web_at))
            if k == 12:
                for cat, mask in (("Shared", set(ids_at) & set(web_at)),
                                  ("Challenger only", set(ids_at) - set(web_at)), ("Website only", set(web_at)-set(ids_at))):
                    for i in sorted(mask):
                        masks[model, side, cat, "All"].append(rows[i])
                        masks[model, side, cat, rows[i]["k"]].append(rows[i])
            if k == 6:
                t = tallies([rows[i] for i in ids_at], side)
                status = ("Insufficient capacity" if len(ids_at) < 6 else "Failed" if t["losses"]
                          else "All hit" if t["wins"] == 6 else "Indeterminate")
                if side == "under":
                    compare = {"All hit": "ALL_HIT", "Failed": "FAIL", "Indeterminate": "INDETERMINATE",
                               "Insufficient capacity": "NO_TICKET"}[status]
                    if compare != saved["first_six"]:
                        raise ValueError("First-six Under settlement differs from frozen grade")
                tickets.append({"season": 2026, "week": week, "model": model, "side": side, "status": status, **t,
                                "joint_probability": None, "venue_settlement": "Unverified"})
    capacities = []
    for (period, model, side, k), items in sorted(groups.items()):
        own = [rows[i] for _, ids, _ in items for i in ids]
        base = [rows[i] for _, _, ids in items for i in ids]
        t, w = tallies(own, side), tallies(base, side)
        od = direction_on_mask(own, "website")
        cd = direction_on_mask(base, model)
        capacities.append({
            "season": 2026, "week": period, "model": model, "side": side, "k": k,
            "capacity": k*len(items), "pool": sum(len(candidates[wk, model, side]) for wk, _, _ in items),
            **t, "shared": sum(len(set(ids) & set(ws)) for _, ids, ws in items),
            "web_wins_equal_capacity": w["wins"], "web_decided_equal_capacity": w["decided"],
            "web_direction_wins_on_own": od["win"], "web_direction_losses_on_own": od["loss"],
            "web_abstentions_on_own": od["abstain"], "challenger_direction_wins_on_web": cd["win"],
            "challenger_direction_losses_on_web": cd["loss"], "challenger_abstentions_on_web": cd["abstain"],
        })
    effects = []
    for (model, side, group, cat), cases in sorted(masks.items()):
        t = tallies(cases, side)
        numerical = [abs(r["points"]["1"] - r["actual"]) for r in cases if r["y"] is not None]
        p = [getattr(c_action_law(r["probs"]["1_cal"]), side) for r in cases if r["probs"].get("1_cal") is not None]
        effects.append({"model": model, "side": side, "mask": group, "category": cat, **t,
                        "full_point_mae": mean(numerical) if numerical and cat != "All" else None,
                        "mean_absolute_scaled_gap": mean(abs(r["scaled_gap"]) for r in cases),
                        "mean_full_probability_of_side": mean(p) if p else None})
    return capacities, effects, membership, tickets


def fixed_mask_ablation(rows):
    """Post-score descriptive ablation. Freeze original eligible side, capacity and one player per list."""
    groups = defaultdict(list)
    for r in rows:
        side = r["selector"]["webside"]
        if not side:
            continue
        i, key = r["id"], (r["week"], side)
        groups[*key, "Website scaled gap"].append((-abs(r["scaled_gap"]), (r["g"], r["p"], r["k"]), i))
        for label, arm in (("Full raw probability", "1_raw"), ("Full smoothed probability", "1_smooth"),
                           ("Full calibration with fallback", "1_cal")):
            if p := c_action_law(r["probs"].get(arm)):
                value = p.over if side == "over" else 1 - p.over
                groups[*key, label].append((-value, i, i))
    collected = defaultdict(list)
    for (week, side, method), candidates in sorted(groups.items()):
        unique, picked = set(), []
        for _, _, i in sorted(candidates):
            r = rows[i]
            if r["p"] not in unique:
                unique.add(r["p"])
                picked.append(r)
            if len(picked) == 12:
                break
        for period in (str(week), "all"):
            for k in (1, 3, 6, 12):
                collected[period, side, method, k].extend(picked[:k])
    out = []
    for (week, side, method, k), selected in sorted(collected.items()):
        rush = [r for r in selected if r["k"] == "rush_yd"]
        rt = tallies(rush, side)
        out.append({"week": week, "season": 2026, "model": method, "side": side, "k": k,
                    **tallies(selected, side), "rush_yd_selected": len(rush), "rush_yd_wins": rt["wins"],
                    "rush_yd_losses": rt["losses"], "status": "Exposed diagnostic"})
    return out
