"""Independent exact-credit reference for Section 78 historical windows and thresholds."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from statistics import median

from .s77_qa import check, unique


@dataclass(frozen=True)
class CreditLaw:
    point: Fraction | None
    over: Fraction | None
    under: Fraction | None
    push: Fraction | None
    eligible: int
    known: int
    games: int
    blocks: int


def weighted_credits(groups, threshold, minimum):
    """All statistics within each contributing game share one unit of mass."""
    eligible = known = 0
    atoms = Counter()
    games = 0
    for group in groups:
        eligible += len(group)
        credits = [v for v in group if v is not None]
        if credits:
            games += 1
            known += len(credits)
            for v in credits:
                atoms[v] += Fraction(1, len(credits))
    masses = [None] * 4
    if games >= minimum and 5 * known >= 4 * eligible:
        masses = [
            sum((weight * condition(v) for v, weight in atoms.items()), Fraction())
            / games
            for condition in (
                lambda v: v,
                lambda v: v > threshold,
                lambda v: v < threshold,
                lambda v: v == threshold,
            )
        ]
    return CreditLaw(*masses, eligible, known, games, len(groups))


def outcome_side(label, line):
    if not label["offensive_appearance"] or label["actual"] is None:
        return None
    value = label["actual"]
    return "over" if value > line else "under" if value < line else "push"


def midband(value, population):
    if value is None or len(population) < 16:
        return -1
    twice_rank = sum((v < value) * 2 + (v == value) for v in population)
    # Compare the rational midpoint to inclusive quartiles.
    return (
        0
        if twice_rank * 2 <= len(population)
        else 2
        if twice_rank * 2 >= 3 * len(population)
        else 1
    )


class ReferenceHistory:
    """Index only source observations. No target outcomes or producer features enter."""

    def __init__(self, history, schedule):
        events = unique(schedule, lambda g: (g["season"], g["event"]))
        self.weeks = defaultdict(set)
        self.club_games = defaultdict(list)
        self.players = defaultdict(list)
        self.players_by_team = defaultdict(list)
        self.donors = defaultdict(list)
        ordered = sorted(
            events.values(), key=lambda g: (g["week"], g["kickoff"], g["event"])
        )
        for g in ordered:
            if not g.get("completed", True):
                continue
            self.weeks[g["season"]].add(g["week"])
            for team in (g["home"], g["away"]):
                self.club_games[g["season"], team].append((g["week"], g["event"]))
        seen = set()
        for r in sorted(history, key=lambda h: (h["week"], h["event"], h["gsis"])):
            if r["appearance"] != "Positive offensive participation":
                continue
            s, e, g, p, w = (r[k] for k in ("season", "event", "game", "gsis", "week"))
            scheduled = events.get((s, e))
            check(
                scheduled is not None
                and scheduled.get("completed", True)
                and scheduled["week"] == w
                and scheduled["game"] == g
                and {scheduled["home"], scheduled["away"]}
                == {r["team"], r["opponent"]},
                "Historical player-game identity or week disagrees with schedule",
            )
            check((s, e, p) not in seen, "Duplicate historical player-game")
            seen.add((s, e, p))
            self.players[s, p, r["role"]].append(r)
            self.players_by_team[s, p, r["team"], r["role"]].append(r)
            self.donors[s, r["opponent"], r["role"], e].append(r)

    def select(self, prior, season, week, clock, width, get_week):
        """Apply a window to eligible events first, including missing credits."""
        records = [r for r in prior if get_week(r) < week]
        if width == 0:
            return records
        if clock == "calendar":
            if week <= width or set(range(week - width, week)) - self.weeks[season]:
                return None
            return [r for r in records if get_week(r) >= week - width]
        check(clock == "appearance-game", "Unknown clock")
        return records[-width:] if len(records) >= width else None

    @lru_cache(maxsize=8192)
    def expected_snaps(self, season, week, player, role):
        last = [
            r for r in self.players.get((season, player, role), ()) if r["week"] < week
        ][-3:]
        known = [r["snaps"] for r in last if r["snaps"] is not None]
        return median(known) if len(known) >= 2 else None

    def personal(self, o, clock, width):
        earlier = self.select(
            self.players.get((o["season"], o["gsis"], o["role"]), ()),
            o["season"],
            o["week"],
            clock,
            width,
            lambda r: r["week"],
        )
        if earlier is None:
            return None
        return weighted_credits(
            [[r["stats"].get(o["category"])] for r in earlier],
            o["line"],
            2 if clock == "calendar" and width == 2 else 3,
        )

    def defense(self, o, clock, width, comparable):
        s, w, team, role = (o[k] for k in ("season", "week", "opponent", "role"))
        games = self.select(
            self.club_games.get((s, team), ()), s, w, clock, width, lambda g: g[0]
        )
        workload = self.expected_snaps(s, w, o["gsis"], role)
        if games is None or comparable and (workload is None or workload < 15):
            return None
        groups = []
        for dw, e in games:
            sample = []
            for h in self.donors.get((s, team, role, e), ()):
                if comparable:
                    peer_work = self.expected_snaps(s, dw, h["gsis"], role)
                    if (
                        peer_work is None
                        or not workload / 2 <= peer_work <= 2 * workload
                    ):
                        continue
                sample.append(h["stats"].get(o["category"]))
            groups.append(sample)
        return weighted_credits(groups, o["line"], 3)

    @lru_cache(maxsize=2048)
    def band_reference(self, season, week, role, category, clock, width):
        people = {}
        teams = {}
        for (s, gsis, team, pos), rows in self.players_by_team.items():
            if s != season or pos != role:
                continue
            selected = self.select(rows, s, week, clock, width, lambda r: r["week"])
            credits = [r["stats"].get(category) for r in selected or ()]
            known = [Fraction(v) for v in credits if v is not None]
            if len(known) >= 3:
                people[gsis, team] = sum(known) / len(known)
        for (s, team), rows in self.club_games.items():
            if s != season:
                continue
            selected = self.select(rows, s, week, clock, width, lambda g: g[0])
            game_means = []
            for _, e in selected or ():
                values = [
                    r["stats"].get(category)
                    for r in self.donors.get((s, team, role, e), ())
                ]
                known = [Fraction(y) for y in values if y is not None]
                if known:
                    game_means.append(sum(known) / len(known))
            if len(game_means) >= 3:
                teams[team] = sum(game_means) / len(game_means)
        return people, teams
