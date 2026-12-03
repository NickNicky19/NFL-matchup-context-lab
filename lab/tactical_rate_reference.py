"""Second implementation of both Week 13 peer products using chronological native events."""

from collections import defaultdict, Counter
from math import floor
from pathlib import Path
import argparse
import json

from . import tactical_inputs as src
from .reproduce_rates import POSITION_CATEGORIES, TEAMS
from .tactical_credits import DEN, measure
from .reproduce_rates import EXPOSURES, observations, verified_int_overlay
from .reproduce_inputs import Inputs, BOARD_REF
from .tactical_ranks import competition

PRIMARY = "opportunity-rate-exploratory-v0"
SECONDARY = "OAR-DIAG-v1"
COUNTS = {"rec", "rush_att", "pass_att", "pass_cmp", "pass_td", "pass_int"}


def fit_prior_weeks(history, primary):
    # (sum output, sum exposure, games) from qualified strictly earlier observations only.
    past = defaultdict(lambda: [0, 0, 0])
    ledger = defaultdict(list)

    def rate(key):
        y, n, g = past[key]
        if g >= 2 and y > 0 and n > 0 and (primary or n >= EXPOSURES[key[2]][1]):
            return y / n

    for week in sorted(history):
        updates = []
        for p in history[week]:
            if week != p.week:
                raise ValueError("Cross-week peer row")
            if not any((measure(p.stats, k) or 0) > 0 for k in ("gp", "off_snp")):
                continue
            for cat in POSITION_CATEGORIES[p.position]:
                key = p.player, p.position, cat
                y = measure(p.stats, cat)
                n = measure(p.stats, DEN[cat])
                ok = (
                    y is not None
                    and n is not None
                    and n > 0
                    and (not primary or cat not in COUNTS or 0 <= y <= n)
                )
                old = rate(key)
                if old is not None and (ok or primary):
                    ledger[p.opponent, p.position, cat].append((p.event, old, y if ok else None, n))
                if ok:
                    updates.append((key, y, n))
        for key, y, n in updates:
            record = past[key]
            record[0] += y
            record[1] += n
            record[2] += 1
    return past, rate, ledger


def estimate(peers, primary, target=None):
    eligible = [v for v in peers if target is None or target * 0.5 <= v[1] <= target * 2]
    used = [v for v in eligible if v[2] is not None and v[3] is not None and v[3] > 0]
    games = len({v[0] for v in used})
    expected = sum(rate * n for _, rate, y, n in used)
    f = None
    if expected > 0 and games >= 3 and (not primary or len(used) >= 0.8 * len(eligible)):
        ratio = sum(v[2] for v in used) / expected
        val = max(0.75, min(1.25, 1 + (ratio - 1) * games / (games + 8)))
        f = round(val, 3) if primary else floor(val * 1000 + 0.5) / 1000
    return dict(factor=f, peer_games=games, peer_rows=len(used), eligible=len(eligible))


def calculate(boards, board, manifest):
    native = {w: observations(b, 2026, w) for w, b in boards.items()}
    supplemented, zeros = verified_int_overlay(manifest, native, 2026)
    props = {
        (str(p["game_id"]), str(p["id"]), q["key"])
        for p in board["players"]
        for q in p.get("props", [])
        if p["pos"] in POSITION_CATEGORIES
        and q["key"] in POSITION_CATEGORIES[p["pos"]]
        and type(q.get("mf")) in (int, float)
        and type(q.get("adj")) in (int, float)
    }
    results = []
    defenses = []
    for name, hist, primary in [(PRIMARY, supplemented, True), (SECONDARY, native, False)]:
        past, rate, ledger = fit_prior_weeks(hist, primary)
        for t in TEAMS:
            for pos, cats in POSITION_CATEGORIES.items():
                for cat in cats:
                    defenses.append(
                        dict(
                            team=t,
                            position=pos,
                            category=cat,
                            model=name,
                            **estimate(ledger[t, pos, cat], primary),
                        )
                    )
        for p in observations(board, 2026, 13):
            for cat in POSITION_CATEGORIES[p.position]:
                if (p.event, p.player, cat) not in props:
                    continue
                key = p.player, p.position, cat
                target = rate(key)
                result = (
                    estimate(ledger[p.opponent, p.position, cat], primary, target)
                    if target is not None
                    else dict(factor=None, peer_rows=0, peer_games=0, eligible=0)
                )
                results.append(
                    dict(
                        event=p.event,
                        player_id=p.player,
                        category=cat,
                        model=name,
                        target_prior_games=past[key][2],
                        **result,
                    )
                )
    competition(defenses, "factor", "rank", ["model", "position", "category"])
    return results, defenses, zeros


