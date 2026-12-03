"""Inspect the admitted upstream target contracts for exact scientific benchmark compatibility."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from . import a5_expanded as study


SOURCE_REVISION = "634199d63bff19cbb1c42af1994e87ff4d4f6567"
PANEL_PREFIX = "site/data/review35/reviewed_h1_panels-"
SOURCE_SHA256 = {
    "registry/law-inputs.json": "0e9d9928d9d802b9539f9faa329481a204cd4416ab8e162bdb13928e18e66ed0",
    "reports/audit4/consumer-readbacks.json": "987c0ea3946373a16eef1037bd9688dc0599f558469b9f2743a323377f367924",
    "site/data/laws/law_eligibility.json": "e9eb5e23112918cee557195578ae94821518c7f0e64858cafa61408a706fc9b4",
    "site/data/laws/probability_baselines.json": "1f38f17382fd6c3d9bb63e5e729ad6f70c05d3d03a125a86fb58420b99f7d079",
    "site/data/research/players/2026-w13.json": "bd4f2f1cafc884160350bfc2cd1157bd51c6e979827dc95d219597e9c3ac1666",
    PANEL_PREFIX + "pass_att.json": "a6d693acc7aff0c44653b7a4820c12ac1acd6ed7e331075739998967e29c1677",
    PANEL_PREFIX + "pass_cmp.json": "e0341417bb1f8490d5ffcbbcf00f389f73f2f348b057b8f9932efa606c542018",
    PANEL_PREFIX + "pass_int.json": "dece35761572bba9a153309f0eccede29d664cf855e445da4b4d29bccb30bfc5",
    PANEL_PREFIX + "pass_td.json": "1ee9bd54887bd1d08be72ebd7f0b2ec951e1c0326d77ba8bf863df562a0ffe75",
    PANEL_PREFIX + "pass_yd.json": "6bc83a6a6b7bc3cf2f58ef826e33377dce3e66970937bb7e0cd449ffa7878556",
    PANEL_PREFIX + "rec.json": "19e3be5942e319bee4c07a5aaa440dbdc15ec76cac1bbbbfc4d2aa18ab2ef890",
    PANEL_PREFIX + "rec_yd.json": "1f3bbcacc33f04e270e0cf759e48dfd057cd7aaab7be5b9251123e5a54a84151",
    PANEL_PREFIX + "rush_att.json": "9e33501ebb567cb2493de1490136ec7f0cd38cad98935cb3afd93da91927366a",
    PANEL_PREFIX + "rush_rec_yd.json": "227820434f0164f77aa095aed1f04d99201bdc1ce8009287e4f4337611d52d51",
    PANEL_PREFIX + "rush_yd.json": "46db4c4048553781392d13cc7d09c62a808e684225d26b0a1f17b7cf937e6988",
}


def pinned_input(root, path, archive_root=None):
    """Accept matching working/archive bytes, or reopen the exact Git object after a refresh."""
    digest = SOURCE_SHA256[path]
    for folder in (root, archive_root):
        if folder is None or not (folder / path).is_file():
            continue
        data = (folder / path).read_bytes()
        if sha256(data).hexdigest() == digest:
            return data
    try:
        data = subprocess.check_output(
            ["git", "-C", str(root), "show", f"{SOURCE_REVISION}:{path}"],
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError(
            f"Missing immutable input {path} at {SOURCE_REVISION}, SHA-256 {digest}. "
            "Supply the extracted original checkout with --archive-root."
        ) from exc
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected immutable source digest for {path} at {SOURCE_REVISION}")
    return data


def audit(root, archive_root=None):
    target_ids = {"longest_reception", "halves_100"}
    files = {}

    def read(path):
        blob = pinned_input(root, path, archive_root)
        files[path] = sha256(blob).hexdigest()
        return json.loads(blob)

    board = read("site/data/research/players/2026-w13.json")
    board = board if isinstance(board, list) else board["rows"]
    laws = read("site/data/laws/law_eligibility.json")
    panels = read("site/data/laws/probability_baselines.json")
    direct = []
    for path in sorted(p for p in SOURCE_SHA256 if p.startswith(PANEL_PREFIX)):
        a = read(path)
        direct.extend(a if isinstance(a, list) else a["rows"])
    inputs = read("registry/law-inputs.json")
    producer = read("reports/audit4/consumer-readbacks.json")

    # The target names identify exact full-game variables. A related receiver-yards or
    # receptions category is insufficient to reconstruct the distribution of the maximum.
    def record(owner, data, notes):
        counted = Counter(x["category"] for x in data)
        return dict(
            owner=owner,
            audited_record_count=len(data),
            categories=dict(sorted(counted.items())),
            candidate_targets_present={t: counted[t] for t in sorted(target_ids)},
            scope=notes,
        )

    coverage = [record("Website", board, "Frozen full-game producer board listed by the Lab.")]
    for owner in ("A", "B", "C"):
        coverage.append(
            record(
                owner,
                [r for r in laws if r["owner"] == owner],
                "Archived W13 native product/forecast eligibility contracts.",
            )
        )
    coverage.append(
        record(
            "B",
            panels,
            "Received published numerical Brier-baseline panels, classified by native statistical target.",
        )
    )
    coverage.append(
        record(
            "C",
            direct,
            "Received historical probability-first H1 score panels, all named statistical categories.",
        )
    )
    return dict(
        schema="expanded-target-external-compatibility/1",
        edition="634199d",
        sources=files,
        reported_owner_heads_at_audit4=producer["owner_heads"],
        coverage=coverage,
        pinned_artifact_bindings=[
            dict(
                owner=v["owner"],
                repository=v["repo"],
                commit=v["revision"],
                path=v["path"],
                sha256=v["sha256"],
            )
            for v in inputs.values()
        ],
        compatible_received_laws=sum(sum(r["candidate_targets_present"].values()) for r in coverage),
        disposition="Unchanged league and prior count laws are the strongest admitted matched controls for these two targets. A/B/C and Website products outside the reopened admitted artifacts may exist; their target definition, original frame, horizon and unchanged case-level forecast would require readback.",
    )


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--archive-root", type=Path, help="Extracted original source tree for a Git-free replay")
    args = ap.parse_args()
    result = audit(study.ROOT, args.archive_root)
    study.previous.dump(args.out, result)
    print(
        [(r["owner"], r["audited_record_count"]) for r in result["coverage"]],
        result["compatible_received_laws"],
    )
