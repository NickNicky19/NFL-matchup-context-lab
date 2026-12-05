"""Normalize source-versioned PropLine observations without opening any outcome fields."""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from decimal import Decimal
from functools import lru_cache
import gzip
import hashlib
import json
from pathlib import Path
import re

from .s81a_licensed import CATS, CSV_SHA, NICK, TZ
from .s82_prop_inputs import digest
from .selection_policy import encoded

SPORTSBOOKS = frozenset(
    "betmgm betonlineag betrivers betway bovada draftkings fanatics fanduel hardrock lowvig pinnacle".split()
)
PICKEM = frozenset("dabble parlayplay sleeper underdog".split())
EXCHANGES = frozenset("kalshi novig polymarket_us prophetx".split())
NAMES = {
    "pass_yd": "Passing Yards",
    "rec_yd": "Receiving Yards",
    "rec": "Receptions",
    "rush_yd": "Rushing Yards",
}
PERIOD = "full-game statistical"
FLAGS = ("opening", "closing")


def venue(book):
    if book in SPORTSBOOKS:
        return "conventional sportsbook"
    if book in PICKEM:
        return "pick'em"
    if book in EXCHANGES:
        return "event market/exchange"
    return "other venue - price and tier contract unqualified"


@lru_cache(maxsize=4096)
def name(text):
    simple = re.sub(r" (Jr\.?|Sr\.?|II|III|IV|V)$", "", text, flags=re.I)
    return re.sub("[^a-z]", "", simple.lower())


@lru_cache(maxsize=131072)
def utc(text):
    parsed = datetime.fromisoformat(text)
    if parsed.utcoffset() is None:
        raise ValueError("Unzoned source clock")
    return parsed.astimezone(timezone.utc)


@lru_cache(maxsize=16384)
def number(s):
    val = Decimal(s)
    if not val.is_finite():
        raise ValueError("Nonfinite numeric source field")
    return format(val.normalize(), "f")


class Identities:
    def __init__(self, obj):
        self.by_event = {}
        for key, g in obj["games"].items():
            schedule = (
                datetime.fromisoformat(g["gameday"] + "T" + g["gametime"])
                .replace(tzinfo=TZ)
                .astimezone(timezone.utc)
            )
            self.by_event[g["home_team"], g["away_team"], g["gameday"]] = (
                key,
                int(g["week"]),
                schedule,
            )
        self.roles = defaultdict(list)
        for r in obj["roles"]:
            self.roles[int(r["week"]), r["espn_id"]].append(r)

    @lru_cache(maxsize=32768)
    def resolve(self, home, away, kickoff, player_id, player_name):
        teams = (NICK.get(home.split()[-1]), NICK.get(away.split()[-1]))
        day = utc(kickoff).astimezone(TZ).date().isoformat()
        game = self.by_event.get((*teams, day))
        if not game:
            return None, "unbound_event", None
        event, week, schedule = game
        if abs((utc(kickoff) - schedule).total_seconds()) > 1800:
            return None, "conflicting_kickoff", week
        if not re.fullmatch("espn:[0-9]+", player_id):
            return None, "missing_or_invalid_source_player_id", week
        options = [r for r in self.roles[week, player_id[5:]] if r["team"] in teams]
        if len(options) != 1:
            return None, "unbound_or_ambiguous_event_role", week
        role = options[0]
        affixed = re.fullmatch(r"(.*) \(([A-Z0-9]{2,4})\)", player_name)
        if affixed:
            raw_team = affixed[2]
            if {"LAR": "LA", "NOR": "NO", "WSH": "WAS"}.get(raw_team, raw_team) != role[
                "team"
            ]:
                return None, "conflicting_source_player_team_suffix", week
            player_name = affixed[1]
        if name(player_name) not in {
            name(n) for n in [role["full_name"], *role.get("authenticated_names", [])]
        }:
            return None, "conflicting_source_player_name", week
        team = role["team"]
        return (
            (
                event,
                week,
                schedule,
                role["gsis_id"],
                team,
                teams[1] if team == teams[0] else teams[0],
                role["position"],
                role["espn_id"],
            ),
            None,
            week,
        )


@lru_cache(maxsize=1024)
def classify(label, cat, tier):
    if tier:
        return None
    if label in ("Over", "Under"):
        return "over-under", label.lower(), None
    m = re.fullmatch(r"([0-9]+)\+ " + NAMES[cat], label)
    return ("milestone", "at_least", str(int(m.group(1)))) if m else None


def quote(r, phase, scheduled, fixed_point):
    clock = r[phase + "_at"]
    if not clock:
        return None, "missing_phase_clock"
    when = utc(clock)
    if when >= scheduled:
        return None, "at_or_after_kickoff"
    if (
        r["opening_at"]
        and r["closing_at"]
        and utc(r["opening_at"]) > utc(r["closing_at"])
    ):
        return None, "opening_after_closing"
    raw = r[phase + "_point"]
    if not raw and fixed_point is None:
        return None, "missing_phase_line"
    if raw and fixed_point is not None and Decimal(raw) != Decimal(fixed_point):
        return None, "inclusive_line_conflict"
    point = number(raw) if raw else fixed_point
    return (point, when.isoformat(), r[phase + "_price"]), None


