"""Matched numerical and statistical-threshold evaluation with dependent uncertainty."""

from collections import Counter, defaultdict
from hashlib import sha256
import math
from statistics import fmean
import numpy as np
from .rs_period_eval_model import ARMS


def rnd(v):
    return round(float(v), 9)


def difference(rows):
    records = []
    for r in rows:
        if r["actual"] is None or "own8" not in r["forecasts"]:
            continue
        y = r["actual"]
        b = int(y >= r["threshold"])
        a = r["forecasts"]["own8"]
        z = r["forecasts"]["mix"]
        records.append(
            (
                r["event"],
                r["week"],
                abs(z["point"] - y) - abs(a["point"] - y),
                (z["p"] - b) ** 2 - (a["p"] - b) ** 2,
            )
        )
    if not records:
        return None
    season, target, period = (rows[0][k] for k in ("season", "target", "period"))
    primary = season == 2026 and period == "REG"
    alpha = 0.05 / 8 if primary else 0.05
    out = dict(
        contract="mix minus own8, negative favors mix",
        cases=len(records),
        primary=primary,
        interval_level=1 - alpha,
        draws=16000,
        mae_difference=rnd(fmean(r[2] for r in records)),
        brier_difference=rnd(fmean(r[3] for r in records)),
    )
    for i, name in ((0, "game"), (1, "week")):
        groups = defaultdict(lambda: [0, 0.0, 0.0])
        for row in records:
            group = groups[row[i]]
            group[0] += 1
            group[1] += row[2]
            group[2] += row[3]
        g = np.array([groups[k] for k in sorted(groups)])
        n = len(g)
        out["distinct_" + name + "s"] = n
        if n < 2:
            out[name + "_cluster_interval"] = None
            continue
        seed = int.from_bytes(
            sha256(
                f"period-control-v1/{season}/{target}/{period}/{name}".encode()
            ).digest()[:8],
            "big",
        )
        rng = np.random.Generator(np.random.PCG64(seed))
        batches = []
        for _ in range(32):
            w = rng.multinomial(n, np.full(n, 1 / n), size=500)
            sums = w @ g
            batches.append(sums[:, 1:] / sums[:, :1])
        qs = np.quantile(np.concatenate(batches), [alpha / 2, 1 - alpha / 2], axis=0)
        out[name + "_cluster_interval"] = {
            label: [rnd(v) for v in qs[:, j]]
            for j, label in enumerate(("mae", "brier"))
        }
        if name == "week":
            leave = g.sum(axis=0) - g
            vals = leave[:, 1:] / leave[:, :1]
            out["leave_one_week_out_range"] = {
                label: [rnd(min(vals[:, j])), rnd(max(vals[:, j]))]
                for j, label in enumerate(("mae", "brier"))
            }
    return out


def counts(rows):
    available = [r for r in rows if "own8" in r["forecasts"]]
    known = [r for r in rows if r["actual"] is not None]
    matched = [r for r in available if r["actual"] is not None]
    return dict(
        eligible=len(rows),
        forecasts=len(available),
        forecast_abstentions=len(rows) - len(available),
        known_outcomes=len(known),
        unknown_outcomes=len(rows) - len(known),
        matched=len(matched),
        positive_threshold_events=sum(r["actual"] >= r["threshold"] for r in matched),
        zero_outcomes=sum(r["actual"] == 0 for r in matched),
        eligible_distinct_players=len({r["player"] for r in rows if r["player"]}),
        distinct_players=len({r["player"] for r in matched if r["player"]}),
        distinct_games=len({r["event"] for r in matched}),
        distinct_weeks=len({r["week"] for r in matched}),
        outcome_states=dict(sorted(Counter(r["outcome_state"] for r in rows).items())),
    )


def grade_arm(rows, arm):
    scored = [
        r
        for r in rows
        if r["actual"] is not None
        and "own8" in r["forecasts"]
        and arm in r["forecasts"]
    ]
    if not scored:
        return None
    bs, logs, err, probs = [], [], [], []
    side = Counter()
    for r in scored:
        f = r["forecasts"][arm]
        p = f["p"]
        y = r["actual"]
        hit = int(y >= r["threshold"])
        if not 0 < p < 1:
            raise ValueError("Endpoint in smoothed threshold score")
        probs.append(p)
        bs.append((p - hit) ** 2)
        logs.append(-math.log(p if hit else 1 - p))
        if f["point"] is not None:
            err.append(f["point"] - y)
        if p == 0.5:
            side["ties"] += 1
        else:
            side[
                ("over" if p > 0.5 else "under")
                + ("_right" if (p > 0.5) == bool(hit) else "_wrong")
            ] += 1
    return dict(
        n=len(scored),
        mae=rnd(fmean(map(abs, err))) if err else None,
        rmse=rnd(math.sqrt(fmean(e * e for e in err))) if err else None,
        signed_bias=rnd(fmean(err)) if err else None,
        mean_probability=rnd(fmean(probs)),
        binary_brier=rnd(fmean(bs)),
        natural_log_loss=rnd(fmean(logs)),
        statistical_directions=dict(sorted(side.items())),
    )


def summarize(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[r["season"], r["target"], r["period"]].append(r)
    return [
        dict(
            season=s,
            target=t,
            period=p,
            threshold=data[0]["threshold"],
            coverage=counts(data),
            scores={arm: v for arm in ARMS if (v := grade_arm(data, arm)) is not None},
            paired=difference(data),
        )
        for (s, t, p), data in sorted(groups.items())
    ]
