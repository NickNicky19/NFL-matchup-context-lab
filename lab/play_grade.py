"""Append-only qualified grades for the independently issued Week 13 team and player packet."""

from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import argparse, csv, gzip, io, json

from . import outcome_feed, sources, tactical_inputs as src
from .evaluate import instant
from .selection_git import verified_history
from .statistical_grades import event_status
from .period_stats import EXTRA, FIELDS
from .tactical_plays import flag
from .tactical_credits import team, num

ROOT = src.ROOT
ORIGIN = Path("evidence-public/play-distribution/2026-w13-v1.json")
WITNESS = Path("docs/receipts/play-distribution-2026-w13-first.json")
WITNESS_COMMIT = "36037e3"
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
        if not seal or not seal["commit"].startswith(WITNESS_COMMIT):
            raise ValueError("Original prospective witness changed")
    if any(instant(r["kickoff"]) <= instant(p["issued_utc"]) for r in p["team_forecasts"]):
        raise ValueError("Late team forecast")
    ids = [(r["event"], r["team"], r["category"]) for r in p["team_forecasts"]]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate prospective team target")
    return p, w


def current_source(tag, name, cache):
    url = f"https://api.github.com/repos/nflverse/nflverse-data/releases/tags/{tag}"
    data = json.loads(sources.read_url(url))
    (a,) = [a for a in data["assets"] if a["name"] == name]
    url = f"https://github.com/nflverse/nflverse-data/releases/download/{tag}/{name}"
    if (
        data["tag_name"] != tag
        or a["browser_download_url"] != url
        or a["state"] != "uploaded"
        or not a["digest"].startswith("sha256:")
    ):
        raise ValueError("Unexpected play grade source")
    s = dict(sha256=a["digest"][7:], bytes=a["size"], updated_at=a["updated_at"], url=url, asset_id=a["id"])
    path = cache / s["sha256"] / name
    if not path.exists():
        sources.immutable_write(path, src.check(sources.read_url(url), s))
    return s, list(csv.DictReader(io.StringIO(gzip.decompress(src.check(path.read_bytes(), s)).decode())))


def team_actuals(teamrows, plays):
    result = {}
    for r in teamrows:
        if r["season"] != "2026" or r["week"] != "13" or r["season_type"] != "REG":
            continue
        k = r["game_id"], team(r["team"])
        if k in result:
            raise ValueError("Duplicate outcome team-event")
        result[k] = {f: num(r.get(col)) for f, col in (FIELDS | EXTRA).items()}
    seen = set()
    counts = defaultdict(Counter)
    qs = defaultdict(set)
    final_marker = set()
    for r in plays:
        if r["season_type"] != "REG" or r["week"] != "13" or r["season"] != "2026":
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
    for r in new:
        key = identity(r)
        if r["actual"] is not None:
            prior[key] = r
    return [prior[k] for k in sorted(prior)]


def show(pack, rows, status, rev):
    from .environment_refresh import view
    from .release import encoded, validate_pack

    desc = "Original team points are immutable. Official full-game boxes and final PBP independently grade qualifying counts. A restricted or incomplete revision retains the last known grade. Period and player targets require reconciled individual play credits, event-complete periods, and qualified participation."
    display = rows or [
        dict(season=2026, week=13, model="play-distribution-period-v1", status=status, graded=0)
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
        2026,
        13,
    )
    meta.update(
        denominator="One frozen team, event and count target per independent outcome revision.", status=status
    )
    pack.mkdir(parents=True, exist_ok=True)
    (pack / "grades.json").write_bytes(body)
    (pack / "index.json").write_bytes(encoded(dict(schema_version=1, revision=rev, datasets=[meta])))
    validate_pack(pack / "index.json")


