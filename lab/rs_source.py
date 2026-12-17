"""Shared source qualification for official completed-game ranking updates."""

from collections import defaultdict
import hashlib
import json

from . import tactical_inputs as src
from .environment_db import start_utc
from .evaluate import instant
from .external_store import records, verify_file
from .period_stats import build as periods
from .play_grade_extended import acquire
from .tactical_credits import Ledger, num
from .tactical_ranks import position_games


class RankingLedger(Ledger):
    """Reconcile reviewed game-specific backfield roles in the official ranking source."""

    reviewed_rank_roles = None

    def position(self, game, team, player):
        position = super().position(game, team, player)
        if position != "Unknown":
            return position
        key = game, team, player
        if self.reviewed_rank_roles and key in self.reviewed_rank_roles:
            return self.reviewed_rank_roles[key]
        role = REVIEWED_BACKFIELD_ROLES.get(key)
        if role is None:
            return position
        snap = self.snaps.get(key, {})
        if (
            self.box.get(key, {}).get("position") == "RB"
            and self.roster.get((13, team, player)) == {"RB"}
            and snap.get("position") == ("HB" if role == "RB" else "FB")
            and (num(snap.get("offense_snaps")) or 0) > 0
        ):
            return role
        return position


# Event gamebooks supply the narrower designation. The same-event weekly
# box, roster identity and positive offensive snap role must still corroborate it.
REVIEWED_BACKFIELD_ROLES = {
    ("2026_13_CIN_CLE", "CIN", "00-0033526"): "RB",
    ("2026_13_CIN_CLE", "CIN", "00-0038597"): "RB",
    ("2026_13_CIN_CLE", "CIN", "00-0040208"): "RB",
    ("2026_13_SF_NYG", "NYG", "00-0033376"): "FB",
}

# Official gamebook personnel, verified against the event roster and snap feed.
# See reports/section87/ranking-role-amendment.json. Never generalize HB or FB
# to other players or weeks. This edition applies to descriptive rankings only.
RANK_ROLES_W14 = {
    ("2026_14_KC_CIN", "CIN", "00-0033526"): ("401873119", "PeriSa00", "34", "RB"),
    ("2026_14_KC_CIN", "CIN", "00-0038597"): ("401873119", "BrowCh10", "30", "RB"),
    ("2026_14_NYG_SEA", "NYG", "00-0033376"): ("401873121", "RicaPa00", "45", "FB"),
    ("2026_14_CHI_MIA", "MIA", "00-0041436"): ("401873111", "HermDJ00", "34", "FB"),
}


def rank_roles_w14(ledger, roster_rows):
    """Recover only the four reviewed conflicts on exact live corroboration."""
    depth = defaultdict(list)
    for r in roster_rows:
        if (r["season"], r["game_type"], r["week"]) == ("2026", "REG", "14"):
            depth[r["team"], r["gsis_id"]].append(
                (r["pfr_id"], r["jersey_number"], r["depth_chart_position"])
            )
    reviewed = {}
    for key, (event, pfr, jersey, role) in RANK_ROLES_W14.items():
        game, team, player = key
        g = ledger.games.get(game, {})
        snap = ledger.snaps.get(key, {})
        if (
            g.get("espn") == event
            and g.get("week") == "14"
            and g.get("gameday") == "2026-12-13"
            and (g.get("away_team"), g.get("home_team")) == tuple(game.split("_")[2:])
            and ledger.box.get(key, {}).get("position") == "RB"
            and ledger.roster.get((14, team, player)) == {"RB"}
            and depth[team, player] == [(pfr, jersey, role)]
            and snap.get("pfr_player_id") == pfr
            and snap.get("position") == ("HB" if role == "RB" else "FB")
            and (num(snap.get("offense_snaps")) or 0) > 0
        ):
            reviewed[key] = role
    return reviewed


CREDIT = "play_stats_2026.rds"
NAMES = (
    src.SCHEDULE,
    src.PLAY,
    src.SNAP,
    src.ROLE,
    src.PLAYER,
    src.TEAM,
    "players.csv.gz",
    CREDIT,
)
PERIOD_FILES = (
    "period_team_games",
    "period_player_games",
    "period_credit_plays",
    "period_position_games",
)


