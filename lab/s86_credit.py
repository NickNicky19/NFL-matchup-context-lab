"""Supplement official final credits with explicit NFL gamebook evidence, by event.

Original statistical editions retain their own role rulings. This separate
reconciliation never infers a zero from an absent row or operator settlement
from a gamebook. Its caller supplies the retained receipt directory.
"""

from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
from pathlib import Path
import re

from . import a5_inactives, rs_period_ranks_roles, rs_source, s77_grade
from . import s85_grades as grades, s85_sources as sources
from .evaluate import instant
from .peer_identity import team
from .selection_policy import digest


def _columns(text, label, stop):
    """Read each club's column, including line-wrapped names in the PDF."""
    title = re.search(rf"^ *{label} +{label} *$", text, re.MULTILINE)
    if not title or stop not in text[title.end() :]:
        return "", ""
    values = [[], []]
    for row in text[title.end() :].split(stop, 1)[0].splitlines():
        if not row.strip():
            continue
        # The column gutter is wide. Do not split a player's printed name.
        parts = re.split(r" {3,}", row.strip())
        if len(parts) == 2:
            values[0].append(parts[0])
            values[1].append(parts[1])
        elif len(parts) == 1:
            values[int(len(row) - len(row.lstrip()) > 60)].append(parts[0])
        else:
            raise ValueError("Ambiguous gamebook column split")
    return tuple(" ".join(parts) for parts in values)


def _listed(row, column):
    # Bind the gameday roster's team, uniform, role, initial and surname.
    if (
        not row["jersey_number"].isdigit()
        or not row["last_name"]
        or not (row["football_name"] or row["first_name"])
    ):
        return False
    role = {"QB": "(?:3)?QB", "WR": "WR(?:/RS)?"}.get(row["position"], row["position"])
    name = (row["football_name"] or row["first_name"])[:1] + "." + row["last_name"]
    target = rf"{role} +{re.escape(row['jersey_number'])} +{re.escape(name)}"
    return (
        sum(bool(re.fullmatch(target, value.strip())) for value in column.split(","))
        == 1
    )


def _book(folder, game, at):
    receipt = grades.read(folder / "receipt.json")
    event = game["game_id"]
    week = int(game["week"])
    sides = (game["away_team"], game["home_team"])
    page, pdf = receipt["page"], receipt["pdf"]
    match = a5_inactives.GAME_LINK.fullmatch(page["url"])
    sources.require(
        match
        and int(match[3]) == week
        and receipt["week"] == week
        and tuple(team(a5_inactives.TEAMS[x]) for x in match.groups()[:2]) == sides
        and receipt["season"] == int(game["season"]) == 2026
        and game["game_type"] == "REG"
        and receipt["event"] == event
        and (receipt["away"], receipt["home"]) == sides
        and game["espn"] == receipt["espn"]
        and game["espn"]
        and instant(rs_source.start_utc(game)) < instant(page["start"])
        and instant(page["end"]) <= instant(pdf["start"])
        and instant(pdf["end"]) <= instant(at),
        "Unbound gamebook or clock",
    )
    for name, proof in (("gamecenter.html", page), ("gamebook.pdf", pdf)):
        body = (folder / name).read_bytes()
        sources.require(
            proof["status"] == 200
            and proof["url"] == proof["final_url"]
            and instant(proof["start"]) <= instant(proof["end"])
            and len(body) == proof["bytes"]
            and sha256(body).hexdigest() == proof["sha256"],
            "Gamebook receipt or source digest mismatch",
        )
    sources.require(
        re.fullmatch(
            r"https://static\.www\.nfl\.com/(?:image/upload/v[0-9]+/)?gamecenter/[0-9a-f-]+\.pdf",
            pdf["url"],
        )
        and pdf["url"].encode() in (folder / "gamecenter.html").read_bytes(),
        "Missing official gamebook binding",
    )
    text, scores = sources.gamebook(folder / "gamebook.pdf")
    played = date.fromisoformat(game["gameday"])
    sources.require(
        re.search(
            rf"Date: +\w+, +0?{played.month}/0?{played.day}/{played.year}\b", text
        )
        and scores
        == list(map(int, receipt["score"]))
        == [int(game[f"{s}_score"]) for s in ("away", "home")],
        "Schedule, date or final gamebook score conflict",
    )
    return text, receipt


