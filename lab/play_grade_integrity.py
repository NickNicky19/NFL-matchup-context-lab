"""Verify the identities, independent final, asset revision and Git history of each prospective grade."""

from datetime import timedelta
from math import isfinite
from pathlib import Path
import json
import re

from . import outcome_feed, sources, tactical_inputs as src
from .evaluate import instant
from .selection_git import git
from .statistical_grades import event_status

SCHEMA = "play-outcome-ledger-v1"
FOLDER = Path("releases/play-distribution-grades/w13")
CHART_FLAGS = {"is_motion", "is_play_action", "is_screen_pass", "is_rpo"}
PRIMARY_BOX = {"pass_att", "rush_att", "sacks_taken", "punts", "punts_blocked"}
CREDIT_CLOCKS = (src.PLAY, src.PLAYER, src.TEAM, src.SNAP, src.SCHEDULE, "play_stats_2026.rds")
ASSETS = {*CREDIT_CLOCKS, src.CHART, src.ROLE, "players.csv.gz"}
encode = outcome_feed.encode
digest = outcome_feed.digest


def identity(row):
    return (row["event"], row["team"], row.get("player_id", ""), row["category"], row["model"])


def number(value):
    return type(value) in (int, float) and isfinite(value)


def targets(packet, amended, allocation):
    sides = {}
    items = {}

    def add(row, category, point, model, **person):
        if point is None:
            return
        if not number(point):
            raise ValueError("Invalid forecast point")
        event, club = row["event"], row["team"]
        game = sides[event, club]
        if row["opponent"] != game["opponent"]:
            raise ValueError("Forecast side conflicts with the original event")
        target = dict(event=event, team=club, category=category, point=point, model=model, **person)
        k = identity(target)
        if k in items:
            raise ValueError("Duplicate frozen grade identity")
        items[k] = (target, game)

    for r in packet["team_forecasts"]:
        case = dict(
            espn=r["event"],
            game=r["nflverse_game"],
            team=r["team"],
            opponent=r["opponent"],
            kickoff=r["kickoff"],
        )
        if sides.setdefault((r["event"], r["team"]), case) != case:
            raise ValueError("Inconsistent frozen game identity")
        if r["category"] not in CHART_FLAGS:
            add(r, r["category"], r["point"], packet["version"])
    for r in amended["team_forecasts"]:
        if r["category"] not in CHART_FLAGS:
            raise ValueError("Unknown amended target")
        add(r, r["category"], r["point"], amended["version"])
    for r in packet["player_forecasts"]:
        attrs = {k: r[k] for k in ("player_id", "player", "position")}
        for k, value in r["forecasts"].items():
            if k == "halves_100_joint":
                if (
                    not isinstance(value, list)
                    or len(value) != 3
                    or any(not number(p) or not 0 <= p <= 1 for p in value)
                    or abs(sum(value) - 1) > 1e-10
                ):
                    raise ValueError("Invalid frozen half-count classes")
                for i, v in enumerate(value):
                    add(r, f"{k}.{i}", v, packet["version"], **attrs)
            else:
                if (
                    value is not None
                    and k in {"h1_ge100", "h2_ge100", "both_ge100", "p_five_given_appearance"}
                    and (not number(value) or not 0 <= value <= 1)
                ):
                    raise ValueError("Invalid frozen binary event probability")
                add(r, k, value["point"] if isinstance(value, dict) else value, packet["version"], **attrs)
    for g in allocation["groups"]:
        add(g, g["category"], g["budget"]["point"], allocation["version"])
        for member in g["members"]:
            attrs = {k: member[k] for k in ("player_id", "player", "position")}
            add(g, g["category"], member["point"], allocation["version"], **attrs)
    return items


def source_bundle(root, batches, assets):
    from . import opportunity_allocation, chart_amendment, play_grade

    packets = {
        str(path): digest((root / path).read_bytes())
        for path in (play_grade.ORIGIN, chart_amendment.REL, opportunity_allocation.REL)
    }
    return dict(
        packets=packets, outcome_receipts=[digest(encode(b.receipt)) for b in batches], assets=assets
    )


def validate_source(source, expected_packets, batches, observed_at):
    if source.get("packets") != expected_packets or set(source.get("assets", {})) != ASSETS:
        raise ValueError("Grade source assets or frozen origins differ")
    if set(source) != {"assets", "packets", "outcome_receipts"}:
        raise ValueError("Invalid grade source contract")
    ordered = [digest(encode(b.receipt)) for b in batches]
    bound = source["outcome_receipts"]
    if not isinstance(bound, list) or not bound or bound != ordered[: len(bound)]:
        raise ValueError("Grade revision is not bound to the independent outcome history")
    observed = instant(observed_at)
    prefix = batches[: len(bound)]
    if any(instant(b.receipt["first_observed_at"]) > observed for b in prefix):
        raise ValueError("Grade observed before its independent outcome receipt")
    for name, asset in source["assets"].items():
        contract = src.REVISIONS[name] if name == "play_stats_2026.rds" else src.LOCK[name]
        if (
            asset["url"] != contract["url"]
            or not re.fullmatch("[0-9a-f]{64}", asset["sha256"])
            or type(asset["bytes"]) is not int
            or asset["bytes"] < 1
            or type(asset["asset_id"]) is not int
            or asset["asset_id"] < 1
            or instant(asset["updated_at"]) > observed
        ):
            raise ValueError("Invalid or future official outcome asset")
    return prefix


