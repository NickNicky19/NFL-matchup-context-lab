"""Reproduce immutable Week 13 and exercise a clearly labelled test-only rollover, offline."""

import argparse
import csv
from datetime import timedelta
import gzip
import json
from pathlib import Path

from . import weekly_issuance as weekly, weekly_issuance_evidence as ev, tactical_inputs as src
from .environment_db import start_utc
from .evaluate import instant
from .play_distribution import game_vectors, make_packet
from .tactical_credits import team
from .play_grade_integrity import ASSETS


def data(audit):
    def get(n):
        return json.loads((audit / "result" / (n + ".json")).read_bytes())

    inputs = {
        k: get(k)
        for k in (
            "period_team_games",
            "period_player_games",
            "period_position_games",
            "period_credit_plays",
        )
    }
    board = json.loads((audit / "website" / src.sources.BOARD_PATH).read_bytes())

    def rd(name):
        with gzip.open(audit / "revised" / name, "rt") as stream:
            return list(csv.DictReader(stream))

    sch = rd(src.SCHEDULE)
    ros = rd(src.ROLE)
    refs = {}
    for name in ASSETS:
        spec = src.REVISIONS.get(name) or src.LOCK[name]
        body = (audit / "revised" / name).read_bytes()
        src.check(body, spec)
        refs[name] = {k: spec[k] for k in ("url", "sha256", "bytes", "asset_id", "observed_at")}
        refs[name]["updated_at"] = spec.get("updated_at") or spec["source_updated_at"]
    return inputs, board, sch, ros, refs


def original_laws(input_tables, original, chart):
    """Recover published team uncertainty only from the sealed earlier scenario membership."""
    from .play_distribution import game_vectors, mass_function, summarize
    from .chart_amendment import FLAGS

    models = {}
    for packet, ordinary in ((original, False), (chart, True)):
        vectors = game_vectors(
            input_tables["period_team_games"],
            input_tables["period_position_games"],
            ordinary_chart=ordinary,
        )
        prior = {row["event"] + "/" + row["team"]: row["v"] for row in vectors}
        rows = {}
        for r in packet["team_forecasts"]:
            cat = r["category"]
            if not ordinary and cat in FLAGS:
                continue
            keys = original["sampling_support"][r["event"] + "/" + r["team"]]
            values = [(prior[s][cat], w) for s, w in keys if prior[s][cat] is not None]
            mass = mass_function(values)
            summary = summarize(mass)
            if summary is None:
                if r["point"] is not None:
                    raise ValueError("Missing original empirical target")
            elif abs(r["point"] - summary["point"]) > 1e-8 or (r["p10"], r["p90"]) != (
                summary["p10"],
                summary["p90"],
            ):
                raise ValueError("Recovered uncertainty disagrees with original dated mean or quantiles")
            rows["/".join((r["event"], r["team"], cat))] = mass
        models[packet["version"]] = rows
    return dict(
        schema="original-w13-empirical-masses-v1",
        season=2026,
        week=13,
        source_scope="Recovered from the first pregame sample membership and immutable earlier observations. Each supported mean and quantile reproduced the original.",
        original_sha256=ev.digest(ev.encode(original)),
        ftn_sha256=ev.digest(ev.encode(chart)),
        earlier_feature_sha256=original["feature_source_sha256"],
        model_laws=models,
    )


