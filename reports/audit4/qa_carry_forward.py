"""Independently replay the owner's archived intake and compare immutable Lab history."""

from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256, file_digest
from pathlib import Path, PurePosixPath
import json
import subprocess
import zipfile


AUDITED = "9f0fb2cecde7692f09b1df467b24536ad77bf0c3"
INTAKE = "820ea95885c53cb35ffe8e3cce0bc2a408a37976"
ZIP_SHA = "0f6f4026bfddfa528313d9b87261210e9a7783123c4029d2ea71a4fa9443a94f"
MANIFEST_SHA = "5c21f079185554d8b1e8d018b467ee92c70d54f0ce428e2d5a7edac31f63b3eb"
MATRIX_SHA = "c94030a1e56b2f96a243e6a12c349583f147f77c8afc9a95eda4578498b43058"
MATRIX_FILE = "report/checkpoint-acceptance/NFL_LAB_AUDIT3_REQUIREMENT_MATRIX.json"
PRESERVED = (
    "releases",
    "docs/registrations",
    "evidence-public",
    "reports/selections-registration-v1.json",
    "registry/factors-experiments.json",
    "registry/environment-study.json",
    "registry/external-study.json",
    "registry/repair-study-v1.json",
)


def need(condition, detail):
    if not condition:
        raise ValueError(detail)


def safe_names(names):
    need(len(names) == len(set(names)), "Duplicate archive member")
    for name in names:
        path = PurePosixPath(name)
        need(
            path.parts
            and name == str(path)
            and not path.is_absolute()
            and ".." not in path.parts
            and not any(c in name for c in ("\\", "\x00")),
            "Unsafe archive member",
        )
    return set(names)


