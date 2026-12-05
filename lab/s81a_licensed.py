"""Reconcile archived PropLine PrizePicks opening and closing observations with NFL events."""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from decimal import Decimal
import gzip
import json
import re
from pathlib import Path
from zoneinfo import ZoneInfo

from .s81a_sources import sha
from .selection_policy import encoded
from .sources import immutable_write

CSV_SHA = "e6694d240553b221806c6f9c8cd655997699017a3b4a8c0b3a91f07ea77396c2"
HF_REF = "f37857bfdc67ac4e3ecb2851eb274aee7601057d"
FIELDS = (
    "event_id",
    "commence_time",
    "home_team",
    "away_team",
    "home_score",
    "away_score",
    "market",
    "bookmaker",
    "player_name",
    "player_id",
    "outcome_id",
    "outcome_name",
    "dfs_odds_type",
    "line",
    "opening_at",
    "opening_point",
    "closing_at",
    "closing_point",
    "actual_value",
    "resolution",
    "resolved_at",
)
CATS = {
    "player_pass_yds": "pass_yd",
    "player_rush_yds": "rush_yd",
    "player_receptions": "rec",
    "player_reception_yds": "rec_yd",
}
STAT = {
    "pass_yd": "passing_yards",
    "rush_yd": "rushing_yards",
    "rec": "receptions",
    "rec_yd": "receiving_yards",
}
# Source team labels end in a nickname that uniquely identifies the 32 current franchises.
NICK = dict(
    zip(
        "Cardinals Falcons Ravens Bills Panthers Bears Bengals Browns Cowboys Broncos Lions Packers Texans Colts Jaguars Chiefs Raiders Chargers Rams Dolphins Vikings Patriots Saints Giants Jets Eagles Steelers 49ers Seahawks Buccaneers Titans Commanders".split(),
        "ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LV LAC LA MIA MIN NE NO NYG NYJ PHI PIT SF SEA TB TEN WAS".split(),
        strict=True,
    )
)
TZ = ZoneInfo("America/New_York")


def now(text):
    return datetime.fromisoformat(text)


def proj_write(path, value):
    immutable_write(path, gzip.compress(encoded(value), mtime=0))


def table(path):
    with gzip.open(path, "rt") as f:
        return list(csv.DictReader(f))


