"""Recover the five owner-identified editorial terms and replay their statistical outcomes."""

import argparse
from collections import Counter
import csv
from datetime import datetime
from decimal import Decimal
import gzip
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re

from .selection_policy import encoded
from .sources import immutable_write

ROOT = Path(__file__).resolve().parents[1]
LEADS = "NFL_LAB_PRIZEPICKS_HISTORICAL_LINE_LEADS_20261205.json"
EXPECTED_LEADS = "8028d88f48795942333198138004a2bd18eae0b043dbd14c0a3637dcbe44d003"
MARKETS = ("Longest Reception", "Fantasy Score")
PINS = (
    "passing_yards",
    "passing_tds",
    "passing_interceptions",
    "rushing_yards",
    "rushing_tds",
    "receiving_yards",
    "receiving_tds",
    "receptions",
    "fumbles_lost_total",
    "passing_2pt_conversions",
    "rushing_2pt_conversions",
    "receiving_2pt_conversions",
    "fumble_recovery_tds",
    "special_teams_tds",
)
OPP_NAMES = {
    "MIA": "Dolphins",
    "ARI": "Cardinals",
    "DET": "Lions",
    "CHI": "Bears",
    "BAL": "Ravens",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def only(rows, message):
    values = list(rows)
    if len(values) != 1:
        raise ValueError(message)
    return values[0]


def norm(name):
    return re.sub("[^a-z0-9]", "", name.lower()).removesuffix("iii")


class Visible(HTMLParser):
    def __init__(self):
        super().__init__()
        self.suppressed = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "svg"):
            self.suppressed += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "svg"):
            self.suppressed -= 1

    def handle_data(self, text):
        if not self.suppressed and text.strip():
            self.parts.append(text.strip())


def quote_extract(data, lead, article):
    html = data.decode()
    parsed = Visible()
    parsed.feed(html)
    name = lead["source_stated_player"].removesuffix(" III")
    week = article["source_stated_week"]
    heading = f"{name} vs. {OPP_NAMES[lead['source_stated_opponent']]} Projections for Week {week}"
    start = only(
        (i for i, line in enumerate(parsed.parts) if line == heading),
        "Player market heading missing or duplicated",
    )
    # Restrict to this player's named projections block. A different player's line may be identical.
    lines = parsed.parts[start + 1 :]
    stop = next(i for i, line in enumerate(lines) if line.startswith("Pick "))
    label = lead["quoted_line"] + " " + lead["original_market_label"]
    if lines[:stop].count(label) != 1:
        raise ValueError(
            "Exact quoted market must occur once in its named player block"
        )
    displayed = article["publisher_displayed_publication_date"]
    if datetime.fromisoformat(displayed).strftime("%B %d, %Y") not in parsed.parts:
        raise ValueError("Publisher display date changed")
    schema = only(
        (
            json.loads(x)
            for x in re.findall(
                r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>',
                html,
                re.S,
            )
            if '"datePublished"' in x
        ),
        "Article date metadata unavailable",
    )
    return dict(
        displayed_date=displayed,
        metadata_published=schema["datePublished"],
        metadata_modified=schema["dateModified"],
        heading=heading,
        market=lead["original_market_label"],
        line=lead["quoted_line"],
    )


