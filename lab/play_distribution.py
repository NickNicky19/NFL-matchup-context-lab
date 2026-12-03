"""No-fit joint empirical play forecast, exposed rolling controls and an immutable prospective packet."""

from collections import defaultdict
from datetime import datetime, timezone
from math import log, sqrt
from pathlib import Path
from statistics import mean
import argparse
import json

from . import tactical_inputs as src
from .period_stats import EXCLUSIVE, GROUPS
from .environment_db import start_utc
from .evaluate import instant
from .tactical_credits import team
from .tactical_probability import block_interval
from .tactical_run import verified_archives
from .tactical_study import provider_cases

MODEL = "play-distribution-period-v1"
ARMS = ("league", "offense_history", "offense_recent4", "matchup")
PRIMARY = ("plays", "pass_att", "rush_att")
PERIOD_TARGETS = ("Q1", "Q2", "Q3", "Q4", "H1", "H2", "REG", "FULL")
FLAT = (
    "plays",
    "drives",
    "pass_att",
    "rush_att",
    "sacks_taken",
    "recorded_dropbacks",
    "punts",
    "punt_opportunities",
    "punts_blocked",
    "red_zone",
    "goal_line",
    "neutral",
    "neutral_dropback",
    "third_attempts",
    "third_converted",
    "first_downs_scrimmage",
    "is_motion",
    "is_play_action",
    "is_screen_pass",
    "is_rpo",
    *EXCLUSIVE,
)
OTHER = (
    tuple("rush_location_" + x for x in ("left", "middle", "right", "unknown"))
    + tuple(
        "rush_gap_" + x
        for x in (
            "left end",
            "left tackle",
            "left guard",
            "middle",
            "right guard",
            "right tackle",
            "right end",
            "unknown",
        )
    )
    + tuple("target_location_" + x for x in ("left", "middle", "right", "unknown"))
    + tuple("target_role_" + x for x in ("RB", "WR", "TE", "QB", "FB", "Other", "Unknown"))
    + tuple(
        "target_depth_" + x
        for x in ("behind line", "short 0–9", "intermediate 10–19", "deep 20+", "unknown")
    )
    + tuple("script_" + x for x in ("ahead", "behind", "tied", "pass_ahead", "pass_behind", "pass_tied"))
)
SCORES = ("score_points", "points_offense", "points_defense", "points_special")
ROLE_CATS = (
    ("QB", "pass_yd"),
    ("QB", "pass_att"),
    ("QB", "pass_cmp"),
    ("QB", "pass_td"),
    ("QB", "sacks_taken"),
    ("RB", "rush_yd"),
    ("RB", "rush_att"),
    ("RB", "rec"),
    ("RB", "rec_yd"),
)


def get(path):
    return json.loads(path.read_bytes())


def game_vectors(teams, positions, *, ordinary_chart=False):
    groups = {
        (r["event"], r["team"], r["position"], r["category"], r["period"]): r["actual"] for r in positions
    }
    data = []
    for r in teams:
        st = r["periods"]["FULL"]
        vals = {k: st.get(k, 0) for k in (*FLAT, *OTHER, *SCORES)}
        for k in ("is_motion", "is_play_action", "is_screen_pass", "is_rpo"):
            tactical = st["plays"] - st.get("kneel_play", 0) - st.get("spike_play", 0)
            if ordinary_chart:
                vals[k] = st.get("ordinary_" + k, 0) if st.get("qualified_" + k, 0) == tactical else None
            elif st.get("known_" + k, 0) != tactical:
                vals[k] = None
        for role, cat in ROLE_CATS:
            for per in PERIOD_TARGETS:
                vals[f"{role}.{cat}.{per}"] = groups[r["event"], r["team"], role, cat, per]
        for per, v in r["periods"].items():
            if per != "FULL":
                vals["score_points." + per] = v.get("score_points", 0)
        if "OT" not in r["periods"]:
            vals["score_points.OT"] = 0
        if vals["plays"] != sum(vals[k] for k in EXCLUSIVE):
            raise ValueError("Team sample violates snap composition")
        data.append(dict(week=r["week"], event=r["event"], team=r["team"], opponent=r["opponent"], v=vals))
    return sorted(data, key=lambda r: (r["week"], r["event"], r["team"]))


