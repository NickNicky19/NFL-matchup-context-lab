"""Normalize retained official sequences without fetching data or inferring a play from its description."""

from collections import Counter, defaultdict

from .period_stats import ordered_carries
from .tactical_credits import FIELDS, num
from .reproduce_rates import team_code

RECEIVING = ("WR", "TE", "RB")
FAMILIES = {"rush": ("rush_att", "rush_yd"), "catch": ("rec", "rec_yd")}


def supplemental(ledger):
    """Source-native person sides, including zero offensive snaps and unresolved role identities."""
    roster = defaultdict(set)
    for week, club, person in ledger.roster:
        if person:
            roster[int(week), club].add(person)
    rows = []
    for game, definition in sorted(ledger.games.items()):
        week = int(definition["week"])
        for club in sorted(team_code(definition[k]) for k in ("away_team", "home_team")):
            people = roster[week, club] | set(ledger.people_by_side[game, club])
            for pid in sorted(people):
                key = game, club, pid
                counts = ledger.credit_by_game.get(key, {})
                snap = ledger.snaps.get(key, {})
                off = num(snap.get("offense_snaps"))
                if (off or 0) > 0 or bool(set(counts) & set(FIELDS)):
                    state = "offense"
                elif off == 0:
                    state = "observed_zero_offense"
                else:
                    state = "no_bound_offense_observation"
                rows.append([game, club, pid, ledger.position(game, club, pid), state])
    return {"sequence_personnel": rows}


def unique(rows, fields, name):
    by = {}
    for r in rows:
        k = tuple(r[f] for f in fields)
        if k in by:
            raise ValueError(f"Duplicate {name} {k}")
        by[k] = r
    return by


def integer(value, label):
    if type(value) not in (int, float) or int(value) != value:
        raise ValueError(f"Unknown or nonintegral credited {label}")
    return int(value)


def validate_sides(raw, season):
    sides = unique(raw, ("event", "team"), "team side")
    if not sides:
        raise ValueError("No completed team-game evidence")
    for (event, club), r in sides.items():
        parts = event.split("_")
        opp = r["opponent"]
        if (
            len(parts) != 4
            or parts[:2] != [str(season), f"{int(r['week']):02d}"]
            or {team_code(t) for t in parts[2:]} != {club, opp}
            or club == opp
            or sides.get((event, opp), {}).get("opponent") != club
        ):
            raise ValueError("Unbound season, game or opponent in period evidence")
        if not {"Q1", "Q2", "Q3", "Q4", "FULL"} <= set(r["periods"]):
            raise ValueError("Completed regulation evidence is missing")
    return sides


def index_plays(rows, sides):
    """Individual opportunities keep only the yards credited to their carrier/receiver. A team run includes lateral rushing yards on that play."""
    people, clubs = defaultdict(list), defaultdict(list)
    totals, detail = defaultdict(Counter), defaultdict(Counter)
    cells, orders = set(), set()
    for game, play, seq, quarter, records in rows:
        if (
            (game, play) in cells
            or (game, seq) in orders
            or not all(type(x) is int for x in (play, seq, quarter))
            or quarter < 1
        ):
            raise ValueError("Duplicate or ambiguous credited play order")
        cells.add((game, play))
        orders.add((game, seq))
        if len({(club, pid) for club, pid, _ in records}) != len(records):
            raise ValueError("Duplicate person/side inside one credited play")
        for club, pid, stats in records:
            if (game, club) not in sides:
                raise ValueError("Foreign team in an official play")
            for field, val in stats.items():
                if field in ("rec", "rec_yd", "rush_att", "rush_yd"):
                    totals[game, club][field] += integer(val, field)
        for fam, (opp, yards) in FAMILIES.items():
            values = [(t, pid, st) for t, pid, st in records if st.get(opp)]
            if len(values) > 1 or any(integer(st[opp], opp) != 1 for _, _, st in values):
                raise ValueError("More than one official opportunity on a play")
            laterals = [(t, pid, st[yards]) for t, pid, st in records if yards in st and not st.get(opp)]
            for t, pid, y in laterals:
                detail[game, t][fam + "_lateral_only_credits"] += 1
                detail[game, t][fam + "_lateral_only_yards"] += integer(y, yards)
            if not values:
                if laterals:
                    raise ValueError("Lateral credit without the original official run or catch")
                continue
            t, pid, st = values[0]
            if yards not in st or any(z[0] != t for z in laterals):
                raise ValueError("Missing yards or foreign lateral side on a credited opportunity")
            y = integer(st[yards], yards)
            team_y = y + sum(z[2] for z in laterals)
            # A team catch maximum compares individual credited catches. A team run uses total club rushing yards.
            people[game, t, pid, fam].append((seq, play, y))
            clubs[game, t, fam].append((seq, play, team_y if fam == "rush" else y, pid))
            if not pid:
                detail[game, t][fam + "_missing_player_opportunities"] += 1
    for side, row in sides.items():
        full = row["periods"]["FULL"]
        for field in ("rec", "rec_yd", "rush_att", "rush_yd"):
            if row["qualified"].get(field) and full.get(field, 0) != totals[side][field]:
                raise ValueError("Team credits differ from qualified finalized totals")
    return people, clubs, detail


