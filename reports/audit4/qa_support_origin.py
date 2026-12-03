"""Independent reconstruction of the no-fit support rule and its actual pregame GitHub witness."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime
from functools import reduce
from hashlib import sha256
import json
import operator
from pathlib import Path
import subprocess
import zipfile


COMMIT = "8ca7917d6c61c3bc417a682538b6d42e8011fb1a"
REG = "b1373d42a825bf26a9ca481caced4f8585501fac"
SEAL = "reports/audit4/support-w13-issue.json"
CUTOFF_INPUT = "c218236cc3a5ddeeb449828f11ea382caa35db1e"
CASE_SHA = "a280dcf9d5b363a2961554e85c4954e38a7301383a7a9fd66113a06ad9bc7ba8"
GIT_SEAL_SHA = "d7549a36e0fa533f36c247c9b2747e97971aeb7b70d5332f9e7b8587744996ac"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def compact(x):
    return (json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def sha(b):
    return sha256(b).hexdigest()


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def date(stamp):
    d = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    require(d.tzinfo is not None, "Unqualified time")
    return d


def unique(rows, key):
    out = {key(r): r for r in rows}
    require(len(out) == len(rows), "Duplicate original identity")
    return out


def reference_factor(rows):
    if not rows:
        return 1.0
    observed = reduce(operator.add, (r["actual"] for r in rows), 0.0)
    expect = reduce(operator.add, (r["other_average"] for r in rows), 0.0)
    require(expect > 0, "Missing positive peer comparison")
    # Preserve the producer arithmetic sequence and binary float contract for rounding ties.
    shrink = 1 + (observed / expect - 1) * len(rows) / (len(rows) + 8)
    return round(min(1.25, max(0.75, shrink)), 3)


def membership_proof(cases, seal):
    ordered = []
    groups = defaultdict(list)
    for r in cases:
        ordered.append(
            [
                r["event"],
                r["player_id"],
                r["category"],
                r["candidate_alpha"],
                r["reason"],
                sha(compact(r)),
            ]
        )
        groups[r["event"]].append(r)
    require(
        len(unique(cases, lambda r: (r["event"], r["player_id"], r["category"]))) == seal["eligible"],
        "Eligible issue count differs",
    )
    require(
        ordered == seal["case_commitments"] and sha(compact(cases)) == seal["candidate_case_sha256"],
        "Case commitment changed",
    )
    require(set(groups) == set(seal["by_event"]), "Changed event membership")
    for e, sub in groups.items():
        held = seal["by_event"][e]
        require(
            held["eligible"] == len(sub)
            and held["case_sha256"] == sha(compact(sub))
            and all(x["kickoff"] == held["kickoff"] for x in sub),
            "Changed kickoff or event population",
        )


def evaluate(repo, prior_zip, cases_path, remote_path, revision):
    raw_seal = git(repo, "show", COMMIT + ":" + SEAL)
    require(
        sha(raw_seal) == GIT_SEAL_SHA and sha(cases_path.read_bytes()) == CASE_SHA,
        "Wrong pregame seal or source case file",
    )
    require(git(repo, "show", revision + ":" + SEAL) == raw_seal, "Changed latest support origin")
    commits = (
        git(repo, "log", "--full-history", "--no-renames", "--format=%H", revision, "--", SEAL)
        .decode()
        .split()
    )
    require(commits == [COMMIT], "Support issue changed since first Git persistence")
    seal = json.loads(raw_seal)
    cases = json.loads(cases_path.read_bytes())
    membership_proof(cases, seal)
    with zipfile.ZipFile(prior_zip) as z:
        classic = json.loads(z.read("expected/classic/current_target_factor_audit.json"))
        targets = json.loads(z.read("expected/supplement/factor-private/target-cases.json"))
        evidence = json.loads(
            z.read("expected/supplement/factor-private/original-peer-identities.json")
        )
        key = "inputs/origins/" + CUTOFF_INPUT + "/output/data/week.json"
        board = json.loads(z.read(key))
        require(sha(z.read(key)) == seal["source_board_sha256"], "Wrong original producer board")
    by_binding = unique(classic, lambda r: r["factor_binding_sha256"])
    traced = unique(targets, lambda r: (r["event"], r["player_id"], r["category"]))
    held = unique(cases, lambda r: (r["event"], r["player_id"], r["category"]))
    require(set(held) == set(traced) and len(classic) == len(held), "Changed source membership")
    games = {str(g["id"]): g["kickoff"] for g in board["games"]}
    require(len(games) == len(board["games"]), "Duplicate producer kickoff")
    increments = Counter()
    for case_key, row in held.items():
        target = traced[case_key]
        c = by_binding.pop(target["factor_binding_sha256"])
        require(
            row["source_binding"] == target["factor_binding_sha256"]
            and row["source_trace"] == target["factor_trace_sha256"] == c["factor_trace_sha256"],
            "Changed source peer or forecast binding",
        )
        require(
            games[row["event"]] == row["kickoff"]
            and row["factor"] == c["factor"]
            and row["season"] == 2026
            and row["week"] == 13,
            "Changed event, forecast period or factor",
        )
        peers = evidence[row["source_trace"]]
        require(
            len({(x["player_id"], x["week"]) for x in peers}) == len(peers)
            and all(x["week"] < 13 for x in peers),
            "Duplicate or target-week peer",
        )
        f = reference_factor(peers)
        require(f == row["factor"], "Published Classic ratio differs")
        game_set = {p["nflverse_game"] for p in peers if p["nflverse_game"]}
        require(
            (len(peers), len(game_set)) == (row["peer_rows"], row["games"]), "Peer sample unit differs"
        )
        complete = all(x["nflverse_game"] for x in peers)
        direction = (f > 1) - (f < 1)
        modifiers = None
        if not peers:
            state = "no_original_peers"
            stable = False
        elif not complete:
            state = "unresolved_peer_event"
            stable = None
        elif not direction:
            state = "evidence_supported_rounded_neutral"
            stable = False
        elif len(game_set) < 3:
            state = "fewer_than_three_distinct_games"
            stable = False
        else:
            modifiers = [
                reference_factor([p for p in peers if p["nflverse_game"] != g]) for g in game_set
            ]
            stable = all((k > 1) - (k < 1) == direction for k in modifiers)
            state = "stable_signed_evidence" if stable else "sign_not_stable_after_one_game"
        require(
            row["state"] == state
            and row["usable"] == stable
            and row["loo_min"] == (min(modifiers) if modifiers else None)
            and row["loo_max"] == (max(modifiers) if modifiers else None),
            "Support rule or its sample sensitivity differs",
        )
        allowed = direction < 0 or row["category"] in {"pass_att", "pass_cmp"}
        if direction == 0 or not allowed:
            alpha = 0
        elif stable is None:
            alpha = None
        elif stable:
            alpha = 0.5
        else:
            alpha = 0
        require(row["candidate_alpha"] == alpha, "Reference support decision differs")

        def point(a):
            return round(c["base"] * round(1 + a * (f - 1), 3), 2)

        for arm, strength in [("none", 0), ("half", 0.5), ("full", 1), ("candidate", alpha)]:
            require(
                row[arm] == (None if strength is None else point(strength)),
                "Unsupported forecast value",
            )
        increments[(alpha, row["candidate"] != row["none"])] += 1
    first = min(date(x["kickoff"]) for x in cases)
    report = json.loads(remote_path.read_bytes())
    for entry in report["reads"]:
        body = (remote_path.parent / (entry["sha256"] + ".body")).read_bytes()
        require(
            sha(body) == entry["sha256"] and len(body) == entry["bytes"], "Actual GitHub body differs"
        )
        value = json.loads(body)
        if entry["path"] == "git/ref/heads/main":
            require(
                value["ref"] == "refs/heads/main" and value["object"]["sha"] == report["observed_main"],
                "Wrong GitHub branch",
            )
        elif entry["path"] == "git/commits/" + COMMIT:
            require(
                value["sha"] == COMMIT
                and value["tree"]["sha"] == git(repo, "rev-parse", COMMIT + "^{tree}").decode().strip(),
                "Wrong first Git commit",
            )
        elif entry["path"].startswith("compare/"):
            require(
                value["merge_base_commit"]["sha"] == COMMIT
                and value["base_commit"]["sha"] == COMMIT
                and value["status"] in {"ahead", "identical"},
                "Commit was not reachable on main",
            )
        else:
            raise ValueError("Unexpected remote witness query")
        require(
            date(entry["observed_start_utc"])
            <= date(entry["observed_end_utc"])
            <= date(report["observation_complete_utc"])
            and date(entry["server_date_utc"]) < first,
            "Post-kickoff HTTP witness",
        )
    expected = {
        "git/ref/heads/main",
        "git/commits/" + COMMIT,
        "compare/" + COMMIT + "..." + report["observed_main"] + "?per_page=1",
    }
    require(
        {v["path"] for v in report["reads"]} == expected and len(report["reads"]) == 3,
        "Incomplete remote evidence",
    )
    require(
        git(repo, "merge-base", COMMIT, report["observed_main"]).decode().strip() == COMMIT,
        "Incorrect remote ancestry",
    )
    reg = git(repo, "show", REG + ":docs/registrations/support-aware-classic-v1.json")
    commit_time = git(repo, "show", "-s", "--format=%cI", COMMIT).decode().strip()
    require(
        seal["registration_commit"] == REG
        and sha(reg) == seal["registration_sha256"]
        and date(seal["original_cutoff"])
        <= date(seal["original_issuance"])
        <= date(seal["registration_observed"]["available_at"])
        <= date(seal["issued_at"])
        <= date(commit_time)
        <= date(report["observation_complete_utc"])
        < first,
        "Registration, issue, first commit or observed time is ineligible",
    )
    return {
        "schema": "audit4-independent-frozen-support-comparison/1",
        "source_revision": CUTOFF_INPUT,
        "verified_cases": len(held),
        "actual_events": len(games),
        "distinct_players": len({r["player_id"] for r in cases}),
        "case_sha256": CASE_SHA,
        "registration_commit": REG,
        "first_git_commit": COMMIT,
        "first_git_utc": commit_time,
        "issue_sha256": GIT_SEAL_SHA,
        "issued_at": seal["issued_at"],
        "independent_github_observed_at": report["observation_complete_utc"],
        "earliest_kickoff": first.isoformat(),
        "remote_evidence_sha256": sha(remote_path.read_bytes()),
        "alpha_half": sum(n for (a, _), n in increments.items() if a == 0.5),
        "abstained": sum(n for (a, _), n in increments.items() if a is None),
        "changed_point": sum(n for (a, change), n in increments.items() if a is not None and change),
        "original_points_compared": 3 * len(held),
        "new_point_comparisons": len(held),
        "numerical_discrepancies": 0,
        "scope": "Independent calculation from the previously sealed Classic peer identities, prior-game statistics and original forecast base. Pregame commitment and content verified. No prospective final result or predictive benefit established.",
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for flag in ("repo", "prior-zip", "cases", "remote", "out"):
        p.add_argument("--" + flag, required=True, type=Path)
    p.add_argument("--revision", required=True)
    a = p.parse_args()
    result = evaluate(a.repo, a.prior_zip, a.cases, a.remote, a.revision)
    a.out.write_text(json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n")
