"""Capture and stage the first qualified weekly Section 78 confirmation for the existing Lab writer."""

import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import (
    rs_source,
    s77_forward as base,
    s77_grade as grade,
    s77_observe,
    s77_owner_refresh as github,
)
from .evaluate import instant
from .peer_identity import team
from .rs_period_ranks_roles import correct_roles
from .s77_intake import literal_projection
from .selection_policy import PICK_LIMITS, digest, encoded
from .sources import immutable_revision, immutable_write
from .s78_forward import (
    CASE_FIELDS,
    ROOT,
    freeze,
    now,
    private,
    schedule_view,
    write_issue,
)

PRODUCER = "NickNicky19/nicks-expert-nfl-picks"


def preflight(season, week, fetch=github.fetch):
    """A missing or rolled board costs only two read-only HTTP requests and never stages a weekly issue."""
    import urllib.parse

    path = "output/data/week.json"
    url = f"https://api.github.com/repos/{PRODUCER}/commits?path={urllib.parse.quote(path, safe='')}&sha=main&per_page=1"
    refs, _ = fetch(url, maximum=1_000_000)
    revision = immutable_revision(json.loads(refs)[0]["sha"])
    raw, receipt = fetch(
        f"https://raw.githubusercontent.com/{PRODUCER}/{revision}/{path}",
        maximum=32 * 1024 * 1024,
        accept="application/json",
    )
    board = json.loads(raw)
    return dict(
        requested_season=season,
        requested_week=week,
        observed_season=board["season"],
        observed_week=board["week"],
        board_revision=revision,
        board_sha256=grade.hashed(raw),
        observed_at=receipt["read_completed"],
        qualified=(season, week) == (board["season"], board["week"]),
    )


def target_facts(season, week, calendar, roster, native_schedule, board):
    bg = {str(g["id"]): g for g in board["games"]}
    if len(bg) != len(board["games"]):
        raise ValueError("Duplicate production event")
    by_team = defaultdict(list)
    for g in native_schedule:
        if g.get("week") == week:
            by_team[g["date"], team(g["away"]), team(g["home"])].append(
                str(g["game_id"])
            )
    games = []
    for r in calendar:
        if (r["season"], r["week"], r["game_type"]) != (str(season), str(week), "REG"):
            continue
        eid = str(r["espn"])
        b = bg.get(eid)
        if not b:
            continue
        h, a = team(r["home_team"]), team(r["away_team"])
        native = by_team[r["gameday"], a, h]
        if (
            len(native) != 1
            or rs_source.start_utc(r) is None
            or instant(rs_source.start_utc(r)) != instant(b["kickoff"])
            or (team(b["home"]), team(b["away"])) != (h, a)
        ):
            raise ValueError("Unqualified cross-provider event or kickoff")
        games.append(
            dict(
                event=eid,
                game=r["game_id"],
                kickoff=b["kickoff"],
                away=a,
                home=h,
                sleeper_game=native[0],
            )
        )
    if {g["event"] for g in games} != set(bg) or len(
        {g["sleeper_game"] for g in games}
    ) != len(games):
        raise ValueError("Board has a missing or duplicate native event identity")
    roster_map = defaultdict(set)
    for r in roster:
        if (
            (r["season"], r["week"], r["game_type"]) == (str(season), str(week), "REG")
            and r["sleeper_id"]
            and r["gsis_id"]
        ):
            roster_map[str(r["sleeper_id"]), team(r["team"]), r["position"]].add(
                r["gsis_id"]
            )
    if not roster_map:
        raise ValueError("Target-week role crosswalk has not arrived")
    return {"games": games}, roster_map


def seasonal_player_history(data, season):
    """Bind seasonless official period rows to their qualified REG schedule identity."""
    for row in data["period_player_games"]:
        event = row["event"]
        game = data["events"].get(event)
        if game is None or game["game_id"] != event:
            raise ValueError("Player history event is missing from the qualified schedule")
        week = int(game["week"])
        away, home = team(game["away_team"]), team(game["home_team"])
        if (
            event != f"{season}_{week:02}_{game['away_team']}_{game['home_team']}"
            or row.get("season", season) != season
            or row["week"] != week
            or (team(row["team"]), team(row["opponent"])) not in ((away, home), (home, away))
        ):
            raise ValueError("Player history and qualified schedule identities disagree")
        yield {**row, "season": season}


