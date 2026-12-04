"""Reopen the separately verified event-role edition for descriptive rank and sequence products."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from .period_stats import periods, ordered_carries

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "reports/ranking-supplement/period-rank-role-bindings.json"
FIELDS = ("pass_att", "pass_yd", "rush_att", "rush_yd", "rec", "rec_yd")
RESEARCH_ROLES = {"QB", "RB", "FB", "WR", "TE"}
GROUPS = {
    ("QB", "pass_yd"),
    ("QB", "pass_att"),
    ("RB", "rush_yd"),
    ("RB", "rush_att"),
    ("WR", "rec"),
    ("TE", "rec"),
}


def packed(obj):
    return (
        json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()


def contributions(plays):
    side = defaultdict(list)
    seen = set()
    sequence = set()
    for event, play, order, quarter, owners in plays:
        if type(play) is not int or type(order) is not int or play < 0 or order < 0:
            raise ValueError("Invalid official play identity or order")
        if (event, play) in seen or (event, order) in sequence:
            raise ValueError("Duplicate credited play/sequence")
        seen.add((event, play))
        sequence.add((event, order))
        periods(quarter)
        local = set()
        for team, player, st in owners:
            if (team, player) in local:
                raise ValueError("Repeated official player credit on one play")
            local.add((team, player))
            if any(
                type(st[k]) not in (int, float) or int(st[k]) != st[k]
                for k in FIELDS
                if k in st
            ):
                raise ValueError("Nonintegral official credit")
            values = {k: int(st[k]) for k in FIELDS if st.get(k)}
            if any(values.get(k, 0) < 0 for k in ("pass_att", "rush_att", "rec")):
                raise ValueError("Negative opportunities")
            if values:
                side[event, team].append((play, order, quarter, player, values))
    for values in side.values():
        values.sort(key=lambda x: (x[0], x[1], x[3] or ""))
    return side


def project_lock(inputs, roles, groups):
    original = {
        (r["event"], r["team"], r["position"], r["category"]): r["group_total"]
        for r in inputs["position_games"]
    }
    rolemap = defaultdict(dict)
    recovered = defaultdict(list)
    for r in roles:
        key = r["event"], r["team"]
        rolemap[key][r["player"]] = r["strict_v3"]
    for r in groups:
        key = r["event"], r["team"]
        combo = r["position"], r["category"]
        if combo not in GROUPS or original.get((*key, *combo)) == r["strict"]:
            continue
        if original[(*key, *combo)] is not None or r["strict"] is None:
            raise ValueError("Unexpected revision of a known old group")
        recovered[key].append([*combo, r["strict"]])
    by = contributions(inputs["period_credit_plays"])
    rows = []
    for e, t in sorted(rolemap.keys() | recovered.keys()):
        rows.append(
            dict(
                event=e,
                team=t,
                credits_sha256=sha256(packed(by[e, t])).hexdigest(),
                roles=rolemap[e, t],
                new_group_totals=sorted(recovered[e, t]),
            )
        )
    return rows


def profile(event, side, player, position, members, box):
    ps = {per: Counter() for per in box["periods"]}
    rushing = []
    catches = []
    for pid, seq, quarter, pid2, st in members:
        if pid2 != player:
            continue
        for per in periods(quarter):
            ps[per].update(st)
        if st.get("rush_att") == 1:
            rushing.append((seq, pid, st.get("rush_yd", 0)))
        if st.get("rec") == 1:
            catches.append((pid, st.get("rec_yd", 0)))
    values = {
        per: {f: ps[per][f] if box["qualified"].get(f) else None for f in FIELDS}
        for per in ps
    }
    longest = max((v for _, v in catches), default=None)
    return dict(
        event=event,
        week=box["week"],
        team=side,
        opponent=box["opponent"],
        position=position,
        gsis_id=player,
        player=player,
        appearance="Positive offensive participation",
        offense_snaps=None,
        periods=values,
        **ordered_carries(rushing),
        longest_reception=longest,
        longest_reception_plays=[i for i, v in catches if v == longest],
        role_evidence="Event-specific qualified historical role v3",
    )


def correct_roles(inputs, *, season):
    if (
        season != 2026
        or inputs.get("period_rank_role_edition") == "verified-event-role-v1"
    ):
        return inputs
    verified = json.loads(LOCK.read_bytes())
    records = verified["sides"]
    sides = contributions(inputs["period_credit_plays"])
    boxes = {(r["event"], r["team"]): r for r in inputs["period_team_games"]}
    people = {
        (r["event"], r["team"], r["gsis_id"]): r for r in inputs["period_player_games"]
    }
    if len(people) != len(inputs["period_player_games"]):
        raise ValueError("Duplicate player-game role profile")
    resolved = {}
    counts = Counter()
    excluded = set()
    audit = {}
    for item in records:
        ev, t = item["event"], item["team"]
        s = (ev, t)
        if s not in boxes:
            continue
        if sha256(packed(sides[s])).hexdigest() != item["credits_sha256"]:
            counts["side_credit_revisions_awaiting_requalification"] += 1
            continue
        counts["source_bound_team_games"] += 1
        for who, role in item["roles"].items():
            k = ev, t, who
            old = people.get(k)
            if role is None:
                counts["contested_player_games"] += 1
                excluded.add(k)
                continue
            if old is not None and old["position"] != role:
                raise ValueError(
                    "Current role disagrees with qualified historical role"
                )
            if old is None:
                people[k] = profile(ev, t, who, role, sides[s], boxes[s])
                people[k]["player"] = verified["known_player_labels"].get(who, who)
                counts["qualified_player_games_added"] += 1
            resolved[k] = role
        for pos, cat, total in item["new_group_totals"]:
            sums = defaultdict(Counter)
            active = defaultdict(set)
            for _, _, q, p, stats in sides[s]:
                person = people.get((ev, t, p), {})
                if (ev, t, p) in excluded or person.get("position") != pos:
                    continue
                for per in periods(q):
                    sums[per].update(stats)
                    active[per].add(p)
            if sums["FULL"][cat] != total:
                raise ValueError(
                    "Reopened role credits disagree with reviewed full-game total"
                )
            audit[ev, t, pos, cat] = (sums, active, total)
    # An unconfirmed tactical role cannot qualify from conflicting nominal projections.
    for k in excluded:
        people.pop(k, None)
    positions = []
    population = Counter(
        (g, t, r["position"])
        for (g, t, _), r in people.items()
        if r.get("appearance") == "Positive offensive participation"
    )
    den = {"pass_yd": "pass_att", "rush_yd": "rush_att", "rec": "rec_tgt"}
    for original in inputs.get("period_position_games", []):
        r = original
        k = (r["event"], r["team"], r["position"], r["category"])
        per = r["period"]
        if k in audit:
            st, active, _ = audit[k]
            value = st[per][r["category"]]
            if r["actual"] is not None and r["actual"] != value:
                raise ValueError(
                    "Revised period role contradicts earlier nonmissing measurement"
                )
            # The immutable v3 amendment identified receiving-target differences without per-play attribution.
            # Only its credited catch numerator is consumed by the WR/TE sequence contract.
            exposure = (
                st[per][den[r["category"]]]
                if r["category"] in ("pass_yd", "rush_yd")
                else r["exposure"]
            )
            r = dict(
                r,
                actual=value,
                exposure=exposure,
                appearance_games=population[k[:3]],
                observed_period_participants=len(active[per]),
                role_evidence="Reviewed historical event role and exact official period credits",
            )
            counts["qualified_position_period_rows"] += 1
        positions.append(r)
    full = []
    for original in inputs.get("position_games", []):
        key = tuple(original[k] for k in ("event", "team", "position", "category"))
        r = original
        if key in audit:
            r = dict(
                original,
                group_total=audit[key][2],
                role_evidence="Reviewed v3 full position-game total",
            )
        full.append(r)
    personnel = []
    for ev, t, who, role, state in inputs.get("sequence_personnel", []):
        k = (ev, t, who)
        # A contested historical role stays unresolved even in a newly ingested nominal roster.
        personnel.append(
            [ev, t, who, "Unknown" if k in excluded else resolved.get(k, role), state]
        )
    return dict(
        inputs,
        sequence_personnel=personnel,
        period_rank_role_edition="verified-event-role-v1",
        period_rank_role_counts=dict(counts),
        period_player_games=list(people.values()),
        period_position_games=positions,
        position_games=full,
    )
