"""Earlier-only fixed team punt comparisons and the registered EPA-rank diagnostic."""

import argparse
from collections import Counter, defaultdict
import gzip
from itertools import product
import json
from math import sqrt
from pathlib import Path
from statistics import fmean

import numpy as np

from .s77_windows import digest, put
from .s83_punt_inputs import EXPECTED_REG, REG, ROOT, require, snapshot

MODELS = (
    "league_history",
    "team_history",
    "offense_defense_mixture",
    "offense_league_mixture",
)
BANDS = ("top", "middle", "bottom")
PUNT_END = {"Punt", "Blocked Punt"}


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def history(rows):
    """Only the strictly earlier rows supplied by the forecast loop may enter here."""
    punts = [r["actual"] for r in rows if r["actual"] is not None]
    epa_known = sum(r["epa_known"] for r in rows)
    plays = sum(r["plays"] for r in rows)
    endings = Counter()
    for row in rows:
        endings.update(row["drive_endings"])
    return dict(
        games=len(rows),
        known_punt_games=len(punts),
        mean_punts=fmean(punts) if punts else None,
        plays=plays,
        epa_known=epa_known,
        epa=round(sum(r["epa_sum"] for r in rows) / epa_known, 5)
        if epa_known
        else None,
        drives=sum(r["drives"] for r in rows),
        endings_known=sum(endings.values()),
        punt_endings=sum(endings[name] for name in PUNT_END),
    )


def rank_teams(summaries, side):
    values = sorted(
        (
            s["epa"]
            for s in summaries.values()
            if s["games"] >= 3 and s["epa"] is not None
        ),
        reverse=side == "offense",
    )
    lookup = {}
    for i, value in enumerate(values, 1):
        lookup.setdefault(value, i)
    return {
        team: lookup[s["epa"]]
        for team, s in summaries.items()
        if s["games"] >= 3 and s["epa"] is not None
    }


def band(rank):
    return BANDS[0] if rank <= 8 else BANDS[1] if rank <= 24 else BANDS[2]


def qualified_groups(off, defense):
    for side in (off, defense):
        if len(side) != 32:
            return "fewer than 32 rankable teams"
        if Counter(map(band, side.values())) != dict(top=8, middle=16, bottom=8):
            return "competition tie crosses a fixed group boundary"
    return "qualified"


def forecast_season(frame):
    """Issue every week in one batch before adding any of that week's results."""
    weeks = defaultdict(list)
    cases, rank_weeks = [], []
    own, forced = defaultdict(list), defaultdict(list)
    league = []
    seen, seen_teamweek, sides = set(), set(), defaultdict(list)
    for r in sorted(frame, key=lambda r: (r["week"], r["event"], r["team"])):
        key = r["event"], r["team"]
        identity = r["week"], r["team"]
        require(
            key not in seen
            and identity not in seen_teamweek
            and r["team"] != r["opponent"],
            "Invalid team-game identity",
        )
        seen.add(key)
        seen_teamweek.add(identity)
        sides[r["event"]].append((r["team"], r["opponent"]))
        weeks[r["week"]].append(r)
    for event, pair in sides.items():
        require(
            len(pair) == 2 and pair[0] == pair[1][::-1],
            "Incomplete reciprocal game " + event,
        )
    for week, slate in sorted(weeks.items()):
        if week >= 6:
            off = {t: history(v) for t, v in own.items()}
            defense = {t: history(v) for t, v in forced.items()}
            off_rank, def_rank = (
                rank_teams(off, "offense"),
                rank_teams(defense, "defense"),
            )
            gate = qualified_groups(off_rank, def_rank)
            lg = fmean(league) if league else None
            rank_weeks.append(
                dict(
                    season=slate[0]["season"],
                    week=week,
                    status=gate,
                    offensive_ranks=len(off_rank),
                    defensive_ranks=len(def_rank),
                )
            )
            for r in slate:
                t, d = r["team"], r["opponent"]
                o = off.get(t) or history([])
                f = defense.get(d) or history([])
                eligible = min(o["known_punt_games"], f["known_punt_games"]) >= 3
                pred = {}
                if eligible:
                    a, b = o["mean_punts"], f["mean_punts"]
                    pred = dict(
                        zip(MODELS, (lg, a, (a + b) / 2, (a + lg) / 2), strict=True)
                    )
                cases.append(
                    dict(
                        season=r["season"],
                        week=week,
                        event=r["event"],
                        team=t,
                        opponent=d,
                        actual=r["actual"],
                        latest_feature_week=max(
                            (s for s in weeks if s < week), default=0
                        ),
                        own=o,
                        forced=f,
                        league_games=len(league),
                        pred=pred,
                        rank_status=gate,
                        offense_rank=off_rank.get(t),
                        defense_rank=def_rank.get(d),
                        offense_group=band(off_rank[t])
                        if gate == "qualified"
                        else None,
                        defense_group=band(def_rank[d])
                        if gate == "qualified"
                        else None,
                    )
                )
        for r in slate:
            own[r["team"]].append(r)
            forced[r["opponent"]].append(r)
            if r["actual"] is not None:
                league.append(r["actual"])
    return cases, rank_weeks, own, forced


