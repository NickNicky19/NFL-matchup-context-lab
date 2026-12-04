"""Freeze and reopen a distinct fixed-mixture statistical issue at previously witnessed terms."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from fractions import Fraction
import gzip
import json
import math
from pathlib import Path

from .evaluate import instant
from .peer_identity import team
from . import s77_grade as prior
from .selection_policy import digest, encoded
from .sources import git_blob, immutable_revision, immutable_write

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports/section78"
REG_HASH = "f09c4f77e60ce1e4d71c627f2f9f4d6adda6c8715da2c3489f1fdb9a80ba1f05"
REG_COMMIT = "ea469ebde1e1c08023643f6723400c042ac247a1"
PORTABLE_SOURCE = "cfa34a1232a4289eec8b9bd8a1aeb2940cf8ff61d71ddf99a9b3db5dd5c0af05"
MODEL = "s78-fixed-mixture-prospective-v1"
CAPACITIES = (1, 3, 6, 10, 12, 20)
ARMS = ("player", "p75d25", "p50d50", "neutral", "raw")
HALF = Fraction(1, 2)
CASE_FIELDS = (
    "offer_id",
    "gsis",
    "player",
    "event",
    "game",
    "kickoff",
    "season",
    "week",
    "team",
    "opponent",
    "role",
    "category",
    "line",
    "book",
    "period",
    "source_observed",
    "source_updated_ms",
)


def now():
    return datetime.now(timezone.utc).isoformat()


def private(path):
    if Path(path).resolve().is_relative_to(ROOT):
        raise ValueError(
            "Private packet or sources cannot be placed in the public checkout"
        )
    return Path(path)


def read_w13(path):
    issue = prior.binding()
    body = Path(path).read_bytes()
    if prior.hashed(body) == PORTABLE_SOURCE:
        pack = json.loads(gzip.decompress(body))
    else:
        prior.project(body, issue)
        pack = json.loads(gzip.decompress(body))
    if (
        pack["issued_at"] != issue["issued_at"]
        or digest(pack["lists"]) != issue["ordered_membership_sha256"]
        or digest([r["offer_id"] for r in pack["cases"]])
        != issue["case_identity_sha256"]
    ):
        raise ValueError("Original ordered members or clocks differ")
    return pack, issue


def fraction_pair(value):
    return None if value is None else [value.numerator, value.denominator]


def component(row):
    info = row["windows"]["all"]
    season, week = row["season"], row["week"]
    peer_ids = info["peer_ids"]
    if any(
        (int(g[:4]) != season or not 1 <= int(g[5:7]) < week)
        for g in [*info["player_games"], *peer_ids]
    ):
        raise ValueError("Historical information did not precede the target week")
    n, h = info["player"]["known"], info["player"]["over"]
    if not 0 <= h <= n <= len(info["player_games"]) or len(
        set(info["player_games"])
    ) != len(info["player_games"]):
        raise ValueError("Invalid player sample or duplicate earlier event")
    p = Fraction(h + 2, n + 4) if n >= 3 else None
    sizes = [len(ids) for ids in peer_ids.values()]
    if (
        any(not ids or len(set(ids)) != len(ids) for ids in peer_ids.values())
        or sum(sizes) != info["defense"]["known"]
        or len(sizes) != info["defense_games"]
    ):
        raise ValueError("Unbound earlier defensive support")
    saved_p = row["decisions"]["player-all"]
    if (
        (saved_p is None) != (p is None)
        or p is not None
        and abs(float(p) - saved_p["over_score"]) > 1e-12
    ):
        raise ValueError(
            "Player sufficient statistics disagree with witnessed component"
        )
    saved_d = row["decisions"]["defense-all"]
    d = None
    if (saved_d is None) != (len(sizes) < 3):
        raise ValueError("Defense support differs from original forecast")
    if saved_d is not None:
        # Every within-game fraction's denominator divides this LCM. Recover only
        # when the float's accumulated rounding uncertainty identifies one integer.
        denominator = math.lcm(*sizes) * (len(sizes) + 4)
        value = saved_d["over_score"]
        if (
            not (0 < value < 1)
            or denominator * (len(sizes) + 2) * math.ulp(1.0) >= 0.25
        ):
            raise ValueError("Ambiguous exact defensive component")
        d = Fraction(round(value * denominator), denominator)
        if abs(value - float(d)) > (len(sizes) + 2) * math.ulp(1.0):
            raise ValueError(
                "Defensive component is inconsistent with source game denominators"
            )
    return p, d


def side(value):
    if value is None or value == 0:
        return None
    return "over" if value > 0 else "under"


def make_case(row):
    r = {k: row[k] for k in CASE_FIELDS}
    identity = [
        r[k]
        for k in (
            "season",
            "week",
            "game",
            "gsis",
            "category",
            "period",
            "book",
            "line",
        )
    ]
    if (
        r["offer_id"] != digest(identity)
        or r["category"] not in prior.s77_forward.CATEGORIES.values()
        or r["period"] != "FULL"
        or r["book"] != "sleeper"
        or not math.isfinite(r["line"])
        or r["line"] < 0
        or r["line"] % 1 != 0.5
    ):
        raise ValueError("Invalid original full-game half-point offer identity")
    r["option_commitment"] = digest(
        [row["options"][k]["id"] for k in ("over", "under")]
    )
    r["history_evidence_sha256"] = digest(row["windows"]["all"])
    p, d = component(row)
    values = {
        "player": p,
        "p75d25": (3 * p + d) / 4 if p is not None and d is not None else None,
        "p50d50": (p + d) / 2 if p is not None and d is not None else None,
        "neutral": HALF,
    }
    r["components"] = {"player": fraction_pair(p), "defense": fraction_pair(d)}
    r["methods"] = {
        k: {"over": fraction_pair(v), "side": side(v - HALF) if v is not None else None}
        for k, v in values.items()
    }
    raw = row["decisions"]["raw"]
    if raw is not None and (
        not all(math.isfinite(raw[x]) for x in ("point", "rank_score"))
        or raw["side"] != side(raw["point"] - r["line"])
        or raw["rank_score"] < 0
    ):
        raise ValueError("Provider direction differs from literal point")
    r["methods"]["raw"] = raw
    return r


def ordered(cases):
    lists = []
    for arm in ("player", "p75d25", "p50d50", "raw"):
        for direction in ("over", "under", "mixed"):
            pool = []
            for r in cases:
                pred = r["methods"][arm]
                if (
                    not pred
                    or not pred["side"]
                    or direction not in ("mixed", pred["side"])
                ):
                    continue
                strength = (
                    pred["rank_score"]
                    if arm == "raw"
                    else abs(Fraction(*pred["over"]) - HALF)
                )
                pool.append((-strength, r["offer_id"], r["gsis"]))
            seen, members = set(), []
            for _, oid, pid in sorted(pool):
                if pid not in seen:
                    seen.add(pid)
                    members.append(oid)
            for n in CAPACITIES:
                lists.append(
                    dict(model=arm, side=direction, capacity=n, ordered=members[:n])
                )
    return lists


def schedule_view(board, ids):
    games = {}
    for e in board["events"]:
        event = str(e["id"])
        if event not in ids:
            continue
        if event in games or len(e["competitions"]) != 1:
            raise ValueError("Duplicate schedule event or competition")
        sides = e["competitions"][0]["competitors"]
        clubs = {c["homeAway"]: team(c["team"]["abbreviation"]) for c in sides}
        if set(clubs) != {"home", "away"} or len(sides) != 2:
            raise ValueError("Missing team's original venue side")
        games[event] = dict(
            season=e["season"]["year"],
            week=e["week"]["number"],
            season_type=e["season"]["type"],
            kickoff=e["date"],
            state=e["status"]["type"]["state"],
            **clubs,
        )
    if games.keys() != ids:
        raise ValueError("Expected original event missing from schedule")
    return games


def qualify(cases, games, observed, issued, season, week):
    expected = {str(r["event"]) for r in cases}
    if (
        games.keys() != expected
        or not cases
        or len(set(r["offer_id"] for r in cases)) != len(cases)
    ):
        raise ValueError("Duplicate offer, missing case or changed slate")
    for r in cases:
        g = games[str(r["event"])]
        if not (
            g["state"] == "pre"
            and (g["season"], g["week"], g["season_type"]) == (season, week, 2)
            and (r["season"], r["week"]) == (season, week)
            and r["game"] == f"{season}_{week:02d}_{g['away']}_{g['home']}"
            and {g["home"], g["away"]} == {r["team"], r["opponent"]}
            and r["source_updated_ms"] / 1000
            <= instant(r["source_observed"]).timestamp()
            and instant(r["source_observed"]) <= instant(issued)
            and instant(observed)
            <= instant(issued)
            < instant(g["kickoff"])
            == instant(r["kickoff"])
        ):
            raise ValueError("Altered, elapsed or ambiguously identified pregame event")


def freeze(source, source_lock, games, schedule_lock, issued, season, week):
    cases = sorted((make_case(r) for r in source), key=lambda r: r["offer_id"])
    qualify(cases, games, schedule_lock["observed"], issued, season, week)
    reg = json.loads((REPORT / "forward-registration.json").read_bytes())
    if (
        prior.hashed((REPORT / "forward-registration.json").read_bytes()) != REG_HASH
        or reg["id"] != MODEL
    ):
        raise ValueError("Registered experiment was altered")
    if instant(source_lock["observed_at"]) > instant(issued):
        raise ValueError("Cannot issue with post-origin source")
    if not (
        schedule_lock["status"] == 200
        and instant(schedule_lock["started"]) <= instant(schedule_lock["observed"])
        and parsedate_to_datetime(schedule_lock["date"]) <= instant(issued)
        and schedule_lock["url"]
        == f"https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?seasontype=2&week={week}&dates={season}"
    ):
        raise ValueError("Schedule observation clock or source is invalid")
    lists = ordered(cases)
    packet = dict(
        schema="s78-private-issue/1",
        id=MODEL,
        season=season,
        week=week,
        issued_at=issued,
        registration_sha256=REG_HASH,
        source=source_lock,
        schedule_receipt=schedule_lock,
        schedule_projection=games,
        cases=cases,
        lists=lists,
    )
    pub = public_issue(packet)
    return packet, pub


def public_issue(packet):
    cases = packet["cases"]
    totals = []
    for a in ARMS:
        preds = [r["methods"][a] for r in cases]
        counts = Counter((p or {}).get("side") or "abstain" for p in preds)
        support = sum(
            p is not None and (a == "raw" or p["over"] is not None) for p in preds
        )
        totals.append(
            dict(
                model=a,
                eligible=len(cases),
                supported=support,
                over=counts["over"],
                under=counts["under"],
                abstentions=counts["abstain"],
                unavailable=len(cases) - support,
            )
        )
    return dict(
        schema="s78-public-issue/1",
        id=MODEL,
        season=packet["season"],
        week=packet["week"],
        issued_at=packet["issued_at"],
        registration_sha256=REG_HASH,
        registration_commit=REG_COMMIT,
        case_count=len(cases),
        distinct_players=len({r["gsis"] for r in cases}),
        games_with_cases=len({r["game"] for r in cases}),
        cohort_first_kickoff=min(cases, key=lambda r: instant(r["kickoff"]))["kickoff"],
        source=packet["source"],
        schedule_receipt=packet["schedule_receipt"],
        schedule_projection_sha256=digest(packet["schedule_projection"]),
        case_identity_sha256=digest([r["offer_id"] for r in cases]),
        private_packet_sha256=digest(packet),
        ordered_membership_sha256=digest(packet["lists"]),
        coverage=totals,
        lists=[
            dict(
                model=selection["model"],
                side=selection["side"],
                capacity=selection["capacity"],
                filled=len(selection["ordered"]),
                unfilled=selection["capacity"] - len(selection["ordered"]),
                sha256=digest(selection["ordered"]),
            )
            for selection in packet["lists"]
        ],
        qualification="Statistical decisions at previously observed full-game thresholds; probability calibration, venue action and joint settlement unvalidated.",
    )


def write_issue(private_path, public_path, packet, pub):
    immutable_write(private(private_path), gzip.compress(encoded(packet), mtime=0))
    immutable_write(public_path, encoded(pub))


def issue_w13(parent, source_dir, private_path, public_path):
    reg = json.loads((source_dir / "registration-readback.json").read_bytes())
    if reg["document_sha256"] != REG_HASH or f"ref={REG_COMMIT}" not in reg["url"]:
        raise ValueError("Missing pre-issuance registration readback")
    orig, source = read_w13(parent)
    raw = gzip.decompress((source_dir / "espn-scoreboard.json.gz").read_bytes())
    receipt = json.loads((source_dir / "espn-scoreboard.receipt.json").read_bytes())
    if prior.hashed(raw) != receipt["sha256"] or receipt["bytes"] != len(raw):
        raise ValueError("Schedule content does not match captured body")
    issued = now()
    if instant(reg["read_completed"]) > instant(issued):
        raise ValueError("Registration readback is late")
    witness = json.loads((ROOT / prior.REPORT / "forward-witness.json").read_bytes())
    lock = dict(
        publication_sha256=prior.ISSUE_SHA,
        case_identity_sha256=source["case_identity_sha256"],
        upstream_issued_at=orig["issued_at"],
        observed_at=witness["observed_utc"],
        source_witness_sha256=prior.WITNESS_SHA,
        upstream_revision=source["observations"]["revision"],
        provider_issued_at=source["provider_issued_at"],
        parent_source_lock_sha256=orig["source_lock_sha256"],
        native_offer_observed_at=source["observations"]["inputs"]["native-regular"][
            "observed"
        ],
    )
    games = schedule_view(json.loads(raw), {str(r["event"]) for r in orig["cases"]})
    # A retry reopens the first persisted issue; it must reproduce every private byte.
    if private_path.exists():
        issued = json.loads(gzip.decompress(private_path.read_bytes()))["issued_at"]
    packet, pub = freeze(orig["cases"], lock, games, receipt, issued, 2026, 13)
    if (
        pub["case_identity_sha256"] != source["case_identity_sha256"]
        or pub["case_count"] != source["case_count"]
    ):
        raise ValueError("W13 amendment must retain the entire witnessed offer census")
    write_issue(private_path, public_path, packet, pub)
    return pub


def verified_issue(private_path, public_path, witness_path):
    raw = gzip.decompress(private(private_path).read_bytes())
    packet = json.loads(raw)
    data = public_path.read_bytes()
    pub = json.loads(data)
    witness = json.loads(witness_path.read_bytes())
    if (
        prior.hashed(raw) != pub["private_packet_sha256"]
        or public_issue(packet) != pub
        or witness["public_sha256"] != prior.hashed(data)
        or witness["private_packet_sha256"] != prior.hashed(raw)
        or witness["case_identity_sha256"] != pub["case_identity_sha256"]
        or witness["ordered_membership_sha256"] != pub["ordered_membership_sha256"]
        or witness["blob"] != git_blob(data)
        or witness["issued_at"] != pub["issued_at"]
        or witness["first_kickoff"] != pub["cohort_first_kickoff"]
        or not instant(pub["issued_at"])
        <= instant(witness["observed_at"])
        < instant(pub["cohort_first_kickoff"])
    ):
        raise ValueError("Frozen issue or independent pregame witness changed")
    for key in ("github_raw_date", "github_contents_date"):
        if (
            not instant(pub["issued_at"])
            <= parsedate_to_datetime(witness[key])
            < instant(pub["cohort_first_kickoff"])
        ):
            raise ValueError("Invalid independent service clock")
    immutable_revision(witness["commit"])
    if packet["lists"] != ordered(packet["cases"]):
        raise ValueError("Immutable list membership changed")
    qualify(
        packet["cases"],
        packet["schedule_projection"],
        packet["schedule_receipt"]["observed"],
        packet["issued_at"],
        packet["season"],
        packet["week"],
    )
    return packet, pub, witness


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--parent",
        type=Path,
        required=True,
        help="Bound original, or authorized Section 77 price-minimized packet",
    )
    ap.add_argument("--source-dir", type=Path, required=True)
    ap.add_argument("--private", type=Path, required=True)
    ap.add_argument("--public", type=Path, required=True)
    args = ap.parse_args()
    pub = issue_w13(args.parent, args.source_dir, args.private, args.public)
    print(
        json.dumps(
            {
                k: pub[k]
                for k in (
                    "case_count",
                    "issued_at",
                    "private_packet_sha256",
                    "ordered_membership_sha256",
                )
            }
        )
    )


if __name__ == "__main__":
    main()
