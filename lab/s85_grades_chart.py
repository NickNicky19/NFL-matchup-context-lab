"""Evaluate the existing Week 13 amended FTN chart forecasts with all nine registered sources."""

import argparse
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from . import (
    chart_amendment,
    period_stats,
    play_distribution,
    play_grade,
    play_grade_extended,
)
from . import rs_source, s85_grades as g
from .evaluate import instant
from .external_store import verify_file
from .tactical_credits import Ledger
from .tactical_ranks import position_games


def evaluate(sourcedir, workspace):
    source, at, assets, data = g.observed(sourcedir)
    chart = g.read(workspace / "chart.json")
    chart_name = rs_source.src.CHART
    path = workspace / "asset-cache" / chart["sha256"] / chart_name
    verify_file(path, chart)
    g.require(instant(chart["updated_at"]) <= instant(at), "Future chart revision")
    assets[chart_name] = (chart, path)
    packet, proof = play_grade.load_packet(g.ROOT)
    old = play_grade_extended.load_amendment(g.ROOT, proof["sha256"])
    scheduled = g.schedule_for(assets)
    frozen = {r["nflverse_game"] for r in packet["team_forecasts"]}
    for r in packet["team_forecasts"]:
        game = r["nflverse_game"]
        s = scheduled[game]
        g.require(
            game in source["events"]
            and s["espn"] == str(r["event"])
            and instant(rs_source.start_utc(s)) == instant(r["kickoff"]) < instant(at)
            and {g.team(s["away_team"]), g.team(s["home_team"])}
            == {g.team(r["opponent"]), g.team(r["team"])},
            "Game, sides, kickoff or final census differs from original",
        )

    def records(_, n):
        with rs_source.records(assets[n][1], rs_source.src.LOCK[n]) as rows:
            yield from rows

    spec, credit = assets[rs_source.CREDIT]
    with TemporaryDirectory() as tmp:
        out = Path(tmp)
        ledger = Ledger(out, credit, read=records, event_ids=frozen, credit_spec=spec)
        g.require(
            set(ledger.games) == frozen
            and len(ledger.team_box) == 2 * len(frozen)
            and all(ledger.valid.values()),
            "Incomplete official credits",
        )
        groups, _ = position_games(ledger)
        info = period_stats.build(
            out,
            out,
            out,
            ledger=ledger,
            read=records,
            group_rows=groups,
            credit_file=credit,
        )
        g.require(info["exceptions"] == 0, "Official period or chart exception")
        teams = g.read(out / "period_team_games.json")
        positions = g.read(out / "period_position_games.json")
        players = g.read(out / "period_player_games.json")
        vectors = play_distribution.game_vectors(teams, positions, ordinary_chart=True)
        results = play_grade_extended.exact_grades(packet, old, vectors, players)
    scores = defaultdict(list)
    for row in results:
        if row["category"] in chart_amendment.FLAGS:
            scores[row["model"], row["category"]].append(row)
    arms = {
        (r.get("model", old["version"]), r["category"]) for r in old["team_forecasts"]
    }
    panels = []
    for arm in sorted(arms | set(scores)):
        values = scores[arm]
        errs = [r["error"] for r in values]
        panels.append(
            dict(
                model=arm[0],
                category=arm[1],
                issued=sum(r["category"] == arm[1] for r in old["team_forecasts"]),
                scored=len(errs),
                games=len({r["event"] for r in values}),
                signed_bias=sum(errs) / len(errs) if errs else None,
                mae=sum(map(abs, errs)) / len(errs) if errs else None,
                rmse=(sum(e * e for e in errs) / len(errs)) ** 0.5 if errs else None,
            )
        )
    return dict(
        official_snapshot=source["revision"],
        chart_source=chart,
        original_issue=proof["sha256"],
        purpose="Full-week owner-local statistical supplemental grades using original ordinary-play FTN definitions and immutable amended forecasts",
        original_amendment=old["version"],
        games=len(frozen),
        eligible=len(old["team_forecasts"]),
        issued=sum(r["point"] is not None for r in old["team_forecasts"]),
        scored=sum(map(len, scores.values())),
        panels=panels,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sources", type=Path)
    p.add_argument("work", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    g.save(a.output, evaluate(a.sources, a.work))
