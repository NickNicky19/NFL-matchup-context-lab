"""Minimize the original, locked Website boards and saved S79 inputs in owner storage."""

from collections import defaultdict
from datetime import datetime
import gzip
from hashlib import sha1, sha256
import json
from pathlib import Path

from .peer_identity import team as canonical_team
from .s77_windows import digest, gz_records, put
from .s79_residual import PRIMARY, eligible_offers

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports/section81"
CATEGORIES = ("rec", "rec_yd")
REG_SHA = "a09156c2c3c35b2e4a23e1df53493708f21dc5a1fefd35efcc58393a0de0963b"
FILES = dict(
    offers="section78/package-work/stage/input/section77/retained/windows/offer-index.ndjson.gz",
    donors="section79/residual/residual-donors.ndjson.gz",
    forecasts="section79/residual/residual-forecasts.ndjson.gz",
    grades="section78/mixtures/grade-join.ndjson.gz",
    strict="section80/policy/case-identity.ndjson.gz",
    statistical="section80/policy/statistical/case-identity.ndjson.gz",
)
INPUTS = ("boards", "offers", "donors", "grades")


def instant(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Missing timestamp offset")
    return parsed


def registration():
    path = REPORT / "information-registration.json"
    if digest(path) != REG_SHA:
        raise ValueError("Wrong opportunity protocol")
    return json.loads(path.read_text())


def read_boards(archive, pins):
    teams, players = [], {}
    for pin in sorted(pins, key=lambda x: x["week"]):
        week = pin["week"]
        name = (
            "section77/week5/5.json.gz"
            if week == 5
            else f"ranking-supplement/extremes/provider-boards/{week}.json.gz"
        )
        raw = gzip.decompress((archive / name).read_bytes())
        if (
            sha256(raw).hexdigest() != pin["sha256"]
            or sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() != pin["blob"]
        ):
            raise ValueError("Board content mismatch")
        board = json.loads(raw)
        if (board["season"], board["week"], board["generated_at"]) != (2026, week, pin["issued_at"]):
            raise ValueError("Board season, week or time mismatch")
        games = {str(g["id"]): g for g in board["games"]}
        if len(games) != len(board["games"]):
            raise ValueError("Duplicate game")
        by_team = defaultdict(list)
        for p in board["players"]:
            key = (week, str(p["game_id"]), canonical_team(p["team"]), str(p["id"]))
            if key in players:
                raise ValueError("Duplicate board player")
            report = p.get("inj_report") or {}
            players[key] = dict(
                role=p["pos"],
                opponent=canonical_team(p["opp"]),
                injury=p.get("injury"),
                report_status=report.get("status"),
                report_clock=report.get("date"),
                literal=(p.get("proj") or {}),
            )
            if p["pos"] == "QB" and (p.get("proj") or {}).get("pass_att", 0) > 0:
                by_team[key[1], key[2]].append((p["proj"]["pass_att"], str(p["id"])))
        for event, game in sorted(games.items()):
            for team, opp in [(game["home"], game["away"]), (game["away"], game["home"])]:
                team, opp = canonical_team(team), canonical_team(opp)
                qbs = sorted(by_team[event, team], reverse=True)
                unique = bool(qbs) and (len(qbs) == 1 or qbs[0][0] != qbs[1][0])
                teams.append(
                    dict(
                        season=2026,
                        week=week,
                        event=event,
                        team=team,
                        opponent=opp,
                        kickoff=game["kickoff"],
                        projected_qb=qbs[0][1] if unique else None,
                        qb_attempts=qbs[0][0] if unique else None,
                        positive_qbs=len(qbs),
                        revision=pin["revision"],
                        issued_at=pin["issued_at"],
                        commit_at=pin["source_commit_at"],
                        source_sha256=pin["sha256"],
                    )
                )
    return teams, players


def prepare(archive, private):
    reg = registration()
    sources = {key: archive / name for key, name in FILES.items()}
    for key, path in sources.items():
        if digest(path) != reg["pins"][key]:
            raise ValueError("Incorrect retained input: " + key)
    private.mkdir(parents=True, exist_ok=True)
    teams, players = read_boards(archive, reg["board_locks"])
    boards = {(r["week"], r["event"], r["team"]): r for r in teams}
    forecasts = {r["case_id"]: r for r in gz_records(sources["forecasts"])}
    flags = {
        mask: {r["case_id"] for r in gz_records(sources[mask])} for mask in ("strict", "statistical")
    }
    role_map = {"RB": {"RB", "FB", "HB"}, "TE": {"TE"}, "WR": {"WR"}, "QB": {"QB"}}
    rows = []
    for r in eligible_offers(sources["offers"]):
        if r["category"] not in CATEGORIES:
            continue
        key = (r["week"], r["event"], r["team"])
        board = boards.get(key)
        p = players.get((*key, r["player"]))
        if (
            board is None
            or p is None
            or p["role"] not in role_map.get(r["role"], set())
            or p["opponent"] != r["opponent"]
        ):
            raise ValueError("Missing/contradictory original board identity")
        if (
            board["revision"],
            board["source_sha256"],
            board["opponent"],
            instant(board["kickoff"]),
            instant(board["issued_at"]),
        ) != (
            r["source_revision"],
            r["source_board_sha256"],
            r["opponent"],
            instant(r["kickoff"]),
            instant(r["issued_at"]),
        ):
            raise ValueError("Original event, revision or horizon mismatch")
        s = forecasts[r["case_id"]]
        if (s["person"], s["week"], s["role"], s["game"], s["category"], s["line"]) != (
            r["person"],
            r["week"],
            r["role"],
            r["game"],
            r["category"],
            r["line"],
        ):
            raise ValueError("Incorrect saved forecast join")
        raw = r["literal_provider"]
        if raw is not None and p["literal"].get(r["category"]) != raw:
            raise ValueError("Literal focal provider value not on same board")
        data = {
            k: r[k]
            for k in (
                "case_id",
                "week",
                "season",
                "game",
                "event",
                "team",
                "opponent",
                "person",
                "category",
                "line",
                "role",
                "literal_provider",
                "full",
                "target_expected_snaps",
                "quote_at",
                "issued_at",
                "kickoff",
                "source_revision",
            )
        }
        data.update(
            strict=r["case_id"] in flags["strict"],
            statistical=r["case_id"] in flags["statistical"],
            original_law=s["laws"].get(PRIMARY),
            injury=p["injury"],
            report_status=p["report_status"],
            report_clock=p["report_clock"],
        )
        rows.append(data)
    ids = {r["case_id"] for r in rows}
    if len(ids) != len(rows):
        raise ValueError("Duplicate term")
    packet = {
        "boards": teams,
        "offers": rows,
        "donors": [r for r in gz_records(sources["donors"]) if r["category"] in CATEGORIES],
        "grades": [r for r in gz_records(sources["grades"]) if r["case_id"] in ids],
    }
    for k, v in packet.items():
        put(private / (k + ".ndjson.gz"), v, immutable=True)
    bindings = {
        k: dict(sha256=digest(private / (k + ".ndjson.gz")), rows=len(v)) for k, v in packet.items()
    }
    (REPORT / "information-inputs.json").write_text(
        json.dumps(
            dict(
                registration_sha256=REG_SHA,
                source_pins=reg["pins"],
                minimized=bindings,
                qualification="Owner-minimized exact research inputs. No price payload, prose injury body or raw provider board is redistributed.",
            ),
            indent=2,
        )
        + "\n"
    )
    return bindings
