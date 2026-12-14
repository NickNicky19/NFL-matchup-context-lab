"""Append-only qualified grades for the independently issued Week 13 team and player packet."""

from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import argparse
import json

from . import outcome_feed, sources, play_grade_integrity as integrity, tactical_inputs as src
from .evaluate import instant
from .selection_git import verified_history
from .statistical_grades import event_status
from .period_stats import EXTRA, FIELDS
from .tactical_plays import flag
from .tactical_credits import team, num

ROOT = src.ROOT
ORIGIN = Path("evidence-public/play-distribution/2026-w13-v1.json")
WITNESS = Path("docs/receipts/play-distribution-2026-w13-first.json")
WITNESS_COMMIT = "36037e39483e31dede8c3037d0f5e5fec129c6c5"
TEAMFILE = "stats_team_week_2026.csv.gz"
PLAYERFILE = "stats_player_week_2026.csv.gz"


def load_packet(root, git_check=True):
    raw = (root / ORIGIN).read_bytes()
    w = json.loads((root / WITNESS).read_bytes())
    p = json.loads(raw)
    if (src.digest(raw), len(raw), p["issued_utc"], p["cutoff_utc"], p["source_board"]) != (
        w["sha256"],
        w["bytes"],
        w["issued_utc"],
        w["cutoff_utc"],
        w["source_board"],
    ):
        raise ValueError("Prospective payload differs from first witness")
    if git_check:
        seal = verified_history(root, WITNESS)
        if (
            not seal
            or seal["commit"] != WITNESS_COMMIT
            or instant(seal["committed_at"]) >= instant(w["expected_first_kickoff"])
        ):
            raise ValueError("Original prospective witness changed")
    if any(instant(r["kickoff"]) <= instant(p["issued_utc"]) for r in p["team_forecasts"]):
        raise ValueError("Late team forecast")
    ids = [(r["event"], r["team"], r["category"]) for r in p["team_forecasts"]]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate prospective team target")
    players = [(r["event"], r["team"], r["player_id"]) for r in p["player_forecasts"]]
    if (
        len(set(players)) != len(players)
        or len(players) != w["player_targets"]
        or len(ids) != w["team_targets"]
        or min(instant(r["kickoff"]) for r in p["team_forecasts"]) != instant(w["expected_first_kickoff"])
    ):
        raise ValueError("Frozen cohort count, identity or first kickoff differs from its witness")
    return p, w


def read_csv(path, spec):
    from .external_store import records

    with records(path, spec) as reader:
        return list(reader)


def team_actuals(teamrows, plays, *, season=2026, week=13):
    result = {}
    for r in teamrows:
        if r["season"] != str(season) or int(r["week"]) != week or r["season_type"] != "REG":
            continue
        g, club = r["game_id"], team(r["team"])
        fields = g.split("_")
        if (
            len(fields) != 4
            or fields[:2] != [str(season), f"{week:02}"]
            or {club, team(r["opponent_team"])} != {team(t) for t in fields[2:]}
            or club == team(r["opponent_team"])
        ):
            raise ValueError("Weekly official box has an inconsistent event or opponent")
        k = g, club
        if k in result:
            raise ValueError("Duplicate outcome team-event")
        result[k] = {f: num(r.get(col)) for f, col in (FIELDS | EXTRA).items()}
    seen = set()
    counts = defaultdict(Counter)
    qs = defaultdict(set)
    final_marker = set()
    for r in plays:
        if r["season_type"] != "REG" or int(r["week"]) != week or r["season"] != str(season):
            continue
        g = r["game_id"]
        t = team(r["posteam"])
        pid = g, int(r["play_id"])
        if pid in seen:
            raise ValueError("Duplicate play in grading revision")
        seen.add(pid)
        qs[g].add(int(r["qtr"]))
        if r.get("game_end") == "1" or r.get("desc", "").strip().upper() == "END GAME":
            final_marker.add(g)
        if (
            r["play_type"] in ("run", "pass", "qb_kneel", "qb_spike")
            and not flag(r, "two_point_attempt")
            and not flag(r, "play_deleted")
        ):
            if (g, t) not in result:
                continue
            counts[g, t]["plays"] += 1
    for (g, t), target in result.items():
        if {1, 2, 3, 4} <= qs[g] and g in final_marker and counts[g, t]["plays"] > 0:
            target["plays"] = counts[g, t]["plays"]
    return result


def merge_state(old, new):
    def identity(r):
        return (r["event"], r["team"], r.get("player_id", ""), r["category"], r.get("model", ""))

    if len({identity(r) for r in new}) != len(new):
        raise ValueError("Duplicate grade identity")
    prior = {identity(r): r for r in old}
    if len(prior) != len(old):
        raise ValueError("Duplicate preceding grade identity")
    for r in new:
        key = identity(r)
        if r["actual"] is not None:
            prior[key] = r
    return [prior[k] for k in sorted(prior)]