def intervals(rows, terms, family):
    """terms yields (cell index, contribution); every entire block stays together in each draw."""
    # A cell indicator can be missing for a case; retain its block in the season sampling frame.
    weights, classify = terms
    result = {}
    for kind, key in (("game", "event"), ("week", "week")):
        keys = sorted({r[key] for r in rows})
        groups = {g: i for i, g in enumerate(keys)}
        n, k = len(keys), len(weights)
        blocks = np.zeros((n, k, 2))
        for r in rows:
            cell = classify(r)
            if cell is None:
                continue
            i, value = cell
            blocks[groups[r[key]], i] += [value, 1]
        total = blocks.sum(axis=0)
        means = np.divide(
            total[:, 0], total[:, 1], out=np.zeros(k), where=total[:, 1] > 0
        )
        result["estimate"] = (
            float(np.dot(weights, means)) if all(total[:, 1] > 0) else None
        )
        contributors = (blocks[:, :, 1] > 0).sum(axis=0)
        draws = []
        if n >= 2 and all(contributors >= 2):
            rng = np.random.default_rng(8304)
            for _ in range(20):
                sampled = blocks[rng.integers(n, size=(500, n))].sum(axis=1)
                nonempty = (sampled[:, :, 1] > 0).all(axis=1)
                vals = sampled[nonempty]
                draws.extend((vals[:, :, 0] / vals[:, :, 1]) @ weights)
        tail = 0.05 / (2 * family)
        bounds = (
            np.quantile(draws, [tail, 1 - tail]).tolist()
            if len(draws) >= 9500
            else [None, None]
        )
        result.update(
            {
                kind + "_low": bounds[0],
                kind + "_high": bounds[1],
                kind + "_valid_draws": len(draws),
                kind + "_contributing": contributors.tolist(),
            }
        )
    return result


def describe(rows):
    return dict(
        cases=len(rows),
        games=len({r["event"] for r in rows}),
        weeks=len({r["week"] for r in rows}),
        distinct_teams=len({r["team"] for r in rows}),
        distinct_opponents=len({r["opponent"] for r in rows}),
    )


def cell_key(r):
    return r["offense_group"], r["defense_group"]


def residual(r):
    return r["actual"] - r["pred"]["offense_defense_mixture"]


def make_groups(season, common):
    cells = []
    for off, defense in product(BANDS, BANDS):
        key = off, defense
        subset = [r for r in common if cell_key(r) == key]
        primary = key == ("bottom", "top")
        family = 6 if primary else 1
        ci = intervals(
            common,
            ([1], lambda r: (0, residual(r)) if cell_key(r) == key else None),
            family,
        )
        actual = fmean(r["actual"] for r in subset) if subset else None
        result = dict(
            season=season,
            offensive_group=off,
            defensive_group=defense,
            sample=len(subset),
            mean_actual=actual,
            residual=ci["estimate"],
            primary_focal_cell=primary,
            interval_level=1 - 0.05 / family,
            **describe(subset),
        )
        result.update({key: value for key, value in ci.items() if key != "estimate"})
        for model in MODELS:
            result[model] = fmean(r["pred"][model] for r in subset) if subset else None
        for side in ("own", "forced"):
            totals = Counter()
            for r in subset:
                for col in ("games", "drives", "endings_known", "punt_endings"):
                    totals[col] += r[side][col]
            result.update({side + "_" + k: v for k, v in totals.items()})
            result[side + "_drives_per_prior_game"] = ratio(
                totals["drives"], totals["games"]
            )
            result[side + "_prior_punt_ending_rate"] = ratio(
                totals["punt_endings"], totals["endings_known"]
            )
        cells.append(result)
    return cells


