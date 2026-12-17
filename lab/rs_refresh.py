"""Update retrospective sequence and period rankings inside the canonical release writer."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from . import rs_period_ranks, rs_ranks, rs_source, sources
from .evaluate import instant
from .tactical_credits import team
from .release import single_writer, validate_pack
from .rs_period_ranks_roles import correct_roles

MODELS = {"sequence_rankings": rs_ranks, "period_rankings": rs_period_ranks}
BASE = Path("releases/sequence-rankings")
SITE = Path("site/data")
ORIGIN = "https://github.com/NickNicky19/NFL-matchup-context-lab/blob/main/"
VERSION = "official-sequence-period-update/1"


def load(path):
    return json.loads(path.read_bytes())


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(rs_source.canonical(data))


def ptr(root, season):
    dest = root / BASE / str(season) / "current.json"
    if not dest.exists():
        return None
    p = load(dest)
    receipt_path = dest.parent / p["revision"] / "source.json"
    r = load(receipt_path)
    if (
        r["revision"] != p["revision"]
        or hashlib.sha256(receipt_path.read_bytes()).hexdigest() != p["receipt_sha256"]
    ):
        raise ValueError("Retained ranking source receipt failed its hash")
    return r


def verify_progress(prior, assets, events):
    if not prior:
        return
    if set(prior["events"]) - set(events):
        raise ValueError("A previously qualified final game disappeared")
    if set(assets) != set(prior["assets"]):
        raise ValueError("Unexpected change in dataset family")
    for name, old in prior["assets"].items():
        new = assets[name]
        if instant(new["updated_at"]) < instant(old["updated_at"]):
            raise ValueError("A source revision clock moved backwards")
        if (
            new["sha256"] != old["sha256"]
            and new["updated_at"] == old["updated_at"]
            and new["asset_id"] == old["asset_id"]
        ):
            raise ValueError(
                "Different source bytes share an unchanged revision and asset"
            )


def retained_index(root, receipt, pack):
    path = root / BASE / str(receipt["season"]) / receipt["revision"] / (pack + ".json")
    if hashlib.sha256(path.read_bytes()).hexdigest() != receipt["pack_sha256"][pack]:
        raise ValueError("Historical ranking manifest was altered")
    return path


def verify_retained(root, receipts):
    """Each season's original partitions must still be in the published catalog."""
    for pack in MODELS:
        catalog = validate_pack(root / SITE / pack / "index.json")
        indexed = {
            (d["id"], part["path"]): (part["sha256"], part["rows"])
            for d in catalog["datasets"]
            for part in d["partitions"]
        }
        expected = {}
        for receipt in receipts:
            index = load(retained_index(root, receipt, pack))
            for d in index["datasets"]:
                for part in d["partitions"]:
                    key = (d["id"], part["path"])
                    if key in expected:
                        raise ValueError("Repeated historical partition identity")
                    expected[key] = (part["sha256"], part["rows"])
        if indexed != expected:
            raise ValueError(
                "Published partitions differ from the witnessed season manifests"
            )


def support_counts(index, parent):
    counts = {}
    for dataset in index["datasets"]:
        for part in dataset["partitions"]:
            for row in load(parent / part["path"]):
                if row.get("week") == 0 or "known_games" not in row:
                    continue
                key = (dataset["id"],) + tuple(
                    row.get(k)
                    for k in (
                        "season",
                        "week",
                        "side",
                        "team",
                        "position",
                        "gsis_id",
                        "period",
                        "category",
                        "threshold",
                        "window",
                    )
                )
                if key in counts:
                    raise ValueError("Duplicate historical ranking identity")
                counts[key] = (row["known_games"], row.get("rate_games", 0))
    return counts


def verify_support(old, new, *, reviewed_digest=None):
    decreases = []
    for key, (outcomes, denominators) in old.items():
        observed, measured = new.get(key, (0, 0))
        if observed < outcomes or measured < denominators:
            if reviewed_digest is None:
                raise ValueError("A previously qualified weekly ranking lost historical support")
            decreases.append((key, (outcomes, denominators), (observed, measured)))
    if decreases:
        decreases.sort(key=rs_source.canonical)
        if rs_source.digest(decreases) != reviewed_digest:
            raise ValueError(
                "A previously qualified weekly ranking lost historical support"
            )
    return len(decreases)


