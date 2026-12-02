"""Private workbook and original-program parity checks. Return only aggregate counts."""
from __future__ import annotations

from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

from .reproduce import PRIMARY, SECONDARY
from .reproduce_inputs import BOARD_REF, LOCK, PANEL_REF


def compare(expected, derived, fields, keys):
    def index(rows):
        result = {}
        for row in rows:
            key = tuple(row[k] for k in keys)
            if key in result:
                raise ValueError("duplicate parity key")
            result[key] = row
        return result
    left, right = index(expected), index(derived)
    common = sorted(left.keys() & right.keys())
    mismatches = Counter()
    maxima = {}
    for key in common:
        for field in fields:
            a, b = left[key][field], right[key][field]
            if a != b:
                mismatches[field] += 1
                if type(a) in (int, float) and type(b) in (int, float):
                    maxima[field] = max(maxima.get(field, 0), abs(a - b))
    return dict(expected=len(left), derived=len(right), matched=len(common),
                expected_only=len(left.keys() - right.keys()), derived_only=len(right.keys() - left.keys()),
                fields=fields, field_disagreements=dict(mismatches), maximum_numeric_difference=maxima)


def workbook_parity(database, tables, panel, inputs):
    uri = database.resolve().as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True)
    db.row_factory = sqlite3.Row

    def source(view, columns):
        fields = ", ".join(f'"{label}" AS "{key}"' for key, label in columns.items())
        rows = []
        for raw in db.execute(f"SELECT {fields} FROM {view}"):
            r = dict(raw)
            if r["week"] is None:
                continue
            for key in ("event", "player_id"):
                if key in r:
                    r[key] = str(int(r[key]))
            rows.append(r)
        return rows

    key = ["week", "event", "player_id", "category"]
    player = tables["rate_factors"]
    primary = [r for r in player if r["model"] == PRIMARY]
    fields = dict(week="Week", event="Game ID", player_id="Player ID", category="Category")
    shared = ["factor", "prior_games", "peer_games"]
    history = source("wb_primary_research_player_history", dict(fields, factor="Research rate factor", rank="Rank",
                     prior_games="Target prior games", peer_rows="Known peer observations", peer_games="Distinct peer games"))
    current = source("wb_primary_current_players", dict(fields, category="Stat", factor="Research factor", rank="Rank (rate research)",
                     prior_games="Target rate games", peer_games="Research distinct games", research_point="Research forecast"))
    secondary = source("wb_secondary_player_factor_history", dict(fields, factor="Rate factor (shadow)", rank="Rank (shadow)",
                       prior_games="Target rate games", peer_games="Peer distinct games", peer_rows="Peer player-games"))
    result = {
        "v0_historical_players": compare(history, [r for r in primary if r["week"] < 13], shared + ["rank", "peer_rows"], key),
        "v0_current_players": compare(current, [r for r in primary if r["week"] == 13], shared + ["rank", "research_point"], key),
        "oar_all_players": compare(secondary, [r for r in player if r["model"] == SECONDARY], shared + ["rank", "peer_rows"], key),
    }
    for model, view, cols in (
        (PRIMARY, "wb_primary_defense_ranks", dict(week="As-of week", team="Opponent", position="Position",
         category="Stat", factor="Rate index", rank="Rank (1 toughest)", peer_rows="Known usable observations", peer_games="Distinct games")),
        (SECONDARY, "wb_secondary_defense_rankings", dict(week="Forecast week", team="Defense", position="Position",
         category="Category", factor="Conditional rate index", rank="Rank (1 toughest)", peer_rows="Peer player-games", peer_games="Distinct games")),
    ):
        result[model + "_defense"] = compare(source(view, cols), [r for r in tables["adjusted_defense"] if r["model"] == model],
                                             ["factor", "rank", "peer_rows", "peer_games"], ["week", "team", "position", "category"])
    pilot = source("wb_secondary_pilot_evaluation", {"week":"Week", "player_id":"Player ID", "event":"Event ID",
                   "none":"Alpha 0", "half":"Alpha .5", "full":"Alpha 1", "pilot":"Pilot forecast",
                   "pilot_factor":"Rate factor", "native":"Known outcome", "base_state":"Base state"})
    result["oar_literal_pilot"] = compare([r for r in pilot if r["base_state"] == "ok"], [r for r in panel if r["category"] == "pass_yd"],
                                          ["none", "half", "full", "pilot", "pilot_factor", "native"], key[:3])
    study_cells = [dict(r) for r in db.execute("select * from wb_primary_model_validation")
                   if r["Scope"] == "Native-only outcomes; exposed diagnostic"]
    cells = {(r["Week"] if isinstance(r["Week"], (int, float)) else None, r["Stat"]): r for r in study_cells}
    deviations = []
    checked = 0
    for score in tables["accuracy"]:
        if not score["cohort"].startswith("v0"):
            continue
        stored = cells[(score["week"], score["category"])]
        label = {"none":"No extra", "half":"Half", "full":"Classic", "v0":"Rate candidate"}[score["arm"]]
        for metric in ("mae", "rmse"):
            checked += 1
            replay, saved = score[metric], stored[label + " " + metric.upper()]
            half_unit = .0005 if score["week"] is None else .00005
            if abs(replay-saved) > half_unit + 1e-11:
                deviations.append(dict(week=score["week"], category=score["category"], arm=score["arm"],
                                       metric=metric, recomputed=replay, saved=saved))
    result["v0_scored_diagnostic"] = dict(rounded_metric_cells_checked=checked,
                                          beyond_displayed_rounding=deviations)
    result["same_event_row_order_diagnostic"] = investigate_primary_history(inputs, history)
    db.close()
    return result