def canonical(data):
    return (
        json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()


def digest(data):
    return hashlib.sha256(canonical(data)).hexdigest()


def load_assets(season, cache, captured=None, directory=None):
    assets = {}
    for template in NAMES:
        name = template.replace("2026", str(season))
        if captured is None:
            spec, path = acquire(name, cache, template=template)
        else:
            spec = dict(captured[name])
            spec["updated_at"] = next(
                (
                    spec[k]
                    for k in ("updated_at", "asset_updated_at", "source_updated_at")
                    if spec.get(k)
                ),
                None,
            )
            if not spec["updated_at"]:
                raise ValueError(f"Missing original source revision clock for {name}")
            if not (
                spec["url"].endswith("/" + name)
                or spec["url"]
                == f"https://api.github.com/repos/nflverse/nflverse-data/releases/assets/{spec['asset_id']}"
            ):
                raise ValueError("Source filename or release mismatch")
            candidates = [directory / name, directory / spec["sha256"] / name]
            path = next((p for p in candidates if p.is_file()), None)
            if path is None:
                raise ValueError(f"Missing retained source {name}")
            verify_file(path, spec)
        assets[template] = spec, path
    return assets


def edition(assets, season):
    return {
        k.replace("2026", str(season)): {
            f: spec[f] for f in ("asset_id", "url", "updated_at", "bytes", "sha256")
        }
        for k, (spec, _) in assets.items()
    }


def complete_events(read, season, observed_at):
    wanted = {}
    for r in read(None, src.SCHEDULE):
        if r["season"] != str(season) or r["game_type"] != "REG":
            continue
        if any(num(r[k]) is None for k in ("home_score", "away_score")):
            continue
        gid = r["game_id"]
        kickoff = start_utc(r)
        if not kickoff or instant(kickoff) >= instant(observed_at) or gid in wanted:
            raise ValueError("Duplicate or premature official final")
        wanted[gid] = r
    if not wanted:
        raise ValueError("No eligible regular-season finals")
    play_ids = defaultdict(set)
    quarters = defaultdict(set)
    ended = set()
    for r in read(None, src.PLAY):
        gid = r["game_id"]
        if gid not in wanted:
            continue
        play = int(r["play_id"])
        if play in play_ids[gid]:
            raise ValueError("Duplicate official play identity")
        play_ids[gid].add(play)
        quarters[gid].add(int(r["qtr"]))
        if r.get("game_end") == "1" or r.get("desc", "").strip().upper() == "END GAME":
            ended.add(gid)
    if any(g not in ended or not {1, 2, 3, 4} <= quarters[g] for g in wanted):
        raise ValueError(
            "Schedule final lacks four regulation periods and official game end"
        )
    return wanted, play_ids


def prepare(assets, season, observed_at, out, *, review_rank_roles=False):
    from .rs_ranks_sources import supplemental

    def read(_, name):
        if name == src.CHART:
            return
        with records(assets[name][1], src.LOCK[name]) as rows:
            yield from rows

    if any(instant(s["updated_at"]) > instant(observed_at) for s, _ in assets.values()):
        raise ValueError("Source revision after collection clock")
    events, plays = complete_events(read, season, observed_at)
    spec, credit_file = assets[CREDIT]
    out.mkdir(parents=True, exist_ok=True)
    ledger = RankingLedger(
        out,
        credit_file,
        read=read,
        season=season,
        event_ids=set(events),
        credit_spec=spec,
    )
    if set(ledger.games) != set(events) or len(ledger.team_box) != 2 * len(events):
        raise ValueError("Incomplete official team sides")
    if any(play not in plays[game] for game, play in ledger.full_credit_keys):
        raise ValueError("Official credit is not bound to a play")
    if review_rank_roles and season == 2026:
        ledger.reviewed_rank_roles = rank_roles_w14(ledger, read(None, src.ROLE))
    groups, _ = position_games(ledger)
    quality = periods(
        out,
        out,
        out,
        ledger=ledger,
        read=read,
        group_rows=groups,
        credit_file=credit_file,
    )
    data = {k: json.loads((out / (k + ".json")).read_bytes()) for k in PERIOD_FILES}
    data.update(position_games=groups, unbound_snaps=ledger.unbound_snaps)
    data.update(supplemental(ledger))
    if ledger.reviewed_rank_roles:
        data["rank_role_amendments"] = [
            [*key, role] for key, role in sorted(ledger.reviewed_rank_roles.items())
        ]
    # Preserve the native role ruling for contracts frozen before the gamebook amendment.
    data["backfield_role_amendments"] = [
        list(key) for key, reviewed in sorted(REVIEWED_BACKFIELD_ROLES.items())
        if key[0] in ledger.games and key in ledger.snaps
        and Ledger.position(ledger, *key) == "Unknown" and ledger.position(*key) == reviewed
    ]
    # Full game schedule corrections and any explicit credit/box disagreements
    # must remain available to the target-specific qualification layers.
    data["source_quality"] = quality
    data["unfinished_targets"] = [
        list(k) for k, valid in ledger.valid.items() if not valid
    ]
    data["events"] = {
        g: {
            k: r[k]
            for k in ("game_id", "week", "home_team", "away_team", "espn", "gameday")
        }
        for g, r in sorted(events.items())
    }
    return data
