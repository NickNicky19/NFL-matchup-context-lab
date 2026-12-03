"""Evaluate prespecified half-count controls and fixed whole-game receiving-yard blocks."""

from collections import Counter, defaultdict
from functools import lru_cache
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path
from random import Random
from statistics import fmean

from . import expanded_controls as previous
from . import expanded_controls_issue as original
from . import expanded_controls_sources as inputs

ROOT = previous.ROOT
REG = Path("reports/audit5/expanded-registration.json")
REG_COMMIT = "5c8184e9433c3d94ea077dad84b397916251fcaa"
REG_SHA = "1642c2cd2e80b82c11819dbbe46927c0b5a307cef5af9602b0889ef8a376c62f"
HISTORICAL_SHA = "b7d450a40b63e9abd30501d2ad86236dd136f9f102f5f2c08621cac7a16a7339"
PRIMARY = [
    ("half_vs_league", "halves_100", "player_league_shrink3", "league_history", "brier"),
    ("own_block_vs_iid", "longest_reception", "own_volume_game_blocks", "count_mixture_max", "crps"),
    (
        "opponent_increment",
        "longest_reception",
        "opponent_volume_game_blocks",
        "own_volume_game_blocks",
        "crps",
    ),
    ("blend_vs_iid", "longest_reception", "iid_opponent_block_half_blend", "count_mixture_max", "crps"),
]
TAILS = (20, 30)


def protocol(root=ROOT):
    raw = (root / REG).read_bytes()
    if sha256(raw).hexdigest() != REG_SHA:
        raise ValueError("Expanded-control protocol does not match public preregistration")
    return json.loads(raw)


def key(row):
    return tuple(original.case_key(row))


def credit(row):
    return row["periods"]["FULL"]["rec"]


class EarlierEvidence:
    def __init__(self, players):
        self.players = inputs.unique_index(
            players, lambda r: (r["season"], r["event"], r["team"], r["gsis_id"])
        )
        self.rows = tuple(self.players.values())

    @lru_cache(None)
    def exposures(self, season, week, role):
        pools = defaultdict(list)
        league = []
        for r in self.rows:
            if (r["season"], r["position"]) != (season, role) or r["week"] >= week:
                continue
            n = credit(r)
            if n is None or n <= 0:
                continue
            value = (r["event"], n)
            league.append(value)
            pools[r["opponent"]].append(value)
        return league, pools

    def block_history(self, row):
        if row["role"] not in ("WR", "TE") or row["target"] != "longest_reception":
            raise ValueError("Wrong target role")
        if len(set(row["prior_player_events"])) != len(row["prior_player_events"]):
            raise ValueError("Duplicate earlier player event")
        try:
            hist = [
                self.players[(row["season"], game, row["team"], row["player"])]
                for game in row["prior_player_events"]
            ]
        except KeyError as exc:
            raise ValueError("Earlier player/team/game source identity is unbound") from exc
        if any(r["week"] >= row["week"] or r["position"] != row["role"] for r in hist):
            raise ValueError("Late or incompatible role in player history")
        if (
            len(hist) > 8
            or [r["event"] for r in sorted(hist, key=lambda r: (r["week"], r["event"]))]
            != row["prior_player_events"]
        ):
            raise ValueError("Inconsistent order of earlier appearances")
        return [
            (r["event"], credit(r), r["longest_reception"])
            for r in hist
            if r["longest_reception"] is not None
        ]


def weighted_game_law(blocks, expected_count):
    weights = [1 / (1 + abs(n - expected_count)) for _, n, _ in blocks]
    z = sum(weights)
    return previous.discrete_forecast(previous.law([y for _, _, y in blocks], [w / z for w in weights]))


def blend(a, b):
    union = defaultdict(float)
    for x, p in a["law"] + b["law"]:
        union[x] += p / 2
    return previous.discrete_forecast(previous.law(list(union), list(union.values())))


