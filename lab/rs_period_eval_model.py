"""Fixed, earlier-week joint period controls on the original qualified historical roster."""

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from math import fsum

from .expanded_controls import allowed_targets
from .rs_period_eval_inputs import canonical

QUARTERS = ("Q1", "Q2", "Q3", "Q4")
PERIODS = QUARTERS + ("H1", "H2", "REG")
TARGETS = {
    "qb_pass": ("QB", "pass_yd", "pass_att", 50),
    "rb_rush": ("RB", "rush_yd", "rush_att", 15),
    "team_pass": ("team", "pass_yd", "pass_att", 50),
    "team_rush": ("team", "rush_yd", "rush_att", 25),
    "team_first_five": ("team", "first_five", None, 20),
}
ARMS = ("own8", "league", "defense8", "opportunity", "mix", "neutral")


def periods(target):
    return ("FIRST5",) if target == "team_first_five" else PERIODS


def thresholds(target):
    b = TARGETS[target][3]
    return (b,) if target == "team_first_five" else (b, b, b, b, b * 2, b * 2, b * 4)


def expand(q):
    if len(q) == 1:
        return q
    if len(q) != 4:
        raise ValueError("Incomplete quarter vector")
    return (*q, fsum(q[:2]), fsum(q[2:]), fsum(q))


@dataclass(frozen=True)
class Donor:
    event: str
    week: int
    team: str
    opponent: str
    player: str
    yards: tuple
    attempts: tuple

    def key(self):
        return self.week, self.event, self.team, self.player


def period_value(row, per, field):
    if row is None or per not in row["periods"]:
        return None
    cells = row["periods"][per]
    if "qualified" in row:
        if row["qualified"].get(field) is not True:
            return None
        # Audit 3 team periods are sparse Counters certified against their complete final boxes.
        return cells.get(field, 0)
    return cells.get(field)


def donor(row, target, sequences):
    _, field, attempts, _ = TARGETS[target]
    if target == "team_first_five":
        value = sequences[row["event"], row["team"]]["actual"]
        ys, ns = (value,), (5,)
    else:
        ys = tuple(period_value(row, q, field) for q in QUARTERS)
        ns = tuple(period_value(row, q, attempts) for q in QUARTERS)
        if (
            None not in ys
            and tuple(period_value(row, p, field) for p in ("H1", "H2", "REG"))
            != expand(ys)[4:]
        ):
            raise ValueError("Incoherent original yardage cells")
        if None not in ns and (
            min(ns) < 0
            or tuple(period_value(row, p, attempts) for p in ("H1", "H2", "REG"))
            != expand(ns)[4:]
        ):
            raise ValueError("Incoherent original opportunities")
    if None in ys or None in ns:
        return None
    return Donor(
        row["event"],
        row["week"],
        row["team"],
        row["opponent"],
        row.get("gsis_id", ""),
        ys,
        ns,
    )


def empirical(donors, target, scales=None, *, cutpoints=None):
    """First weight each donor game equally, then each eligible subject within a game."""
    bygame = defaultdict(list)
    donors = sorted(donors, key=Donor.key)
    for row in donors:
        bygame[row.event].append(row)
    keys = [r.key() for r in donors]
    if len(keys) != len(set(keys)):
        raise ValueError("Repeated donor subject-game")
    n = len(bygame)
    if n < 3:
        return None
    th = thresholds(target) if cutpoints is None else cutpoints
    if len(th) != len(periods(target)):
        raise ValueError("Wrong statistical threshold dimensionality")
    points = [[] for _ in th]
    probs = [[] for _ in th]
    for group in bygame.values():
        weight = 1 / (n * len(group))
        for row in group:
            vec = (
                row.yards
                if scales is None
                else tuple(a * b for a, b in zip(row.yards, scales, strict=True))
            )
            for i, y in enumerate(expand(vec)):
                points[i].append(y * weight)
                probs[i].append((y >= th[i]) * weight)
    return dict(
        point=tuple(fsum(v) for v in points),
        raw=tuple(min(1, max(0, fsum(v))) for v in probs),
        games=n,
        rows=len(donors),
        donor_hash=sha256(canonical(keys)).hexdigest(),
    )


