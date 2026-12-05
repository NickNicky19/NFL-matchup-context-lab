"""Witness permitted third-party page facts and replay a separately timed statistical issue."""

import argparse
import csv
import gzip
import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timezone
from fractions import Fraction
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

from .rs_extremes_offers import probabilities as maximum_probabilities
from .s77_windows import digest, gz_records
from .s81a_recovered import corpus, probabilities
from .sources import immutable_write

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports/section82"
PAGES = {
    "alvin-kamara": ("Alvin Kamara", "00-0033906", "NO"),
    "mike-washington-jr": ("Mike Washington Jr.", "00-0040878", "LV"),
}
ORDINARY = {"Rush Yards": "rush_yd", "Receiving Yards": "rec_yd"}
CURRENT = ("Market", "Tier", "Line", "Opened", "Moves", "Game (ET)")
HISTORY = ("Date", "Market", "Line", "Actual", "Result")
ET = ZoneInfo("America/New_York")


def encoded(obj):
    return (json.dumps(obj, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def stamp(value):
    clock = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if clock.tzinfo is None:
        raise ValueError("Missing timezone")
    return clock


class Tables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tables = []
        self.table = self.row = self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.table = []
        elif self.table is not None:
            if tag == "tr":
                self.row = []
            elif tag in ("td", "th") and self.row is not None:
                self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("th", "td") and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            self.tables.append(self.table)
            self.table = None


def extract(body, receipt, slug, calendar):
    source_sha = hashlib.sha256(body).hexdigest()
    if source_sha != receipt["sha256"] or len(body) != receipt["bytes"]:
        raise ValueError("Source receipt differs from observed bytes")
    if receipt["url"] != "https://prizepicksapi.com/props/nfl/" + slug:
        raise ValueError("Wrong athlete URL")
    name, player, team = PAGES[slug]
    html = body.decode()
    entries = []
    for raw in re.findall(
        r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>', html, re.S
    ):
        parsed = json.loads(raw)
        entries.extend(parsed if isinstance(parsed, list) else [parsed])
    [metadata] = [r for r in entries if r.get("@type") == "Dataset"]
    person = metadata["about"]
    if (person["name"], person["memberOf"]["name"]) != (name, team):
        raise ValueError("Unexpected athlete identity or team")
    updated = stamp(metadata["dateModified"])
    seen = stamp(receipt["observed_utc"])
    if updated > seen:
        raise ValueError("Source metadata is later than retrieval")
    tables = Tables()
    tables.feed(html)
    current, historical = [], []
    hidden = 0
    for table in tables.tables:
        if not table or tuple(table[0]) not in (CURRENT, HISTORY):
            continue
        current_table = tuple(table[0]) == CURRENT
        for raw in table[1:]:
            if (
                current_table
                and len(raw) == 1
                and re.fullmatch(r"\d+ more lines? on the board", raw[0])
            ):
                hidden += int(raw[0].split()[0])
                continue
            if len(raw) != len(table[0]):
                raise ValueError("Unexpected table width")
            if current_table:
                market, tier, line, opened, moves, game = raw
                match = re.fullmatch(r"(vs|@|at) ([A-Z]{2,3}) · (.+) ET", game)
                if not match:
                    raise ValueError("Unknown publisher game label")
                where, opponent, local = match.groups()
                candidates = []
                for g in calendar:
                    kick = stamp(g["kickoff"]).astimezone(ET)
                    label = kick.strftime("%a, %b %-d, %-I:%M %p")
                    if (g["team"], g["opponent"], g["home"], label) == (
                        team,
                        opponent,
                        where == "vs",
                        local,
                    ) and abs((kick - seen).days) < 14:
                        candidates.append(g)
                [bound] = candidates or [None]
                current.append(
                    dict(
                        market=market,
                        tier=tier,
                        threshold=line
                        if re.fullmatch(r"-?\d+(?:\.\d+)?", line)
                        else None,
                        game=bound,
                        player=player,
                        opened=opened if opened != "—" else None,
                        moves=int(moves),
                    )
                )
            else:
                event_date, market, line, actual, side = raw
                match = re.fullmatch(
                    r"(20\d\d-\d\d-\d\d) (vs|@|at) ([A-Z]{2,3})", event_date
                )
                if not match:
                    continue
                date, where, opponent = match.groups()
                [bound] = [
                    g
                    for g in calendar
                    if g["team"] == team
                    and g["opponent"] == opponent
                    and g["home"] == (where == "vs")
                    and stamp(g["kickoff"]).astimezone(ET).date().isoformat() == date
                ] or [None]
                historical.append(
                    dict(
                        market=market,
                        threshold=line,
                        game=bound,
                        player=player,
                        publisher_actual=actual,
                        publisher_statistical_direction=side,
                    )
                )
    return dict(
        source_sha256=source_sha,
        observed=receipt["observed_utc"],
        source=receipt["url"],
        publisher_modified=metadata["dateModified"],
        athlete=player,
        team=team,
        current=current,
        historical=historical,
        additional_hidden=hidden,
    )


def calendar_from(path):
    with gzip.open(path, "rt") as handle:
        rows = list(csv.DictReader(handle))
    games = []
    for r in rows:
        if r["season"] != "2026" or r["game_type"] != "REG":
            continue
        teams = [r["home_team"], r["away_team"]]
        for i, team in enumerate(teams):
            if team in {p[2] for p in PAGES.values()}:
                clock = datetime.fromisoformat(
                    r["gameday"] + "T" + r["gametime"]
                ).replace(tzinfo=ET)
                games.append(
                    dict(
                        event=r["game_id"],
                        week=int(r["week"]),
                        team=team,
                        home=i == 0,
                        opponent=teams[1 - i],
                        kickoff=clock.astimezone(timezone.utc).isoformat(),
                    )
                )
    return games


def forecasts(pages, census, laws, registration, readback, issue_time):
    if (
        digest(laws)
        != json.loads(
            (ROOT / "reports/section81a/expanded-law-inputs.json").read_bytes()
        )["minimized"]["laws.ndjson.gz"]
    ):
        raise ValueError("Unrecognized earlier maximum distributions")
    registered = json.loads(registration.read_bytes())
    if (
        digest(registration) != readback["files"][0]["sha256"]
        or digest(census) != registered["inputs"]["census_sha256"]
        or sorted(p["source_sha256"] for p in pages)
        != sorted(registered["inputs"]["publisher_snapshots"])
    ):
        raise ValueError("Forecast source or registration differs from commitment")
    if stamp(readback["readback_utc"]) >= stamp(issue_time):
        raise ValueError("Issue clock predates registration readback")
    pools, games = corpus(census)
    maxima = {
        (r["event"], r["person"]): r
        for r in gz_records(laws)
        if r["origin"] == "w13_sequence" and r["target"] == "receiver_longest"
    }
    results = []
    for page in pages:
        if stamp(page["observed"]) > stamp(issue_time):
            raise ValueError("Post-issue observation")
        candidates = [
            r
            for r in page["current"]
            if r["tier"] == "Standard" and r["threshold"] is not None and r["game"]
        ]
        groups = Counter((r["game"]["event"], r["market"]) for r in candidates)
        for r in candidates:
            g = r["game"]
            line = Fraction(r["threshold"])
            if (
                g["week"] != 13
                or stamp(g["kickoff"]) <= stamp(issue_time)
                or groups[g["event"], r["market"]] != 1
                or line.denominator != 2
            ):
                continue
            case = {k: r[k] for k in ("player", "market", "threshold", "game")}
            case.update(
                source_sha256=page["source_sha256"],
                observed=page["observed"],
                assumed_period="full game",
                native_period=None,
                native_side_evidence=None,
                selection=None,
                native_settlement=None,
            )
            if r["market"] in ORDINARY:
                cat = ORDINARY[r["market"]]
                key = ("RB", cat)
                if len(pools[key]) < 20 or len(games[key]) < 4:
                    continue
                pk = (r["player"], *key)
                personal = pools.get(pk, []) if len(games.get(pk, ())) >= 4 else []
                case["category"] = cat
                case["forecasts"] = {
                    name: dict(
                        less_equal_more=[str(x) for x in mass],
                        point=str(point),
                        condition="positive offensive use",
                    )
                    for name, (mass, point) in probabilities(
                        pools[key], personal, line
                    ).items()
                }
            elif (
                r["market"] == "Longest Reception"
                and (g["event"], r["player"]) in maxima
            ):
                saved = maxima[g["event"], r["player"]]
                if saved["last_feature_week"] >= g["week"] or (
                    g["team"],
                    g["opponent"],
                ) != (saved["team"], saved["opponent"]):
                    raise ValueError("Invalid original pregame maximum forecast")
                case["category"] = "receiver_longest"
                case["forecasts"] = {
                    name: maximum_probabilities(law, line)
                    for name, law in saved["forecasts"].items()
                }
            else:
                continue
            results.append(case)
    return dict(
        registration=registered["id"],
        registration_sha256=digest(registration),
        issued_utc=issue_time,
        quotes=len(results),
        prediction_count=sum(len(r["forecasts"]) for r in results),
        cases=results,
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--census", type=Path, required=True)
    p.add_argument("--laws", type=Path, required=True)
    p.add_argument("--project-calendar", type=Path)
    p.add_argument("--issued-utc", required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    projection = a.folder / "publisher-projection.json"
    if a.project_calendar:
        calendar = calendar_from(a.project_calendar)
        pages = [
            extract(
                gzip.decompress((a.folder / (slug + ".html.gz")).read_bytes()),
                json.loads((a.folder / (slug + "-receipt.json")).read_bytes()),
                slug,
                calendar,
            )
            for slug in PAGES
        ]
        immutable_write(projection, encoded(pages))
    pages = json.loads(projection.read_bytes())
    issue = forecasts(
        pages,
        a.census,
        a.laws,
        REPORT / "publisher-shadow-registration.json",
        json.loads((REPORT / "publisher-registration-readback.json").read_bytes()),
        a.issued_utc,
    )
    immutable_write(a.output, encoded(issue))


if __name__ == "__main__":
    main()