def reviewed_support_change(prior, pack, inputs):
    """Allow only an exact source transition with the reviewed roles and drop digest."""
    if prior["revision"] == "65decbd59642aaa67928edbdd63497968cb2db5d20e54e62fbc95ac3571e9aec":
        expected = [
            [*key, spec[-1]] for key, spec in sorted(rs_source.RANK_ROLES_W14.items())
        ]
        if inputs.get("rank_role_amendments") == expected and all(
            [*row, "offense"] in inputs["sequence_personnel"] for row in expected
        ):
            return {
                "sequence_rankings": "ada9fbb709cbd72abb63f9424e87c741ff2906b3bd8805037915e5d432f04e9f",
                "period_rankings": "5b444b3d89a4abb7a1e4a88a911756eba2db7e489d4246bdc8f17fb97b3c035f",
            }[pack]
    if prior["revision"] == "ad52ce9affcbe1c79d5ef70807232048ed906030658374aea2b8f2ac018ff516":
        if ["2026_13_SF_NYG", "NYG", "00-0033376", "FB", "offense"] in inputs["sequence_personnel"]:
            return {
                "sequence_rankings": "b0d23185b2b0f5cee1393e5ef8e700ddacad3995827bb543eb408b0cee48283f",
                "period_rankings": "e9b59fae66637552b0385a018d62eab706ff85d86b4f77217b497f116477406f",
            }[pack]


def gradeable_events(schedule, frozen, finals, clock):
    """Keep the exact bound event, people and kickoff on every outcome revision."""
    eligible, withheld = {}, {}
    for event in set(frozen).intersection(finals):
        original, current = frozen[event], schedule.get(event)
        if not current or (
            str(current["espn"]) != str(original["espn"])
            or int(current["week"]) != 13
            or sorted([team(current["away_team"]), team(current["home_team"])])
            != original["teams"]
        ):
            withheld[event] = "Original event identity changed"
            continue
        kickoff = rs_source.start_utc(current)
        if not kickoff or instant(kickoff) != instant(original["kickoff"]):
            withheld[event] = "Final schedule differs from witnessed kickoff"
        elif instant(kickoff) >= instant(clock):
            withheld[event] = "Completion not yet qualified at observation"
        else:
            eligible[event] = finals[event]
    return eligible, withheld


def update_grades(root, data, assets, revision, clock):
    from . import (
        rs_extremes_public_grade as extremes,
        rs_period_eval_grade as period,
        s77_grade,
    )

    reports = Path("reports/ranking-supplement")
    first = load(root / reports / "period-eval-w13-issue.json")
    second = load(root / reports / "extremes-w13-issue.json")
    if first["games"] != second["games"]:
        raise ValueError("The two registered evaluation slates disagree")
    frozen = {r["event"]: r for r in first["games"]}
    withheld = {}
    if set(data["events"]).intersection(frozen):
        spec = rs_source.src.SCHEDULE
        with rs_source.records(assets[spec][1], rs_source.src.LOCK[spec]) as rows:
            schedule = {r["game_id"]: r for r in rows if r["game_id"] in frozen}
        eligible, withheld = gradeable_events(schedule, frozen, data["events"], clock)
        data = data | {"events": eligible}
    stores = [
        extremes.OUT,
        Path("releases/period-prediction-grades/2026-w13"),
        s77_grade.OUT,
    ]
    with TemporaryDirectory(dir=root / "site", prefix=".grade-") as working:
        staging = Path(working)
        for rel in stores:
            if (root / rel).exists():
                shutil.copytree(root / rel, staging / rel)
        (staging / reports).mkdir(parents=True)
        for name in ("extremes-w13-issue.json", "extremes-w13-public.ndjson.gz"):
            os.link(root / reports / name, staging / reports / name)
        for persist in (extremes.persist, period.persist):
            persist(staging, data, source_revision=revision, observed_at=clock)
        s77_out = staging / s77_grade.OUT
        s77_out.mkdir(parents=True, exist_ok=True)
        grade = s77_grade.hosted(
            root,
            data,
            assets,
            source_revision=revision,
            observed_at=clock,
            output=s77_out,
        )
        if "state" in grade:
            # The private threshold projection is optional on GitHub. Keep the most
            # recent public grade intact and identify precisely what the runner saw.
            grade["included_finals_in_source"] = sorted(
                set(data["events"]) & set(s77_grade.binding()["games"])
            )
            persist_runner_observation(s77_out, grade)
        if withheld:
            rel = Path("releases/sequence-grade-exclusions") / (revision + ".json")
            sources.immutable_write(
                root / rel,
                rs_source.canonical(
                    {"source_revision": revision, "withheld_games": withheld}
                ),
            )
        safe_repo_update([(staging / rel, root / rel) for rel in stores], staging)


def persist_runner_observation(out, observation):
    body = rs_source.canonical(observation)
    key = hashlib.sha256(body).hexdigest()
    sources.immutable_write(out / "runner" / "observations" / (key + ".json"), body)


def materialize(old_index, parent, dest):
    idx = load(old_index)
    dest.mkdir(parents=True)
    shutil.copyfile(old_index, dest / "index.json")
    for ds in idx["datasets"]:
        for part in ds["partitions"]:
            rel = Path(part["path"])
            if rel.is_absolute() or ".." in rel.parts:
                raise ValueError("Invalid original partition path")
            p = dest / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            os.link(parent / rel, p)
    validate_pack(dest / "index.json")