def extract(evidence):
    p = evidence / "section81a/archive-check"
    f = p / "nfl_graded_props_14d.csv"
    if sha(f.read_bytes()) != CSV_SHA:
        raise ValueError("Licensed release changed")
    kaggle = json.loads((p / "kaggle-dataset.metadata").read_bytes())
    hf = json.loads((p / "hf-propline.metadata").read_bytes())
    k = json.loads((p / "prop-source-download.json").read_bytes())
    h = json.loads((p / "hf-source-download.json").read_bytes())
    if (
        k["sha256"] != h["sha256"]
        or h["sha256"] != CSV_SHA
        or hf["sha"] != HF_REF
        or hf["cardData"]["license"] != "cc-by-4.0"
        or kaggle["currentVersionNumber"] != 1
        or "CC BY 4.0" not in kaggle["licenseName"]
    ):
        raise ValueError("Source edition or reuse terms changed")
    with f.open() as fp:
        selected = []
        books = Counter()
        for r in csv.DictReader(fp):
            books[r["bookmaker"]] += 1
            if r["bookmaker"] == "prizepicks":
                selected.append([r[k] for k in FIELDS])
    sourcepaths = [
        evidence / "external" / s
        for s in (
            "games.csv.gz",
            "roster_weekly_2026.csv.gz",
            "stats_player_week_2026.csv.gz",
        )
    ]
    compiled = evidence / "ranking-supplement/2026/inputs.json.gz"
    games = {}
    for r in table(sourcepaths[0]):
        if (
            r["season"] != "2026"
            or r["game_type"] != "REG"
            or r["week"] not in ("2", "3")
        ):
            continue
        games[r["game_id"]] = {
            k: r[k]
            for k in (
                "home_team",
                "away_team",
                "home_score",
                "away_score",
                "week",
                "gameday",
                "gametime",
            )
        }
    relevant = set(
        x[FIELDS.index("player_id")].removeprefix("espn:") for x in selected
    ) - {""}
    rosters = [
        {
            k: r[k]
            for k in ("week", "team", "gsis_id", "espn_id", "position", "full_name")
        }
        for r in table(sourcepaths[1])
        if r["week"] in ("2", "3")
        and r["game_type"] == "REG"
        and r["espn_id"] in relevant
    ]
    athletes = {r["gsis_id"] for r in rosters}
    boxes = {
        (r["game_id"], r["player_id"]): r
        for r in table(sourcepaths[2])
        if r["game_id"] in games
    }
    finals = []
    filedata = json.loads(gzip.decompress(compiled.read_bytes()))
    for r in filedata["period_player_games"]:
        identity = (r["event"], r["gsis_id"])
        if identity[0] not in games or identity[1] not in athletes:
            continue
        bx = boxes.get(identity)
        full = r["periods"]["FULL"]
        finals.append(
            dict(
                event=identity[0],
                athlete=identity[1],
                team=r["team"],
                opponent=r["opponent"],
                position=r["position"],
                offense_snaps=r["offense_snaps"],
                period={k: full[k] for k in STAT},
                weekly={k: bx[v] for k, v in STAT.items()} if bx else None,
            )
        )
    obj = dict(
        source=dict(
            kaggle=k,
            huggingface=h,
            huggingface_revision=hf["sha"],
            huggingface_release=hf["lastModified"],
            kaggle_release=kaggle["lastUpdated"],
            kaggle_version=kaggle["currentVersionNumber"],
            license=kaggle["licenseName"],
        ),
        canonical_sha256={
            f.name: sha(f.read_bytes()) for f in sourcepaths + [compiled]
        },
        books=dict(books),
        fields=list(FIELDS),
        rows=selected,
        games=games,
        roles=rosters,
        finals=finals,
    )
    proj_write(p / "licensed-input.json.gz", obj)