def scenarios(history, week, t, o):
    if any(r["week"] >= week for r in history):
        raise ValueError("Future game in empirical forecast")
    own = sorted((r for r in history if r["team"] == t), key=lambda r: (r["week"], r["event"]))
    defense = sorted((r for r in history if r["opponent"] == o), key=lambda r: (r["week"], r["event"]))
    if min(len(own), len(defense)) < 3:
        return {}

    def uniform(rows, weight=1.0):
        return [(r, weight / len(rows)) for r in rows]

    return dict(
        league=uniform(history),
        offense_history=uniform(own),
        offense_recent4=uniform(own[-4:]),
        matchup=uniform(own[-8:], 0.5) + uniform(defense[-8:], 0.5),
    )


def law(sample, key):
    return [(r["v"][key], w) for r, w in sample if r["v"].get(key) is not None]


def summarize(values, actual=None):
    if not values:
        return None
    weight = sum(w for _, w in values)
    cumulative = 0
    total = 0.0
    low = high = None
    absolute = 0.0
    spread = 0.0
    for x, w0 in sorted(values):
        p = w0 / weight
        if low is None and cumulative + p >= 0.1 - 1e-12:
            low = x
        if high is None and cumulative + p >= 0.9 - 1e-12:
            high = x
        spread += p * (x * cumulative - total)
        cumulative += p
        total += p * x
        if actual is not None:
            absolute += p * abs(x - actual)
    return dict(
        point=total,
        p10=low,
        p90=high,
        crps=absolute - spread if actual is not None else None,
        source_mass=weight,
    )


def mass_function(values):
    weights = defaultdict(float)
    for value, mass in values:
        weights[value] += mass
    total = sum(weights.values())
    return [[value, weight / total] for value, weight in sorted(weights.items())] if total else []


def unit_denominator(k):
    if k in EXCLUSIVE or k in (
        "red_zone",
        "goal_line",
        "neutral",
        "script_ahead",
        "script_behind",
        "script_tied",
    ):
        return ("plays",)
    if k.startswith("rush_location_") or k.startswith("rush_gap_"):
        return ("scramble_play", "other_rush")
    if k.startswith("target_"):
        return tuple("target_role_" + x for x in ("RB", "WR", "TE", "QB", "FB", "Other", "Unknown"))
    if k.startswith("script_pass_"):
        return ("script_" + k.removeprefix("script_pass_"),)
    if k == "neutral_dropback":
        return ("neutral",)
    if k == "third_converted":
        return ("third_attempts",)
    return ()


def historical(data):
    cases = []
    scores = defaultdict(list)
    point_cache = {}
    for week in range(6, 13):
        h = [r for r in data if r["week"] < week]
        for target in (r for r in data if r["week"] == week):
            arms = scenarios(h, week, target["team"], target["opponent"])
            for k, actual in target["v"].items():
                if actual is None or not arms:
                    continue
                forecasts = {arm: summarize(law(s, k), actual) for arm, s in arms.items()}
                if any(v is None for v in forecasts.values()):
                    continue
                case = dict(
                    week=week,
                    event=target["event"],
                    team=target["team"],
                    opponent=target["opponent"],
                    category=k,
                    actual=actual,
                    forecasts=forecasts,
                )
                cases.append(case)
                for arm, v in forecasts.items():
                    scores[k, arm].append((case, v))
                if k in PRIMARY:
                    point_cache[week, target["event"], target["team"], k] = {
                        a: v["point"] for a, v in forecasts.items()
                    }
    result = []
    for (k, arm), pool in sorted(scores.items()):
        err = [v["point"] - r["actual"] for r, v in pool]
        s = dict(
            category=k,
            model=arm,
            known=len(pool),
            games=len({r["event"] for r, v in pool}),
            weeks=len({r["week"] for r, v in pool}),
            mae=mean(map(abs, err)),
            rmse=sqrt(mean(x * x for x in err)),
            bias=mean(err),
            crps=mean(v["crps"] for r, v in pool),
            interval_coverage=mean(v["p10"] <= r["actual"] <= v["p90"] for r, v in pool),
        )
        dif = [
            abs(e) - abs(r["forecasts"]["offense_history"]["point"] - r["actual"])
            for e, (r, v) in zip(err, pool)
        ]
        s.update(delta_team=mean(dif), season=2026, status="Exposed W6–12, matched teams")
        if k in PRIMARY and arm == "matchup":
            s["game_low"], s["game_high"] = block_interval([r for r, v in pool], dif, "event")
        result.append(s)
    return result, cases, point_cache


