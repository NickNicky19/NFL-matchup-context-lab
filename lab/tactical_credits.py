"""Independent REG event, participant, snap and official statistical-credit ledger."""

from collections import Counter, defaultdict
from math import isfinite
from . import tactical_inputs as source
from .outcome_repairs_inputs import CREDIT_CODES, YARD_FIELDS, rds_file
from .reproduce_rates import team_code as team

FIELDS = {
    "pass_att": "attempts",
    "pass_cmp": "completions",
    "pass_yd": "passing_yards",
    "pass_td": "passing_tds",
    "pass_int": "passing_interceptions",
    "rush_att": "carries",
    "rush_yd": "rushing_yards",
    "rec": "receptions",
    "rec_tgt": "targets",
    "rec_yd": "receiving_yards",
    "rec_td": "receiving_tds",
    "rush_td": "rushing_tds",
}
DEN = {
    "pass_att": "off_snp",
    "pass_cmp": "pass_att",
    "pass_td": "pass_att",
    "pass_int": "pass_att",
    "pass_yd": "pass_att",
    "rush_att": "off_snp",
    "rush_yd": "rush_att",
    "rec": "rec_tgt",
    "rec_yd": "rec_tgt",
    "rush_rec_yd": "rush_att+rec_tgt",
}


def num(x):
    if x is None or x in ("", "NA", "NaN") or isinstance(x, bool):
        return None
    try:
        n = float(x)
    except (TypeError, ValueError):
        return None
    return n if isfinite(n) else None


def divide(a, b):
    return round(a / b, 5) if a is not None and b is not None and b > 0 else None


def measure(stats, cat):
    parts = {"rush_rec_yd": ("rush_yd", "rec_yd"), "rush_att+rec_tgt": ("rush_att", "rec_tgt")}.get(
        cat, (cat,)
    )
    values = [num(stats.get(k)) for k in parts]
    return sum(values) if all(x is not None for x in values) else None


def index_one(mapping, key, value):
    if key in mapping:
        raise ValueError(f"Duplicate qualified identity {key}")
    mapping[key] = value


def role(x):
    # Fullbacks are kept in their own class. No generic receiver alignment assignment.
    return x if x in ("QB", "RB", "TE", "WR", "FB") else ("Other" if x else "Unknown")


def unique(values):
    return next(iter(values)) if len(values) == 1 else None


