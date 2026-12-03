"""Issue and verify the separate W13 receiver block-law cohort using only earlier published features."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import gzip
from hashlib import sha256, sha1
import json
from pathlib import Path
from urllib.request import Request, urlopen

from . import a5_expanded as study
from . import expanded_controls_grade as earlier_grade
from . import expanded_controls_hosted as public_history
from . import expanded_controls_issue as original
from .evaluate import instant

REPO = "NickNicky19/NFL-matchup-context-lab"
FIRST_COMMIT = "9311f315c114b4c06e537bc5a0838c2038c246ec"
PUBLIC_SHA = "fa01abca9fd7b57c7750d8ad9e28a8028753509e0088df7eca9cee3d0dbe666e"
ISSUE = Path("reports/audit5/expanded-w13-issue.json")
HOST = Path("reports/audit5/expanded-w13-first-git.json")


def get(url):
    with urlopen(
        Request(url, headers={"User-Agent": "NFL Lab independent research origin audit"}), timeout=25
    ) as response:
        return response.read()


def registration_readback(root):
    link = f"https://raw.githubusercontent.com/{REPO}/{study.REG_COMMIT}/{study.REG}"
    raw = get(link)
    if sha256(raw).hexdigest() != study.REG_SHA or raw != (root / study.REG).read_bytes():
        raise ValueError("Hosted preregistration differs")
    return dict(
        url=link,
        sha256=study.REG_SHA,
        commit=study.REG_COMMIT,
        observed_utc=datetime.now(timezone.utc).isoformat(),
    )


def source_rows(root):
    study.protocol(root)
    prior, allrows = earlier_grade.validated_issue(root)
    people, _ = public_history.earlier(root)
    history = study.EarlierEvidence(people)
    frame = [r for r in allrows if r["target"] == "longest_reception" and r["period"] == "GAME"]
    if len(frame) != 253 or len({study.key(r) for r in frame}) != 253:
        raise ValueError("Original receiving cohort changed")
    result = [study.forecast(r, history) for r in frame]
    if any("actual" in r or "outcome_state" in r for r in result):
        raise ValueError("Pregame issue contains a later outcome")
    return result, prior


def pack(rows, parent, registered, clock):
    if (
        registered["commit"] != study.REG_COMMIT
        or registered["sha256"] != study.REG_SHA
        or not instant(registered["observed_utc"])
        <= instant(clock)
        < min(instant(g["kickoff"]) for g in parent["games"])
    ):
        raise ValueError("Unwitnessed or late prospective issue")
    supported = sum(bool(r["forecasts"]) for r in rows)
    counts = Counter(k for r in rows for k, v in r["forecasts"].items() if v)
    records = sha256()
    keys = sha256()
    for r in rows:
        records.update(original.canonical(r))
        keys.update(original.canonical(study.key(r)))
    return dict(
        schema="expanded-opportunity-block-W13/1",
        season=2026,
        week=13,
        registration=registered,
        issued_utc=clock,
        cutoff_utc=clock,
        prior_full_issue_sha256=earlier_grade.ORIGIN,
        prior_cases_sha256=parent["case_ndjson_sha256"],
        source_feature_week=12,
        first_kickoff=parent["first_kickoff"],
        games=parent["games"],
        total_cases=len(rows),
        supported=supported,
        abstained=len(rows) - supported,
        arm_estimates=dict(sorted(counts.items())),
        case_ndjson_sha256=records.hexdigest(),
        keys_sha256=keys.hexdigest(),
        condition="WR/TE, verified offensive participation and a credited catch. Statistical maximum only; venue action unavailable.",
    )


def create(root, private_path):
    if (
        private_path.resolve().is_relative_to(root.resolve())
        or private_path.exists()
        or (root / ISSUE).exists()
    ):
        raise ValueError("Original may only be created once with an external private case file")
    rows, parent = source_rows(root)
    observed = registration_readback(root)
    clock = datetime.now(timezone.utc).isoformat()
    result = pack(rows, parent, observed, clock)
    with private_path.open("xb") as f:
        with gzip.GzipFile(fileobj=f, filename="", mode="wb", mtime=0) as out:
            for r in rows:
                out.write(original.canonical(r))
    with (root / ISSUE).open("xb") as f:
        f.write(original.canonical(result))
    return result


def reopen(root, private=None, *, require_host=False):
    rows, parent = source_rows(root)
    blob = (root / ISSUE).read_bytes()
    saved = json.loads(blob)
    if pack(rows, parent, saved["registration"], saved["issued_utc"]) != saved:
        raise ValueError("New forecast cohort differs from original membership or estimates")
    if private:
        with gzip.open(private, "rb") as f:
            if sha256(f.read()).hexdigest() != saved["case_ndjson_sha256"]:
                raise ValueError("Private body does not match the immutable issue")
    if require_host:
        w = json.loads((root / HOST).read_bytes())
        if (
            w["github_commit"] != FIRST_COMMIT
            or w["issue_sha256"] != PUBLIC_SHA
            or w["issue_sha256"] != sha256(blob).hexdigest()
            or w["source_case_sha256"] != saved["case_ndjson_sha256"]
            or not instant(saved["issued_utc"])
            <= instant(w["github_commit_time"])
            <= instant(w["observed_utc"])
            < instant(saved["first_kickoff"])
        ):
            raise ValueError("First hosted pregame witness differs")
        if (root / ".git").exists():
            from .selection_git import verified_history

            v = verified_history(root, ISSUE)
            if not v or v["commit"] != w["github_commit"] or v["blob"] != w["github_blob"]:
                raise ValueError("Issue Git binding changed")
    return saved, rows


def seal(root, commit):
    raw_url = f"https://raw.githubusercontent.com/{REPO}/{commit}/{ISSUE}"
    api = f"https://api.github.com/repos/{REPO}/commits/{commit}"
    meta = json.loads(get(api))
    blob = get(raw_url)
    if meta["sha"] != commit or blob != (root / ISSUE).read_bytes():
        raise ValueError("Hosted origin differs")
    origin, rows = reopen(root)
    changed = [f for f in meta["files"] if f["filename"] == ISSUE.as_posix()]
    if (
        len(changed) != 1
        or changed[0]["status"] != "added"
        or changed[0]["sha"] != sha1(f"blob {len(blob)}\0".encode() + blob).hexdigest()
    ):
        raise ValueError("Not the first hosted issue")
    observed = datetime.now(timezone.utc).isoformat()
    result = dict(
        schema="expanded-opportunity-block-first-host/1",
        github_commit=commit,
        github_tree=meta["commit"]["tree"]["sha"],
        github_blob=changed[0]["sha"],
        github_commit_time=meta["commit"]["committer"]["date"],
        observed_utc=observed,
        raw_url=raw_url,
        origin_api=api,
        issue_sha256=sha256(blob).hexdigest(),
        source_case_sha256=origin["case_ndjson_sha256"],
    )
    if (
        not instant(origin["issued_utc"])
        <= instant(result["github_commit_time"])
        <= instant(observed)
        < instant(origin["first_kickoff"])
    ):
        raise ValueError("Hosted readback arrived after a game deadline")
    with (root / HOST).open("xb") as f:
        f.write(original.canonical(result))
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    actions = p.add_mutually_exclusive_group()
    actions.add_argument("--create", action="store_true")
    actions.add_argument("--seal")
    p.add_argument("--private", type=Path)
    args = p.parse_args()
    if args.create:
        if not args.private:
            p.error("--create requires an owner-only --private file")
        result = create(study.ROOT, args.private)
    elif args.seal:
        result = seal(study.ROOT, args.seal)
    else:
        result, _ = reopen(study.ROOT, args.private, require_host=True)
    print(
        json.dumps(
            {
                k: v
                for k, v in result.items()
                if k
                in {
                    "total_cases",
                    "supported",
                    "abstained",
                    "arm_estimates",
                    "case_ndjson_sha256",
                    "issued_utc",
                    "github_commit",
                    "observed_utc",
                    "issue_sha256",
                }
            }
        )
    )