def safe_repo_update(pairs, staging):
    # Git publishes only a complete new working tree. Restore the local state on
    # a failed directory swap, including after a successful first pack swap.
    replaced = []
    try:
        for i, (src, dst) in enumerate(pairs):
            dst.parent.mkdir(parents=True, exist_ok=True)
            old = staging / f"backup-{i}" if dst.exists() else None
            if old:
                os.replace(dst, old)
            replaced.append((dst, old))
            os.replace(src, dst)
    except BaseException:
        for dst, old in reversed(replaced):
            if dst.is_dir():
                shutil.rmtree(dst)
            elif dst.exists():
                dst.unlink()
            if old:
                os.replace(old, dst)
        raise


def status(root, season, state, clock, receipt, reason):
    path = root / SITE / "ranking_updates"
    row = dict(
        season=season,
        state=state,
        checked_at=clock,
        last_qualified_utc=receipt["as_of"],
        last_qualified_week=receipt["last_week"],
        completed_games=len(receipt["events"]),
        revision=receipt["revision"],
        reason=reason,
        evidence_url=receipt["source_url"],
    )
    old = []
    if (path / "index.json").exists():
        pack = validate_pack(path / "index.json")
        [part] = pack["datasets"][0]["partitions"]
        old = load(path / part["path"])
    rows = sorted(
        [r for r in old if r["season"] != season] + [row], key=lambda r: r["season"]
    )
    path.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as temp:
        stage = Path(temp)
        fresh = stage / "new"
        put(fresh / "current.json", rows)
        h = hashlib.sha256((fresh / "current.json").read_bytes()).hexdigest()
        desc = "Most recent completed-game ranking intake by season. On incomplete or regressing sources the previous qualified release stays visible."
        ds = dict(
            id="ranking_updates",
            title="Sequence and period ranking freshness",
            description=desc,
            denominator="One monitored source edition per season",
            status="Operational",
            source_url=ORIGIN + "reports/ranking-supplement",
            columns=[dict(key=k, label=k.replace("_", " ").title()) for k in row],
            rows=len(rows),
            partitions=[dict(path="current.json", rows=len(rows), sha256=h)],
        )
        put(
            fresh / "index.json",
            dict(
                schema_version=1, model=VERSION, as_of=clock, revision=h, datasets=[ds]
            ),
        )
        validate_pack(fresh / "index.json")
        safe_repo_update([(fresh, path)], stage)


