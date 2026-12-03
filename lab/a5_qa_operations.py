"""Read-only audit of canonical producer chronology, schedule provenance, and frozen cohorts."""

import argparse
import hashlib
import json
import subprocess
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path


LAB = "NickNicky19/NFL-matchup-context-lab"
PRODUCER = "NickNicky19/nicks-expert-nfl-picks"
BASE = "634199d63bff19cbb1c42af1994e87ff4d4f6567"
FIRST_WRITER = 47210183897
URL = "https://nicknicky19.github.io/NFL-matchup-context-lab/"
LABAPI = "repos/" + LAB
WEBAPI = "repos/" + PRODUCER
PATHS = (
    "data/status.json",
    "data/weekly_play_research/index.json",
    "data/weekly_play_research/weekly_play_evaluation-001.json",
)


def canonical(value):
    return (
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        + "\n"
    ).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def oid(kind, data):
    return hashlib.sha1(
        kind.encode() + b" " + str(len(data)).encode() + b"\0" + data
    ).hexdigest()


def utc():
    return datetime.now(timezone.utc).isoformat()


def instant(value):
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("Missing timezone in source clock")
    return stamp


def require(condition, message):
    if not condition:
        raise ValueError(message)


def immutable(name):
    return (
        name.startswith("releases/2026/w13/")
        or name.startswith("releases/point-witness/2026/w13/")
        or (
            name.startswith(
                (
                    "releases/selections/2026/w13/",
                    "releases/statistical-thresholds/2026/w13/",
                )
            )
            and "/grades/" not in name
        )
        or name.startswith("evidence-public/play-distribution/2026-w13-")
        or name.startswith("docs/receipts/play-distribution-2026-w13-")
        or name
        in {
            "reports/audit4/" + p
            for p in (
                "support-w13-issue.json",
                "support-w13-git-witness.json",
                "expanded-w13-issue.json",
                "expanded-w13-github.json",
                "weekly-w13-laws.json",
            )
        }
    )


def git_tree(rows, expected):
    require(
        not rows["truncated"] and rows["sha"] == expected,
        "Missing or truncated pinned Git tree",
    )
    ordered = sorted(
        rows["tree"],
        key=lambda x: x["path"].encode() + (b"/" if x["type"] == "tree" else b""),
    )
    require(
        len({r["path"] for r in ordered}) == len(ordered), "Duplicate Git tree entry"
    )
    data = b"".join(
        r["mode"].lstrip("0").encode()
        + b" "
        + r["path"].encode()
        + b"\0"
        + bytes.fromhex(r["sha"])
        for r in ordered
    )
    require(
        oid("tree", data) == expected,
        "Pinned Git tree object disagrees with its entries",
    )
    return {r["path"]: r for r in ordered}


class Capture:
    """The owner archive retains original responses. The published receipt discloses only safe digests and counts."""

    def __init__(self, directory):
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)
        self.files = {}

    def request(self, name, route):
        started = utc()
        if route.startswith("https://"):
            with urllib.request.urlopen(
                urllib.request.Request(
                    route, headers={"User-Agent": "NFL-Context-Research-Audit/1"}
                ),
                timeout=40,
            ) as response:
                data = response.read()
        else:
            data = subprocess.check_output(["gh", "api", route], timeout=100)
        ended = utc()
        (self.directory / name).write_bytes(data)
        self.files[name] = dict(
            url=route
            if route.startswith("https://")
            else "https://api.github.com/" + route,
            sha256=sha(data),
            bytes=len(data),
            started_at=started,
            received_at=ended,
        )
        return data

    def get(self, name, resource):
        return json.loads(self.request(name, resource))