def player_volume(website, science, inputs, cache):
    args = verified_archives(website)
    roles = get(inputs / "role_peer_cases.json")
    by = {(r["week"], r["event"], r["player_id"], r["category"]): r for r in roles}
    # Resolve via qualified schedule crosswalk, never from a matching team-name pair.
    events = {r["event"]: r["nflverse_game"] for r in get(inputs / "native_cases.json")}
    result = []
    for r in provider_cases(science):
        w, e, p, c = r["week"], r["event"], r["player_id"], r["category"]
        archived = args.get((w, e, p))
        person = by[w, e, p, c]
        if not archived or not person.get("gsis") or not person.get("target_prior"):
            continue
        own, opp, pos = archived
        g = events.get(e)
        volume = (
            "pass_att"
            if c.startswith("pass_") or c in ("rec", "rec_yd")
            else "rush_att"
            if c.startswith("rush_") and c != "rush_rec_yd"
            else "plays"
        )
        f = cache.get((w, g, own, volume))
        if f is None or f["offense_history"] <= 0:
            continue
        ratio = min(1.25, max(0.75, f["matchup"] / f["offense_history"]))
        result.append(dict(r, volume_ratio=ratio, volume_adjusted=round(r["none"] * ratio, 2)))
    scores = []
    for c in sorted({r["category"] for r in result}):
        issued = [r for r in result if r["category"] == c]
        rows = [r for r in issued if r["actual"] is not None]
        for arm in ("none", "half", "full", "volume_adjusted"):
            err = [r[arm] - r["actual"] for r in rows]
            if err:
                scores.append(
                    dict(
                        category=c,
                        model=arm,
                        season=2026,
                        available=len(issued),
                        known=len(rows),
                        unknown=len(issued) - len(rows),
                        games=len({r["event"] for r in rows}),
                        weeks=len({r["week"] for r in rows}),
                        mae=mean(map(abs, err)),
                        rmse=sqrt(mean(y * y for y in err)),
                        bias=mean(err),
                        delta_raw=mean(abs(y) - abs(r["none"] - r["actual"]) for y, r in zip(err, rows)),
                        status="Exposed W6–12 fixed volume sensitivity",
                    )
                )
    return scores, result


def half_law(rows):
    n = len(rows)
    return [sum(r["halves_100"] == i for r in rows) / n for i in range(3)] if n else None


def half_results(players):
    pool = [r for r in players if r["position"] == "QB" and r["halves_100"] is not None]
    cases = []
    for r in pool:
        if r["week"] < 6:
            continue
        h = [t for t in pool if t["week"] < r["week"]]
        own = [t for t in h if (t["gsis_id"], t["team"]) == (r["gsis_id"], r["team"])]
        own.sort(key=lambda t: (t["week"], t["event"]))
        if len(own) < 3:
            continue
        cases.append(
            {k: r[k] for k in ("week", "team", "event", "gsis_id", "halves_100")}
            | {"player_recent8": half_law(own[-8:]), "league_QB": half_law(h)}
        )
    scores = []
    for arm in ("league_QB", "player_recent8"):
        brier = []
        loss = []
        zero = 0
        for r in cases:
            v = r[arm]
            y = r["halves_100"]
            brier.append(sum((p - int(i == y)) ** 2 for i, p in enumerate(v)))
            if v[y] == 0:
                zero += 1
            else:
                loss.append(-log(v[y]))
        scores.append(
            dict(
                category="0/1/2 regulation halves ≥100 passing yards",
                model=arm,
                eligible=sum(r["week"] >= 6 for r in pool),
                known=len(cases),
                games=len({r["event"] for r in cases}),
                weeks=len({r["week"] for r in cases}),
                brier_sum=mean(brier) if brier else None,
                log_loss=mean(loss) if loss and not zero else None,
                infinite_cases=zero,
                season=2026,
                status="Conditional on offensive appearance, exposed",
            )
        )
    return scores, cases