def run(
    root, cache, season, clock, *, capture=None, directory=None, grade_capture=False
):
    cache.mkdir(parents=True, exist_ok=True)
    (root / "site").mkdir(parents=True, exist_ok=True)
    with single_writer(cache / "sequence-ranking.lock"):
        prior = ptr(root, season)
        # Stage within the destination filesystem, so final directory renames are atomic.
        with TemporaryDirectory(dir=root / "site", prefix=".ranking-") as td:
            stage = Path(td)
            try:
                captured = load(capture) if capture else None
                if captured:
                    captured = captured.get("assets", captured.get("files", captured))
                assets = rs_source.load_assets(season, cache, captured, directory)
                refs = rs_source.edition(assets, season)
                revision = rs_source.digest([VERSION, season, refs])
                others = [
                    ptr(root, int(p.parent.name))
                    for p in sorted((root / BASE).glob("*/current.json"))
                    if int(p.parent.name) != season
                ]
                if prior:
                    verify_retained(root, [prior, *others])
                if prior and prior["revision"] == revision:
                    if (not capture or grade_capture) and season == 2026:
                        final_w13 = any(
                            e.startswith("2026_13_") for e in prior["events"]
                        )
                        if final_w13:
                            with TemporaryDirectory(dir=cache) as scratch:
                                data = rs_source.prepare(
                                    assets, season, clock, Path(scratch)
                                )
                            if (
                                data["source_quality"]["exceptions"]
                                or data["unfinished_targets"]
                            ):
                                raise ValueError("Incomplete final credits for grading")
                            data = correct_roles(data, season=season)
                        else:
                            data = {p: [] for p in (*rs_source.PERIOD_FILES, "events")}
                        update_grades(root, data, assets, revision, clock)
                    status(
                        root,
                        season,
                        "Verified unchanged",
                        clock,
                        prior,
                        "All original asset hashes rechecked",
                    )
                    return 0
                # Third-party bodies and case data remain in the private cache.
                with TemporaryDirectory(dir=cache) as scratch:
                    inputs = rs_source.prepare(
                        assets, season, clock, Path(scratch), review_rank_roles=True
                    )
                if (
                    inputs["source_quality"]["exceptions"]
                    or inputs["unfinished_targets"]
                ):
                    raise ValueError(
                        "Official team, play and weekly credits do not reconcile"
                    )
                events = inputs["events"]
                verify_progress(prior, refs, events)
                inputs = correct_roles(inputs, season=season)
                dest = BASE / str(season) / revision
                proof = dict(
                    revision=revision,
                    season=season,
                    as_of=clock,
                    assets=refs,
                    events=sorted(events),
                    last_week=max(int(r["week"]) for r in events.values()),
                    source_url=ORIGIN + str(dest / "source.json"),
                    model=VERSION,
                )
                if inputs.get("rank_role_amendments"):
                    proof["rank_role_amendments_sha256"] = rs_source.digest(
                        inputs["rank_role_amendments"]
                    )
                pairs = []
                for pack, module in MODELS.items():
                    seasonal = stage / ("season-" + pack)
                    module.build(inputs, seasonal, season=season, evidence=proof)
                    new_index = validate_pack(seasonal / "index.json")
                    if prior:
                        old_index = load(retained_index(root, prior, pack))
                        review = reviewed_support_change(prior, pack, inputs)
                        count = verify_support(
                            support_counts(old_index, root / SITE / pack),
                            support_counts(new_index, seasonal),
                            reviewed_digest=review,
                        )
                        if count:
                            proof.setdefault("reviewed_rank_support_changes", {})[pack] = {
                                "rows": count, "sha256": review,
                                "reason": "Final gamebook and event roster identify FB in prior strict RB rows",
                                "prior_revision": prior["revision"],
                            }
                    otherpacks = []
                    for old in others:
                        path = retained_index(root, old, pack)
                        q = stage / (pack + str(old["season"]))
                        materialize(path, root / SITE / pack, q)
                        otherpacks.append(q)
                    merged = stage / ("merged-" + pack)
                    module.merge([seasonal, *otherpacks], merged)
                    validate_pack(merged / "index.json")
                    pairs.append((merged, root / SITE / pack))
                proof["pack_sha256"] = {
                    p: hashlib.sha256(
                        (stage / ("season-" + p) / "index.json").read_bytes()
                    ).hexdigest()
                    for p in MODELS
                }
                proof["prior_revision"] = prior["revision"] if prior else None
                if (not capture or grade_capture) and season == 2026:
                    update_grades(root, inputs, assets, revision, clock)
                for pack in MODELS:
                    sources.immutable_write(
                        root / dest / (pack + ".json"),
                        (stage / ("season-" + pack) / "index.json").read_bytes(),
                    )
                raw = rs_source.canonical(proof)
                sources.immutable_write(root / dest / "source.json", raw)
                put(
                    stage / "current.json",
                    dict(
                        revision=revision,
                        receipt_sha256=hashlib.sha256(raw).hexdigest(),
                    ),
                )
                pairs.append(
                    (stage / "current.json", root / BASE / str(season) / "current.json")
                )
                safe_repo_update(pairs, stage)
            except (ValueError, OSError, KeyError, RuntimeError) as exc:
                if not prior:
                    raise
                # Only reproducible, non-sensitive error classes and qualification facts are public.
                status(
                    root,
                    season,
                    "Degraded",
                    clock,
                    prior,
                    type(exc).__name__
                    + " during official final-game qualification; last qualified data retained",
                )
                print(
                    f"Ranking release retained for {season}: {type(exc).__name__}: {exc}"
                )
                return 2
            status(
                root,
                season,
                "Qualified",
                clock,
                proof,
                "Completed games and both independently defined rank families verified",
            )
            return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=src_root())
    ap.add_argument("--cache", type=Path, required=True)
    ap.add_argument("--season", type=int)
    ap.add_argument("--capture", type=Path)
    ap.add_argument("--directory", type=Path)
    ap.add_argument("--observed")
    ap.add_argument(
        "--grade-capture",
        action="store_true",
        help="Replay a later, witnessed final-source edition and original statistical grades",
    )
    args = ap.parse_args()
    if args.grade_capture and not (args.capture and args.observed):
        ap.error(
            "--grade-capture requires the original later asset receipt and observation clock"
        )
    if bool(args.capture) != bool(args.directory) or args.observed and not args.capture:
        ap.error(
            "Recorded editions require both their manifest and their original local bodies"
        )
    season = args.season or load(args.root / "site/data/status.json")["season"]
    clock = args.observed or datetime.now(timezone.utc).isoformat()
    raise SystemExit(
        run(
            args.root,
            args.cache,
            season,
            clock,
            capture=args.capture,
            directory=args.directory,
            grade_capture=args.grade_capture,
        )
    )


def src_root():
    return Path(__file__).resolve().parents[1]


if __name__ == "__main__":
    main()
