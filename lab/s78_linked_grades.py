"""Grade witnessed secondary issues on the identical, independently qualified official case ledger."""

from __future__ import annotations

import argparse
from collections import Counter
import gzip
import json
import math
from pathlib import Path

from . import s77_grade
from . import s78_forward as primary
from . import s78_forward_grade as primary_grade
from .evaluate import instant
from .rs_extremes_scores import interval
from .selection_policy import digest, encoded

TRANSPORT = {
    "issue": "9d7af482f05a208c0e2391db15d30536fb2b8e00fd2e179db033e982b626d080",
    "witness": "2bc4c136bb6fbbeffe9ed4d5247d682cb325ac6bfd29743bfef279d938e10cb9",
}
STATES = {"over", "under", "push", "dnp", "unresolved"}


def checked_packet(private_path, issue_path, witness_path, public_hash, witness_hash):
    public = s77_grade.pinned(issue_path, public_hash)
    witness = s77_grade.pinned(witness_path, witness_hash)
    content = gzip.decompress(primary.private(private_path).read_bytes())
    packet = json.loads(content)
    if not (
        digest(packet)
        == public["private_packet_sha256"]
        == witness["private_packet_sha256"]
        and public_hash == witness["public_sha256"]
        and digest(packet["lists"]) == witness["ordered_membership_sha256"]
        and packet["issued_at"] == witness["issued_at"]
        and instant(witness["issued_at"])
        <= instant(witness["observed_at"])
        < instant(witness["first_kickoff"])
    ):
        raise ValueError("Secondary issue or prospective witness binding differs")
    if (
        digest([r["offer_id"] for r in packet["cases"]])
        != public["case_identity_sha256"]
    ):
        raise ValueError("Wrong original case order")
    return packet, public, witness


def mean(values):
    return sum(values) / len(values) if values else None


def summary(rows, marks, arm):
    counts = Counter()
    states = Counter()
    squared = []
    error = []
    loss = []
    zero = 0
    available = 0
    for r, label in zip(rows, marks, strict=True):
        state = label["state"]
        states[state] += 1
        f = r["methods"][arm]
        p = f["p_over"]
        if p is None:
            continue
        if not 0 <= p <= 1:
            raise ValueError("Probability out of bounds")
        available += 1
        if f["side"] in ("under", "over"):
            counts["issued"] += 1
            counts[s77_grade.selection_state(f["side"], state)] += 1
        if state not in ("over", "under"):
            continue
        y = state == "over"
        squared.append((p - y) ** 2)
        if f["point"] is not None:
            error.append(f["point"] - label["actual"])
        probability = p if y else 1 - p
        if probability == 0:
            zero += 1
        else:
            loss.append(-math.log(probability))
    return dict(
        model=arm,
        eligible=len(rows),
        supported=available,
        unavailable=len(rows) - available,
        issued=counts["issued"],
        abstentions=len(rows) - counts["issued"],
        outcomes=dict(states),
        decided_with_probability=len(squared),
        correct=counts["win"],
        incorrect=counts["loss"],
        binary_over_brier=mean(squared),
        natural_log_loss=mean(loss) if not zero else None,
        zero_mass_errors=zero,
        mae=mean([abs(e) for e in error]),
        rmse=math.sqrt(mean([e * e for e in error])) if error else None,
        signed_bias=mean(error),
        decided_accuracy=counts["win"] / (counts["win"] + counts["loss"])
        if counts["win"] + counts["loss"]
        else None,
    )


def evaluate(rows, lists, parent, labels, arms, contrasts):
    ids = [r["offer_id"] for r in rows]
    if (
        len(set(ids)) != len(ids)
        or ids != [r["offer_id"] for r in labels]
        or digest(labels) != parent["labels_sha256"]
        or digest(ids) != parent["case_identity_sha256"]
        or any(v["state"] not in STATES for v in labels)
    ):
        raise ValueError(
            "Authenticated labels do not bind the original case identities"
        )
    registry = {r["offer_id"]: (r, v) for r, v in zip(rows, labels, strict=True)}
    scored = []
    panels = []
    for cat in ["all", *sorted({r["category"] for r in rows})]:
        subset = [
            (r, v) for r, v in registry.values() if cat == "all" or r["category"] == cat
        ]
        rs, ls = zip(*subset, strict=True)
        panels.extend(dict(category=cat, **summary(rs, ls, a)) for a in arms)
    for l in lists:
        members = l["ordered"]
        athletes = [registry[i][0]["gsis"] for i in members]
        if len(members) > l["capacity"] or len(set(athletes)) != len(athletes):
            raise ValueError("Invalid frozen selection list")
        counts = Counter(
            s77_grade.selection_state(
                registry[i][0]["methods"][l["arm"]]["side"], registry[i][1]["state"]
            )
            for i in members
        )
        filled = len(members)
        status = (
            "unfilled"
            if filled < l["capacity"]
            else "has_loss"
            if counts["loss"]
            else "all_hit"
            if counts["win"] == filled
            else "unresolved"
            if counts["unresolved"]
            else "push_or_dnp"
        )
        scored.append(
            dict(
                model=l["arm"],
                side=l["side"],
                capacity=l["capacity"],
                filled=filled,
                unfilled=l["capacity"] - filled,
                membership_sha256=digest(members),
                results=dict(counts),
                ticket=status,
            )
        )
    matched = []
    for a, b in contrasts:
        for metric in ("brier", "direction"):
            scores = []
            game = []
            eligible = 0
            for row, label in registry.values():
                v = [
                    row["methods"].get(k, {"p_over": 0.5, "side": "abstain"})
                    if k == "neutral"
                    else row["methods"][k]
                    for k in (a, b)
                ]
                if any(
                    f["p_over"] is None
                    or metric == "direction"
                    and f["side"] not in ("over", "under")
                    for f in v
                ):
                    continue
                eligible += 1
                if label["state"] not in ("over", "under"):
                    continue
                scores.append(
                    [
                        (f["p_over"] - (label["state"] == "over")) ** 2
                        if metric == "brier"
                        else int(f["side"] == label["state"])
                        for f in v
                    ]
                )
                game.append(dict(event=row["game"]))
            delta = [x - y for x, y in scores]
            adjusted = (
                interval(game, delta, 4096, 2)[1]
                if len({g["event"] for g in game}) >= 2
                else None
            )
            matched.append(
                dict(
                    candidate=a,
                    reference=b,
                    metric=metric,
                    common_available=eligible,
                    decided=len(delta),
                    games=len({g["event"] for g in game}),
                    candidate_score=mean([s[0] for s in scores]),
                    reference_score=mean([s[1] for s in scores]),
                    delta=mean(delta),
                    game_interval_975=adjusted,
                    week_interval=None,
                )
            )
    return dict(ordinary=panels, lists=scored, paired=matched)