def handoff_parity(inputs, original, tables):
    dependency_hash = hashlib.sha256(original.read_bytes()).hexdigest()
    if dependency_hash != json.loads(LOCK.read_text())["supplied_v0_script_sha256"]:
        raise ValueError("original v0 reference does not match the inspected, locked script")
    root = inputs.cache / BOARD_REF
    board = inputs.read(BOARD_REF, "week.json")
    manifest = root / board["history_admission"]["feature_input"]["path"]
    panel = inputs.path(inputs.record(PANEL_REF, "W09_POINTS.json")).parent
    key = ["week", "event", "player_id", "category"]
    with tempfile.TemporaryDirectory() as work:
        out = Path(work) / "rerun"
        subprocess.run([sys.executable, "-I", str(original.resolve()), "--repo", str(root), "--manifest", str(manifest),
                        "--panel-root", str(panel), "--output", str(out)], check=True, capture_output=True)
        saved = []
        for name in ("research_player_history.csv", "current_research.csv"):
            with (out / name).open() as f:
                for row in csv.DictReader(f):
                    saved.append(dict(week=int(row["week"]), event=row["game"], player_id=row["player_id"], category=row["category"],
                                      factor=float(row["factor"]) if row["factor"] else None, rank=int(row["rank"]) if row["rank"] else None,
                                      peer_rows=int(row["peer_known"]), peer_games=int(row["distinct_games"]),
                                      prior_games=int(row["target_prior_games"])))
        result = compare(saved, [r for r in tables["rate_factors"] if r["model"] == PRIMARY],
                         ["factor", "rank", "peer_rows", "peer_games", "prior_games"], key)
        with (out / "native_diagnostic_summary.csv").open() as f:
            ref = {r["category"]: r for r in csv.DictReader(f)}
        metrics = [r for r in tables["accuracy"] if r["week"] is None and r["cohort"].startswith("v0")]
        errors = 0
        for row in metrics:
            original_row = ref[row["category"]]
            arm = {"v0": "candidate", "full": "classic"}.get(row["arm"], row["arm"])
            errors += any(abs(float(original_row[arm + "_" + metric])-row[metric]) > 1e-10 for metric in ("mae", "rmse"))
        result.update(aggregate_metric_rows=len(metrics), aggregate_metric_disagreements=errors, script_sha256=dependency_hash)
    return result


def investigate_primary_history(inputs, expected):
    """Forensic replay of workbook row ordering. Do not export as a predictor.

    Construct the same-week peers in a separate state. After auditing each
    workbook row, expose only peers belonging to that just-processed player.
    This deliberate same-event information leak tests the workbook discrepancy.
    """
    from collections import defaultdict
    from copy import deepcopy

    from .reproduce import rank
    from .reproduce_rates import POSITION_CATEGORIES, RateDiagnostic, observations

    state = RateDiagnostic(PRIMARY)
    rebuilt = []
    for week in range(1, 13):
        rows = observations(inputs.read(BOARD_REF, f"2026_w{week:02}.json"), 2026, week)
        end = deepcopy(state)
        end.learn_week(week, rows)
        additions = defaultdict(list)
        for group, peers in end.peers.items():
            for peer in peers[len(state.peers[group]):]:
                additions[peer.event, peer.player].append((group, peer))
        for row in rows:
            for category in POSITION_CATEGORIES[row.position]:
                estimate = state.player(row, category)
                rebuilt.append(dict(week=week, event=row.event, player_id=row.player, category=category,
                                    model=PRIMARY, position=row.position, factor=estimate.factor,
                                    peer_rows=estimate.peer_rows, peer_games=estimate.peer_games, prior_games=estimate.prior_games))
            for group, peer in additions[row.event, row.player]:
                state.peers[group].append(peer)
        state = end
    rank(rebuilt)
    return compare(expected, rebuilt, ["factor", "rank", "peer_rows", "peer_games", "prior_games"],
                   ["week", "event", "player_id", "category"])
