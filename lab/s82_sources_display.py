"""Read only publicly visible NFL publisher cells, with explicit incomplete-quote states."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
import gzip
import hashlib
import html
import json
from pathlib import Path
import re

from .reproduce_rates import team_code
from .s81a_licensed import TZ
from .s82_prop import dump_rows
from .s82_sources import norm, roster_names, source_rows, sha
from .selection_policy import encoded

SLUGS = (
    "jayden-daniels",
    "tony-pollard",
    "jacory-croskey-merritt",
    "thomas-morstead",
    "tress-way",
    "joey-slye",
    "chig-okonkwo",
    "calvin-ridley",
)
MAPPING = {
    "Rush Yards": "rush_yd",
    "Pass Yards": "pass_yd",
    "Receiving Yards": "rec_yd",
    "Run Yards": "rush_yd",
    "Receptions": "rec",
    "Pass Attempts": "pass_att",
    "Pass TDs": "pass_td",
    "Rush Attempts": "rush_att",
    "Pass+Rush Yds": "pass_rush",
    "Rush+Rec Yds": "rush_rec_yd",
    "Rec Targets": "rec_tgt",
    "Punts": "named_punts",
    "Longest Reception": "longest_reception",
    "Longest Rush": "longest_rush",
    "Longest Completion": "longest_completion",
    "Fantasy Score": "fantasy",
    "FG Made": "fg_made",
    "Kicking Points": "kicking_points",
    "Anytime TDs": "anytime_td",
}
HISTORY = ("Date", "Market", "Line", "Actual", "Result")
LIVE = ("Market", "Tier", "Line", "Opened", "Moves", "Game (ET)")
RECENT = ("Market", "Tier", "Last line", "Opened", "Last seen (UTC)")
MOVE = ("Player", "Market", "Tier", "From", "To", "Move", "Time (UTC)")


def text(value):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", value)).split())


def parse(html_body):
    # Strip first, including hydration data. Do not read gated fields.
    visible = re.sub(
        r"<(script|style)\b[^>]*>.*?</\1>", " ", html_body, flags=re.S | re.I
    )
    tables = {}
    for table in re.findall(r"<table\b[^>]*>.*?</table>", visible, flags=re.S):
        rows = [
            [
                text(c)
                for c in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", tr, flags=re.S)
            ]
            for tr in re.findall(r"<tr\b[^>]*>.*?</tr>", table, flags=re.S)
        ]
        if rows:
            tables[tuple(rows[0])] = [r for r in rows[1:] if len(r) == len(rows[0])]
    return text(visible), tables


def bind_athlete(games, roster, name, team, opponent, day):
    matches = []
    for g in games:
        if g["gameday"] != day or {team, opponent} != {
            team_code(g["home_team"]),
            team_code(g["away_team"]),
        }:
            continue
        for player in roster.get((int(g["week"]), team, norm(name)), []):
            matches.append((g, player))
    return matches[0] if len(matches) == 1 else (None, None)


def captures(folder, ext):
    games = [
        r
        for r in source_rows(ext / "games.csv.gz")
        if r["season"] == "2026" and r["game_type"] == "REG"
    ]
    roster = defaultdict(list)
    for p in source_rows(ext / "roster_weekly_2026.csv.gz"):
        if p["game_type"] == "REG" and p["gsis_id"] and p["espn_id"]:
            for name in roster_names(p):
                roster[int(p["week"]), team_code(p["team"]), name].append(p)
    rows = []
    locks = {}
    for slug in (*SLUGS, "moves", "nfl-public"):
        src = "pp-" + slug
        meta = json.loads((folder / (src + ".meta.json")).read_bytes())
        raw = gzip.decompress((folder / (src + ".body.gz")).read_bytes())
        if (
            len(raw) != meta["bytes"]
            or hashlib.sha256(raw).hexdigest() != meta["sha256"]
        ):
            raise ValueError("Source edition differs")
        visible, table = parse(raw.decode())
        locks[slug] = meta
        if slug == "nfl-public":
            advertised = re.search(
                r"Segment boards .*?Full Game\s+([\d,]+).*?1st Half\s+([\d,]+).*?1Q\s+([\d,]+)",
                visible,
                re.I,
            )
            if not advertised:
                raise ValueError("Unrecognized period coverage display")
            reported = [int(t.replace(",", "")) for t in advertised.groups()]
            continue
        if slug == "moves":
            for name, market, tier, old, new, _, clock in table[MOVE]:
                rows.append(
                    dict(
                        publisher=meta["url"],
                        source_hash=meta["sha256"],
                        retrieved=meta["captured"],
                        name=name,
                        display="visible move (date, opponent and event absent)",
                        market=market,
                        tier=tier,
                        threshold=new,
                        previous=old,
                        clock_time_only=clock,
                        event=None,
                        period="Q1"
                        if "1Q" in market
                        else "H1"
                        if "1H" in market or "1st Half" in market
                        else None,
                    )
                )
            continue
        # The heading is a stable publisher identity, while its preamble can contain navigation.
        heading = re.search(r"<h1\b[^>]*>(.*?)</h1>", raw.decode(), flags=re.S)
        name = text(heading.group(1)).removesuffix(" PrizePicks projections")
        match = re.search(r"NFL · ([A-Z]{2,3}) · updated (Dec 5, [\d:]+ UTC)", visible)
        if not match:
            raise ValueError("Unattested player-page source clock")
        team = team_code(match[1])
        observed = datetime.strptime("2026 " + match[2], "%Y %b %d, %H:%M UTC").replace(
            tzinfo=timezone.utc
        )
        base = dict(
            publisher=meta["url"],
            source_hash=meta["sha256"],
            retrieved=meta["captured"],
            name=name,
            team=team,
            period=None,
            venue_settlement=None,
        )
        for day_op, market, line, actual, result in table.get(HISTORY, []):
            ds = re.fullmatch(r"(2026-\d\d-\d\d) (?:vs|at) ([A-Z]{2,3})", day_op)
            opp = team_code(ds[2]) if ds else None
            g, p = bind_athlete(games, roster, name, team, opp, ds[1] if ds else None)
            rows.append(
                dict(
                    base,
                    display="historical graded table, quote clock/side/tier/period absent",
                    market=market,
                    threshold=line,
                    supplier_actual=actual,
                    supplier_result=result,
                    day_op=day_op,
                    opponent=opp,
                    athlete=p["gsis_id"] if p else None,
                    position=p["position"] if p else None,
                    event=g["game_id"] if g else None,
                    week=int(g["week"]) if g else None,
                )
            )
        for market, tier, line, opened, moves, term in table.get(LIVE, []):
            game = re.fullmatch(
                r"(?:vs|at) ([A-Z]{2,3}) · \w+, (\w+ \d+), (\d+:\d+ [AP]M) ET", term
            )
            date = (
                datetime.strptime(
                    game[2] + " 2026 " + game[3], "%b %d %Y %I:%M %p"
                ).replace(tzinfo=TZ)
                if game
                else None
            )
            opp = team_code(game[1]) if game else None
            g, p = bind_athlete(
                games,
                roster,
                name,
                team,
                opp,
                date.date().isoformat() if date else None,
            )
            if g:
                official = datetime.fromisoformat(
                    g["gameday"] + "T" + g["gametime"]
                ).replace(tzinfo=TZ)
                if (
                    official != date
                    or observed >= official
                    or datetime.fromisoformat(meta["captured"]) >= official
                ):
                    g, p = None, None
            numeric = line if re.fullmatch(r"[+-]?\d+(\.\d+)?", line) else None
            rows.append(
                dict(
                    base,
                    display="visible current board",
                    market=market,
                    tier=tier,
                    threshold=numeric,
                    source_board_clock=observed.isoformat(),
                    row_game_time=term,
                    opponent=opp,
                    event=g["game_id"] if g else None,
                    position=p["position"] if p else None,
                    week=int(g["week"]) if g else None,
                    athlete=p["gsis_id"] if p else None,
                )
            )
            if "1st Half" in market:
                rows[-1]["period"] = "H1"
            elif "1Q" in market:
                rows[-1]["period"] = "Q1"
        for market, tier, line, opened, clock in table.get(RECENT, []):
            rows.append(
                dict(
                    base,
                    display="recently on board; no opponent or event",
                    market=market,
                    tier=tier,
                    threshold=line if re.fullmatch(r"[+-]?\d+(\.\d+)?", line) else None,
                    last_displayed_clock=clock,
                    event=None,
                )
            )
    return rows, locks, reported


def audit(rows, root):
    inputs = json.loads(
        gzip.decompress((root / "ranking-supplement/2026/inputs.json.gz").read_bytes())
    )
    pgs = {(r["event"], r["gsis_id"]): r for r in inputs["period_player_games"]}
    ext = {
        (r["event"], r["person"], r["target"]): r
        for r in json.loads(
            gzip.decompress(
                (root / "section81a/expanded/credited-games.json.gz").read_bytes()
            )
        )["cases"]
        if r["season"] == 2026
    }
    fantasy = {
        (r["game"], r["player"], r["product"]): r
        for r in (
            json.loads(x)
            for x in gzip.open(
                root / "section81a/scoring/statistical-edition-1.ndjson.gz"
            )
        )
    }
    weekly = {
        (r["game_id"], r["player_id"]): r
        for r in source_rows(root / "external/stats_player_week_2026.csv.gz")
        if r["season_type"] == "REG"
    }
    for r in rows:
        if not r["display"].startswith("historical"):
            continue
        code = MAPPING.get(r["market"])
        k = (r.get("event"), r.get("athlete"))
        pg = pgs.get(k)
        box = weekly.get(k)
        value = None
        if code in (
            "longest_rush",
            "longest_reception",
            "longest_completion",
            "named_punts",
        ):
            target = ext.get((*k, code))
            if target and target["state"] == "known" and target["team"] == r["team"]:
                value = target["value"]
        elif code == "fantasy":
            source = fantasy.get((*k, "kicker" if r["position"] == "K" else "offense"))
            if source and source.get("score") is not None:
                value = source["score"]
        elif pg and pg["team"] == r["team"] and pg["position"] == r["position"]:
            h = pg["periods"]["FULL"]
            if code == "rush_rec_yd":
                value = h["rush_yd"] + h["rec_yd"]
            elif code == "pass_rush":
                value = h["pass_yd"] + h["rush_yd"]
            elif code in h:
                value = h[code]
        if (
            box
            and box["position"] == r["position"]
            and code == "fg_made"
            and box.get("fg_made")
        ):
            value = box["fg_made"]
        if (
            box
            and box["position"] == r["position"]
            and code == "kicking_points"
            and box.get("fg_made")
            and box.get("pat_made")
        ):
            value = 3 * int(box["fg_made"]) + int(box["pat_made"])
        if value is None:
            r["sensitivity"] = "unqualified full-game reference"
            continue
        v = Decimal(str(value))
        line = Decimal(r["threshold"])
        r["independent_full_game"] = str(v)
        r["sensitivity"] = "agrees" if Decimal(r["supplier_actual"]) == v else "differs"
        r["statistical_side"] = "over" if v > line else "under" if v < line else "equal"
    return rows


def run(folder, root, public):
    rows, locks, advertised = captures(folder, root / "external")
    audit(rows, root)
    output = folder / "publisher-display-audit.ndjson.gz"
    dump_rows(output, rows)
    grouped = defaultdict(list)
    for r in rows:
        grouped[
            r["display"], r["market"], r.get("position"), r.get("period"), r.get("week")
        ].append(r)

    def cell(rs):
        return dict(
            rows=len(rs),
            numeric=sum(r["threshold"] is not None for r in rs),
            event_bound=sum(r.get("event") is not None for r in rs),
            athlete_games=len(
                {(r.get("event"), r.get("athlete")) for r in rs if r.get("event")}
            ),
            distinct_games=len({r["event"] for r in rs if r.get("event")}),
            full_game_stat_sensitivity=Counter(
                r["sensitivity"] for r in rs if "sensitivity" in r
            ),
            confirmed_source_specific_offer_contracts=0,
            confirmed_settlements=0,
        )

    public.write_bytes(
        encoded(
            dict(
                schema="s82-independent-publisher-visible-recovery/1",
                source="PrizePicksAPI.com (independent publisher)",
                source_credit="https://prizepicksapi.com/props/nfl",
                source_editions=[
                    {k: m[k] for k in ("url", "sha256", "captured", "bytes", "http")}
                    for m in locks.values()
                ],
                visible_by_table={
                    d: cell([r for r in rows if r["display"] == d])
                    for d in sorted({r["display"] for r in rows})
                },
                coverage=[
                    dict(
                        display=d,
                        market=m,
                        position=pos,
                        period=period,
                        week=w,
                        **cell(rs),
                    )
                    for (d, m, pos, period, w), rs in sorted(
                        grouped.items(), key=lambda x: str(x[0])
                    )
                ],
                commitment=sha(output),
                advertised=dict(
                    zip(("full_game", "first_half", "first_quarter"), advertised)
                ),
                advertised_events_by_period=None,
                stricter_gates="Visible-only third-party edition. The Q1/H1 board totals count displayed listings; they provide no distinct-event count or native offer body. Market/date/chosen-side and period/action contracts are missing on historical graded rows. Last-seen and move-only tables often lack game identity; do not convert them to eligible offers. 'Live' cells have no visible number. Page overview and table report differing kickoff hours; the named live rows use their own clock checked against official kickoff. Role and full-game crosschecks do not authenticate which period or tier was offered. Preserve positive-offense, no-play maxima and native platform settlement separately. Exact original lines are unavailable where published cells do not contain them. Other NFL athletes and hidden rows were not inspected. No credentials or direct PrizePicks automation.",
            )
        )
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("evidence", type=Path)
    p.add_argument("public", type=Path)
    a = p.parse_args()
    run(a.folder, a.evidence, a.public)
