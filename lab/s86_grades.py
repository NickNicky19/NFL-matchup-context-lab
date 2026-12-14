"""Owner-only December audit. Read immutable issues, append official-source grades.
The gamebook view stays separate from the registered (narrower) native ledger.
"""

import argparse
from pathlib import Path
from collections import Counter
from . import (
    s77_grade as ledger,
    s77_owner_refresh as intake,
    s78_forward_grade as mix,
    s78_forward_grid_grade as grid,
    s78_forward_confirmation as confirm,
    s78_linked_grades,
    s79_forward_grade as residual,
    s80_forward_grade as balanced,
    s85_grades as g,
    s85_grades_supplement as supplement,
    rs_refresh,
)
from .selection_policy import digest, encoded
from .evaluate import instant
from .s85_grades import require, read, save, compressed, ROOT

KEYS = (
    "offer_id",
    "option_commitment",
    "season",
    "week",
    "event",
    "game",
    "gsis",
    "player",
    "role",
    "team",
    "opponent",
    "book",
    "period",
    "line",
    "kickoff",
    "category",
    "source_observed",
)


def align(parent, packets):
    def keys(packet):
        return [tuple(row[k] for k in KEYS) for row in packet["cases"]]

    reference = keys(parent)
    require(
        len(set(x[0] for x in reference)) == len(reference)
        and all(keys(p) == reference for p in packets),
        "Duplicate, shifted or changed original term",
    )


def original(owner, n):
    return owner / f"section{n}/forward/weekly/2026/w14"


def public(n):
    return ROOT / f"releases/section{n}/forward/2026/w14"


def mixture_files(owner, week):
    here = original(owner, 78) if week == 14 else owner / "section78/forward"
    path = public(78) if week == 14 else ROOT / "reports/section78"
    prefix = "" if week == 14 else "forward-"
    return (
        here / "issued.json.gz",
        path / (prefix + "issue.json"),
        path / (prefix + "witness.json"),
        here / "ledger",
    )


def persist(out, pub, grade, labels, src):
    with ledger.locked_folder(out):
        ptr = dict(revision=src["revision"], receipt_sha256=digest(src))
        intake.validate_source(ptr, encoded(src))
        rs_refresh.verify_progress(
            intake.previous_source(out), src["assets"], src["events"]
        )
        require(
            grade["source_revision"] == ptr["revision"]
            and grade.get("grade_labels_sha256", grade.get("labels_sha256"))
            == digest(labels),
            "Wrong parent grade or source",
        )
        compressed(out / "labels" / (digest(labels) + ".json.gz"), labels)
        save(out / "intakes" / src["revision"] / "source.json", src)
        save(out / "intakes" / src["revision"] / "pointer.json", ptr)
        value = ledger.persist(
            out / "grades",
            grade,
            issue_sha=digest(pub),
            input_sha=pub["private_packet_sha256"],
        )
        intake.write_pointer(out / "last-source.json", ptr)
        return value


def sanitized(value):
    return {
        k: v
        for k, v in value.items()
        if k not in ("known_case_commitments", "source_assets")
    } | dict(private_grade_sha256=digest(value))


def export(n, value):
    aggregate = sanitized(value)
    path = public(n) / "grades"
    pointer = path / "current.json"
    if n == 80:
        aggregate["primary"] = [
            {k: v for k, v in r.items() if k != "game_wins_difference"}
            for r in aggregate["primary"]
        ]
        aggregate["detailed_list_count"] = len(aggregate["lists"])
        aggregate["detailed_lists_sha256"] = digest(aggregate["lists"])
        aggregate["lists"] = [
            r
            for r in aggregate["lists"]
            if r["trial"].endswith("/all") and r["capacity"] == 6
        ]
        pointer = ROOT / "reports/section80/forward-grades/2026/w14.json"
    if pointer.exists() and instant(read(pointer)["observed_at"]) > instant(
        value["observed_at"]
    ):
        raise ValueError("Do not regress published grade")
    save(path / (digest(aggregate) + ".json"), aggregate)
    intake.write_pointer(pointer, aggregate)


def mixture(owner, inputs, week):
    src, at, assets, data = inputs
    body, doc, proof, out = mixture_files(owner, week)
    mix.authenticate_documents(doc, proof)
    packet, pub, w = mix.verified_issue(body, doc, proof)
    require(instant(at) >= instant(w["observed_at"]), "Grading before witness")
    cases = packet["cases"]
    schedule = g.schedule_for(assets)
    units, finals, held = ledger.outcome_units(
        ledger.original_w13_role_view(data, cases, src["revision"]),
        schedule,
        cases,
        at,
        week=week,
    )
    candidate, labels = mix.score(packet, pub, units, finals, held, src, at)
    value = persist(out, pub, candidate, labels, src)
    print(week, "mixture", digest(value), Counter(s for s, y in units), flush=True)
    return packet, value, units, finals, held