def run(root, cache, now=None, git_check=True):
    packet, w = load_packet(root, git_check)
    now = now or datetime.now(timezone.utc).isoformat()
    pack = root / "site/data/play_grades"
    history_folder = root / "releases/play-distribution-grades/w13"
    prior = []
    for path in sorted(history_folder.glob("*.json")):
        v = json.loads(path.read_bytes())
        if src.digest(json.dumps(v["source"], sort_keys=True).encode()) != v["revision"]:
            raise ValueError("Prior play grade revision mismatch")
        prior.append(v)
    previous = []
    for h in sorted(prior, key=lambda v: v["observed_at"]):
        previous = merge_state(previous, h["rows"])
    if instant(now) < instant(w["expected_first_kickoff"]):
        show(pack, previous, "Pregame · awaiting finals", w["sha256"])
        return "Pregame"
    batches = [
        outcome_feed.materialize(r, cache, sources.read_url)
        for r in outcome_feed.history(root / "releases/outcomes/2026/w13")
    ]
    if not any(
        g.get("state") == "post" and g.get("completed") is True for b in batches for g in b.games.values()
    ):
        show(pack, previous, "Awaiting authenticated final", w["sha256"])
        return "Awaiting final"
    # Bind two independent sources to each admitted final and select a separate outcome revision.
    ss, teams = current_source("stats_team", TEAMFILE, cache)
    ps, plays = current_source("pbp", src.PLAY, cache)
    actuals = team_actuals(teams, plays)
    revision_inputs = {
        "freeze": w["sha256"],
        "team": ss,
        "plays": ps,
        "final_sources": [b.receipt["file_revision"] for b in batches],
    }
    from .play_grade_extended import collect

    # The independent full-game box can grade primary totals before detailed charting is released.
    detailed, additional_sources = collect(root, packet, batches, cache)
    revision_inputs["credited_sources"] = additional_sources
    rev = src.digest(json.dumps(revision_inputs, sort_keys=True).encode())
    rows = []
    for r in packet["team_forecasts"]:
        k = r["category"]
        n = actuals.get((r["nflverse_game"], r["team"]), {}).get(k)
        if n is None or r["point"] is None:
            continue
        case = dict(
            espn=r["event"],
            game=r["nflverse_game"],
            team=r["team"],
            opponent=r["opponent"],
            kickoff=r["kickoff"],
        )
        if (
            event_status(case, batches, ps["updated_at"] if k == "plays" else ss["updated_at"])
            != "Qualified final"
        ):
            continue
        rows.append(
            dict(
                event=r["event"],
                team=r["team"],
                opponent=r["opponent"],
                category=k,
                point=r["point"],
                actual=n,
                error=r["point"] - n,
                season=2026,
                week=13,
                model=packet["version"],
                status="Authenticated final statistic",
                stat_revision=rev,
                graded=1,
            )
        )
    for r in detailed:
        r.update(week=13, season=2026, stat_revision=rev, status="Authenticated final statistic", graded=1)
    by = {(r["event"], r["team"], r.get("player_id", ""), r["category"], r["model"]): r for r in rows}
    for r in detailed:
        key = (r["event"], r["team"], r.get("player_id", ""), r["category"], r["model"])
        if key in by and by[key]["actual"] != r["actual"]:
            raise ValueError("Independent grading paths disagree")
        by[key] = r
    rows = [by[k] for k in sorted(by)]
    path = history_folder / (rev + ".json")
    if path.exists():
        if json.loads(path.read_bytes())["rows"] != rows:
            raise ValueError("Reopened grade changed")
    elif rows:
        sources.immutable_write(
            path,
            (
                json.dumps(
                    dict(source=revision_inputs, revision=rev, observed_at=now, rows=rows), sort_keys=True
                )
                + "\n"
            ).encode(),
        )
    merged = merge_state(previous, rows)
    show(
        pack,
        merged,
        "Qualified grades; later unverified inputs retain known observations"
        if merged
        else "Awaiting post-final source",
        rev,
    )
    return f"{len(merged)} qualified finals by target"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cache", type=Path, required=True)
    print(run(ROOT, cli.parse_args().cache))