def show(pack, rows, status, rev, *, season=2026, week=13):
    from .environment_refresh import view
    from .release import encoded, validate_pack

    desc = "Original team points are immutable. Official full-game boxes and final PBP independently grade qualifying counts. A restricted or incomplete revision retains the last known grade. Period and player targets require reconciled individual play credits, event-complete periods, and qualified participation."
    display = rows or [
        dict(season=season, week=week, model="play-distribution-period-v1", status=status, graded=0)
    ]
    columns = [
        "team",
        "player",
        "player_id",
        "position",
        "opponent",
        "event",
        "category",
        "point",
        "actual",
        "error",
        "status",
        "stat_revision",
        "grade_source",
        "season",
        "week",
        "model",
        "graded",
    ]
    meta, body = view(
        "joint_play_grades",
        "Prospective team play grading",
        desc,
        "https://github.com/nflverse/nflverse-data",
        columns,
        display,
        "grades.json",
        season,
        week,
    )
    meta.update(
        denominator="One frozen team, event and count target per independent outcome revision.",
        status=status,
    )
    pack.mkdir(parents=True, exist_ok=True)
    (pack / "grades.json").write_bytes(body)
    (pack / "index.json").write_bytes(encoded(dict(schema_version=1, revision=rev, datasets=[meta])))
    validate_pack(pack / "index.json")


