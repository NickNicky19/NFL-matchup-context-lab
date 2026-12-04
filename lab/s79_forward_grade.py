"""Witness an original Section 79 weekly public commitment and grade its exact private cases."""

import argparse
from collections import Counter
from email.utils import parsedate_to_datetime
from fractions import Fraction
import gzip
import json
from math import log, sqrt
from pathlib import Path

from . import rs_refresh, s77_grade as ledger, s77_owner_refresh as github
from . import s78_forward as parent, s78_forward_grade as grades, s79_forward as forward
from .evaluate import instant
from .selection_policy import digest, encoded
from .sources import git_blob, immutable_revision, immutable_write


def bound(issue, witness):
    raw = encoded(issue)
    if not (
        issue["schema"] == "s79-public-issue/1"
        and issue["model"] == forward.MODEL
        and issue["registration_sha256"] == forward.REG
        and issue["registration_commit"] == forward.REG_COMMIT
        and witness["schema"] == "s79-github-pregame-witness/1"
        and witness["public_sha256"] == ledger.hashed(raw)
        and witness["blob"] == git_blob(raw)
        and witness["path"]
        == f"releases/section79/forward/{issue['season']}/w{issue['week']:02d}/issue.json"
        and all(
            witness[k] == issue[k]
            for k in (
                "issued_at",
                "case_identity_sha256",
                "private_packet_sha256",
                "ordered_membership_sha256",
            )
        )
    ):
        raise ValueError("Incorrect immutable issue/witness binding")
    immutable_revision(witness["commit"])
    for at in (
        instant(witness["observed_at"]),
        parsedate_to_datetime(witness["github_contents_date"]),
        parsedate_to_datetime(witness["github_raw_date"]),
    ):
        if (
            not instant(issue["issued_at"])
            <= at
            < instant(issue["cohort_first_kickoff"])
        ):
            raise ValueError("Independent service readback missed the pregame window")


def main_head():
    raw, _ = github.fetch(github.API + "/git/ref/heads/main", maximum=100_000)
    ref = json.loads(raw)
    if ref["ref"] != "refs/heads/main" or ref["object"]["type"] != "commit":
        raise ValueError("Unexpected public source ref")
    return immutable_revision(ref["object"]["sha"])


def witness_now(season, week):
    base = forward.public_dir(season, week)
    rel = (base / "issue.json").relative_to(forward.ROOT).as_posix()
    head = main_head()
    body, response = github.get_file(rel, head, github.fetch)
    raw, trace = github.fetch(
        f"https://raw.githubusercontent.com/NickNicky19/NFL-matchup-context-lab/{head}/{rel}",
        maximum=2_000_000,
        accept="application/json",
    )
    if body != (base / "issue.json").read_bytes() or raw != body:
        raise ValueError("Independent GitHub source or served bytes differ")
    issue = json.loads(raw)
    if (issue["season"], issue["week"]) != (season, week) or encoded(issue) != raw:
        raise ValueError("Unexpected weekly identity or encoding")
    dest = base / "witness.json"
    if dest.exists():
        existing = json.loads(dest.read_bytes())
        bound(issue, existing)
        return existing
    result = {
        k: issue[k]
        for k in (
            "issued_at",
            "case_identity_sha256",
            "private_packet_sha256",
            "ordered_membership_sha256",
        )
    }
    result.update(
        schema="s79-github-pregame-witness/1",
        path=rel,
        commit=head,
        blob=git_blob(raw),
        public_sha256=ledger.hashed(raw),
        github_contents_date=response["http_date"],
        github_raw_date=trace["http_date"],
        observed_at=parent.now(),
        github_contents_url=response["url"],
        github_raw_url=trace["url"],
    )
    bound(issue, result)
    immutable_write(dest, encoded(result))
    return result


def reopen(season, week, owner):
    paths = forward.public_dir(season, week)
    issue = json.loads((paths / "issue.json").read_bytes())
    witness = json.loads((paths / "witness.json").read_bytes())
    bound(issue, witness)
    original, _ = github.get_file(
        witness["path"], immutable_revision(witness["commit"]), github.fetch
    )
    proof, _ = github.get_file(
        (paths / "witness.json").relative_to(forward.ROOT).as_posix(),
        main_head(),
        github.fetch,
    )
    if original != encoded(issue) or proof != encoded(witness):
        raise ValueError("Canonical grade source or witness changed")
    frozen = forward.unpack(owner / "issued.json.gz")
    if forward.public_issue(frozen) != issue or (season, week) != (
        issue["season"],
        issue["week"],
    ):
        raise ValueError(
            "Private issue no longer matches the original witnessed case or order"
        )
    parent.qualify(
        frozen["cases"],
        frozen["schedule"],
        frozen["schedule_observed"],
        frozen["issued_at"],
        season,
        week,
    )
    return frozen, issue, witness


