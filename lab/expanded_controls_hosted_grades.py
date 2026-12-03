"""Publish only aggregate, source-bound final-event evaluations of the original expanded Week 13 forecasts."""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from . import expanded_controls as model
from . import expanded_controls_grade as grade
from . import expanded_controls_issue as issue
from . import play_grade_integrity, sources
from .evaluate import instant
from .period_stats import RATING_EXACT_V2
from .selection_git import verified_history

FOLDER = Path("releases/expanded-controls/2026/w13/grades")


def digest(v):
    return sha256(issue.canonical(v)).hexdigest()


def group_cases(frozen):
    groups = defaultdict(list)
    for r in frozen:
        groups[r["event"]].append(r)
    return groups


def contribution(rows, labels):
    keys = [issue.canonical(issue.case_key(r)).decode().rstrip() for r in rows]
    if set(keys) != set(labels):
        raise ValueError("Final did not classify all original group keys")
    flags = [i for i, k in enumerate(keys) if labels[k]["actual"] is not None]
    summary = grade.summarize(rows, labels)
    return {
        "eligible": len(keys),
        "known_indices": flags,
        "label_sha256": digest([labels[k] for k in keys]),
        **summary,
    }


def update_rows(existing, new, groups):
    accepted = {}
    retained = []
    for event, labels in new.items():
        current = contribution(groups[event], labels)
        if current["known"] == 0:
            continue
        old = existing.get(event)
        if old and not set(old["known_indices"]) <= set(current["known_indices"]):
            retained.append(event)
            continue
        if not old or current["label_sha256"] != old["label_sha256"]:
            accepted[event] = current
    return accepted, sorted(retained)


def reopen(root, groups):
    folder = root / FOLDER
    history = []
    if (root / ".git").exists():
        removed = subprocess.check_output(
            [
                "git",
                "-C",
                str(root),
                "log",
                "--all",
                "--no-renames",
                "--diff-filter=DMT",
                "--format=",
                "--name-only",
                "--",
                str(FOLDER),
            ]
        ).strip()
        if removed:
            raise ValueError("Committed expanded grade receipt was removed or changed")
    for path in folder.glob("*.json"):
        data = path.read_bytes()
        h = sha256(data).hexdigest()
        r = json.loads(data)
        if (
            path.stem != h
            or r["original_issue_sha256"] != grade.ORIGIN
            or r["label_rule"] != RATING_EXACT_V2
            or r["source_revision"] != digest(r["source"])
        ):
            raise ValueError("Changed expanded game grade origin, data or source")
        if (root / ".git").exists():
            verified_history(root, path.relative_to(root))
        for g, summary in r["events"].items():
            idx = summary["known_indices"]
            if (
                g not in groups
                or summary["eligible"] != len(groups[g])
                or summary["known"] != len(idx)
                or idx != sorted(set(idx))
                or any(type(i) != int or i < 0 or i >= len(groups[g]) for i in idx)
            ):
                raise ValueError("Invalid expanded final event support")
        history.append((h, r))
    chain = []
    previous = None
    current = {}
    while history:
        after = [v for v in history if v[1]["previous"] == previous]
        if len(after) != 1:
            raise ValueError("Expanded hosted grade chain fork or missing predecessor")
        h, r = after[0]
        if chain:
            if instant(r["observed_utc"]) < instant(chain[-1][1]["observed_utc"]):
                raise ValueError("Expanded hosted grade clock regressed")
            play_grade_integrity.check_asset_clocks(chain[-1][1]["source"]["assets"], r["source"]["assets"])
        for g, new in r["events"].items():
            if g in current and not set(current[g]["known_indices"]) <= set(new["known_indices"]):
                raise ValueError("Persisted expanded support regressed")
            current[g] = new
        chain.append(after[0])
        history.remove(after[0])
        previous = h
    return chain, current


def run(root, cache, persist):
    public, frozen = grade.validated_issue(root)
    groups = group_cases(frozen)
    chain, previous = reopen(root, groups)
    status = dict(
        issued=public["case_records"],
        supported=public["supported_cases"],
        abstained=public["abstentions"],
        actual_games=len(previous),
        graded_statistical_keys=sum(v["known"] for v in previous.values()),
        cumulative_case_mask="original statistical keys across games; venue action unqualified",
    )
    if datetime.now(timezone.utc) < instant(public["first_kickoff"]):
        if chain:
            raise ValueError("Premature expanded grades")
        return dict(status, state="Pregame")
    cache.mkdir(exist_ok=True, parents=True)
    labels, source, observed = grade.official_results(root, cache, frozen)
    if not labels:
        return dict(status, state="Awaiting new authenticated finals")
    if chain:
        play_grade_integrity.check_asset_clocks(chain[-1][1]["source"]["assets"], source["assets"])
    # Split the flat owner-side identities while still in process. Only aggregate scores
    # and known/unknown slot indexes can enter the public immutable grade directory.
    by_game = defaultdict(dict)
    for k, v in labels.items():
        by_game[json.loads(k)[2]][k] = v
    updates, held = update_rows(previous, by_game, groups)
    rev = digest(source)
    if updates:
        earlier = next((r for _, r in chain if r["source_revision"] == rev), None)
        if earlier:
            raise ValueError("Same public final-input revision changed committed expanded grades")
        record = dict(
            schema="expanded-week13-public-grades/1",
            source_revision=rev,
            source=source,
            original_issue_sha256=grade.ORIGIN,
            previous=chain[-1][0] if chain else None,
            observed_utc=observed,
            label_rule=RATING_EXACT_V2,
            events=updates,
            prior_qualified_games_retained_after_source_regression=held,
        )
        data = issue.canonical(record)
        if persist:
            sources.immutable_write(root / FOLDER / (sha256(data).hexdigest() + ".json"), data)
    merged = previous | updates
    return dict(
        status,
        state="Authenticated statistical final evaluation"
        if not held
        else "Prior qualified game scores retained",
        actual_games=len(merged),
        graded_statistical_keys=sum(v["known"] for v in merged.values()),
        events_with_new_scores=sorted(updates),
        events_with_incomplete_source_regression=held,
        source_revision=rev,
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cache", type=Path, required=True)
    ap.add_argument("--persist", action="store_true")
    args = ap.parse_args()
    print(json.dumps(run(model.ROOT, args.cache, args.persist), sort_keys=True))
