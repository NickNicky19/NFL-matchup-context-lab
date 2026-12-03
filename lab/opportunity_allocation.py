"""Conserve official team opportunity in each sampled team/player scenario."""

from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import argparse
import json

from . import tactical_inputs as src
from .evaluate import instant
from .play_distribution import get, immutable, summarize
from .play_grade import load_packet

MODEL = "coherent-opportunity-allocation-v1"
REL = Path("evidence-public/play-distribution/2026-w13-allocations-v1.json")
WITNESS = Path("docs/receipts/play-distribution-2026-w13-allocations.json")
CATEGORIES = ("pass_att", "rush_att", "rec_tgt")
OTHER = "other"


def credit_book(rows, games):
    totals = defaultdict(Counter)
    seen = set()
    for event, play, _, _, entries in rows:
        if event not in games:
            continue
        if (event, play) in seen:
            raise ValueError("Duplicate official credit play")
        seen.add((event, play))
        for team, player, stats in entries:
            for cat in CATEGORIES:
                value = stats.get(cat, 0)
                if value < 0 or int(value) != value:
                    raise ValueError("Official opportunity credits must be nonnegative integers")
                if value:
                    totals[event, team, cat][player or OTHER] += value
    return totals


def contributions(counts, named, total):
    if sum(counts.values()) != total:
        raise ValueError("Player and unassigned credits do not reconcile to the independent team box")
    out = {p: counts.get(p, 0) for p in named}
    out[OTHER] = total - sum(out.values())
    if out[OTHER] < 0:
        raise ValueError("Issued opportunities exceed the team budget")
    return out


def scenario_law(own, against, named):
    """Own games retain the joint allocation; opposing team volumes share past offensive usage."""
    if min(len(own), len(against)) < 3:
        raise ValueError("Insufficient earlier team history")
    samples = []
    for event, value, counts in own:
        vector = contributions(counts, named, value)
        samples.append((1 / (2 * len(own)), event, event, value, vector))
    positive = [(e, total, contributions(counts, named, total)) for e, total, counts in own if total > 0]
    for event, total in against:
        if positive:
            for share_event, share_total, counts in positive:
                vector = {p: total * n / share_total for p, n in counts.items()}
                samples.append((1 / (2 * len(against) * len(positive)), event, share_event, total, vector))
        else:
            samples.append(
                (
                    1 / (2 * len(against)),
                    event,
                    None,
                    total,
                    {p: total if p == OTHER else 0 for p in (*named, OTHER)},
                )
            )
    for _, _, _, total, vector in samples:
        if any(v < 0 for v in vector.values()) or abs(sum(vector.values()) - total) > 1e-9:
            raise ValueError("Prospective team/player scenario fails conservation")
    if abs(sum(w for w, *_ in samples) - 1) > 1e-10:
        raise ValueError("Prospective scenario weights must sum to one")
    return samples


def summary(values):
    out = summarize(values)
    return {k: out[k] for k in ("point", "p10", "p90")}


def allocation_document(original, teams, plays, now, parent_sha, registration_sha):
    if (
        not instant(original["issued_utc"])
        < instant(now)
        < min(instant(r["kickoff"]) for r in original["team_forecasts"])
    ):
        raise ValueError("Allocation must be independently issued before all original kickoffs")
    hist = sorted(
        (r for r in teams if r["week"] < original["week"]), key=lambda r: (r["week"], r["event"], r["team"])
    )
    by = {(r["event"], r["team"]): r for r in hist}
    if len(by) != len(hist):
        raise ValueError("Duplicate team-game")
    credits = credit_book(plays, {g for g, _ in by})
    sides = {(r["event"], r["team"]): r for r in original["team_forecasts"] if r["category"] == "plays"}
    roster = defaultdict(dict)
    abstained = []
    for r in original["player_forecasts"]:
        key = r["event"], r["team"]
        if key not in sides:
            raise ValueError("Player does not bind to an issued team side")
        if not r["forecasts"]:
            abstained.append({k: r[k] for k in ("event", "team", "player_id", "position", "status")})
            continue
        p = r["gsis"]
        if not p or p in roster[key] or r["prior_games"] < 3:
            raise ValueError("Ambiguous eligible identity or insufficient prior support")
        roster[key][p] = r
    groups = []
    for key, s in sorted(sides.items()):
        event, team = key
        named = sorted(roster[key])
        own = [r for r in hist if r["team"] == team][-8:]
        against = [r for r in hist if r["opponent"] == s["opponent"]][-8:]
        for cat in CATEGORIES:
            if any(not r["qualified"].get(cat) for r in (*own, *against)):
                raise ValueError("Incomplete underlying team opportunity budget")
            budget = lambda r: r["periods"]["FULL"].get(cat, 0)
            law = scenario_law(
                [(r["event"], budget(r), credits[r["event"], r["team"], cat]) for r in own],
                [(r["event"], budget(r)) for r in against],
                named,
            )
            rows = []
            for p in (*named, OTHER):
                person = roster[key].get(p)
                attrs = (
                    {
                        "gsis": p,
                        "player_id": person["player_id"],
                        "player": person["player"],
                        "position": person["position"],
                    }
                    if person
                    else {
                        "gsis": None,
                        "player_id": OTHER,
                        "player": "All remaining or unassigned",
                        "position": None,
                    }
                )
                rows.append(attrs | summary([(v[p], w) for w, _, _, _, v in law]))
            total = summary([(n, w) for w, _, _, n, _ in law])
            if abs(sum(r["point"] for r in rows) - total["point"]) > 1e-9:
                raise ValueError("Frozen mean player opportunities fail conservation")
            groups.append(
                dict(
                    event=event,
                    nflverse_game=s["nflverse_game"],
                    team=team,
                    opponent=s["opponent"],
                    kickoff=s["kickoff"],
                    category=cat,
                    budget=total,
                    members=rows,
                    scenarios=[
                        {"volume_game": e, "shares_game": a, "weight": w, "budget": n}
                        for w, e, a, n, _ in law
                    ],
                )
            )
    return dict(
        schema=1,
        version=MODEL,
        season=original["season"],
        week=original["week"],
        issued_utc=now,
        cutoff_utc=now,
        parent_sha256=parent_sha,
        registration_sha256=registration_sha,
        feature_source_sha256=original["feature_source_sha256"],
        groups=groups,
        abstentions=abstained,
    )


