"""Build source-reported status transitions and depth-slot coverage at one board vintage."""
from collections import defaultdict

from .export_history import event_map, identify, normalized, timestamp


def status_transitions(timeline, as_of):
    by_instant = {}
    for item in timeline:
        instant = timestamp(item["t"])
        if instant > as_of:
            raise ValueError("Timeline observation later than board")
        value = item.get("status")
        if instant in by_instant and by_instant[instant] != value:
            raise ValueError("Conflicting player status at the same instant")
        by_instant[instant] = value
    previous = object()
    for instant, value in sorted(by_instant.items()):
        if value != previous:
            yield instant.isoformat(), value
            previous = value


def summarize_personnel(board, team_data, tables):
    week, season = board["week"], board["season"]
    games = event_map(board["games"])
    as_of = timestamp(board["generated_at"])
    status_rows = []
    bindings = {}
    for p in board["players"]:
        if p.get("pos") == "DEF":
            continue
        ident = identify(p, games, season, week)
        binding = ident["team"], ident["player_id"]
        if binding in bindings:
            raise ValueError(f"Ambiguous board identity within team: {binding}")
        bindings[binding] = p
        for observed, status in status_transitions(p.get("inj_timeline") or [], as_of):
            status_rows.append({**ident, "observed_at": observed, "source_status": status,
                                "status": "Source reported" if status else "Missing"})
    tables.add("injury_revisions", week, status_rows)
    # Distinct depth-chart entries preserve repeated nominal WR slots and separate formations.
    # Names without IDs are never joined to a board by display label.
    rows = []
    for team, facts in sorted(team_data["teams"].items()):
        for unit in facts["depth"]:
            within = defaultdict(int)
            for slot in unit["rows"]:
                role = slot["slot"]
                within[role] += 1
                with_id = matched = reported = adverse = 0
                starter = "Unresolved"
                for depth, member in enumerate(slot["players"], 1):
                    pid = member.get("id")
                    if pid is None:
                        continue
                    with_id += 1
                    board_member = bindings.get((normalized(team), str(pid)))
                    if board_member is None:
                        continue
                    matched += 1
                    report_status = (board_member.get("inj_report") or {}).get("status")
                    board_status = board_member.get("injury")
                    if report_status or board_status:
                        reported += 1
                        adverse += int(any(v in {"IR", "Injured Reserve", "Out", "Doubtful", "PUP", "Questionable"}
                                           for v in (report_status, board_status)))
                        if depth == 1:
                            starter = f"Board: {board_status or 'unknown'} / report: {report_status or 'unknown'}"
                rows.append({"season": season, "week": week, "team": normalized(team),
                             "context_type": unit["kind"], "formation": unit["formation"], "position": role,
                             "slot": within[role], "listed": len(slot["players"]), "with_id": with_id,
                             "matched": matched, "reported": reported, "flagged": adverse,
                             "first_listed_status": starter, "status": "Source reported" if reported else "Missing status"})
    tables.add("personnel", week, rows, source_path="output/data/teams.json")
    return {"injury_observation_transitions": len(status_rows), "depth_slots": len(rows),
            "depth_entries": sum(r["listed"] for r in rows), "depth_entries_with_report": sum(r["reported"] for r in rows)}
