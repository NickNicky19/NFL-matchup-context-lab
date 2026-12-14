"""Independent event states for witnessed weekly play packets while the weekly file is absent.

Only the event identity and terminal status come from the Website board. The nine
original statistical assets and their post-final credit clocks still control all
outcome values. This does not supply absent player rows to other registrations.
"""

import json
from pathlib import Path

from . import origin_audit, selection_git, sources
from .evaluate import instant
from .outcome_feed import Week, digest, encode

SCHEMA = "lab-weekly-play-event-only-v1"


def project(root, cache, season, week, revision, previous, checked, *, git_check=True):
    """Reopen exact upstream bytes, pinned by the Lab's existing source release."""
    revision = sources.immutable_revision(revision)
    folder = Path("releases") / str(season) / f"w{week:02}" / revision

    def read(name):
        return origin_audit.parse((root / folder / (name + ".json")).read_bytes())

    origin, catalog, producer = map(read, ("origin", "sources", "producer"))
    spec = origin_audit.board_binding(catalog, revision)
    committed = producer["source_commit_at"]
    observed = origin["first_captured_at"]
    issued = origin["issued_at"]
    if (
        (origin["season"], origin["week"]) != (season, week)
        or not revision == catalog["revision"] == origin["revision"] == producer["source_revision"]
        or origin["board_blob"] != spec["git_blob"]
        or not instant(issued) <= instant(committed) <= instant(observed) <= instant(checked)
    ):
        raise ValueError("Inconsistent independent event source identity or clock")
    path = cache / revision / sources.BOARD_PATH
    if path.resolve().is_relative_to(root.resolve()):
        raise ValueError("Weekly event sources require a private cache outside the Lab checkout")
    if git_check:
        if selection_git.verified_history(root, folder / "origin.json"):
            origin_audit.validate_archive(root / folder, root=root, cache_root=cache, checked_at=checked)
        else:
            # Canonical writer has verified this upstream tree but has not committed the refresh yet.
            origin_audit.validate_new_origin(
                origin, archive=root / folder, board_bytes=path.read_bytes(), proof=catalog,
                producer=producer, checked_at=observed, cache_root=cache,
            )
    raw = path.read_bytes()
    origin_audit.same_bytes(raw, spec)
    data = origin_audit.parse(raw)
    if (data["season"], data["week"], data["generated_at"]) != (season, week, issued):
        raise ValueError("Independent events differ from their release")
    games = {}
    for row in data["games"]:
        event = row["id"]
        if not isinstance(event, str) or not event.isdecimal() or event in games:
            raise ValueError("Invalid or duplicated independent event")
        game = {k: row[k] for k in ("home", "away", "kickoff", "state", "completed", "detail")}
        if row["state"] == "post" and row["completed"] is True:
            if instant(row["kickoff"]) >= instant(issued):
                raise ValueError("Independent source claims final before kickoff")
            if row["detail"] not in {"Final", "Final/OT"} or any(
                type(row.get(k)) is not int or row[k] < 0 for k in ("away_score", "home_score")
            ):
                game["completed"] = False
        games[event] = game
    return Week(
        dict(
            schema=SCHEMA, season=season, week=week, source_repository=sources.REPO,
            file_revision=revision, source_committed_at=committed, issued_at=issued,
            first_observed_at=observed, previous=previous, games=games, **spec,
        ),
        games,
        {},
    )


def supplement(root, cache, batches, packet, checked, *, git_check=True):
    """Keep a stable prefix when the canonical weekly archive eventually arrives."""
    if not batches or batches[0].receipt.get("state") != "FILE_ABSENT":
        return batches
    season, week = packet["season"], packet["week"]
    path = Path(str(season)) / f"w{week:02}"
    folder = root / "releases/weekly-play-finals" / path
    after = instant(batches[0].receipt["first_observed_at"])
    first = min(instant(r["kickoff"]) for r in packet["team_forecasts"])
    chain = [batches[0]]
    sealed = {}
    if git_check:
        rel = str(folder.relative_to(root))
        if selection_git.git(
            root, "log", "--full-history", "--no-renames", "--diff-filter=DMT", "--format=",
            "--name-only", "--", rel,
        ).strip():
            raise ValueError("Previously committed weekly event evidence changed")
        for name in selection_git.git(root, "ls-tree", "-r", "--name-only", "HEAD", "--", rel).splitlines():
            selection_git.verified_history(root, name.decode())
    for f in folder.glob("*.json"):
        raw = f.read_bytes()
        record = origin_audit.parse(raw)
        if raw != encode(record) or digest(raw) != f.stem or record["previous"] in sealed:
            raise ValueError("Weekly independent event history fork or digest mismatch")
        sealed[record["previous"]] = record
    previous = digest(encode(chain[0].receipt))
    while previous in sealed:
        record = sealed.pop(previous)
        prior = project(root, cache, season, week, record["file_revision"], previous, checked, git_check=git_check)
        at = instant(record["first_observed_at"])
        if prior.receipt != record or not after < at <= instant(checked):
            raise ValueError("Weekly independent event history cannot be reproduced")
        chain.append(prior)
        previous = digest(encode(record))
        after = at
    if sealed:
        raise ValueError("Weekly independent event predecessor missing")
    if len(batches) == 1:
        # The weekly file takes precedence once present.
        candidates = []
        for f in (root / "releases" / path).glob("*/origin.json"):
            origin = json.loads(f.read_bytes())
            at = instant(origin["first_captured_at"])
            if after < at <= instant(checked) and instant(origin["issued_at"]) > first:
                candidates.append((at, f.parent.name))
        if candidates:
            revision = max(candidates)[1]
            current = project(root, cache, season, week, revision, previous, checked, git_check=git_check)
            if current.games != chain[-1].games:
                raw = encode(current.receipt)
                sources.immutable_write(folder / (digest(raw) + ".json"), raw)
                chain.append(current)
    return chain + batches[1:]