def validate_rows(
    rows, source, revision, observed_at, expected, batches, expected_packets, *, season=2026, week=13
):
    if revision != digest(encode(source)):
        raise ValueError("Statistical revision differs from the bound source")
    prefix = validate_source(source, expected_packets, batches, observed_at)
    seen = set()
    qualified = {}
    allocations = {}
    halves = {}
    timestamps = {k: v["updated_at"] for k, v in source["assets"].items()}
    clocks = {
        "official_team_box": timestamps[src.TEAM],
        "reconciled_plays": min((timestamps[n] for n in CREDIT_CLOCKS), key=instant),
        "reconciled_chart": min((timestamps[n] for n in (*CREDIT_CLOCKS, src.CHART)), key=instant),
    }
    for r in rows:
        key = identity(r)
        if key not in expected or key in seen:
            raise ValueError("Unknown or duplicated prospective grade identity")
        seen.add(key)
        frozen, case = expected[key]
        if (
            not number(r.get("actual"))
            or not number(r.get("error"))
            or not number(r.get("point"))
            or any(r.get(k) != v for k, v in frozen.items())
            or r.get("opponent") != case["opponent"]
            or r["point"] - r["actual"] != r["error"]
            or r.get("stat_revision") != revision
            or r.get("status") != "Authenticated final statistic"
            or r.get("graded") != 1
            or r.get("season") != season
            or r.get("week") != week
            or instant(case["kickoff"]) >= instant(observed_at)
        ):
            raise ValueError("Grade differs from its original point, identity, error or observation clock")
        cat = r["category"]
        if cat == "expected_passer_rating":
            from .period_stats import RATING_EXACT_V2, rating_exact_v2, rating

            inputs = r.get("rating_components")
            if (
                r.get("outcome_rule") != RATING_EXACT_V2
                or not isinstance(inputs, list)
                or len(inputs) != 5
                or any(not number(v) or v != int(v) for v in inputs)
                or r["actual"] != rating_exact_v2(*inputs)
                or r.get("retained_rating_v1") != rating(*inputs)
            ):
                raise ValueError(
                    "Final passer rating differs from the versioned official-component contract"
                )
        if cat in {"h1_ge100", "h2_ge100", "both_ge100", "p_five_given_appearance"} or cat.startswith(
            "halves_100_joint."
        ):
            if r["actual"] not in (0, 1):
                raise ValueError("Binary class has a non-binary final")
            if cat.startswith("halves_100_joint."):
                halves.setdefault((r["event"], r["team"], r["player_id"]), []).append(r["actual"])
        if r["model"] == "coherent-opportunity-allocation-v1":
            if r["actual"] < 0 or r["actual"] != int(r["actual"]):
                raise ValueError("Invalid official allocation count")
            allocations.setdefault((r["event"], r["team"], cat, r["model"]), {})[r.get("player_id", "")] = (
                r["actual"]
            )
        method = r.get("grade_source")
        if method not in clocks or ((r["category"] in CHART_FLAGS) != (method == "reconciled_chart")):
            raise ValueError("Incompatible grading method")
        if method == "official_team_box" and (
            frozen["model"] != "play-distribution-period-v1"
            or "player_id" in frozen
            or r["category"] not in PRIMARY_BOX
        ):
            raise ValueError("An official team box cannot settle this target")
        check = (case["espn"], case["team"], method)
        if check not in qualified:
            qualified[check] = event_status(case, prefix, clocks[method], season=season, week=week)
        if qualified[check] != "Qualified final":
            raise ValueError("Grade lacks an independently authenticated final at this asset revision")
    if any(len(labels) != 3 or sum(labels) != 1 for labels in halves.values()):
        raise ValueError("Incomplete or contradictory joint half-count outcome")
    if allocations:
        expected_members = {}
        for event, club, player, cat, model in expected:
            group = (event, club, cat, model)
            if group in allocations:
                expected_members.setdefault(group, set()).add(player)
        for group, counts in allocations.items():
            if set(counts) == {""}:
                continue  # The team box remains qualified when GSIS allocation is unresolved.
            if (
                set(counts) != expected_members[group]
                or "" not in counts
                or sum(v for player, v in counts.items() if player) != counts[""]
            ):
                raise ValueError(
                    "Final named and remaining opportunities do not reconcile to the frozen team scope"
                )
    if not seen:
        raise ValueError("Empty prospective grade revision")