def run(audit, out):
    src.private(out)
    out.mkdir(parents=True, exist_ok=True)
    inp, board, sch, ros, refs = data(audit)
    w13 = {
        g["espn"]: g for g in sch if g["season"] == "2026" and g["week"] == "13" and g["game_type"] == "REG"
    }
    ids, _ = weekly.bindings(ros, 2026, 13)
    old = json.loads((src.ROOT / "evidence-public/play-distribution/2026-w13-v1.json").read_bytes())
    replay = make_packet(
        game_vectors(inp["period_team_games"], inp["period_position_games"]),
        inp["period_player_games"],
        board,
        w13,
        old["issued_utc"],
        ids,
    )
    if ev.encode(replay) != ev.encode(old):
        raise ValueError("Original frozen Week 13 failed exact byte replay")
    from .play_grade_extended import load_amendment

    laws = original_laws(inp, old, load_amendment(src.ROOT, ev.digest(ev.encode(old))))
    src.put(out / "w13-empirical-laws.json", laws)
    games = {
        g["espn"]: g for g in sch if g["season"] == "2026" and g["week"] == "14" and g["game_type"] == "REG"
    }
    projected = [
        dict(id=e, kickoff=start_utc(g), home=g["home_team"], away=g["away_team"], state="pre")
        for e, g in games.items()
    ]
    bound = {
        team(g[k]): (g["id"], g["away" if k == "home" else "home"])
        for g in projected
        for k in ("home", "away")
    }
    players = [
        dict(p, game_id=bound[team(p["team"])][0], opp=bound[team(p["team"])][1])
        for p in board["players"]
        if team(p["team"]) in bound
    ]
    test_board = dict(season=2026, week=14, players=players, games=projected)
    stamp = "2026-12-03T20:26:35.525321+00:00"
    second = (instant(stamp) + timedelta(seconds=1)).isoformat()
    test_bytes = ev.encode(test_board)
    synthetic = dict(
        source_board=src.sources.git_blob(test_bytes),
        board_blob=src.sources.git_blob(test_bytes),
        board_sha256=ev.digest(test_bytes),
        producer_issued_utc=stamp,
        producer_first_capture=stamp,
        producer_checked_utc=stamp,
    )
    issue = weekly.make_issue(
        src.ROOT, test_board, synthetic, inp, games, ids, refs, stamp, second, test_fixture=True
    )
    second_replay = weekly.make_issue(
        src.ROOT,
        test_board,
        synthetic,
        dict(inp, period_player_games=list(reversed(inp["period_player_games"]))),
        games,
        ids,
        refs,
        stamp,
        second,
        test_fixture=True,
    )
    if ev.bodies(issue) != ev.bodies(second_replay):
        raise ValueError("Reordered player histories changed issue")
    root = out / "test-fixture"
    for f, b in ev.bodies(issue).items():
        src.put(root / f, json.loads(b))
    report = dict(
        scope="Offline integration test only. The December 3 Week 13 roster is reassigned to the actual published Week 14 schedule. Week 13 has not completed. This fixture is ineligible for persistence and predictive evaluation.",
        original_week=13,
        original_sha256=ev.digest(ev.encode(replay)),
        original_player_identities=len(old["player_forecasts"]),
        original_team_targets=len(old["team_forecasts"]),
        fixture_week=14,
        prior_week_end_actually_available=max(r["week"] for r in inp["period_team_games"]),
        actual_week14_events=len(games),
        fixture_season=2026,
        fixture_supported_components=issue["meta"]["supported_grade_components"],
        player_eligibility=issue["meta"]["eligible_players"],
        fixture_allocation_groups=len(issue["allocation"]["groups"]),
        fixture_chart_targets=len(issue["chart"]["team_forecasts"]),
        fixture_sample_conserves_team_budget=True,
        fixture_sha256={f: ev.digest(b) for f, b in ev.bodies(issue).items()},
        strict_future_filter_and_repeatable_order=True,
    )
    try:
        ev.validate_issue(src.ROOT, ev.bodies(issue))
    except ValueError as exc:
        if "ineligible" not in str(exc):
            raise
        report["operational_admission_rejected"] = str(exc)
    else:
        raise AssertionError("A replay fixture received operational authority")
    report["original_empirical_team_targets"] = sum(len(v) for v in laws["model_laws"].values())
    report["original_empirical_supported"] = sum(
        bool(val) for d in laws["model_laws"].values() for val in d.values()
    )
    report["original_empirical_sha256"] = ev.digest(ev.encode(laws))
    src.put(out / "offline-replay.json", report)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    print(json.dumps(run(args.source, args.out), sort_keys=True))
