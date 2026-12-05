"""Replay the preregistered no-fit two-season playcalling and reception comparison."""

import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path

from .s77_windows import digest, gz_records, put
from .s79_residual import read_donors
from .s81a_tactical_inputs import PIN, REG, REPORT, ROOT, pinned, prepare, reopen
from .s81a_tactical_player import player_predictions, score
from .s81a_tactical_team import summarize, team_predictions


def exact(obj):
    if isinstance(obj, Fraction):
        return [obj.numerator, obj.denominator]
    if isinstance(obj, dict):
        return {k: exact(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [exact(v) for v in obj]
    return obj


def coverage(teams, situations):
    out = []
    for season in (2025, 2026):
        pool = [r for r in teams if r["season"] == season]
        totals = Counter()
        for r in pool:
            totals.update(
                {
                    k: r[k]
                    for k in (
                        "pass_att",
                        "rec_tgt",
                        "sacks_taken",
                        "sack_play",
                        "scramble_play",
                        "spike_play",
                        "kneel_play",
                        "other_rush",
                        "recorded_dropbacks",
                        "pass_play",
                        "neutral",
                        "neutral_dropback",
                        "plays",
                    )
                }
            )
        ordinary = totals["pass_play"] + totals["sack_play"] + totals["scramble_play"]
        sit = [r for r in situations if r["season"] == season]

        def complete(r):
            return all(
                r[k] != "unknown" and r[k] != 0
                for k in ("down", "distance", "field", "score", "clock")
            )

        out.append(
            dict(
                season=season,
                games=len({r["event"] for r in pool}),
                team_games=len(pool),
                ordinary_dropback_proxy=ordinary,
                period_totals=dict(totals),
                play_style_vs_official_attempts_differ_team_games=sum(
                    r["pass_att"]
                    != r["pass_play"] + r["sack_play"] + r["scramble_play"]
                    for r in pool
                ),
                descriptive_run_pass_rows=sum(r["plays"] for r in sit),
                all_five_situation_fields_known=sum(
                    r["plays"] for r in sit if complete(r)
                ),
                context_strata=len(sit),
                known_source_pass_oe=sum(
                    r.get(mode + "_pass_oe_known", 0)
                    for r in sit
                    for mode in ("pass", "rush")
                ),
                known_source_epa=sum(
                    r.get(mode + "_epa_known", 0)
                    for r in sit
                    for mode in ("pass", "rush")
                ),
            )
        )
    return out


def replay(evidence, information, out, public):
    teams, players, situations = reopen(evidence)
    info = ROOT / "reports/section81/information-inputs.json"
    protocol = json.loads(REG.read_text())
    pinned(info, protocol["source_sha256"]["s81_input_manifest"])
    bindings = json.loads(info.read_bytes())["minimized"]
    for name in ("offers", "donors", "grades"):
        pinned(information / f"{name}.ndjson.gz", bindings[name]["sha256"])
    games = team_predictions(teams)
    offers = list(gz_records(information / "offers.ndjson.gz"))
    donors = list(read_donors(information / "donors.ndjson.gz"))
    preds, budgets = player_predictions(offers, teams, games, players, donors)
    out.mkdir(parents=True, exist_ok=True)
    outputs = {}

    def freeze(name, rows):
        path = out / f"{name}.ndjson.gz"
        put(path, (exact(r) for r in rows), immutable=True)
        outputs[name] = dict(rows=len(rows), sha256=digest(path))

    freeze("team-forecasts", games)
    freeze("allocated-target-budgets", budgets)
    freeze("reception-forecasts", preds)
    grades = list(gz_records(information / "grades.ndjson.gz"))
    results, orders = score(preds, grades, players)
    freeze("ranked-orders", orders)
    team_metrics, primary, styles = summarize(teams, games)
    results.update(
        id=protocol["id"],
        registration_sha256=PIN,
        outputs=outputs,
        fit_calls=0,
        prospective_issues=0,
        source_coverage=coverage(teams, situations),
        team_metrics=team_metrics,
        primary_team_difference=primary,
        team_style=styles,
        situations=situations,
        original_board_note="All exact lines in this trial were archived Sleeper or DraftKings player-game lines. Section 80 strict both-side and broader masks are separate. No exact PrizePicks source identity, action/settlement or complete PrizePicks board is present in this panel.",
        tendency_note="All qualified analogous games before the target game are weighted by opponents' earlier ordinary dropback share. A departure is relative to earlier offense tendency. Pass/run EPA and source pass-over-expectation are descriptive in historical down, distance, field, time and scoreboard strata; future realized situations are excluded from forecasts.",
        prospective_note="Later-revised source credits; both historical seasons development-exposed. No new prospective candidate, settlement or joint-hit probability established.",
    )
    public.write_text(
        json.dumps(results, sort_keys=True, separators=(",", ":"), allow_nan=False)
        + "\n"
    )
    return results


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--evidence", type=Path, required=True)
    ap.add_argument("--information", type=Path, required=True)
    ap.add_argument("--private-out", type=Path, required=True)
    ap.add_argument("--report", type=Path, default=REPORT / "tactical-results.json")
    ap.add_argument("--prepare-from", type=Path)
    args = ap.parse_args()
    if args.prepare_from:
        prepare(args.prepare_from, args.evidence)
    replay(args.evidence, args.information, args.private_out, args.report)


if __name__ == "__main__":
    main()
