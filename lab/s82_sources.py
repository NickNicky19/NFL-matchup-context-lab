"""Bind the free Oct 19–25 The Odds Gap sample to contemporaneous rosters and NFL games.

The publisher's anchor date is the UTC kickoff date in this edition. Its separate
Trends identity table uses Eastern game dates. Never use a result to choose a game.
"""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from decimal import Decimal
import gzip
import hashlib
import json
from pathlib import Path
import re
import unicodedata

from .s81a_licensed import NICK, TZ
from .s82_prop import dump_rows
from .selection_policy import encoded

ANCHORS = "e55e0d547e318a7614311abc6cd50f2f9a6ae5604255056a39ddccc26c3e07e7"
TRENDS = "ca3936d4675d1d96e4ed3ac8907e80802e12087336781b18be6a23b8cb45846b"
MARKETS = {
    "player_pass_yds": "pass_yd",
    "player_pass_tds": "pass_td",
    "player_pass_completions": "pass_cmp",
    "player_pass_attempts": "pass_att",
    "player_pass_interceptions": "pass_int",
    "player_reception_yds": "rec_yd",
    "player_receptions": "rec",
    "player_rush_yds": "rush_yd",
    "player_rush_attempts": "rush_att",
    "player_rush_reception_yds": "rush_rec_yd",
    "player_pass_longest_completion": "longest_completion",
    "player_rush_longest": "longest_rush",
    "player_reception_longest": "longest_reception",
    "player_anytime_td": "anytime_td",
}
EXCHANGES = {"kalshi", "polymarket_us", "novig", "prophetx"}


