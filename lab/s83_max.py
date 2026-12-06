"""Reopen the Section 82 October board and attach the original, earlier-only maximum law."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime
from fractions import Fraction
from hashlib import sha256
import gzip
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from . import expanded_controls as original
from . import expanded_controls_sources as credits
from .s77_windows import ROOT, digest, encode, gz_records, put
from .s82_eval import board, CLOCK
from .s82_eval_october import CATS, MAXIMA, SOURCE
from .s82_eval_october_replay import ordinal_names

PROTOCOL = "b2f730df565e51ca8b5e0b69bb6a038ccf2c14df0a4b0ce8370b4a7cc8e44ae1"
ROLES = {
    "QB": "longest_completion",
    "RB": "longest_rush",
    "WR": "longest_reception",
    "TE": "longest_reception",
}
COUNT, EMPIRICAL, PLAYER, LEAGUE, NEUTRAL = (
    "count-mixture-max",
    "earlier-game-max",
    "player-shrink8",
    "league-2025",
    "neutral",
)
METHODS = (COUNT, EMPIRICAL, PLAYER, LEAGUE, NEUTRAL)
KEYS = (
    "book",
    "event",
    "week",
    "season",
    "athlete",
    "team",
    "opponent",
    "position",
    "category",
    "period",
    "variant",
    "line",
    "cutoff",
    "scheduled_kickoff",
    "sides",
    "observations",
)


def protocol():
    p = ROOT / "reports/section83/max-registration.json"
    if digest(p) != PROTOCOL:
        raise ValueError("Changed Section 83 registration")
    return json.loads(p.read_bytes())["lineage"]


def check_files(files, locks):
    for field, path in files.items():
        if digest(path) != locks[field]:
            raise ValueError("Incorrect source revision for " + field)


def write_immutable(path, body):
    data = encode(body)
    if path.exists() and path.read_bytes() != data:
        raise ValueError("Immutable evidence differs: " + path.name)
    if not path.exists():
        path.write_bytes(data)


def reconstruct_board(terms, frozen):
    normalized = []
    for r in gz_records(terms):
        if (
            r["side"] != "over"
            or r["source_sha256"] != SOURCE
            or set(r).intersection({"actual", "grade", "outcome"})
        ):
            raise ValueError(
                "Unexpected source, offered side or result in blind market stream"
            )
        if (
            r["exchange"]
            or r["category"] not in CATS
            or (r["category"] in MAXIMA and r["position"] not in MAXIMA[r["category"]])
        ):
            continue
        normalized.append(r | {"origin_kind": [r["origin_kind"]]})
    rows = board(normalized, CLOCK, {}, Counter(), categories=CATS)
    previous = {r["case"]: r for r in gz_records(frozen)}
    if {r["case"] for r in rows} != set(previous) or len(rows) != len(previous):
        raise ValueError("Section 82 decision population drift")
    scoped = []
    for r in rows:
        old = previous[r["case"]]
        if any(old[k] != r[k] for k in KEYS):
            raise ValueError("Incorrect original term or forecast join")
        if ROLES.get(r["position"]) == r["category"]:
            if r["sides"] != ["over"] or Fraction(r["line"]).denominator != 2:
                raise ValueError("Registered half-point Over scope changed")
            scoped.append(old)
    return scoped


def historical_index(players, schedule, week):
    prior = [r for r in players if r["season"] == 2026 and r["week"] < week]
    teams = {
        credits.team(s[k])
        for s in schedule.values()
        if int(s["season"]) == 2026
        and int(s["week"]) == week
        and s["game_type"] == "REG"
        for k in ("away_team", "home_team")
    }
    return {
        (t, pos, p): rs[-8:]
        for t, pos, p, rs in original.allowed_targets(week, prior, teams)
    }


def exact_laws(groups, line):
    """Exact tail of the same count mixture used by expanded_controls.max_law."""
    n = sum(map(len, groups))
    if len(groups) < 3 or n < 10 or any(not g for g in groups):
        return None
    f = Fraction(sum(y <= line for g in groups for y in g), n)
    return {
        COUNT: 1 - sum(f ** len(g) for g in groups) / len(groups),
        EMPIRICAL: Fraction(sum(max(g) > line for g in groups), len(groups)),
    }


def original_key(r):
    return r["week"], r["event"], r["player"], r["target"]


def check_archived_law(frozen, hist, cat, law):
    ids = [r["event"] for r in hist]
    if (
        frozen["prior_player_events"] != ids
        or frozen["latest_feature_week"] >= frozen["week"]
    ):
        raise ValueError("Original forecast history or cutoff mismatch")
    if not law:
        if frozen["forecasts"]:
            raise ValueError("Supported original law missing from reconstruction")
        return {}
    maxima = [max(g["plays"][cat]) for g in hist if g["plays"][cat]]
    distributions = {COUNT: law, EMPIRICAL: original.law(maxima)}
    for name, code in [
        (COUNT, "count_mixture_max"),
        (EMPIRICAL, "earlier_game_max_mean"),
    ]:
        old = frozen["forecasts"][code]
        ref = original.discrete_forecast(distributions[name])
        if encode(old) != encode(ref):
            raise ValueError("Rebuilt law differs from pinned original")
    return distributions


def source_freeze(expanded, s82, private):
    locks = protocol()
    check_files(
        {
            "model_registration_sha256": original.REG,
            "october_protocol_sha256": ROOT
            / "reports/section82/eval-october-registration.json",
            "normalized_terms_sha256": s82 / "sources/odds-gap-terms.ndjson.gz",
            "s82_forecast_sha256": s82 / "evaluation/october-predictions.ndjson.gz",
            "derived_player_history_sha256": expanded / "derived_players.json",
            "schedule_sha256": expanded / "derived_schedule.json",
            "period_player_games_sha256": expanded / "inputs/period_player_games.json",
            "play_credits_sha256": expanded / "inputs/period_credit_plays.json",
            "original_case_forecasts_sha256": expanded
            / "results/case-forecasts.ndjson.gz",
        },
        locks,
    )
    with gzip.open(s82 / "sources/gap-nfl.body.gz", "rb") as f:
        if sha256(f.read()).hexdigest() != locks["original_publisher_digest"]:
            raise ValueError("Original publisher body differs")
    scoped = reconstruct_board(
        s82 / "sources/odds-gap-terms.ndjson.gz",
        s82 / "evaluation/october-predictions.ndjson.gz",
    )
    schedule = json.loads((expanded / "derived_schedule.json").read_bytes())
    # Attach ONLY earlier cycles to the player-game fields. Each week later filters the shared
    # prep to <week. Grades and target plays/actual opportunity counts never enter a forecast.
    final_history_week = max(r["week"] for r in scoped) - 1
    features = [
        r
        for r in json.loads((expanded / "inputs/period_player_games.json").read_bytes())
        if r["week"] <= final_history_week
    ]
    earlier_games = {r["event"] for r in features}
    raw = [
        r
        for r in json.loads((expanded / "inputs/period_credit_plays.json").read_bytes())
        if r[0] in earlier_games
    ]
    credits.attach_plays(features, credits.opportunities(raw), 2026)
    retained = {
        (r["event"], r["team"], r["gsis_id"]): r
        for r in json.loads((expanded / "derived_players.json").read_bytes())
        if r["season"] == 2026 and r["week"] <= final_history_week
    }
    if len(retained) != len(features) or any(
        retained[r["event"], r["team"], r["gsis_id"]] != r for r in features
    ):
        raise ValueError("Credited play reconstruction diverged from Section 67")
    weeks = sorted({r["week"] for r in scoped})
    histories = {w: historical_index(features, schedule, w) for w in weeks}
    archive = {
        original_key(r): {
            k: v for k, v in r.items() if k not in ("actual", "outcome_state")
        }
        for r in gz_records(expanded / "results/case-forecasts.ndjson.gz")
        if r["season"] == 2026
        and r["week"] in weeks
        and r["target"] in MAXIMA
        and r["period"] == "GAME"
    }
    forecasts = []
    for o in sorted(scoped, key=lambda r: r["case"]):
        w, game, ath, role, cat = (
            o[k] for k in ("week", "event", "athlete", "position", "category")
        )
        s = schedule[game]
        clock = datetime.fromisoformat(s["gameday"] + "T" + s["gametime"]).replace(
            tzinfo=ZoneInfo("America/New_York")
        )
        if (
            clock != datetime.fromisoformat(o["scheduled_kickoff"])
            or s["game_type"] != "REG"
            or (int(s["week"]), int(s["season"])) != (w, o["season"])
        ):
            raise ValueError("Game season, period or kickoff differs")
        t, opp = credits.team(o["team"]), credits.team(o["opponent"])
        if t == opp or {t, opp} != {
            credits.team(s["home_team"]),
            credits.team(s["away_team"]),
        }:
            raise ValueError("Forecast team/opponent mismatch")
        hist = histories[w].get((t, role, ath), [])
        frozen = archive.get((w, game, ath, cat))
        if (
            bool(hist) != bool(frozen)
            or frozen
            and (frozen["role"], frozen["team"], frozen["opponent"]) != (role, t, opp)
        ):
            raise ValueError(
                "Forecast athlete, role, roster or original support mismatch"
            )
        groups = [r["plays"][cat] for r in hist if r["plays"][cat]]
        line = Fraction(o["line"])
        probs = {
            k: Fraction(o["laws"][k][2]) for k in (PLAYER, LEAGUE) if k in o["laws"]
        }
        probs[NEUTRAL] = Fraction(1, 2)
        points = {k: float(Fraction(v)) for k, v in o["points"].items()}
        calc = exact_laws(groups, line)
        dists = (
            check_archived_law(frozen, hist, cat, original.max_law(groups))
            if frozen
            else {}
        )
        if calc:
            for k, p in calc.items():
                if (
                    abs(float(p) - sum(pr for y, pr in dists[k] if Fraction(y) > line))
                    > 1e-12
                ):
                    raise ValueError("Exact maximum differs from archived distribution")
                probs[k] = p
                points[k] = original.expected(dists[k])
        reason = (
            "qualified"
            if calc
            else "original incumbent eligibility absent"
            if not hist
            else "fewer than three positive-opportunity games"
            if len(groups) < 3
            else "fewer than ten credited plays"
        )
        record = {
            k: o[k]
            for k in (
                "case",
                "book",
                "athlete",
                "event",
                "week",
                "position",
                "category",
                "line",
                "variant",
                "cutoff",
                "observations",
                "team",
                "opponent",
                "scheduled_kickoff",
                "period",
                "sides",
            )
        }
        forecasts.append(
            record
            | dict(
                prob={k: str(v) for k, v in probs.items()},
                point=points,
                support=reason,
                previous_player_fallback=o["personal_fallback"],
                prior_games=[r["event"] for r in hist],
                positive_games=len(groups),
                prior_opportunities=sum(map(len, groups)),
                negative_plays=sum(v < 0 for g in groups for v in g),
                zero_plays=sum(v == 0 for g in groups for v in g),
            )
        )
    check_coherence(forecasts)
    private.mkdir(exist_ok=True, parents=True)
    path = private / "frozen-forecasts.ndjson.gz"
    put(path, forecasts, immutable=True)
    write_immutable(
        private / "freeze.json",
        dict(
            protocol=PROTOCOL,
            forecasts=digest(path),
            matched_archived_individual_cases=len(
                {
                    (r["event"], r["athlete"], r["category"])
                    for r in forecasts
                    if r["support"] == "qualified"
                }
            ),
            source_qualified_terms=len(forecasts),
        ),
    )


def check_coherence(rows):
    series = defaultdict(dict)
    for r in rows:
        for method, value in r["prob"].items():
            key = (r["event"], r["athlete"], r["category"], method)
            line = Fraction(r["line"])
            p = Fraction(value)
            if p < 0 or p > 1 or line in series[key] and series[key][line] != p:
                raise ValueError("Incoherent probability at identical threshold")
            series[key][line] = p
    for d in series.values():
        probs = [d[q] for q in sorted(d)]
        if any(p < later for p, later in zip(probs, probs[1:])):
            raise ValueError("Over probability increased at the higher threshold")


def capsule(expanded, s82, private):
    locks = protocol()
    grade_file = s82 / "evaluation/october-labels.ndjson.gz"
    official_file = s82 / "sources/odds-gap-labels.ndjson.gz"
    check_files({"s82_revised_grades_sha256": grade_file}, locks)
    am = json.loads(
        (ROOT / "reports/section82/eval-october-amendment.json").read_bytes()
    )
    if digest(official_file) != am["current_official_sha256"]:
        raise ValueError("Changed official grade edition")
    freeze = json.loads((private / "freeze.json").read_bytes())
    path = private / "frozen-forecasts.ndjson.gz"
    if freeze["protocol"] != PROTOCOL or freeze["forecasts"] != digest(path):
        raise ValueError("Immutable blind freeze differs")
    forecasts = list(gz_records(path))
    grades = {r["case"]: r for r in gz_records(grade_file)}
    official = {
        (r["event"], r["athlete"], r["category"]): r for r in gz_records(official_file)
    }
    period_file = expanded / "inputs/period_player_games.json"
    check_files({"period_player_games_sha256": period_file}, locks)
    period_rows = json.loads(period_file.read_bytes())
    period = {(r["event"], r["gsis_id"]): r for r in period_rows}
    if len(period_rows) != len(period):
        raise ValueError("Duplicate player-event in the audited period census")
    events = ordinal_names((r["event"] for r in forecasts), "G")
    athletes = ordinal_names((r["athlete"] for r in forecasts), "A")
    cases = ordinal_names((r["case"] for r in forecasts), "C")
    tie = {
        r["case"]: i
        for i, r in enumerate(
            sorted(
                forecasts,
                key=lambda r: (
                    r["athlete"],
                    r["category"],
                    Fraction(r["line"]),
                    r["case"],
                ),
            )
        )
    }
    rows = []
    private_labels = []
    for r in forecasts:
        k = r["case"]
        g = grades[k]
        ref = official.get((r["event"], r["athlete"], r["category"]))
        census = period.get((r["event"], r["athlete"]))
        census_actual = census[r["category"]] if census else None
        if (census_actual is None) != (g["actual"] is None):
            raise ValueError(
                "Scope or missingness differs from the audited period census"
            )
        if g["actual"] is not None:
            if (
                Fraction(str(census_actual)) != Fraction(str(g["actual"]))
                or census["position"] != r["position"]
                or credits.team(census["team"]) != credits.team(r["team"])
                or credits.team(census["opponent"]) != credits.team(r["opponent"])
            ):
                raise ValueError(
                    "Period census disagrees with the credited athlete outcome"
                )
            if (
                not ref
                or ref["actual"] is None
                or Fraction(str(ref["actual"])) != Fraction(str(g["actual"]))
                or ref["position"] != r["position"]
                or credits.team(ref["team"]) != credits.team(r["team"])
                or credits.team(ref["opponent"]) != credits.team(r["opponent"])
            ):
                raise ValueError(
                    "Mismatched official athlete-event-role or credited maximum"
                )
            diff = Fraction(str(g["actual"])) - Fraction(r["line"])
            if g["state"] != ("over" if diff > 0 else "under" if diff < 0 else "push"):
                raise ValueError("Exact threshold grade differs")
        source = g["source"]
        state = g["state"]
        errs = (
            {k: v - float(Fraction(g["actual"])) for k, v in r["point"].items()}
            if g["actual"] is not None
            else {}
        )
        private_labels.append(
            dict(
                case=k,
                source=source,
                state=state,
                actual=g["actual"],
                official_basis=ref.get("reason") if ref else None,
            )
        )
        rows.append(
            {
                k: r[k]
                for k in (
                    "book",
                    "week",
                    "category",
                    "position",
                    "support",
                    "previous_player_fallback",
                    "prob",
                )
            }
            | dict(
                case=cases[k],
                athlete=athletes[r["athlete"]],
                event=events[r["event"]],
                tie=tie[k],
                point_errors=errs,
                state=state,
                grade_basis=source,
                positive_games=r["positive_games"],
                prior_opportunities=r["prior_opportunities"],
                negative_plays=r["negative_plays"],
                zero_plays=r["zero_plays"],
            )
        )
    put(private / "qualified-grades.ndjson.gz", private_labels, immutable=True)
    dest = private / "replay"
    dest.mkdir(exist_ok=True)
    put(dest / "statistics.ndjson.gz", rows, immutable=True)
    write_immutable(
        dest / "manifest.json",
        dict(
            protocol=PROTOCOL,
            case_statistics=digest(dest / "statistics.ndjson.gz"),
            source_lock=locks,
            freeze=freeze,
            case_grades_sha256=digest(private / "qualified-grades.ndjson.gz"),
            scope="Anonymized case statistics replay numerical and exact-line metrics, ordered selections and paired intervals. The original publisher's protected normalized terms and October source bodies are excluded.",
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["freeze", "capsule"])
    parser.add_argument("expanded", type=Path)
    parser.add_argument("section82", type=Path)
    parser.add_argument("private", type=Path)
    cfg = parser.parse_args()
    if cfg.phase == "freeze":
        source_freeze(cfg.expanded, cfg.section82, cfg.private)
    else:
        capsule(cfg.expanded, cfg.section82, cfg.private)