def mean(xs):
    return float(sum(xs) / len(xs)) if xs else None


def scored(frozen, issue, units, source, finals, withheld, at):
    rows = frozen["cases"]
    if len(units) != len(rows) or frozen["issued_at"] != issue["issued_at"]:
        raise ValueError("Incomplete or mismatched original cases")
    for r, (state, value) in zip(rows, units, strict=True):
        if state not in {"under", "over", "push", "dnp", "unresolved"}:
            raise ValueError("Invalid settlement state")
        if state in {"under", "over", "push"}:
            if type(value) is not int or state != (
                "over"
                if value > r["line"]
                else "under"
                if value < r["line"]
                else "push"
            ):
                raise ValueError("Actual credit and original threshold disagree")
        elif value is not None:
            raise ValueError(
                "Unknown or nonappearance has a manufactured numerical outcome"
            )
        if state != "unresolved" and (
            r["game"] not in finals or instant(at) <= instant(r["kickoff"])
        ):
            raise ValueError("Earlier or unauthenticated final")
    labels = [
        dict(offer_id=r["offer_id"], state=s, actual=v)
        for r, (s, v) in zip(rows, units, strict=True)
    ]
    lookup = {r["offer_id"]: (r, label) for r, label in zip(rows, labels, strict=True)}
    if len(lookup) != len(rows):
        raise ValueError("Duplicate frozen case")
    grouped = []
    for cat in ["all", *sorted({r["category"] for r in rows})]:
        subset = [
            pair
            for pair in lookup.values()
            if cat == "all" or pair[0]["category"] == cat
        ]
        arms = sorted({a for r, _ in subset for a in r["probability"]})
        for arm in arms:
            prob = []
            logs = []
            correct = 0
            decisions = 0
            count = 0
            zero = 0
            for row, label in subset:
                pair = row["probability"].get(arm)
                if pair is None:
                    continue
                count += 1
                p = Fraction(*pair)
                if not 0 <= p <= 1:
                    raise ValueError("Invalid predicted probability")
                if label["state"] not in ("under", "over"):
                    continue
                y = int(label["state"] == "over")
                prob.append((p - y) ** 2)
                if p != Fraction(1, 2):
                    decisions += 1
                    correct += int((p > Fraction(1, 2)) == bool(y))
                realized = p if y else 1 - p
                if realized:
                    logs.append(-log(float(realized)))
                else:
                    zero += 1
            grouped.append(
                dict(
                    category=cat,
                    method=arm,
                    eligible=len(subset),
                    available=count,
                    unavailable=len(subset) - count,
                    paired=len(prob),
                    binary_brier=mean(prob),
                    log_loss=mean(logs) if not zero else None,
                    zero_mass_errors=zero,
                    decided_issued_sides=decisions,
                    correct=correct,
                )
            )
    point = []
    for cat in ["all", *sorted({r["category"] for r in rows})]:
        for name in (
            "literal_provider",
            "residual_point",
            "classic-none",
            "classic-half",
            "classic-full",
        ):
            errors = []
            for r, l in lookup.values():
                if cat != "all" and r["category"] != cat:
                    continue
                if l["state"] not in ("under", "over", "push"):
                    continue
                v = (
                    (r["classic"] or {}).get(name.split("-")[1])
                    if name.startswith("classic-")
                    else r[name]
                )
                if v is None:
                    continue
                value = Fraction(*v) if name == "residual_point" else Fraction(str(v))
                errors.append(value - l["actual"])
            point.append(
                dict(
                    category=cat,
                    method=name,
                    paired=len(errors),
                    signed_bias=mean(errors),
                    mae=mean([abs(x) for x in errors]),
                    rmse=sqrt(mean([x * x for x in errors])) if errors else None,
                )
            )
    original = frozen["original_first_six"]
    lists = []
    for name, members in [
        *frozen["lists"].items(),
        ("intact-original-website", [r["offer_id"] for r in original]),
    ]:
        # Missing matched native terms stay in the original order and never become substitutes.
        states = [
            ledger.selection_state("under", lookup[i][1]["state"])
            if i is not None
            else "unresolved"
            for i in members
        ]
        if len(members) > 6:
            raise ValueError("Capacity exceeded")
        counts = Counter(states)
        lists.append(
            dict(
                list_id=name,
                capacity=6,
                filled=len(members),
                unfilled=6 - len(members),
                membership_sha256=digest(
                    original if name == "intact-original-website" else members
                ),
                **{s: counts[s] for s in ("win", "loss", "dnp", "push", "unresolved")},
                wins_per_slot=counts["win"] / 6,
                status="unfilled"
                if len(members) < 6
                else "has_loss"
                if counts["loss"]
                else "all_hit"
                if counts["win"] == 6
                else "incomplete",
            )
        )
    fm = next(
        r
        for r in grouped
        if r["category"] == "all" and r["method"] == forward.residual.PRIMARY
    )
    known = [r["offer_id"] for r, l in lookup.values() if l["state"] != "unresolved"]
    anchors = dict(
        candidate=fm["binary_brier"],
        reference=0.25 if fm["paired"] else None,
        paired=fm["paired"],
        mean_difference=fm["binary_brier"] - 0.25 if fm["paired"] else None,
    )
    report = dict(
        schema="s79-statistical-grade/1",
        season=frozen["season"],
        week=frozen["week"],
        eligible=len(rows),
        known=len(known),
        outcomes=dict(Counter(l["state"] for l in labels)),
        source_revision=source["revision"],
        source_assets=source["assets"],
        qualified_final_games=sorted(finals),
        source_final_games=len(source["events"]),
        withheld_events=withheld,
        observed_at=at,
        forecast_issue_sha256=digest(issue),
        grade_input_sha256=issue["private_packet_sha256"],
        known_case_commitments=sorted(
            digest([issue["private_packet_sha256"], i]) for i in known
        ),
        case_identity_sha256=issue["case_identity_sha256"],
        membership_sha256=issue["ordered_membership_sha256"],
        grade_labels_sha256=digest(labels),
        binary=anchors,
        ordinary=grouped,
        numerical=point,
        lists=lists,
        native_original_status=issue["native_original_status"],
        venue_settlements_verified=0,
        joint_probability=None,
    )
    return report, labels


