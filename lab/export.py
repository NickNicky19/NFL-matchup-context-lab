"""Build partitioned, allowlisted research tables from an offline, verified source revision."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path

from .export_history import (
    DENOMINATORS, SKILL_POSITIONS, event_map, game_rows, identify, normalized,
    number, rank, summarize_history, timestamp,
)
from .export_personnel import summarize_personnel
from .sources import BOARD_BLOB, BOARD_PATH, PIN, REPO, checked_payload, immutable_revision, selected

MODEL = "sleeper-matchup-classic-verified-history-v3"
CATEGORY_SET = set(DENOMINATORS) | {"anytime_td", "fpts"}
BASE = f"https://github.com/{REPO}"
# Titles and columns are explicit. Free text from feeds, odds quotes and raw provider rows cannot pass through.
TABLES = {
    "players": ("Player matchup rankings",
                "Season/week board snapshot. Within a position and category, rank 1 means the lowest Classic multiplier, except interceptions where higher means more pressure. The point and peer count are the source’s published outputs. A neutral multiplier may reflect inadequate evidence.",
                "rank player position team opponent category factor point peer_games base_source status season week event player_id model"),
    "td_events": ("Anytime touchdown event estimates",
                  "The published Website event output is 1 − exp(−max(expected rushing and receiving touchdowns, 0)), rounded to three decimals. Its action and calibration at individual sportsbook offers remain unestablished. Missing projections stay missing.",
                  "player team opponent position category event_estimate status model season week event player_id"),
    "history": ("Player game histories",
                "QB, RB, WR and TE native observations. Known opportunities and derived yards per attempt, carry or target describe the played game. Empty cells retain missing fields. A low snap share alone cannot establish injury or a DNP.",
                "player team opponent position week snap_share pass_opportunities pass_yd_rate rush_opportunities rush_yd_rate receiving_opportunities rec_yd_rate participation status event player_id season"),
    "defense": ("Defensive production allowed",
                "Earlier completed weeks, positive participation evidence only. Raw mean uses player-games with a known outcome. Rate pools known outcomes with a positive matched denominator. Counts expose incomplete samples. Rank 1 is lowest allowed except interceptions, where highest indicates more interception pressure.",
                "team position category rank allowed_mean rate_rank per_opportunity denominator opportunities paired known_outcomes appearances status season week"),
    "offense": ("Team scoring rankings",
                "Earlier completed games. Rank 1 scores the most points or allows the fewest, including team defense and special teams scores. Allowed residual averages opponent points minus its own scoring mean entering that game, requiring three earlier games for that opponent. The difference is descriptive.",
                "team offense_rank points_for defense_rank points_allowed games allowed_residual opponent_baselines status season week"),
    "factors": ("Archived matchup factors",
                "Retained weekly numerical factors and published points. The archive timestamp belongs to the file. A per-player forecast origin and model version require separate evidence. Historical W1–3 originals are unavailable at the checkpoint. Chart-PPR lacks a certified settlement contract.",
                "player position team opponent category factor point late model saved_at status season week event player_id"),
    "workload": ("Board workload coverage",
                 "The Website’s reported snap share uses its own eligible and known game window. A missing share or reduced workload does not settle an offer or establish restricted status. Position, roster and role may change.",
                 "player team opponent position snap_share known_games eligible_games status season week event player_id"),
    "injuries": ("Injury and availability observations",
                 "Source-reported statuses and report timestamps on this board. Timelines record when the Website observed a status. Repeated observations do not establish a new injury. No injury coefficient or clinical diagnosis is inferred.",
                 "player team opponent position board_status report_status reported_at timeline_observations status season week event player_id"),
    "injury_revisions": ("Injury status revisions",
                         "Initial observed status and subsequent status changes in each source player timeline. The event is the player's game on this board. Earlier statuses are historical observations for the player, with no attribution to a prior game, medical cause or official inactives list.",
                         "player team opponent position observed_at source_status status season week event player_id"),
    "personnel": ("Team personnel coverage",
                  "Each nominal depth-chart slot includes the first listed player's reported status where identified. Counts are slot entries. A player can appear in multiple slots. Matching requires the same team and player ID; absent reports remain unknown. Formations are roster labels and do not prove on-field deployment.",
                  "team context_type position slot formation listed with_id matched reported flagged first_listed_status status season week"),
    "games": ("Games and designated teams",
              "Team and opponent designate the listed home and away sides, including neutral-site games. Final points come from retained weekly results. Kickoffs use UTC.",
              "team opponent venue kickoff home_points away_points status event season week"),
    "offers": ("Offer coverage",
               "Distinct exact full-game source-reported offers, grouped by book, category and event. The primary board can carry a second Sleeper quote. Model-created lines are excluded. Exact quotes and prices stay in the source. A source listing alone cannot authenticate settlement, action or calibration.",
               "team opponent event category book offers players qualified_probabilities status season week"),
    "coverage": ("Category evidence coverage",
                 "Current board counts. A numerical record requires both a finite published factor and adjusted point. Anytime TD needs an event model. Exact inherited chart-PPR requires verified components. Qualified probabilities count only reviewed calibrated products.",
                 "category numerical_forecasts board_rows offers qualified_probabilities status season week"),
    "sources": ("Source versions",
                "Git object identity and SHA-256 of each consumed Website artifact. Collection retains the private source bytes outside the public research export.",
                "source_path git_blob sha256 bytes source_url status"),
}
LABELS = {
    "rank": "Rank", "point": "Published point", "factor": "Classic factor",
    "peer_games": "Peer player-games", "event": "Event ID", "week": "Week",
    "snap_share": "Snap share (0–1)", "pass_yd_rate": "Yards / pass attempt",
    "rush_yd_rate": "Yards / carry", "rec_yd_rate": "Yards / target", "pass_opportunities": "Pass attempts",
    "rush_opportunities": "Rush attempts", "receiving_opportunities": "Targets",
    "allowed_mean": "Mean allowed / known player-game", "per_opportunity": "Allowed / opportunity",
    "rate_rank": "Rate rank", "known_outcomes": "Known outcomes", "paired": "Paired player-games",
    "allowed_residual": "Opponent scoring residual", "points_allowed": "Points allowed / game",
    "points_for": "Points for / game", "opponent_baselines": "Games with opponent baseline",
    "late": "Source late flag", "saved_at": "Archive time UTC", "reported_at": "Report time UTC",
    "qualified_probabilities": "Qualified probabilities", "model": "Source model",
    "slot": "Slot occurrence", "matched": "Board ID matches", "reported": "Entries with status",
    "flagged": "Questionable / more restricted", "listed": "Listed entries", "with_id": "Entries with IDs",
    "observed_at": "Observed UTC", "first_listed_status": "First-listed status",
    "player_id": "Sleeper ID", "source_url": "Pinned source",
}
BASE_SOURCES = {"provider_projection", "qualified_history_average"}


def encoded(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode()


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


class Snapshot:
    def __init__(self, cache, revision):
        self.revision = immutable_revision(revision)
        self.root = Path(cache) / revision
        manifest = json.loads((self.root / "sources.json").read_bytes())
        if manifest["source_repository"] != REPO or manifest["revision"] != revision:
            raise ValueError("Unexpected Website provenance")
        self.files = {r["path"]: r for r in manifest["files"]}
        if len(self.files) != len(manifest["files"]):
            raise ValueError("Duplicate source path")
        if not all(selected(path) for path in self.files):
            raise ValueError("Artifact outside the approved source scope")
        self.source_url = f"{BASE}/blob/{revision}"

    def verify_manifest(self):
        commit = json.loads((self.root / "commit.json").read_bytes())
        tree = json.loads((self.root / f"tree-{commit['tree']}.json").read_bytes())
        if commit["revision"] != self.revision or tree.get("truncated") or tree["sha"] != commit["tree"]:
            raise ValueError("Cached tree and revision do not match")
        expected = {r["path"]: r["sha"] for r in tree["tree"] if r["type"] == "blob" and selected(r["path"])}
        if expected != {path: r["git_blob"] for path, r in self.files.items()}:
            raise ValueError("Cache receipt differs from the pinned source tree")
        for path in self.files:
            self.payload(path)
        return commit

    def payload(self, path):
        record = self.files[path]
        data = checked_payload(self.root, path, record["git_blob"])
        if sha256(data) != record["sha256"] or len(data) != record["bytes"]:
            raise ValueError(f"Input digest mismatch in {path}")
        return data

    def json(self, path):
        return json.loads(self.payload(path))


class Tables:
    def __init__(self, out, snap, board):
        self.out = Path(out)
        self.season = board["season"]
        self.week = board["week"]
        self.revision = snap.revision
        self.base_url = snap.source_url
        self.issued = board["generated_at"]
        self.datasets = {}
        if self.out.exists() and any(self.out.iterdir()):
            raise ValueError("Use an empty staging directory for a complete research export")
        self.out.mkdir(parents=True, exist_ok=True)

    def add(self, dataset, week, rows, *, source_path=None):
        title, description, keys = TABLES[dataset]
        source_path = source_path or BOARD_PATH
        source_url = (self.base_url if Path(source_path).suffix else self.base_url.replace("/blob/", "/tree/")) + "/" + source_path
        if dataset not in self.datasets:
            self.datasets[dataset] = {
                "id": dataset, "title": title, "description": description,
                "columns": [{"key": k, "label": LABELS.get(k, k.replace("_", " ").capitalize())} for k in keys.split()],
                "source_url": source_url,
                "status": "Research", "row_count": 0, "partitions": [],
            }
        meta = self.datasets[dataset]
        for row in rows:
            if set(row) != set(keys.split()):
                raise ValueError(f"Allowlist mismatch in {dataset}: {set(row) ^ set(keys.split())}")
        data = encoded(rows)
        path = f"{dataset}/{self.season}-w{week:02d}.json"
        dest = self.out / path
        if dest.exists():
            raise ValueError(f"Duplicate output partition {path}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        meta["partitions"].append({
            "path": path, "season": self.season, "week": week, "rows": len(rows), "sha256": sha256(data),
            "source_url": source_url,
        })
        meta["row_count"] += len(rows)


def validate(board, teams, meta, snap):
    if type(board["week"]) is not int or not 1 <= board["week"] <= 18:
        raise ValueError("Unsupported board week")
    if type(board["season"]) is not int or board["season"] < 2000:
        raise ValueError("Unsupported season")
    for artifact in (teams, meta):
        if any(artifact[key] != board[key] for key in ("season", "week", "generated_at")):
            raise ValueError("Mixed source board clocks, seasons or weeks")
    if len(teams["teams"]) != 32 or not board["games"] or not board["players"]:
        raise ValueError("Missing team, game or player coverage")
    for g in board["games"]:
        if not {normalized(g["home"]), normalized(g["away"])} <= set(teams["teams"]):
            raise ValueError("Game refers to franchise outside the team registry")
    if board["execution_model"].get("model") != MODEL or set(board["categories"]) != CATEGORY_SET:
        raise ValueError("Unreviewed Website model or category contract")
    if snap.revision == PIN and snap.files[BOARD_PATH]["git_blob"] != BOARD_BLOB:
        raise ValueError("Pinned board blob mismatch")
    if timestamp(board["history_admission"]["forecast_cutoff_utc"]) > timestamp(board["generated_at"]):
        raise ValueError("Forecast cutoff is later than issuance")
    if board["execution_model"].get("matchup_strength") != 1:
        raise ValueError("Unexpected source adjustment strength")
    if board["execution_model"]["engine_sha256"].get("pull/matchup.py") != "9c986ed1a96f0cc805a14a1778ad9c33f4b679367928236f0ba7b8a368da1118":
        raise ValueError("Upstream matchup code changed; review attribution before release")


def exact_offers(prop):
    """De-duplicate repeated primary/secondary presentations within source book + threshold."""
    records = set()
    primary = prop.get("line_from")
    if primary in {"dk", "sleeper"} and number(prop.get("line")):
        records.add((primary, prop["line"]))
    secondary = prop.get("sleeper") or {}
    if number(secondary.get("line")):
        records.add(("sleeper", secondary["line"]))
    return records


def build_current(snap, board, tables):
    season, week, issued = board["season"], board["week"], timestamp(board["generated_at"])
    games = event_map(board["games"])
    players, workload, injuries, td_events = [], [], [], []
    offers = defaultdict(list)
    props_by_category, numerical, offer_counts = Counter(), Counter(), Counter()
    seen, player_keys = set(), set()
    for p in board["players"]:
        ident = identify(p, games, season, week)
        event = ident["event"]
        player_key = (event, ident["player_id"])
        if player_key in player_keys:
            raise ValueError(f"Duplicate board player-event {player_key}")
        player_keys.add(player_key)
        if p.get("reference_model") != MODEL:
            raise ValueError("Mixed player/model origins on the board")
        if p["pos"] != "DEF":
            report = p.get("inj_report") or {}
            clock = report.get("date")
            if clock and timestamp(clock) > issued:
                raise ValueError("Injury report timestamp is later than the board")
            injuries.append({**ident, "board_status": p.get("injury"), "report_status": report.get("status"),
                             "reported_at": clock, "timeline_observations": len(p.get("inj_timeline") or []),
                             "status": "Source reported" if p.get("injury") or report.get("status") else "Missing"})
        if p["pos"] not in SKILL_POSITIONS:
            continue
        share = p.get("snap_share")
        evidence = p.get("snap_share_evidence") or {}
        if share is not None and (not number(share) or not 0 <= share <= 1):
            raise ValueError("Invalid reported snap share")
        workload.append({**ident, "snap_share": share, "known_games": evidence.get("known_games"),
                         "eligible_games": evidence.get("eligible_games"),
                         "status": "Source reported" if share is not None else "Missing"})
        for prop in p["props"]:
            category = prop["key"]
            key = (*player_key, category)
            if key in seen or category not in CATEGORY_SET:
                raise ValueError(f"Unexpected current player-category identity {key}")
            seen.add(key)
            props_by_category[category] += 1
            for book, _ in sorted(exact_offers(prop)):
                offers[ident["team"], ident["opponent"], event, category, book].append(ident["player_id"])
                offer_counts[category] += 1
            if category == "anytime_td":
                estimate, expected = prop.get("td_chance"), prop.get("proj")
                if number(expected):
                    if estimate != round(1 - math.exp(-max(expected, 0)), 3):
                        raise ValueError("Producer TD event estimate differs from its declared law")
                elif estimate is not None:
                    raise ValueError("Event estimate lacks a finite event count")
                td_events.append({**ident, "category": category, "event_estimate": estimate, "model": MODEL,
                                  "status": "Published event estimate" if estimate is not None else "Missing"})
            factor, point = prop.get("mf"), prop.get("adj")
            if factor is None and point is None:
                continue
            if (category not in DENOMINATORS or not number(factor) or not number(point)
                    or not number(prop.get("forecast_base")) or prop.get("forecast_base_source") not in BASE_SOURCES):
                raise ValueError(f"Unsupported numerical product {key}")
            pregame = issued < timestamp(games[event]["kickoff"]) and games[event].get("state") == "pre"
            origin = "Published" if pregame else "Later-retained board"
            players.append({**ident, "category": category, "factor": factor, "point": point,
                            "model": MODEL, "peer_games": prop.get("mf_n"), "base_source": prop["forecast_base_source"],
                            "status": origin})
            numerical[category] += 1
    if not players:
        raise ValueError("Empty numerical player board")
    rank(players, ("position", "category"), "factor", "rank", descending=lambda row: row["category"] == "pass_int")
    players.sort(key=lambda r: (r["category"], r["position"], r["rank"], r["player_id"]))
    tables.add("players", week, players)
    tables.add("td_events", week, td_events)
    tables.add("games", week, game_rows(games, season, week))
    tables.add("workload", week, workload)
    tables.add("injuries", week, injuries)
    rows = []
    for (team, opp, event, cat, book), ids in sorted(offers.items()):
        rows.append({"season": season, "week": week, "team": team, "opponent": opp, "event": event,
                     "category": cat, "book": book, "offers": len(ids), "players": len(set(ids)),
                     "qualified_probabilities": 0, "status": "Uncalibrated"})
    tables.add("offers", week, rows)
    rows = []
    for cat in sorted(CATEGORY_SET):
        status = ("See TD event estimates" if cat == "anytime_td" else "Scoring contract unresolved" if cat == "fpts"
                  else "Published" if numerical[cat] else "Missing")
        rows.append({"season": season, "week": week, "category": cat, "numerical_forecasts": numerical[cat],
                     "board_rows": props_by_category[cat], "offers": offer_counts[cat], "qualified_probabilities": 0,
                     "status": status})
    tables.add("coverage", week, rows)
    return {"numerical_forecasts": len(players), "current_offers": sum(offer_counts.values()),
            "published_td_events": sum(r["event_estimate"] is not None for r in td_events),
            "qualified_probabilities": 0, "num_teams": 32, "board_player_entries": len(player_keys),
            "forecast_cutoff_utc": board["history_admission"]["forecast_cutoff_utc"]}


def build_archives(snap, tables, season, current_week):
    unavailable, unsupported_ppr, retained = [], 0, 0
    for week in range(1, current_week):
        path = f"output/data/archive/{season}_w{week:02d}.json"
        if path not in snap.files:
            unavailable.append(week)
            continue
        body = snap.json(path)
        if body["season"] != season or body["week"] != week:
            raise ValueError(f"Archive clock or season mismatch: {path}")
        games = event_map(body["games"])
        timestamp(body["saved_at"])
        rows, seen = [], set()
        for p in body["players"]:
            if p["pos"] not in SKILL_POSITIONS:
                continue
            ident = identify(p, games, season, week)
            for q in p["props"]:
                if not number(q.get("mf")):
                    continue
                cat = q["key"]
                if cat == "fpts":
                    unsupported_ppr += 1
                    continue
                if cat not in DENOMINATORS or not number(q.get("adj")):
                    raise ValueError("Unexpected historical numerical contract")
                key = (ident["event"], ident["player_id"], cat)
                if key in seen:
                    raise ValueError(f"Duplicate archived factor {key}")
                seen.add(key)
                rows.append({**ident, "category": cat, "factor": q["mf"], "point": q["adj"],
                             "model": q.get("reference_model") or p.get("reference_model") or "Unknown",
                             "late": p.get("late"), "saved_at": body["saved_at"], "status": "Retained archive"})
        tables.add("factors", week, rows, source_path=path)
        retained += len(rows)
    return {"missing_archive_weeks": unavailable, "retained_archived_factors": retained,
            "archived_ppr_contract_unresolved": unsupported_ppr}


def build(cache, revision, out):
    snap = Snapshot(cache, revision)
    commit = snap.verify_manifest()
    board, teams, meta = [snap.json(p) for p in (BOARD_PATH, "output/data/teams.json", "output/data/meta.json")]
    validate(board, teams, meta, snap)
    season, week = board["season"], board["week"]
    tables = Tables(out, snap, board)
    summary = build_current(snap, board, tables)
    summary.update(summarize_personnel(board, teams, tables))
    weekly = {}
    for w in range(1, week):
        path = f"output/data/weeks/{season}_w{w:02d}.json"
        body = snap.json(path)
        if body["season"] != season or body["week"] != w:
            raise ValueError(f"Mislabeled weekly input {path}")
        weekly[w] = body

    def emit(dataset, w, rows):
        if dataset in {"history", "games"}:
            source = f"output/data/weeks/{season}_w{w:02d}.json"
        else:
            source = "output/data/weeks"
        tables.add(dataset, w, rows, source_path=source)

    summary["retained_player_games"] = summarize_history(set(teams["teams"]), weekly, season, week, emit)
    summary.update(build_archives(snap, tables, season, week))
    tables.add("sources", week, [
        {"source_path": path, "git_blob": record["git_blob"], "sha256": record["sha256"], "bytes": record["bytes"],
         "source_url": f"{snap.source_url}/{path}", "status": "Hash verified"}
        for path, record in sorted(snap.files.items())
    ])
    manifest = {
        "schema_version": 1, "revision": revision, "source_url": f"{snap.source_url}/{BOARD_PATH}",
        "upstream_committed_at": commit["committed_at"], "source_tree": commit["tree"],
        "board_blob": snap.files[BOARD_PATH]["git_blob"], "season": season, "week": week,
        "as_of": board["generated_at"], "summary": summary, "player_id_namespace": "Sleeper",
        "datasets": [tables.datasets[k] for k in TABLES if k in tables.datasets],
    }
    (tables.out / "manifest.json").write_bytes(encoded(manifest))
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--revision", type=immutable_revision, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = build(args.cache, args.revision, args.out)
    print(json.dumps(result["summary"], sort_keys=True))
