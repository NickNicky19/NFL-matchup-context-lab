"""Replay of the frozen Section 78 probability tails and prespecified support controls."""

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import json
from math import isclose
from pathlib import Path
from statistics import mean, median

import numpy as np

from .s77_recency_strata import snap_group
from .s77_windows import (
    ROOT,
    Timeline,
    digest,
    gz_records,
    history_frame,
    number,
    put,
)
from .s78_mixture_exact import empirical_over


REG = ROOT / "reports/section79/confidence-registration.json"
REG_SHA = "88e94a07a26c4075786539d139a7e8bfd3f82d478b16e5fda41bbcd25a6b17d0"
BASE = "original_preslate"
FORECAST = "forecasts.ndjson.gz"
SOURCE_METHODS = {
    "all-p075": "p75",
    "all-p100": "player",
    "all-p000": "defense",
    "window-all-league": "league",
    "window-all-player-shrink": "player_shrink",
    "window-all-defense-shrink": "defense_shrink",
    "window-all-combined-shrink": "combined_shrink",
}
HALF = Fraction(1, 2)


def registration():
    if digest(REG) != REG_SHA:
        raise ValueError("Changed confidence registration")
    return json.loads(REG.read_text())


def checked_index(evidence):
    for path, sha in registration()["source_sha256"].items():
        if digest(evidence / path) != sha:
            raise ValueError(f"Changed input {path}")
    rows = [
        dict(r, idx=i)
        for i, r in enumerate(gz_records(evidence / "section78/grid/index.ndjson.gz"))
        if r["edition"] == BASE
    ]
    if len(set(r["offer_id"] for r in rows)) != len(rows):
        raise ValueError("Duplicated archived offer")
    return sorted(rows, key=lambda r: (r["week"], r["offer_id"]))


def saved_laws(evidence):
    src = evidence / "section78/mixtures"
    exact = {}
    for cid, method, num, den in gz_records(src / "exact-scores.ndjson.gz"):
        if method in ("all-p075", "all-p100", "all-p000"):
            if (cid, method) in exact:
                raise ValueError("Duplicate exact mass")
            exact[cid, method] = Fraction(num, den)
    masses = defaultdict(dict)
    literal = set()
    for cid, name, point, over, under, push, side, _ in gz_records(src / FORECAST):
        if name == "saved-raw" and number(point):
            literal.add(cid)
        if name not in SOURCE_METHODS or not number(over):
            continue
        if push != 0 or not isclose(over + under, 1, abs_tol=1e-12):
            raise ValueError("Unqualified binary law")
        q = Fraction(str(over))
        if name.startswith("all-p"):
            if side == "abstain":
                if not isclose(over, 0.5, abs_tol=1e-12):
                    raise ValueError("Nonneutral abstention")
                q = HALF
            else:
                confidence = exact.pop((cid, name))
                q = confidence if side == "over" else 1 - confidence
                if not isclose(float(q), over, abs_tol=1e-11):
                    raise ValueError("Original tail and probabilities differ")
        method = SOURCE_METHODS[name]
        if method in masses[cid]:
            raise ValueError("Duplicate model and case")
        masses[cid][method] = q
    if exact:
        raise ValueError("Unmatched exact scores")
    return masses, literal


def credited(label):
    return (
        label["state"] == "qualified offensive appearance"
        and label["offensive_appearance"] is True
        and number(label["actual"])
    )