def record(source, rows, observed_at, previous):
    rev = digest(encode(source))
    return dict(
        schema=SCHEMA,
        source=source,
        revision=rev,
        observed_at=observed_at,
        previous=previous,
        rows_sha256=digest(encode(rows)),
        rows=rows,
    )


def history(root, now, *, git_check=True, folder=FOLDER):
    directory = root / folder
    records = {}
    persisted = set()
    first_commits = {}
    if git_check:
        if git(root, "rev-parse", "--is-shallow-repository").strip() != b"false":
            raise ValueError("Full Git history is required to verify historical play grades")
        if git(
            root,
            "log",
            "--full-history",
            "--no-renames",
            "--diff-filter=DMT",
            "--format=",
            "--name-only",
            "--",
            str(folder),
        ).strip():
            raise ValueError("A previously persisted play grade changed or was removed")
        additions = git(
            root,
            "log",
            "--full-history",
            "--diff-filter=A",
            "--format=FIRST %cI",
            "--name-only",
            "--",
            str(folder),
        ).decode()
        for line in additions.splitlines():
            if line.startswith("FIRST "):
                clock = instant(line.split(" ", 1)[1])
            elif line.strip():
                first_commits[Path(line).stem] = clock
        for entry in git(root, "ls-tree", "-r", "HEAD", "--", str(folder)).decode().splitlines():
            obj, rel = entry.split("\t")
            mode, kind, blob = obj.split()
            file = root / rel
            if (
                mode != "100644"
                or kind != "blob"
                or not file.is_file()
                or sources.git_blob(file.read_bytes()) != blob
            ):
                raise ValueError("A persisted play grade disagrees with Git")
            persisted.add(file.stem)
    for f in directory.glob("*.json"):
        raw = f.read_bytes()
        h = digest(raw)
        body = json.loads(raw)
        if (
            f.stem != h
            or raw != encode(body)
            or body.get("schema") != SCHEMA
            or body.get("revision") != digest(encode(body.get("source")))
            or body.get("rows_sha256") != digest(encode(body.get("rows")))
            or instant(body["observed_at"]) > instant(now)
            or (
                h in persisted
                and (
                    h not in first_commits
                    or instant(body["observed_at"]) >= first_commits[h] + timedelta(seconds=1)
                )
            )
        ):
            raise ValueError("Invalid play grade content address, payload or clock")
        records[h] = body
    if not records:
        return []
    tips = set(records) - {r["previous"] for r in records.values()}
    if len(tips) != 1:
        raise ValueError("Conflicting play grade histories")
    chain = []
    key = tips.pop()
    while key is not None:
        if key not in records:
            raise ValueError("Missing play grade predecessor")
        body = records.pop(key)
        chain.append((key, body, key in persisted))
        key = body["previous"]
    if records:
        raise ValueError("Unlinked play grade data")
    chain.reverse()
    for (_, earlier, _), (_, later, _) in zip(chain, chain[1:]):
        if instant(earlier["observed_at"]) > instant(later["observed_at"]):
            raise ValueError("Play grade observations are out of order")
    if len({b["revision"] for _, b, _ in chain}) != len(chain):
        raise ValueError("Repeated outcome revisions in immutable play history")
    return chain


def ensure_retries_verified(chain, revision, rows):
    # A fresh checkout trusts committed receipts. A legitimate uncommitted retry must
    # reproduce the exact same rows directly from the same independently bound assets.
    for _, record, persisted in chain:
        if not persisted and (record["revision"] != revision or record["rows"] != rows):
            raise ValueError("Uncommitted historical grades require a matching independent replay")


def check_asset_clocks(previous, current):
    for name, spec in current.items():
        old = previous[name]
        if old["sha256"] != spec["sha256"] and instant(spec["updated_at"]) < instant(old["updated_at"]):
            raise ValueError("The outcome publisher returned an older conflicting statistical revision")


def current_allocations(rows):
    """Keep earlier named observations visible while a revised team lacks a reconciled member source."""
    budgets = {
        (r["event"], r["team"], r["category"]): r["stat_revision"]
        for r in rows
        if r["model"] == "coherent-opportunity-allocation-v1" and "player_id" not in r
    }
    display = []
    for r in rows:
        if r["model"] == "coherent-opportunity-allocation-v1" and "player_id" in r:
            group = (r["event"], r["team"], r["category"])
            if r["stat_revision"] != budgets.get(group):
                r = dict(
                    r,
                    graded=0,
                    status="Last known member outcome · revised budget awaits player attribution",
                )
        display.append(r)
    return display
