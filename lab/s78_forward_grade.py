"""Grade immutable Section 78 fixed-mixture issues using separately authenticated final statistics."""

from __future__ import annotations

import argparse
from collections import Counter
from fractions import Fraction
import gzip
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from . import rs_refresh, rs_source, s77_grade, s77_owner_refresh as intake
from .evaluate import instant
from .rs_extremes_scores import interval
from .selection_policy import digest, encoded
from .sources import immutable_write, immutable_revision
from .s78_forward import ARMS, now, private, verified_issue


def official_labels(cases, source, at, cache, *, receive=intake.fetch):
    """Reopen all eight sources as soon as the canonical final census includes an original game."""
    season, week = cases[0]["season"], cases[0]["week"]
    if source["season"] != season or any(
        (r["season"], r["week"]) != (season, week) for r in cases
    ):
        raise ValueError("Foreign final season or mixed issue week")
    if any(
        instant(asset["updated_at"]) > instant(at)
        for asset in source["assets"].values()
    ):
        raise ValueError("Future outcome source publication")
    if not set(source["events"]) & {c["game"] for c in cases}:
        return [("unresolved", None)] * len(cases), [], {}, []
    materialized, traces = intake.qualified_assets(source["assets"], cache, receive)
    # Official loader uses stable template names for each season.
    assets = {
        name: materialized[name.replace("2026", str(season))]
        for name in rs_source.NAMES
    }
    with TemporaryDirectory() as stage:
        data = rs_source.prepare(assets, season, at, Path(stage))
    if set(data["events"]) != set(source["events"]):
        raise ValueError("Canonical final event census changed during replay")
    from .rs_period_ranks_roles import correct_roles

    data = correct_roles(data, season=season)
    if (season, week) == (2026, 13):
        data = s77_grade.original_w13_role_view(data, cases, source["revision"])
    with rs_source.records(
        assets[rs_source.src.SCHEDULE][1], rs_source.src.LOCK[rs_source.src.SCHEDULE]
    ) as read:
        wanted = {r["game"] for r in cases}
        schedule = {}
        for r in read:
            if r["game_id"] in wanted:
                if r["game_id"] in schedule:
                    raise ValueError("Repeated NFL event in schedule")
                schedule[r["game_id"]] = r
    units, finals, withheld = s77_grade.outcome_units(
        data, schedule, cases, at, season=season, week=week
    )
    return units, finals, withheld, traces


def primary(cases, units):
    output = []
    for metric in ("binary_over_brier", "direction_accuracy"):
        values = []
        eligible = []
        blocks = []
        athletes = set()
        for i, (r, (state, _)) in enumerate(zip(cases, units, strict=True)):
            a, b = (r["methods"][k] for k in ("p75d25", "player"))
            if (
                a["over"] is None
                or b["over"] is None
                or (metric == "direction_accuracy" and (not a["side"] or not b["side"]))
            ):
                continue
            eligible.append(i)
            if state not in ("over", "under"):
                continue
            y = int(state == "over")
            if metric == "binary_over_brier":
                pair = tuple((float(Fraction(*arm["over"])) - y) ** 2 for arm in (a, b))
            else:
                pair = tuple(float(arm["side"] == state) for arm in (a, b))
            values.append(pair)
            athletes.add(r["gsis"])
            blocks.append((r["game"], (r["season"], r["week"])))
        differences = [x - y for x, y in values]
        intervals = []
        for j in (0, 1):
            _, adjusted = interval(
                [dict(event=blk[j]) for blk in blocks], differences, 4000, 2
            )
            intervals.append(adjusted)
        n = len(values)
        output.append(
            dict(
                metric=metric,
                challenger="p75d25",
                reference="player",
                eligible=len(cases),
                common_available=len(eligible),
                decided=n,
                ungraded_or_nondecisive=len(eligible) - n,
                distinct_games=len({x[0] for x in blocks}),
                distinct_weeks=len({x[1] for x in blocks}),
                distinct_players=len(athletes),
                challenger_score=sum(x for x, _ in values) / n if n else None,
                reference_score=sum(y for _, y in values) / n if n else None,
                paired_difference=sum(differences) / n if n else None,
                game_interval_975=intervals[0],
                week_interval_975=intervals[1],
            )
        )
    return output