def compare(left, right, identity, fields):
    controls = {tuple(r[k] for k in identity): r for r in right}
    if len(controls) != len(right):
        raise ValueError("Duplicate stored peer result")
    for r in left:
        key = tuple(r[k] for k in identity)
        expected = controls.pop(key)
        for a, b in fields:
            if r[a] != expected[b]:
                raise ValueError(f"Peer result mismatch {key} {a}: {r[a]} vs {expected[b]}")
    if controls:
        raise ValueError("Omitted stored peer results")


def run(website, reference, original, out):
    board = json.loads((website / src.sources.BOARD_PATH).read_bytes())
    hist = {
        w: json.loads((website / f"output/data/weeks/2026_w{w:02}.json").read_bytes()) for w in range(1, 13)
    }
    spec = board["history_admission"]["feature_input"]
    rows, teams, zeros = calculate(
        hist, board, json.loads(src.check((website / spec["path"]).read_bytes(), spec))
    )
    common = [(k, k) for k in ("factor", "peer_games", "peer_rows")]
    compare(
        rows,
        json.loads((reference / "live_factors.json").read_bytes()),
        ("event", "player_id", "category", "model"),
        [*common, ("target_prior_games", "target_prior_games"), ("eligible", "eligible_peer_rows")],
    )
    inp = Inputs(original)
    old = inp.read(BOARD_REF, "week.json")
    old_hist = {w: inp.read(BOARD_REF, f"2026_w{w:02}.json") for w in range(1, 13)}
    vintage = inp.read(BOARD_REF, Path(old["history_admission"]["feature_input"]["path"]).name)
    oldrows, oldteams, oldzeros = calculate(old_hist, old, vintage)
    compare(
        oldteams,
        [
            r
            for p in sorted((reference / "adjusted_defense").glob("*.json"))
            for r in json.loads(p.read_bytes())
        ],
        ("team", "position", "category", "model"),
        [*common, ("eligible", "eligible"), ("rank", "rank")],
    )
    compare(
        oldrows,
        [r for p in sorted((reference / "rate_factors").glob("*.json")) for r in json.loads(p.read_bytes())],
        ("event", "player_id", "category", "model"),
        [*common, ("eligible", "eligible"), ("target_prior_games", "prior_games")],
    )
    report = dict(
        current_targets=len(rows),
        current_team_rows=len(teams),
        current_support=dict(Counter(r["model"] for r in rows if r["factor"] is not None)),
        current_supplements=zeros,
        original_targets=len(oldrows),
        original_team_rows=len(oldteams),
        original_supplements=oldzeros,
        original_support=dict(Counter(r["model"] for r in oldrows if r["factor"] is not None)),
        mismatches=0,
    )
    src.private(out)
    for name, data in [
        ("peer_current_reference", rows),
        ("peer_current_defense", teams),
        ("peer_check", report),
    ]:
        src.put(out / (name + ".json"), data)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for k in ("website", "reference", "original", "out"):
        cli.add_argument("--" + k, type=Path, required=True)
    print(json.dumps(run(**vars(cli.parse_args())), sort_keys=True))
