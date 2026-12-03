"""Grade the original QB probabilities and later receiver laws from independently qualified final statistics."""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import fcntl
from hashlib import sha256
import json
import math
from pathlib import Path
from random import Random
import subprocess

from . import a5_expanded as study, a5_expanded_issue as release
from . import expanded_controls_grade as official
from . import expanded_controls_issue as orig
from . import play_grade_integrity as guard, sources
from .evaluate import instant
from .selection_git import verified_history

FOLDER = Path("releases/audit5-expanded/2026/w13/grades")


def digest(value):
    return sha256(orig.canonical(value)).hexdigest()


def origins(root):
    current, receivers = release.reopen(root, require_host=True)
    prior, q = official.validated_issue(root)
    qbs = [r for r in q if r["target"] == "halves_100" and r["period"] == "GAME"]
    if len(qbs) != 39 or any("actual" in r for r in qbs + receivers):
        raise ValueError("Changed original pregame target population")
    cases = defaultdict(list)
    for r in qbs + receivers:
        cases[r["event"]].append(r)
    return (
        dict(
            halves_100=official.ORIGIN,
            longest_reception=sha256((root / release.ISSUE).read_bytes()).hexdigest(),
        ),
        cases,
        current,
    )


def get_contribution(rows, actuals):
    complete = []
    known = []
    for i, row in enumerate(rows):
        k = orig.canonical(study.key(row)).decode().rstrip()
        if k not in actuals:
            raise ValueError("Missing classification of an original final-game case")
        label = actuals[k]
        if label["actual"] is not None:
            known.append(i)
        complete.append(dict(row, actual=label["actual"], outcome_state=label["state"]))
    if len(complete) != len(actuals):
        raise ValueError("Unexpected final-game label identity")
    scores = study.summarize(complete, infer=False)
    return dict(
        eligible=len(rows),
        known_indices=known,
        known=len(known),
        label_sha256=digest([[r["actual"], r["outcome_state"]] for r in complete]),
        forecast_scope="Conditional statistical outcomes. Game contribution has no venue settlement.",
        **scores,
    )


def select(previous, new):
    """Withhold the entire affected game if a partial source edition loses a verified outcome."""
    updates = {}
    held = []
    for game, current in new.items():
        old = previous.get(game)
        if old and not set(old["known_indices"]) <= set(current["known_indices"]):
            held.append(game)
            continue
        if current["known"] and (not old or old["label_sha256"] != current["label_sha256"]):
            updates[game] = current
    return updates, sorted(held)


def cumulative_contrasts(events):
    groups = defaultdict(list)
    for game, r in events.items():
        for c in r["primary"]:
            groups[c["contrast"]].append((game, c))
    out = []
    for contrast, values in sorted(groups.items()):
        rows = [r for _, r in sorted(values)]
        primary = rows[0]
        counts = [r["both_scored"] for r in rows]
        total = sum(counts)
        metric = primary["metric"]
        diffs = [r["delta"] * n for r, n in zip(rows, counts, strict=True)]
        interval = None
        if len(counts) > 1:
            rng = Random(20261203)
            samples = []
            for _ in range(3200):
                chosen = rng.choices(range(len(counts)), k=len(counts))
                samples.append(sum(diffs[j] for j in chosen) / sum(counts[j] for j in chosen))
            samples.sort()
            interval = [samples[math.floor(3199 * 0.05 / 16)], samples[math.ceil(3199 * (1 - 0.05 / 16))]]
        row = dict(
            contrast=contrast,
            target=primary["target"],
            metric=metric,
            known_games_with_matched_cases=len(rows),
            matched=total,
            delta=sum(diffs) / total,
            game_cluster_interval=interval,
            week_count=1,
        )
        for k in ("candidate", "baseline"):
            row[k] = primary[k]
            row[k + "_score"] = (
                sum(n * r[k + "_scores"][metric] for r, n in zip(rows, counts, strict=True)) / total
            )
        out.append(row)
    return out