def forecast(row, history):
    if row["target"] == "halves_100":
        return dict(
            row, study="expanded-opportunity-block-v1", source="immutable earlier half-count probabilities"
        )
    if row["target"] != "longest_reception" or row["period"] != "GAME":
        raise ValueError("Wrong expanded target")
    blocks = history.block_history(row)
    n = sum(b[1] for b in blocks)
    eligible = len(blocks) >= 3 and n >= 10
    issued = row["forecasts"]
    if (
        bool(issued.get("count_mixture_max")) != eligible
        or bool(issued.get("earlier_game_max_mean")) != eligible
    ):
        raise ValueError("Original and independently enumerated support differ")
    local = {
        "positive_prior_events": [b[0] for b in blocks],
        "positive_prior_games": len(blocks),
        "positive_prior_catches": n,
    }
    all_forecasts = dict(issued)
    if eligible:
        if any(b[1] <= 0 for b in blocks):
            raise ValueError("Maximum without positive catches")
        own = fmean(b[1] for b in blocks[-3:])
        all_forecasts["own_volume_game_blocks"] = weighted_game_law(blocks, own)
        league, pools = history.exposures(row["season"], row["week"], row["role"])
        against = pools.get(row["opponent"], [])
        n_games = len({g for g, _ in against})
        local.update(
            own_positive_catches=own,
            league_positive_appearances=len(league),
            opponent_positive_appearances=len(against),
            opponent_distinct_games=n_games,
            opponent_events=sorted({g for g, _ in against}),
        )
        if n_games >= 3 and league:
            league_rate = fmean(n for _, n in league)
            opp_rate = (sum(n for _, n in against) + 10 * league_rate) / (len(against) + 10)
            ratio = max(0.75, min(1.25, opp_rate / league_rate))
            adjusted = own * ratio
            local.update(
                league_catch_mean=league_rate,
                opponent_shrunk_catch_mean=opp_rate,
                opponent_volume_ratio=ratio,
                matchup_positive_catches=adjusted,
            )
            challenger = weighted_game_law(blocks, adjusted)
            all_forecasts["opponent_volume_game_blocks"] = challenger
            all_forecasts["iid_opponent_block_half_blend"] = blend(issued["count_mixture_max"], challenger)
    return dict(
        row,
        study="expanded-opportunity-block-v1",
        source="registered pregame role and whole-game catch blocks",
        feature_evidence=local,
        forecasts=all_forecasts,
    )


def previous_cases(path):
    rows = []
    h = sha256()
    for line in gzip.open(path, "rb"):
        h.update(line)
        r = json.loads(line)
        if r["period"] == "GAME" and r["target"] in ("halves_100", "longest_reception"):
            rows.append(r)
    if h.hexdigest() != HISTORICAL_SHA:
        raise ValueError("Original case SHA mismatch")
    if len({key(r) for r in rows}) != len(rows):
        raise ValueError("Duplicate source case")
    return rows


def case_file(path, rows):
    digest = sha256()
    if path.resolve().is_relative_to(ROOT):
        raise ValueError("Owner case forecasts must remain outside public source")
    with path.open("wb") as fp:
        with gzip.GzipFile(fileobj=fp, filename="", mode="wb", mtime=0) as out:
            for r in rows:
                line = original.canonical(r)
                digest.update(line)
                out.write(line)
    return digest.hexdigest()


def aggregate(values):
    if not values:
        return {}
    parent = defaultdict(list)
    for item in values:
        for measure, value in item.items():
            parent[measure].append(value)
    means = {}
    for measure, items in parent.items():
        n_inf = sum(v is None for v in items)
        if n_inf:
            means[measure] = None
            means[measure + "_infinite_cases"] = n_inf
        else:
            means[measure] = fmean(items)
    if "squared_error" in means:
        means["rmse"] = math.sqrt(means.pop("squared_error"))
    return means


def measurements(row, arm):
    y = row["actual"]
    prediction = row["forecasts"][arm]
    scores = previous.scoring(prediction, y)
    scores["mean_point"] = prediction["point"]
    if "law" in prediction:
        for x in TAILS:
            p = sum(prob for v, prob in prediction["law"] if v >= x)
            obs = int(y >= x)
            scores[f"p_ge_{x}"] = p
            scores[f"rate_ge_{x}"] = obs
            scores[f"brier_ge_{x}"] = (p - obs) ** 2
            prob = math.fsum(mass for value, mass in prediction["law"] if (value >= x) == bool(obs))
            scores[f"log_loss_ge_{x}"] = -math.log(prob) if prob > 0 else None
    return scores


def paired_uncertainty(rows, delta):
    by_game = defaultdict(list)
    by_week = defaultdict(list)
    for r, v in zip(rows, delta, strict=True):
        by_game[r["event"]].append(v)
        by_week[r["week"]].append(v)
    clusters = [(len(v), sum(v)) for _, v in sorted(by_game.items())]
    if len(clusters) < 2:
        return dict(game_ci=None, omit_week_range=None)
    rng = Random(20261203)
    samples = []
    for _ in range(3200):
        cluster = rng.choices(clusters, k=len(clusters))
        cnt, total = map(sum, zip(*cluster))
        samples.append(total / cnt)
    samples.sort()
    sums = sum(delta)
    loo = [
        (sums - sum(vals)) / (len(delta) - len(vals)) for vals in by_week.values() if len(vals) < len(delta)
    ]
    return dict(
        game_ci=[samples[math.floor(3199 * 0.05 / 16)], samples[math.ceil(3199 * (1 - 0.05 / 16))]],
        omit_week_range=[min(loo), max(loo)] if loo else None,
    )


