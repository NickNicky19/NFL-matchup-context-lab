"""Independently verify Week 13 issue membership, history, period projections and laws."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime
import gzip
from hashlib import sha256
import json
from math import fsum, isclose, isfinite
from pathlib import Path
import subprocess

COMMIT = "1b8420dd866bfae31c7074750bcac47586604273"
ISSUE = "reports/audit4/expanded-w13-issue.json"
BODY_SHA = "bd1fcc8ed98b892f9e9a50571b4299ee98c06aecb9e3f007992e3b0205204f62"
GZIP_SHA = "cbb263e6d88fc1845574889e9e466b8324412098fcb47df27826c6604295625a"
PUBLIC_SHA = "90837597545974a8273f07f9f5275122a3df7e9914156ffb0a67785d81fbcdec"
QUARTERS = ("Q1", "Q2", "Q3", "Q4")
PARTS = (*QUARTERS, "H1", "H2", "REG", "FULL", "OT")
METRICS = {
    "QB": ("pass_yd", "pass_att", "pass_cmp", "pass_td", "sacks_taken"),
    "RB": ("rush_att", "rush_yd"),
    "WR": ("rec", "rec_yd"),
    "TE": ("rec", "rec_yd"),
}
EXTRA = {
    "QB": ("halves_100", "passer_rating", "longest_completion", "sacks_taken"),
    "RB": ("first_five_reach", "first_five_qualified", "longest_rush"),
    "WR": ("longest_reception",),
    "TE": ("longest_reception",),
}


def require(value, why):
    if not value:
        raise ValueError(why)


def sha(b):
    return sha256(b).hexdigest()


def canonical(v):
    return (json.dumps(v, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def date(v):
    stamp = datetime.fromisoformat(v.replace("Z", "+00:00"))
    require(stamp.tzinfo is not None, "Unqualified clock")
    return stamp


def git(repo, *a):
    return subprocess.check_output(["git", "-C", str(repo), *a])


def check_law(f):
    require(isfinite(f["point"]), "Nonfinite issued point")
    if "p" in f:
        vals = list(enumerate(f["p"]))
    elif "law" in f:
        vals = f["law"]
    else:
        return 0
    require(
        vals
        and len(dict(vals)) == len(vals)
        and all(isfinite(v) and isfinite(p) and 0 <= p <= 1 for v, p in vals)
        and isclose(fsum(p for v, p in vals), 1, abs_tol=1e-10)
        and isclose(f["point"], fsum(v * p for v, p in vals), rel_tol=1e-10, abs_tol=1e-10),
        "Invalid recorded probability or distribution mean",
    )
    return 1


def external(repo, remote, issue):
    d = json.loads(remote.read_bytes())
    require(
        d["first"] == COMMIT
        and git(repo, "merge-base", COMMIT, d["observed_main"]).decode().strip() == COMMIT,
        "Remote branch ancestry differs",
    )
    expected = {
        "git/ref/heads/main",
        "git/commits/" + COMMIT,
        "compare/" + COMMIT + "..." + d["observed_main"] + "?per_page=1",
    }
    require(
        len(d["reads"]) == 3 and {x["path"] for x in d["reads"]} == expected,
        "Incomplete GitHub readback",
    )
    for rec in d["reads"]:
        raw = (remote.parent / (rec["sha256"] + ".body")).read_bytes()
        require(
            sha(raw) == rec["sha256"]
            and len(raw) == rec["bytes"]
            and rec["status"].endswith("200 OK")
            and rec["repository"] == "NickNicky19/NFL-matchup-context-lab",
            "GitHub HTTPS response binding differs",
        )
        obj = json.loads(raw)
        if rec["path"] == "git/ref/heads/main":
            require(
                obj["ref"] == "refs/heads/main" and obj["object"]["sha"] == d["observed_main"],
                "Wrong branch on remote",
            )
        elif rec["path"].startswith("git/commits/"):
            require(
                obj["sha"] == COMMIT
                and obj["tree"]["sha"] == git(repo, "rev-parse", COMMIT + "^{tree}").decode().strip(),
                "Wrong observed Git tree",
            )
        else:
            require(
                obj["base_commit"]["sha"] == COMMIT
                and obj["merge_base_commit"]["sha"] == COMMIT
                and obj["status"] in ("ahead", "identical"),
                "Wrong remote ancestry",
            )
        require(
            date(rec["server_date_utc"]) < date(issue["first_kickoff"])
            and date(rec["observed_start_utc"])
            <= date(rec["observed_end_utc"])
            <= date(d["observation_complete_utc"]),
            "Invalid pregame HTTPS clocks",
        )
    return d["observation_complete_utc"]


def report(repo, inputs, casefile, remote, revision):
    raw = git(repo, "show", COMMIT + ":" + ISSUE)
    require(
        sha(raw) == PUBLIC_SHA
        and git(repo, "show", revision + ":" + ISSUE) == raw
        and git(repo, "log", "--full-history", "--no-renames", "--format=%H", revision, "--", ISSUE)
        .decode()
        .split()
        == [COMMIT],
        "Altered commitment",
    )
    doc = json.loads(raw)
    packed = casefile.read_bytes()
    source = gzip.decompress(packed)
    require(
        sha(packed) == GZIP_SHA and sha(source) == BODY_SHA == doc["case_ndjson_sha256"],
        "Changed sealed cases",
    )
    stamp = git(repo, "show", "-s", "--format=%cI", COMMIT).decode().strip()
    read_at = external(repo, remote, doc)
    require(
        date(doc["previous_github_readback"]["observed_at"])
        <= date(doc["issued_utc"])
        <= date(stamp)
        <= date(read_at)
        < date(doc["first_kickoff"]),
        "Issue missed first remote capture deadline",
    )
    games = {g["event"]: g for g in doc["games"]}
    teams = {t: g["event"] for g in doc["games"] for t in g["teams"]}
    require(len(teams) == 2 * len(games) and len(games) == len(doc["games"]), "Ambiguous event or team")
    lock_raw = (repo / "reports/audit4/expanded-inputs.json").read_bytes()
    require(sha(lock_raw) == doc["source_lock_sha256"], "Changed source lock")
    lock = json.loads(lock_raw)["files"]
    for fn in ("period_player_games.json", "period_team_games.json"):
        require(sha((inputs / fn).read_bytes()) == lock[fn]["sha256"], "Changed prior game ledger")
    history = json.loads((inputs / "period_player_games.json").read_bytes())
    byid = defaultdict(list)
    byrole = defaultdict(list)
    for x in history:
        require(
            1 <= x["week"] <= 12 and x["event"].split("_")[:2] == ["2026", "%02d" % x["week"]],
            "Ineligible future game",
        )
        byid[x["gsis_id"]].append(x)
        byrole[x["position"]].append(x)
    hist = {}
    expected = set()
    for pid, rr in byid.items():
        wk = max(r["week"] for r in rr)
        last = {(r["team"], r["position"]) for r in rr if r["week"] == wk}
        if wk < 9 or len(last) != 1:
            continue
        t, role = next(iter(last))
        own = sorted(
            [r for r in rr if (r["team"], r["position"]) == (t, role)],
            key=lambda r: (r["week"], r["event"]),
        )
        if t not in teams or len(own) < 3 or role not in METRICS:
            continue
        require(len({r["event"] for r in own}) == len(own), "Ambiguous earlier game")
        hist[t, pid, role] = own[-8:]
        for cat in EXTRA[role]:
            expected.add((teams[t], t, pid, role, cat, "GAME"))
        for cat in METRICS[role]:
            expected.update((teams[t], t, pid, role, cat, p) for p in PARTS)
    expected.update((g, t, None, "team", "punts", "GAME") for t, g in teams.items())
    role_totals = {}
    for role in METRICS:
        for cat in METRICS[role]:
            prior = [
                r for r in byrole[role] if all(r["periods"][q].get(cat) is not None for q in QUARTERS)
            ]
            totals = [sum(r["periods"][q][cat] for r in prior) for q in QUARTERS]
            if min(totals) >= 0 and sum(totals) > 0:
                role_totals[role, cat] = [v / sum(totals) for v in totals]
    observed = set()
    nums = Counter()
    keys = sha256()
    for line in source.splitlines():
        r = json.loads(line)
        g = r["event"]
        t = r["team"]
        pid = r["player"]
        role = r["role"]
        cat = r["target"]
        p = r["period"]
        k = (g, t, pid, role, cat, p)
        require(
            k in expected
            and k not in observed
            and (r["season"], r["week"], r["latest_feature_week"]) == (2026, 13, 12)
            and r["espn"] == games[g]["espn"]
            and {r["opponent"], t} == set(games[g]["teams"])
            and "actual" not in r,
            "Altered forecast identity",
        )
        observed.add(k)
        keys.update(canonical((2026, 13, *k)))
        preds = {a: v for a, v in r["forecasts"].items() if v is not None}
        nums["supported" if preds else "abstained"] += 1
        nums["laws"] += sum(check_law(f) for f in preds.values())
        nums["arms"] += len(preds)
        if not pid:
            require(r["prior_player_events"] is None, "Invalid team feature")
            continue
        h = hist[t, pid, role]
        require(
            [v["event"] for v in h] == r["prior_player_events"],
            "Altered player feature membership or event order",
        )
        if p == "GAME":
            continue
        valid = [v for v in h if all(v["periods"][q][cat] is not None for q in QUARTERS)]
        ref = {}
        if len(valid) >= 3:
            qs = [fsum(v["periods"][q][cat] for v in valid) / len(valid) for q in QUARTERS]
            a = (
                [qs[QUARTERS.index(p)]]
                if p in QUARTERS
                else qs[:2]
                if p == "H1"
                else qs[2:]
                if p == "H2"
                else qs
                if p == "REG"
                else None
            )
            if a is not None:
                ref["player_quarters"] = sum(a)
                shares = role_totals.get((role, cat))
                if shares:
                    v = sum(qs)
                    idx = (
                        [QUARTERS.index(p)]
                        if p in QUARTERS
                        else [0, 1]
                        if p == "H1"
                        else [2, 3]
                        if p == "H2"
                        else [0, 1, 2, 3]
                    )
                    ref["role_period_shares"] = v * sum(shares[i] for i in idx)
            else:
                vals = [
                    v["periods"][p][cat]
                    for v in valid
                    if p in v["periods"] and v["periods"][p].get(cat) is not None
                ]
                if vals:
                    ref["player_quarters"] = fsum(vals) / len(vals)
        require(
            set(ref) == set(preds)
            and all(isclose(preds[a]["point"], v, abs_tol=1e-10) for a, v in ref.items()),
            "Period, share or abstention differs",
        )
        nums["period_points"] += len(ref)
    require(
        observed == expected
        and keys.hexdigest() == doc["case_keys_sha256"]
        and nums["supported"] == doc["supported_cases"]
        and nums["abstained"] == doc["abstentions"]
        and nums["arms"] == doc["available_arm_predictions"],
        "Incomplete membership or forecast coverage",
    )
    return dict(
        schema="audit4-independent-expanded-issue/1",
        first_commit=COMMIT,
        git_utc=stamp,
        github_readback_utc=read_at,
        issuance=doc["issued_utc"],
        earliest_kickoff=doc["first_kickoff"],
        keys=len(observed),
        players=len(hist),
        prior_player_histories_verified=len(hist),
        official_games=len(games),
        prior_offensive_player_observations=len(history),
        new_arm_estimates=nums["arms"],
        independent_period_projection_comparisons=nums["period_points"],
        normalized_laws_and_means=nums["laws"],
        supported=nums["supported"],
        abstentions=nums["abstained"],
        discrepancies=0,
        case_ndjson_sha256=BODY_SHA,
        case_gzip_sha256=GZIP_SHA,
        issue_sha256=PUBLIC_SHA,
        scope="Independent original case, prior-player history, period forecast, uncertainty-law and clock verification. The issuer separately recomputes all numerical arms. No Week 13 outcome evaluated.",
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "inputs", "casefile", "remote", "out"):
        ap.add_argument("--" + name, type=Path, required=True)
    ap.add_argument("--revision", required=True)
    a = ap.parse_args()
    result = report(a.repo, a.inputs, a.casefile, a.remote, a.revision)
    a.out.write_text(json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n")
