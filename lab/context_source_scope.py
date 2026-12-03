"""Reconstruct the registered OL source diagnostic and context qualification on locked evidence."""

import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime, time, timedelta
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from .environment_db import franchise
from .environment_io import encoded, sealed, sha
from .external import file_sha, open_readonly
from .external_store import verify_file
from .context_source_scope_exposure import line_snapshots, study
from .context_source_scope_participation import personnel_vs_dropback
from .context_source_scope_coverage import source_facts, offensive_line
from .context_source_scope_projection import project

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports/audit4"
TEAMS = {"DAL": "Cowboys", "IND": "Colts", "MIA": "Dolphins", "HOU": "Texans", "NYG": "Giants"}


def cutoff(g):
    eastern = datetime.fromisoformat(g["kickoff"]).astimezone(ZoneInfo("America/Chicago"))
    wed = eastern.date() - timedelta(days=(eastern.weekday() - 2) % 7)
    return (
        datetime.combine(wed, time(8, 30), ZoneInfo("America/Chicago"))
        .astimezone(ZoneInfo("UTC"))
        .isoformat()
    )


def game_rows(history):
    rows = {
        r["game_id"]: dict(r, home=franchise(r["home"]), away=franchise(r["away"]), cutoff=cutoff(r))
        for r in history.execute("SELECT * FROM games WHERE season=2026 AND week<=13")
    }
    if any(r["cutoff"] >= r["kickoff"] for r in rows.values()):
        raise ValueError("A cutoff is after kickoff")
    return rows


def reported_roof(text, g):
    pattern = rf"^====Week {g['week']}: [^\n]*====\s*$(.*?)(?=^====Week |^===?[^=]|\Z)"
    m = re.search(pattern, text, re.MULTILINE | re.DOTALL)
    if not m:
        return None
    section = m.group(1)
    if not all(name in section for name in (TEAMS[g["away"]], TEAMS[g["home"]])):
        raise ValueError("Article section team conflict")
    row = re.search(r"^\|weather=(.*)$", section, re.MULTILINE)
    if not row:
        return None
    words = re.sub(r"[\[\]]", "", row.group(1)).lower()
    verdict = re.findall(r"retractable roof (open|closed)\b", words)
    return verdict[0] if len(set(verdict)) == 1 else None


def roof_groups(cache, games):
    manifest = json.loads((REPORT / "context-qualification-roof-sources.json").read_bytes())
    versions = {}
    revs = {}
    for name, s in manifest["files"].items():
        p = cache / name
        verify_file(p, s)
        rev = json.loads(p.read_bytes())["query"]["pages"][0]["revisions"][0]
        if (
            rev["revid"] != s["revision"]
            or rev["timestamp"] != s["source_updated"]
            or (s["as_of"] and rev["timestamp"] > s["as_of"])
        ):
            raise ValueError("Wikipedia revision is later than requested source cut")
        versions[s["game"], s["which"]] = rev["slots"]["main"]["content"]
        revs[s["game"], s["which"]] = rev["revid"]
    cases = []
    for e, expected in manifest["status_states"].items():
        g = games[e]
        status = reported_roof(versions["complete", "retained"], g)
        if status != expected:
            raise ValueError("Event-specific recorded roof disagrees with primary reference")
        press = manifest.get("pregame_press_receipts", {}).get(e)
        before_wed = before_kickoff = False
        if press:
            published = datetime.fromisoformat(press["reported_published"])
            before_wed = published < datetime.fromisoformat(g["cutoff"])
            before_kickoff = published < datetime.fromisoformat(g["kickoff"])
        cases.append(
            dict(
                game=e,
                provider_reported_pregame_plan=press["reported_intended_state"] if press else None,
                press_reported_published=press["reported_published"] if press else None,
                press_claim_before_wednesday=before_wed,
                press_claim_before_kickoff=before_kickoff,
                stadium=g["stadium_id"],
                source_schedule_roof=g["schedule_roof"],
                game_reported_state=status,
                wed_revision=revs[e, "wednesday"],
                wed_source_state=reported_roof(versions[e, "wednesday"], g),
                pregame_revision=revs[e, "prior_to_kickoff"],
                pregame_source_state=reported_roof(versions[e, "prior_to_kickoff"], g),
                gamebook=manifest["primary_references"][e],
                fully_observed_field_exposure=None,
            )
        )
    return dict(
        eligible_games=len(cases),
        wednesday_article_reported=sum(r["wed_source_state"] is not None for r in cases),
        before_kickoff_article_reported=sum(r["pregame_source_state"] is not None for r in cases),
        publisher_timestamp_before_wednesday=sum(r["press_claim_before_wednesday"] for r in cases),
        publisher_timestamp_before_kickoff=sum(r["press_claim_before_kickoff"] for r in cases),
        postgame_bound_states=len(cases),
        historical_lab_pregame_captures=0,
        open=sum(r["game_reported_state"] == "open" for r in cases),
        closed=sum(r["game_reported_state"] == "closed" for r in cases),
        cases=cases,
    )