def collect(out, week):
    require(
        not (out / "capture.json").exists(),
        "Choose a new directory for a distinct observation",
    )
    c = Capture(out)
    initial = {
        "lab-head.json": LABAPI + "/git/ref/heads/main",
        "pages-head.json": LABAPI + "/git/ref/heads/gh-pages",
        "producer-head.json": WEBAPI + "/git/ref/heads/main",
        "writers.json": LABAPI
        + "/actions/workflows/research.yml/runs?branch=main&event=schedule&per_page=100",
        "verifiers.json": LABAPI
        + "/actions/workflows/verify-refresh.yml/runs?branch=main&event=workflow_run&per_page=100",
    }
    with ThreadPoolExecutor(max_workers=4) as pool:
        initial = dict(zip(initial, pool.map(lambda kv: c.get(*kv), initial.items())))
    lab = initial["lab-head.json"]["object"]["sha"]
    pages = initial["pages-head.json"]["object"]["sha"]
    head = initial["producer-head.json"]["object"]["sha"]
    sources = {
        "lab-tree.json": LABAPI + f"/git/trees/{lab}?recursive=1",
        "pages-tree.json": LABAPI + f"/git/trees/{pages}?recursive=1",
        "baseline-commit.json": LABAPI + f"/git/commits/{BASE}",
        "producer-commit.json": WEBAPI + f"/git/commits/{head}",
        "forecast-commits.json": WEBAPI
        + f"/commits?sha={head}&path=output/data/week.json&per_page=1",
        "outcome-commits.json": WEBAPI
        + f"/commits?sha={head}&path=output/data/weeks/2026_w{week:02}.json&per_page=1",
        **{f"served-{i}.json": URL + path for i, path in enumerate(PATHS)},
    }
    with ThreadPoolExecutor(max_workers=4) as pool:
        values = dict(zip(sources, pool.map(lambda kv: c.get(*kv), sources.items())))
    baseline_tree = values["baseline-commit.json"]["tree"]["sha"]
    c.get("baseline-tree.json", LABAPI + f"/git/trees/{baseline_tree}?recursive=1")
    tree = values["producer-commit.json"]["tree"]["sha"]
    for label, desc in (
        ("root", "output"),
        ("output", "data"),
        ("data", "weeks"),
        ("weeks", None),
    ):
        table = git_tree(
            c.get(f"producer-{label}.json", WEBAPI + "/git/trees/" + tree), tree
        )
        if desc:
            tree = table[desc]["sha"]
    subsequent = [
        r for r in initial["writers.json"]["workflow_runs"] if r["id"] != FIRST_WRITER
    ]
    if subsequent:
        # Retain the distinct subsequent provenance, including failed and unfinished runs.
        for r in subsequent:
            c.get(
                f"writer-jobs-{r['id']}.json",
                LABAPI + f"/actions/runs/{r['id']}/jobs?per_page=100",
            )
        for verifier in initial["verifiers.json"]["workflow_runs"]:
            if verifier["created_at"] >= min(r["created_at"] for r in subsequent):
                c.get(
                    f"verifier-artifacts-{verifier['id']}.json",
                    LABAPI + f"/actions/runs/{verifier['id']}/artifacts?per_page=100",
                )
    (out / "capture.json").write_bytes(
        canonical(
            dict(
                schema="public-operations-source-capture/1",
                week=week,
                completed_at=utc(),
                files=dict(sorted(c.files.items())),
            )
        )
    )


def frozen(root, baseline, remote_tree):
    require(not baseline["truncated"], "Recorded baseline tree incomplete")
    records = {}
    remote = {r["path"]: r["sha"] for r in remote_tree["tree"] if r["type"] == "blob"}
    require(not remote_tree["truncated"], "Remote Lab tree incomplete")
    for item in baseline["tree"]:
        path = item["path"]
        if item["type"] != "blob" or not immutable(path):
            continue
        expected = item["sha"]
        raw = (root / path).read_bytes()
        require(
            expected == remote.get(path) == oid("blob", raw),
            "Previously published frozen input altered: " + path,
        )
        records[path] = dict(git_blob=expected, bytes=len(raw), sha256=sha(raw))
    return records


