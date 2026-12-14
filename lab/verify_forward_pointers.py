"""Read-only public lineage of the three Week 14 grade snapshots.

The filenames hash public bytes. Predecessor links hash the private originals.
This verifies the published projection, not the private case-level arithmetic.
"""
import re

from . import rs_refresh, s77_owner_refresh, sources
from .evaluate import instant
from .origin_audit import git, parse, require, sha

FOLDER = r"releases/section(78|79|84)/forward/2026/w14/grades"
POINTER = re.compile(FOLDER + r"/current\.json")
MEMBER = re.compile(FOLDER + r"/")
SHA = re.compile(r"[0-9a-f]{64}")


def memberships(section, issue, row):
    lists = row["lists"]
    if section == "78":
        require(row["id"] == issue["id"] and issue["lists"] == [
            dict(capacity=r["capacity"], filled=r["selected"], model=r["model"], side=r["side"],
                 sha256=r["ordered_membership_sha256"], unfilled=r["unfilled"]) for r in lists
        ], "W14 mixture memberships changed")
    elif section == "79":
        require(row["membership_sha256"] == issue["ordered_membership_sha256"]
                and row["native_original_status"] == issue["native_original_status"]
                and len(lists) == len(issue["filled"]) + 1
                and {r["list_id"]: r["filled"] for r in lists}
                == dict(issue["filled"], **{"intact-original-website": issue["native_original_status"]["original"]})
                and all(r["capacity"] == 6 for r in lists), "W14 residual memberships changed")
    else:
        keys = ("common", "comparator", "filled", "method", "mode", "requested", "side", "side_eligible")
        require(row["order_sha256"] == issue["ordered_membership_sha256"]
                and len(lists) == len(issue["list_commitments"])
                and all(r["ordered_membership_sha256"] == frozen["first6_sha256"]
                        and all(r[k] == frozen[k] for k in keys)
                        for r, frozen in zip(lists, issue["list_commitments"])),
                "W14 shadow memberships changed")
    fields = (("wins", "losses", "push", "dnp", "pending", "unknown") if section == "84"
              else ("win", "loss", "push", "dnp", "unresolved"))
    for r in lists:
        filled = r["selected" if section == "78" else "filled"]
        capacity = r["requested" if section == "84" else "capacity"]
        require(all(type(r[k]) is int and r[k] >= 0 for k in fields + ("unfilled",))
                and sum(r[k] for k in fields) == filled and filled + r["unfilled"] == capacity,
                "W14 list counts differ from original capacity")


def records(root, folder, section, additions):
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
            "W14 forecast and witness binding differ")
    git(root, "merge-base", "--is-ancestor", additions[proof["path"]], additions[proof_path.relative_to(root).as_posix()])
    schema = "s84-shadow-statistical-grade/1" if section == "84" else f"s{section}-statistical-grade/1"
    by_private = {None: None}
    saved = {}
    for path in folder.iterdir():
        if path.name == "current.json":
            continue
        require(path.is_file() and path.name == sha(path.read_bytes()) + ".json",
                "Wrong W14 aggregate grade filename")
        row = parse(path.read_bytes())
        key = row["private_grade_sha256"]
        require(SHA.fullmatch(key) and key not in by_private
                and SHA.fullmatch(row["source_revision"])
                and SHA.fullmatch(row["grade_labels_sha256" if section == "79" else "labels_sha256"])
                and row["schema"] == schema and row["season"] == issue["season"] == 2026
                and row["week"] == issue["week"] == 14 and row["forecast_issue_sha256"] == sha(issue_body)
                and row["grade_input_sha256"] == issue["private_packet_sha256"]
                and row["eligible"] == issue.get("eligible", issue.get("case_count"))
                and (section == "84" or row["case_identity_sha256"] == issue["case_identity_sha256"])
                and row["venue_settlements_verified"] == 0
                and instant(row["observed_at"]) >= instant(proof["observed_at"]),
                "Unbound or repeated W14 grade")
        memberships(section, issue, row)
        git(root, "merge-base", "--is-ancestor", additions[proof_path.relative_to(root).as_posix()],
            additions[path.relative_to(root).as_posix()])
        by_private[key] = path.stem
        saved[path.stem] = (path, row)
    require(all(r["previous_grade_sha256"] in by_private for _, r in saved.values()),
            "Missing W14 predecessor commitment")
    return {k: (by_private[r["previous_grade_sha256"]], path, r, r) for k, (path, r) in saved.items()}


def verify_progress(root, row, previous, prior_source, commit, additions):
    revision = row["source_revision"]
    source = f"releases/forward-outcomes/2026/w14/{revision}.json"
    if source not in additions:
        source = f"releases/sequence-rankings/2026/{revision}/source.json"
    require(source in additions, "Missing W14 outcome source revision")
    git(root, "merge-base", "--is-ancestor", additions[source], commit)
    raw = (root / source).read_bytes()
    authority = parse(raw)
    s77_owner_refresh.validate_source(dict(revision=revision, receipt_sha256=sha(raw)), raw)
    clock = instant(authority.get("observed") or authority["as_of"])
    finals = row["qualified_final_games"]
    require(all(instant(s["updated_at"]) <= clock for s in authority["assets"].values())
            and clock <= instant(row["observed_at"]) and len(set(finals)) == len(finals)
            and set(finals) <= {g for g in authority["events"] if g.startswith("2026_14_")}
            and row.get("source_final_games", len(authority["events"])) == len(authority["events"])
            and type(row["known"]) is int and 0 <= row["known"] <= row["eligible"]
            and (finals or row["known"] == 0), "W14 grade source, finals or chronology differ")
    if previous:
        require(row["known"] >= previous["known"]
                and set(previous["qualified_final_games"]) <= set(finals)
                and instant(previous["observed_at"]) <= instant(row["observed_at"])
                and [(r.get("list_id"), r.get("membership_sha256")) for r in row["lists"]]
                == [(r.get("list_id"), r.get("membership_sha256")) for r in previous["lists"]],
                "Regressive W14 grade or changed original order")
        rs_refresh.verify_progress(prior_source, authority["assets"], authority["events"])
    return authority