def summarize(season, cases):
    supported = [r for r in cases if r["pred"]]
    common = [r for r in supported if r["actual"] is not None]
    scores = []
    for model in MODELS:
        err = [r["pred"][model] - r["actual"] for r in common]
        scores.append(
            dict(
                season=season,
                method=model,
                eligible=len(cases),
                supported=len(supported),
                known=len(common),
                abstentions=len(cases) - len(supported),
                ungraded=len(supported) - len(common),
                **describe(common),
                mae=fmean(map(abs, err)) if err else None,
                rmse=sqrt(fmean(x * x for x in err)) if err else None,
                bias=fmean(err) if err else None,
            )
        )
    effects = []
    for m, refs in (
        ("team_history", ["league_history"]),
        ("offense_league_mixture", ["team_history", "league_history"]),
        (
            "offense_defense_mixture",
            ["team_history", "league_history", "offense_league_mixture"],
        ),
    ):
        for ref in refs:
            primary = (m, ref) == ("offense_defense_mixture", "offense_league_mixture")
            ci = intervals(
                common,
                (
                    [1],
                    lambda r: (
                        0,
                        abs(r["pred"][m] - r["actual"])
                        - abs(r["pred"][ref] - r["actual"]),
                    ),
                ),
                6 if primary else 1,
            )
            effects.append(
                dict(
                    season=season,
                    method=m,
                    reference=ref,
                    metric="paired MAE",
                    primary=primary,
                    family_size=6 if primary else 1,
                    **describe(common),
                    **ci,
                )
            )
    groups = make_groups(season, common)
    focal = next(
        v
        for v in groups
        if (v["offensive_group"], v["defensive_group"]) == ("bottom", "top")
    )
    effects.append(
        dict(
            season=season,
            method="bottom offense / top defense",
            reference="offense_defense_mixture",
            metric="actual minus prediction",
            primary=True,
            family_size=6,
            **{
                k: focal[k]
                for k in (
                    "cases",
                    "games",
                    "weeks",
                    "game_low",
                    "game_high",
                    "week_low",
                    "week_high",
                    "game_valid_draws",
                    "week_valid_draws",
                )
            },
            estimate=focal["residual"],
        )
    )
    # Effects are ordered bottom/top, middle/top, bottom/middle, middle/middle as in the registration.
    contrasts = (
        ("bottom", "top"),
        ("middle", "top"),
        ("bottom", "middle"),
        ("middle", "middle"),
    )
    labels = {k: i for i, k in enumerate(contrasts)}
    ci = intervals(
        common,
        (
            [1, -1, -1, 1],
            lambda r: (labels[cell_key(r)], residual(r))
            if cell_key(r) in labels
            else None,
        ),
        6,
    )
    effects.append(
        dict(
            season=season,
            method="bottom-vs-middle offense at top-vs-middle defense",
            reference="offense_defense_mixture",
            metric="residual difference in differences",
            primary=True,
            family_size=6,
            **describe([r for r in common if cell_key(r) in labels]),
            **ci,
        )
    )
    return scores, effects, groups