def chain(root, groups, origins):
    folder = root / FOLDER
    if (root / ".git").exists():

        def git(*args):
            return subprocess.check_output(["git", "-C", str(root), *args]).decode()

        if git(
            "log", "--no-renames", "--diff-filter=DMT", "--format=", "--name-only", "--", str(FOLDER)
        ).strip():
            raise ValueError("An immutable expanded grade was removed or altered")
        if any(
            not (root / rel).exists()
            for rel in git("ls-tree", "-r", "--name-only", "HEAD", str(FOLDER)).splitlines()
        ):
            raise ValueError("A committed expanded grade is missing")
    entries = {}
    for path in folder.glob("*.json"):
        blob = path.read_bytes()
        s = sha256(blob).hexdigest()
        r = json.loads(blob)
        if path.stem != s or r["origins"] != origins or r["outcome_revision"] != digest(r["outcome_source"]):
            raise ValueError("Expanded grade source, origin or content mismatch")
        if (root / ".git").exists():
            verified_history(root, path.relative_to(root))
        if r["previous"] in entries:
            raise ValueError("Forked expanded final grade chain")
        entries[r["previous"]] = (s, r)
    prior = None
    last = None
    current = {}
    while prior in entries:
        identity, r = entries.pop(prior)
        if last:
            guard.check_asset_clocks(last["outcome_source"]["assets"], r["outcome_source"]["assets"])
            if instant(r["observed_at"]) < instant(last["observed_at"]):
                raise ValueError("Invalid expanded final grade time")
        updates, held = select(current, r["events"])
        if held or set(updates) != set(r["events"]):
            raise ValueError("Persisted incomplete or repeated grade")
        for g, event in updates.items():
            indices = event["known_indices"]
            if (
                g not in groups
                or event["eligible"] != len(groups[g])
                or indices != sorted(set(indices))
                or len(indices) != event["known"]
                or any(type(i) != int or i < 0 or i >= len(groups[g]) for i in indices)
            ):
                raise ValueError("Invalid original game mask")
        current.update(updates)
        if cumulative_contrasts(current) != r["cumulative_primary"]:
            raise ValueError("Cumulative score fields diverge")
        prior, last = identity, r
    if entries:
        raise ValueError("Missing expanded grade predecessor")
    return prior, last, current


def run(root, cache, persist=False):
    frozen, groups, issue = origins(root)
    cache.mkdir(parents=True, exist_ok=True)
    with (cache / ".audit5-expanded-grade.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        prior, last, current = chain(root, groups, frozen)
        status = dict(
            halves_issued=39,
            longest_eligible=issue["total_cases"],
            longest_issued=issue["supported"],
            longest_abstained=issue["abstained"],
            known_games=len(current),
            known_keys=sum(r["known"] for r in current.values()),
        )
        if datetime.now(timezone.utc) < instant(issue["first_kickoff"]):
            if prior:
                raise ValueError("Premature expanded prospective grade")
            return dict(status, state="Awaiting first kickoff")
        flat = [r for rows in groups.values() for r in rows]
        labels, source, clock = official.official_results(root, cache, flat)
        if not labels:
            return dict(status, state="Awaiting new qualified credit-complete final")
        if last:
            guard.check_asset_clocks(last["outcome_source"]["assets"], source["assets"])
        by_game = defaultdict(dict)
        for k, v in labels.items():
            by_game[json.loads(k)[2]][k] = v
        proposals = {g: get_contribution(groups[g], values) for g, values in by_game.items()}
        accepted, held = select(current, proposals)
        merged = current | accepted
        revision = digest(source)
        if accepted:
            if last and last["outcome_revision"] == revision:
                raise ValueError("Same revision yielded different official grades")
            payload = dict(
                schema="expanded-opportunity-block-final/1",
                previous=prior,
                outcome_revision=revision,
                origins=frozen,
                observed_at=clock,
                outcome_source=source,
                events=accepted,
                previously_qualified_games_retained=held,
                cumulative_primary=cumulative_contrasts(merged),
            )
            raw = orig.canonical(payload)
            if persist:
                sources.immutable_write(root / FOLDER / (sha256(raw).hexdigest() + ".json"), raw)
        return dict(
            status,
            state="Qualified final grades"
            if not held
            else "Retained earlier qualified grades on source regression",
            known_games=len(merged),
            known_keys=sum(r["known"] for r in merged.values()),
            updated_games=sorted(accepted),
            retained_prior_grades=held,
            outcome_revision=revision,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--persist", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(study.ROOT, args.cache, args.persist), sort_keys=True))