def terms_and_history(season, week, assets, source, source_dir, at):
    meta, inputs = base.source_files(source_dir, at, season=season, week=week)
    raw_schedule = gzip.decompress(
        (source_dir / "native-schedule.json.gz").read_bytes()
    )
    native_receipt = json.loads(
        (source_dir / "native-schedule.receipt.json").read_bytes()
    )
    if (
        grade.hashed(raw_schedule) != native_receipt["sha256"]
        or len(raw_schedule) != native_receipt["bytes"]
        or native_receipt["url"]
        != f"https://api.sleeper.com/schedule/nfl/regular/{season}"
        or instant(native_receipt["observed"]) > instant(at)
    ):
        raise ValueError("Native season schedule intake mismatched")
    board = inputs["website-board"]
    if instant(board["generated_at"]) > instant(
        meta["inputs"]["website-board"]["observed"]
    ):
        raise ValueError("Unwitnessed provider future publication")
    for name in ("espn-scoreboard", "native-regular"):
        if (
            meta["inputs"][name]["url"]
            != (
                {
                    "espn-scoreboard": f"https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?seasontype=2&week={week}&dates={season}",
                    "native-regular": s77_observe.NATIVE,
                }[name]
            )
        ):
            raise ValueError("Unregistered source origin")
    with rs_source.records(
        assets[rs_source.src.SCHEDULE][1], rs_source.src.LOCK[rs_source.src.SCHEDULE]
    ) as cal:
        with rs_source.records(
            assets[rs_source.src.ROLE][1], rs_source.src.LOCK[rs_source.src.ROLE]
        ) as ros:
            facts, roster = target_facts(
                season, week, cal, ros, json.loads(raw_schedule), board
            )
    games, excluded = base.future_games(
        facts, inputs["espn-scoreboard"], board, at, season=season, week=week
    )
    with TemporaryDirectory() as tmp:
        data = correct_roles(
            rs_source.prepare(assets, season, at, Path(tmp)), season=season
        )
    if set(data["events"]) != set(source["events"]):
        raise ValueError(
            "Historical final source membership differs from the authenticated revision"
        )
    if data.get("source_quality", {}).get("exceptions") or data.get(
        "unfinished_targets"
    ):
        raise ValueError("Official credits are unresolved in this statistical source")
    from .s78_forward_grid import write_weekly_input

    grid_source = write_weekly_input(
        data, assets, season, week, at, source, source_dir / "grid-history"
    )
    people, defenses = base.history_records(
        seasonal_player_history(data, season), {"sides": []}, season=season, week=week
    )
    cards = {}
    for p in board["players"]:
        for q in p["props"]:
            key = (
                str(p["game_id"]),
                str(p["id"]),
                team(p["team"]),
                team(p["opp"]),
                p["pos"],
                q["key"],
            )
            if key in cards:
                raise ValueError("Duplicate provider statistical target")
            cards[key] = p, q
    candidates = defaultdict(list)
    reasons = Counter()
    for g in inputs["native-regular"]:
        if g.get("sport") != "nfl":
            continue
        r, reason = base.offered(
            g,
            games,
            roster,
            meta["inputs"]["native-regular"]["observed"],
            season=season,
            week=week,
        )
        if reason:
            reasons[reason] += 1
        else:
            candidates[r["offer_id"]].append(r)
    rows = []
    for oid, versions in sorted(candidates.items()):
        if len({digest(r) for r in versions}) != 1:
            reasons["conflicting source options"] += len(versions)
            continue
        r = versions[0]
        info, scores = base.facts_at(r, "all", people, defenses, week=week)
        r["windows"] = {"all": info}
        r["decisions"] = {
            f"{model}-all": None if val is None else {"over_score": val}
            for model, val in scores.items()
        }
        card = cards.get(
            tuple(
                r[k]
                for k in ("event", "player", "team", "opponent", "role", "category")
            )
        )
        raw = None
        if card:
            p, q = card
            literal = literal_projection(p, q)
            if (
                literal is not None
                and q.get("forecast_base_source") == "provider_projection"
                and q.get("forecast_base") == literal
            ):
                gap = literal - r["line"]
                raw = {
                    "point": literal,
                    "side": "over" if gap > 0 else "under" if gap < 0 else None,
                    "rank_score": abs(gap) / PICK_LIMITS[r["category"]][0],
                }
        r["decisions"]["raw"] = raw
        rows.append(r)
    if not rows:
        raise ValueError("No original eligible two-sided future offers")
    lock = dict(
        upstream_revision=meta["revision"],
        provider_issued_at=board["generated_at"],
        canonical_outcome_source=source["revision"],
        grid_input_sha256=digest(grid_source),
        canonical_final_events=len(source["events"]),
        native_season_schedule_sha256=grade.hashed(raw_schedule),
        parent_source_lock_sha256=grade.hashed(
            (source_dir / "source-lock.json").read_bytes()
        ),
        native_offer_observed_at=meta["inputs"]["native-regular"]["observed"],
        excluded_events=excluded,
        exclusion_counts=dict(reasons),
        observed_at=max(
            [
                native_receipt["observed"],
                *[v["observed"] for v in meta["inputs"].values()],
            ],
            key=instant,
        ),
    )
    fresh = schedule_view(inputs["espn-scoreboard"], {str(r["event"]) for r in rows})
    return rows, lock, fresh, meta["inputs"]["espn-scoreboard"]