def scaled(own, target, *, cutpoints=None):
    ordered = sorted(own, key=Donor.key)
    k = len(ordered)
    scales = []
    for i in range(len(ordered[0].attempts)):
        total = sum(r.attempts[i] for r in ordered)
        scales.append(
            sum(r.attempts[i] for r in ordered[-3:]) * k / (3 * total) if total else 1.0
        )
    return empirical(ordered, target, scales, cutpoints=cutpoints)


def mixture(own, opposing):
    return dict(
        point=tuple(
            (a + b) / 2 for a, b in zip(own["point"], opposing["point"], strict=True)
        ),
        raw=tuple(
            (a + b) / 2 for a, b in zip(own["raw"], opposing["raw"], strict=True)
        ),
        games=min(own["games"], opposing["games"]),
        rows=None,
        donor_hash=sha256(
            canonical([own["donor_hash"], opposing["donor_hash"]])
        ).hexdigest(),
    )


def arm_cell(law, idx):
    raw = law["raw"][idx]
    n = law["games"]
    return dict(
        point=law["point"][idx],
        p_raw=raw,
        p=(n * raw + 0.5) / (n + 1),
        donor_games=n,
        donor_rows=law["rows"],
        donor_sha256=law["donor_hash"],
    )


def make_pool(rows, target, sequences):
    role = TARGETS[target][0]
    obs = {}
    for row in rows:
        if row.get("position", "team") != role:
            continue
        d = donor(row, target, sequences)
        if d:
            key = row["event"], row["team"], row.get("gsis_id", "")
            if key in obs:
                raise ValueError("Duplicate historical donor identity")
            obs[key] = d
    return obs


def week_forecasts(season, week, side_map, prior_players, prior_teams, sequences):
    """The input boundary rejects target-week rows, including other games already played in the same week."""
    if any(
        r["season"] != season or r["week"] >= week for r in prior_players + prior_teams
    ):
        raise ValueError("Target-week, future or different-season input")
    if any(
        r["appearance"] != "Positive offensive participation" for r in prior_players
    ):
        raise ValueError("Unqualified player roster")
    player_targets = list(allowed_targets(week, prior_players, side_map))
    team_history = defaultdict(list)
    for r in sorted(prior_teams, key=lambda x: (x["week"], x["event"])):
        team_history[r["team"]].append(r)
    for target, (role, _, _, _) in TARGETS.items():
        src = prior_teams if role == "team" else prior_players
        pool = make_pool(src, target, sequences)
        league = empirical(pool.values(), target)
        opposing = {}
        for opp in side_map:
            games = {r["event"] for r in team_history[opp][-8:]}
            opposing[opp] = empirical(
                [d for d in pool.values() if d.opponent == opp and d.event in games],
                target,
            )
        subjects = (
            [(t, None, team_history[t]) for t in sorted(side_map)]
            if role == "team"
            else [(t, pid, h) for t, pos, pid, h in player_targets if pos == role]
        )
        for t, pid, history in subjects:
            ev, opp = side_map[t]
            own = [
                pool[k]
                for r in history[-8:]
                if (k := (r["event"], t, pid or "")) in pool
            ]
            own_law = empirical(own, target)
            laws = {}
            if own_law and league and opposing[opp]:
                op = own_law if target == "team_first_five" else scaled(own, target)
                laws = dict(
                    own8=own_law,
                    league=league,
                    defense8=opposing[opp],
                    mix=mixture(op, opposing[opp]),
                )
                if target != "team_first_five":
                    laws["opportunity"] = op
            for i, per in enumerate(periods(target)):
                forecasts = {arm: arm_cell(law, i) for arm, law in laws.items()}
                forecasts["neutral"] = {"p": 0.5, "point": None}
                yield dict(
                    season=season,
                    week=week,
                    event=ev,
                    team=t,
                    opponent=opp,
                    player=pid,
                    role=role,
                    target=target,
                    period=per,
                    threshold=thresholds(target)[i],
                    latest_allowed_week=week - 1,
                    own_donor_events=[r.event for r in own],
                    forecasts=forecasts,
                )
