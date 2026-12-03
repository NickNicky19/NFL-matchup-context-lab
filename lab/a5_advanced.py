"""Reopen registered saved point estimates and measure readiness for a strong-baseline fit."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime
import csv
import gzip
import hashlib
import json
from math import floor, isfinite, sqrt
from pathlib import Path
from random import Random
from statistics import fmean, median

from .reproduce_rates import team_code

ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "reports/audit5/advanced-registration.json"
REG_SHA = "00fc2750257a6e7c923d81fea3b40d50763f3333171a2a229406f4370abecd5f"
REG_COMMIT = "2439527c62c3a9eb216df74268c3e58087c796f9"
HISTORY_SHA = "3fb7c2e7175bf1778e045ce8b1584a842cf878e99af9f993340af946500918b0"
SCHEDULE_SHA = "1563df29815013e192eb67536440be2b799da9c610945afd72b82b6ee70e3f4e"
SEASON = 2026
YARDAGE = ("pass_yd", "rec_yd", "rush_yd")
ARMS = ("none", "half", "full", "tactical", "equal_game", "median")
ID = ("week", "event", "player_id", "category")
CONTROLS = ("none", "half", "full")
MAP = {
    "pass_att": "attempts",
    "pass_yd": "passing_yards",
    "rush_att": "carries",
    "rush_yd": "rushing_yards",
    "rec": "receptions",
    "rec_yd": "receiving_yards",
}
ORIGINS = (
    "6894e30222fd6523c31a4bcc726deadd91375fb3",
    "f6238136ac4ea4c9d5c0e94d8244eba7e4ddbb0f",
    "c218236cc3a5ddeeb449828f11ea382caa35db1e",
)
ORIGIN_HASHES = (
    "1e0dc2fcc71030579526e84e962d4f892ea7c73ad90d79201a8cecf1c5eca9fb",
    "580d4659b4f7f63b5d33255aeedcabcfcad72c8ad910607a7af5a048d25760de",
    "a26d82c78781bdc7ad371a1be61d62c43aa90160b2ec2bd69a7f52b0b016d1ae",
)
MISSING = (
    "missing player-game",
    "offensive participation unresolved",
    "required component or denominator unavailable",
)
RECENT = "recent-three-v1"
# These are all reconstructions with earlier data, not original source-issued provider forecasts.
HISTORY_POINT_ARMS = frozenset(
    {
        "player-mean-v1",
        RECENT,
        "volume-times-rate-v1",
        "defense-raw-v1",
        "defense-per-opportunity-v1",
        "defense-residual-v1",
        "defense-recent-peer-v1",
    }
)


def sha(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def verify(path, expected):
    if sha(path) != expected:
        raise ValueError("input digest mismatch: " + path.name)


def canonical(item):
    return json.dumps(
        item, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def number(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and isfinite(value)
    )


def index(rows, fields=None):
    keyed = {}
    for row in rows:
        key = tuple(row[f] for f in fields) if fields else tuple(row["key"])
        if key in keyed or any(v in (None, "") for v in key):
            raise ValueError("duplicate or incomplete provider identity")
        keyed[key] = row
    return keyed


def week_partition(week):
    if week in (6, 7, 8):
        return "W6-8 development"
    if week == 9:
        return "W9 diagnostic"
    if week in (10, 11, 12):
        return "W10-12 exposed replication"
    raise ValueError("unexpected historical provider week")


def history_partition(season):
    if 2017 <= season <= 2022:
        return "2017-22 development"
    if 2023 <= season <= 2024:
        return "2023-24 selection"
    if season == 2025:
        return "2025 calibration"
    if season == 2026:
        return "2026 W1-12 exposed"
    raise ValueError("unregistered season")


def history_stats(rows):
    # This frame existed before this audit and was generated before learning each full week.
    coverage = defaultdict(Counter)
    games, people, weeks = (defaultdict(set) for _ in range(3))
    later = {}
    for r in rows:
        s, w = r["season"], r["week"]
        fold = history_partition(s)
        state, y = r["outcome_state"], r["actual"]
        if (state == "known") != number(y) or state not in ("known", *MISSING):
            raise ValueError("ambiguous historical label")
        if w < 1 or (s == SEASON and w > 12):
            raise ValueError("historical feature beyond source coverage")
        if not r["points"].keys() <= HISTORY_POINT_ARMS or any(
            key in r for key in ("provider_issue", "provider_origin")
        ):
            raise ValueError(
                "unclassified historical forecast source or origin; requalify this inventory"
            )
        recent = r["points"].get(RECENT)
        if recent is not None and (not number(recent) or r["prior_games"] < 3):
            raise ValueError("unqualified recent prior")
        for group in [
            ("season", str(s)),
            ("partition", fold),
            ("partition_category", fold + "::" + r["category"]),
        ]:
            c = coverage[group]
            c["eligible"] += 1
            c[state] += 1
            c["known_zeros"] += y == 0
            c["prior_control_available"] += recent is not None
            c["known_and_prior_control"] += recent is not None and number(y)
            games[group].add(r["event"])
            people[group].add(r["player"])
            weeks[group].add((s, w))
        if s == SEASON and w >= 6:
            key = (w, r["event"], team_code(r["team"]), r["player"], r["category"])
            if key in later:
                raise ValueError("duplicate prior feature")
            later[key] = (r["role"], r["prior_games"], recent)
    output = []
    for (kind, name), counts in sorted(coverage.items()):
        group = kind, name
        output.append(
            {
                "kind": kind,
                "name": name,
                **counts,
                "games": len(games[group]),
                "players": len(people[group]),
                "season_weeks": len(weeks[group]),
                "independently_authenticated_historical_provider_points_in_this_archive": 0,
            }
        )
    return output, later


def schedule_index(records):
    schedule = {}
    for r in records:
        if r["season"] != str(SEASON) or r["game_type"] != "REG" or not r["espn"]:
            continue
        event = r["espn"]
        if event in schedule:
            raise ValueError("duplicate schedule event")
        schedule[event] = (
            int(r["week"]),
            r["game_id"],
            {team_code(r["home_team"]), team_code(r["away_team"])},
        )
    return schedule


def combine(tactical, peers, grades, schedule, histories):
    t, p, g = index(tactical, ID), index(peers, ID), index(grades)
    if set(t) != set(p) or set(t) != set(g):
        raise ValueError("cross-edition provider population mismatch")
    for key in sorted(t):
        a, b, z = t[key], p[key], g[key]
        w, event, player, cat = key
        sw, game, teams = schedule[event]
        if w != sw:
            raise ValueError("event season/week mismatch")
        if not all(number(a[k]) and a[k] == b[k] == z[k] for k in CONTROLS) or not all(
            a[k] == b[k] == z[k] for k in ("line", "book")
        ):
            raise ValueError("different provider origins, points or thresholds")
        if z["after"] not in ("numeric", "unknown", "dnp") or (
            (z["after"] == "numeric") != number(z["new_actual"])
        ):
            raise ValueError("inconsistent final outcome")
        if a.get("actual") != b.get("actual") or a.get("actual") != z["old_actual"]:
            raise ValueError("historical label editions disagree")
        for r in (a, b):
            if r.get("gsis") and (
                {r["team"], r["opponent"]} != teams or r["last_feature_week"] != w - 1
            ):
                raise ValueError("inconsistent week horizon, opponent or team")
        if (
            a.get("gsis")
            and b.get("gsis")
            and any(a[k] != b[k] for k in ("team", "opponent", "position", "gsis"))
        ):
            raise ValueError("competitor identity conflict")
        tac, peer = a.get("tactical"), b.get("equal_game")
        if tac is not None and (
            not number(tac) or not a.get("gsis") or a.get("prior_defense_games", 0) < 3
        ):
            raise ValueError("tactical point without qualified history")
        if peer is not None and (
            not number(peer) or not b.get("gsis") or b.get("distinct_peer_games", 0) < 3
        ):
            raise ValueError("peer point without qualified history")
        base = a["none"]
        meta = b if b.get("gsis") else a
        prior_key = (w, game, meta.get("team"), meta.get("gsis"), MAP.get(cat))
        hist = histories.get(prior_key)
        if hist is not None and hist[0] != meta["position"]:
            hist = None  # Different role objectives cannot supply a compatible earlier control.
        pred = (
            median((base, tac, peer))
            if cat in YARDAGE and tac is not None and peer is not None
            else None
        )
        yield {
            "season": SEASON,
            "week": w,
            "event": event,
            "game": game,
            "player_id": player,
            "category": cat,
            "team": meta.get("team"),
            "opponent": meta.get("opponent"),
            "position": meta.get("position"),
            "gsis": meta.get("gsis"),
            "historical_provider_issue_utc": None,
            "history_end_week": meta.get("last_feature_week"),
            "fold": week_partition(w),
            "none": base,
            "half": a["half"],
            "full": a["full"],
            "tactical": tac,
            "equal_game": peer,
            "median": pred,
            "prior_player_games": a.get("prior_player_games"),
            "prior_player_opportunities": a.get("prior_player_opportunities"),
            "prior_defense_games": a.get("prior_defense_games"),
            "distinct_peer_games": b.get("distinct_peer_games"),
            "peer_rows": b.get("peer_count"),
            "history_frame": hist is not None,
            "history_games": None if hist is None else hist[1],
            "recent_point": None if hist is None else hist[2],
            "old_actual": z["old_actual"],
            "actual": z["new_actual"],
            "grade": z["after"],
        }


def describe(rows):
    return {
        "cases": len(rows),
        "distinct_players": len({r["player_id"] for r in rows}),
        "games": len({r["event"] for r in rows}),
        "weeks": len({r["week"] for r in rows}),
        "known": sum(r["grade"] == "numeric" for r in rows),
        "verified_zeros": sum(r["actual"] == 0 for r in rows),
        "statistical_dnp": sum(r["grade"] == "dnp" for r in rows),
        "unknown": sum(r["grade"] == "unknown" for r in rows),
    }


def readiness(rows):
    subsets = defaultdict(list)
    for r in rows:
        for k in [
            ("all", "all"),
            ("category", r["category"]),
            ("week", str(r["week"])),
            ("partition", r["fold"]),
            ("partition_category", r["fold"] + "::" + r["category"]),
        ]:
            subsets[k].append(r)
    output = []
    for (kind, name), values in sorted(subsets.items()):
        complete = [r for r in values if r["median"] is not None]
        known_train = [r for r in complete if r["grade"] == "numeric"]
        output.append(
            {
                "kind": kind,
                "name": name,
                **describe(values),
                "literal_provider_points": len(values),
                "stable_role_and_gsis": sum(r["gsis"] is not None for r in values),
                "prior_workload_frame": sum(r["history_frame"] for r in values),
                "prior_workload_point": sum(
                    r["recent_point"] is not None for r in values
                ),
                "known_with_prior_workload_point": sum(
                    r["recent_point"] is not None and r["actual"] is not None
                    for r in values
                ),
                "joint_opponent_features": len(complete),
                "known_and_joint_features": len(known_train),
                "games_with_known_and_joint_features": len(
                    {r["game"] for r in known_train}
                ),
                "players_with_known_and_joint_features": len(
                    {r["player_id"] for r in known_train}
                ),
                "weeks_with_known_and_joint_features": len(
                    {r["week"] for r in known_train}
                ),
                "authenticated_historical_provider_issue_clocks": 0,
            }
        )
    return output


def scores(rows, model):
    errors = [r[model] - r["actual"] for r in rows]
    if not errors:
        return dict(mae=None, rmse=None, bias=None)
    return dict(
        mae=round(fmean(map(abs, errors)), 6),
        rmse=round(sqrt(fmean(e * e for e in errors)), 6),
        bias=round(fmean(errors), 6),
    )


def intervals(rows, comparator, unit):
    by = defaultdict(list)
    for r in rows:
        by[r[unit]].append(
            abs(r["median"] - r["actual"]) - abs(r[comparator] - r["actual"])
        )
    if len(by) < 2:
        return [None, None]
    data = [(sum(by[k]), len(by[k])) for k in sorted(by)]
    rng = Random(20261203)
    boot = []
    for _ in range(2000):
        sample = rng.choices(data, k=len(data))
        boot.append(sum(x for x, n in sample) / sum(n for x, n in sample))
    boot.sort()
    i = floor((0.05 / 3 / 2) * (len(boot) - 1))
    return [round(boot[i], 6), round(boot[-1 - i], 6)]


def comparison(rows):
    results = []
    for cat in YARDAGE:
        eligible = [r for r in rows if r["category"] == cat]
        available = [r for r in eligible if r["median"] is not None]
        scored = [r for r in available if r["actual"] is not None]
        estimates = {m: scores(scored, m) for m in ARMS}
        differences = {}
        for m in ARMS[:-1]:
            errors = [
                abs(r["median"] - r["actual"]) - abs(r[m] - r["actual"]) for r in scored
            ]
            differences[m] = {
                "delta_mae": round(fmean(errors), 6) if errors else None,
                "game": intervals(scored, m, "event"),
                "week": intervals(scored, m, "week"),
            }
        sign = Counter()
        for r in available:
            x, y = r["tactical"] - r["none"], r["equal_game"] - r["none"]
            sign[
                "both_up"
                if x > 0 and y > 0
                else "both_down"
                if x < 0 and y < 0
                else "opposite"
                if x * y < 0
                else "any_equal_raw"
            ] += 1
        d = differences["none"]
        signal = bool(
            scored
            and d["delta_mae"] < 0
            and all(d[k][1] is not None and d[k][1] < 0 for k in ("game", "week"))
        )
        results.append(
            {
                "category": cat,
                "eligible": describe(eligible),
                "available": describe(available),
                "scoring": describe(scored),
                "abstained": len(eligible) - len(available),
                "direction_among_available": dict(sign),
                "points_changed_among_available": sum(
                    r["median"] != r["none"] for r in available
                ),
                "scores": estimates,
                "median_minus_comparator": differences,
                "meets_exploratory_signal_gate": signal,
            }
        )
    return results


def prospective_origins():
    result = []
    for rev, expected_hash in zip(ORIGINS, ORIGIN_HASHES, strict=True):
        p = ROOT / "releases/2026/w13" / rev / "origin.json"
        verify(p, expected_hash)
        d = json.loads(p.read_bytes())
        if d["revision"] != rev:
            raise ValueError("frozen source revision mismatch")
        ps = [dict(zip(d["columns"], r, strict=True)) for r in d["points"]]
        keys = {(r["event"], r["sleeper_id"], r["category"]) for r in ps}
        if len(keys) != len(ps):
            raise ValueError("duplicate original point")
        for r in ps:
            capture = datetime.fromisoformat(d["first_captured_at"])
            issue = datetime.fromisoformat(d["issued_at"])
            kickoff = datetime.fromisoformat(r["kickoff"])
            if not issue <= capture < kickoff or r["scope"] != "OBSERVED_PREGAME":
                raise ValueError("frozen scope or observed chronology disagrees")
        result.append(
            {
                "revision": rev,
                "origin_sha256": sha(p),
                "board_blob": d["board_blob"],
                "issued_at": d["issued_at"],
                "first_captured_at": d["first_captured_at"],
                "points": len(ps),
                "games": len({r["event"] for r in ps}),
                "players": len({r["sleeper_id"] for r in ps}),
                "scopes": dict(Counter(r["scope"] for r in ps)),
            }
        )
    return result


LABEL_FIELDS = ("old_actual", "actual", "grade")
PREDICTOR_FIELDS = (
    "season",
    "week",
    "event",
    "game",
    "player_id",
    "category",
    "team",
    "opponent",
    "position",
    "gsis",
    "historical_provider_issue_utc",
    "history_end_week",
    "fold",
    "none",
    "half",
    "full",
    "tactical",
    "equal_game",
    "median",
    "prior_player_games",
    "prior_player_opportunities",
    "prior_defense_games",
    "distinct_peer_games",
    "peer_rows",
    "history_frame",
    "history_games",
    "recent_point",
)


def feature_projection(row):
    return {k: row[k] for k in PREDICTOR_FIELDS}


def outcome_projection(row):
    return {k: row[k] for k in ("season", *ID, *LABEL_FIELDS)}


def write_rows(path, rows):
    digest = hashlib.sha256()
    count = 0
    with (
        path.open("wb") as f,
        gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as out,
    ):
        for row in rows:
            raw = canonical(row) + b"\n"
            digest.update(raw)
            out.write(raw)
            count += 1
    path.chmod(0o600)
    return {
        "rows": count,
        "canonical_sha256": digest.hexdigest(),
        "gzip_sha256": sha(path),
    }


def run(tactical, peers, grades, history, schedule, private, summary):
    if private.resolve().is_relative_to(ROOT):
        raise ValueError("case-level output belongs outside public repo")
    verify(REG, REG_SHA)
    locks = json.loads(REG.read_bytes())["sources"]
    for p, r in [
        (tactical, locks["provider_cases.json"]),
        (peers, locks["role_peer_cases.json"]),
        (grades, locks["provider-grades.json"]),
        (history, HISTORY_SHA),
        (schedule, SCHEDULE_SHA),
    ]:
        verify(p, r)
    with gzip.open(history, "rt") as f:
        season_rows, history_features = history_stats(json.loads(line) for line in f)
    with gzip.open(schedule, "rt") as f:
        events = schedule_index(csv.DictReader(f))
    rows = list(
        combine(
            *(json.loads(p.read_bytes()) for p in (tactical, peers, grades)),
            events,
            history_features,
        )
    )
    private.mkdir(mode=0o700, parents=True, exist_ok=True)
    case_receipt = write_rows(private / "strong-provider-cases.jsonl.gz", rows)
    predictors = write_rows(
        private / "strong-provider-predictors.jsonl.gz",
        (feature_projection(r) for r in rows),
    )
    labels = write_rows(
        private / "strong-provider-outcomes.jsonl.gz",
        (outcome_projection(r) for r in rows),
    )
    results = {
        "schema": "lab-audit5-advanced/1",
        "registration_commit": REG_COMMIT,
        "registration_sha256": REG_SHA,
        "sources": {
            **locks,
            "player-week-cases.jsonl.gz": HISTORY_SHA,
            "games.csv.gz": SCHEDULE_SHA,
        },
        "case_sha256": case_receipt["canonical_sha256"],
        "case_gzip_sha256": case_receipt["gzip_sha256"],
        "predictors_file": predictors,
        "outcomes_file": labels,
        "coverage": readiness(rows),
        "historical_frame": season_rows,
        "comparison": comparison(rows),
        "original_w13_points": prospective_origins(),
        "models_fitted": 0,
        "learned_ensemble_weights": 0,
        "native_cross_owner_common_oof_point_vectors_in_supplied_panel": 0,
    }
    summary.parent.mkdir(parents=True, exist_ok=True)
    summary.write_bytes(canonical(results) + b"\n")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in (
        "tactical",
        "peers",
        "grades",
        "history",
        "schedule",
        "private",
        "summary",
    ):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    result = run(**vars(args))
    print(
        json.dumps(
            {
                "registration": REG_COMMIT,
                "case_sha256": result["case_sha256"],
                "summary_sha256": sha(args.summary),
                "scores": [
                    (
                        r["category"],
                        r["scoring"]["cases"],
                        r["median_minus_comparator"]["none"],
                    )
                    for r in result["comparison"]
                ],
            },
            sort_keys=True,
        )
    )