def readback(root, live, probe, gradedir):
    cap = json.loads((live / "capture.json").read_bytes())
    bodies = {}
    for name, ref in cap["files"].items():
        raw = (live / name).read_bytes()
        require(
            sha(raw) == ref["sha256"] and len(raw) == ref["bytes"],
            "Recorded response digest mismatch: " + name,
        )
        require(
            instant(ref["started_at"])
            <= instant(ref["received_at"])
            <= instant(cap["completed_at"]),
            "Recorded response clock conflict",
        )
        bodies[name] = json.loads(raw)

    def data(path):
        return json.loads((root / path).read_bytes())

    github_head = bodies["lab-head.json"]["object"]["sha"]
    pages_head = bodies["pages-head.json"]["object"]["sha"]
    head = bodies["producer-head.json"]["object"]["sha"]
    require(
        bodies["producer-commit.json"]["sha"] == head,
        "Producer head differs from observed commit",
    )
    require(
        cap["files"]["lab-tree.json"]["url"].endswith(
            f"/git/trees/{github_head}?recursive=1"
        )
        and cap["files"]["pages-tree.json"]["url"].endswith(
            f"/git/trees/{pages_head}?recursive=1"
        ),
        "Wrong Lab or Pages tree revision",
    )
    producer_root = bodies["producer-commit.json"]["tree"]["sha"]
    next_tree = producer_root
    for label, desc in (
        ("root", "output"),
        ("output", "data"),
        ("data", "weeks"),
        ("weeks", None),
    ):
        tree = git_tree(bodies["producer-" + label + ".json"], next_tree)
        if label == "data":
            board_blob = tree["week.json"]["sha"]
        if desc:
            next_tree = tree[desc]["sha"]
    source = json.loads(Path(probe).read_bytes())
    season, week = 2026, cap["week"]
    require(
        source["week"] == week
        and source["origin"]["board_blob"] == board_blob
        and source["origin"]["source_board"]
        == bodies["forecast-commits.json"][0]["sha"],
        "Official source check disagrees with current producer board binding",
    )
    for name, ref in source["assets"].items():
        require(
            instant(ref["updated_at"])
            <= instant(ref["observed_at"])
            <= instant(source["completed_utc"]),
            "Official source observation precedes release: " + name,
        )
    boardrev = source["origin"]["source_board"]
    file_name = f"{season}_w{week:02}.json"
    file = tree.get(file_name)
    changes = bodies["outcome-commits.json"]
    if file:
        require(changes, "Present outcome file has no revision")
    pages = bodies["pages-tree.json"]
    require(not pages["truncated"], "Published Pages tree incomplete")
    pages = {r["path"]: r["sha"] for r in pages["tree"] if r["type"] == "blob"}
    served = {}
    for i, name in enumerate(PATHS):
        raw = (live / f"served-{i}.json").read_bytes()
        require(
            oid("blob", raw) == pages.get(name),
            "Actual Pages response differs from observed published tree: " + name,
        )
        served[name] = dict(sha256=sha(raw), git_blob=oid("blob", raw), bytes=len(raw))
    status = bodies["served-0.json"]
    require(
        (status["week"], status["source_revision"]) == (week, boardrev),
        "Served publication lags latest board revision",
    )
    require(
        bodies["baseline-commit.json"]["sha"] == BASE
        and bodies["baseline-tree.json"]["sha"]
        == bodies["baseline-commit.json"]["tree"]["sha"],
        "Wrong original Lab tree revision",
    )
    frozen_files = frozen(root, bodies["baseline-tree.json"], bodies["lab-tree.json"])
    before = instant(cap["completed_at"]) < instant(source["first_kickoff"])
    native = []
    for path in sorted(frozen_files):
        if path.startswith("releases/2026/") and path.endswith("/origin.json"):
            row = data(path)
            records = [dict(zip(row["columns"], p, strict=True)) for p in row["points"]]
            keys = [(v["event"], v["sleeper_id"], v["category"]) for v in records]
            require(
                len(set(keys)) == len(keys)
                and all(
                    instant(row["first_captured_at"]) < instant(v["kickoff"])
                    and instant(row["issued_at"]) <= instant(row["first_captured_at"])
                    for v in records
                ),
                "Original prospective point has invalid identity/clock",
            )
            native.append(
                dict(
                    revision=row["revision"],
                    count=len(records),
                    first_observed=row["first_captured_at"],
                    issued=row["issued_at"],
                    original_file_sha256=frozen_files[path]["sha256"],
                    identity_sha256=sha(canonical(sorted(keys))),
                    games=len({p[0] for p in keys}),
                )
            )
    methods = {}
    for row in bodies["served-2.json"]:
        h = methods.setdefault(
            row["model"],
            dict.fromkeys(
                (
                    "eligible",
                    "issued",
                    "support_abstentions",
                    "known_outcomes",
                    "known_with_forecast",
                    "unknown_outcomes",
                ),
                0,
            ),
        )
        require(
            row["issued"] + row["support_abstentions"] == row["eligible"]
            and row["known_outcomes"] + row["unknown_outcomes"] == row["eligible"],
            "Prediction, abstention or observation mask does not add up",
        )
        for key in h:
            h[key] += row[key]
    if before:
        require(
            source["target_week_schedule_finals"] == 0
            and all(h["known_outcomes"] == 0 for h in methods.values()),
            "Pregame cohort contains later outcomes",
        )
    fsel = data("releases/selections/2026/w13/freeze.json")
    seen = set()
    for row in fsel["memberships"]:
        name = row["policy"], row["arm"], row["selector"], row["side"]
        require(
            name not in seen
            and len(row["ordered_membership_sha256"]) == 64
            and row["selected"] <= row["eligible"],
            "Duplicate or unsound selection",
        )
        seen.add(name)
    stat = data("releases/statistical-thresholds/2026/w13/freeze.json")
    support = json.loads((gradedir / "support-grade.json").read_bytes())
    expand = json.loads((gradedir / "expanded-grade.json").read_bytes())
    frozen_support = data("reports/audit4/support-w13-issue.json")
    frozen_expand = data("reports/audit4/expanded-w13-issue.json")
    require(
        support["frozen_cases"] == frozen_support["eligible"]
        and expand["issued"] == frozen_expand["case_records"]
        and expand["supported"] == frozen_expand["supported_cases"]
        and expand["abstained"] == frozen_expand["abstentions"],
        "Registered grades changed original cohort",
    )
    if before:
        require(
            not expand["graded_statistical_keys"]
            and not support["known"]
            and not support["observed_finals"],
            "Pregame grade present",
        )
    new_path = "reports/audit5/expanded-w13-issue.json"
    issue_bytes = (root / new_path).read_bytes()
    current = json.loads(issue_bytes)
    host = data("reports/audit5/expanded-w13-first-git.json")
    hosted_entry = next(
        (item for item in bodies["lab-tree.json"]["tree"] if item["path"] == new_path),
        None,
    )
    our_readback = cap["files"]["lab-tree.json"]["received_at"]
    require(
        hosted_entry
        and hosted_entry["sha"] == oid("blob", issue_bytes) == host["github_blob"]
        and sha(issue_bytes) == host["issue_sha256"],
        "New expanded case commitment has no qualified published tree binding",
    )
    require(
        current["case_ndjson_sha256"] == host["source_case_sha256"]
        and instant(current["registration"]["observed_utc"])
        <= instant(current["issued_utc"])
        <= instant(host["github_commit_time"])
        <= instant(host["observed_utc"])
        < instant(current["first_kickoff"])
        and instant(current["issued_utc"])
        <= instant(our_readback)
        < min(instant(g["kickoff"]) for g in current["games"]),
        "New expanded case commitment misses registered pregame chronology",
    )
    block = json.loads((gradedir / "expanded-block-grade.json").read_bytes())
    require(
        (block["longest_eligible"], block["longest_issued"], block["longest_abstained"])
        == (current["total_cases"], current["supported"], current["abstained"])
        and (not before or not block["known_keys"]),
        "New block-law grade differs from original eligibility",
    )
    runs = bodies["writers.json"]
    verifiers = bodies["verifiers.json"]
    require(
        runs["total_count"] == len(runs["workflow_runs"])
        and verifiers["total_count"] == len(verifiers["workflow_runs"]),
        "Actions listing needs pagination before readback",
    )
    require(
        all(
            r["head_branch"] == "main"
            and r["event"] == "schedule"
            and r["path"] == ".github/workflows/research.yml"
            for r in runs["workflow_runs"]
        ),
        "Writer event, branch or identity mismatch",
    )
    present = [r for r in runs["workflow_runs"] if r["id"] == FIRST_WRITER]
    require(
        len(present) == 1 and present[0]["conclusion"] == "success",
        "Previously verified writer missing or changed",
    )
    run_fields = (
        "id",
        "event",
        "run_attempt",
        "head_sha",
        "conclusion",
        "status",
        "run_started_at",
        "updated_at",
        "html_url",
    )
    later = [
        {k: r[k] for k in run_fields}
        for r in runs["workflow_runs"]
        if r["id"] != FIRST_WRITER
        and instant(r["created_at"]) > instant(present[0]["created_at"])
    ]
    return dict(
        schema="midweek-independent-operations-qualification/1",
        observed_most_recent_utc=cap["completed_at"],
        preservation_baseline=BASE,
        lab_main_at_readback=github_head,
        capture_manifest_sha256=sha((live / "capture.json").read_bytes()),
        source_probe_sha256=sha(Path(probe).read_bytes()),
        producer=dict(
            repo=PRODUCER,
            observed_main=head,
            forecast_path_changing_revision=boardrev,
            board_git_blob=board_blob,
            board_sha256=source["origin"]["board_sha256"],
            outcome_path=f"output/data/weeks/{file_name}",
            outcome_git_blob=file["sha"] if file else None,
            outcome_commit_at_head=changes[0]["sha"] if file else None,
            outcome_present=bool(file),
            outcome_head_tree=producer_root,
            independent_outcome_chain=source["independent_outcome_revision"],
            eligibility="An observed final and qualified official credit are required for an eligible case to be graded.",
        ),
        qualification={
            k: source[k]
            for k in (
                "checked_utc",
                "week",
                "first_kickoff",
                "board_slate_states",
                "prior_complete_qualified_games",
                "prior_official_team_sides",
                "prior_offensive_player_games",
                "prior_credited_plays",
                "target_roster_bindings",
                "official_target_week_scheduled",
                "official_following_week_scheduled",
                "target_week_schedule_finals",
            )
        },
        official_source_hashes={
            k: v["sha256"] for k, v in sorted(source["assets"].items())
        },
        preserved_files=frozen_files,
        preserved_file_count=len(frozen_files),
        points=native,
        selection=dict(
            ordered_lists=len(seen),
            masks=fsel["masks_sha256"],
            private_packet=fsel["private_packet_sha256"],
            source=fsel["source_revision"],
            original_counts=fsel["memberships"],
        ),
        thresholds=dict(
            eligible=stat["attempted"],
            issued=stat["supported"],
            abstained=stat["attempted"] - stat["supported"],
            private_cases=stat["exact_private_case_sha256"],
            grade_state=(gradedir / "threshold-grade.log").read_text().strip(),
        ),
        original_play_period_chart_allocation=dict(
            by_model=methods,
            grade_state=(gradedir / "team-period-grade.log").read_text().strip(),
        ),
        support_aware={
            k: support[k]
            for k in (
                "frozen_cases",
                "prospective",
                "late",
                "observed_finals",
                "known",
                "private_grade_case_sha256",
            )
        },
        expanded=expand,
        expanded_block_laws=dict(
            original_commit=host["github_commit"],
            issue_sha256=host["issue_sha256"],
            case_sha256=host["source_case_sha256"],
            issued=current["issued_utc"],
            github_commit_clock=host["github_commit_time"],
            independent_tree_observation=our_readback,
            first_kickoff=current["first_kickoff"],
            games=len(current["games"]),
            grade=block,
        ),
        site=dict(
            pages_commit=pages_head,
            board_checked_utc=status["checked_at"],
            qualified_live_paths=served,
        ),
        schedule=dict(
            earliest_previously_accepted=FIRST_WRITER,
            prior_verifier=47210581945,
            workflow_url="https://github.com/"
            + LAB
            + "/actions/workflows/research.yml?query=event%3Aschedule",
            total_actual_schedule_events=runs["total_count"],
            subsequent_writers=later,
            verifier_workflow_run_events_returned=verifiers["total_count"],
            further_full_verification_needed=bool(later),
            prior_receipt="reports/audit4/first-scheduled-refresh.json",
        ),
        following_week=dict(
            operational_path="lab.weekly_issuance.prepare",
            actual_check=(gradedir / "weekly-prepare.log").read_text().strip(),
            status="No subsequent-week origin or new receipt can be established from a Week 13 producer."
            if week == 13
            else "Review newly available canonical producer origin.",
        ),
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    cli.add_argument("--live-dir", type=Path, required=True)
    cli.add_argument("--collect", action="store_true")
    cli.add_argument("--probe", type=Path, required=True)
    cli.add_argument("--grades", type=Path, required=True)
    cli.add_argument("--report", type=Path, required=True)
    args = cli.parse_args()
    if args.collect:
        collect(args.live_dir, json.loads(args.probe.read_bytes())["week"])
    result = readback(args.root, args.live_dir, args.probe, args.grades)
    args.report.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    )
    print(
        json.dumps(
            {
                k: result[k]
                for k in (
                    "observed_most_recent_utc",
                    "preserved_file_count",
                    "lab_main_at_readback",
                )
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
