"""Reopen the Git-bound origin, outcome and selection ledgers without updating a release."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import gzip
from datetime import datetime, timedelta, timezone
import re
import subprocess
from functools import lru_cache
import hashlib
import json
from math import fsum, isclose, isfinite, log, sqrt
import os
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from . import forward, origin_audit as origins, outcome_feed as feed, selection_freeze as freeze
from . import point_witness, selection_git, selections, sources, verify_forward_pointers as weekly
from .check_operations import get as lab_get
from .evaluate import instant
from .pages import API, REPO
from .release import validate_pack
from .selection_grades import grade_packet
from .selection_policy import digest as packet_digest

require = origins.require
sha = origins.sha
git = origins.git
parse = origins.parse
# The first two archived v2 point summaries predate case-level SHA fields.
LEGACY_POINTS = {
    'd460d292cf6cecf63704cb5f455356e79f6262a9f7967dffeef0c259ad9b24f8',
    '8ea0a32462a86be196e00ac7c35717a1d0c414b625ecc1e61719dd6bfb574915',
}
LEGACY_SELECTION = 'c02a4f79914b5075bcec6c635a2880fd44dad81feb99dd28e3e7e60e185fec8d'


def github_get(url):
    if url.startswith(sources.API_ROOT+'/') and os.environ.get('GITHUB_TOKEN'):
        # A read-only Actions token raises the rate limit for the public source repository.
        req = Request(url,headers={'Authorization':'Bearer '+os.environ['GITHUB_TOKEN'],
                                   'User-Agent':'NFL-context-lab independent audit'})
        with urlopen(req,timeout=35) as result:
            return parse(result.read())
    return lab_get(url)


# Only these versioned contracts permit a moving pointer. Every target and
# every unrelated release file still requires one immutable Git addition.
RANK_POINTER = re.compile(r"releases/sequence-rankings/([0-9]{4})/current\.json")
PERIOD_POINTER = "releases/period-prediction-grades/2026-w13/current.json"
SEQUENCE_POINTER = "releases/ranking-supplement/sequence-w13-grades/current.json"
SHA256 = re.compile(r"[0-9a-f]{64}")
PERIOD_ISSUE = "6ef26a1b8748a183bf5cf932958b868f1f57d1370da881904957a591cb65be0b"
PERIOD_PUBLIC = "ecf614f2a0a3a4523a85c818fede5426cd956768441f9646dbf023c26a4f158a"


# These three Git objects predate content-addressed Section 77 runner observations.
# They report capsule availability only. No forecast, grade or future commit is exempt.
LEGACY_RUNNER_STATUS = "releases/section77/forward-grades/runner/availability.json"
LEGACY_RUNNER_VERSIONS = {
    "f98194fe42541a20c2d1f7f558ad57a8470f1c5d": ("A", "8ef8dc7b1f44d270dd0d7481eb0ad5d41b25c239"),
    "180f3fee847f7da2aa0b1437a8c108af72e86633": ("M", "880941f17e96555a397ec08ebd5c9bec95b4cbf7"),
    "a67104ed9e2255f53c11bbab75c05901b0cd090b": ("M", "7b78e9a37e0bd2518745425d1bb8a70d8e146c28"),
}


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def rank_pointer(root, directory, year):
    records = {}
    for path in directory.glob("*/source.json"):
        key = path.parent.name
        body = path.read_bytes()
        r = parse(body)
        assets = r["assets"]
        expected = sha(canonical(["official-sequence-period-update/1", year, assets]))
        require(
            key == expected == r["revision"]
            and r["season"] == year
            and r["model"] == "official-sequence-period-update/1",
            "Invalid ranking source revision",
        )
        require(
            len(set(r["events"])) == len(r["events"])
            and bool(r["events"])
            and all(re.fullmatch(rf"{year}_[0-9]{{2}}_[A-Z0-9]+_[A-Z0-9]+", g) for g in r["events"])
            and r["last_week"] == max(int(g.split("_")[1]) for g in r["events"]),
            "Unbound ranking calendar or repeated final",
        )
        require(
            set(r["pack_sha256"]) == {"sequence_rankings", "period_rankings"},
            "Incomplete versioned ranking pack pair",
        )
        for pack, digest in r["pack_sha256"].items():
            registered = path.parent / (pack + ".json")
            require(sha(registered.read_bytes()) == digest, "Changed original ranking pack binding")
            metadata = parse(registered.read_bytes())
            editions = metadata["seasons" if pack == "period_rankings" else "editions"]
            require(
                set(editions) == {str(year)}
                and editions[str(year)]["revision"] == key
                and editions[str(year)]["as_of"] == r["as_of"]
                and all(part["season"] == year for ds in metadata["datasets"] for part in ds["partitions"]),
                "Ranking pack mixes seasons in its immutable original edition",
            )
        require(
            {p.name for p in path.parent.iterdir()}
            == {"source.json", "period_rankings.json", "sequence_rankings.json"},
            "Unregistered ranking edition member",
        )
        require(
            all(
                SHA256.fullmatch(a["sha256"]) and instant(a["updated_at"]) <= instant(r["as_of"])
                for a in assets.values()
            ),
            "Unbound ranking asset or source clock",
        )
        records[key] = (r["prior_revision"], path, r, {"revision": key, "receipt_sha256": sha(body)})
    require(
        {p.name for p in directory.iterdir()} == set(records) | {"current.json"},
        "Unregistered ranking source artifact",
    )
    return records


def grade_registry(root, name, directory):
    from . import rs_extremes_public_grade as sequence

    if name == PERIOD_POINTER:
        folder = root / "reports/ranking-supplement"
        issue_body = (folder / "period-eval-w13-issue.json").read_bytes()
        saved = (folder / "period-eval-w13-public.ndjson.gz").read_bytes()
        require(
            sha(issue_body) == PERIOD_ISSUE and sha(saved) == PERIOD_PUBLIC,
            "Wrong frozen statistical period issue",
        )
        issue = parse(issue_body)
        subjects = [parse(line) for line in gzip.decompress(saved).splitlines()]
        keys = [(r["event"], r["team"], r["player"] or "", r["target"], r["period"]) for r in subjects]
        require(
            len(keys) == len(set(keys)) == issue["targets"]
            and sha(b"".join(canonical(k) for k in keys)) == issue["case_id_sha256"],
            "Changed original period subjects",
        )
    else:
        issue, subjects = sequence.reopen(root)
    records = {}
    for path in directory.iterdir():
        if path.name == "current.json":
            continue
        key = path.stem
        require(
            path.is_file()
            and path.suffix == ".json"
            and SHA256.fullmatch(key)
            and sha(path.read_bytes()) == key,
            "Invalid content-addressed statistical grade",
        )
        r = parse(path.read_bytes())
        if name == PERIOD_POINTER:
            require(
                r["schema"] == "ordered-statistical-period-outcome-revisions/1"
                and (r["origin_sha256"], r["frozen_public_sha256"], r["original_persistence_utc"])
                == (PERIOD_ISSUE, PERIOD_PUBLIC, issue["first_local_persistence_utc"]),
                "Period grade changed its frozen forecast identity",
            )
            pointer = dict(
                schema="period-grade-pointer/1",
                revision=key,
                source_revision=r["source_revision"],
                observed_at=r["observed_at"],
                original_issue_sha256=PERIOD_ISSUE,
                **r["summary"],
            )
            parent = r["previous"]
        else:
            require(
                r["schema"] == "sequence-target-public-statistical-grades/1"
                and (
                    r["original_forecast_sha256"],
                    r["original_case_sha256"],
                    r["public_projection_sha256"],
                )
                == (sequence.offers.LAW_ISSUE, issue["case_sha256"], sequence.PUBLIC_SHA),
                "Sequence grade changed its frozen forecast identity",
            )
            pointer = dict(sha256=key, source_revision=r["source_revision"], known=r["known"])
            parent = r["previous_grade_sha256"]
        records[key] = parent, path, r, pointer
    return records, issue, subjects


def period_grade_state(row, subjects, values, finals):
    changed = row["changed_statistical_grades"]
    held = row["previous_known_retained_after_source_gap"]
    ids = [i for i, y in changed]
    require(
        len(ids) == len(set(ids))
        and all(type(i) is int and 0 <= i < len(subjects) for i in ids)
        and all(type(i) is int for i in held)
        and len(held) == len(set(held))
        and set(held) <= set(values)
        and not set(held) & set(ids),
        "Invalid changed or held statistical period case identity",
    )
    require(
        row["corrected_previously_known"] == len(set(values) & set(ids))
        and all(
            type(y) in (int, float)
            and isfinite(y)
            and subjects[i]["event"] in finals
            and values.get(i) != y
            for i, y in changed
        ),
        "Unqualified or repeated statistical grade",
    )
    values.update(changed)
    states = row["current_source_states"]
    require(
        all(type(c) is int and c >= 0 for c in states.values())
        and sum(states.values()) == len(subjects)
        and SHA256.fullmatch(row["candidate_sha256"]),
        "Unbound complete period candidate population",
    )
    if not finals:
        require(
            row["candidate_sha256"]
            == sha(canonical([[None, "awaiting qualified final"] for _ in subjects]))
            and states == {"awaiting qualified final": len(subjects)},
            "Pregame source contains an invented final",
        )
    require(
        len({subjects[i]["event"] for i in values}) == row["summary"]["distinct_graded_games"]
        and (
            row["summary"]["eligible"],
            row["summary"]["known"],
            row["summary"]["unknown"],
            row["summary"]["zero_outcomes"],
            row["summary"]["venue_graded"],
        )
        == (
            len(subjects),
            len(values),
            len(subjects) - len(values),
            sum(x == 0 for x in values.values()),
            0,
        ),
        "Period case coverage or settlement changed",
    )
    measures = defaultdict(lambda: defaultdict(list))
    for i, y in sorted(values.items()):
        subject = subjects[i]
        hit = int(y >= subject["threshold"])
        for arm, forecast in subject["forecasts"].items():
            scores = measures[subject["target"], subject["period"], arm]
            p = forecast["p"]
            scores["brier"].append((p - hit) ** 2)
            scores["natural_log_loss"].append(-log(p if hit else 1 - p))
            if forecast["point"] is not None:
                e = forecast["point"] - y
                scores["mae"].append(abs(e))
                scores["mse"].append(e * e)
                scores["signed_bias"].append(e)
    expected = []
    for (target, period, arm), metrics in sorted(measures.items()):
        averages = {k: round(fsum(v) / len(v), 9) for k, v in metrics.items()}
        if "mse" in averages:
            averages["rmse"] = round(sqrt(averages.pop("mse")), 9)
        expected.append(dict(target=target, period=period, arm=arm, n=len(metrics["brier"]), **averages))
    require(
        expected == row["summary"]["score_panels"],
        "Period scores disagree with the original predictions and retained grades",
    )


def sequence_grade_state(row, subjects, values, finals):
    rows = row["case_grades"]
    require(
        len(rows) == len(subjects) == row["eligible"] and row["venue_settlements_verified"] == 0,
        "Sequence eligibility or settlement changed",
    )
    states = Counter()
    measures = defaultdict(lambda: defaultdict(list))
    for i, (case, frozen) in enumerate(zip(rows, subjects)):
        y, qualified = case["signed_yards"], case["qualification"]
        states[case["state"]] += 1
        require(
            type(case["index"]) is int
            and case["index"] == i
            and (qualified is None or type(qualified) is bool)
            and ((qualified is True and type(y) is int) or (qualified is not True and y is None)),
            "Sequence case identity, qualification or signed yardage changed",
        )
        if frozen["event"] not in finals:
            require(
                case
                == dict(
                    index=i,
                    state="Awaiting qualified final",
                    signed_yards=None,
                    qualification=None,
                    offensive_appearance=None,
                ),
                "Original sequence case was altered before its final",
            )
        if qualified is None:
            require(i not in values, "Known sequence observation became unknown")
            continue
        require(
            case["state"] == ("Known signed credit" if qualified else "Known nonqualification")
            and frozen["event"] in finals
            and case["offensive_appearance"] is True,
            "Sequence case requires positive appearance and a qualified final",
        )
        values[i] = qualified
        for model, f in frozen["forecasts"].items():
            panel = measures[frozen["target"], frozen["role"], model]
            panel["qualification_brier"].append((f["qualification"] - qualified) ** 2)
            for threshold, p in zip((10, 20, 30), f["joint_thresholds"], strict=True):
                panel[f"joint_ge_{threshold}_brier"].append((p - int(qualified and y >= threshold)) ** 2)
            if qualified and f["conditional_point"] is not None:
                e = f["conditional_point"] - y
                panel["conditional_mae"].append(abs(e))
                panel["conditional_bias"].append(e)
                panel["conditional_squared_error"].append(e * e)
    require(
        row["known"] == len(values) and dict(states) == row["outcome_states"],
        "Sequence grade counts differ from cases",
    )
    expected = []
    for (target, role, model), metrics in sorted(measures.items()):
        scores = {}
        for k, v in metrics.items():
            avg = fsum(v) / len(v)
            scores["conditional_rmse" if k == "conditional_squared_error" else k] = dict(
                n=len(v), value=sqrt(avg) if k == "conditional_squared_error" else avg
            )
        expected.append(dict(target=target, role=role, model=model, scores=scores))
    require(
        row["score_panels"] == expected,
        "Sequence scores disagree with original forecasts and retained cases",
    )


def verify_pointer_history(root, name, versions, additions):
    folder = (root / name).parent
    match = RANK_POINTER.fullmatch(name)
    forward_match = weekly.POINTER.fullmatch(name)
    prior_source = None
    if forward_match:
        records = weekly.records(root, folder, forward_match.group(1), additions)
    elif match:
        records = rank_pointer(root, folder, int(match.group(1)))
    else:
        records, issue, subjects = grade_registry(root, name, folder)
        kickoffs = {r["event"]: instant(r["kickoff"]) for r in issue["games"]}
    consumed = set()
    sources_seen = set()
    previous = None
    previous_record = None
    values = {}
    for index, (commit, change) in enumerate(reversed(versions)):
        require(
            change == ("M" if index else "A"), "Unqualified moving pointer creation, recreation or deletion"
        )
        require(
            git(root, "ls-tree", commit, "--", name).startswith(b"100644 blob "),
            "Nonregular historical pointer",
        )
        raw = git(root, "show", commit + ":" + name)
        pointer = parse(raw)
        head = sha(raw) if forward_match else pointer.get("revision" if match or name == PERIOD_POINTER else "sha256")
        require(
            isinstance(head, str)
            and SHA256.fullmatch(head)
            and head in records
            and pointer == records[head][3]
            and head not in consumed,
            "Moving pointer does not match a fresh immutable target",
        )
        chain = []
        visiting = set()
        key = head
        while key != previous:
            require(
                key in records and key not in consumed and key not in visiting,
                "Broken, forked or rolled-back pointer chain",
            )
            visiting.add(key)
            parent, path, row, _ = records[key]
            first = additions.get(path.relative_to(root).as_posix())
            require(first == commit, "Pointer advanced without committing its new immutable revision")
            chain.append(row)
            key = parent
        for row in reversed(chain):
            if forward_match:
                prior_source = weekly.verify_progress(root, row, previous_record, prior_source, commit, additions)
            elif match:
                if previous_record:
                    from .rs_refresh import verify_progress

                    verify_progress(previous_record, row["assets"], row["events"])
                    require(
                        instant(row["as_of"]) >= instant(previous_record["as_of"]),
                        "Ranking observation clock regressed",
                    )
            else:
                src = row["source_revision"]
                require(
                    isinstance(src, str) and SHA256.fullmatch(src) and src not in sources_seen,
                    "Repeated or malformed outcome source revision",
                )
                source_name = f"releases/sequence-rankings/2026/{src}/source.json"
                require(
                    source_name in additions, "Grade has no independently retained outcome source edition"
                )
                git(root, "merge-base", "--is-ancestor", additions[source_name], commit)
                authority = parse((root / source_name).read_bytes())
                finals = row["source_final_games" if name == PERIOD_POINTER else "qualified_final_games"]
                clock = instant(row["observed_at"])
                require(
                    len(set(finals)) == len(finals)
                    and set(finals) <= set(authority["events"])
                    and set(finals) <= set(kickoffs)
                    and all(kickoffs[e] < clock for e in finals)
                    and instant(authority["as_of"]) <= clock
                    and (not previous_record or instant(previous_record["observed_at"]) <= clock),
                    "Grade source, original kickoff or final chronology differs",
                )
                if name == PERIOD_POINTER:
                    if (
                        sha(canonical(row))
                        != "45e30c7d467d6e4f832bf29dd36a0b8f68a05da0bdb37a73d3f3e59231704f7f"
                    ):
                        require(
                            row.get("source_observation_precedes_original_issue")
                            is (clock < instant(issue["first_local_persistence_utc"])),
                            "Changed original source versus issue chronology",
                        )
                    period_grade_state(row, subjects, values, set(finals))
                else:
                    require(
                        not previous_record or set(previous_record["qualified_final_games"]) <= set(finals),
                        "Source revision dropped a previously qualified sequence final",
                    )
                    sequence_grade_state(row, subjects, values, set(finals))
                sources_seen.add(src)
            previous_record = row
        consumed.update(visiting)
        previous = head
    require(consumed == set(records), "Unreferenced, forked or omitted immutable pointer target")


def pointer_path(name):
    return (name in (PERIOD_POINTER, SEQUENCE_POINTER) or RANK_POINTER.fullmatch(name) is not None
            or weekly.POINTER.fullmatch(name) is not None)


def release_file_evidence(root, changes):
    pointers = {key: first for key, first in changes.items() if pointer_path(key)}
    legacy = LEGACY_RUNNER_STATUS in changes
    result = dict(immutable_release_files=len(changes) - len(pointers) - int(legacy))
    if legacy:
        result["legacy_runner_availability"] = {
            "path": LEGACY_RUNNER_STATUS,
            "current_blob": sources.git_blob((root / LEGACY_RUNNER_STATUS).read_bytes()),
            "versions": {
                commit: blob for commit, (_, blob) in LEGACY_RUNNER_VERSIONS.items()
                if subprocess.run(["git", "-C", str(root), "merge-base", "--is-ancestor", commit, "HEAD"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
            },
        }
    if pointers:
        members = {
            key: dict(first_git_commit=first, sha256=sha((root / key).read_bytes()))
            for key, first in sorted(changes.items())
            if key not in pointers and key != LEGACY_RUNNER_STATUS
        }
        result.update(
            immutable_release_members=members,
            immutable_release_manifest_sha256=sha(canonical(members)),
            versioned_pointer_files=len(pointers),
            versioned_pointers={},
        )
        for key, first in sorted(pointers.items()):
            body = (root / key).read_bytes()
            pointer = parse(body)
            result["versioned_pointers"][key] = dict(
                first_git_commit=first,
                sha256=sha(body),
                current_revision=sha(body) if weekly.POINTER.fullmatch(key) else pointer.get("revision") or pointer["sha256"],
            )
    return result


def category_issue(root, name, commit):
    """Verify the registered Website supplement without widening the generic ledger paths."""
    from . import s89_forward as protocol

    match = re.fullmatch(r"releases/selections/2026/w(16|17|18)/category-89/issue\.json", name)
    if not match:
        return False
    path = root / name
    parent = path.parent.parent / "freeze.json"
    first = selection_git.verified_history(root, parent.relative_to(root))
    require(first and first["commit"] == commit, "Late category supplement")
    seal, body = parse(parent.read_bytes()), parse(path.read_bytes())
    require((seal["season"], seal["week"], seal["state"]) == (2026, int(match[1]), "FROZEN_PREGAME")
            and body["parent"] == packet_digest(seal)
            and body["protocol"] == protocol.PROTOCOL == sha((root / "reports/section89/forward-protocol.json").read_bytes())
            and instant(seal["persisted_at"]) <= instant(body["issued"]) < instant(seal["slate_deadline"]),
            "Changed category registration, parent or clock")
    keys = {"/".join([cat, side, arm, mode]) for cat in protocol.CATS for side in protocol.SIDES
            for arm in protocol.ARMS for mode in ("own", "fixed")}
    require(set(body) == {"issued", "lists", "order", "parent", "private_packet", "protocol", "supported", "terms"}
            and set(body["lists"]) == keys and 0 <= body["supported"] <= body["terms"] <= seal["primary_real_offers"]
            and all(weekly.SHA.fullmatch(body[k]) for k in ("order", "private_packet"))
            and all(set(row) == {"eligible", "filled", "ordered"} and weekly.SHA.fullmatch(row["ordered"])
                    and 0 <= row["eligible"] <= body["terms"] and row["filled"] == min(6, row["eligible"])
                    for row in body["lists"].values()), "Invalid category order commitments")
    return True


def first_changes(root):
    """Check append-only Git history including paths deleted before the selected checkout."""
    origins.check_full_history(root)
    lines = (
        git(
            root,
            "log",
            "--first-parent",
            "--no-renames",
            "--format=%H",
            "--name-status",
            "HEAD",
            "--",
            "releases",
        )
        .decode()
        .splitlines()
    )
    result = {}
    pointers = defaultdict(list)
    for line in filter(None, lines):
        if "\t" not in line:
            commit = sources.immutable_revision(line)
            continue
        change, name = line.split("\t", 1)
        if name == LEGACY_RUNNER_STATUS:
            recorded = LEGACY_RUNNER_VERSIONS.get(commit)
            require(recorded and change == recorded[0] and
                    git(root, "rev-parse", commit + ":" + name).decode().strip() == recorded[1],
                    "Unrecognized historical Section 77 runner availability record")
        elif pointer_path(name):
            require(change in ("A", "M"), "Release pointer was deleted, moved or replaced: " + name)
            pointers[name].append((commit, change))
        else:
            require(change == "A" and name not in result, "Release history was amended or deleted: " + name)
        runner = "releases/section77/forward-grades/runner/observations/"
        if name.startswith(runner):
            body = (root / name).read_bytes()
            require(name == runner + sha(body) + ".json",
                    "Runner availability receipt path does not match its bytes")
        if name.startswith("releases/outcomes/"):
            require(
                re.fullmatch(r"releases/outcomes/\d{4}/w\d{2}/[0-9a-f]{64}\.json", name),
                "Unexpected outcome receipt path",
            )
        if name.startswith("releases/point-witness/"):
            require(
                re.fullmatch(r"releases/point-witness/[0-9]{4}/w[0-9]{2}/[0-9a-f]{40}\.json", name),
                "Unexpected point availability witness path",
            )
        if name.startswith("releases/grades/"):
            require(
                re.fullmatch(r"releases/grades/\d{4}/w\d{2}/[0-9a-f]{40}/[0-9a-f]{64}\.json", name),
                "Unexpected point grade path",
            )
        if name.startswith("releases/selections/"):
            require(
                re.fullmatch(
                    r"releases/selections/\d{4}/w\d{2}/(?:freeze|first_git|grades/[0-9a-f]{64})\.json", name
                ) or category_issue(root, name, commit),
                "Unexpected selection ledger path",
            )
        result[name] = commit
    present = {p.relative_to(root).as_posix() for p in (root / "releases").rglob("*") if p.is_file()}
    require(present == set(result), "Working release ledger differs from Git history")
    members = git(root, "ls-tree", "-r", "HEAD", "--", "releases").decode().splitlines()
    for entry in members:
        attrs, name = entry.split("\t", 1)
        mode, kind, blob = attrs.split()
        require(
            mode == "100644" and kind == "blob" and sources.git_blob((root / name).read_bytes()) == blob,
            "Release bytes differ from their Git blob: " + name,
        )
    for name in result:
        if weekly.MEMBER.match(name):
            require(weekly.MEMBER.match(name).group(0) + "current.json" in pointers,
                    "Weekly grade lacks its pointer")
        family = re.match(
            r"(releases/sequence-rankings/[0-9]{4}|releases/period-prediction-grades/2026-w13|releases/ranking-supplement/sequence-w13-grades)/",
            name,
        )
        require(
            not family or family.group(1) + "/current.json" in pointers,
            "Recognized versioned release lacks its pointer",
        )
    for name, versions in pointers.items():
        verify_pointer_history(root, name, versions, result)
    return result


class Authorities:
    """Cache immutable GitHub observations separately from producer files for offline replay."""
    def __init__(self, cache, fetch):
        self.cache = Path(cache)
        self.fetch = fetch

    @lru_cache(maxsize=None)
    def metadata(self, url):
        require(url.startswith((sources.API_ROOT+'/', API+'/')), 'Unexpected audit authority')
        key = hashlib.sha256(url.encode()).hexdigest()
        path = self.cache/'independent-git'/f'{key}.json'
        if not path.exists() and self.fetch:
            sources.immutable_write(path, feed.encode({'url':url, 'result':github_get(url)}))
        item = parse(path.read_bytes())
        require(item['url'] == url, 'Unexpected cached evidence URL')
        return item['result']

    @lru_cache(maxsize=None)
    def commit(self, revision):
        sources.immutable_revision(revision)
        result = self.metadata(sources.API_ROOT+'/git/commits/'+revision)
        require(result['sha'] == revision, 'Unbound upstream commit')
        sources.immutable_revision(result['tree']['sha'])
        instant(result['committer']['date'])
        return result

    @lru_cache(maxsize=None)
    def tree(self, treeid):
        result = self.metadata(sources.API_ROOT+'/git/trees/'+sources.immutable_revision(treeid))
        require(result['sha'] == treeid and result.get('truncated') is False, 'Incomplete upstream directory')
        entries = {v['path']:v for v in result['tree']}
        require(len(entries) == len(result['tree']) and all('/' not in name and name not in ('','.','..')
                for name in entries), 'Invalid upstream tree entry')
        require(origins.tree_object(entries.items()) == treeid, 'Outcome directory fails Git tree hash')
        return entries

    def file_at(self, revision, path):
        tree = self.commit(revision)['tree']['sha']
        parts = Path(path).parts
        for name in parts[:-1]:
            item = self.tree(tree).get(name)
            require(item and item['type'] == 'tree' and item['mode'] == '040000', 'Missing outcome directory')
            tree = item['sha']
        entry = self.tree(tree).get(parts[-1])
        require(entry is None or (entry['type'] == 'blob' and entry['mode'] in ('100644','100755')),
                'Weekly outcome path is not a regular file')
        return entry

    def raw(self, record):
        if record['state'] == 'FILE_ABSENT':
            return None
        path = self.cache/'outcome-bytes'/sources.immutable_revision(record['git_blob'])
        if not path.is_file() and self.fetch:
            raw = sources.read_url(f"{sources.RAW_ROOT}/{record['file_revision']}/{record['path']}")
            feed.parse_week(record, raw)
            sources.immutable_write(path, raw)
        return path.read_bytes()


def verified_week(record, authority, first_git_at):
    require(record['schema'] == 'lab-week-outcome-v1' and record['source_repository'] == sources.REPO
            and record['path'] == feed.weekly_path(record['season'], record['week']), 'Invalid outcome contract')
    observed = instant(record['first_observed_at'])
    head = authority.commit(record['observed_head'])
    require(record['root_tree'] == head['tree']['sha'] and instant(head['committer']['date']) <= observed
            and observed < instant(first_git_at) + timedelta(seconds=1), 'Outcome head or first observation clock mismatch')
    entry = authority.file_at(record['observed_head'], record['path'])
    if entry is None:
        require(record['state'] == 'FILE_ABSENT' and all(record[k] is None for k in
                ('git_blob','bytes','sha256','file_revision','source_committed_at')), 'Invalid absent-file evidence')
    else:
        require(record['state'] == 'FILE_PRESENT' and (record['git_blob'],record['bytes']) == (entry['sha'],entry['size']),
                'Outcome file differs from observed upstream tree')
        query = urlencode(dict(sha=record['observed_head'], path=record['path'], per_page=1))
        last, = authority.metadata(sources.API_ROOT+'/commits?'+query)
        source = authority.commit(record['file_revision'])
        require(last['sha'] == record['file_revision'] and
                instant(source['committer']['date']) == instant(last['commit']['committer']['date']) ==
                instant(record['source_committed_at']) <= observed, 'Independent outcome file revision or clock mismatch')
        file = authority.file_at(record['file_revision'], record['path'])
        require(file is not None and (file['sha'],file['size']) == (entry['sha'],entry['size']),
                'File revision does not contain the observed weekly blob')
    return feed.parse_week(record, authority.raw(record))


def week_book(root, status, authority, changes, periods):
    weeks, tails = {}, {}
    checked_head = sources.immutable_revision(status['outcome_checked_head'])
    require(checked_head == status['upstream_head'], 'Outcome directory checked at a different upstream head')
    for folder in sorted((root/'releases/outcomes').glob('*/*')):
        chain = feed.history(folder)
        require(bool(chain), 'Empty outcome history')
        period = chain[0]['season'],chain[0]['week']
        require(period not in weeks, 'Multiple ledgers for one event week')
        batches = []
        for row in chain:
            rel = 'releases/'+feed.receipt_path(row).as_posix()
            committed = git(root, 'show', '-s', '--format=%cI', changes[rel]).decode().strip()
            batches.append(verified_week(row, authority, committed))
        latest = chain[-1]
        entry = authority.file_at(checked_head, latest['path'])
        require((entry['sha'] if entry else None) == latest['git_blob'], 'Stale outcome ledger at release head')
        tails[f'{period[0]}-w{period[1]:02}'] = sha(feed.encode(latest))
        weeks[period] = batches
    require(tails == status['outcome_receipts'] and set(weeks) == periods, 'Outcome heads or origin-week coverage mismatch')
    return feed.OutcomeBook(weeks)


def pack_rows(root, filename):
    path = root/'site/data'/filename
    pack = validate_pack(path)
    return {d['id']:[r for p in d['partitions'] for r in parse((path.parent/p['path']).read_bytes())] for d in pack['datasets']}


def replay_scope(origin, first_commit, grade_commit):
    if first_commit != grade_commit:
        return origin
    rows = [r[:-1] + [origins.HELD if r[-1] == origins.OBSERVED else r[-1]] for r in origin['points']]
    return {**origin, 'points':rows}


def check_point_metrics(cases, summaries):
    errors, eligible = defaultdict(list), Counter()
    require(len({(r[0],r[1],r[2]) for r in cases})==len(cases), 'Duplicate forecast in private grade cases')
    for _,_,cat,point,_,scope,observation in cases:
        if scope != origins.OBSERVED:
            require(observation is None, 'Ineligible point has an outcome')
            continue
        eligible[cat] += 1
        if observation['state'] == 'KNOWN':
            require(observation['appearance']=='PLAYED' and observation['final'], 'Known outcome lacks final appearance')
            errors[cat].append(point-observation['actual'])
    require({r['category'] for r in summaries} == {r[2] for r in cases}, 'Incomplete point metric categories')
    for row in summaries:
        cat = row['category']
        values = errors[cat]
        n = len(values)
        require((row['eligible'],row['known'],row['unknown'])==(eligible[cat],n,eligible[cat]-n),
                'Independent point denominators disagree')
        expected = (fsum(abs(v) for v in values)/n, sqrt(fsum(v*v for v in values)/n), fsum(values)/n) if n else (None,)*3
        for name,value in zip(('mae','rmse','signed_bias'),expected):
            require((row[name] is None if value is None else isclose(row[name],value,abs_tol=1e-12,rel_tol=1e-12)),
                    'Independent point metric mismatch: '+name)


def check_selection_scores(packet, cases, summaries):
    terms = {r['id']:r for r in packet['cases']}
    top = {(r['arm'],r['side']):r['members'] for r in packet['lists'] if r['selector']=='top12'}
    for row, summary in zip(packet['lists'],summaries,strict=True):
        if row['selector']=='first6':
            require(row['members']==top[row['arm'],row['side']][:6], 'First six are not the ordered frozen prefix')
        wins = losses = push = dnp = unknown = 0
        for member in row['members']:
            observation = cases[member['id']]
            if observation['state']=='KNOWN':
                delta = observation['actual']-terms[member['id']]['line']
                if delta==0:
                    push += 1
                elif (delta>0) == (row['side']=='over'):
                    wins += 1
                else:
                    losses += 1
            elif observation['state']=='DNP':
                dnp += 1
            else:
                unknown += 1
        require([summary['stat_'+k] for k in ('wins','losses','push','dnp','unresolved')] ==
                [wins,losses,push,dnp,unknown], 'Independent selection counts disagree')
        capacity = row['capacity']
        ticket = None
        if capacity is not None:
            if len(row['members']) < capacity:
                ticket = 'UNFILLED'
            elif losses:
                ticket = 'HAS_LOSS'
            elif wins == capacity:
                ticket = 'ALL_HIT'
            elif dnp+unknown:
                ticket = 'UNRESOLVED'
            else:
                ticket = 'PUSH_OR_VOID_CONTRACT_REQUIRED'
        require(summary['stat_ticket'] == ticket and summary['venue_unknown'] == len(row['members']),
                'Independent ticket or unqualified venue count disagrees')


def hosted_witness(root, public, commit, authority):
    if public['kind'] == 'GitHub push event observed on main':
        run = authority.metadata(API+'/actions/runs/'+str(int(public['run_id'])))
        require((run['head_sha'],run['head_branch'],run['event'],run['repository']['full_name'],run['html_url']) ==
                (commit,'main','push',REPO,public['evidence_url']) and
                instant(run['created_at']) == instant(public['available_at']), 'Public GitHub push witness disagrees')
    elif public['kind'] == 'First Lab readback of commit reachable from GitHub main':
        observed = sources.immutable_revision(public['observed_main'])
        require(public['evidence_url'] == f"{freeze.LAB}/commit/{commit}", 'Invalid main readback URL')
        git(root,'merge-base','--is-ancestor',commit,observed)
        git(root,'merge-base','--is-ancestor',observed,'HEAD')
        if commit != observed:
            remote = authority.metadata(f'{API}/compare/{commit}...{observed}?per_page=1')
            require(remote['status']=='ahead' and remote['merge_base_commit']['sha']==commit,
                    'Observed public main has different Git ancestry')
    else:
        raise ValueError('Unknown public persistence witness')


def availability(root, view, receipt, at_commit, row, changes, witness):
    """Reapply the gate version and public availability that existed when the grade first entered Git."""
    scoped = replay_scope(view,receipt['first_lab_persistence']['commit'],at_commit)
    if 'github_persistence_at' not in row:
        require(not git(root,'ls-tree',at_commit,'--','lab/point_witness.py'),
                'Run using GitHub availability gates omitted public evidence fields')
        return scoped,receipt
    usable = None
    path = 'releases/'+point_witness.path_for(receipt).as_posix()
    if witness and git(root,'ls-tree',at_commit,'--',path):
        git(root,'merge-base','--is-ancestor',changes[path],at_commit)
        usable = witness
    scoped, bounded = point_witness.apply(scoped,receipt,usable)
    require((row['github_persistence_at'],row['github_evidence_url']) ==
            (bounded['github_persistence_at'],bounded['github_evidence_url']), 'Public point availability differs from Git witness')
    return scoped,bounded


def verify_point_grades(root, cache, book, by_revision, changes, monitoring, witnesses):
    latest = {}
    details = []
    for p in sorted((root/'releases/grades').glob('*/*/*/*.json')):
        raw = p.read_bytes()
        j = parse(raw)
        require(p.stem == sha(raw) and raw == feed.encode(j) and j['schema'] == 'lab-statistical-point-grade-v2',
                'Invalid point-grade address')
        revision = j['forecast_revision']
        origin, receipt = by_revision[revision]
        period = origin['season'],origin['week']
        require(p.parent.parts[-3:] == (str(period[0]),f'w{period[1]:02}',revision), 'Grade path conflicts with origin')
        batches = book.weeks[period]
        ids = [sha(feed.encode(b.receipt)) for b in batches]
        n = len(j['outcome_receipts'])
        require(n and n <= len(ids) and ids[:n] == j['outcome_receipts'], 'Point-grade source chain is not a complete prefix')
        first = changes[p.relative_to(root).as_posix()]
        for batch in batches[:n]:
            first_outcome = changes['releases/'+feed.receipt_path(batch.receipt).as_posix()]
            git(root,'merge-base','--is-ancestor',first_outcome,first)
        original_monitor = parse(origins.git(root,'show',first+':site/data/monitoring/origin_verification.json'))
        row, = (r for r in original_monitor if r['revision']==revision)
        scoped, _ = availability(root,origin,receipt,first,row,changes,witnesses.get(revision))
        past = feed.OutcomeBook({period:batches[:n]})
        rows = forward.grade_verified([scoped], past)
        _, expected = feed.grade_snapshot(scoped, past, rows, private_cache=cache)
        expected = parse(expected)
        cases = parse((cache/'point-grades'/(expected['private_cases_sha256']+'.json')).read_bytes())['rows']
        check_point_metrics(cases,j['rows'])
        if p.stem in LEGACY_POINTS:
            expected.pop('case_count')
            expected.pop('private_cases_sha256')
        require(raw == feed.encode(expected), 'Per-case replay or aggregate point grade mismatch')
        if n == len(ids):
            latest.setdefault(revision, []).append(rows)
        details.append({'receipt':p.stem, 'first_commit':first, 'forecast_revision':revision,
                        'outcome_receipts':j['outcome_receipts'], 'cases':len(scoped['points']),
                        'case_sha256':j.get('private_cases_sha256'), 'known':sum(r['known'] for r in rows)})
    require(set(latest) == set(by_revision), 'Missing current point-grade snapshot')
    published = monitoring['forward_grading']
    require({r['source_revision'] for r in published} == set(by_revision), 'Missing public point-grade cohort')
    for rev, options in latest.items():
        selected = [r for r in published if r['source_revision'] == rev]
        require(selected in options, 'Public point-grade rows lack a matching verified receipt')
        view, receipt = by_revision[rev]
        public_origin = next(r for r in monitoring['origin_verification'] if r['revision'] == rev)
        anchor = receipt['first_lab_persistence']
        # The release that first introduced the origin can show a pending Git fence.
        pending = public_origin['first_git_commit'] is None
        if pending:
            require(anchor['commit'] == git(root, 'log', '-1', '--format=%H','--','site/data/monitoring/origin_verification.json').decode().strip(),
                    'Public origin still claims an initial Git hold after a later origin update')
        else:
            require(public_origin['first_git_commit'] == anchor['commit'] and
                    instant(public_origin['first_git_clock']) == instant(anchor['git_committed_at']), 'Public Git fence mismatch')
        # A docs-only commit may follow the run without recomputing monitoring data.
        last_monitor = git(root,'log','-1','--format=%H','--','site/data/monitoring/origin_verification.json').decode().strip()
        # A first Git hold can share an unchanged origin-verification file with later, independently updated outcome grades.
        use, _ = availability(root,view,receipt,last_monitor,public_origin,changes,witnesses.get(rev))
        for k in ('season','week','revision','issued_at','first_captured_at','forecast_cutoff','board_blob','board_sha256',
                  'canonical_origin_sha256','point_count','event_count'):
            require(public_origin[k] == receipt[k], 'Public origin differs in '+k)
        require(public_origin['grading_scopes'] == dict(Counter(r[-1] for r in use['points'])) and
                selected == forward.grade_verified([use],book), 'Public current point grading does not match first Git status')
    return details


def forensic_grades(root,cache,book,by_revision):
    """Retain historical Git-only intermediate calculations outside the admitted grade ledger."""
    out = []
    for path in sorted((root/'reports/forensics/point-grades-git-only').glob('*.json')):
        raw = path.read_bytes()
        receipt = parse(raw)
        require(raw == feed.encode(receipt) and path.stem == sha(raw),'Invalid forensic grade address')
        origin, _ = by_revision[receipt['forecast_revision']]
        period = origin['season'],origin['week']
        batch = book.weeks[period]
        ids = receipt['outcome_receipts']
        require(ids and ids == [sha(feed.encode(b.receipt)) for b in batch[:len(ids)]],
                'Forensic calculation lacks its original weekly evidence')
        subset = feed.OutcomeBook({period:batch[:len(ids)]})
        rows = forward.grade_verified([origin],subset)
        _, expected = feed.grade_snapshot(origin,subset,rows,private_cache=cache)
        require(raw == expected,'Forensic Git-only grade cannot be reproduced')
        proof = selection_git.verified_history(root,path.relative_to(root))
        require(proof,'Forensic receipt lacks Git persistence')
        out.append({'sha256':path.stem,'first_git':proof['commit'],'origin_revision':origin['revision'],
                    'case_count':receipt['case_count'],'known':sum(r['known'] for r in rows),
                    'scope':'EARLIER_GIT_ONLY_INTERMEDIATE_EXCLUDED_FROM_EVALUATION'})
    return out


def verify_witness(root, folder, seal, authority, reg, local):
    path = folder/'first_git.json'
    if not path.exists():
        return None
    proof = parse(path.read_bytes())
    public = proof['public_persistence']
    first = proof['freeze_git']
    hosted_witness(root,public,first['commit'],authority)
    require(instant(public['available_at']) <= instant(proof['witnessed_at']), 'Selection witness clock mismatch')
    # witness reopens the registration, original board and freeze in local full Git history.
    return selection_git.witness(root,folder,local,seal,reg)


def selection_seals(root, changes):
    """Group already validated ledger paths by their exact owning slate."""
    seals = set((root / "releases/selections").glob("*/w*/freeze.json"))
    owners = set()
    for name, commit in changes.items():
        if not name.startswith("releases/selections/"):
            continue
        path = root / name
        if path.parent.name == "category-89":
            require(category_issue(root, name, commit), "Unexpected category supplement")
            owners.add(path.parents[1])
        elif re.fullmatch(r"releases/selections/\d{4}/w\d{2}/grades/[0-9a-f]{64}\.json", name):
            owners.add(path.parents[1])
        else:
            require(path.name in ("first_git.json", "freeze.json"), "Unexpected selection witness")
            owners.add(path.parent)
    require({s.parent for s in seals} == owners and
            all(p.relative_to(root).as_posix() in changes for p in seals),
            "Orphan selection grades or Git witnesses")
    return seals


def verify_selections(root, cache, book, by_revision, authority, changes, status):
    private = freeze.guarded_private(root,cache/'independent-selections')
    reg = selection_git.check_ledger(root)
    coverage, public_rows, members, details = [], [], [], []
    index = root/'site/data/selections/index.json'
    require(sha(index.read_bytes()) == status['selection_manifest_sha256'], 'Selection manifest differs from run status')
    packs = pack_rows(root,'selections/index.json')
    seals = selection_seals(root, changes)
    for path in sorted(seals):
        seal = parse(path.read_bytes())
        folder = path.parent
        period = seal['season'],seal['week']
        origin, receipt = by_revision[seal['source_revision']]
        require(folder.parts[-2:] == (str(period[0]), f'w{period[1]:02}') and period == (origin['season'],origin['week']),
                'Selection and original point slate differ')
        require((seal['board_blob'],seal['board_sha256'],seal['source_issued_at'],seal['source_cutoff'],
                 seal['first_lab_board_observation'],seal['model'],seal['source_committed_at']) ==
                (receipt['board_blob'],receipt['board_sha256'],origin['issued_at'],receipt['forecast_cutoff'],
                 origin['first_captured_at'],origin['model'],receipt['source_committed_at']), 'Freeze differs from original board and clocks')
        original = parse((cache/seal['source_revision']/sources.BOARD_PATH).read_bytes())
        require(instant(seal['slate_deadline']) == min(instant(g['kickoff']) for g in original['games']) and
                instant(seal['first_lab_board_observation']) <= instant(seal['created_at']) <= instant(seal['persisted_at']) and
                seal['registration_sha256'] == freeze.REG_SHA and seal['registration_commit'] == freeze.REGISTERED_COMMIT,
                'Selection registration, decision or slate deadline mismatch')
        summary = selections.coverage(seal)
        coverage.append(summary)
        packet = freeze.realize(root,cache,private,seal)
        if packet is None:
            require(seal['state'] == 'MISSED_SLATE_DEADLINE' and not seal['memberships'] and not list((folder/'grades').glob('*'))
                    and (instant(seal['created_at']) >= instant(seal['slate_deadline']) or
                         any(g['state'] != 'pre' or g.get('completed') for g in original['games'])), 'Invalid missed-slate evidence')
            details.append({'season':period[0],'week':period[1],'freeze_sha256':sha(path.read_bytes()),'state':seal['state']})
            continue
        masks = [{'id':c['id'],'gates':c['top_gates'],'arms':c['arms']} for c in packet['cases']]
        require(packet_digest(masks) == seal['masks_sha256'] and
                sum(bool(c['book']) for c in packet['cases']) == seal['exact_real_offers'] and
                len(original['games']) == seal['event_count'], 'Selection mask or coverage mismatch')
        gate = verify_witness(root, folder, seal, authority, reg, private)
        receipts = []
        historical = sorted((folder/'grades').glob('*.json'),key=lambda p:instant(parse(p.read_bytes())['evaluated_at']))
        for grade_path in historical:
            j = parse(grade_path.read_bytes())
            require(grade_path.stem == j['grade_revision'] == packet_digest({k:v for k,v in j.items()
                    if k not in ('grade_revision','evaluated_at')}), 'Invalid selection-grade revision')
            now = j['evaluated_at']
            first_grade = changes[grade_path.relative_to(root).as_posix()]
            require(instant(seal['persisted_at']) <= instant(now) <
                    instant(git(root,'show','-s','--format=%cI',first_grade).decode().strip())+timedelta(seconds=1),
                    'Selection evaluated outside its possible Git observation window')
            active = j.get('persistence_gate')
            if active and active['state'] in ('VERIFIED_PRE_SLATE','LATE_GIT_EVIDENCE'):
                require(active == gate, 'Selection grade uses a different Git eligibility witness')
            elif active:
                require(active['state'] in ('PENDING_FIRST_GIT','PENDING_GITHUB_AVAILABILITY'), 'Unknown selection grade gate')
            available = [b for b in book.weeks[period] if instant(b.receipt['first_observed_at']) <= instant(now)]
            past = feed.OutcomeBook({period:available}) if active and active['state'] == 'VERIFIED_PRE_SLATE' else None
            rows, cases, inputs, ranked = grade_packet(packet,seal,past,now)
            check_selection_scores(packet,cases,j['rows'])
            if grade_path.stem == LEGACY_SELECTION:
                require(j['schema'] == 'selection-grade-v1' and active is None, 'Invalid first historical selection receipt')
                rows = [{k:v for k,v in row.items() if k not in ('game_interrupted','identity_conflicts')} for row in rows]
            else:
                require(j['schema'] == 'selection-grade-v2' and active and j['ranked_dispositions'] == ranked,
                        'Ranked v2 grade evidence mismatch')
            require((j['rows'],j['outcome_sources'],j['private_packet_sha256'],j['case_outcome_sha256']) ==
                    (rows,inputs,packet_digest(packet),packet_digest(cases)), 'Historical selection grades fail exact replay')
            receipts.append({'revision':j['grade_revision'],'evaluated_at':now,'case_outcome_sha256':j['case_outcome_sha256'],
                             'case_count':len(cases),'outcome_sources':inputs})
        require(historical and bool(active), 'Frozen slate lacks a current gated grade')
        summary.update(first_git_state=active['state'],first_git_at=active.get('first_git_at'),first_git_commit=active.get('first_git_commit'),
                       public_persistence_at=active.get('public_persistence_at'),persistence_evidence_url=active.get('persistence_evidence_url'))
        public_rows.extend({**r,'first_git_state':active['state'],'grade_revision':j['grade_revision'],
                            'grade_observed_at':j['evaluated_at']} for r in rows)
        members.extend(selections.public_members(packet,seal,j,private))
        details.append({'season':period[0],'week':period[1],'freeze_sha256':sha(path.read_bytes()),'first_git':gate,
                        'private_packet_sha256':packet_digest(packet),'masks_sha256':seal['masks_sha256'],
                        'ordered_lists':len(seal['memberships']),'grade_receipts':receipts})
    require(packs == {'selection_coverage':coverage, 'selection_grades':public_rows, 'frozen_selection_members':members},
            'Public coverage, ordered membership or grade differs from reconstructed private evidence')
    return details


def audit(root, cache, *, fetch=False):
    root,cache = Path(root).resolve(),Path(cache).resolve()
    require(not cache.is_relative_to(root) and not root.is_relative_to(cache), 'Private evidence cache must be separate')
    authority = Authorities(cache,fetch)
    status = parse((root/'site/data/status.json').read_bytes())
    git(root,'diff','--quiet','HEAD','--','site/data','releases',freeze.REG_PATH)
    require(not git(root,'ls-files','--others','--exclude-standard','--','site/data','releases'),
            'Offline audit requires clean published data at one Git commit')
    changes = first_changes(root)
    by_revision = {}
    for folder in origins.persisted_archives(root):
        view, receipt = origins.validate_archive(folder,root=root,cache_root=cache,checked_at=datetime.now(timezone.utc).isoformat(),fetch=fetch)
        revision = view['revision']
        official = authority.commit(revision)
        require(official['tree']['sha'] == receipt['source_tree'] and
                instant(official['committer']['date']) == instant(receipt['source_committed_at']), 'Point source Git authority disagrees')
        by_revision[revision] = view,receipt
    require(status['point_origin_receipts'] == {r:v[1]['canonical_origin_sha256'] for r,v in by_revision.items()},
            'Run status omits or conflicts with an immutable origin')
    periods = {(v[0]['season'],v[0]['week']) for v in by_revision.values()}
    book = week_book(root,status,authority,changes,periods)
    monitoring = pack_rows(root,'monitoring/index.json')
    observed = [b.receipt for group in sorted(book.weeks) for b in book.weeks[group]]
    require([{k:v for k,v in row.items() if k != 'source_url'} for row in monitoring['outcome_revisions']] == observed,
            'Published outcome history differs from receipt ledger')
    require(len(monitoring['origin_verification']) == len(by_revision), 'Unexpected public origin coverage')
    witnesses = {}
    results = []
    last_monitor = git(root,'log','-1','--format=%H','--','site/data/monitoring/origin_verification.json').decode().strip()
    for revision,(view,receipt) in by_revision.items():
        rel = Path('releases')/point_witness.path_for(receipt)
        if (root/rel).is_file():
            witness = parse((root/rel).read_bytes())
            point_witness.verify_proof(witness,receipt,root)
            hosted_witness(root,witness,receipt['first_lab_persistence']['commit'],authority)
            first = changes[rel.as_posix()]
            require(instant(witness['available_at']) <
                    instant(git(root,'show','-s','--format=%cI',first).decode().strip())+timedelta(seconds=1),
                    'Point witness entered Git before its claimed observation')
            witnesses[revision] = witness
        public, = (r for r in monitoring['origin_verification'] if r['revision']==revision)
        _, bounded = availability(root,view,receipt,last_monitor,public,changes,witnesses.get(revision))
        results.append(bounded)
    witness_files = sorted(p.stem for p in (root/'releases/point-witness').rglob('*.json'))
    require(witness_files == sorted(witnesses), 'Unexpected or missing point availability proof')
    grades = verify_point_grades(root,cache,book,by_revision,changes,monitoring,witnesses)
    selection = verify_selections(root,cache,book,by_revision,authority,changes,status)
    require({(s['season'],s['week']) for s in selection} == periods, 'Missing historical selection freeze or missed-slate declaration')
    forensic = forensic_grades(root,cache,book,by_revision)
    statistical = {}
    shadow = root/'releases/statistical-thresholds/2026/w13'
    if shadow.exists():
        if (shadow/'first_git.json').is_file():
            from .statistical_grades import witnessed_origin
            seal = witnessed_origin(root, authority=authority.metadata)
            proof = parse((shadow/'first_git.json').read_bytes())
            statistical = {'statistical_threshold_origin':{
                'state':'Witnessed pregame', 'issued_at':seal['issued_at'],
                'github_available_at':proof['run']['created_at'],'github_run':proof['run']['id'],
                'first_kickoff':seal['first_kickoff'], 'case_sha256':seal['exact_private_case_sha256'],
                'attempted':seal['attempted'],'supported':seal['supported']}}
        else:
            statistical = {'statistical_threshold_origin':{'state':'Pending GitHub witness'}}
    return {**statistical, **({'nonadmitted_forensic_grades':forensic} if forensic else {}),
            'schema':'lab-independent-release-audit-v1','commit':git(root,'rev-parse','HEAD').decode().strip(),
            'outcome_checked_head':status['outcome_checked_head'],'outcome_receipts':observed,'point_grades':grades,
            'origins':results,'selection_freezes':selection,
            'selection_manifest_sha256':status['selection_manifest_sha256'],**release_file_evidence(root,changes)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--cache',type=Path,required=True)
    parser.add_argument('--fetch',action='store_true')
    parser.add_argument('--receipt',type=Path)
    options = parser.parse_args()
    result = audit(options.root,options.cache,fetch=options.fetch)
    data = json.dumps(result,sort_keys=True,indent=2).encode()+b'\n'
    if options.receipt:
        sources.immutable_write(options.receipt,data)
    print(data.decode(),end='')