def file_sha(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def verify_archive(path):
    need(
        path.stat().st_size == 147987395 and file_sha(path) == ZIP_SHA,
        "Prior ZIP differs from independently acknowledged bytes",
    )
    with zipfile.ZipFile(path) as package:
        names = safe_names(package.namelist())
        raw = package.read("FILES.sha256.json")
        need(sha256(raw).hexdigest() == MANIFEST_SHA, "Prior manifest digest differs")
        items = json.loads(raw)
        need(
            len(items) == 395 and set(items) | {"FILES.sha256.json"} == names,
            "Prior payload scope differs",
        )
        for name, desc in items.items():
            with package.open(name) as io:
                body_sha = file_digest(io, "sha256").hexdigest()
            need(
                package.getinfo(name).file_size == desc["bytes"] and body_sha == desc["sha256"],
                "Prior payload differs: " + name,
            )
        matrix = package.read(MATRIX_FILE)
        need(sha256(matrix).hexdigest() == MATRIX_SHA, "Original requirement matrix differs")
        return json.loads(matrix), {
            "bytes": path.stat().st_size,
            "sha256": ZIP_SHA,
            "payloads": len(items),
            "zip_entries": len(names),
            "payload_bytes": sum(x["bytes"] for x in items.values()),
            "manifest_sha256": MANIFEST_SHA,
        }


def check_matrix(original, current):
    rows = original["requirements"]
    need(
        len(rows) == 233 and len({r["id"] for r in rows}) == len(rows),
        "Unexpected prior requirement population",
    )
    lookup = {r["id"]: r for r in current}
    need(len(lookup) == len(current), "Duplicate requirement identity")
    for r in rows:
        need(lookup.get(r["id"]) == r, "Historical acceptance row changed: " + r["id"])
    return {
        "original": len(rows),
        "unchanged": len(rows),
        "additional_in_supplied_view": len(lookup) - len(rows),
        "by_original_disposition": dict(sorted(Counter(r["status"] for r in rows).items())),
        "original_matrix_sha256": MATRIX_SHA,
    }


def git(repo, *arguments):
    return subprocess.check_output(["git", "-C", str(repo), *arguments])


def files(repo, rev):
    listing = git(repo, "ls-tree", "-rz", rev, "--", *PRESERVED)
    result = {}
    for entry in filter(None, listing.split(b"\x00")):
        header, path = entry.split(b"\t", 1)
        mode, typ, blob = header.decode().split()
        need((mode, typ) == ("100644", "blob"), "Unexpected object type in immutable evidence")
        result[path.decode()] = blob
    return result


def require_continuity(before, after, touched):
    for path, blob in before.items():
        need(after.get(path) == blob, "Previously frozen object removed or modified: " + path)
        need(path not in touched, "Intervening change to frozen object: " + path)


def original_experiments(data):
    rows = data["experiments"]
    return {json.dumps(r, sort_keys=True, allow_nan=False, separators=(",", ":")) for r in rows}


def verify_history(repo, end):
    end = git(repo, "rev-parse", "--verify", end + "^{commit}").decode().strip()
    for base in (AUDITED, INTAKE):
        need(git(repo, "merge-base", base, end).decode().strip() == base, "Unexpected Lab ancestry")
    before, after = files(repo, AUDITED), files(repo, end)
    # List *all* intersecting changes. --no-renames turns replacements into a deletion plus an addition.
    # The original commit is excluded, so a changed object that later returns to its first blob still fails.
    touched = set(
        x
        for x in git(
            repo,
            "log",
            "--full-history",
            "--no-renames",
            "--diff-filter=DMT",
            "--format=",
            "--name-only",
            AUDITED + ".." + end,
            "--",
            *PRESERVED,
        )
        .decode()
        .splitlines()
        if x
    )
    require_continuity(before, after, touched)
    groups = Counter("/".join(path.split("/")[:2]) for path in before)
    old = original_experiments(json.loads(git(repo, "show", AUDITED + ":registry/experiments.json")))
    new = original_experiments(json.loads(git(repo, "show", end + ":registry/experiments.json")))
    need(old <= new, "Existing experiment registration replaced rather than extended")
    origins = {}
    for path in sorted(before):
        if path.startswith("releases/2026/w13/") and path.endswith("/origin.json"):
            raw = git(repo, "show", AUDITED + ":" + path)
            o = json.loads(raw)
            keys = [tuple(r[:3]) for r in o["points"]]
            need(len(keys) == len(set(keys)), "Duplicate numerical origin identity")
            origins[o["revision"]] = {
                "points": len(keys),
                "sha256": sha256(raw).hexdigest(),
                "git_blob": before[path],
                "issued_at": o["issued_at"],
                "first_captured_at": o["first_captured_at"],
            }
    return {
        "audited": AUDITED,
        "independent_intake": INTAKE,
        "checked_through": end,
        "retained_object_count": len(before),
        "retained_git_blobs_sha256": sha256(
            json.dumps(before, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
        "retained_groups": dict(sorted(groups.items())),
        "new_object_count": len(set(after) - set(before)),
        "intervening_mutations_to_originals": len(touched.intersection(before)),
        "unmodified_global_experiment_records": len(old),
        "point_origins": origins,
    }


def verify(repo, archive, end, current_matrix=None):
    original, z = verify_archive(archive)
    matrix = current_matrix if current_matrix is not None else original["requirements"]
    intake = json.loads(git(repo, "show", INTAKE + ":reports/audit3/independent-auditor-intake.json"))
    need(
        intake["zip_sha256"] == ZIP_SHA and intake["manifest_payloads_verified"] == z["payloads"],
        "Recipient intake differs from the archived evidence",
    )
    return {
        "schema": "audit4-independent-carry-forward/1",
        "archive": z,
        "acceptance": check_matrix(original, matrix),
        "history": verify_history(repo, end),
        "auditor_intake": {
            "checked_by_recipient": intake["checked_by_recipient"],
            "not_independently_executed": intake["not_independently_executed"],
        },
        "scope": "Reopened compressed bytes and registry identities, compared content-addressed Git history, checked source-bound point counts. This test does not evaluate outcome accuracy or certify a recipient runtime replay.",
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", required=True, type=Path)
    p.add_argument("--original-zip", required=True, type=Path)
    p.add_argument("--revision", required=True)
    p.add_argument(
        "--matrix",
        type=Path,
        help="Combined matrix with a requirements array, or a previously preserved requirements array",
    )
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args()
    new = None
    if args.matrix:
        payload = json.loads(args.matrix.read_bytes())
        new = payload["requirements"] if isinstance(payload, dict) else payload
    report = verify(args.repo, args.original_zip, args.revision, new)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n")
