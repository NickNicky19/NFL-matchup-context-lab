"""Read-only public lineage of the Week 14 and 15 grade snapshots.

The filenames hash public bytes. Predecessor links hash the private originals.
This verifies the published projection, not the private case-level arithmetic.
"""
import re
from pathlib import Path

from . import rs_refresh, s77_owner_refresh, sources
from .evaluate import instant
from .origin_audit import git, parse, require, sha

FOLDER = r"releases/section(78|79|84)/forward/2026/w(14|15)/grades"
POINTER = re.compile(FOLDER + r"/current\.json")
MEMBER = re.compile(FOLDER + r"/")
SHA = re.compile(r"[0-9a-f]{64}")


def memberships(section, issue, row):
    lists = row["lists"]
    if section == "78":
        require(row["id"] == issue["id"] and issue["lists"] == [
            dict(capacity=r["capacity"], filled=r["selected"], model=r["model"], side=r["side"],
                 sha256=r["ordered_membership_sha256"], unfilled=r["unfilled"]) for r in lists
        ], "Weekly mixture memberships changed")
    elif section == "79":
        require(row["membership_sha256"] == issue["ordered_membership_sha256"]
                and row["native_original_status"] == issue["native_original_status"]
                and len(lists) == len(issue["filled"]) + 1
                and {r["list_id"]: r["filled"] for r in lists}
                == dict(issue["filled"], **{"intact-original-website": issue["native_original_status"]["original"]})
                and all(r["capacity"] == 6 for r in lists), "Weekly residual memberships changed")
    else:
        keys = ("common", "comparator", "filled", "method", "mode", "requested", "side", "side_eligible")
        require(row["order_sha256"] == issue["ordered_membership_sha256"]
                and len(lists) == len(issue["list_commitments"])
                and all(r["ordered_membership_sha256"] == frozen["first6_sha256"]
                        and all(r[k] == frozen[k] for k in keys)
                        for r, frozen in zip(lists, issue["list_commitments"])),
                "Weekly shadow memberships changed")
    fields = (("wins", "losses", "push", "dnp", "pending", "unknown") if section == "84"
              else ("win", "loss", "push", "dnp", "unresolved"))
    for r in lists:
        filled = r["selected" if section == "78" else "filled"]
        capacity = r["requested" if section == "84" else "capacity"]
        require(all(type(r[k]) is int and r[k] >= 0 for k in fields + ("unfilled",))
                and sum(r[k] for k in fields) == filled and filled + r["unfilled"] == capacity,
                "Weekly list counts differ from original capacity")


def records(root, folder, section, additions):
    week = int(folder.parent.name[1:])
    issue_path = folder.parent / "issue.json"
    issue_body = issue_path.read_bytes()
    issue = parse(issue_body)
    proof_path = folder.parent / "witness.json"
    proof = parse(proof_path.read_bytes())
    require(proof["path"] == issue_path.relative_to(root).as_posix()
            and proof.get("public_sha256", proof.get("sha256")) == sha(issue_body)
            and proof.get("blob", proof.get("git_blob")) == sources.git_blob(issue_body)
            and proof["private_packet_sha256"] == issue["private_packet_sha256"]
            and instant(issue["issued_at"]) <= instant(proof["observed_at"]) < instant(issue["cohort_first_kickoff"]),
            "Weekly forecast and witness binding differ")
    git(root, "merge-base", "--is-ancestor", additions[proof["path"]], additions[proof_path.relative_to(root).as_posix()])
    schema = "s84-shadow-statistical-grade/1" if section == "84" else f"s{section}-statistical-grade/1"
    by_private = {None: None}
    saved = {}
    for path in folder.iterdir():
        if path.name == "current.json":
            continue
        require(path.is_file() and path.name == sha(path.read_bytes()) + ".json",
                "Wrong weekly aggregate grade filename")
        row = parse(path.read_bytes())
        key = row["private_grade_sha256"]
        require(SHA.fullmatch(key) and key not in by_private
                and SHA.fullmatch(row["source_revision"])
                and SHA.fullmatch(row["grade_labels_sha256" if section == "79" else "labels_sha256"])
                and row["schema"] == schema and row["season"] == issue["season"] == 2026
                and row["week"] == issue["week"] == week and row["forecast_issue_sha256"] == sha(issue_body)
                and row["grade_input_sha256"] == issue["private_packet_sha256"]
                and row["eligible"] == issue.get("eligible", issue.get("case_count"))
                and (section == "84" or row["case_identity_sha256"] == issue["case_identity_sha256"])
                and row["venue_settlements_verified"] == 0
                and instant(row["observed_at"]) >= instant(proof["observed_at"]),
                "Unbound or repeated weekly grade")
        memberships(section, issue, row)
        git(root, "merge-base", "--is-ancestor", additions[proof_path.relative_to(root).as_posix()],
            additions[path.relative_to(root).as_posix()])
        by_private[key] = path.stem
        saved[path.stem] = (path, row)
    require(all(r["previous_grade_sha256"] in by_private for _, r in saved.values()),
            f"Missing W{week} predecessor commitment")
    return {k: (by_private[r["previous_grade_sha256"]], path, r, r) for k, (path, r) in saved.items()}