def source_rows(path, expected=None):
    if expected:
        with gzip.open(path, "rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(f"Unknown publisher edition {path.name}")
    with gzip.open(path, "rt", newline="") as stream:
        yield from csv.DictReader(stream)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def norm(text):
    return re.sub("[^a-z0-9]", "", unicodedata.normalize("NFKD", text).lower())


def roster_names(row):
    return {
        norm(row["full_name"]),
        norm(row["first_name"] + " " + row["last_name"]),
        norm(row["football_name"] + " " + row["last_name"]),
    }


def project(schedule, roster):
    games = {}
    for r in source_rows(schedule):
        if (
            r["season"] == "2026"
            and r["game_type"] == "REG"
            and 6 <= int(r["week"]) <= 7
        ):
            kick = datetime.fromisoformat(r["gameday"] + "T" + r["gametime"]).replace(
                tzinfo=TZ
            )
            games[r["espn"]] = dict(
                game=r["game_id"],
                week=int(r["week"]),
                home=r["home_team"],
                away=r["away_team"],
                kickoff=kick.astimezone(timezone.utc).isoformat(),
            )
    people = [
        {
            k: r[k]
            for k in (
                "gsis_id",
                "espn_id",
                "full_name",
                "first_name",
                "last_name",
                "football_name",
                "position",
                "team",
                "week",
            )
        }
        for r in source_rows(roster)
        if r["game_type"] == "REG"
        and r["season"] == "2026"
        and r["week"] in {"6", "7"}
        and r["gsis_id"]
        and r["espn_id"]
    ]
    return dict(
        schedule_sha256=sha(schedule),
        roster_sha256=sha(roster),
        games=games,
        people=people,
    )


def identity_index(inputs, trends):
    dates = defaultdict(list)
    for espn, game in inputs["games"].items():
        for person in inputs["people"]:
            if int(person["week"]) != game["week"] or person["team"] not in (
                game["home"],
                game["away"],
            ):
                continue
            for name in roster_names(person):
                dates[game["kickoff"][:10], name].append((espn, game, person))
    assertions = defaultdict(set)
    for r in trends:
        # Read identity columns only. The final/stat/result/graded_at fields cannot enter eligibility.
        espn = r["espn_game_id"]
        game = inputs["games"].get(espn)
        if not game:
            continue
        team, opp = [NICK.get(r[k].split()[-1]) for k in ("team", "opponent")]
        if (
            r["league"] != "nfl"
            or game["week"] != int(r["week"])
            or set((team, opp)) != {game["home"], game["away"]}
        ):
            raise ValueError("Inconsistent Trends source event identity")
        if datetime.fromisoformat(game["kickoff"]).astimezone(
            TZ
        ).date().isoformat() != r["game_date"] or r["home_away"] != (
            "home" if game["home"] == team else "away"
        ):
            raise ValueError("Inconsistent Trends source side or local game date")
        assertions[game["kickoff"][:10], r["player_id"]].add(
            (espn, team, opp, norm(r["player"]))
        )
    return dates, assertions


def bind(r, dates, assertions):
    if not r["player_id"].startswith("nfl:") or norm(r["player_id"][4:]) != norm(
        r["player"]
    ):
        return None, "source_slug_name_mismatch"
    ids = dates.get((r["game_date"], norm(r["player"])), [])
    if len(ids) != 1:
        return None, "unresolved_or_ambiguous_roster_event"
    espn, game, p = ids[0]
    team = p["team"]
    opp = game["away"] if team == game["home"] else game["home"]
    anchors = assertions.get((r["game_date"], r["player_id"]), set())
    if anchors and anchors != {(espn, team, opp, norm(r["player"]))}:
        return None, "conflicting_publisher_event"
    # Without independent supplier team/event evidence, a date-only name inferred from a roster
    # remains an identity candidate. A graded box is not required for OFFICIAL positives.
    if not anchors:
        return None, "no_corresponding_source_team_game_identity"
    if r["game_id"]:
        raise ValueError(
            "New source variant with native game ID requires explicit reconciliation"
        )
    if not r["best_book"] or not r["best_odds"]:
        return None, "unattributed_book_or_price"
    if not re.fullmatch(r"[+-]?\d+", r["best_odds"]) or abs(int(r["best_odds"])) < 100:
        return None, "invalid_price_format"
    tick = datetime.fromisoformat(r["ts"])
    if tick.utcoffset() is None or tick >= datetime.fromisoformat(game["kickoff"]):
        return None, "missing_zone_or_nonpregame_tick"
    if r["anchor"] not in {"t1", "t6", "close", "first_seen"}:
        raise ValueError("Unrecognized anchor")
    if r["market"] not in MARKETS:
        return None, "market_outside_registered_statistical_contracts"
    market = MARKETS[r["market"]]
    pos = p["position"]
    if market.startswith("pass") or market == "longest_completion":
        allowed = {"QB"}
    elif market == "longest_reception":
        allowed = {"RB", "WR", "TE"}
    elif market == "longest_rush":
        allowed = {"RB", "QB"}
    else:
        allowed = {"QB", "RB", "WR", "TE"}
    if pos not in allowed:
        return None, "outside_resolved_role_contract"
    line = Decimal(r["line"])
    if not line.is_finite():
        raise ValueError("Nonfinite line")
    return dict(
        source="The Odds Gap",
        season=2026,
        week=game["week"],
        book=r["best_book"],
        athlete=p["gsis_id"],
        espn_player=p["espn_id"],
        position=pos,
        event=game["game"],
        team=team,
        opponent=opp,
        publisher_player=r["player_id"],
        espn_game=espn,
        source_native_game_id=None,
        category=market,
        period="full-game statistical",
        side="over",
        line=format(line, "f"),
        variant="scorer-yes-only"
        if market == "anytime_td"
        else "best-over-main-status-unreported",
        quote_at=tick.astimezone(timezone.utc).isoformat(),
        scheduled_kickoff=game["kickoff"],
        origin_kind=r["anchor"],
        source_sha256=ANCHORS,
        price_american=int(r["best_odds"]),
        exchange=r["best_book"] in EXCHANGES,
        venue_settlement=None,
    ), None


def run(folder, public):
    inputs = json.loads(
        gzip.decompress((folder / "schedule-roster.json.gz").read_bytes())
    )
    dates, checks = identity_index(
        inputs, source_rows(folder / "gap-identities.body.gz", TRENDS)
    )
    counts = Counter()
    raw_markets = Counter()
    missing = Counter()
    rows = []
    versions = defaultdict(list)
    by_source = defaultdict(Counter)
    for number, r in enumerate(
        source_rows(folder / "gap-nfl.body.gz", ANCHORS), start=2
    ):
        counts["all_sports_source_rows"] += 1
        if not r["player_id"].startswith("nfl:"):
            continue
        counts["NFL_raw_anchors"] += 1
        raw_markets[r["market"]] += 1
        counts["NFL_missing_native_game_id"] += not r["game_id"]
        row, reason = bind(r, dates, checks)
        if reason:
            missing[reason] += 1
            continue
        counts["matched_source_anchor_rows"] += 1
        payload = {k: v for k, v in row.items() if k != "origin_kind"}
        versions[encoded(payload)].append((row["origin_kind"], number))
    for payload, ids in sorted(versions.items()):
        row = json.loads(payload)
        row["origin_kind"] = "+".join(sorted({x[0] for x in ids}))
        row["ids"] = [f"{ANCHORS}:{x[1]}" for x in sorted(ids)]
        rows.append(row)
        by_source[
            row["season"], row["week"], row["book"], row["category"], row["period"]
        ]["observations"] += 1
    dump_rows(folder / "odds-gap-terms.ndjson.gz", rows)
    grouped = defaultdict(list)
    for r in rows:
        grouped[(r["season"], r["week"], r["book"], r["category"], r["period"])].append(
            r
        )

    def summary(rs):
        return {
            "observations": len(rs),
            "distinct_terms": len(
                {
                    (
                        r["event"],
                        r["athlete"],
                        r["category"],
                        r["period"],
                        r["book"],
                        r["side"],
                        r["line"],
                    )
                    for r in rs
                }
            ),
            "athletes": len({r["athlete"] for r in rs}),
            "games": len({r["event"] for r in rs}),
            "weeks": sorted({r["week"] for r in rs}),
            "observed_under_prices": 0,
            "simultaneous_price_pairs": 0,
        }

    data = dict(
        schema="s82-secondary-source-anchor-qualification/1",
        publisher="The Odds Gap",
        credit_url="https://theoddsgap.com/data",
        edition_sha256=ANCHORS,
        corroborating_identity_edition_sha256=TRENDS,
        schedule_sha256=inputs["schedule_sha256"],
        roster_sha256=inputs["roster_sha256"],
        raw_stage=counts,
        raw_nfl_markets=raw_markets,
        exclusion_funnel=missing,
        qualified=summary(rows),
        commitment=sha(folder / "odds-gap-terms.ndjson.gz"),
        matrix=[
            dict(season=s, week=w, book=b, category=c, period=p, **summary(rs))
            for (s, w, b, c, p), rs in sorted(grouped.items())
        ],
        scope="Free single-week sportsbook/exchange anchors, one attributed Over or scorer Yes per quote. "
        "Attribution requires a separate publisher event assertion, NFL schedule, numeric roster IDs and compatible position. "
        "This complete-case corroboration may favor documented players; no unseen cases count as errors or zeros. "
        "The publisher anchor player ID is a name slug, never a native league athlete ID. "
        "Whole-game season markets only. Main/alternate, historical action/settlement, availability between anchors, and total market size unknown. "
        "No original Lab forecasts, PrizePicks quotes, opposite-side availability, or same-book no-vig pairs. "
        "No publisher raw quote files are licensed for republication.",
    )
    public.parent.mkdir(parents=True, exist_ok=True)
    public.write_bytes(encoded(data))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("public", type=Path)
    parser.add_argument(
        "--project-from", type=Path, help="Existing nflverse external evidence folder"
    )
    args = parser.parse_args()
    if args.project_from:
        obj = project(
            args.project_from / "games.csv.gz",
            args.project_from / "roster_weekly_2026.csv.gz",
        )
        (args.folder / "schedule-roster.json.gz").write_bytes(
            gzip.compress(encoded(obj), mtime=0)
        )
    run(args.folder, args.public)
