"""Earlier-only offense departure from comparable teams' own form before meeting this defense."""

from collections import defaultdict
from fractions import Fraction as F
from statistics import mean
from math import sqrt

from .s81_information_scores import intervals

TARGETS = (
    "neutral_dropback_share",
    "ordinary_dropback_share",
    "pass_att",
    "rec_tgt",
    "other_rush",
    "scramble_play",
    "sack_play",
)
ARMS = ("league", "offense", "matchup", "analog")


def measured(row):
    if (
        min(
            row[k]
            for k in (
                "pass_play",
                "sack_play",
                "scramble_play",
                "other_rush",
                "neutral",
                "neutral_dropback",
            )
        )
        < 0
        or row["neutral_dropback"] > row["neutral"]
    ):
        raise ValueError("Invalid tactical count or neutral denominator")
    drop = row["pass_play"] + row["scramble_play"] + row["sack_play"]
    total = drop + row["other_rush"]
    return dict(
        neutral_dropback_share=F(row["neutral_dropback"], row["neutral"])
        if row["neutral"]
        else None,
        ordinary_dropback_share=F(drop, total) if total else None,
        **{k: F(row[k]) if row[k] is not None else None for k in TARGETS[2:]},
    )


def averages(rows, key, minimum):
    x = [r["v"][key] for r in rows if r["v"][key] is not None]
    return mean(x) if len(x) >= minimum else None


def team_predictions(rows):
    seen = set()
    output = []
    for season in sorted({r["season"] for r in rows}):
        ordered = sorted(
            (dict(r, v=measured(r)) for r in rows if r["season"] == season),
            key=lambda r: (r["week"], r["event"], r["team"]),
        )
        own = defaultdict(list)
        allowed = defaultdict(list)
        past = []
        for week in sorted({r["week"] for r in ordered}):
            cohort = [r for r in ordered if r["week"] == week]
            league = {k: averages(past, k, 1) for k in TARGETS}
            for r in cohort:
                ident = r["event"], r["team"]
                if ident in seen:
                    raise ValueError("Duplicate team-game")
                seen.add(ident)
                hist = own[r["team"]]
                r["pre"] = {k: averages(hist, k, 2) for k in TARGETS}
                r["prior"] = [p["event"] for p in hist]
                if week < 5 or len(hist) < 3:
                    continue
                defense = allowed[r["opponent"]]
                own_style = r["pre"]["ordinary_dropback_share"]
                donors = []
                for d in defense:
                    prev = d["pre"]["ordinary_dropback_share"]
                    if prev is None or own_style is None:
                        continue
                    wt = 1 / (1 + 4 * abs(own_style - prev))
                    donors.append((d, wt))
                forecasts = {}
                for k in TARGETS:
                    base = averages(hist, k, 3)
                    if base is None:
                        continue
                    matched = [
                        (d, w)
                        for d, w in donors
                        if d["v"][k] is not None and d["pre"][k] is not None
                    ]
                    shift = (
                        sum(w * (d["v"][k] - d["pre"][k]) for d, w in matched)
                        / (4 + sum(w for _, w in matched))
                        if len(matched) >= 2
                        else F(0)
                    )
                    new = max(F(0), base + shift)
                    if k.endswith("_share"):
                        new = min(1, new)
                    own8 = averages(hist[-8:], k, 3)
                    def8 = averages(defense[-8:], k, 3)
                    mixture = (
                        (own8 + def8) / 2
                        if own8 is not None and def8 is not None
                        else base
                    )
                    forecasts[k] = dict(
                        league=league[k],
                        offense=base,
                        matchup=mixture,
                        analog=new,
                        n_donors=len(matched),
                    )
                output.append(
                    dict(
                        season=season,
                        week=week,
                        event=r["event"],
                        team=r["team"],
                        opponent=r["opponent"],
                        prior=r["prior"],
                        donor_games=[
                            dict(
                                event=d["event"],
                                offense=d["team"],
                                prior=d["prior"],
                                weight=w,
                                earlier_ordinary_share=d["pre"][
                                    "ordinary_dropback_share"
                                ],
                            )
                            for d, w in donors
                        ],
                        forecasts=forecasts,
                    )
                )
            for r in cohort:
                own[r["team"]].append(r)
                allowed[r["opponent"]].append(r)
            past.extend(cohort)
    return output


def point_stats(errors):
    return dict(
        n=len(errors),
        mae=mean(abs(x) for x in errors) if errors else None,
        rmse=sqrt(mean(x * x for x in errors)) if errors else None,
        bias=mean(errors) if errors else None,
    )


def summarize(teams, forecasts):
    finals = {(r["event"], r["team"]): measured(r) for r in teams}
    metrics, primary, style = [], [], []
    for season in (0, 2025, 2026):
        pool = [r for r in forecasts if season in (0, r["season"])]
        for k in TARGETS:
            data = [
                (r["forecasts"][k], finals[r["event"], r["team"]][k], r)
                for r in pool
                if k in r["forecasts"] and finals[r["event"], r["team"]][k] is not None
            ]
            for method in ARMS:
                errors = [float(f[method] - a) for f, a, r in data]
                metrics.append(
                    dict(
                        season=season,
                        target=k,
                        method=method,
                        games=len({r["event"] for _, _, r in data}),
                        weeks=len({(r["season"], r["week"]) for _, _, r in data}),
                        supported_analog=sum(f["n_donors"] >= 2 for f, _, _ in data),
                        mean_donors=mean(f["n_donors"] for f, _, _ in data),
                        **point_stats(errors),
                    )
                )
            if k == "neutral_dropback_share":
                blocks = [defaultdict(lambda: [0.0, 0]), defaultdict(lambda: [0.0, 0])]
                delta = []
                for f, a, r in data:
                    v = float(abs(f["analog"] - a) - abs(f["offense"] - a))
                    delta.append(v)
                    for bucket, idx in zip(
                        blocks, (r["event"], (r["season"], r["week"]))
                    ):
                        bucket[idx][0] += v
                        bucket[idx][1] += 1
                primary.append(
                    dict(
                        season=season,
                        delta_mae=mean(delta),
                        game_interval=intervals(blocks[0]),
                        week_interval=intervals(blocks[1]),
                    )
                )
        if not season:
            continue
        for t in sorted({r["team"] for r in pool}):
            games = [r for r in pool if r["team"] == t]
            for k in (
                "ordinary_dropback_share",
                "neutral_dropback_share",
                "pass_att",
                "rec_tgt",
                "other_rush",
            ):
                known = [
                    (r["forecasts"][k], finals[r["event"], r["team"]][k])
                    for r in games
                    if k in r["forecasts"]
                    and finals[r["event"], r["team"]][k] is not None
                ]
                b = mean(float(f["offense"]) for f, a in known)
                a = mean(float(a) for f, a in known)
                c = mean(float(f["analog"]) for f, a in known)
                style.append(
                    dict(
                        season=season,
                        team=t,
                        target=k,
                        team_games=len(known),
                        offense_expected=b,
                        analog_expected=c,
                        observed=a,
                        observed_departure=a - b,
                        forecast_departure=c - b,
                        mean_donors=mean(f["n_donors"] for f, _ in known),
                    )
                )
    return metrics, primary, style