def project(evidence):
    folder = evidence / "section81a/sources"

    def upstream(name):
        response = json.loads((folder / (name + ".request.json")).read_bytes())
        data = gzip.decompress((folder / (name + ".body.gz")).read_bytes())
        if sha(data) != response["sha256"] or len(data) != response["bytes"]:
            raise ValueError(f"Response changed: {name}")
        return response, data

    owner = (evidence / "section81a/owner" / LEADS).read_bytes()
    if sha(owner) != EXPECTED_LEADS:
        raise ValueError("Lead attachment changed")
    leads = json.loads(owner)
    qualified = evidence / "ranking-supplement/2026/inputs.json.gz"
    roster = evidence / "external/roster_weekly_2026.csv.gz"
    weekly = evidence / "external/stats_player_week_2026.csv.gz"
    sources = {p.name: sha(p.read_bytes()) for p in (qualified, roster, weekly)}
    compiled = json.loads(gzip.decompress(qualified.read_bytes()))
    with gzip.open(roster, "rt") as f:
        roles = list(csv.DictReader(f))
    with gzip.open(weekly, "rt") as f:
        boxes = list(csv.DictReader(f))
    rows = []
    for lead in leads["records"]:
        source = only(
            (s for s in leads["sources"] if s["source_id"] == lead["source_id"]),
            "Ambiguous editorial source",
        )
        response, data = upstream(source["source_id"])
        if response["status"] != 200 or response["url"] != source["url"]:
            raise ValueError("Article unavailable")
        article = quote_extract(data, lead, source)
        week = source["source_stated_week"]
        team, opponent = lead["source_stated_team"], lead["source_stated_opponent"]
        box = only(
            (
                r
                for r in boxes
                if r["week"] == str(week)
                and r["season_type"] == "REG"
                and r["team"] == team
                and r["opponent_team"] == opponent
                and norm(r["player_display_name"]) == norm(lead["source_stated_player"])
            ),
            "Ambiguous individual weekly outcome",
        )
        game, athlete = box["game_id"], box["player_id"]
        role = only(
            (
                r
                for r in roles
                if r["week"] == str(week)
                and r["gsis_id"] == athlete
                and r["team"] == team
                and r["game_type"] == "REG"
            ),
            "Unqualified historical role",
        )
        if (
            role["position"] != lead["source_stated_position"]
            or box["position"] != role["position"]
        ):
            raise ValueError("Position mismatch")
        ev = compiled["events"][game]
        summary, body = upstream("espn-" + ev["espn"])
        espn = json.loads(body)
        contest = only(espn["header"]["competitions"], "Ambiguous final")
        if (
            summary["status"] != 200
            or espn["header"]["id"] != ev["espn"]
            or not contest["status"]["type"]["completed"]
            or {x["team"]["abbreviation"] for x in contest["competitors"]}
            != {team, opponent}
            or not contest["date"].startswith(ev["gameday"])
        ):
            raise ValueError("Final event or participation conflicts")
        tab = only(
            (
                t
                for t in espn["boxscore"]["players"]
                if t["team"]["abbreviation"] == team
            ),
            "Unqualified ESPN team",
        )
        stats = {}
        for group in tab["statistics"]:
            for p in group.get("athletes", []):
                if p["athlete"]["id"] == role["espn_id"]:
                    stats[group["name"]] = dict(
                        zip(group["labels"], p["stats"], strict=True)
                    )
        pg = only(
            (
                p
                for p in compiled["period_player_games"]
                if p["event"] == game and p["gsis_id"] == athlete
            ),
            "Missing player-game",
        )
        if not (
            pg["team"] == team
            and pg["opponent"] == opponent
            and pg["position"] == role["position"]
            and pg["offense_snaps"] > 0
        ):
            raise ValueError("Unknown participation or role")
        plays = []
        other_credits = []
        for event, play, _, _, credits in compiled["period_credit_plays"]:
            if event != game:
                continue
            for role_team, player, counts in credits:
                if (role_team, player) != (team, athlete):
                    continue
                if counts.get("rec") == 1:
                    plays.append([play, counts["rec_yd"]])
                elif counts.get("rec_yd"):
                    other_credits.append([play, counts["rec_yd"]])
        rows.append(
            dict(
                article=article,
                source=source["source_id"],
                season=2026,
                week=week,
                event=game,
                kickoff=contest["date"],
                gsis=athlete,
                espn_player=role["espn_id"],
                espn_event=ev["espn"],
                team=team,
                opponent=opponent,
                position=role["position"],
                appeared=pg["offense_snaps"] > 0,
                credits=plays,
                other_receiving_credits=other_credits,
                maximum=pg["longest_reception"],
                maximum_plays=pg["longest_reception_plays"],
                weekly={k: box[k] for k in PINS},
                independent_receiving=stats["receiving"],
                independent_rushing=stats.get("rushing"),
                quote_observed=response["observed"],
                article_sha256=response["sha256"],
                box_sha256=summary["sha256"],
                outcome_observed=summary["observed"],
            )
        )
    # Only receipt headers, dates and checksums, never full publisher or vendor bodies, enter the replay package.
    receipts = {
        p.name[:-13]: upstream(p.name[:-13])[0]
        for p in sorted(folder.glob("*.request.json"))
    }
    _, crawl = upstream("cc-index")
    wayback = {
        s["source_id"]: json.loads(upstream("wayback-" + s["source_id"])[1])[
            "archived_snapshots"
        ]
        for s in leads["sources"]
    }
    if any(wayback.values()):
        raise ValueError(
            "Historical archived page found. Inspect its full terms before evaluating."
        )
    proj = dict(
        owner_sha256=sha(owner),
        input_sha256=sources,
        rows=rows,
        receipts=receipts,
        available_archived_snapshots=wayback,
        newest_crawl=json.loads(crawl)[0],
    )
    immutable_write(
        folder / "source-replay.json.gz", gzip.compress(encoded(proj), mtime=0)
    )