def grade(season, week, evidence):
    evidence = parent.private(evidence)
    owner = evidence / "section79/forward/weekly" / str(season) / f"w{week:02d}"
    out = owner / "ledger"
    public = forward.public_dir(season, week) / "grades"
    with ledger.locked_folder(out):
        frozen, pub, w = reopen(season, week, owner)
        pointer, body, source, tr = github.resolve(github.fetch)
        at = parent.now()
        if instant(at) < instant(w["observed_at"]):
            raise ValueError("Outcome query precedes authenticated issue")
        rs_refresh.verify_progress(
            github.previous_source(out), source["assets"], source["events"]
        )
        units, finals, withheld, _ = grades.official_labels(
            frozen["cases"], source, at, evidence / "section77/forward/grading-assets"
        )
        candidate, labels = scored(frozen, pub, units, source, finals, withheld, at)
        immutable_write(
            out / "labels" / (digest(labels) + ".json.gz"),
            gzip.compress(encoded(labels), mtime=0),
        )
        immutable_write(out / "intakes" / source["revision"] / "source.json", body)
        immutable_write(
            out / "intakes" / source["revision"] / "pointer.json", encoded(pointer)
        )
        value = ledger.persist(
            out / "grades",
            candidate,
            issue_sha=digest(pub),
            input_sha=pub["private_packet_sha256"],
        )
        github.write_pointer(out / "last-source.json", pointer)
        immutable_write(out / "checks" / (digest(tr) + ".json"), encoded(tr))
        # Known labels are private. Only public aggregates and irreversible commitments leave the ledger.
        export = {
            k: v
            for k, v in value.items()
            if k not in ("known_case_commitments", "source_assets")
        }
        export["private_grade_sha256"] = digest(value)
        immutable_write(public / (digest(export) + ".json"), encoded(export))
        github.write_pointer(public / "current.json", export)
        return export


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("operation", choices=("witness", "grade"))
    p.add_argument("season", type=int)
    p.add_argument("week", type=int)
    p.add_argument("--evidence", type=Path)
    a = p.parse_args()
    v = (
        witness_now(a.season, a.week)
        if a.operation == "witness"
        else grade(a.season, a.week, a.evidence)
    )
    print(
        json.dumps(
            {
                k: v.get(k)
                for k in ("public_sha256", "observed_at", "source_revision", "known")
            }
        )
    )