def score(source, out):
    require(digest(REG) == EXPECTED_REG, "Changed preregistration")
    with gzip.open(source, "rt") as f:
        data = json.load(f)
    require(
        data["registration"] == EXPECTED_REG
        and data["sources"] == json.loads(REG.read_bytes())["inputs_sha256"],
        "Source projection does not match preregistration",
    )
    out.mkdir(exist_ok=True, parents=True)
    all_cases, scores, effects, groups, rank_weeks = [], [], [], [], []
    sources, totals = {}, {}
    original_matches = 0
    for season in (2025, 2026):
        frame = [r for r in data["rows"] if r["season"] == season]
        prior = {(r["event"], r["team"]): r["original"] for r in frame}
        cases, ranks, own, forced = forecast_season(frame)
        for r in cases:
            orig = prior[r["event"], r["team"]]
            predictions = {
                k: v for k, v in r["pred"].items() if k != "offense_league_mixture"
            }
            require(predictions == orig, "Changed original forecasts")
            original_matches += 1
        ss, ee, gg = summarize(season, cases)
        all_cases += cases
        scores += ss
        effects += ee
        groups += gg
        rank_weeks += ranks
        ends = Counter()
        for r in frame:
            ends.update(r["drive_endings"])
        totals[str(season)] = dict(
            whole_team_games=len(frame),
            whole_games=len({r["event"] for r in frame}),
            prior_only_team_games=sum(r["week"] < 6 for r in frame),
            target_scheduled=len(cases),
            rank_ineligible=sum(r["rank_status"] != "qualified" for r in cases),
            target_weeks=sorted({r["week"] for r in cases}),
            epa_known=sum(r["epa_known"] for r in frame),
            tactical_plays=sum(r["plays"] for r in frame),
            represented_drive_endings=dict(sorted(ends.items())),
            unknown_drive_endings=sum(r["unknown_endings"] for r in frame),
            **data["frames"][str(season)],
        )
        if season == 2026:
            w13 = ROOT / "site/data/tactical/team_play_efficiency/2026-w13-01.json"
            audit = json.loads(w13.read_bytes())
            checked = 0
            for side, base in (("offense", own), ("defense", forced)):
                summary = {t: history(v) for t, v in base.items()}
                ranks13 = rank_teams(summary, side)
                for r in audit:
                    if r["side"] != side:
                        continue
                    fresh = summary[r["team"]]
                    require(
                        ranks13[r["team"]] == r["epa_rank"]
                        and all(
                            fresh[k] == r[k]
                            for k in ("epa", "plays", "epa_known", "drives", "games")
                        ),
                        "Existing W13 tactical table mismatch",
                    )
                    checked += 1
            require(checked == 64, "Missing published W13 efficiency reference")
            sources["heldout_table_reproduction"] = dict(
                teams_sides=checked,
                file_sha256=digest(w13),
                fields=["epa", "epa_rank", "plays", "epa_known", "drives", "games"],
                scope="Strictly after W12 readback of the existing 2026 tactical definition; unused in W6–12 forecasting.",
            )
    put(out / "punt-cases.ndjson.gz", all_cases)

    def save(name, obj):
        (out / name).write_text(
            json.dumps(obj, sort_keys=True, indent=2, allow_nan=False) + "\n"
        )

    save("punt-site.json", dict(scores=scores, effects=effects, groups=groups))
    save(
        "punt-results.json",
        dict(
            registration_sha256=EXPECTED_REG,
            input_sha256=digest(source),
            private_cases_sha256=digest(out / "punt-cases.ndjson.gz"),
            site_sha256=digest(out / "punt-site.json"),
            original_memberships_and_three_forecasts_matched=original_matches,
            frames=totals,
            rank_weeks=rank_weeks,
            **sources,
            scope="Retrospective, source-vintage limited statistical counts. No original punt offer or venue settlement. Drive rates pool repeated earlier game histories for the changing weekly matchup mix.",
        ),
    )
    return out / "punt-results.json"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="operation", required=True)
    extract = sub.add_parser("prepare")
    extract.add_argument("--evidence", type=Path, required=True)
    extract.add_argument("--assets", type=Path, required=True)
    extract.add_argument("--inputs", type=Path, required=True)
    evaluate = sub.add_parser("score")
    evaluate.add_argument("--inputs", type=Path, required=True)
    evaluate.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    if args.operation == "prepare":
        snapshot(args.evidence, args.assets, args.inputs)
    else:
        score(args.inputs, args.out)


if __name__ == "__main__":
    main()
