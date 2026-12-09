"""Promote reviewed owner-local Week 13 grade candidates with predecessor guards; root writer only."""

import argparse
import gzip
from pathlib import Path

from . import s77_grade, s77_owner_refresh, s79_forward_review, s85_grades as g
from .selection_policy import digest
from .sources import immutable_write


def links(staging):
    paths = [Path(row[-1]) for row in s79_forward_review.ORIGINS]
    extra = [
        Path("section82/capture/shadow-grades/editions"),
        Path("section82/editorial-shadow/grades/editions"),
    ]
    return paths + extra


def inspect(staging, owner, apply=False):
    results = []
    for rel in links(staging):
        src, dst = staging / rel, owner / rel
        current = g.read(src / "current.json")["grade"]
        candidate = g.read(src / (current + ".json"))
        expected = dict(
            issue_sha=candidate["forecast_issue_sha256"],
            input_sha=candidate["grade_input_sha256"],
        )
        k, body, partial = s77_grade.reopen(src, **expected)
        g.require(
            k == current and not partial and digest(body) == current,
            "Incomplete staged grade",
        )
        previous, old, dangling = s77_grade.reopen(dst, **expected)
        g.require(
            previous in (current, body["previous_grade_sha256"])
            and (not dangling or previous == current),
            "Owner grade advanced independently; reopen first",
        )
        if apply:
            for field, file in (
                ("labels_sha256", "section78/forward/ledger/labels"),
                ("panels_sha256", "section78/forward/grid/grades/panels"),
            ):
                if field not in body:
                    continue
                ext = ".ndjson.gz" if field == "panels_sha256" else ".json.gz"
                key = body[field]
                f = Path(file) / (key + ext)
                blob = (staging / f).read_bytes()
                g.require(
                    s77_grade.hashed(
                        blob if ext == ".ndjson.gz" else gzip.decompress(blob)
                    )
                    == key,
                    "Changed frozen evaluation projection",
                )
                immutable_write(owner / f, blob)
            # persist expects the body preceding the generated previous_grade_sha256.
            candidate = {k: v for k, v in body.items() if k != "previous_grade_sha256"}
            saved = s77_grade.persist(dst, candidate, **expected)
            g.require(
                digest(saved) == current, "Promoted head differs from signed candidate"
            )
        results.append(
            dict(
                folder=str(rel),
                prior=body["previous_grade_sha256"],
                expected=current,
                known=body["known"],
                eligible=body["eligible"],
            )
        )
    rel = Path("section83/future/grades")
    dst = owner / rel
    src = staging / rel
    expected = g.read(src / "current.json")["edition"]
    fresh = g.read(src / "editions" / (expected + ".json.gz"))
    current = g.read(dst / "current.json")["edition"]
    additions = []
    k = expected
    while k != current:
        g.require(
            k and k not in additions and len(additions) < 3,
            "Owner Sleeper grade moved; inspect first",
        )
        file = src / "editions" / (k + ".json.gz")
        item = g.read(file)
        g.require(
            digest(item) == k and item["issue_sha256"] == g.PRIOR,
            "Changed staged issue or grade",
        )
        additions.append(k)
        k = item["prior"]
    if apply and additions:
        with s77_grade.locked_folder(dst):
            g.require(
                g.read(dst / "current.json")["edition"] == current,
                "Concurrent Sleeper grade",
            )
            for k in reversed(additions):
                f = Path("editions") / (k + ".json.gz")
                immutable_write(dst / f, (src / f).read_bytes())
            s77_owner_refresh.write_pointer(
                dst / "current.json", dict(edition=expected)
            )
    results.append(
        dict(
            folder=str(rel),
            prior=fresh["prior"],
            expected=expected,
            known=sum(
                v[0] in g.s83_future_grade.KNOWN for v in fresh["units"].values()
            ),
            eligible=len(fresh["units"]),
        )
    )
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("staging", type=Path)
    p.add_argument("owner", type=Path)
    p.add_argument("--apply", action="store_true")
    p.add_argument("--receipt", type=Path)
    a = p.parse_args()
    g.require(
        not a.owner.resolve().is_relative_to(g.ROOT)
        and not a.staging.resolve().is_relative_to(g.ROOT)
        and a.owner.resolve() != a.staging.resolve(),
        "Separate private stores required",
    )
    # Validate all eight heads before advancing any. The operation is safe to resume.
    results = inspect(a.staging, a.owner)
    if a.apply:
        results = inspect(a.staging, a.owner, True)
    if a.receipt:
        g.save(a.receipt, dict(applied=a.apply, heads=results))
