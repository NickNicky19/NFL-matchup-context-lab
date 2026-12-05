"""Verify a minimized, search-rendered official editorial quotation intake against NFL identities."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path

from .reproduce_rates import team_code
from .s81a_licensed import NICK, TZ
from .s82_sources import norm, roster_names, source_rows, sha
from .selection_policy import encoded


def run(folder, external, public):
    intake = folder / "editorial-projections.json"
    obj = json.loads(intake.read_bytes())
    games = [
        r
        for r in source_rows(external / "games.csv.gz")
        if r["season"] == "2026" and r["week"] == "13" and r["game_type"] == "REG"
    ]
    roles = defaultdict(list)
    ids = defaultdict(set)
    for p in source_rows(external / "players.csv.gz"):
        if p["gsis_id"] and p["espn_id"]:
            ids[p["gsis_id"], p["espn_id"]].update(
                norm(x)
                for x in (
                    p["display_name"],
                    p["common_first_name"] + " " + p["last_name"],
                )
            )
    for p in source_rows(external / "roster_weekly_2026.csv.gz"):
        if (
            p["week"] == "13"
            and p["game_type"] == "REG"
            and p["gsis_id"]
            and p["espn_id"]
        ):
            for n in roster_names(p) | ids[p["gsis_id"], p["espn_id"]]:
                roles[team_code(p["team"]), p["position"], n].append(p)
    now = datetime.strptime(obj["observed"], "%Y-%m-%d %H:%M:%S UTC").replace(
        tzinfo=timezone.utc
    )
    rows = []
    seen = set()
    for r in obj["rows"]:
        team, opp = [team_code(NICK[x]) for x in (r["team"], r["opponent"])]
        candidates = [
            g
            for g in games
            if {team_code(g["away_team"]), team_code(g["home_team"])} == {team, opp}
        ]
        persons = roles[team, r["role"], norm(r["name"])]
        gid = pid = None
        kick = None
        if len(candidates) == 1 and len(persons) == 1:
            g = candidates[0]
            kick = (
                datetime.fromisoformat(g["gameday"] + "T" + g["gametime"])
                .replace(tzinfo=TZ)
                .astimezone(timezone.utc)
            )
            if kick > now:
                gid, pid = g["game_id"], persons[0]["gsis_id"]
        rows.append(
            dict(
                r,
                game=gid,
                player=pid,
                kickoff=kick.isoformat() if kick else None,
                source_observation=obj["observed"],
                quoted_side=None,
                market_period=None,
                original_quote_clock=None,
                settlement=None,
            )
        )
        if (r["article"], r["line_reference"]) in seen:
            raise ValueError("Replayed duplicate citation")
        seen.add((r["article"], r["line_reference"]))
    private = folder / "editorial-bindings.json"
    private.write_bytes(encoded(rows))
    public.write_bytes(
        encoded(
            dict(
                schema="s82-official-editorial/1",
                source_urls=obj["sources"],
                collector="OpenAI web search's rendered public editorial pages",
                observed=obj["observed"],
                editorial_intake=sha(intake),
                source_classification="First-party authored Dec 5 pregame editorial quote; native decision-time market, displayed term-side assignment and settlement unverified. The input records factual threshold details only. No live native board automation.",
                date="2026-12-05",
                registered_issue=False,
                raw_publisher_html_held=False,
                bindings_sha256=sha(private),
                published_rows=len(rows),
                unique_terms=len(
                    {
                        (r["game"], r["player"], r["market"], r["threshold"])
                        for r in rows
                        if r["game"]
                    }
                ),
                unique_athletes=len({r["player"] for r in rows if r["player"]}),
                unique_games=len({r["game"] for r in rows if r["game"]}),
                bound_before_official_kickoff=sum(bool(r["game"]) for r in rows),
                articles=Counter(r["article"] for r in rows),
                per_market=Counter(r["market"] for r in rows),
                tagged_variants=Counter(r["tier"] or "unmarked" for r in rows),
                native_sides_evidenced=0,
                source_specific_graded_forecasts=0,
                venue_settlements=0,
                limitations="The general More/Less call to action does not authenticate both sides of a specific term. PrizePicks' Sept 4 article says selected Demon/Goblin offers support Less; tier alone cannot determine the displayed direction. Current pregame editorial observation does not witness original offer creation, unbroken availability or execution.",
            )
        )
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("external", type=Path)
    p.add_argument("public", type=Path)
    a = p.parse_args()
    run(a.folder, a.external, a.public)
