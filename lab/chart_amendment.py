"""Retain the first play issue and separately commit corrected ordinary-play chart marginals."""

import argparse, json
from datetime import datetime, timezone
from pathlib import Path
from . import tactical_inputs as src
from .play_distribution import game_vectors, law, scenarios, summarize, immutable, get
from .play_grade import ORIGIN

FLAGS = ("is_motion", "is_play_action", "is_screen_pass", "is_rpo")
REL = Path("evidence-public/play-distribution/2026-w13-ftn-ordinary-v2.json")


def generate(inputs, original, destination, create=False):
    prior = get(original)
    vectors = game_vectors(
        get(inputs / "period_team_games.json"),
        get(inputs / "period_position_games.json"),
        ordinary_chart=True,
    )
    if create and destination.exists():
        raise ValueError("Existing chart amendment")
    now = datetime.now(timezone.utc).isoformat() if create else get(destination)["issued_utc"]
    if (
        not datetime.fromisoformat(prior["issued_utc"])
        < datetime.fromisoformat(now)
        < min(datetime.fromisoformat(r["kickoff"].replace("Z", "+00:00")) for r in prior["team_forecasts"])
    ):
        raise ValueError("Amendment is outside the pregame window")
    out = []
    for r in prior["team_forecasts"]:
        if r["category"] not in FLAGS:
            continue
        s = scenarios(vectors, 13, r["team"], r["opponent"])["matchup"]
        values = law(s, r["category"])
        summary = summarize(values)
        support = {t["event"] for t, w in s if t["v"][r["category"]] is not None}
        row = dict(r)
        row.update(
            point=summary["point"] if summary else None,
            p10=summary["p10"] if summary else None,
            p90=summary["p90"] if summary else None,
            source_mass=summary["source_mass"] if summary else 0,
            support_games=len(support),
        )
        out.append(row)
    body = dict(
        version="play-distribution-ftn-ordinary-v2",
        season=2026,
        week=13,
        issued_utc=now,
        cutoff_utc=now,
        parent_sha256=src.digest(original.read_bytes()),
        chart_sha256=src.REVISIONS[src.CHART]["sha256"],
        qualification="Count observed FTN flags only on non-kneel, non-spike scrimmage plays; require every eligible snap charted per team-game.",
        team_forecasts=out,
    )
    stamp = immutable(destination, body)
    curves = []
    for wk in range(6, 13):
        h = [r for r in vectors if r["week"] < wk]
        for target in (r for r in vectors if r["week"] == wk):
            arms = scenarios(h, wk, target["team"], target["opponent"])
            for k in FLAGS:
                a = target["v"][k]
                if a is None or not arms:
                    continue
                measures = {name: summarize(law(s, k), a) for name, s in arms.items()}
                if all(measures.values()):
                    curves.append(
                        dict(
                            event=target["event"],
                            week=wk,
                            team=target["team"],
                            category=k,
                            actual=a,
                            forecasts=measures,
                        )
                    )
    src.put(inputs / "ftn_amendment_cases.json", curves)
    return dict(
        sha256=stamp,
        issued=now,
        rows=len(out),
        distinct_team_games=len({r["event"] for r in curves}),
        matched=len(curves),
    )


if __name__ == "__main__":
    c = argparse.ArgumentParser(description=__doc__)
    c.add_argument("--inputs", type=Path, required=True)
    c.add_argument("--create", action="store_true")
    r = c.parse_args()
    print(json.dumps(generate(r.inputs, src.ROOT / ORIGIN, src.ROOT / REL, r.create), sort_keys=True))