def _halfback(data, roster, weekly, snap, text, plays, box):
    # The weekly and play sources use RB, while the snap table uses HB.
    name = weekly["player_name"]
    count = int(snap["offense_snaps"])
    if not (
        roster["status"] == "ACT"
        and roster["position"] == weekly["position"] == "RB"
        and roster["gsis_id"] == weekly["player_id"]
        and roster["gsis_id"]
        and roster["pfr_id"] == snap["pfr_player_id"]
        and roster["pfr_id"]
        and snap["position"] == "HB"
        and count > 0
        and re.search(
            r"\bHB\s+"
            + re.escape(roster["jersey_number"])
            + r"\s+"
            + re.escape(name)
            + r"\b",
            text,
        )
        and re.search(
            r"\b" + re.escape(name) + r"\s+HB\s+" + str(count) + r"\s+\d+%", text
        )
    ):
        return
    row = rs_period_ranks_roles.profile(
        box["event"], box["team"], roster["gsis_id"], "RB", plays, box
    )
    for category in ("rec", "rec_yd", "rush_att", "rush_yd"):
        sources.require(
            box["qualified"].get(category) is True
            and row["periods"]["FULL"][category]
            == int(weekly[sources.WEEKLY_FIELDS[category]]),
            "Halfback play credits disagree with weekly statistics",
        )
    row.update(
        player=roster["full_name"],
        offense_snaps=count,
        role_evidence="Event HB, checked snaps, roster, weekly and play credits",
    )
    data["period_player_games"].append(row)
    return row


def _verify_team(team_game, weekly, field, number):
    # The play ledger stores sparse counters. A suppressed team zero requires
    # both an explicit weekly credit and an explicit NFL final-table zero.
    score = int(weekly[sources.WEEKLY_FIELDS[field]])
    value = team_game["periods"]["FULL"].get(field)
    sources.require(
        team_game["qualified"].get(field) is True
        and score == number
        and (
            value == number
            or (field not in team_game["periods"]["FULL"] and number == 0)
        ),
        "Team statistic differs from gamebook",
    )