class Ledger:
    def __init__(self, external, credit_file, *, read=source.table, event_ids=None, credit_spec=None, season=2026):
        self.games = {}
        for r in read(external, source.SCHEDULE):
            if (
                r["season"] == str(season)
                and r["game_type"] == "REG"
                and (r["game_id"] in event_ids if event_ids is not None else int(r["week"]) < source.WEEK)
                and all(num(r[k]) is not None for k in ("home_score", "away_score"))
            ):
                index_one(self.games, r["game_id"], r)
        self.espn = {}
        for gid, r in self.games.items():
            if r["espn"]:
                index_one(self.espn, r["espn"], gid)
        self.roster = defaultdict(set)
        by_pfr = defaultdict(set)
        by_sleeper = defaultdict(set)
        self.labels = {}
        for r in read(external, source.ROLE):
            if r["game_type"] != "REG" or not r["gsis_id"]:
                continue
            k = (int(r["week"]), team(r["team"]))
            self.roster[(*k, r["gsis_id"])].add(role(r["position"]))
            self.labels[r["gsis_id"]] = r["full_name"]
            if r["pfr_id"]:
                by_pfr[(*k, r["pfr_id"])].add(r["gsis_id"])
            if r["sleeper_id"]:
                by_sleeper[(*k, r["sleeper_id"])].add(r["gsis_id"])
        self.sleeper = {k: unique(v) for k, v in by_sleeper.items()}
        static_pfr = defaultdict(set)
        for r in read(external, "players.csv.gz"):
            if r["pfr_id"] and r["gsis_id"]:
                static_pfr[r["pfr_id"]].add(r["gsis_id"])
        self.box = {}
        self.team_box = {}
        self.snaps = {}
        self.anomalies = []
        self.unbound_snaps = []
        for r in read(external, source.PLAYER):
            g = r["game_id"]
            t = team(r["team"])
            if g not in self.games:
                continue
            if not self.side(g, t, r["opponent_team"]):
                raise ValueError("Unbound weekly player opponent")
            if r["player_id"]:
                index_one(self.box, (g, t, r["player_id"]), r)
            else:
                self.anomalies.append(
                    dict(
                        event=g,
                        team=t,
                        reason="Anonymous weekly row",
                        nonzero=[f for f, c in FIELDS.items() if num(r[c]) not in (None, 0)],
                    )
                )
        for r in read(external, source.TEAM):
            g = r["game_id"]
            t = team(r["team"])
            if g in self.games:
                if not self.side(g, t, r["opponent_team"]):
                    raise ValueError("Unbound weekly team opponent")
                index_one(self.team_box, (g, t), r)
        for r in read(external, source.SNAP):
            g = r["game_id"]
            t = team(r["team"])
            if g not in self.games:
                continue
            if not self.side(g, t, r["opponent"]):
                raise ValueError("Unbound snap opponent")
            pfr = r["pfr_player_id"]
            mapped = unique(by_pfr[int(r["week"]), t, pfr] | static_pfr[pfr])
            pid = mapped if mapped and self.roster[int(r["week"]), t, mapped] else None
            if pid:
                index_one(self.snaps, (g, t, pid), r)
            else:
                self.unbound_snaps.append(
                    dict(
                        event=g,
                        team=t,
                        pfr=r["pfr_player_id"],
                        role=r["position"],
                        off=num(r["offense_snaps"]),
                        share=num(r["offense_pct"]),
                        st=num(r["st_snaps"]),
                        defense=num(r["defense_snaps"]),
                    )
                )
        spec = credit_spec or source.REVISIONS["play_stats_2026.rds"]
        source.check(credit_file.read_bytes(), spec)
        data = rds_file(credit_file)
        self.credit_source_rows = len(data)
        self.credit_by_play = defaultdict(lambda: defaultdict(Counter))
        self.credit_by_game = defaultdict(Counter)
        self.credit_totals = defaultdict(Counter)
        self.full_credit_keys = set()
        self.missing_credits = []
        lookup = defaultdict(list)
        for field, codes in CREDIT_CODES.items():
            for code in codes:
                lookup[code].append(field)
        for r in data.itertuples(index=False):
            if r.game_id not in self.games:
                continue
            key = (r.game_id, int(r.play_id))
            self.full_credit_keys.add(key)
            if r.stat_id not in lookup:
                continue
            t = team(r.team_abbr) if isinstance(r.team_abbr, str) else None
            pid = r.gsis_player_id if isinstance(r.gsis_player_id, str) else None
            if not self.side(r.game_id, t):
                self.missing_credits.append(
                    dict(
                        event=r.game_id,
                        play=int(r.play_id),
                        code=int(r.stat_id),
                        reason="Unbound credit team",
                    )
                )
                continue
            for stat in lookup[r.stat_id]:
                val = int(r.yards) if stat in YARD_FIELDS else 1
                self.credit_by_play[key][(t, pid)][stat] += val
                self.credit_by_game[(r.game_id, t, pid)][stat] += val
                self.credit_totals[(r.game_id, t)][stat] += val
                if not pid:
                    self.missing_credits.append(
                        dict(
                            event=r.game_id,
                            play=int(r.play_id),
                            team=t,
                            stat=stat,
                            value=val,
                            reason="Unassigned credit",
                        )
                    )
        self.valid = {}
        for k, r in self.team_box.items():
            for stat, field in FIELDS.items():
                box = num(r[field])
                credited = self.credit_totals[k][stat]
                self.valid[(*k, stat)] = box is not None and credited == box
                if not self.valid[(*k, stat)]:
                    self.anomalies.append(
                        dict(
                            event=k[0],
                            team=k[1],
                            category=stat,
                            official_credits=credited,
                            team_box=box,
                            reason="Team box/credit disagreement",
                        )
                    )
        self.people = sorted(set(self.box) | set(self.snaps) | {k for k in self.credit_by_game if k[2]})
        self.people_by_side = defaultdict(list)
        for g, t, p in self.people:
            self.people_by_side[g, t].append(p)

    def side(self, g, t, opp=None):
        game = self.games[g]
        a, b = team(game["away_team"]), team(game["home_team"])
        return t in (a, b) and (opp is None or {t, team(opp)} == {a, b})

    def opponent(self, g, t):
        a, b = (team(self.games[g][c]) for c in ("away_team", "home_team"))
        if t not in (a, b):
            raise ValueError("Team outside event")
        return b if t == a else a

    def position(self, g, t, p):
        if not p:
            return "Unknown"
        key = (g, t, p)
        box = self.box.get(key, {})
        snap = self.snaps.get(key, {})
        roles = {role(r) for r in (box.get("position"), snap.get("position")) if r}
        if len(roles) == 1:
            return unique(roles)
        if len(roles) > 1:
            return "Unknown"
        return unique(self.roster[int(self.games[g]["week"]), t, p]) or "Unknown"

    def person_stats(self, g, t, p):
        box = self.box.get((g, t, p), {})
        snap = self.snaps.get((g, t, p), {})
        cred = self.credit_by_game.get((g, t, p), {})
        off = num(snap.get("offense_snaps"))
        present = any((num(snap.get(k)) or 0) > 0 for k in ("offense_snaps", "st_snaps", "defense_snaps"))
        # Official offensive statistical participation also establishes an appearance when snap linkage is missing.
        present = present or any(
            k in cred for k in ("pass_att", "rush_att", "rec_tgt", "rec", "pass_yd", "rush_yd", "rec_yd")
        )
        actual = {}
        for field, col in FIELDS.items():
            n = num(box.get(col))
            credited = cred.get(field, 0)
            if self.valid.get((g, t, field)) and (
                n == credited or (n is None and (field in cred or present))
            ):
                actual[field] = credited
        actual["off_snp"] = off
        return actual, off, num(snap.get("offense_pct")), present