def arm_scores(arm, subset, units):
    supported = issued = known = correct = 0
    errors = []
    losses = []
    briers = []
    hits = Counter()
    labels = Counter()
    by_side = Counter()
    for r, (outcome, actual) in zip(subset, units, strict=True):
        f = r["methods"][arm]
        labels[outcome] += 1
        if not f or (arm != "raw" and f["over"] is None):
            continue
        supported += 1
        if f["side"]:
            issued += 1
            by_side[f["side"]] += 1
            hits[s77_grade.selection_state(f["side"], outcome)] += 1
        if outcome in ("over", "under"):
            known += 1
            y = int(outcome == "over")
            if f["side"]:
                correct += int(f["side"] == outcome)
            if arm == "raw":
                errors.append(f["point"] - actual)
            else:
                p = float(Fraction(*f["over"]))
                briers.append((p - y) ** 2)
                losses.append(-math.log(p if y else 1 - p))
    return dict(
        model=arm,
        eligible=len(subset),
        supported=supported,
        issued=issued,
        over=by_side["over"],
        under=by_side["under"],
        abstentions=len(subset) - issued,
        known=sum(n for k, n in labels.items() if k != "unresolved"),
        known_decisions_with_forecast=known,
        unknown=labels["unresolved"],
        statistical_dnp=labels["dnp"],
        pushes=labels["push"],
        wins=hits["win"],
        losses=hits["loss"],
        selection_pending=hits["unresolved"],
        decided_accuracy=correct / (hits["win"] + hits["loss"])
        if hits["win"] + hits["loss"]
        else None,
        binary_brier=sum(briers) / len(briers) if briers else None,
        natural_log_loss=sum(losses) / len(losses) if losses else None,
        mae=sum(map(abs, errors)) / len(errors) if errors else None,
        rmse=(sum(x * x for x in errors) / len(errors)) ** 0.5 if errors else None,
        signed_bias=sum(errors) / len(errors) if errors else None,
    )


def score(packet, pub, units, finals, withheld, source, at):
    cases = packet["cases"]
    if len(cases) != len(units) or len(set(c["offer_id"] for c in cases)) != len(cases):
        raise ValueError("Case-level outcome identities differ from issued census")
    index = {r["offer_id"]: i for i, r in enumerate(cases)}
    if any(
        st not in ("over", "under", "dnp", "push", "unresolved")
        or st in ("dnp", "unresolved")
        and actual is not None
        or st in ("over", "under", "push")
        and (
            type(actual) is not int
            or (
                (
                    "over"
                    if actual > r["line"]
                    else "under"
                    if actual < r["line"]
                    else "push"
                )
                != st
            )
        )
        or st != "unresolved"
        and (r["game"] not in finals or instant(at) <= instant(r["kickoff"]))
        for r, (st, actual) in zip(cases, units)
    ):
        raise ValueError(
            "Outcome is premature or inconsistent with the original statistical threshold"
        )
    ordered = []
    for selection in packet["lists"]:
        f = Counter()
        for oid in selection["ordered"]:
            i = index[oid]
            f[
                s77_grade.selection_state(
                    cases[i]["methods"][selection["model"]]["side"], units[i][0]
                )
            ] += 1
        n = len(selection["ordered"])
        status = (
            "unfilled"
            if n < selection["capacity"]
            else "one_or_more_losses"
            if f["loss"]
            else "all_hit"
            if f["win"] == n
            else "awaiting_outcomes"
            if f["unresolved"]
            else "interrupted_statistically"
        )
        ordered.append(
            dict(
                model=selection["model"],
                side=selection["side"],
                capacity=selection["capacity"],
                selected=n,
                unfilled=selection["capacity"] - n,
                **{k: f[k] for k in s77_grade.STATES},
                ticket=status,
                ordered_membership_sha256=digest(selection["ordered"]),
            )
        )
    labels = [
        dict(offer_id=c["offer_id"], state=state, actual=actual)
        for c, (state, actual) in zip(cases, units)
    ]
    marked = [
        digest([r["offer_id"], cases[index[r["offer_id"]]]["option_commitment"]])
        for r in labels
        if r["state"] != "unresolved"
    ]
    ordinary = [arm_scores(a, cases, units) for a in ARMS]
    for cat in sorted({r["category"] for r in cases}):
        i = [j for j, r in enumerate(cases) if r["category"] == cat]
        for a in ARMS:
            ordinary.append(
                arm_scores(a, [cases[j] for j in i], [units[j] for j in i])
                | {"category": cat}
            )
    grade = dict(
        schema="s78-statistical-grade/1",
        id=pub["id"],
        season=pub["season"],
        week=pub["week"],
        eligible=len(cases),
        known=len(marked),
        forecast_issue_sha256=digest(pub),
        grade_input_sha256=pub["private_packet_sha256"],
        source_revision=source["revision"],
        source_assets=source["assets"],
        qualified_final_games=sorted(finals),
        source_final_games=len(source["events"]),
        withheld_events=withheld,
        observed_at=at,
        known_case_commitments=sorted(marked),
        labels_sha256=digest(labels),
        case_identity_sha256=pub["case_identity_sha256"],
        ordinary=ordinary,
        lists=ordered,
        primary=primary(cases, units),
        venue_settlements_verified=0,
        whole_ticket_probability=None,
    )
    return grade, labels