# The public grade commitments precede publication of these source manifests.
# A later ranking build can use the same assets and carry a different clock.
# Only accept the exact intake already committed by digest in the original history.
INTAKES = {
    (14, "dec38cf57edaa7ef396352e06550a0f2bf90b271843e66f1b6e785d1ddd79e4a"):
        ("c9d101225c58eae6bd1fec58ffbb49f7bb53317c", "reports/section87/grades/receipt.json",
         "source_revision", "source_sha256"),
    (15, "f46121d3f7eb9a69b2e536439d3ef865dca842d7e8f640fb293c6cf4f36a5f1a"):
        ("62552ec354abd79e019c67559b0b0473306150aa", "reports/section92/progress.json",
         "source", "source_receipt"),
}


def outcome_source(root, week, revision, commit, additions):
    anchor = INTAKES.get((week, revision))
    if anchor:
        original, receipt, rev_field, hash_field = anchor
        git(root, "merge-base", "--is-ancestor", original, commit)
        bound = parse(git(root, "show", original + ":" + receipt))
        # An older audited checkout can predate the manifest disclosure.
        # Always obtain the digest from its own Git history, even then.
        relative = f"reports/section92/intake-w{week}.json"
        path = root / relative
        if not path.exists():
            path = Path(__file__).resolve().parents[1] / relative
        raw = path.read_bytes()
        require(bound[rev_field] == revision and bound[hash_field] == sha(raw),
                "Weekly grade intake differs from its original commitment")
        return raw
    source = f"releases/forward-outcomes/2026/w{week}/{revision}.json"
    if source not in additions:
        source = f"releases/sequence-rankings/2026/{revision}/source.json"
    require(source in additions, f"Missing W{week} outcome source revision")
    git(root, "merge-base", "--is-ancestor", additions[source], commit)
    return (root / source).read_bytes()


def verify_progress(root, row, previous, prior_source, commit, additions):
    week, revision = row["week"], row["source_revision"]
    raw = outcome_source(root, week, revision, commit, additions)
    authority = parse(raw)
    s77_owner_refresh.validate_source(dict(revision=revision, receipt_sha256=sha(raw)), raw)
    clock = instant(authority.get("observed") or authority["as_of"])
    finals = row["qualified_final_games"]
    require(all(instant(s["updated_at"]) <= clock for s in authority["assets"].values())
            and clock <= instant(row["observed_at"]) and len(set(finals)) == len(finals)
            and set(finals) <= {g for g in authority["events"] if g.startswith(f"2026_{week}_")}
            and row.get("source_final_games", len(authority["events"])) == len(authority["events"])
            and type(row["known"]) is int and 0 <= row["known"] <= row["eligible"]
            and (finals or row["known"] == 0), "Weekly grade source, finals or chronology differ")
    if previous:
        require(row["known"] >= previous["known"]
                and set(previous["qualified_final_games"]) <= set(finals)
                and instant(previous["observed_at"]) <= instant(row["observed_at"])
                and [(r.get("list_id"), r.get("membership_sha256")) for r in row["lists"]]
                == [(r.get("list_id"), r.get("membership_sha256")) for r in previous["lists"]],
                "Regressive weekly grade or changed original order")
        rs_refresh.verify_progress(prior_source, authority["assets"], authority["events"])
    return authority
