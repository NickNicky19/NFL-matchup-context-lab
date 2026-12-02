"""Chronological reconstruction of the OAR-DIAG-v1 workbook experiment.

Historical denominators are descriptive. An estimate for week W can see completed
weeks strictly before W. The point product exists only for passing yards.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from dataclasses import dataclass
import math

POSITION_CATEGORIES = {
    "QB": ("pass_yd", "pass_cmp", "pass_att", "pass_td", "pass_int", "rush_yd"),
    "RB": ("rush_yd", "rush_att", "rec", "rec_yd", "rush_rec_yd"),
    "WR": ("rec", "rec_yd", "rush_rec_yd"),
    "TE": ("rec", "rec_yd"),
}
EXPOSURES = {
    "pass_att": ("off_snp", 60), "rush_att": ("off_snp", 40),
    "pass_yd": ("pass_att", 30), "pass_td": ("pass_att", 30),
    "pass_int": ("pass_att", 30), "pass_cmp": ("pass_att", 30),
    "rush_yd": ("rush_att", 10), "rec": ("rec_tgt", 10),
    "rec_yd": ("rec_tgt", 10), "rush_rec_yd": ("rush_att+rec_tgt", 10),
}
TEAMS = tuple("ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LAC LAR LV MIA MIN NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS".split())


def numeric(value):
    return type(value) in (int, float) and math.isfinite(value)


def native_value(stats, name):
    if name in ("rush_rec_yd", "rush_att+rec_tgt"):
        parts = ("rush_yd", "rec_yd") if name == "rush_rec_yd" else ("rush_att", "rec_tgt")
        values = [stats.get(field) for field in parts]
        return sum(values) if all(map(numeric, values)) else None
    value = stats.get(name)
    return value if numeric(value) else None


def team_code(value):
    return {"LA": "LAR", "WSH": "WAS", "JAC": "JAX"}.get(value, value)


@dataclass(frozen=True)
class Observation:
    week: int
    event: str
    player: str
    position: str
    team: str
    opponent: str
    stats: dict


def observations(board, season, week):
    if board["season"] != season or board["week"] != week:
        raise ValueError("snapshot season or week mismatch")
    games = {str(g["id"]): {team_code(g["home"]), team_code(g["away"])} for g in board["games"]}
    if len(games) != len(board["games"]):
        raise ValueError("duplicate event")
    rows, seen = [], set()
    for player in board["players"]:
        position = player["pos"]
        if position not in POSITION_CATEGORIES:
            continue
        team, opponent = team_code(player["team"]), team_code(player["opp"])
        event, player_id = str(player["game_id"]), str(player["id"])
        if not player_id or player_id == "None" or not team or not opponent or team == opponent or {team, opponent} != games.get(event):
            raise ValueError("inconsistent participant or event")
        if (event, player_id) in seen:
            raise ValueError("duplicate player/event")
        seen.add((event, player_id))
        st = player.get("st") or {}
        stats = st.get("_presence", {}).get("original_row", {}).get("stats", st)
        rows.append(Observation(week, event, player_id, position, team, opponent, stats))
    return rows


@dataclass
class Prior:
    games: int = 0
    total: float = 0
    workload: float = 0

    def rate(self, category, primary=False):
        enough_work = self.workload > 0 if primary else self.workload >= EXPOSURES[category][1]
        if self.games >= 2 and enough_work and self.total > 0:
            return self.total / self.workload
        return None


@dataclass(frozen=True)
class Comparable:
    week: int
    event: str
    player: str
    prior_rate: float
    observed: float | None
    workload: float | None


@dataclass(frozen=True)
class Estimate:
    factor: float | None
    peer_rows: int
    peer_games: int
    prior_games: int
    ratio: float | None = None
    eligible: int = 0


class RateDiagnostic:
    def __init__(self, model="OAR-DIAG-v1"):
        if model not in ("OAR-DIAG-v1", "opportunity-rate-exploratory-v0"):
            raise ValueError("unregistered model")
        self.model = model
        self.primary = model == "opportunity-rate-exploratory-v0"
        self.priors = defaultdict(Prior)
        self.peers = defaultdict(list)
        self.last_week = 0

    def learn_week(self, week, rows):
        if week != self.last_week + 1 or any(row.week != week for row in rows):
            raise ValueError("out-of-order week")
        updates = []
        for row in rows:
            if not any(numeric(row.stats.get(key)) and row.stats[key] > 0
                       for key in ("off_snp", "gp")):
                continue
            for cat in POSITION_CATEGORIES[row.position]:
                measured = native_value(row.stats, cat)
                workload = native_value(row.stats, EXPOSURES[cat][0])
                valid = measured is not None and workload is not None and workload > 0
                if valid and self.primary and cat in ("rec", "rush_att", "pass_att", "pass_cmp", "pass_td", "pass_int"):
                    valid = 0 <= measured <= workload
                if not valid and not self.primary:
                    continue
                key = (row.player, row.position, cat)
                previous = self.priors[key].rate(cat, self.primary)
                if previous is not None:
                    peer = Comparable(week, row.event, row.player, previous, measured if valid else None, workload)
                    self.peers[row.opponent, row.position, cat].append(peer)
                if valid:
                    updates.append((key, measured, workload))
        for key, measured, workload in updates:
            prior = self.priors[key]
            prior.games += 1
            prior.total += measured
            prior.workload += workload
        self.last_week = week

    def comparable_rows(self, opponent, position, category, rate=None):
        rows = self.peers[opponent, position, category]
        if rate is None:
            return rows
        return [r for r in rows if rate * .5 <= r.prior_rate <= rate * 2]

    def estimate(self, opponent, position, category, prior=None):
        rate = prior.rate(category, self.primary) if prior else None
        n = prior.games if prior else 0
        if prior and rate is None:
            return Estimate(None, 0, 0, n)
        peers = self.comparable_rows(opponent, position, category, rate)
        rows = [p for p in peers if p.observed is not None and p.workload is not None and p.workload > 0]
        games = len({r.event for r in rows})
        expected = sum(r.prior_rate * r.workload for r in rows)
        ratio = sum(r.observed for r in rows) / expected if expected > 0 else None
        if games < 3 or ratio is None or (self.primary and len(rows) < .8 * len(peers)):
            return Estimate(None, len(rows), games, n, ratio, len(peers))
        shrunk = 1 + (ratio - 1) * games / (games + 8)
        clipped = max(.75, min(1.25, shrunk))
        factor = round(clipped, 3) if self.primary else math.floor(clipped * 1000 + .5) / 1000
        return Estimate(factor, len(rows), games, n, ratio, len(peers))

    def player(self, row, category):
        if row.week != self.last_week + 1:
            raise ValueError("forecast week must follow prior history")
        return self.estimate(row.opponent, row.position, category,
                             self.priors[row.player, row.position, category])


def verified_int_overlay(manifest, all_history, season):
    """Read the already admitted cutoff-bound source bundle for W13 v0 only."""
    from dataclasses import replace

    cutoff = datetime.fromisoformat(manifest["cutoff"])
    if cutoff.tzinfo is None:
        raise ValueError("unknown manifest cutoff")
    indexed = {(p.week, p.event, p.player): p for rows in all_history.values() for p in rows}
    zeros = set()
    for item in manifest["admission"]["records"]:
        year, week, event, player, category = item["identity"]
        if year != season or category != "pass_int" or item["state"] != "SUPPLEMENTAL_KNOWN":
            continue
        key = week, str(event), str(player)
        row = indexed.get(key)
        source = item.get("source") or {}
        if not row or not any(numeric(row.stats.get(k)) and row.stats[k] > 0 for k in ("gp", "off_snp")):
            continue
        if (numeric(row.stats.get("pass_int")) or not numeric(source.get("value")) or source["value"] != 0
                or team_code(source.get("team")) != row.team or team_code(source.get("opponent")) != row.opponent):
            continue
        when = datetime.fromisoformat(source["available_at"])
        if when.tzinfo and when <= cutoff:
            zeros.add(key)
    replay = {}
    for week, rows in all_history.items():
        replay[week] = [replace(p, stats=dict(p.stats, pass_int=0))
                        if (week, p.event, p.player) in zeros else p for p in rows]
    return replay, len(zeros)


def _utc(value):
    from datetime import timezone
    if not isinstance(value, str):
        raise ValueError("missing UTC clock")
    t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("unqualified clock")
    return t.astimezone(timezone.utc)


def current_factors(board, weeks, feature_manifest_bytes=None):
    """Regenerate shadow diagnostics for a single verified Website board revision.

    Caller authenticates Git bytes and persists source commit, blob, collection and
    availability clocks separately. 'weeks' maps week integers to same-season
    completed Website weekly documents. Each has to precede the board week.
    Providing the optional raw manifest requires the board's own SHA-256 binding.
    Only unstarted, explicitly pregame events at source issuance are eligible.
    Results are descriptive and carry the board origin. Retained weekly files
    may have arrived after an earlier registered prospective decision cutoff.
    """
    import hashlib
    import json

    season, week = board["season"], board["week"]
    issued = _utc(board["generated_at"])
    if type(season) is not int or type(week) is not int or not 1 <= week <= 22:
        raise ValueError("invalid NFL season or week")
    if set(weeks) != set(range(1, week)):
        raise ValueError("incomplete or nonhistorical weekly inputs")
    if any(not b["games"] for b in weeks.values()):
        raise ValueError("empty historical week")
    for b in weeks.values():
        for g in b["games"]:
            final = (g.get("state") == "post" and g.get("completed", True) is True
                     and numeric(g.get("home_score")) and numeric(g.get("away_score")))
            if not final or _utc(g.get("kickoff")) >= issued:
                raise ValueError("historical input lacks a completed prior game")
    history = {w: observations(weeks[w], season, w) for w in sorted(weeks)}
    primary_history, zeros, scope = history, 0, "native-only"
    if feature_manifest_bytes is not None:
        binding = board["history_admission"]["feature_input"]
        if len(feature_manifest_bytes) != binding["bytes"] or hashlib.sha256(feature_manifest_bytes).hexdigest() != binding["sha256"]:
            raise ValueError("supplement belongs to a different source revision")
        manifest = json.loads(feature_manifest_bytes)
        if (_utc(manifest["cutoff"]) != _utc(board["history_admission"]["forecast_cutoff_utc"])
                or _utc(manifest["cutoff"]) > issued):
            raise ValueError("supplement cutoff mismatch")
        primary_history, zeros = verified_int_overlay(manifest, history, season)
        scope = "board-bound verified interception supplement"
    oar = RateDiagnostic()
    v0 = RateDiagnostic("opportunity-rate-exploratory-v0")
    for w in sorted(weeks):
        oar.learn_week(w, history[w])
        v0.learn_week(w, primary_history[w])
    allowed = {str(g["id"]) for g in board["games"]
               if g.get("state") == "pre" and g.get("completed") is False and _utc(g["kickoff"]) > issued}
    lookup = {(str(p["game_id"]), str(p["id"])): p for p in board["players"]}
    out, seen = [], set()
    for row in observations(board, season, week):
        if row.event not in allowed:
            continue
        player = lookup[row.event, row.player]
        for p in player.get("props", []):
            cat = p.get("key")
            if cat not in POSITION_CATEGORIES[row.position] or not numeric(p.get("mf")) or not numeric(p.get("adj")):
                continue
            identity = row.event, row.player, cat
            if identity in seen:
                raise ValueError("duplicate numerical board target")
            seen.add(identity)
            for state in (oar, v0):
                e = state.player(row, cat)
                out.append(dict(season=season, week=week, event=row.event, player_id=row.player, player=player["name"],
                                team=row.team, opponent=row.opponent, position=row.position, category=cat, model=state.model,
                                factor=e.factor, peer_games=e.peer_games, peer_rows=e.peer_rows, eligible_peer_rows=e.eligible,
                                target_prior_games=e.prior_games, denominator=EXPOSURES[cat][0],
                                source_issued_at=board["generated_at"], input_scope=scope if state is v0 else "native-only",
                                status="exploratory" if e.factor is not None else "insufficient support"))
    return {"rows": out, "source_issue": board["generated_at"], "current_targets": len(seen),
            "verified_int_zeros": zeros, "primary_input_scope": scope, "pregame_events": len(allowed)}


def omit_one_game_range(state, opponent, position, category, target_rate):
    """Conditional-factor sensitivity over eligible leave-one-peer-game-out replays.

    A range requires every one-game deletion to leave a qualified estimate.
    This descriptive range conditions on the historical peer cohort and prior
    rates. It measures sensitivity to individual peer games.
    """
    by_game = defaultdict(lambda: [0, 0, 0.0, 0.0])
    for peer in state.comparable_rows(opponent, position, category, target_rate):
        group = by_game[peer.event]
        group[0] += 1
        if peer.observed is not None and peer.workload is not None and peer.workload > 0:
            group[1] += 1
            group[2] += peer.observed
            group[3] += peer.prior_rate * peer.workload
    total = [sum(x[i] for x in by_game.values()) for i in range(4)]
    usable_game_count = sum(x[1] > 0 for x in by_game.values())
    factors = []
    for eligible, known, measured, expected in by_game.values():
        n = usable_game_count - (known > 0)
        remain_expected = total[3] - expected
        if n < 3 or remain_expected <= 0:
            return None, None
        if state.primary and total[1] - known < .8 * (total[0] - eligible):
            return None, None
        ratio = (total[2] - measured) / remain_expected
        val = max(.75, min(1.25, 1 + (ratio - 1) * n / (n + 8)))
        factors.append(round(val, 3) if state.primary else math.floor(val * 1000 + .5) / 1000)
    return (min(factors), max(factors)) if factors else (None, None)
