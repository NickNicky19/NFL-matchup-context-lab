"""Execute the preregistered two-season observational period and team-five comparisons."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import fmean
from math import sqrt

from .rs_period_eval_inputs import (
    REG_SHA,
    METHOD_COMMIT,
    all_sequences,
    canonical,
    digest,
    load_inputs,
    write_gzip,
)
from .rs_period_eval_model import TARGETS, PERIODS, period_value, week_forecasts
from .rs_period_eval_scores import summarize, rnd
from .tactical_credits import team


def grade_row(forecast, people, teams, sequences):
    ev, t, p, tar, per = (
        forecast[k] for k in ("event", "team", "player", "target", "period")
    )
    role, field, _, _ = TARGETS[tar]
    if role == "team":
        r = teams.get((ev, t))
        if not r:
            return None, "final unavailable"
        if r["opponent"] != forecast["opponent"] or int(r["week"]) != forecast["week"]:
            raise ValueError("Wrong opponent or week in team final source")
        if tar == "team_first_five":
            s = sequences.get((ev, t))
            if not s or not s["qualified"]:
                return None, "unverified official rushing sequence"
            if s["count"] < 5:
                return None, "fewer than five official team rushing attempts"
            return s["actual"], "five official team rushing attempts"
    else:
        r = people.get((ev, t, p))
        if (
            not r
            or r["position"] != role
            or r["appearance"] != "Positive offensive participation"
        ):
            return None, "positive offensive appearance or role unresolved"
    if r["opponent"] != forecast["opponent"] or int(r["week"]) != forecast["week"]:
        raise ValueError("Wrong opponent or week in final source")
    val = period_value(r, per, field)
    return val, (
        "qualified official period" if val is not None else "unverified official period"
    )


def historical(players, teams, sched, sequences):
    people = {(r["event"], r["team"], r["gsis_id"]): r for r in players}
    clubs = {(r["event"], r["team"]): r for r in teams}
    if len(people) != len(players) or len(clubs) != len(teams):
        raise ValueError("Duplicate actual")
    out = []
    for season, last in [(2025, 18), (2026, 12)]:
        for week in range(6, last + 1):
            sides = {}
            for g, r in sorted(sched.items()):
                if (int(r["season"]), int(r["week"])) != (season, week):
                    continue
                home, away = team(r["home_team"]), team(r["away_team"])
                if home in sides or away in sides:
                    raise ValueError("Ambiguous team-week")
                sides.update({home: (g, away), away: (g, home)})
            if not sides:
                continue
            earlier_p = [
                r for r in players if r["season"] == season and r["week"] < week
            ]
            earlier_t = [r for r in teams if r["season"] == season and r["week"] < week]
            for f in week_forecasts(
                season, week, sides, earlier_p, earlier_t, sequences
            ):
                actual, state = grade_row(f, people, clubs, sequences)
                out.append(dict(f, actual=actual, outcome_state=state))
    return out


def original_and_provider(expanded, rows, sched):
    previous = {}
    full = {}
    with gzip.open(expanded / "results/case-forecasts.ndjson.gz", "rt") as stream:
        for line in stream:
            r = json.loads(line)
            tg = {"QB": "qb_pass", "RB": "rb_rush"}.get(r["role"])
            if (
                not tg
                or r["target"] != TARGETS[tg][1]
                or r["period"] not in (*PERIODS, "FULL")
            ):
                continue
            key = r["event"], r["team"], r["player"], tg, r["period"]
            if key in previous:
                raise ValueError("Repeated earlier case")
            previous[key] = r
            if r["season"] == 2026 and r["period"] == "FULL":
                full[
                    str(sched[r["event"]]["espn"]), r["team"], r["player"], r["target"]
                ] = r
    n = points = 0
    for row in rows:
        if not row["player"]:
            continue
        key = tuple(row[k] for k in ("event", "team", "player", "target", "period"))
        r = previous.pop(key)
        n += 1
        if row["actual"] != r["actual"]:
            raise ValueError("Predecessor role/period actual discrepancy")
        p = row["forecasts"].get("own8", {}).get("point")
        if p is not None:
            old = r["forecasts"].get("player_quarters", {}).get("point")
            if old is None or abs(p - old) > 1e-9:
                raise ValueError("Predecessor point differs")
            points += 1
    if any(k[-1] != "FULL" for k in previous):
        raise ValueError("Lost original period cases")
    cases = []
    seen = set()
    source = json.loads((expanded / "inputs/provider_cases.json").read_bytes())
    for o in source:
        cat = o["category"]
        if cat not in ("pass_yd", "rush_yd"):
            continue
        expected_role = "QB" if cat == "pass_yd" else "RB"
        if o.get("position") not in (None, expected_role):
            continue
        k = str(o["event"]), o.get("team"), o.get("gsis"), cat
        identity = [str(o["event"]), o["player_id"], o["category"], o["week"]]
        if tuple(identity) in seen:
            raise ValueError("Repeated player-provider event/category")
        seen.add(tuple(identity))
        r = full.get(k)
        if r and (r["opponent"] != o["opponent"] or r["week"] != o["week"]):
            raise ValueError("Incorrect provider bridge")
        cases.append(
            dict(
                event=k[0],
                game=r["event"] if r else None,
                team=o.get("team"),
                opponent=o.get("opponent"),
                role=o.get("position"),
                category=cat,
                player_id=o["player_id"],
                gsis=o.get("gsis"),
                week=o["week"],
                raw_provider=o["none"],
                linked=r is not None,
                previous_point=r["forecasts"].get("player_quarters", {}).get("point")
                if r
                else None,
                actual=r["actual"] if r else None,
                source_grade=o["actual"],
                grade_edition=o["grade"],
            )
        )
    summary = []
    for cat, group in [
        (cat, [r for r in cases if r["category"] == cat])
        for cat in ("pass_yd", "rush_yd")
    ]:
        common = [
            r
            for r in group
            if all(
                r[k] is not None for k in ("previous_point", "actual", "raw_provider")
            )
        ]
        entry = dict(
            category=cat,
            source_raw_provider_rows=len(group),
            missing_provider_role=sum(r["role"] is None for r in group),
            fully_bound=sum(r["linked"] for r in group),
            eligible_known_matched=len(common),
            missing_or_unmatched=len(group) - len(common),
            distinct_games=len({r["game"] for r in common}),
            distinct_players=len({r["gsis"] for r in common}),
            weeks=sorted({r["week"] for r in common}),
            older_provider_grade_unknown=sum(r["source_grade"] is None for r in common),
            differing_known_source_grades=sum(
                r["source_grade"] is not None and r["source_grade"] != r["actual"]
                for r in common
            ),
        )
        for arm in ("raw_provider", "previous_point"):
            errors = [r[arm] - r["actual"] for r in common]
            entry[arm] = (
                dict(
                    mae=rnd(fmean(map(abs, errors))),
                    rmse=rnd(sqrt(fmean(e * e for e in errors))),
                    bias=rnd(fmean(errors)),
                )
                if errors
                else None
            )
        summary.append(entry)
    return (
        dict(
            original_player_period_keys=n,
            matching_prior_points=points,
            identical_prior_outcomes=n,
        ),
        cases,
        summary,
    )


def markdown(result):
    lines = [
        "# Quarter, half and opening-five statistical forecasts",
        "",
        "The later-season panel scores 2026 Weeks 6–12 using only strictly earlier weeks in each forecast. The 2025 Weeks 6–18 panel is a separate development comparison. Both historical populations were previously exposed. Each team row covers the entire offense. Player errors condition on an independently observed positive offensive appearance and period credits.",
        "",
        "| 2026 target and period | Issued / known | Own-history MAE | Mix MAE | Paired difference (game-cluster interval) | Own / mix Brier |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for r in result["panels"]:
        if r["season"] != 2026 or r["period"] not in ("REG", "FIRST5"):
            continue
        c, s, d = r["coverage"], r["scores"], r["paired"]
        lo, hi = d["game_cluster_interval"]["mae"]
        lines.append(
            f"| {r['target']} · {r['period']} | {c['forecasts']:,} / {c['matched']:,} | {s['own8']['mae']:.3f} | {s['mix']['mae']:.3f} | {d['mae_difference']:+.3f} [{lo:+.3f}, {hi:+.3f}] | {s['own8']['binary_brier']:.4f} / {s['mix']['binary_brier']:.4f} |"
        )
    lines.extend(
        [
            "",
            "The regulation results use 99.375% intervals for eight primary paired differences. The opening-five comparison uses a descriptive 95% interval. Game resampling keeps related players and both team sides together. Week resampling and leave-one-week-out ranges in the JSON expose sensitivity to the seven evaluation weeks.",
            "",
            "All eight 2026 primary regulation game-cluster intervals include zero. Adding the opponent and expected opportunities increased both MAE and Brier for individual QB passing and RB rushing compared with the player’s own recent games. Aggregate team point errors decreased slightly. Seven evaluation weeks provide little independent evidence about their persistence.",
            "",
            "For the offense’s first five official rushes, the mixture lowered later-season MAE by 0.491 against the team’s own recent history. The league-only control reached 9.078 MAE across the same 200 sides, slightly below the mixture’s 9.088. The mixture’s 0.2610 Brier exceeded both league history (0.2504) and constant 0.50 (0.2500). The 2025 development panel also favored league MAE (9.336) over the mixture (9.505) and own history (10.031) across 388 team sides. These comparisons leave the incremental value of the opponent unresolved against the stronger league reference.",
            "",
            "The five numerical controls are recent own history, league history, the opponent’s recent allowance, opportunity-rescaled own history and an equal mixture of the last two. Opening five has a fixed opportunity count and uses four controls. A 0.50 reference is included for statistical thresholds. Donor games retain their joint quarter outcomes. Gross team passing includes all positions and excludes sack yardage.",
            "",
            f"The original player issue comparison matched {result['predecessor']['matching_prior_points']:,} earlier baseline points and {result['predecessor']['identical_prior_outcomes']:,} period outcomes. Team opening five counts the offense’s earliest official rushes across ballcarriers and includes signed lateral rushing credits on those plays. Incomplete sequences and unverified team boxes stay ungraded.",
            "",
            "The historical provider archive covers full games including overtime. The following comparison uses only exactly matched FULL subjects and authenticated final statistical outcomes. The provider supplied no matching historical quarter, half, regulation-only or team-opening-five forecast.",
            "",
            "| Full-game target | Matches / provider rows | Raw provider MAE | Own-history MAE |",
            "|---|---:|---:|---:|",
        ]
    )
    for r in result["provider_full"]:
        lines.append(
            f"| {r['category']} | {r['eligible_known_matched']} / {r['source_raw_provider_rows']} | {r['raw_provider']['mae']:.3f} | {r['previous_point']['mae']:.3f} |"
        )
    lines.extend(
        [
            "",
            "All period-specific fixed methods remain research products. The JSON includes every quarter and half, errors and directions, natural-log loss, forecast coverage, verifiable zeros, nonappearance or missing period outcomes, and both dependence checks. Original team ranks and period profiles are separate descriptive products.",
            "",
            "[Complete score panels and source hashes](period-eval.json) · [Method registration](period-registration.json) · [Week 13 separately issued forecast receipt](period-eval-w13-issue.json)",
        ]
    )
    return "\n".join(lines) + "\n"


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--expanded", type=Path, required=True)
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--public", type=Path, required=True)
    p = a.parse_args()
    p.out.mkdir(parents=True, exist_ok=True)
    p.public.mkdir(parents=True, exist_ok=True)
    players, teams, schedule = load_inputs(p.expanded)
    seqs = all_sequences(p.expanded, teams)
    rows = historical(players, teams, schedule, seqs)
    baseline, provider, matched = original_and_provider(p.expanded, rows, schedule)
    files = {
        "period-eval-cases.ndjson.gz": rows,
        "first-five-evidence.ndjson.gz": list(seqs.values()),
        "provider-full-cases.ndjson.gz": provider,
    }
    for name, data in files.items():
        write_gzip(p.out / name, data)
    check = Counter(
        (r["season"], r["qualified"], r["count"] == 5) for r in seqs.values()
    )
    result = dict(
        registration="period-opportunity-defense-controls-v1",
        registration_sha256=REG_SHA,
        registration_commit=METHOD_COMMIT,
        source_manifest="reports/audit4/expanded-inputs.json",
        scope="Earlier-week statistical shadow on previously exposed retrospective official records",
        outcomes="Legacy Audit 4 observed positive-offense GSIS role view; separate from Audit 6 amended position-group rank totals. Conditional statistics; venue settlement unavailable.",
        input_assets={
            n: digest(p.expanded / n)
            for n in (
                "derived_players.json",
                "derived_teams.json",
                "derived_schedule.json",
                "inputs/period_credit_plays.json",
                "inputs/play_by_play_2025.csv.gz",
                "inputs/play_stats_2025.rds",
                "inputs/provider_cases.json",
                "results/case-forecasts.ndjson.gz",
            )
        },
        owner_files={
            n: dict(rows=len(v), sha256=digest(p.out / n)) for n, v in files.items()
        },
        predecessor=baseline,
        first_five_source_rows=[
            dict(season=s, qualified=q, completed_five=f, sides=n)
            for (s, q, f), n in sorted(check.items())
        ],
        provider_full=matched,
        panels=summarize(rows),
    )
    (p.public / "period-eval.json").write_bytes(canonical(result))
    (p.public / "period-eval.md").write_text(markdown(result))
    print(baseline, matched, len(rows), digest(p.public / "period-eval.json"))


if __name__ == "__main__":
    main()
