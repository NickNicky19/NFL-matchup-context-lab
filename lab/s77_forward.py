"""Issue and reopen fixed player-versus-defense research for the unstarted Week 13 games."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
import hashlib
import json
from math import isfinite
from pathlib import Path
from statistics import fmean, median

from .evaluate import instant
from .peer_identity import team
from .reproduce_evaluation import alpha_point
from .s77_intake import literal_projection
from .selection_policy import PICK_LIMITS, digest, encoded
from .sources import immutable_write, immutable_revision

ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "reports/section77/forward-registration.json"
MODELS = ("player", "defense", "mixed")
WINDOWS = (4, 8, 12, "all")
CATEGORIES = dict(
    passing_yards="pass_yd",
    pass_completions="pass_cmp",
    passing_attempts="pass_att",
    interceptions="pass_int",
    passing_touchdowns="pass_td",
    rushing_yards="rush_yd",
    rushing_attempts="rush_att",
    receptions="rec",
    receiving_yards="rec_yd",
    rushing_and_receiving_yards="rush_rec_yd",
)
CLOSED_EVENT = "401873096"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def locked(path, expected):
    data = path.read_bytes()
    if sha(data) != expected:
        raise ValueError(f"Source identity changed: {path.name}")
    return data


def source_files(directory, issuance, *, season=2026, week=13):
    meta = json.loads((directory / "source-lock.json").read_bytes())
    inputs = {}
    if (meta["season"], meta["week"]) != (season, week):
        raise ValueError("Unexpected source season or week")
    required = {
        "native-regular",
        "website-board",
        "website-board-commit",
        "espn-scoreboard",
    }
    if set(meta["inputs"]) != required:
        raise ValueError("Incomplete prospective source family")
    immutable_revision(meta["revision"])
    for name, r in meta["inputs"].items():
        data = gzip.decompress((directory / (name + ".json.gz")).read_bytes())
        if (
            sha(data) != r["sha256"]
            or len(data) != r["bytes"]
            or r["status"] != 200
            or not instant(r["started"]) <= instant(r["observed"]) <= instant(issuance)
        ):
            raise ValueError("Unauthenticated or late source receipt")
        inputs[name] = json.loads(data)
    if (inputs["website-board"]["season"], inputs["website-board"]["week"]) != (
        season,
        week,
    ):
        raise ValueError("Producer board season/week differs")
    if (
        inputs["website-board-commit"][0]["sha"] != meta["revision"]
        or ("/" + meta["revision"] + "/") not in meta["inputs"]["website-board"]["url"]
    ):
        raise ValueError("Source commit differs")
    return meta, inputs


def future_games(facts, scoreboard, board, at, *, season=2026, week=13):
    current = {str(e["id"]): e for e in scoreboard["events"]}
    primary = {str(e["id"]): e for e in board["games"]}
    if len(current) != len(scoreboard["events"]) or len(primary) != len(board["games"]):
        raise ValueError("Duplicate event")
    if len({str(g["event"]) for g in facts["games"]}) != len(facts["games"]):
        raise ValueError("Duplicate roster-schedule crosswalk event")
    scoped = {}
    exclusions = {}
    for g in facts["games"]:
        key = str(g["event"])
        e, b = current.get(key), primary.get(key)
        if key == CLOSED_EVENT or instant(g["kickoff"]) <= instant(at):
            exclusions[key] = "kickoff elapsed"
            continue
        if (
            not e
            or not b
            or e["status"]["type"]["state"] != "pre"
            or b["state"] != "pre"
            or b["completed"]
        ):
            exclusions[key] = "pregame state unverified"
            continue
        sides = {
            x["homeAway"]: team(x["team"]["abbreviation"])
            for x in e["competitions"][0]["competitors"]
        }
        if (
            (e["season"]["year"], e["season"]["type"], e["week"]["number"])
            != (season, 2, week)
            or not all(
                team(g[k]) == sides.get(k) == team(b[k]) for k in ("home", "away")
            )
            or not (
                instant(g["kickoff"]) == instant(e["date"]) == instant(b["kickoff"])
            )
        ):
            exclusions[key] = "event identity or kickoff changed"
            continue
        if g["sleeper_game"] in scoped:
            raise ValueError("Repeated native event")
        scoped[g["sleeper_game"]] = g
    return scoped, exclusions


def offered(group, games, roster, observed, *, season=2026, week=13):
    label = group.get("wager_type")
    if label not in CATEGORIES:
        return None, "other target"
    game = games.get(str(group.get("game_id")))
    if game is None:
        return None, "outside eligible future games"
    pid = str(group.get("subject_id"))
    fixed = dict(
        sport="nfl",
        season=str(season),
        season_type="regular",
        outcome_type="over_under",
        subject_type="player",
        line_type="normal",
        status="active",
        game_status="pre_game",
        wager_type=label,
        market_type=f"{label}_over_under_player_{pid}",
    )
    options = group.get("options") or []
    if (
        len(options) != 2
        or any(o.get("metadata") not in ({}, None) for o in options)
        or group.get("metadata") not in ({}, None)
        or {o.get("outcome") for o in options} != {"over", "under"}
        or any(
            any(row.get(k) != v for k, v in fixed.items())
            or str(row.get("subject_id")) != pid
            or str(row.get("game_id")) != game["sleeper_game"]
            for row in [group, *options]
        )
    ):
        return None, "not an active ordinary two-sided same-subject contract"
    update = group.get("updated_at")
    if (
        type(update) not in (float, int)
        or not 0 < update <= instant(observed).timestamp() * 1000
        or instant(observed) >= instant(game["kickoff"])
    ):
        return None, "unqualified source update or observation clock"
    a, b = options
    line = a.get("outcome_value")
    if (
        type(line) not in (int, float)
        or not isfinite(line)
        or line < 0
        or line % 1 != 0.5
        or b.get("outcome_value") != line
    ):
        return None, "unsupported threshold"
    identity = {
        (team(o.get("subject_team")), o.get("subject_position")) for o in options
    }
    ids = [str(o.get("line_id") or "") for o in options]
    if len(identity) != 1 or not all(ids) or len(set(ids)) != 2:
        return None, "unbound or conflicting option identities"
    tm, pos = identity.pop()
    gsis = roster.get((pid, tm, pos), set())
    if (
        len(gsis) != 1
        or pos not in ("QB", "RB", "WR", "TE")
        or tm not in {team(game["home"]), team(game["away"])}
    ):
        return None, "unqualified player, position or team"
    other = team(game["away"]) if tm == team(game["home"]) else team(game["home"])
    terms = {}
    for o in options:
        try:
            price = float(o.get("payout_multiplier"))
        except (ValueError, TypeError):
            return None, "missing option payout form"
        if not isfinite(price) or price <= 0:
            return None, "invalid option payout form"
        terms[o["outcome"]] = {"id": str(o["line_id"]), "source_multiplier": price}
    row = dict(
        game=game["game"],
        event=game["event"],
        kickoff=game["kickoff"],
        season=season,
        week=week,
        player=pid,
        gsis=next(iter(gsis)),
        team=tm,
        opponent=other,
        role=pos,
        category=CATEGORIES[label],
        period="FULL",
        book="sleeper",
        line=line,
        options=terms,
        source_updated_ms=update,
        source_observed=observed,
    )
    row["offer_id"] = digest(
        [
            row[k]
            for k in (
                "season",
                "week",
                "game",
                "gsis",
                "category",
                "period",
                "book",
                "line",
            )
        ]
    )
    return row, None


def history_records(data, roles, *, season=2026, week=13):
    corrections = [
        ((s["event"], team(s["team"]), p), v)
        for s in roles["sides"]
        for p, v in s["roles"].items()
    ]
    changed = dict(corrections)
    if len(changed) != len(corrections):
        raise ValueError("Duplicate event-role correction")
    person, defense = defaultdict(list), defaultdict(list)
    seen = set()
    for h in data:
        if h["season"] != season or not 1 <= h["week"] < week:
            continue
        tm = team(h["team"])
        opp = team(h["opponent"])
        pid = h["gsis_id"]
        key = (h["event"], tm, pid)
        if key in seen:
            raise ValueError("Duplicate historical player-game")
        seen.add(key)
        role = changed.get(key, h["position"])
        if h["appearance"] != "Positive offensive participation" or role not in (
            "QB",
            "RB",
            "WR",
            "TE",
        ):
            continue
        values = dict(h["periods"]["FULL"])
        c = [values.get(k) for k in ("rush_yd", "rec_yd")]
        values["rush_rec_yd"] = (
            sum(c) if all(type(v) in (float, int) for v in c) else None
        )
        row = (h["week"], h["event"], pid, h.get("offense_snaps"), values)
        person[pid, tm, role].append(row)
        defense[opp, role].append(row)
    for group in (person, defense):
        for rows in group.values():
            rows.sort(key=lambda r: r[:3])
    return person, defense


def facts_at(row, window, person, defense, *, week=13):
    first = 1 if window == "all" else week - window
    pos = row["role"]
    cat = row["category"]
    line = row["line"]
    player = [
        r for r in person.get((row["gsis"], row["team"], pos), []) if r[0] >= first
    ]
    snaps = [r[3] for r in player[-3:]]
    exp = (
        median(snaps)
        if len(snaps) == 3 and all(type(s) in (float, int) and s > 0 for s in snaps)
        else None
    )
    vals = [p[4][cat] for p in player if p[4].get(cat) is not None]
    grouped = defaultdict(list)
    for r in defense.get((row["opponent"], pos), []):
        value = r[4].get(cat)
        if (
            r[0] >= first
            and exp is not None
            and r[3] is not None
            and exp / 2 <= r[3] <= exp * 2
            and value is not None
        ):
            grouped[r[1]].append((r[2], value))
    freq = [fmean(v > line for _, v in g) for g in grouped.values()]
    n = len(vals)
    g = len(freq)
    op = (sum(v > line for v in vals) + 2) / (n + 4) if n >= 3 else None
    de = (sum(freq) + 2) / (g + 4) if g >= 3 else None
    pool = [v for group in grouped.values() for _, v in group]

    def stats(values):
        return {
            "known": len(values),
            "over": sum(v > line for v in values),
            "under": sum(v < line for v in values),
            "mean": fmean(values) if values else None,
            "median": median(values) if values else None,
        }

    info = {
        "player": stats(vals),
        "defense": stats(pool),
        "defense_games": g,
        "player_appearances": len(player),
        "expected_snaps": exp,
        "peer_ids": {
            gid: [pid for pid, _ in peers] for gid, peers in sorted(grouped.items())
        },
        "player_games": [v[1] for v in player],
    }
    return info, dict(
        player=op,
        defense=de,
        mixed=(op + de) / 2 if op is not None and de is not None else None,
    )


def make_lists(cases):
    arms = sorted({arm for c in cases for arm in c["decisions"]})
    lists = []
    for arm in arms:
        for side in ("over", "under", "mixed"):
            pool = []
            for row in cases:
                d = row["decisions"].get(arm)
                if d and d["side"] and (side == "mixed" or side == d["side"]):
                    pool.append((-d["rank_score"], row["offer_id"], row["gsis"]))
            unique = []
            seen = set()
            for _, case, player in sorted(pool):
                if player not in seen:
                    unique.append(case)
                    seen.add(player)
            for capacity in (6, 12):
                lists.append(
                    {
                        "model": arm,
                        "side": side,
                        "capacity": capacity,
                        "ordered": unique[:capacity],
                    }
                )
    return lists


def build(directory, facts_path, history_path, issuance):
    reg = json.loads(REG.read_bytes())
    meta, inputs = source_files(directory, issuance)
    keys = reg["source_inputs"]
    facts = json.loads(
        gzip.decompress(locked(facts_path, keys["roster_schedule_facts_gzip_sha256"]))
    )
    hist = json.loads(locked(history_path, keys["prior_credited_player_games_sha256"]))
    rolemapping = ROOT / keys["role_amendment"]
    roles = json.loads(rolemapping.read_bytes())
    people, defenses = history_records(hist, roles)
    board = inputs["website-board"]
    stamp = meta["inputs"]["native-regular"]["observed"]
    if instant(board["generated_at"]) > instant(
        meta["inputs"]["website-board"]["observed"]
    ):
        raise ValueError("Board issued after observation")
    games, excluded = future_games(facts, inputs["espn-scoreboard"], board, issuance)
    roster = defaultdict(set)
    for p in facts["roster"]:
        if p["sleeper_id"] and p["gsis_id"]:
            roster[str(p["sleeper_id"]), team(p["team"]), p["position"]].add(
                p["gsis_id"]
            )
    cards = {}
    for p in board["players"]:
        for q in p["props"]:
            k = (
                str(p["game_id"]),
                str(p["id"]),
                team(p["team"]),
                team(p["opp"]),
                p["pos"],
                q["key"],
            )
            if k in cards:
                raise ValueError("Duplicate Website category")
            cards[k] = p, q
    groups = defaultdict(list)
    skips = Counter()
    for group in inputs["native-regular"]:
        if group.get("sport") != "nfl":
            continue
        row, reason = offered(group, games, roster, stamp)
        if reason:
            skips[reason] += 1
        else:
            groups[row["offer_id"]].append(row)
    cases = []
    for case_id, versions in sorted(groups.items()):
        if len({digest(v) for v in versions}) != 1:
            skips["conflicting repeats of the same exact contract"] += len(versions)
            continue
        row = versions[0]
        skips["identical duplicate presentations"] += len(versions) - 1
        row["windows"] = {}
        decisions = {}
        for w in WINDOWS:
            info, scores = facts_at(row, w, people, defenses)
            row["windows"][str(w)] = info
            for name, score in scores.items():
                decisions[f"{name}-{w}"] = (
                    None
                    if score is None
                    else {
                        "over_score": score,
                        "side": "over"
                        if score > 0.5
                        else "under"
                        if score < 0.5
                        else None,
                        "rank_score": abs(score - 0.5),
                    }
                )
        c = cards.get(
            tuple(
                row[k]
                for k in ("event", "player", "team", "opponent", "role", "category")
            )
        )
        pp = {}
        if c:
            p, q = c
            lit = literal_projection(p, q)
            if (
                lit is not None
                and q.get("forecast_base_source") == "provider_projection"
                and q.get("forecast_base") == lit
            ):
                pp = {
                    "raw": lit,
                    "half": alpha_point(q["key"], lit, q.get("mf"), 0.5),
                    "full": q.get("adj"),
                }
                if pp["full"] != alpha_point(q["key"], lit, q.get("mf"), 1):
                    raise ValueError("Classic full binding differs")
        for arm in ("raw", "half", "full"):
            point = pp.get(arm)
            gap = None if point is None else point - row["line"]
            decisions[arm] = (
                None
                if gap is None
                else {
                    "point": point,
                    "side": "over" if gap > 0 else "under" if gap < 0 else None,
                    "rank_score": abs(gap) / PICK_LIMITS[row["category"]][0],
                }
            )
        row["decisions"] = decisions
        cases.append(row)
    if not games or not cases:
        raise ValueError("No qualified future schedule or exact options")
    lists = make_lists(cases)
    packet = {
        "id": reg["id"],
        "issued_at": issuance,
        "source_lock_sha256": sha((directory / "source-lock.json").read_bytes()),
        "cases": cases,
        "lists": lists,
    }
    coverage = []
    for arm in sorted(cases[0]["decisions"]):
        counts = Counter(
            (c["decisions"][arm] or {}).get("side") or "abstain" for c in cases
        )
        coverage.append(
            dict(
                model=arm,
                eligible=len(cases),
                over=counts["over"],
                under=counts["under"],
                abstentions=counts["abstain"],
                week=13,
                season=2026,
                qualification="prospective statistical directions at an observed threshold",
            )
        )
    compressed = gzip.compress(encoded(packet), mtime=0)
    pub = {
        "id": reg["id"],
        "schema": "s77-public-future-issue/1",
        "season": 2026,
        "week": 13,
        "issued_at": issuance,
        "registration_sha256": sha(REG.read_bytes()),
        "role_source_sha256": sha(rolemapping.read_bytes()),
        "registered_inputs": keys,
        "observations": meta,
        "case_count": len(cases),
        "eligible_games": len(games),
        "games_with_cases": len({c["game"] for c in cases}),
        "distinct_players": len({c["gsis"] for c in cases}),
        "excluded_events": excluded,
        "exclusion_counts": dict(skips),
        "cohort_first_kickoff": min(g["kickoff"] for g in games.values()),
        "case_identity_sha256": digest([c["offer_id"] for c in cases]),
        "ordered_membership_sha256": digest(lists),
        "private_packet_sha256": sha(encoded(packet)),
        "private_gzip_sha256": sha(compressed),
        "coverage": coverage,
        "lists": [
            {
                "model": l["model"],
                "side": l["side"],
                "capacity": l["capacity"],
                "filled": len(l["ordered"]),
                "unfilled": l["capacity"] - len(l["ordered"]),
                "sha256": digest(l["ordered"]),
            }
            for l in lists
        ],
        "games": sorted(g["game"] for g in games.values()),
        "provider_issued_at": board["generated_at"],
        "release_scope": "Requires separate independent pregame persistence readback. Scores are descriptive. Statistical outcomes and venue settlement are separate.",
    }
    return compressed, pub


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for a in ("source", "crosswalk", "history", "private", "public"):
        p.add_argument("--" + a, type=Path, required=True)
    p.add_argument(
        "--issued-at",
        help="For replay only. A first issue always takes its actual clock.",
    )
    args = p.parse_args()
    if args.private.resolve().is_relative_to(ROOT):
        raise ValueError("Private packet must be outside the public checkout")
    if args.issued_at and args.public.resolve().is_relative_to(ROOT):
        raise ValueError("Historical replay cannot issue to the live ledger")
    b, s = build(
        args.source,
        args.crosswalk,
        args.history,
        args.issued_at or datetime.now(timezone.utc).isoformat(),
    )
    immutable_write(args.private, b)
    immutable_write(args.public, encoded(s))
    print(
        s["case_count"],
        s["eligible_games"],
        s["distinct_players"],
        s["private_packet_sha256"],
    )