def prepare(inputs, season):
    sides = validate_sides(inputs["period_team_games"], season)
    people = unique(inputs["period_player_games"], ("event", "team", "gsis_id"), "player game")
    role_evidence = {}
    for game, club, pid, pos, state in inputs.get("sequence_personnel", []):
        k = game, club, pid
        if k in role_evidence or (game, club) not in sides:
            raise ValueError("Ambiguous retained role or appearance")
        role_evidence[k] = (pos, state)
    for (game, club, pid), r in people.items():
        side = sides[game, club]
        if (
            not pid
            or r["opponent"] != side["opponent"]
            or r["week"] != side["week"]
            or r.get("appearance") is None
        ):
            raise ValueError("Invalid retained positive offensive appearance")
        # Reviewed game-specific roster/snap adjudication takes precedence over its earlier source role.
        role_evidence[game, club, pid] = (r["position"], "offense")
    groups = unique(
        (r for r in inputs["period_position_games"] if r["period"] == "FULL"),
        ("event", "team", "position", "category"),
        "full-game group",
    )
    op, club_op, counts = index_plays(inputs["period_credit_plays"], sides)
    player_cases = {}
    for (game, club, pid), r in people.items():
        if r["position"] not in RECEIVING:
            continue
        full = r["periods"]["FULL"]
        row = {
            "event": game,
            "team": club,
            "opponent": r["opponent"],
            "week": r["week"],
            "gsis_id": pid,
            "player": r.get("player") or pid,
            "position": r["position"],
        }
        for fam, (count, y) in FAMILIES.items():
            if fam == "rush" and r["position"] != "RB":
                continue
            e = sorted(op.get((game, club, pid, fam), []))
            if full.get(count) is not None and full[count] != len(e):
                raise ValueError("Individual opportunity count differs from finalized player-game")
            known = (
                full.get(count) is not None
                and full.get(y) is not None
                and all(sides[game, club]["qualified"].get(f) for f in (count, y))
            )
            row[fam] = e if known else None
            if known and fam == "rush":
                actual = ordered_carries(e)
                for field in (
                    "first_five_qualified",
                    "first_five_partial",
                    "first_five_count",
                    "carry_sequence",
                ):
                    if field in r and r[field] != actual[field]:
                        raise ValueError("Player carry order disagrees with retained period series")
            if known and fam == "catch" and "longest_reception" in r:
                if r["longest_reception"] != max((v[2] for v in e), default=None):
                    raise ValueError("Credited catch maximum differs from retained player identity")
        player_cases[game, club, pid] = row
    return sides, player_cases, groups, role_evidence, club_op, counts