def execute(external, history_db, audit3, cache, receipt, scope_db=None, materialize=False):
    lock = json.loads((REPORT / "context-qualification-inputs.json").read_bytes())
    cache.mkdir(parents=True, exist_ok=True)
    actual = {
        "provider": audit3 / "result/provider_cases.json",
        "periods": audit3 / "result/period_player_games.json",
        "pbp25": audit3 / "field-sources/play_by_play_2025.csv.gz",
        "history": history_db,
        **{n: external / n for n in lock["external_assets"]},
        "registration": REPORT / "context-qualification-registration.json",
    }
    for key, path in actual.items():
        if file_sha(path) != lock["hashes"][key]:
            raise ValueError("Input differs from context-study lock: " + key)
    with closing(open_readonly(history_db)) as hist:
        all_games = game_rows(hist)
        current = {k: v for k, v in all_games.items() if v["week"] <= 12}
        projection = scope_db or cache / "context-scope.sqlite"
        if materialize or not projection.exists():
            project(external / "registered-v1.sqlite", projection, all_games)
        expected = lock["projection_sha256"]
        if file_sha(projection) != expected:
            raise ValueError("Invalid minimal external projection")
        with closing(open_readonly(projection)) as db:
            periods = json.loads(actual["periods"].read_bytes())
            provider = json.loads(actual["provider"].read_bytes())
            profiles, pressure, snaps = source_facts(db, external, periods, current)
            line_state = line_snapshots(db, current)
            line = offensive_line(db, hist, all_games, snaps, line_state)
            cases, diag = study(provider, current, line_state)
        part = personnel_vs_dropback(actual["pbp25"], external / "pbp_participation_2025.csv")
        roof = roof_groups(cache, all_games)
    sealed(cache / "ol-control-cases.json", encoded(cases))
    result = dict(
        version="context-qualification-audit4-v1",
        source_lock_sha256=file_sha(REPORT / "context-qualification-inputs.json"),
        prereg_sha256=lock["hashes"]["registration"],
        private_case_sha256=sha(encoded(cases)),
        source_projection_sha256=expected,
        current_completed_games=len(current),
        current_team_games=2 * len(current),
        independent_skill_player_games=len(periods),
        metrics=profiles,
        defender_hits=pressure,
        offensive_line=line,
        participation_2025=part,
        participation_2026={
            "same_definition_eligible_dropbacks": pressure["matching_2026_dropback_definition"],
            "named_receiver_targets": pressure["matching_2026_named_receiver_targets"],
            "eligible_completed_games": len(current),
            "full_participation_release_games": 0,
            "qualified_player_routes": 0,
            "qualified_YPRR": 0,
            "man_zone_game_plays": 0,
            "X_Z_slot_alignments": 0,
            "coverage_assignments": 0,
        },
        roof=roof,
        provider_ol_continuity=diag,
        top_five_team_game_qualification=dict(Counter(s for players, s in line_state.values())),
        prospective_forecasts=0,
        promotions=0,
    )
    sealed(receipt, encoded(result))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("external", "history-db", "audit3", "cache", "receipt"):
        parser.add_argument("--" + flag, type=Path, required=True)
    parser.add_argument("--scope-db", type=Path)
    parser.add_argument("--materialize", action="store_true")
    a = parser.parse_args()
    execute(a.external, a.history_db, a.audit3, a.cache, a.receipt, a.scope_db, a.materialize)


if __name__ == "__main__":
    main()