def history(owner, week):
    body, doc, proof, out = mixture_files(owner, week)
    path = body.parent / "grid"
    z = grid.run(
        body,
        doc,
        proof,
        path,
        doc.with_name(doc.name.replace("issue", "grid-issue")),
        proof.with_name(proof.name.replace("witness", "grid-witness")),
        out,
        path / "grades",
        live=False,
    )
    print("grid", week, z["panels"], z["panels_sha256"], flush=True)
    return z


def week14(owner, inputs, stage):
    src, at, assets, data = inputs
    packet, value, units, finals, held = mixture(owner, inputs, 14)
    a79 = original(owner, 79)
    f79, p79, w79 = residual.reopen(2026, 14, a79)
    f80, p80, w80 = balanced.reopen(owner, 2026, 14)
    f84 = read(original(owner, 84) / "issued.json.gz")
    align(packet, [f79, f80, f84])
    require(
        all(instant(at) >= instant(w["observed_at"]) for w in (w79, w80)),
        "Check before original witness",
    )
    candidate, labels = residual.scored(f79, p79, units, src, finals, held, at)
    v79 = persist(a79 / "ledger", p79, candidate, labels, src)
    print("s79", v79["known"], digest(v79), flush=True)
    candidate = balanced.scored(f80, p80, v79, labels, at)
    out = original(owner, 80) / "ledger"
    with ledger.locked_folder(out):
        compressed(out / "labels" / (digest(labels) + ".json.gz"), labels)
        v80 = ledger.persist(
            out / "grades",
            candidate,
            issue_sha=digest(p80),
            input_sha=p80["private_packet_sha256"],
        )
    print("s80", v80["known"], digest(v80), flush=True)
    for n, v in ((78, value), (79, v79), (80, v80)):
        export(n, v)
    z = history(owner, 14)
    save(stage / "grid14.json", sanitized(z))
    return value, v79, v80, z


def week13(owner, inputs, stage):
    src, at, assets, data = inputs
    old = owner / "section77/forward"
    a = ledger.hosted(
        ROOT,
        data,
        assets,
        source_revision=src["revision"],
        observed_at=at,
        capsule_b64=(old / "grade-capsule.b64").read_text(),
        output=old / "owner-live/grades",
    )
    print("s77", a["known"], digest(a), flush=True)
    prev = supplement.earlier(
        owner, owner / "section85/sources", stage, data, at, src, assets
    )
    save(stage / "earlier.json", prev)
    prior = read(owner / "section85/grades/reviewed-earlier-labels.json.gz")
    print(
        "earlier",
        prev["states"],
        prior == read(stage / "reviewed-earlier-labels.json.gz"),
        flush=True,
    )
    b = g.append_sleeper(owner, owner, owner / "section85/sources", inputs)
    save(stage / "sleeper.json", b)
    print("S83", digest(b), flush=True)
    packet, value, *_ = mixture(owner, inputs, 13)
    root = owner / "section78/forward"
    heads = dict(s77=a, mixture=value)
    for m, path in [
        ("transport", root / "transport-grades"),
        ("carryover", root.parent / "carryover/witness-bound-grades"),
    ]:
        heads[m] = s78_linked_grades.run(
            root, m, root / "ledger", path, current_parent=True
        )
    heads["grid"] = history(owner, 13)
    save(stage / "w13.json", {k: sanitized(v) for k, v in heads.items()})
    return heads


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("owner", type=Path)
    p.add_argument("mode", choices=["w13", "w14", "grid", "combined", "shadow"])
    args = p.parse_args()
    owner = args.owner.resolve()
    require(not owner.is_relative_to(ROOT), "Use the private workspace")
    stage = owner / "section86/grades"
    inputs = g.observed(owner / "section86/credit")
    if args.mode == "w14":
        week14(owner, inputs, stage)
    elif args.mode == "w13":
        week13(owner, inputs, stage)
    elif args.mode == "grid":
        save(stage / "grid14.json", sanitized(history(owner, 14)))
    elif args.mode == "combined":
        save(
            stage / "combined.json",
            confirm.combine([mixture_files(owner, w) for w in (13, 14)]),
        )
    else:
        from .s86_shadow import run

        run(owner, inputs, stage)


if __name__ == "__main__":
    main()
