"""Evaluate a single prespecified, four-comparison prospective family from witnessed weekly grades."""

from collections import Counter
import numpy as np
from . import s77_grade as ledger, s77_owner_refresh as github, s80_forward as f
from .selection_policy import digest, encoded
from .sources import immutable_write


def summarize(grades):
    seen = set()
    for g in grades:
        key = g["season"], g["week"]
        if (
            key in seen
            or len(g["primary"]) != 4
            or {(p["pair"], p["side"]) for p in g["primary"]}
            != {(c, s) for c in f.PRIMARY for s in f.SIDES}
        ):
            raise ValueError(
                "Duplicate week or incomplete prespecified comparison family"
            )
        seen.add(key)
    rows, blocks = [], []
    for method in f.PRIMARY:
        for side in f.SIDES:
            weekly, games, a, b = [], Counter(), Counter(), Counter()
            unknown_a = unknown_b = 0
            for g in grades:
                p = next(
                    r for r in g["primary"] if (r["pair"], r["side"]) == (method, side)
                )
                game_differences = p["game_wins_difference"]
                difference = p["challenger"]["win"] - p["website"]["win"]
                if (
                    sum(game_differences.values()) != difference
                    or set(games) & game_differences.keys()
                ):
                    raise ValueError(
                        "Mismatched game contributions or reused event between weeks"
                    )
                games.update(game_differences)
                weekly.append(difference)
                unknown_a += p["unknown_challenger_exclusive"]
                unknown_b += p["unknown_website_exclusive"]
                for orig, total in ((p["challenger"], a), (p["website"], b)):
                    total.update(
                        {
                            k: orig[k]
                            for k in (
                                "requested",
                                "filled",
                                "win",
                                "loss",
                                "dnp",
                                "push",
                                "unresolved",
                                "unfilled",
                                "final_qualifiable",
                                "fully_graded",
                                "all_hit",
                            )
                        }
                    )
            slots = 6 * len(grades)
            if a["requested"] != slots or b["requested"] != slots:
                raise ValueError("Registered denominator changed")
            complete = sum(g["fully_observed_week"] for g in grades)

            def coverage(x):
                return x["final_qualifiable"] / slots if slots else None

            enough = (
                slots >= 48
                and complete == len(grades)
                and complete >= 8
                and len(games) >= 40
                and all(10 * x["final_qualifiable"] >= 9 * slots for x in (a, b))
            )
            diff = sum(weekly)
            rows.append(
                dict(
                    pair=method,
                    side=side,
                    weeks=len(grades),
                    fully_observed_weeks=complete,
                    requested_slots=slots,
                    distinct_games=len(games),
                    challenger=dict(a),
                    website=dict(b),
                    challenger_final_coverage=coverage(a),
                    website_final_coverage=coverage(b),
                    delta=diff / slots if slots else None,
                    bounds=[(diff - unknown_b) / slots, (diff + unknown_a) / slots]
                    if slots
                    else None,
                    support_qualified=enough,
                    intervals=None,
                    gate_passed=False,
                )
            )
            blocks.append((weekly, list(games.values())))
    return rows, blocks


def intervals(values, slots):
    rng = np.random.default_rng(8001)
    v = np.array(values)
    rep = np.concatenate(
        [
            rng.choice(v, (500, len(v)), replace=True).sum(axis=1) / slots
            for _ in range(40)
        ]
    )
    return {
        str(k): np.quantile(rep, [0.025 / k, 1 - 0.025 / k]).tolist() for k in (4, 6)
    }


def report(grades, missing=()):
    rows, blocks = summarize(grades)
    ready = not missing and all(r["support_qualified"] for r in rows)
    if ready:
        for row, (week, game) in zip(rows, blocks, strict=True):
            row["intervals"] = {
                axis: intervals(values, row["requested_slots"])
                for axis, values in (("week", week), ("game", game))
            }
            row["gate_passed"] = row["bounds"][0] > 0 and all(
                a["4"][0] > 0 for a in row["intervals"].values()
            )
    return dict(
        schema="s80-prospective-family/1",
        registration_sha256=f.REG,
        witnessed_weeks=len(grades) + len(missing),
        ungraded_witnessed_weeks=list(missing),
        weeks=[
            dict(season=g["season"], week=g["week"], grade_sha256=digest(g))
            for g in grades
        ],
        primary=rows,
        qualifies_for_first_look=ready,
        admission="Independent verification and separate production decision required"
        if ready
        else "Insufficient prospective evidence",
        section79="Original ranking-only Under and Brier tests retain independent definitions; no combined superiority claim.",
    )


def update(evidence):
    grades, missing = [], []
    for witness in sorted(
        (f.ROOT / "releases/section80/forward").glob("*/w*/witness.json")
    ):
        season, week = int(witness.parent.parent.name), int(witness.parent.name[1:])
        owner = f.owner_dir(evidence, season, week)
        issue = f.read(witness.parent / "issue.json")
        from .s80_forward_grade import check_witness

        check_witness(issue, f.read(witness))
        marks = owner / "ledger/grades"
        if not (marks / "current.json").exists():
            missing.append(f"{season}-W{week}")
            continue
        _, g, interrupted = ledger.reopen(
            marks, issue_sha=digest(issue), input_sha=issue["private_packet_sha256"]
        )
        if interrupted or (season, week) != (g["season"], g["week"]):
            raise ValueError("Incomplete or foreign weekly grade")
        grades.append(g)
    private = f.shared.private(evidence) / "section80/forward/family"
    private.mkdir(parents=True, exist_ok=True)
    with ledger.locked_folder(private):
        first = private / "first-look.json"
        archive = f.ROOT / "releases/section80/forward/family"
        preserved = list(archive.glob("*.json"))
        if len(preserved) > 1:
            raise ValueError("Multiple first-look editions are forbidden")
        if preserved:
            record = f.read(preserved[0])
            if (
                preserved[0].stem != digest(record)
                or record.get("registration_sha256") != f.REG
                or record.get("qualifies_for_first_look") is not True
            ):
                raise ValueError("Invalid archived first look")
            # Recovery after interruption or on a fresh authorized owner checkout.
            immutable_write(first, encoded(record))
        fresh = report(grades, missing) if not first.exists() else None
        if first.exists():
            original = f.read(first)
            rel = (
                f.ROOT
                / "releases/section80/forward/family"
                / (digest(original) + ".json")
            )
            if not rel.is_file() or rel.read_bytes() != encoded(original):
                raise ValueError("Missing or altered first-look archive")
            rows, _ = summarize(grades)
            fresh = dict(
                schema="s80-prospective-family/1",
                registration_sha256=f.REG,
                witnessed_weeks=len(grades) + len(missing),
                ungraded_witnessed_weeks=missing,
                primary=rows,
                first_look_sha256=digest(original),
                admission="Single inferential look complete; subsequent weekly figures descriptive",
            )
        elif fresh["qualifies_for_first_look"]:
            immutable_write(
                f.ROOT
                / "releases/section80/forward/family"
                / (digest(fresh) + ".json"),
                encoded(fresh),
            )
            immutable_write(first, encoded(fresh))
        github.write_pointer(f.REPORT / "forward-confirmation.json", fresh)
        return fresh