def earlier_controls(offers, labels, week):
    """Each event receives one vote per category. No same-week label lookup occurs."""
    byline = defaultdict(set)
    credits = defaultdict(set)
    for r in offers:
        if r["week"] >= week or not r["gsis"]:
            continue
        label = labels[r["offer_id"]]
        if not credited(label):
            continue
        actual = label["actual"]
        cat, event, athlete, line = (r[k] for k in ("category", "game", "gsis", "line"))
        if actual != line:
            byline[cat, event, athlete, line].add(int(actual > line))
        if number(r["literal_provider"]):
            credits[cat, athlete, event].add(
                Fraction(str(r["literal_provider"])) - actual
            )
    byplayer = defaultdict(list)
    for (cat, event, athlete, line), outcomes in sorted(byline.items()):
        if len(outcomes) != 1:
            raise ValueError("Conflicting outcome identity")
        byplayer[cat, event, athlete].append(next(iter(outcomes)))
    bygame = defaultdict(list)
    for (cat, event, _), outcomes in byplayer.items():
        bygame[cat, event].append(Fraction(sum(outcomes), len(outcomes)))
    bycat = defaultdict(list)
    for (cat, _), player_rates in bygame.items():
        bycat[cat].append(mean(player_rates))
    prior = {c: (sum(v) + 2) / (len(v) + 4) for c, v in bycat.items()}
    errors = defaultdict(list)
    for (cat, athlete, _), values in sorted(credits.items()):
        if len(values) != 1:
            raise ValueError(
                "Multiple provider residuals for a single athlete/game/category"
            )
        errors[cat, athlete].append(next(iter(values)))
    return prior, {k: mean(v) for k, v in errors.items()}


def component_blocks(timeline, r):
    s, w, player, role, cat, line = (
        r[k] for k in ("season", "week", "gsis", "role", "category", "line")
    )
    history = timeline.prior(s, w, player, role)
    work = timeline.target_work(s, w, player, role)
    if not number(work) or work < 15:
        raise ValueError("Absent original comparable workload")
    blocks = []
    for _, event in timeline.defense_blocks(s, w, r["opponent"], "c", 0):
        peers = timeline.peers[s, r["opponent"], role].get(event, ())
        blocks.append(
            [
                p
                for p in peers
                if number(p.expected) and 0.5 * work <= p.expected <= 2 * work
            ]
        )
    p_score = empirical_over([[g.values.get(cat)] for g in history], line)
    d_score = empirical_over(
        [[g.values.get(cat) for g in peers] for peers in blocks], line
    )
    own = [p for p in history if number(p.values.get(cat))]
    defense = [[p for p in group if number(p.values.get(cat))] for group in blocks]
    return p_score, d_score, own, [group for group in defense if group], history, work


def support(own, defense):
    weights = Counter()
    p_weight = Fraction(3, 4 * len(own))
    for sample in own:
        weights[sample.event, sample.player] += p_weight
    for group in defense:
        if len({g.event for g in group}) != 1:
            raise ValueError("Mixed defensive game block")
        d_weight = Fraction(1, 4 * len(defense) * len(group))
        for sample in group:
            weights[sample.event, sample.player] += d_weight
    if sum(weights.values()) != 1:
        raise ValueError("Donor weights do not conserve mass")
    games, players = Counter(), Counter()
    for (event, athlete), weight in weights.items():
        games[event] += weight
        players[athlete] += weight
    p_keys = {(x.event, x.player) for x in own}
    d_keys = {(x.event, x.player) for group in defense for x in group}
    p_events = {e for e, _ in p_keys}
    d_events = {e for e, _ in d_keys}

    def effective(weights):
        return 1 / sum(v * v for v in weights.values())

    return effective(games), dict(
        game_ess=float(effective(games)),
        player_ess=float(effective(players)),
        appearance_ess=float(effective(weights)),
        personal_games=len(p_keys),
        defensive_games=len(defense),
        defensive_peers=len(d_keys),
        unique_donor_games=len(games),
        overlapping_games=len(p_events & d_events),
        overlapping_appearances=len(p_keys & d_keys),
        shared_athletes=len({p for _, p in p_keys} & {p for _, p in d_keys}),
    )


def shrink(p, game_ess):
    return (game_ess * p + 2) / (game_ess + 4)