def run(root, cache, now=None, git_check=True, *, issue=None, asset_cache=None):
    # The Week 13 contract reopens its three original witnesses. Subsequent weeks
    # enter only by independently witnessed issues verified in weekly_issuance.
    if issue:
        from . import weekly_issuance_evidence as ev

        meta = issue["meta"]
        rel = ev.folder(meta["season"], meta["week"])
        first = ev.local_issue(root, rel)
        if ev.bodies(issue) != ev.bodies(first) or ev.admitted(root, rel, first) != "VERIFIED_PREGAME":
            raise ValueError(
                "Subsequent grading requires the original independently witnessed pregame packet"
            )
        issue = first
        packet = first["team_player"]
        w = dict(first["meta"], sha256=ev.digest(ev.encode(first["meta"])))
    else:
        packet, w = load_packet(root, git_check)
    season, week = packet.get("season", 2026), packet.get("week", 13)
    folder = (
        Path("releases/weekly-play-grades") / str(season) / f"w{week:02}" if issue else integrity.FOLDER
    )
    from . import opportunity_allocation
    from .play_grade_extended import acquire, collect, load_amendment

    checked = now or datetime.now(timezone.utc).isoformat()
    pack = cache / "weekly-grade-view" / w["sha256"] if issue else root / "site/data/play_grades"
    history_folder = root / folder
    prior = integrity.history(root, checked, git_check=git_check, folder=folder)

    def display(rows, status, revision):
        show(pack, rows, status, revision, season=season, week=week)

    if issue:
        proof = ev.remote_grade_gate(root, rel, issue, checked)
        if proof != "VERIFIED_PREGAME":
            if prior:
                raise ValueError("Previously graded weekly issue lost its external witness")
            display([], proof, w["sha256"])
            return proof
    if instant(checked) < instant(w["expected_first_kickoff"]):
        if prior:
            raise ValueError("A pre-kickoff run cannot read or publish final grades")
        display([], "Pregame · awaiting finals", w["sha256"])
        return "Pregame"
    batches = [
        outcome_feed.materialize(r, cache, sources.read_url)
        for r in outcome_feed.history(root / "releases/outcomes" / str(season) / f"w{week:02}")
    ]
    if issue:
        from .weekly_play_finals import supplement

        batches = supplement(root, cache, batches, packet, checked, git_check=git_check)
    if not any(
        g.get("state") == "post" and g.get("completed") is True for b in batches for g in b.games.values()
    ):
        if prior:
            raise ValueError("Previously graded games have no historical independent final")
        display([], "Awaiting authenticated final", w["sha256"])
        return "Awaiting final"

    amendment = issue["chart"] if issue else load_amendment(root, w["sha256"])
    allocated = issue["allocation"] if issue else opportunity_allocation.load(root)
    expected = integrity.targets(packet, amendment, allocated)
    acquired = dict(asset_cache or {})
    for name in (src.TEAM, src.PLAY):
        if name not in acquired:
            acquired[name] = acquire(name, cache)
    boxes = read_csv(acquired[src.TEAM][1], src.LOCK[src.TEAM])
    plays = read_csv(acquired[src.PLAY][1], src.LOCK[src.PLAY])
    actuals = team_actuals(boxes, plays, season=season, week=week)
    # Earliest official full-game boxes qualify independently. Exact position,
    # player, scrimmage, chart, and distribution targets also require reconciled credits.
    from . import weekly_issuance_labels as labels

    # Even when a model abstained, a stable player with independently qualified
    # offensive use can supply an observed outcome for the availability denominator.
    missing_targets = labels.available_targets(packet, allocated)
    independent_observations = []

    def collect_observations(games, players, teams, refs):
        independent_observations.extend(labels.observe(missing_targets, games, players))

    detailed, assets = collect(
        root,
        packet,
        batches,
        cache,
        acquired=acquired,
        amended=amendment,
        allocated=allocated,
        on_qualified=collect_observations,
    )
    outcome_source = (
        dict(
            packets=issue["hashes"],
            outcome_receipts=[integrity.digest(integrity.encode(b.receipt)) for b in batches],
            assets=assets,
        )
        if issue
        else integrity.source_bundle(root, batches, assets)
    )
    rev = integrity.digest(integrity.encode(outcome_source))
    observed = now or datetime.now(timezone.utc).isoformat()
    expected_packets = outcome_source["packets"]
    previous = []
    for _, receipt, _ in prior:
        integrity.validate_rows(
            receipt["rows"],
            receipt["source"],
            receipt["revision"],
            receipt["observed_at"],
            expected,
            batches,
            expected_packets,
            season=season,
            week=week,
        )
        labels.validate(
            receipt.get("abstention_outcomes", []),
            missing_targets,
            receipt["source"],
            batches,
            season,
            week,
        )
        previous = merge_state(previous, receipt["rows"])
    if prior:
        integrity.check_asset_clocks(prior[-1][1]["source"]["assets"], assets)

    rows = {}
    for key, (target, case) in expected.items():
        cat = target["category"]
        if (
            target["model"] != packet["version"]
            or "player_id" in target
            or cat not in integrity.PRIMARY_BOX
        ):
            continue
        y = actuals.get((case["game"], case["team"]), {}).get(cat)
        if (
            y is None
            or event_status(case, batches, assets[src.TEAM]["updated_at"], season=season, week=week)
            != "Qualified final"
        ):
            continue
        rows[key] = dict(
            target,
            opponent=case["opponent"],
            actual=y,
            error=target["point"] - y,
            grade_source="official_team_box",
        )
    detailed_keys = set()
    for r in detailed:
        key = integrity.identity(r)
        if key in detailed_keys or (key in rows and rows[key]["actual"] != r["actual"]):
            raise ValueError("Reconciled grading paths disagree or repeat a target")
        detailed_keys.add(key)
        r["grade_source"] = (
            "reconciled_chart" if r["category"] in integrity.CHART_FLAGS else "reconciled_plays"
        )
        rows[key] = r
    new = [
        dict(
            rows[k],
            week=week,
            season=season,
            stat_revision=rev,
            status="Authenticated final statistic",
            graded=1,
        )
        for k in sorted(rows)
    ]
    labels.validate(independent_observations, missing_targets, outcome_source, batches, season, week)
    integrity.ensure_retries_verified(prior, rev, new)
    if any(
        not committed and rec.get("abstention_outcomes", []) != independent_observations
        for _, rec, committed in prior
    ):
        raise ValueError("Uncommitted forecast-independent player observations require exact replay")
    if new:
        integrity.validate_rows(
            new,
            outcome_source,
            rev,
            observed,
            expected,
            batches,
            expected_packets,
            season=season,
            week=week,
        )
        old = next((entry for _, entry, _ in prior if entry["revision"] == rev), None)
        if old is not None:
            if old["rows"] != new or old.get("abstention_outcomes", []) != independent_observations:
                raise ValueError("Reopened official source revision generated different grades")
        else:
            tip = prior[-1][0] if prior else None
            rec = integrity.record(outcome_source, new, observed, tip)
            if independent_observations:
                rec["abstention_outcomes"] = independent_observations
            body = integrity.encode(rec)
            sources.immutable_write(history_folder / (integrity.digest(body) + ".json"), body)
    merged = merge_state(previous, new)
    authorized = {}
    for row in merged:
        _, case = expected[integrity.identity(row)]
        k = case["espn"], case["team"]
        if k not in authorized:
            authorized[k] = (
                event_status(case, batches, observed, season=season, week=week) == "Qualified final"
            )
    current = [r for r in merged if authorized[r["event"], r["team"]]]
    status = (
        "Qualified grades; incomplete revisions retain known values"
        if current
        else "Awaiting post-final source"
    )
    if len(current) < len(merged):
        status += " · current event status withholds earlier grades"
    current = integrity.current_allocations(current)
    display(current, status, rev)
    return f"{sum(r['graded'] for r in current)} authenticated final targets"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cache", type=Path, required=True)
    print(run(ROOT, cli.parse_args().cache))