def stage_grid(target, packet, pub):
    """Freeze the wide arrays with the first weekly source. The separate public issue requires a witness."""
    from .s78_forward_grid import forecast
    from .s77_windows import digest as file_sha

    source_hash = pub["source"]["grid_input_sha256"]
    dirs = sorted(
        f.parent
        for f in target.glob("sources/*/grid-history/grid-input.json")
        if file_sha(f) == source_hash
    )
    if not dirs:
        raise ValueError("Weekly source projection is missing")
    owner_grid = target / "grid"
    prepared = owner_grid / "prepared.json"
    if prepared.exists():
        r = json.loads(prepared.read_bytes())
        if (
            r["source_sha256"] != source_hash
            or r["case_identity_sha256"] != pub["case_identity_sha256"]
            or file_sha(owner_grid / "features.npz") != r["features_sha256"]
        ):
            raise ValueError("Prepared weekly grid changed")
        return r
    if instant(now()) >= instant(pub["cohort_first_kickoff"]):
        raise ValueError("Cannot prepare original grid after kickoff")
    _, support, features = forecast(dirs[0], packet, pub, None, owner_grid)
    clock = now()
    if instant(clock) >= instant(pub["cohort_first_kickoff"]):
        raise ValueError("Weekly grid preparation missed cutoff")
    r = dict(
        source_sha256=source_hash,
        prepared_at=clock,
        source_path=dirs[0].relative_to(target).as_posix(),
        case_identity_sha256=pub["case_identity_sha256"],
        features_sha256=file_sha(features),
        support_rows=len(support),
        state="Prepared privately; distinct exploratory public issue and pregame witness pending",
    )
    immutable_write(prepared, encoded(r))
    return r


def stage(season, week, owner, public_out, cache, *, probe=preflight):
    if not (2026 <= season and 1 <= week <= 18) or (season == 2026 and week < 14):
        raise ValueError(
            "Future continuation cannot reopen an original W13 or elapsed earlier-week cohort"
        )
    owner = private(owner)
    cache = private(cache)
    if (
        public_out.resolve().is_relative_to(ROOT)
        and public_out.resolve()
        != ROOT / f"releases/section78/forward/{season}/w{week:02d}/issue.json"
    ):
        raise ValueError("Incorrect canonical public weekly issue path")
    target = owner / str(season) / f"w{week:02d}"
    with grade.locked_folder(target):
        packet_file = target / "issued.json.gz"
        if packet_file.exists():
            from .s78_forward import public_issue

            pack = json.loads(gzip.decompress(packet_file.read_bytes()))
            if (pack["season"], pack["week"]) != (season, week) or pack[
                "id"
            ] != "s78-fixed-mixture-prospective-v1":
                raise ValueError("Stored weekly issue has incompatible identity")
            pub = public_issue(pack)
            # An interrupted local write may be completed only ahead of its deadline.
            if not public_out.exists() and instant(now()) >= instant(
                pub["cohort_first_kickoff"]
            ):
                raise ValueError("Original public issue is missing after kickoff")
            immutable_write(public_out, encoded(pub))
            from .s90_forward import attach
            attach(target,pack,pub,public_out)
            return dict(
                state="Original weekly issue retained",
                exploratory_grid=stage_grid(target, pack, pub),
                eligible=pub["case_count"],
                sha256=digest(pub),
            )
        current = probe(season, week)
        if not current["qualified"]:
            return {
                "state": "Awaiting a producer board for the registered season and week",
                **current,
            }
        if season != 2026:
            return {
                "state": "Canonical official asset versions for this new season require independent qualification",
                **current,
            }
        # Each attempted snapshot has its own clock; an incomplete one never poisons the next retry.
        snapshots = target / "sources" / now().replace(":", "-")
        meta = s77_observe.collect(snapshots, season=season, week=week)
        s77_observe.capture(
            snapshots,
            "native-schedule",
            f"https://api.sleeper.com/schedule/nfl/regular/{season}",
        )
        ptr, body, source, _ = github.resolve(github.fetch)
        immutable_write(snapshots / "official-source.json", body)
        immutable_write(snapshots / "official-pointer.json", encoded(ptr))
        spec, _ = github.qualified_assets(source["assets"], cache, github.fetch)
        asof = now()
        rows, orig, games, receipt = terms_and_history(
            season, week, spec, source, snapshots, asof
        )
        # Persistence follows calculation; elapsed games cannot slip through.
        issued = now()
        packet, pub = freeze(rows, orig, games, receipt, issued, season, week)
        immutable_write(
            snapshots / "component-inputs.json.gz",
            gzip.compress(
                encoded(
                    [
                        {k: r[k] for k in CASE_FIELDS}
                        | {
                            "options": {
                                s: {"id": r["options"][s]["id"]}
                                for s in ("over", "under")
                            },
                            "windows": r["windows"],
                            "decisions": r["decisions"],
                        }
                        for r in rows
                    ]
                ),
                mtime=0,
            ),
        )
        write_issue(packet_file, public_out, packet, pub)
        from .s90_forward import attach
        attach(target,packet,pub,public_out)
        return dict(
            state="Staged; independent GitHub pregame witness required",
            exploratory_grid=stage_grid(target, packet, pub),
            eligible=pub["case_count"],
            issued_at=issued,
            sha256=digest(pub),
            upstream_revision=meta["revision"],
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--season", type=int, required=True)
    p.add_argument("--week", type=int, required=True)
    p.add_argument("--owner", type=Path, required=True)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--public", type=Path, required=True)
    args = p.parse_args()
    print(
        json.dumps(
            stage(args.season, args.week, args.owner, args.public, args.cache),
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
