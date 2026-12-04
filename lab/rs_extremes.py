"""Chronological fixed sequence-target laws from qualified official player-game credits."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path

from .expanded_controls import allowed_targets
from .tactical_credits import team

ROOT = Path(__file__).resolve().parents[1]
REG = "reports/ranking-supplement/extremes-registration.json"
REG_SHA = "1e74dab1655203b25cb25d85d532e7d0a005559682145c3100a8ac842e2f659b"
REG_COMMIT = "c8a6375ff25f14cfc1e548b104b4db7cd1f26302"
PINS = {
    "derived_players.json": "4c248a23bddc212dc1426561313572e64faa58d0c6ed3a67914639c7f58a86d8",
    "derived_schedule.json": "089fa49bd2cc5b8709aba38d78f470c08c52c960880aff93fd73402ff3ba8fd0",
    "inputs/provider_cases.json": "31836c39ea2973c4fdd58bfe8efdea77692684c88540cced986e6ca29c9b3e4b",
}
FIRST = "rb_first_five"
LONG = "receiver_longest"
ARMS = ("league", "player", "player_league", "opportunity", "opponent", "provider_opportunity")
THRESHOLDS = (10, 20, 30)
NO_QUAL = "N"
TARGETS = {"RB": (FIRST, LONG), "TE": (LONG,), "WR": (LONG,)}


def canonical(row):
    return (json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def pinned(path, digest):
    body = path.read_bytes()
    if sha256(body).hexdigest() != digest:
        raise ValueError(f"Immutable input changed: {path.name}")
    return json.loads(body)


def observed(row, target):
    """Known absence of a qualifying play and unknown credit are distinct."""
    if row is None:
        return None
    if row["appearance"] != "Positive offensive participation":
        raise ValueError("Expected positive offensive use")
    if target == FIRST:
        count = row["periods"]["FULL"]["rush_att"]
        plays = row["plays"]["longest_rush"]
        expected = sum(plays[:5]) if len(plays) >= 5 else None
        if count is None or count != len(plays):
            return None
        if (expected, min(5, len(plays))) != (row["first_five_qualified"], row["first_five_count"]):
            raise ValueError("Official first-five credit reconciliation failed")
    else:
        count = row["periods"]["FULL"]["rec"]
        plays = row["plays"]["longest_reception"]
        expected = max(plays) if plays else None
        if count is None or count != len(plays):
            return None
        if expected != row["longest_reception"]:
            raise ValueError("Official reception maximum reconciliation failed")
    return count, expected if expected is not None else NO_QUAL


def severity(value):
    return 0 if value == NO_QUAL else 1 + sum(value >= t for t in THRESHOLDS)


def bucket(target, count):
    a, b = (4, 9) if target == FIRST else (2, 5)
    return int(count >= a) + int(count >= b)


def normalize(weights):
    den = math.fsum(weights.values())
    return {k: v / den for k, v in weights.items() if v} if den else {}


def mixed(empirical, prior, pseudo):
    if not prior:
        return normalize(empirical)
    weights = Counter(empirical)
    for k, p in prior.items():
        weights[k] += pseudo * p
    return normalize(weights)


def bin_probs(law):
    out = [0.] * 5
    for k, p in law.items():
        out[severity(k)] += p
    return out


def encode_law(law):
    if not math.isclose(math.fsum(law.values()), 1, rel_tol=0, abs_tol=1e-10):
        raise ValueError("Invalid probability mass")
    atoms = [(y, p) for y, p in sorted((k, v) for k, v in law.items() if k != NO_QUAL)]
    action = math.fsum(p for _, p in atoms)
    return dict(
        nonqualification=law.get(NO_QUAL, 0.), yards=atoms, qualification=action,
        conditional_point=math.fsum(y * p for y, p in atoms) / action if action else None,
        joint_thresholds=[math.fsum(p for y, p in atoms if y >= t) for t in THRESHOLDS],
    )


class Earlier:
    def __init__(self):
        self.league = defaultdict(Counter)
        self.buckets = defaultdict(Counter)
        self.defense = defaultdict(dict)
        self.people = []

    def projection(self, hist, target):
        measured = [o for h in hist if (o := observed(h, target)) is not None]
        counts = [o[0] for o in measured[-3:]]
        expected = sum(counts) / 3 if len(counts) == 3 else None
        return Counter(o[1] for o in measured), expected

    def forecast(self, role, target, opp, hist, provider):
        personal, count = self.projection(hist, target)
        group = self.league[role, target]
        games = self.defense[opp, role, target]
        league = normalize(group)
        arms = {"league": league} if league else {}
        support = dict(
            own_qualified_appearances=personal.total(), league_appearances=group.total(),
            earlier_opportunity_mean=count, opponent_distinct_games=len(games),
            opponent_events=sorted(games), provider_opportunity=provider,
            opportunity_stratum=None, opportunity_stratum_n=None,
        )
        if personal.total() < 3 or not league:
            return arms, support
        arms["player"] = normalize(personal)
        arms["player_league"] = mixed(personal, league, 3)
        for name, estimate in (("opportunity", count), ("provider_opportunity", provider)):
            if estimate is None:
                continue
            ix = bucket(target, estimate)
            reference = self.buckets[role, target, ix]
            if name == "opportunity":
                support["opportunity_stratum"] = ix
                support["opportunity_stratum_n"] = reference.total()
            arms[name] = mixed(personal, mixed(reference, league, 12), 3)
        if "opportunity" in arms and len(games) >= 3:
            actual = [math.fsum(v[0][i] for v in games.values()) for i in range(5)]
            expected = [math.fsum(v[1][i] for v in games.values()) for i in range(5)]
            ratios = [(3 + a) / (3 + p) for a, p in zip(actual, expected)]
            arms["opponent"] = normalize({k: p * ratios[severity(k)] for k, p in arms["opportunity"].items()})
        return arms, support

    def update(self, players, foreseen, week):
        # Every targeting/role-history/bin decision for the week is complete before
        # joining final credits or updating defensive exposure for future weeks.
        prior = defaultdict(list)
        for r in self.people:
            prior[r["gsis_id"], r["team"], r["position"]].append(r)
        residuals = defaultdict(list)
        for r in sorted(players, key=lambda x: (x["event"], x["team"], x["gsis_id"])):
            if r["week"] != week:
                raise ValueError("Wrong outcome update week")
            role, player, t = r["position"], r["gsis_id"], r["team"]
            history = prior[player, t, role][-8:]
            for target in TARGETS.get(role, ()):
                ob = observed(r, target)
                if ob is None:
                    continue
                _, expected = self.projection(history, target)
                outcome = ob[1]
                self.league[role, target][outcome] += 1
                if expected is not None:
                    self.buckets[role, target, bucket(target, expected)][outcome] += 1
                forecast = foreseen.get((r["event"], t, player, role, target))
                if forecast is not None:
                    residuals[r["opponent"], role, target, r["event"]].append((severity(outcome), forecast))
        for (opp, role, target, event), pairs in residuals.items():
            by_game = self.defense[opp, role, target]
            if event in by_game:
                raise ValueError("Duplicate defense residual game")
            by_game[event] = (
                [sum(k == i for k, _ in pairs) / len(pairs) for i in range(5)],
                [math.fsum(pred[i] for _, pred in pairs) / len(pairs) for i in range(5)],
            )
        self.people.extend(sorted(players, key=lambda x: (x["event"], x["team"], x["gsis_id"])))


def provider_points(rows):
    values = defaultdict(list)
    for r in rows:
        if r["category"] not in ("rec", "rush_att") or not r.get("gsis") or r.get("none") is None:
            continue
        if r.get("last_feature_week") is None or r["last_feature_week"] >= r["week"]:
            continue
        target = FIRST if r["category"] == "rush_att" else LONG
        k = (str(r["event"]), r["gsis"], team(r["team"]), team(r["opponent"]), r["position"], r["week"], target)
        if math.isfinite(r["none"]) and r["none"] >= 0:
            values[k].append(r["none"])
    # One original observation per exact opportunity, irrespective of numeric agreement.
    return {k: v[0] for k, v in values.items() if len(v) == 1}


def stream(players, sched, provider, *, seasons=(2025, 2026), stop=None):
    unique = {}
    for r in players:
        key = (r["event"], r["team"], r["gsis_id"])
        if key in unique:
            raise ValueError("Duplicate official player-game identity")
        unique[key] = r
    for season in seasons:
        state = Earlier()
        by_week = defaultdict(list)
        for r in players:
            if r["season"] == season:
                by_week[r["week"]].append(r)
        weeks = sorted({int(s["week"]) for s in sched.values() if int(s["season"]) == season})
        for week in weeks:
            if stop and (season, week) > stop:
                continue
            sides = {}
            for event, g in sched.items():
                if (int(g["season"]), int(g["week"])) != (season, week):
                    continue
                h, a = team(g["home_team"]), team(g["away_team"])
                if h in sides or a in sides or h == a:
                    raise ValueError("Ambiguous scheduled team-week")
                sides[h], sides[a] = (event, a), (event, h)
            if any(r["week"] >= week or r["season"] != season for r in state.people):
                raise ValueError("Late historical input")
            precomputed, foreseen = [], {}
            for t, role, pid, past in sorted(allowed_targets(week, state.people, sides)):
                event, opp = sides[t]
                group = past[-8:]
                for target in TARGETS.get(role, ()):
                    espn = str(sched[event]["espn"])
                    p = provider.get((espn, pid, t, opp, role, week, target))
                    arms, support = state.forecast(role, target, opp, group, p)
                    if "opportunity" in arms:
                        foreseen[event, t, pid, role, target] = bin_probs(arms["opportunity"])
                    if week >= 6:
                        precomputed.append(dict(
                            season=season,week=week,event=event,espn=espn,team=t,opponent=opp,
                            role=role,player=pid,target=target,last_feature_week=week-1,
                            prior_player_events=[r["event"] for r in group],support=support,
                            forecasts={k: encode_law(v) for k, v in arms.items()},
                        ))
            for row in precomputed:
                if stop == (season, week):
                    yield row
                else:
                    actual = unique.get((row["event"], row["team"], row["player"]))
                    if actual and actual["position"] != row["role"]:
                        actual = None
                    ob = observed(actual, row["target"])
                    yield row | dict(offensive_appearance=actual is not None, outcome_known=ob is not None,
                                     actual=(ob[1] if ob is not None else None), actual_count=(ob[0] if ob else None))
            if stop != (season, week):
                state.update(by_week[week], foreseen, week)


def inputs(folder):
    pinned(ROOT / REG, REG_SHA)
    return tuple(pinned(folder / path, digest) for path, digest in PINS.items())


def write_cases(path, rows):
    digest, keys = sha256(), sha256()
    with path.open("wb") as raw, gzip.GzipFile(fileobj=raw, filename="", mode="wb", mtime=0, compresslevel=5) as f:
        for r in rows:
            data = canonical(r)
            digest.update(data)
            keys.update(canonical([r[k] for k in ("season","week","event","team","opponent","role","player","target")]))
            f.write(data)
    return dict(case_sha256=digest.hexdigest(), case_keys_sha256=keys.hexdigest(),
                gzip_sha256=sha256(path.read_bytes()).hexdigest())


def main():
    from .rs_extremes_scores import evaluate
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--private", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--provider-bindings", type=Path, help="Verified source-only W6–12 binding edition")
    args = ap.parse_args()
    if args.out.resolve().is_relative_to(ROOT):
        raise ValueError("Private case laws must remain outside public source")
    args.out.mkdir(parents=True, exist_ok=True)
    people, schedule, provider = inputs(args.private)
    points = provider_points(provider)
    metadata = {}
    if args.provider_bindings:
        from . import rs_extremes_provider as verified
        proj = pinned(args.provider_bindings, verified.PROJECTION_SHA)
        points = verified.points_from_projection(provider, proj)
        metadata = {k:v for k,v in proj.items() if k!="rows"}
        metadata["projection_sha256"] = verified.PROJECTION_SHA
    rows = list(stream(people, schedule, points))
    ids = write_cases(args.out / "case-laws.ndjson.gz", rows)
    scores = evaluate(rows)
    scores.update(ids, provider_binding=metadata, reg_sha256=REG_SHA, registration_commit=REG_COMMIT, inputs=PINS, total=len(rows))
    (args.out/"results.json").write_bytes(canonical(scores))
    print(json.dumps(dict(rows=len(rows),primary=scores["primary"],**ids),sort_keys=True))


if __name__ == "__main__":
    main()
