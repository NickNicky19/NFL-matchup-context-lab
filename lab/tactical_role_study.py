"""Fixed workload/efficiency comparability against strong literal-provider controls, without model fitting."""

from collections import Counter, defaultdict
from math import sqrt
from statistics import mean
from pathlib import Path
import argparse
import json

from . import tactical_inputs as src
from .reproduce_rates import POSITION_CATEGORIES
from .tactical_credits import Ledger, DEN, measure, num
from .tactical_run import verified_archives
from .tactical_study import provider_cases, interval


def prior(records):
    if len(records) < 2:
        return None
    y = sum(v for v, n in records)
    n = sum(n for v, n in records)
    return (n / len(records), y / n) if n > 0 and y > 0 else None


def predictions(opp_peers, player, target):
    grouped = defaultdict(list)
    if target:
        for game, peer, peer_prior, y, n in opp_peers:
            if peer == player:
                continue
            weight = 1.0
            for a, b in zip(target, peer_prior):
                weight *= min(a, b) / max(a, b)
            grouped[game].append((weight, y, peer_prior[1] * n))
    gs = len(grouped)
    n = sum(map(len, grouped.values()))
    factors = {}
    if gs >= 3:
        for key in ("peer_rows", "equal_game"):
            observed = expected = 0.0
            for g, peers in sorted(grouped.items()):
                norm = sum(w for w, y, b in peers) if key == "equal_game" else 1.0
                for w, y, b in peers:
                    observed += w * y / norm
                    expected += w * b / norm
            size = gs if key == "equal_game" else n
            if expected > 0:
                factors[key] = max(0.75, min(1.25, 1 + (observed / expected - 1) * size / (size + 8)))
    return factors, gs, n


def compare(cases):
    out = []
    for cat in sorted(DEN):
        universe = [r for r in cases if r["category"] == cat]
        available = [r for r in universe if "equal_game" in r]
        matched = [r for r in available if r["actual"] is not None]
        for arm in ("none", "half", "full", "peer_rows", "equal_game"):
            if not matched:
                err = []
            else:
                err = [r[arm] - r["actual"] for r in matched]
            row = dict(
                category=cat,
                model=arm,
                status="Development-exposed",
                season=2026,
                source_eligible=len(universe),
                case_forecasts=len(available),
                missing_forecast=len(universe) - len(available),
                source_outcomes=sum(r["actual"] is not None for r in universe),
                known=len(matched),
                missing_outcome=sum(r["actual"] is None and r["grade"] != "dnp" for r in available),
                dnp=sum(r["grade"] == "dnp" for r in available),
                games=len({r["event"] for r in matched}),
                weeks=len({r["week"] for r in matched}),
                players=len({r["player_id"] for r in matched}),
            )
            if err:
                raw = mean(abs(r["none"] - r["actual"]) for r in matched)
                row.update(
                    mae=mean(map(abs, err)),
                    bias=mean(err),
                    rmse=sqrt(mean(v * v for v in err)),
                    raw_mae=raw,
                    delta_raw=mean(map(abs, err)) - raw,
                )
                if arm == "equal_game":
                    for unit in ("event", "week"):
                        row[unit + "_low"], row[unit + "_high"] = interval(
                            matched, "none", arm, unit, alpha=0.005
                        )
            outcomes = Counter()
            for r in available:
                line = num(r["line"])
                y = r["actual"]
                if line is None:
                    outcomes["no_line"] += 1
                    continue
                if r[arm] == line:
                    outcomes["side_abstained"] += 1
                    continue
                side = "over" if r[arm] > line else "under"
                state = (
                    "dnp"
                    if r["grade"] == "dnp"
                    else "unknown"
                    if y is None
                    else "push"
                    if y == line
                    else "win"
                    if (y > line) == (side == "over")
                    else "loss"
                )
                outcomes[side + "_" + state] += 1
            row.update(outcomes)
            out.append(row)
    return out


def run(external, website, science, out):
    src.private(out)
    ledger = Ledger(external, external / "play_stats_2026.rds")
    archives = verified_archives(website)
    panel = provider_cases(science)
    by_week = defaultdict(list)
    history = defaultdict(list)
    peers = defaultdict(list)
    for g, t, p in ledger.people:
        by_week[int(ledger.games[g]["week"])].append((g, t, p))
    for week in range(1, 13):
        for r in panel:
            if r["week"] != week:
                continue
            cat = r["category"]
            event = r["event"]
            pid = r["player_id"]
            entry = archives.get((week, event, pid))
            if not entry or cat not in DEN:
                continue
            t, o, pos = entry
            g = ledger.espn.get(event)
            p = ledger.sleeper.get((week, t, pid))
            if not g or not p or not ledger.side(g, t, o) or cat not in POSITION_CATEGORIES.get(pos, ()):
                continue
            target = prior(history[p, t, pos, cat])
            f, n, k = predictions(peers[o, pos, cat], p, target)
            r.update(
                last_feature_week=week - 1,
                opponent=o,
                position=pos,
                team=t,
                gsis=p,
                distinct_peer_games=n,
                peer_count=k,
                target_prior=target,
            )
            for arm, v in f.items():
                r[arm] = round(r["none"] * v, 2)
                r[arm + "_factor"] = v
        pending = []
        for g, t, p in sorted(by_week[week]):
            pos = ledger.position(g, t, p)
            if pos not in POSITION_CATEGORIES:
                continue
            stats, off, _, _ = ledger.person_stats(g, t, p)
            if off is None or off <= 0:
                continue
            for cat in POSITION_CATEGORIES[pos]:
                y = measure(stats, cat)
                n = measure(stats, DEN[cat])
                if y is None or n is None or n <= 0:
                    continue
                key = p, t, pos, cat
                old = prior(history[key])
                if old:
                    peers[ledger.opponent(g, t), pos, cat].append((g, p, old, y, n))
                pending.append((key, (y, n)))
        for key, observation in pending:
            history[key].append(observation)
    result = compare(panel)
    src.put(out / "role_peer_cases.json", panel)
    src.put(out / "role_peer_scores.json", result)
    return {r["category"]: [r["known"], r.get("delta_raw")] for r in result if r["model"] == "equal_game"}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("external", "website", "science", "out"):
        cli.add_argument("--" + key, type=Path, required=True)
    print(json.dumps(run(**vars(cli.parse_args())), sort_keys=True))
