"""Reopen the original Lab selection freeze; score official statistical evidence separately."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

from .selection_freeze import identity
from .selection_policy import PICK_LIMITS, digest
from .s85_webprops import Bundle, Outcomes, require


def validated(packet, seal):
    require(digest(packet) == seal["private_packet_sha256"], "Changed frozen packet")
    require(identity(packet) == seal["memberships"], "Changed ordered membership")
    require(packet["board_revision"] == seal["source_revision"], "Different forecast origin")
    return packet


def load_packet(archive, seal):
    with ZipFile(archive) as original:
        packet = json.loads(original.read("private/memberships.json"))
        board_bytes = original.read("private/board.json")
    require(hashlib.sha256(board_bytes).hexdigest() == seal["board_sha256"], "Changed original board")
    return validated(packet, seal), json.loads(board_bytes)


def capture(archive, seal, evidence):
    packet, board = load_packet(archive, seal)
    sources = evidence / "sources"
    bundle = Bundle(evidence / "webprops")
    finals = Outcomes(sources, bundle.get("weeks/2026_w13"), bundle.get("/BOARD-"))
    terms = {}
    for c in packet["cases"]:
        if not c["book"]:
            continue
        i, j = c["source_indexes"]
        player = board["players"][i]
        prop = player["props"][j]
        require((player["id"], player["game_id"], prop["key"]) ==
                (c["player_id"], c["event"], c["category"]), "Offer source identity differs")
        state, actual = finals.lookup(player, c["category"])
        if actual is not None:
            state = "known"
        terms[c["id"]] = dict(state=state, actual=actual, peer_count=prop.get("mf_n"))
    return dict(packet_sha256=digest(packet), final_revision=finals.source["revision"], terms=terms)


def label(side, line, state, value):
    if value is None:
        if state == "statistical DNP":
            return "dnp"
        if state == "did not play":
            return "did_not_play"
        return "unknown"
    if value == line:
        return "push"
    return "wins" if (side == "over") == (value > line) else "losses"


def compare(packet, seal, observation):
    require(digest(packet) == observation["packet_sha256"], "Labels for another issue")
    cases = {c["id"]: c for c in packet["cases"]}
    require(len(cases) == len(packet["cases"]), "Duplicate term")
    require(set(observation["terms"]) == {k for k,c in cases.items() if c["book"]}, "Incomplete term census")
    selections, composition = [], []
    for policy, frozen in zip(packet["lists"], seal["memberships"], strict=True):
        require(digest(policy["members"]) == frozen["ordered_membership_sha256"], "Changed ordered list")
        counts, athletes, games, targets = Counter(), set(), set(), set()
        for member in policy["members"]:
            c = cases[member["id"]]
            o = observation["terms"][member["id"]]
            counts[label(policy["side"], c["line"], o["state"], o["actual"])] += 1
            counts["verified_zeros"] += o["actual"] == 0
            athletes.add(c["player_id"])
            games.add(c["event"])
            targets.add((c["event"], c["player_id"], c["category"]))
        for category in (*PICK_LIMITS, "anytime_td", "fpts"):
            selected = [cases[m["id"]] for m in policy["members"] if cases[m["id"]]["category"] == category]
            counter = Counter()
            for c in selected:
                o = observation["terms"][c["id"]]
                counter[label(policy["side"], c["line"], o["state"], o["actual"])] += 1
                counter["verified_zeros"] += o["actual"] == 0
            composition.append(dict(method=policy["arm"], stage=policy["selector"], side=policy["side"],
                category=category, filled=len(selected), requested=None, mixed_list_capacity=policy["capacity"],
                supported_contract=category in PICK_LIMITS,
                **{k:counter[k] for k in ("wins","losses","dnp","did_not_play","push","unknown","verified_zeros")},
                athletes=len({c["player_id"] for c in selected}), games=len({c["event"] for c in selected}),
                athlete_game_stats=len({(c["player_id"], c["event"], category) for c in selected})))
        n = len(policy["members"])
        k = policy["capacity"]
        decided = counts["wins"] + counts["losses"]
        selections.append(dict(method=policy["arm"], stage=policy["selector"], side=policy["side"],
            edition="Dec 2 Website board / original Lab freeze", category="all", week=13, season=2026,
            eligible=policy["eligible"], requested=k, filled=n, unfilled=k-n if k is not None else None,
            abstentions=policy["abstentions"], **{s:counts[s] for s in
            ("wins","losses","push","dnp","did_not_play","unknown","verified_zeros")},
            decided=decided, decided_accuracy=counts["wins"]/decided if decided else None,
            wins_per_slot=counts["wins"]/k if k else None, all_hit=(counts["wins"]==k) if k else None,
            games=len(games), athletes=len(athletes), athlete_game_stats=len(targets),
            membership_sha256=frozen["ordered_membership_sha256"]))
    bins = defaultdict(Counter)
    for c in cases.values():
        if not c["primary"] or c["category"] not in PICK_LIMITS:
            continue
        outcome = observation["terms"][c["id"]]
        actual, peers = outcome["actual"], outcome["peer_count"]
        raw, full = c["arms"]["none"], c["arms"]["full"]
        p, q = raw["point"], full["point"]
        if p is None or q is None:
            continue
        direction = "up" if q > p else "down" if q < p else "unchanged"
        support = "unrecorded" if peers is None else "zero" if peers == 0 else "positive"
        factor = c["factor"]
        magnitude = ("unrecorded" if factor is None else "upper clip" if factor == 1.25 else
                     "lower clip" if factor == .75 else "neutral" if factor == 1 else "interior")
        groups = [("all","all"),("movement",direction),("adjusted side",full["strict"]),
                  ("original support",support),("base",c["base_source"]),("factor band",magnitude),
                  ("category and adjusted side",f'{c["category"]}/{full["strict"]}')]
        for group in groups:
            b = bins[group]
            b["offers"] += 1
            if actual is None:
                b[outcome["state"]] += 1
                continue
            delta_raw = abs(Fraction(str(p))-Fraction(str(actual)))
            delta_full = abs(Fraction(str(q))-Fraction(str(actual)))
            b["known"] += 1
            b["nearer" if delta_full < delta_raw else "further" if delta_raw < delta_full else "same_error"] += 1
            if actual == c["line"]:
                b["actual_equal"] += 1
                continue
            side = "over" if actual > c["line"] else "under"
            b["raw_correct"] += raw["strict"] == side
            b["full_correct"] += full["strict"] == side
            b["changed_direction"] += raw["strict"] != full["strict"]
            b["gained_correct"] += raw["strict"] != side and full["strict"] == side
            b["lost_correct"] += raw["strict"] == side and full["strict"] != side
    return dict(seal_sha256=seal["private_packet_sha256"], final_revision=observation["final_revision"],
                term_count=len(observation["terms"]), lists=selections, mixed_list_composition=composition,
                adjustment=[dict(group=k[0], value=k[1], **v) for k,v in bins.items()])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["capture", "score"])
    parser.add_argument("archive", type=Path)
    parser.add_argument("seal", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("labels", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    seal = json.loads(args.seal.read_bytes())
    if args.command == "capture":
        data = capture(args.archive, seal, args.evidence)
        body = (json.dumps(data, sort_keys=True, separators=(",",":"))+"\n").encode()
        args.labels.write_bytes(gzip.compress(body, mtime=0))
    if args.command == "score" and args.archive.suffix == ".gz":
        packet = validated(json.loads(gzip.decompress(args.archive.read_bytes())), seal)
    else:
        packet, _ = load_packet(args.archive, seal)
    result = compare(packet, seal, json.loads(gzip.decompress(args.labels.read_bytes())))
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")


if __name__ == "__main__":
    main()