def reconcile(source_dir, week=14, *, observed_at=None):
    """Return supplemental player rows, explicit nonappearances, and evidence scope."""
    root = Path(source_dir)
    source, clock, assets, raw = grades.observed(root)
    manifests = grades.read(root / "gamebooks" / "receipts.json")
    at = observed_at or max([clock] + [r["pdf"]["end"] for r in manifests], key=instant)
    sources.require(
        instant(clock) <= instant(at), "Credit observation precedes statistical source"
    )
    schedule = grades.schedule_for(assets)
    finals = {key for key in raw["events"] if key.startswith(f"2026_{week:02d}_")}
    sources.require(
        len({r["event"] for r in manifests}) == len(manifests), "Duplicate gamebook"
    )
    data = dict(raw, period_player_games=list(raw["period_player_games"]))
    teams = {
        (r["event"], team(r["team"])): r
        for r in raw["period_team_games"]
        if r["event"] in finals
    }
    people = {
        (r["event"], team(r["team"]), r["gsis_id"]): r
        for r in raw["period_player_games"]
        if r["event"] in finals
    }
    roles = {
        (e, team(t), pid): (role, state)
        for e, t, pid, role, state in raw["sequence_personnel"]
        if e in finals
    }
    team_boxes = {}
    for row in grades.records(assets, rs_source.src.TEAM):
        if row["game_id"] not in finals:
            continue
        side = row["game_id"], team(row["team"])
        sources.require(
            side not in team_boxes
            and row["season_type"] == "REG"
            and row["season"] == "2026"
            and int(row["week"]) == week
            and team(row["opponent_team"]) == team(teams[side]["opponent"]),
            "Duplicate or conflicting weekly team box",
        )
        team_boxes[side] = row
    by_team = defaultdict(list)
    for row in grades.records(assets, rs_source.src.ROLE):
        if (row["season"], row["game_type"], row["week"]) == ("2026", "REG", str(week)):
            by_team[team(row["team"])].append(row)
    snaps = defaultdict(list)
    player_box = defaultdict(list)
    aliases = defaultdict(set)
    for row in grades.records(assets, rs_source.src.SNAP):
        if row["game_id"] in finals:
            snaps[row["game_id"], team(row["team"]), row["pfr_player_id"]].append(row)
    for row in grades.records(assets, rs_source.src.PLAYER):
        if row["game_id"] in finals:
            key = row["game_id"], team(row["team"])
            player_box[*key, row["player_id"]].append(row)
            aliases[*key, row["player_name"]].add(row["player_id"])
    plays = rs_period_ranks_roles.contributions(raw["period_credit_plays"])
    inactive, corrected, evidence = {}, [], []
    counts = Counter()
    for manifest in manifests:
        event = manifest["event"]
        sources.require(event in finals, "Foreign or unfinished gamebook")
        text, receipt = _book(root / "gamebooks" / event, schedule[event], at)
        sources.require(receipt == manifest, "Different gamebook observation")
        sides = (receipt["away"], receipt["home"])
        columns = {
            "inactive": _columns(text, "Not Active", "Field Goals"),
            "did not play": _columns(text, "Did Not Play", "Not Active"),
        }
        for index, t in enumerate(sides):
            opponent = sides[1 - index]
            roster = by_team[t]
            for r in roster:
                pid = r["gsis_id"]
                if not pid or r["position"] not in {"QB", "RB", "WR", "TE", "FB"}:
                    continue
                key = event, t, pid
                if sum(q["gsis_id"] == pid for q in roster) != 1:
                    continue
                role, state = roles.get(key, (None, None))
                if state == "offense" and role == "Unknown" and key not in people:
                    box = player_box[key]
                    snap = snaps[event, t, r["pfr_id"]]
                    if (
                        len(box) == len(snap) == 1
                        and team(box[0]["opponent_team"])
                        == team(snap[0]["opponent"])
                        == opponent
                    ):
                        profile = _halfback(
                            data,
                            r,
                            box[0],
                            snap[0],
                            text,
                            plays[event, teams[event, t]["team"]],
                            teams[event, t],
                        )
                        if profile:
                            people[key] = profile
                            corrected.append(
                                dict(game=event, binding=digest([r, box[0], snap[0]]))
                            )
                for status, cols in columns.items():
                    if r["status"] != (
                        "INA" if status == "inactive" else "ACT"
                    ) or not _listed(r, cols[index]):
                        continue
                    sources.require(
                        key not in people
                        and state != "offense"
                        and key not in inactive,
                        "Nonappearance conflicts with qualified participation",
                    )
                    inactive[key] = dict(
                        status=status,
                        position=r["position"],
                        roster_sha256=digest(r),
                        pdf_sha256=receipt["pdf"]["sha256"],
                    )
        for side, group, name, fields in sources.final_rows(text):
            t = sides[side]
            if name == "Total":
                team_game = teams[event, t]
                for field, number in fields.items():
                    _verify_team(team_game, team_boxes[event, t], field, number)
                    counts["team_cells"] += 1
                continue
            ids = aliases[event, t, name]
            player = people.get((event, t, next(iter(ids)))) if len(ids) == 1 else None
            if not player:
                counts["unmatched_player_rows"] += 1
                continue
            for field, number in fields.items():
                sources.require(
                    player["periods"]["FULL"].get(field) == number,
                    "Player gamebook/statistic disagreement",
                )
                counts["player_cells"] += 1
        evidence.append(
            dict(
                event=event,
                sha256=receipt["pdf"]["sha256"],
                observed=receipt["pdf"]["end"],
                url=receipt["pdf"]["url"],
            )
        )
    proof = dict(
        schema="official-gamebook-supplement/1",
        base=source["revision"],
        observed_at=at,
        games=evidence,
        corrected_halfbacks=corrected,
        checks=dict(counts),
        unavailable=dict(Counter(i["status"] for i in inactive.values())),
    )
    return data, inactive, proof


def supplement(cases, data, inactive, proof, schedule):
    """Preserve the native event/identity, component, zero and threshold checks."""
    sources.require(cases, "Missing original cases")
    season, week = cases[0]["season"], cases[0]["week"]
    if any((c["season"], c["week"]) != (season, week) for c in cases):
        raise ValueError("Mixed grading periods")
    identities = {}
    for c in cases:
        identity = (
            str(c["event"]),
            instant(c["kickoff"]),
            frozenset((c["team"], c["opponent"])),
        )
        sources.require(
            identities.setdefault(c["game"], identity) == identity,
            "Conflicting frozen event",
        )
    units, finals, held = s77_grade.outcome_units(
        data, schedule, cases, proof["observed_at"], season=season, week=week
    )
    books = {r["event"]: r["sha256"] for r in proof["games"]}
    for i, r in enumerate(cases):
        status = inactive.get((r["game"], r["team"], r["gsis"]))
        if r["game"] in finals and status and status["position"] == r["role"]:
            sources.require(
                status["status"] in {"inactive", "did not play"}
                and books.get(r["game"]) == status["pdf_sha256"]
                and re.fullmatch("[a-f0-9]{64}", status["roster_sha256"]),
                "Unbound nonappearance",
            )
            sources.require(
                units[i] == ("unresolved", None), "Contradictory final statuses"
            )
            units[i] = ("dnp", None)
    return units, finals, held