def summarize(rows, *, infer=True):
    arms = []
    primary = []
    calibration = []
    sensitivity = []
    for season in sorted({r["season"] for r in rows}):
        for target in ("halves_100", "longest_reception"):
            frame = [r for r in rows if (r["season"], r["target"]) == (season, target)]
            names = sorted({k for r in frame for k, p in r["forecasts"].items() if p})
            if not frame:
                continue
            for name in names:
                available = [r for r in frame if r["forecasts"].get(name)]
                matched = [r for r in available if r["actual"] is not None]
                scores = [measurements(r, name) for r in matched]
                arms.append(
                    dict(
                        season=season,
                        target=target,
                        method=name,
                        eligible=len(frame),
                        forecast_available=len(available),
                        forecast_abstained=len(frame) - len(available),
                        known=sum(r["actual"] is not None for r in frame),
                        scored=len(matched),
                        players=len({r["player"] for r in matched}),
                        games=len({r["event"] for r in matched}),
                        weeks=len({r["week"] for r in matched}),
                        outcome_states=dict(Counter(r["outcome_state"] for r in frame)),
                        scores=aggregate(scores),
                    )
                )
                bins = defaultdict(list)
                for r in available:
                    prediction = r["forecasts"][name]
                    if target == "halves_100":
                        events = [
                            (f"class_{j}", p, None if r["actual"] is None else int(r["actual"] == j))
                            for j, p in enumerate(prediction["p"])
                        ]
                    else:
                        events = [
                            (
                                f"ge_{k}",
                                sum(p for x, p in prediction["law"] if x >= k),
                                None if r["actual"] is None else int(r["actual"] >= k),
                            )
                            for k in TAILS
                        ]
                    for code, prob, observed in events:
                        if not -0.0000001 <= prob <= 1.0000001:
                            raise ValueError("Invalid event probability")
                        band = min(9, int(max(0.0, prob) * 10))
                        bins[code, band].append((prob, observed, r["event"]))
                for (label, band), bs in sorted(bins.items()):
                    obs = [r for r in bs if r[1] is not None]
                    predicted = fmean(x[0] for x in obs) if obs else None
                    actual = fmean(x[1] for x in obs) if obs else None
                    calibration.append(
                        dict(
                            season=season,
                            target=target,
                            method=name,
                            event_class=label,
                            bin_low=band / 10,
                            bin_high=(band + 1) / 10,
                            forecast_available=len(bs),
                            scored=len(obs),
                            games=len({r[2] for r in obs}),
                            predicted=predicted,
                            observed=actual,
                            gap=predicted - actual if obs else None,
                        )
                    )
            for identity, t, challenger, control, metric in PRIMARY:
                if t != target:
                    continue
                common = [r for r in frame if r["forecasts"].get(challenger) and r["forecasts"].get(control)]
                matched = [r for r in common if r["actual"] is not None]
                if not matched:
                    continue
                a = [measurements(r, challenger) for r in matched]
                b = [measurements(r, control) for r in matched]
                delta = [x[metric] - y[metric] for x, y in zip(a, b, strict=True)]
                primary.append(
                    dict(
                        season=season,
                        target=target,
                        contrast=identity,
                        candidate=challenger,
                        baseline=control,
                        metric=metric,
                        frame=len(frame),
                        both_forecasts=len(common),
                        both_scored=len(matched),
                        games=len({r["event"] for r in matched}),
                        players=len({r["player"] for r in matched}),
                        weeks=len({r["week"] for r in matched}),
                        candidate_scores=aggregate(a),
                        baseline_scores=aggregate(b),
                        delta=fmean(delta),
                        **(paired_uncertainty(matched, delta) if infer else {}),
                    )
                )
                if target == "longest_reception":
                    for strat in ("role", "own_pregame_volume"):
                        groups = defaultdict(list)
                        for i, r in enumerate(matched):
                            n = r["feature_evidence"]["own_positive_catches"]
                            cat = (
                                r["role"]
                                if strat == "role"
                                else ("under 4" if n < 4 else "4 to under 7" if n < 7 else "7 or more")
                            )
                            groups[cat].append(i)
                        for value, ix in sorted(groups.items()):
                            sensitivity.append(
                                dict(
                                    season=season,
                                    contrast=identity,
                                    stratification=strat,
                                    value=value,
                                    n=len(ix),
                                    games=len({matched[k]["event"] for k in ix}),
                                    delta=fmean(delta[k] for k in ix),
                                )
                            )
    return dict(arms=arms, primary=primary, reliability=calibration, descriptive_subgroups=sensitivity)


def run(private, prev, out):
    protocol()
    if out.resolve().is_relative_to(ROOT):
        raise ValueError("Protect case records from public publication")
    out.mkdir(parents=True, exist_ok=True)
    players, _, _, _ = inputs.sources(private)
    earlier = EarlierEvidence(players)
    rows = [forecast(r, earlier) for r in previous_cases(prev)]
    content = case_file(out / "case-forecasts.ndjson.gz", rows)
    result = dict(
        schema="expanded-opportunity-block-results/1",
        registration_commit=REG_COMMIT,
        registration_sha256=REG_SHA,
        public_original_cases_sha256=HISTORICAL_SHA,
        expanded_input_lock_sha256=sha256(inputs.LOCK.read_bytes()).hexdigest(),
        case_ndjson_sha256=content,
        case_count=len(rows),
        fit_count=0,
        **summarize(rows),
    )
    previous.dump(out / "results.json", result)
    return result


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", required=True, type=Path)
    parser.add_argument("--prior-cases", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    result = run(args.inputs, args.prior_cases, args.out)
    print(json.dumps({k: result[k] for k in ("case_count", "case_ndjson_sha256", "fit_count")}))