def make_packet(
    data,
    players,
    board,
    schedule,
    issued,
    bindings,
    *,
    board_revision=src.BOARD,
    source_revisions=None,
    retain_laws=False,
):
    stamp = datetime.fromisoformat(issued)
    cut = stamp
    revisions = src.REVISIONS if source_revisions is None else source_revisions
    if not stamp.tzinfo or cut <= max(datetime.fromisoformat(r["observed_at"]) for r in revisions.values()):
        raise ValueError("Issue must follow evidence collection with a known UTC clock")
    week = int(board.get("week", 13))
    season = int(board.get("season", 2026))
    data = [r for r in data if r["week"] < week]
    players = [r for r in players if r["week"] < week]
    sides = {}
    case_rows = []
    p_rows = []
    samples = {}

    def origin_id(r):
        return r["event"] + "/" + r["team"]

    upcoming_events = set()
    player_ids = set()
    for g in board["games"]:
        key = str(g["id"])
        time = datetime.fromisoformat(g["kickoff"].replace("Z", "+00:00"))
        if g["state"] != "pre" or cut >= time:
            raise ValueError("Expected a fully pregame board")
        if key not in schedule:
            raise ValueError("Missing official upcoming schedule")
        sport = schedule[key]
        if (
            key in upcoming_events
            or sport["espn"] != key
            or sport["game_type"] != "REG"
            or int(sport["season"]) != season
            or int(sport["week"]) != week
            or start_utc(sport) is None
            or instant(start_utc(sport)) != time
        ):
            raise ValueError("Repeated game or independent schedule identity/kickoff mismatch")
        upcoming_events.add(key)
        clubs = [team(g["home"]), team(g["away"])]
        if clubs != [team(sport["home_team"]), team(sport["away_team"])]:
            raise ValueError("Scheduled event side mismatch")
        for t, o in (clubs, clubs[::-1]):
            arms = scenarios(data, week, t, o)
            if "matchup" not in arms:
                raise ValueError("Insufficient earlier history on a scheduled side")
            sc = arms["matchup"]
            key2 = key + "/" + t
            samples[key2] = [(origin_id(r), w) for r, w in sc]
            points = {k: summarize(law(sc, k)) for k in sc[0][0]["v"]}
            for k, v in points.items():
                d = unit_denominator(k)
                denom = sum(points[x]["point"] for x in d) if d and all(points[x] for x in d) else None
                case_rows.append(
                    dict(
                        event=key,
                        nflverse_game=sport["game_id"],
                        team=t,
                        opponent=o,
                        category=k,
                        **{i: v[i] if v else None for i in ("point", "p10", "p90", "source_mass")},
                        share=v["point"] / denom if v and denom else None,
                        share_denominator=" + ".join(d) if d else None,
                        kickoff=g["kickoff"],
                        support_games=len(
                            {r["event"] for r, w in sc if not retain_laws or r["v"].get(k) is not None}
                        ),
                        **(
                            {
                                "empirical_mass": mass_function(law(sc, k)),
                                "pool_games": len({r["event"] for r, w in sc}),
                            }
                            if retain_laws
                            else {}
                        ),
                    )
                )
            for k in PRIMARY:
                sides[key, t, k] = points[k]["point"]
    for athlete in board["players"]:
        pos = athlete["pos"]
        t = team(athlete["team"])
        o = team(athlete["opp"])
        event = str(athlete["game_id"])
        if pos not in GROUPS:
            continue
        identity = (event, str(athlete["id"]))
        if (
            identity in player_ids
            or (event, t, "plays") not in sides
            or (event, o, "plays") not in sides
            or t == o
        ):
            raise ValueError("Duplicate player or invalid team/opponent in forecast event")
        player_ids.add(identity)
        p = bindings.get((t, str(athlete["id"])))
        hist = sorted(
            (r for r in players if p and r["gsis_id"] == p and r["team"] == t and r["position"] == pos),
            key=lambda r: (r["week"], r["event"]),
        )[-8:]
        eligible = len(hist) >= 3
        rec = dict(
            event=event,
            team=t,
            opponent=o,
            position=pos,
            player=athlete["name"],
            player_id=str(athlete["id"]),
            gsis=p,
            sample=[r["event"] for r in hist],
            prior_games=len(hist),
            status="Appearance-conditioned"
            if eligible
            else "Abstained: fewer than three bound prior games",
        )
        output = {}
        if eligible:
            for cat in GROUPS[pos]:
                v = (
                    "pass_att"
                    if cat.startswith("pass_") or cat.startswith("rec")
                    else "rush_att"
                    if cat.startswith("rush_")
                    else "plays"
                )
                team_hist = [r["v"][v] for r in data if r["team"] == t]
                scale = (
                    max(0.75, min(1.25, sides[event, t, v] / mean(team_hist)))
                    if team_hist and mean(team_hist) > 0
                    else 1.0
                )
                for period in PERIOD_TARGETS:
                    vals = [r["periods"][period].get(cat) for r in hist]
                    if any(x is None for x in vals):
                        continue
                    output[cat + "." + period] = mean(vals) * scale
            if pos == "QB":
                output["halves_100_joint"] = half_law(hist)
                output["h1_ge100"] = mean(r["periods"]["H1"]["pass_yd"] >= 100 for r in hist)
                output["h2_ge100"] = mean(r["periods"]["H2"]["pass_yd"] >= 100 for r in hist)
                output["both_ge100"] = output["halves_100_joint"][2]
                output["expected_passer_rating"] = (
                    mean(v for r in hist if (v := r["passer_rating"]) is not None)
                    if any(r["passer_rating"] is not None for r in hist)
                    else None
                )
            if pos == "RB":
                f = [r["first_five_qualified"] for r in hist if r["first_five_qualified"] is not None]
                output["first_five_mean_given_five"] = mean(f) if f else None
                output["p_five_given_appearance"] = len(f) / len(hist)
            metric = {
                "QB": "longest_completion",
                "RB": "longest_rush",
                "TE": "longest_reception",
                "WR": "longest_reception",
            }[pos]
            obs = [r[metric] for r in hist if r[metric] is not None]
            output["longest_given_qualifying_play"] = summarize([(v, 1) for v in obs]) if obs else None
        p_rows.append(dict(rec, forecasts=output))
    return dict(
        schema=1,
        version=MODEL,
        season=season,
        week=week,
        source_board=board_revision,
        feature_source_sha256={k: v["sha256"] for k, v in revisions.items()},
        cutoff_utc=issued,
        issued_utc=issued,
        source_week_end=week - 1,
        forecast_scope="Separate Lab pregame research issue",
        team_forecasts=case_rows,
        player_forecasts=p_rows,
        sampling_support=samples,
    )


