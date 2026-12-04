"""Compare long personal and opponent windows on genuine historical sequence outcomes."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

from . import s77_expanded as prior
from .selection_policy import encoded
from .sources import immutable_write

ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "reports/section78/expanded-registration.json"
WINDOWS = (0, *range(2, 18))
CLOCKS = ("calendar", "count")
TARGETS = {"rb_first_five": "RB", "receiver_longest": "RB/TE/WR"}
YEARS = (2025, 2026)


def checked(path, source_lock):
    if prior.digest(path) != source_lock:
        raise ValueError(f"Source digest differs for {path.name}")
    return path


def freeze(evidence, previous, out):
    """The earlier-frame projection reads only case identities from the previous score containers."""
    if out.resolve().is_relative_to(ROOT):
        raise ValueError("Case arrays require an owner-private path")
    out.mkdir(parents=True, exist_ok=True)
    locks = json.loads(REG.read_bytes())["source_locks"]
    player_path = "audit4/expanded/derived_players.json"
    players = json.loads(
        checked(evidence / player_path, locks[player_path]).read_bytes()
    )
    manifest = {}
    for target, role in TARGETS.items():
        spec = prior.Spec(target, "FULL", 20, role)
        own, defense, _, _ = prior.make_sources(players, spec, {})
        for year in YEARS:
            old = f"{year}-{target}-FULL.npz"
            with np.load(
                checked(previous / old, locks[f"section77/expanded/{old}"])
            ) as s:
                keys = s["keys"]
            arr = np.full((len(keys), 2, 2, len(WINDOWS), 4), np.nan)
            for i, (season, w, event, team, opp, position, player) in enumerate(keys):
                if int(season) != year:
                    raise ValueError("Season mismatch")
                week = int(w)
                for side, series in enumerate(
                    (
                        own.get((year, team, position, player)),
                        defense.get((year, opp, position)),
                    )
                ):
                    if series is None:
                        continue
                    for c, clock in enumerate(("cal", "count")):
                        for j, length in enumerate(WINDOWS):
                            v = series.law(week, clock if length else "all", length)
                            if v is not None:
                                arr[i, c, side, j] = [*v[0][:3], v[1]]
            path = out / f"{year}-{target}.npz"
            from io import BytesIO

            stream = BytesIO()
            np.savez_compressed(
                stream, keys=keys, components=arr, windows=np.array(WINDOWS)
            )
            immutable_write(path, stream.getvalue())
            manifest[path.name] = dict(
                cases=len(keys),
                sha256=prior.digest(path),
                case_order_sha256=hashlib.sha256(encoded(keys.tolist())).hexdigest(),
            )
    immutable_write(
        out / "freeze.json",
        encoded(
            dict(
                id="s78-expanded-long-histories-v1",
                registration_sha256=prior.digest(REG),
                files=manifest,
            )
        ),
    )


def estimate(components, clock, player, defense):
    a = components[:, clock, 0, WINDOWS.index(player), :3]
    b = components[:, clock, 1, WINDOWS.index(defense), :3]
    v = (a + b) / 2
    point = np.divide(v[:, 0], v[:, 1], out=np.full(len(v), np.nan), where=v[:, 1] > 0)
    return np.column_stack((point, v[:, 2], v[:, 1]))


def cluster(delta, groups, simultaneous=False):
    if not len(delta):
        return None
    ids, ix = np.unique(groups, return_inverse=True)
    if len(ids) < 2:
        return None
    n = np.bincount(ix)
    sums = np.bincount(ix, weights=delta)
    if simultaneous:
        rng = np.random.default_rng(7817)
        # Chunking bounds peak RAM while preserving the identical seeded draw sequence.
        samples = []
        for _ in range(24):
            draw = rng.integers(len(ids), size=(500, len(ids)))
            samples.append(sums[draw].sum(axis=1) / n[draw].sum(axis=1))
        return np.quantile(np.concatenate(samples), [0.05 / 8, 1 - 0.05 / 8]).tolist()
    k = len(n)
    m = delta.mean()
    se = np.sqrt(k / (k - 1) * np.sum((sums - m * n) ** 2)) / len(delta)
    return [float(m - 1.95996398454 * se), float(m + 1.95996398454 * se)]


def scores(test, baseline, outcomes, keys, primary=False):
    y, h, q = outcomes.T
    available = np.isfinite(test[:, 1])
    known = np.isfinite(h)
    matched = available & known & np.isfinite(baseline[:, 1])
    val, ref, obs = test[matched, 1], baseline[matched, 1], h[matched]
    a = (val - obs) ** 2
    b = (ref - obs) ** 2
    d = a - b
    mean = lambda x: float(np.mean(x)) if len(x) else None
    ny = np.isfinite(y) & np.isfinite(test[:, 0]) & np.isfinite(baseline[:, 0])
    err = test[ny, 0] - y[ny]
    old = baseline[ny, 0] - y[ny]
    likelihood = np.where(obs == 1, val, 1 - val)
    zero = int((likelihood == 0).sum())
    over = val > 0.5
    under = val < 0.5
    result = dict(
        eligible=len(h),
        supported=int(available.sum()),
        known=int(known.sum()),
        unknown=int((~known).sum()),
        matched=len(obs),
        games=len(set(keys[matched, 2])),
        players=len(set(keys[matched, 6])),
        weeks=sorted(set(map(int, keys[matched, 1]))),
        brier=mean(a),
        baseline_brier=mean(b),
        delta_brier=mean(d),
        game_95=cluster(d, keys[matched, 2]),
        week_95=cluster(d, keys[matched, 1]),
        numerical_matched=int(ny.sum()),
        mae=mean(abs(err)),
        baseline_mae=mean(abs(old)),
        rmse=float(np.sqrt(np.mean(err**2))) if len(err) else None,
        bias=mean(err),
        baseline_rmse=float(np.sqrt(np.mean(old**2))) if len(old) else None,
        baseline_bias=mean(old),
        reach_brier=mean((test[matched, 2] - q[matched]) ** 2),
        direction_ties=int((val == 0.5).sum()),
        over_wins=int((over & (obs == 1)).sum()),
        over_losses=int((over & (obs == 0)).sum()),
        under_wins=int((under & (obs == 0)).sum()),
        under_losses=int((under & (obs == 1)).sum()),
        natural_log_loss=mean(-np.log(likelihood)) if not zero else None,
        zero_mass_errors=zero,
    )
    if primary:
        result.update(
            game_adjusted=cluster(d, keys[matched, 2], True),
            week_adjusted=cluster(d, keys[matched, 1], True),
        )
    return result


def designs(clock):
    long_lengths = (0, *range(4, 18))
    yield from ((p, d) for p in long_lengths for d in long_lengths)
    yield (3, 3)
    if clock == "calendar":
        yield (2, 2)


def grade(previous, out, public):
    locks = json.loads(REG.read_bytes())["source_locks"]
    frozen = json.loads((out / "freeze.json").read_bytes())
    if frozen["registration_sha256"] != prior.digest(REG):
        raise ValueError("Changed registration")
    panels = []
    primary = []
    for target in TARGETS:
        for year in YEARS:
            stem = f"{year}-{target}"
            path = checked(
                out / f"{stem}.npz", frozen["files"][f"{stem}.npz"]["sha256"]
            )
            oldname = f"{stem}-FULL.npz"
            with (
                np.load(path) as archive,
                np.load(
                    checked(previous / oldname, locks[f"section77/expanded/{oldname}"])
                ) as old,
            ):
                arr = archive["components"]
                keys = archive["keys"]
                observed = old["outcomes"]
                if not np.array_equal(keys, old["keys"]):
                    raise ValueError("Outcomes changed identity/order")
                original = old["forecast"]
                names = old["arms"].tolist()
                ref = original[:, names.index("all_mix"), :3]
                if not np.allclose(
                    ref, estimate(arr, 0, 0, 0), equal_nan=True, atol=1e-14, rtol=0
                ):
                    raise ValueError(
                        "All-history forecasts differ from the previous edition"
                    )
                for j, clock in enumerate(CLOCKS):
                    for p, d in designs(clock):
                        cand = estimate(arr, j, p, d)
                        is_primary = (
                            year == 2025 and j == 0 and p == d and p in (13, 16)
                        )
                        common = dict(
                            season=year,
                            target=target,
                            clock=clock,
                            player_window=p or "all",
                            defense_window=d or "all",
                        )
                        row = dict(
                            **common, **scores(cand, ref, observed, keys, is_primary)
                        )
                        row["reference"] = "unchanged Section 77 all/all"
                        panels.append(row)
                        if is_primary:
                            primary.append(row)
                        for name in (
                            "saved_league",
                            "saved_provider_opportunity",
                            "own_all",
                            "defense_all",
                        ):
                            strong = original[:, names.index(name), :3]
                            comp = scores(cand, strong, observed, keys)
                            row[name] = {
                                k: comp[k]
                                for k in (
                                    "matched",
                                    "games",
                                    "players",
                                    "weeks",
                                    "brier",
                                    "baseline_brier",
                                    "delta_brier",
                                    "game_95",
                                    "week_95",
                                    "mae",
                                    "baseline_mae",
                                    "numerical_matched",
                                )
                            }
    public.mkdir(exist_ok=True, parents=True)
    path = public / "expanded-grid.ndjson.gz"
    path.write_bytes(gzip.compress(b"".join(encoded(r) for r in panels), mtime=0))
    summary = dict(
        id="s78-expanded-long-histories-v1",
        status="Exposed retrospective statistical targets",
        freeze=frozen,
        outputs={path.name: dict(rows=len(panels), sha256=prior.digest(path))},
        uncertainty="Bonferroni 4 for primary contrasts. Week-block uncertainty is undefined for single-week comparisons.",
        primary=primary,
    )
    (public / "expanded-summary.json").write_bytes(encoded(summary))
    print(
        json.dumps(
            dict(
                panels=len(panels),
                primary=[
                    (r["target"], r["player_window"], r["matched"], r["delta_brier"])
                    for r in primary
                ],
            )
        )
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("phase", choices=("prepare", "score"))
    cli.add_argument("--previous", required=True, type=Path)
    cli.add_argument("--private", required=True, type=Path)
    cli.add_argument("--evidence", type=Path)
    cli.add_argument("--public", type=Path, default=ROOT / "reports/section78")
    a = cli.parse_args()
    if a.phase == "prepare":
        freeze(a.evidence, a.previous, a.private)
    else:
        grade(a.previous, a.private, a.public)