def statistic(row):
    values = {k: Decimal(v) for k, v in row["weekly"].items()}
    if not row["appeared"] or set(values) != set(PINS):
        raise ValueError("Missing participation or components")
    plays = row["credits"]
    rec = row["independent_receiving"]
    if len({i for i, v in plays}) != len(plays) or not plays:
        raise ValueError("Missing or repeated eligible play")
    longest = max(y for i, y in plays)
    if not (
        len(plays) == int(rec["REC"]) == values["receptions"]
        and sum(y for i, y in plays + row["other_receiving_credits"])
        == int(rec["YDS"])
        == values["receiving_yards"]
        and longest == int(rec["LONG"]) == row["maximum"]
        and {i for i, y in plays if y == longest} == set(row["maximum_plays"])
    ):
        raise ValueError("Inconsistent official reception credits")
    market = row["article"]["market"]
    if market == "Longest Reception":
        return Decimal(longest)
    if market != "Fantasy Score":
        raise ValueError("Unknown market")
    # Only this observed all-zero edge-component case qualifies under the supplied edition.
    # A nonzero conversion, recovery/return TD or fumble requires its individual venue attribution.
    if any(values[k] != 0 for k in PINS[8:]) or values["rushing_yards"] != Decimal(
        row["independent_rushing"]["YDS"]
    ):
        raise ValueError("Unresolved or uncorroborated fantasy component")
    weights = (".04", "4", "-1", ".1", "6", ".1", "6", "1")
    return sum(values[k] * Decimal(w) for k, w in zip(PINS[:8], weights, strict=True))