def generate(inputs, root, create=False):
    original, witness = load_packet(root)
    dest = root / REL
    if create and dest.exists():
        raise ValueError("Allocation issue already exists")
    issued = datetime.now(timezone.utc).isoformat() if create else get(dest)["issued_utc"]
    reg = root / f"docs/registrations/{MODEL}.json"
    packet = allocation_document(
        original,
        get(inputs / "period_team_games.json"),
        get(inputs / "period_credit_plays.json"),
        issued,
        witness["sha256"],
        src.digest(reg.read_bytes()),
    )
    return immutable(dest, packet), packet


def load(root):
    from .selection_git import verified_history

    b = (root / REL).read_bytes()
    packet = json.loads(b)
    evidence = get(root / WITNESS)
    first = verified_history(root, WITNESS)
    if (
        not first
        or first["commit"] != "12bf0d4ceb74b8eb0a54466a9182d3673917764f"
        or (src.digest(b), len(b), packet["issued_utc"])
        != (evidence["sha256"], evidence["bytes"], evidence["issued_utc"])
    ):
        raise ValueError("Allocation differs from independently persisted first witness")
    if instant(first["committed_at"]) >= min(instant(g["kickoff"]) for g in packet["groups"]):
        raise ValueError("First allocation witness was late")
    return packet


def grade(packet, teams, plays):
    """Score opportunity credited to a GSIS in a certified game, including no credited opportunities."""
    actuals = {(r["event"], r["team"]): r for r in teams}
    if len(actuals) != len(teams):
        raise ValueError("Duplicate allocation outcome")
    credits = credit_book(plays, {event for event, _ in actuals})
    rows = []
    for g in packet["groups"]:
        key = g["nflverse_game"], g["team"]
        observed = actuals.get(key)
        cat = g["category"]
        if not observed or not observed["qualified"].get(cat):
            continue
        total = observed["periods"]["FULL"].get(cat, 0)
        forecast = g["budget"]["point"]
        rows.append(
            dict(
                event=g["event"],
                team=g["team"],
                opponent=g["opponent"],
                category=cat,
                model=packet["version"],
                point=forecast,
                actual=total,
                error=forecast - total,
            )
        )
        counts = credits[*key, cat]
        if any(not p or not p.startswith("00-") for p in counts):
            continue
        named = [r["gsis"] for r in g["members"] if r["gsis"]]
        values = contributions(counts, named, total)
        for m in g["members"]:
            y = values[m["gsis"] or OTHER]
            rows.append(
                dict(
                    event=g["event"],
                    team=g["team"],
                    opponent=g["opponent"],
                    category=cat,
                    model=packet["version"],
                    player=m["player"],
                    player_id=m["player_id"],
                    position=m["position"],
                    point=m["point"],
                    actual=y,
                    error=m["point"] - y,
                )
            )
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", required=True, type=Path)
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    sha, packet = generate(args.inputs, src.ROOT, args.create)
    print(
        json.dumps(
            dict(
                sha256=sha,
                issued=packet["issued_utc"],
                groups=len(packet["groups"]),
                scenarios=sum(len(g["scenarios"]) for g in packet["groups"]),
            )
        )
    )