def authenticate_documents(public_path, witness_path):
    """W13 hard pins or later immutable Git-bound issue/witness documents on the authorized Lab main."""
    pub = json.loads(public_path.read_bytes())
    if (pub["season"], pub["week"]) == (2026, 13):
        s77_grade.pinned(
            public_path,
            "9c32aae6af636b6175aaede7fbe93e7a7e57eb9eef58d52d5ba55b0daab6507f",
        )
        s77_grade.pinned(
            witness_path,
            "8e5eccf2d401c66738b4ea7bc584e5b09d152700aee51f81ebba18d90e705421",
        )
    else:
        base = f"releases/section78/forward/{pub['season']}/w{pub['week']:02d}/"
        ref, _ = intake.fetch(intake.API + "/git/ref/heads/main", maximum=100_000)
        head = immutable_revision(json.loads(ref)["object"]["sha"])
        witness = json.loads(witness_path.read_bytes())
        w, _ = intake.get_file(base + "witness.json", head, intake.fetch)
        b, _ = intake.get_file(
            base + "issue.json", immutable_revision(witness["commit"]), intake.fetch
        )
        if (
            w != witness_path.read_bytes()
            or b != public_path.read_bytes()
            or witness["path"] != base + "issue.json"
        ):
            raise ValueError("Canonical weekly issue or witness mismatch")


def run(private_path, public_path, witness_path, out, cache=None, *, observation=None):
    private(out)
    authenticate_documents(public_path, witness_path)
    packet, pub, witness = verified_issue(private_path, public_path, witness_path)
    cache = private(cache or (out / "assets"))
    with s77_grade.locked_folder(out):
        if pub["season"] != 2026:
            raise ValueError(
                "The current canonical final-source intake is qualified only for 2026"
            )
        if observation is None:
            ptr, body, source, remote = intake.resolve(intake.fetch)
            at = now()
        else:
            (ptr, body, source, remote), at = intake.reopen_observation(observation)
        rs_refresh.verify_progress(
            intake.previous_source(out), source["assets"], source["events"]
        )
        if instant(at) < instant(witness["observed_at"]):
            raise ValueError("Grading preceded independent pregame persistence")
        units, finals, withheld, traces = official_labels(
            packet["cases"], source, at, cache
        )
        candidate, labels = score(packet, pub, units, finals, withheld, source, at)
        immutable_write(out / "intakes" / source["revision"] / "source.json", body)
        immutable_write(
            out / "intakes" / source["revision"] / "pointer.json", encoded(ptr)
        )
        immutable_write(
            out / "labels" / (candidate["labels_sha256"] + ".json.gz"),
            gzip.compress(encoded(labels), mtime=0),
        )
        value = s77_grade.persist(
            out / "grades",
            candidate,
            issue_sha=digest(pub),
            input_sha=pub["private_packet_sha256"],
        )
        intake.write_pointer(out / "last-source.json", ptr)
        receipt = dict(
            observed_at=at,
            public_issue_sha256=digest(pub),
            witness_sha256=s77_grade.hashed(witness_path.read_bytes()),
            grade_sha256=digest(value),
            canonical_source_sha256=ptr["receipt_sha256"],
            source_revision=source["revision"],
            checked_main=remote["main_commit"],
            http_receipts=remote["requests"],
            asset_readbacks=traces,
        )
        immutable_write(out / "checks" / (digest(receipt) + ".json"), encoded(receipt))
        from .s90_forward import grade
        grade(private_path,public_path,packet,pub,witness,out,labels,receipt)
    return value


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private", type=Path, required=True)
    p.add_argument("--public", type=Path, required=True)
    p.add_argument("--witness", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--cache", type=Path)
    a = p.parse_args()
    r = run(a.private, a.public, a.witness, a.out, a.cache)
    print(
        json.dumps(
            {
                k: r[k]
                for k in (
                    "eligible",
                    "known",
                    "source_revision",
                    "source_final_games",
                    "observed_at",
                    "labels_sha256",
                )
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