def price(versions, book):
    if book not in SPORTSBOOKS:
        return None, "unqualified_venue"
    source = {v[2] for v in versions}
    if "" in source:
        return None, "missing_phase_price"
    if len(source) != 1:
        return None, "conflicting_phase_prices"
    s = source.pop()
    if not re.fullmatch("[+-]?[0-9]+", s) or abs(int(s)) < 100:
        return None, "invalid_american_price"
    return int(s), "qualified_source_phase_price"


def read(p):
    with gzip.open(p, "rt") as f:
        return json.load(f)


def raw_rows(p):
    with gzip.open(p, "rt") as f:
        yield from csv.DictReader(f)


def dump_rows(path, rows):
    with (
        path.open("wb") as target,
        gzip.GzipFile(
            filename="", mode="wb", fileobj=target, mtime=0, compresslevel=6
        ) as g,
    ):
        for row in rows:
            g.write(encoded(row))


def normalized(folder, public):
    lock = json.loads((folder / "source-lock.json").read_bytes())
    for nm in (
        "identities.json.gz",
        "nfl-v1.csv.gz",
        "previous-pinnacle.json.gz",
        "previous-prizepicks.json.gz",
    ):
        if lock["private_inputs"][nm] != digest(folder / nm):
            raise ValueError("Source evidence mismatch: " + nm)
    with gzip.open(folder / "nfl-v1.csv.gz", "rb") as g:
        if hashlib.file_digest(g, "sha256").hexdigest() != CSV_SHA:
            raise ValueError("Corrupt original source")
    ident = Identities(read(folder / "identities.json.gz"))
    totals = Counter()
    by_cell = defaultdict(Counter)
    per_book = defaultdict(Counter)
    rows_by_id = set()
    cases = {}
    grouped = defaultdict(list)
    source_events = {}
    for r in raw_rows(folder / "nfl-v1.csv.gz"):
        book, rid = r["bookmaker"], r["outcome_id"]
        if not rid or rid in rows_by_id or r["sport_key"] != "football_nfl":
            raise ValueError("Missing or repeated release ID, or incorrect sport")
        rows_by_id.add(rid)
        if book == "prizepicks":
            totals["previous_prizepicks_rows_skipped"] += 1
            continue
        cat = CATS[r["market"]]
        subject, reason, week = ident.resolve(
            r["home_team"],
            r["away_team"],
            r["commence_time"],
            r["player_id"],
            r["player_name"],
        )
        scopes = (totals, per_book[book], by_cell[book, week, cat])

        def count(label):
            for scope in scopes:
                scope[label] += 1

        count("raw_rows")
        if reason:
            count(reason)
            continue
        event, week, kickoff, athlete, team, opponent, pos, espn = subject
        if source_events.setdefault(r["event_id"], event) != event:
            raise ValueError("Nonunique source game")
        ck = (event, athlete, cat)
        info = (week, kickoff.isoformat(), team, opponent, pos, espn, r["event_id"])
        if cases.setdefault(ck, info) != info:
            raise ValueError("Nonunique source role")
        grouping = classify(r["outcome_name"], cat, r["dfs_odds_type"])
        if not grouping:
            count("unqualified_side_or_variant")
            continue
        variant, side, fixed = grouping
        count("rows_" + variant)
        n = 0
        for phase in FLAGS:
            version, reason = quote(r, phase, kickoff, fixed)
            if reason:
                count(phase + "_" + reason)
                continue
            line, dt, quoted_price = version
            grouped[book, event, athlete, cat, variant, side, line, dt].append(
                (phase, rid, quoted_price)
            )
            count("source_" + phase + "_pregame_versions")
            n += 1
        count("rows_with_pregame_version" if n else "rows_without_pregame_version")

    previous = read(folder / "previous-pinnacle.json.gz")
    pp = read(folder / "previous-prizepicks.json.gz")
    prior_pinnacle = {
        (r["event"], r["athlete"], r["target"], number(str(r["line"])))
        for r in previous
    }
    prior_times = defaultdict(set)
    for r in previous:
        prior_times[r["event"], r["athlete"], r["target"], number(str(r["line"]))].add(
            utc(r["time"])
        )
    verified_same_clock = set()
    pp_terms = {tuple(r) for r in pp}
    prior_football = {t[:3] for t in pp_terms}
    all_football = set()
    all_terms = set()
    all_sided = set()
    pp_cross = set()
    pin_cross = set()
    cell_sets = defaultdict(lambda: defaultdict(set))
    terms_by_book = defaultdict(set)

    def records():
        for (book, event, athlete, cat, variant, side, line, when), versions in sorted(
            grouped.items()
        ):
            week, kickoff, team, opponent, pos, espn, source_event = cases[
                event, athlete, cat
            ]
            p, reason = price(versions, book)
            cell = by_cell[book, week, cat]
            unsided = (event, athlete, cat, line)
            for c in (totals, per_book[book], cell):
                c["unique_timed_observations"] += 1
                c[reason] += 1
            all_football.add((event, athlete, cat))
            full_term = (book, event, athlete, cat, variant, line)
            all_terms.add(full_term)
            all_sided.add((*full_term, side))
            terms_by_book[book].add(full_term)
            if variant == "over-under" and unsided in pp_terms:
                pp_cross.add(unsided)
            if (
                book == "pinnacle"
                and variant == "over-under"
                and unsided in prior_pinnacle
            ):
                pin_cross.add(unsided)
                if utc(when) in prior_times[unsided]:
                    verified_same_clock.add(unsided)
            cs = cell_sets[book, week, cat]
            for key, val in [
                ("athletes", athlete),
                ("games", event),
                ("athlete_game_categories", (event, athlete, cat)),
                ("unsided_terms", (event, athlete, variant, line)),
                ("sided_terms", (event, athlete, variant, line, side)),
            ]:
                cs[key].add(val)
            yield {
                "book": book,
                "kind": venue(book),
                "event": event,
                "week": week,
                "season": 2026,
                "athlete": athlete,
                "espn_player": espn,
                "team": team,
                "opponent": opponent,
                "position": pos,
                "category": cat,
                "units": "receptions" if cat == "rec" else "yards",
                "period": PERIOD,
                "side": side,
                "variant": variant,
                "line": line,
                "quote_at": when,
                "scheduled_kickoff": kickoff,
                "source_event": source_event,
                "ids": sorted({v[1] for v in versions}),
                "origin_kind": sorted({v[0] for v in versions}),
                "versions": sorted(versions),
                "price_american": p,
                "price_status": reason,
            }

    dump_rows(folder / "observations.ndjson.gz", records())
    for book in per_book:
        for week in (2, 3):
            for cat in NAMES:
                by_cell[book, week, cat]["raw_rows"] += 0
    matrix = []
    for (book, week, cat), c in sorted(by_cell.items()):
        sets = cell_sets[book, week, cat]
        matrix.append(
            dict(
                season=2026,
                week=week,
                platform=book,
                category=cat,
                period=PERIOD,
                **dict(c),
                **{
                    k: len(sets[k])
                    for k in (
                        "athletes",
                        "games",
                        "athlete_game_categories",
                        "unsided_terms",
                        "sided_terms",
                    )
                },
            )
        )
    obj = dict(
        source_sha256=CSV_SHA,
        source_edition=lock["release"],
        source_release_rows=len(rows_by_id),
        source_release_books=len(per_book) + 1,
        retained_source_newly_acquired=0,
        totals=dict(totals),
        weeks=[2, 3],
        season=2026,
        period=PERIOD,
        normalized_sha256=digest(folder / "observations.ndjson.gz"),
        source_lock_sha256=digest(folder / "source-lock.json"),
        per_book={
            k: dict(kind=venue(k), unsided_terms=len(terms_by_book[k]), **c)
            for k, c in sorted(per_book.items())
        },
        counts={
            "distinct_games": len({key[0] for key in all_football}),
            "distinct_athletes": len({key[1] for key in all_football}),
            "distinct_athlete_game_categories": len(all_football),
            "distinct_platform_terms_excluding_side_and_clock": len(all_terms),
            "distinct_platform_terms_including_side": len(all_sided),
            "athlete_game_categories_already_in_prizepicks_normalization": len(
                prior_football & all_football
            ),
            "athlete_game_categories_additional_to_prizepicks": len(
                all_football - prior_football
            ),
            "overlapping_thresholds_across_books_with_prizepicks": len(pp_cross),
            "source_scoped_quote_duplicates_with_prior_prizepicks": 0,
            "prior_pinnacle_native_offer_ids_w2_w3": len(previous),
            "prior_pinnacle_unique_unsided_terms_w2_w3": len(prior_pinnacle),
            "pinnacle_overlapping_underlying_unsided_terms": len(pin_cross),
            "prior_pinnacle_terms_with_exactly_equal_decision_and_observation_clock": len(
                verified_same_clock
            ),
            "prior_pinnacle_rows_with_observed_selectable_side": sum(
                bool(r["sides"]) for r in previous
            ),
            "minimum_new_platform_terms_beyond_prior_pinnacle": len(all_terms)
            - len(pin_cross),
        },
        coverage_matrix=matrix,
        global_completeness="unknown; the publisher gives no census of the total historical market",
        overlap_scope="Previous Pinnacle product records decision clocks without original sides, precise source observation clocks or tier confirmation. Exact observation equivalence is unverified; matching unsided underlying thresholds are counted conservatively. Previously retained unnamed Website lines cannot be assigned to a book. Other venues are separate price and selection contracts.",
        source_restrictions="Keep raw records, IDs and all cases owner-private. Public counts only. Raw source licensed CC BY 4.0; cite PropLine release and document derived transformations. Undated headline odds never receive a phase clock; no native settlement, executable pickem payout or return is established.",
    )
    public.mkdir(parents=True, exist_ok=True)
    (public / "propline.json").write_bytes(encoded(obj))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private", type=Path, required=True)
    parser.add_argument("--reports", type=Path, required=True)
    a = parser.parse_args()
    normalized(a.private, a.reports)