def records(evidence, offers):
    masses, literal = saved_laws(evidence)
    if set(masses) - {o["offer_id"] for o in offers}:
        raise ValueError("Alien original offer")
    timeline = Timeline(
        history_frame(gz_records(evidence / "section77/intake/history.ndjson.gz")),
        (
            dict(g, completed=True)
            for g in gz_records(evidence / "section77/intake/schedule.ndjson.gz")
        ),
    )
    labels = {}
    for grade in gz_records(evidence / "section77/intake/labels.ndjson.gz"):
        if grade["offer_id"] in labels:
            raise ValueError("Duplicate grade")
        labels[grade["offer_id"]] = grade
    with np.load(evidence / "section78/grid/features.npz") as archive:
        p_grid, d_grid = (archive[k][0, 0] for k in ("P", "C"))
    for week in sorted({o["week"] for o in offers}):
        prior, residual = earlier_controls(offers, labels, week)
        for r in (o for o in offers if o["week"] == week):
            cid, cat, player, line = (
                r[k] for k in ("offer_id", "category", "gsis", "line")
            )
            if Fraction(str(line)).denominator != 2:
                raise ValueError("Push-capable target")
            p = dict(masses[cid])
            common = (
                all(k in p for k in ("player", "defense", "p75")) and cid in literal
            )
            f = {}
            if common:
                individual, opponent, own, defense, history, work = component_blocks(
                    timeline, r
                )
                if (
                    individual != p["player"]
                    or opponent != p["defense"]
                    or (3 * individual + opponent) / 4 != p["p75"]
                ):
                    raise ValueError("Recomputed donor credits changed original law")
                game_ess, f = support(own, defense)
                values = [o.values[cat] for o in own]
                ps, ds = p_grid[r["idx"]], d_grid[r["idx"]]
                if not isclose(float(individual), ps[1], abs_tol=1e-10) or not isclose(
                    float(opponent), ds[1], abs_tol=1e-10
                ):
                    raise ValueError("Frozen grid disagrees with source")
                m, med = mean(values), median(values)
                pe = residual.get((cat, player))
                f.update(
                    work=work,
                    snap_stability=snap_group(
                        [x.snaps for x in history if x.club == r["team"]]
                    ),
                    personal_sd=float(ps[7]),
                    opponent_sd=float(ds[7]),
                    personal_mean=m,
                    personal_median=med,
                    mean_median_different_directions=(m - line) * (med - line) < 0,
                    earlier_provider_bias=float(pe) if pe is not None else None,
                    earlier_provider_sign="unknown"
                    if pe is None
                    else "positive"
                    if pe > 0
                    else "negative"
                    if pe < 0
                    else "zero",
                    own_known=int(ps[2]),
                    own_eligible=int(ps[3]),
                    opponent_known=int(ds[2]),
                    opponent_eligible=int(ds[3]),
                    own_extreme=individual in (0, 1),
                    opponent_extreme=opponent in (0, 1),
                    component_direction="agree"
                    if (individual - HALF) * (opponent - HALF) > 0
                    else "disagree"
                    if (individual - HALF) * (opponent - HALF) < 0
                    else "neutral component",
                )
                p["neutral"] = HALF
                p["block_shrink4"] = shrink(p["p75"], game_ess)
                p["half_neutral"] = (p["p75"] + HALF) / 2
                if cat in prior:
                    p["earlier_category"] = prior[cat]
            else:
                p = {}
            yield dict(
                id=cid,
                week=week,
                game=r["game"],
                event=r["event"],
                player=player,
                role=r["role"],
                team=r["team"],
                opponent=r["opponent"],
                line=line,
                category=cat,
                common=common,
                p={k: [v.numerator, v.denominator] for k, v in p.items()},
                features=f,
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("freeze", "score"))
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--private", required=True, type=Path)
    parser.add_argument(
        "--public",
        default=ROOT / "reports/section79/confidence-results.json",
        type=Path,
    )
    args = parser.parse_args()
    offers = checked_index(args.evidence)
    if args.phase == "freeze":
        put(args.private / FORECAST, records(args.evidence, offers), immutable=True)
        print(digest(args.private / FORECAST))
    else:
        from .s79_confidence_scores import score

        score(args, offers)


if __name__ == "__main__":
    main()