def qualify(p):
    if p["fields"] != list(FIELDS):
        raise ValueError("Unexpected source schema")
    games = p["games"]
    key_to_game = {
        (r["home_team"], r["away_team"], r["gameday"]): g for g, r in games.items()
    }
    roles = defaultdict(list)
    for r in p["roles"]:
        roles[int(r["week"]), r["espn_id"]].append(r)
    final = {(r["event"], r["athlete"]): r for r in p["finals"]}
    counts = Counter()
    variants = Counter()
    markets = Counter()
    weeks = Counter()
    denied = Counter()
    source_games = {}
    cases = defaultdict(list)
    support = {}
    raw_ids = set()
    relations = set()
    for fields in p["rows"]:
        r = dict(zip(FIELDS, fields, strict=True))
        rid = r["outcome_id"]
        if rid in raw_ids or r["bookmaker"] != "prizepicks" or r["market"] not in CATS:
            raise ValueError("Duplicate ID or incorrect source market")
        raw_ids.add(rid)
        side = {"Over": "over", "Under": "under"}[r["outcome_name"]]
        variant = r["dfs_odds_type"]
        if variant not in ("standard", "goblin", "demon"):
            raise ValueError("Unknown variant")
        market = r["market"]
        category = CATS[market]
        markets[category] += 1
        variants[variant] += 1
        home = NICK[r["home_team"].split()[-1]]
        away = NICK[r["away_team"].split()[-1]]
        day = now(r["commence_time"]).astimezone(TZ).date().isoformat()
        game = key_to_game.get((home, away, day))
        if not game:
            denied["unbound_event"] += 1
            continue
        if source_games.setdefault(r["event_id"], game) != game:
            raise ValueError("Conflicting source event identity")
        g = games[game]
        week = int(g["week"])
        weeks[week] += 1
        if (g["home_score"], g["away_score"]) != (r["home_score"], r["away_score"]):
            raise ValueError("Game's final score conflicts")
        scheduled = (
            now(g["gameday"] + "T" + g["gametime"])
            .replace(tzinfo=TZ)
            .astimezone(timezone.utc)
        )
        if abs((now(r["commence_time"]) - scheduled).total_seconds()) > 1800:
            raise ValueError("Supplier and official kickoff conflict")
        player = r["player_id"]
        if not player:
            denied["missing_source_player_id"] += 1
            continue
        if not player.startswith("espn:"):
            raise ValueError("Unqualified player namespace")
        possible = [v for v in roles[week, player[5:]] if v["team"] in (home, away)]
        if len(possible) != 1:
            denied["unbound_event_role"] += 1
            continue
        role = possible[0]

        def normalized_name(name):
            base = re.sub(r" (Jr\.?|Sr\.?|II|III|IV|V)$", "", name, flags=re.I)
            return re.sub("[^a-z]", "", base.lower())

        if normalized_name(role["full_name"]) != normalized_name(r["player_name"]):
            denied["conflicting_source_player_name"] += 1
            continue
        athlete = role["gsis_id"]
        team = role["team"]
        opp = away if team == home else home
        outcome = final.get((game, athlete))
        actual = None
        reason = "missing qualified offensive appearance"
        if (
            outcome
            and outcome["offense_snaps"] is not None
            and outcome["offense_snaps"] > 0
        ):
            if tuple(
                "LA" if t == "LAR" else t
                for t in (outcome["team"], outcome["opponent"])
            ) != (team, opp):
                raise ValueError("Final team-role conflict")
            if outcome["period"][category] is not None:
                value = Decimal(str(outcome["period"][category]))
                weekly = outcome["weekly"]
                if (
                    weekly
                    and weekly[category] not in ("", None)
                    and Decimal(weekly[category]) != value
                ):
                    reason = "conflicting independent outcome revisions"
                else:
                    actual = int(value)
                    reason = (
                        "credited full-game total on qualified offensive appearance"
                    )
        for kind in ("opening", "closing"):
            point = r[kind + "_point"]
            qt = r[kind + "_at"]
            if point == "" or qt == "":
                counts["missing_clock_or_line_" + kind] += 1
                continue
            dt = now(qt)
            if dt.tzinfo is None:
                raise ValueError("Naive quote clock")
            if dt >= scheduled:
                counts["late_" + kind] += 1
                continue
            line = Decimal(point)
            if not line.is_finite():
                raise ValueError("Nonfinite line")
            if (
                r["opening_at"]
                and r["closing_at"]
                and now(r["opening_at"]) > now(r["closing_at"])
            ):
                counts["reversed_vendor_clock_" + kind] += 1
                continue
            if r["actual_value"] != "" and actual is not None:
                relations.add(
                    (game, athlete, category, Decimal(r["actual_value"]) == actual)
                )
            key = (
                game,
                athlete,
                category,
                side,
                variant,
                str(line.normalize()) if line else "0",
                dt.isoformat(),
            )
            cases[key].append((kind, rid))
            support[key] = dict(
                event=game,
                week=week,
                athlete=athlete,
                espn_player=player[5:],
                team=team,
                opponent=opp,
                position=role["position"],
                market=market,
                category=category,
                period="full-game statistical",
                side=side,
                variant=variant,
                line=format(line, "f"),
                quote_at=dt.isoformat(),
                scheduled_kickoff=scheduled.isoformat(),
                actual=actual,
                statistical_source=reason,
                eligible_for_primary=variant == "standard",
                source_event=r["event_id"],
            )
    normalized = []
    for key, versions in sorted(cases.items()):
        by_kind = {
            k: sorted({rid for kind, rid in versions if kind == k})
            for k in sorted({kind for kind, _ in versions})
        }
        normalized.append(
            dict(
                **support[key],
                origin_kind=list(by_kind),
                ids=sorted({rid for kind, rid in versions}),
                ids_by_origin=by_kind,
            )
        )
    by_market = []
    for c in sorted(STAT):
        rows = [r for r in normalized if r["category"] == c]
        by_market.append(
            dict(
                category=c,
                raw_sides=markets[c],
                observations=len(rows),
                standard=sum(r["variant"] == "standard" for r in rows),
                active_known=sum(r["actual"] is not None for r in rows),
                distinct_player_games=len({(r["athlete"], r["event"]) for r in rows}),
            )
        )
    pair = defaultdict(set)
    for r in normalized:
        if r["variant"] == "standard":
            pair[r["event"], r["athlete"], r["category"], r["line"], r["quote_at"]].add(
                r["side"]
            )
    eligible = [k for k, v in pair.items() if v == {"over", "under"}]
    return normalized, dict(
        raw_rows=len(raw_ids),
        supplier_events=len(source_games),
        independent_games=len(set(source_games.values())),
        weeks=dict(weeks),
        markets=by_market,
        raw_variant_rows=dict(variants),
        denied=dict(denied),
        version_exclusions=dict(counts),
        deduplicated_observations=len(normalized),
        distinct_athletes=len({r["athlete"] for r in normalized}),
        qualified_statistical_player_games=len(
            {(r["athlete"], r["event"]) for r in normalized if r["actual"] is not None}
        ),
        two_side_same_instant_standard_terms=len(eligible),
        two_side_same_instant_player_game_categories=len({k[:3] for k in eligible}),
        vendor_outcome_agreement=sum(v for *_, v in relations),
        vendor_outcome_disagreement=sum(not v for *_, v in relations),
        source_rows_all_books=sum(p["books"].values()),
        books=len(p["books"]),
        native_projection_ids=0,
        venue_settlements=0,
        notes="Counts describe recovered third-party side, tier, threshold and observation time. Amounts on the undated row line are excluded. Opening and closing are captured observations; intervening changes, withdrawals and continuous side availability are unknown. Preseason, in-game and post-scheduled-kickoff prices cannot enter. Official statistical finals and PropLine grades have distinct authorities.",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("extract", "replay"))
    parser.add_argument("evidence", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    d = args.evidence / "section81a/archive-check"
    if args.action == "extract":
        extract(args.evidence)
    source = json.loads(gzip.decompress((d / "licensed-input.json.gz").read_bytes()))
    if (
        source["source"]["kaggle"]["sha256"] != CSV_SHA
        or source["source"]["huggingface"]["sha256"] != CSV_SHA
    ):
        raise ValueError("Released sources disagree")
    terms, result = qualify(source)
    packed = gzip.compress(encoded(terms), mtime=0)
    if args.action == "extract":
        immutable_write(d / "qualified-terms.json.gz", packed)
    elif (d / "qualified-terms.json.gz").exists() and encoded(terms) != gzip.decompress(
        (d / "qualified-terms.json.gz").read_bytes()
    ):
        raise ValueError("Archived terms changed")
    doc = dict(
        schema="s81a-licensed-retrospective-offers/1",
        source="PropLine, Graded Player Props: MLB + NFL, 23 Sportsbooks, version 1. CC BY 4.0. Filtered and reconciled by the Lab.",
        publisher="PropLine",
        source_catalog="https://www.kaggle.com/datasets/andyt338/graded-player-props-mlb-nfl-23-sportsbooks",
        license_url="https://creativecommons.org/licenses/by/4.0/",
        modifications="Filtered to NFL PrizePicks, deduplicated time-stamped opening/closing snapshots, matched historical rosters, games and credited totals, and published aggregate counts.",
        release=source["source"],
        canonical_source_sha256=source["canonical_sha256"],
        cohort=result,
        observation_qualification="The Sep 29 publication follows the target games. The supplier opening/closing timestamps are historical observations. They are not independent pregame Lab persistence, native PrizePicks IDs, unbroken quote intervals or settlement receipts.",
        normalized_terms_sha256=sha(encoded(terms)),
        private_replay_input_sha256=sha((d / "licensed-input.json.gz").read_bytes()),
    )
    args.report.write_bytes(encoded(doc))


if __name__ == "__main__":
    main()