def run(source, model, ledger, output, *, live=False, current_parent=False):
    public = primary.REPORT
    if live and current_parent:
        raise ValueError("Choose one authenticated primary intake")
    if current_parent:
        public_path = public / "forward-issue.json"
        witness_path = public / "forward-witness.json"
        primary_grade.authenticate_documents(public_path, witness_path)
        _, pp, _ = primary.verified_issue(source / "issued.json.gz", public_path, witness_path)
        with s77_grade.locked_folder(ledger / "grades"):
            _, parent, pending = s77_grade.reopen(ledger / "grades", issue_sha=digest(pp), input_sha=pp["private_packet_sha256"])
        if not parent or pending:
            raise ValueError("Incomplete primary grade ledger")
        intake = primary_grade.intake.previous_source(ledger)
        if not intake or intake["revision"] != parent["source_revision"] or intake["assets"] != parent["source_assets"]:
            raise ValueError("Primary grade differs from its authenticated canonical intake")
    elif live:
        parent = primary_grade.run(
            source / "issued.json.gz",
            public / "forward-issue.json",
            public / "forward-witness.json",
            ledger,
        )
    else:
        # An offline replay can use only the explicitly pinned first source/grade edition.
        parent = s77_grade.pinned(
            public / "forward-grade.json",
            "893f94d13b3313eb6484724f4a6d3c810854badfc34e20fe61a366d3c605a1e6",
        )
    labels = json.loads(
        gzip.decompress(
            (ledger / "labels" / (parent["labels_sha256"] + ".json.gz")).read_bytes()
        )
    )
    if model == "transport":
        pkt, pub, witness = checked_packet(
            source / "transport-issued.json.gz",
            public / "transport-issue.json",
            public / "transport-witness.json",
            TRANSPORT["issue"],
            TRANSPORT["witness"],
        )
        rows, lists, arms = pkt["cases"], pkt["lists"], ("player", "p75d25")
        contrasts = (("p75d25", "player"), ("p75d25", "neutral"))
    else:
        from .s78_prior_forward import grade_adapter

        rows, lists, pub, witness = grade_adapter(source.parent / "carryover", public)
        arms = ("current", "shrink4_1", "neutral")
        contrasts = (("shrink4_1", "current"), ("shrink4_1", "neutral"))
    if (
        instant(parent["observed_at"]) < instant(witness["observed_at"])
        and parent["known"]
    ):
        raise ValueError("Final labels predate the secondary issue witness")
    report = evaluate(rows, lists, parent, labels, arms, contrasts)
    binding = dict(
        forecast_issue_sha256=witness["public_sha256"],
        grade_input_sha256=pub["private_packet_sha256"],
    )
    report.update(
        {
            k: parent[k]
            for k in (
                "source_revision",
                "source_assets",
                "qualified_final_games",
                "known_case_commitments",
                "source_final_games",
                "case_identity_sha256",
                "labels_sha256",
                "eligible",
                "known",
            )
        }
    )
    report.update(
        **binding,
        observed_at=max([parent["observed_at"], witness["observed_at"]], key=instant),
        outcome_observed_at=parent["observed_at"],
        parent_qualified_grade_sha256=digest(parent),
        venue_settlements_verified=0,
        whole_ticket_probability=None,
        model=model,
    )
    return s77_grade.persist(
        output,
        report,
        issue_sha=binding["forecast_issue_sha256"],
        input_sha=binding["grade_input_sha256"],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model", choices=("transport", "carryover"))
    p.add_argument(
        "--source",
        type=Path,
        required=True,
        help="Owner-private directory containing the Section 78 primary issue",
    )
    p.add_argument("--ledger", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument(
        "--live",
        action="store_true",
        help="Refresh authenticated finals using the canonical owner-local grader",
    )
    args = p.parse_args()
    r = run(args.source, args.model, args.ledger, args.out, live=args.live)
    print(
        json.dumps(
            {k: r[k] for k in ("eligible", "known", "source_revision", "labels_sha256")}
        )
    )
