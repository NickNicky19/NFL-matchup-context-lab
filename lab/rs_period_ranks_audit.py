"""Verify public source receipts, independently reconstructed ranking cases and companion saved period-control scores."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import csv
import gzip
import json
import math
from pathlib import Path
from statistics import fmean
from .rs_period_ranks_reference import pack

ROOT = Path(__file__).resolve().parents[1]


def compare_source_frame(prior, current, cache):
    if set(prior["events"]) != set(current["events"]):
        raise ValueError("Final game identities changed")
    if prior["assets"] == current["assets"]:
        if prior["as_of"] != current["as_of"]:
            raise ValueError("Unexpected change in retained collection time")
        return None
    changed = sorted(
        k for k in prior["assets"] if prior["assets"][k] != current["assets"][k]
    )
    if set(prior["assets"]) != set(current["assets"]) or changed != ["games.csv.gz"]:
        raise ValueError(
            "Changed statistical source requires a newly prepared period frame"
        )
    editions = []
    for snapshot in (prior, current):
        digest = snapshot["assets"]["games.csv.gz"]["sha256"]
        path = cache / digest / "games.csv.gz"
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError("Original schedule archive bytes differ")
        rows = list(
            csv.DictReader(gzip.decompress(raw).decode("utf-8-sig").splitlines())
        )
        mapped = {r["game_id"]: r for r in rows}
        if len(mapped) != len(rows):
            raise ValueError("Repeated schedule game identity")
        editions.append(mapped)
    a, b = editions
    changes = {g for g in set(a) | set(b) if a.get(g) != b.get(g)}
    if changes & set(current["events"]):
        raise ValueError("Changed qualified schedule final requires a new source frame")
    return dict(
        prior_schedule_sha256=prior["assets"]["games.csv.gz"]["sha256"],
        current_schedule_sha256=current["assets"]["games.csv.gz"]["sha256"],
        prior_as_of=prior["as_of"],
        current_as_of=current["as_of"],
        changed_schedule_rows=len(changes),
        changed_included_final_rows=0,
        shared_final_events=len(current["events"]),
    )


def check_receipts(root, private):
    p = root / "site/data/period_rankings/index.json"
    idx = json.loads(p.read_bytes())
    seasons = []
    for year, release in sorted(idx["seasons"].items()):
        r = root / "releases/sequence-rankings" / year
        ptr = json.loads((r / "current.json").read_bytes())
        f = r / ptr["revision"] / "source.json"
        if sha256(f.read_bytes()).hexdigest() != ptr["receipt_sha256"]:
            raise ValueError("Independent source receipt digest mismatch")
        receipt = json.loads(f.read_bytes())
        hard = f.parent / "period_rankings.json"
        meta = json.loads(hard.read_bytes())
        actual = json.loads((private / year / "edition.json").read_bytes())
        ref = json.loads(
            (private / "period-ranks" / f"{year}-reference.json").read_bytes()
        )
        revised = compare_source_frame(actual, receipt, private / "source/writer-cache")
        if (
            release["revision"] != ptr["revision"]
            or release["source_url"] != receipt["source_url"]
            or set(actual["events"]) != set(receipt["events"])
            or receipt["as_of"] != release["as_of"]
        ):
            raise ValueError("Source edition, events or original source clocks differ")
        if (
            sha256(hard.read_bytes()).hexdigest()
            != receipt["pack_sha256"]["period_rankings"]
            or meta["seasons"][year] != release
            or ref["source"] != release["revision"]
            or ref["games"] != len(receipt["events"])
        ):
            raise ValueError(
                "Individual season rank manifest or independent result mismatch"
            )
        official = {
            (d["id"], b["path"]): (b["rows"], b["sha256"])
            for d in meta["datasets"]
            for b in d["partitions"]
        }
        public = {
            (d["id"], b["path"]): (b["rows"], b["sha256"])
            for d in idx["datasets"]
            for b in d["partitions"]
            if str(b["season"]) == year
        }
        if not official or public != official:
            raise ValueError(
                "Published rows/partitions differ from the immutable source edition"
            )
        if revised:
            previous_dir = r / receipt["prior_revision"]
            previous_receipt = json.loads((previous_dir / "source.json").read_bytes())
            old_bytes = (previous_dir / "period_rankings.json").read_bytes()
            if (
                sha256(old_bytes).hexdigest()
                != previous_receipt["pack_sha256"]["period_rankings"]
            ):
                raise ValueError("Previous source edition or original manifest differs")
            old = json.loads(old_bytes)
            compared_rows = 0
            for d in old["datasets"]:
                for part in d["partitions"]:
                    values = json.loads((p.parent / part["path"]).read_bytes())
                    for row in values:
                        row["source_revision"] = previous_receipt["revision"]
                    if sha256(pack(values)).hexdigest() != part["sha256"]:
                        raise ValueError(
                            "Scientific measurements changed across schedule-only revision"
                        )
                    compared_rows += len(values)
            revised.update(
                previous_source_revision=previous_receipt["revision"],
                previous_single_season_index_sha256=sha256(old_bytes).hexdigest(),
                published_rows_identical_except_source_revision=compared_rows,
            )
        seasons.append(
            dict(
                reference=ref,
                schedule_revision=revised,
                receipt_sha256=ptr["receipt_sha256"],
                season_pack_sha256=receipt["pack_sha256"]["period_rankings"],
                source_path=str(f.relative_to(root)),
                frame_sha256=sha256(
                    (private / year / "inputs.json.gz").read_bytes()
                ).hexdigest(),
                partitions=len(public),
                source_assets=len(receipt["assets"]),
            )
        )
    return dict(
        schema="period-rank-verification/1",
        public_index_sha256=sha256(p.read_bytes()).hexdigest(),
        catalog_revision=idx["revision"],
        datasets={d["id"]: d["rows"] for d in idx["datasets"]},
        seasons=seasons,
    )


def check_science(private, public):
    source = private / "period-eval/period-eval-cases.ndjson.gz"
    report = json.loads(public.read_bytes())
    with gzip.open(source, "rt") as f:
        rows = [json.loads(line) for line in f]
    keys = set()
    by = defaultdict(list)
    at = 0
    points = defaultdict(dict)
    outcomes = defaultdict(dict)
    for r in rows:
        key = (r["season"], r["week"], r["event"], r["team"], r["player"], r["target"])
        if (*key, r["period"]) in keys:
            raise AssertionError("Duplicate period study case")
        keys.add((*key, r["period"]))
        by[r["season"], r["target"], r["period"]].append(r)
        if r["latest_allowed_week"] >= r["week"] or any(
            int(g.split("_")[1]) >= r["week"] or int(g.split("_")[0]) != r["season"]
            for g in r["own_donor_events"]
        ):
            raise AssertionError("Future own donor or invalid latest allowed week")
        at += len(r["own_donor_events"])
        for model, fc in r["forecasts"].items():
            if fc["point"] is not None:
                points[(*key, model)][r["period"]] = fc["point"]
        if r["actual"] is not None:
            outcomes[key][r["period"]] = r["actual"]
    checks = Counter()
    primary = []
    for panel in report["panels"]:
        fam = panel["season"], panel["target"], panel["period"]
        cohort = by[fam]
        common = [
            r for r in cohort if "own8" in r["forecasts"] and r["actual"] is not None
        ]
        if (len(cohort), len(common)) != (
            panel["coverage"]["eligible"],
            panel["coverage"]["matched"],
        ):
            raise AssertionError("Paired evaluation population mismatch")
        measures = {}
        for arm, expected in panel["scores"].items():
            obs = [
                (r["actual"], r["threshold"], r["forecasts"][arm])
                for r in common
                if arm in r["forecasts"]
            ]
            pvals = [a["p"] for y, t, a in obs]
            signs = [int(y >= t) for y, t, a in obs]
            check = (
                {
                    "binary_brier": fmean((v - s) ** 2 for v, s in zip(pvals, signs)),
                    "natural_log_loss": fmean(
                        -math.log(v if s else 1 - v) for v, s in zip(pvals, signs)
                    ),
                }
                if obs
                else {}
            )
            errs = [a["point"] - y for y, t, a in obs if a["point"] is not None]
            if errs:
                check.update(
                    mae=fmean(abs(v) for v in errs),
                    rmse=math.sqrt(fmean(v * v for v in errs)),
                    signed_bias=fmean(errs),
                )
            for metric, value in check.items():
                checks[metric] += 1
                if abs(value - expected[metric]) > 0.00000000051:
                    raise AssertionError((fam, arm, metric, value, expected[metric]))
            measures[arm] = check
        if panel["paired"].get("primary"):
            raw = {
                k: measures["mix"][k] - measures["own8"][k]
                for k in ("mae", "binary_brier")
            }
            if (
                abs(raw["mae"] - panel["paired"]["mae_difference"]) > 5.1e-10
                or abs(raw["binary_brier"] - panel["paired"]["brier_difference"])
                > 5.1e-10
            ):
                raise AssertionError("Primary paired contrast mismatch")
            primary.append(
                dict(
                    season=fam[0],
                    target=fam[1],
                    period=fam[2],
                    matched=len(common),
                    distinct_games=len({r["event"] for r in common}),
                    **{k: round(v, 9) for k, v in raw.items()},
                )
            )
    coherence = Counter()
    for name, buckets in [("forecast", points), ("outcome", outcomes)]:
        for scope, values in buckets.items():
            for joint, children in [
                ("H1", ["Q1", "Q2"]),
                ("H2", ["Q3", "Q4"]),
                ("REG", ["H1", "H2"]),
            ]:
                if all(k in values for k in [joint, *children]):
                    if abs(values[joint] - sum(values[k] for k in children)) > 1e-8:
                        raise AssertionError(("Noncoherent period", scope, joint))
                    coherence[name] += 1
    return dict(
        source_sha256=sha256(source.read_bytes()).hexdigest(),
        report_sha256=sha256(public.read_bytes()).hexdigest(),
        registration_commit=report["registration_commit"],
        cases=len(rows),
        panels=len(by),
        saved_own_donor_links_checked=at,
        independent_score_comparisons=dict(checks),
        coherence_checks=dict(coherence),
        primary_differences=primary,
        scope="Existing saved fixed-method research, development-exposed cohorts. Each reported comparison uses the original statistical outcome mask. No fits or prospective result in this replay.",
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=ROOT)
    cli.add_argument("--evidence", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    out = check_receipts(args.root, args.evidence)
    out["saved_study_replay"] = check_science(
        args.evidence, args.root / "reports/ranking-supplement/period-eval.json"
    )
    args.output.write_bytes(pack(out))
    print(sha256(pack(out)).hexdigest())


if __name__ == "__main__":
    main()