def replay(folder):
    item = json.loads(gzip.decompress((folder / "source-replay.json.gz").read_bytes()))
    if (
        item["owner_sha256"] != EXPECTED_LEADS
        or len(item["rows"]) != 5
        or len({(r["event"], r["gsis"]) for r in item["rows"]}) != 5
    ):
        raise ValueError("Original five-lead population changed")
    receipts = item["receipts"]
    ledgers = []
    for r in item["rows"]:
        article = r["article"]
        if (
            r["article_sha256"] != receipts[r["source"]]["sha256"]
            or r["box_sha256"] != receipts["espn-" + r["espn_event"]]["sha256"]
            or datetime.fromisoformat(r["quote_observed"])
            < datetime.fromisoformat(r["kickoff"])
            or article["market"] not in MARKETS
        ):
            raise ValueError("Mixing editions, event identities or time classes")
        value = statistic(r)
        line = Decimal(article["line"])
        result = "more" if value > line else "less" if value < line else "equal"
        ledgers.append(
            dict(
                gsis=r["gsis"],
                event=r["event"],
                kickoff=r["kickoff"],
                category=article["market"],
                term=article["line"],
                statistical_value=str(value),
                statistical_relation=result,
                edition=r["box_sha256"],
                observation=r["outcome_observed"],
            )
        )
    standings = Counter(r["statistical_relation"] for r in ledgers)
    grouped = []
    for market in MARKETS:
        g = [r for r in ledgers if r["category"] == market]
        count = Counter(r["statistical_relation"] for r in g)
        grouped.append(
            dict(
                target=market,
                quoted=len(g),
                known=len(g),
                more=count["more"],
                less=count["less"],
                equal=count["equal"],
                admitted_offers=0,
                matched_forecasts=0,
                settled=0,
            )
        )

    def rule(topic, finding, source, status="documented current edition"):
        return dict(
            topic=topic, finding=finding, source=receipts[source]["url"], status=status
        )

    rules = [
        rule(
            "Fantasy score participation",
            "The offensive score chart requires at least one offensive snap or a return TD. Kicker fantasy requires active status and uses only kicking statistics.",
            "scoring",
        ),
        rule(
            "DNP and exact tie",
            "A DNP removes the pick and can affect lineup eligibility. Exact projection equality reverts the payout tier and has a distinct lineup-eligibility rule.",
            "dnp",
        ),
        rule(
            "NFL Reboot",
            "The 2026–27 rules apply to eligible pregame full-game More squares. An eligible first-half exit with no second-half return can qualify. Less is graded under its own result.",
            "formal_reboot_pdf",
        ),
        rule(
            "First five and 100-yard halves",
            "First-five rushing yards, 100-yard passing halves, other listed count-of-play/count-of-period markets and partial-game markets are ineligible for this Reboot promotion.",
            "formal_reboot_pdf",
        ),
        rule(
            "Active kicker and punter",
            "An active kicker with no FG or PAT attempt and an active named punter with no attempt can trigger the eligible pregame full-game More Reboot.",
            "formal_reboot_pdf",
        ),
        rule(
            "Corrections and settlement",
            "Settlement uses the originally posted official rulings. Later statistical corrections generally do not regrade settled picks. The venue reserves discretion for clear scoring errors.",
            "corrections",
        ),
        rule(
            "Missing market footnotes",
            "The official NFL market guide lists markets. Eligible attempts for blocked kicks, action below five carries, no-catch longest, period/OT scope and run-of-game variant terms were not established for any quoted square.",
            "nflrules",
            "market-specific edition required",
        ),
    ]
    article_status = []
    for src in sorted({r["source"] for r in item["rows"]}):
        r = next(r for r in item["rows"] if r["source"] == src)
        a = r["article"]
        article_status.append(
            dict(
                displayed=a["displayed_date"],
                metadata_published=a["metadata_published"],
                metadata_modified=a["metadata_modified"],
                first_verified_read=receipts[src]["observed"],
                url=receipts[src]["url"],
                sha256=receipts[src]["sha256"],
                publisher_metadata_after_target_kickoffs=all(
                    datetime.fromisoformat(a["metadata_published"])
                    > datetime.fromisoformat(q["kickoff"])
                    for q in item["rows"]
                    if q["source"] == src
                ),
            )
        )
    report = dict(
        schema="s81a-prizepicks-source-qualification/1",
        editorial=dict(
            quoted=len(ledgers),
            bound_games=len({r["event"] for r in ledgers}),
            bound_player_games=len(ledgers),
            players=len({r["gsis"] for r in ledgers}),
            known_statistical_outcomes=len(ledgers),
            more=standings["more"],
            less=standings["less"],
            equal=standings["equal"],
            original_pregame_offers=0,
            qualified_recovered_offers=0,
            compatible_issuer_forecasts=0,
            settled=0,
            full_market_size=None,
        ),
        market_support=grouped,
        articles=article_status,
        rules=rules,
        qualification="Current publisher quotations, with retrospectively corroborated individual statistics. Entry ID, selectable side and variant, period/action terms, original historical quote vintage and market census are unbound. No forecast accuracy or original board ranking is identified.",
        archives=dict(
            wayback_returned=len(
                [v for v in item["available_archived_snapshots"].values() if v]
            ),
            commoncrawl=item["newest_crawl"]["id"],
            commoncrawl_end=item["newest_crawl"]["to"],
            commoncrawl_query_status=[
                r["status"] for k, r in receipts.items() if k.startswith("commoncrawl-")
            ],
            daily_sample_http=[
                receipts[k]["status"]
                for k in ("thirdparty_sample_nfl", "thirdparty_sample_retry")
            ],
            notes="Wayback availability returned no archived snapshot for either article. The last listed Common Crawl collection ended before the W12 publication. The third-party free sample covers one recent day; both NFL CSV reads returned service unavailable. The Odds API historical odds records require a paid plan. No new accounts, keys or paid datasets used.",
        ),
        capture=dict(
            status="no native offer payload or authorized automated app access",
            native_offers=0,
            accepted_origins=0,
            scope="The public board returned an application shell. Published venue terms restrict automated monitoring/copying. Use permitted voluntary owner-supplied point-in-time captures or a licensed source that can identify individual terms, variants, sides and revision. No new board scheduler.",
        ),
        statistical_edition_sha256=sha(encoded(ledgers)),
        venue_edition_sha256=sha(
            encoded(
                [
                    dict(
                        gsis=r["gsis"],
                        event=r["event"],
                        settled=None,
                        settlement_edition=None,
                    )
                    for r in ledgers
                ]
            )
        ),
        source_files=item["input_sha256"],
        source_receipts=[
            dict(
                source=k,
                url=v["url"],
                sha256=v["sha256"],
                observed=v["observed"],
                http=v["status"],
            )
            for k, v in receipts.items()
            if not (
                k.startswith("espn-")
                or k.startswith("wayback-")
                or k.startswith("commoncrawl-")
            )
        ],
    )
    return report, ledgers


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("project", "replay"))
    parser.add_argument("evidence", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    folder = args.evidence / "section81a/sources"
    if args.action == "project":
        project(args.evidence)
    report, stats = replay(folder)
    if args.action == "project":
        immutable_write(folder / "five-statistical-edition.json", encoded(stats))
        immutable_write(
            folder / "five-venue-edition.json",
            encoded(
                [
                    dict(
                        gsis=r["gsis"],
                        event=r["event"],
                        settled=None,
                        settlement_edition=None,
                    )
                    for r in stats
                ]
            ),
        )
    args.output.write_bytes(encoded(report))


if __name__ == "__main__":
    main()