def immutable(path, body):
    raw = (json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as f:
            f.write(raw)
    except FileExistsError:
        if path.read_bytes() != raw:
            raise ValueError("Refusing to replace persisted prospective issue")
    return src.digest(raw)


def run(inputs, website, external, science, out, origin, create=False):
    src.private(out)
    teams = get(inputs / "period_team_games.json")
    positions = get(inputs / "period_position_games.json")
    players = get(inputs / "period_player_games.json")
    data = game_vectors(teams, positions)
    schedule_rows = [
        r
        for r in src.table(external, src.SCHEDULE)
        if r["season"] == "2026" and r["week"] == "13" and r["game_type"] == "REG"
    ]
    schedule = {r["espn"]: r for r in schedule_rows}
    if len(schedule) != len(schedule_rows):
        raise ValueError("Duplicate NFL schedule identity")
    lookup = defaultdict(set)
    for r in src.table(external, src.ROLE):
        if r["week"] == "13" and r["sleeper_id"] and r["gsis_id"]:
            lookup[team(r["team"]), r["sleeper_id"]].add(r["gsis_id"])
    board_spec = next(x for x in src.NATIVE["files"] if x["path"] == src.sources.BOARD_PATH)
    board = json.loads(src.check((website / src.sources.BOARD_PATH).read_bytes(), board_spec))
    # The first issuance is created before grading or inspecting historical outcomes here.
    if create and origin.exists():
        raise ValueError("A first issue already exists")
    issued = datetime.now(timezone.utc).isoformat() if create else get(origin)["issued_utc"]
    pkt = make_packet(
        data, players, board, schedule, issued, {k: next(iter(v)) for k, v in lookup.items() if len(v) == 1}
    )
    stamp = immutable(origin, pkt)
    scores, cases, cache = historical(data)
    v_scores, v_cases = player_volume(website, science, inputs, cache)
    h_scores, h_cases = half_results(players)
    for n, body in [
        ("distribution_scores", scores),
        ("distribution_cases", cases),
        ("distribution_vectors", data),
        ("volume_scores", v_scores),
        ("volume_cases", v_cases),
        ("halves_scores", h_scores),
        ("halves_cases", h_cases),
    ]:
        src.put(out / (n + ".json"), body)
    return dict(
        sha256=stamp,
        issued=issued,
        teams=len(pkt["sampling_support"]),
        team_forecasts=len(pkt["team_forecasts"]),
        players=len(pkt["player_forecasts"]),
        supported_players=sum(bool(r["forecasts"]) for r in pkt["player_forecasts"]),
        historical_cases=len(cases),
        half_comparisons=len(h_cases),
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for k in ("inputs", "website", "external", "science", "out", "origin"):
        ap.add_argument("--" + k, type=Path, required=True)
    ap.add_argument("--create", action="store_true")
    print(json.dumps(run(**vars(ap.parse_args())), sort_keys=True))
