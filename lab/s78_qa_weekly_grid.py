"""Independently check the W13 exploratory grid, its witness and public aggregate schemas."""

import argparse
from collections import Counter
from email.utils import parsedate_to_datetime
import gzip
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from .s77_qa import ROOT, check, instant, sha, unique
from .s78_qa import ReferenceHistory, midband
from .s78_qa_grid import close, digest, rows
from .s78_qa_forward import token


CATEGORIES = (
    "ALL",
    "anytime_td",
    "fpts",
    "pass_att",
    "pass_cmp",
    "pass_int",
    "pass_td",
    "pass_yd",
    "rec",
    "rec_yd",
    "rush_att",
    "rush_rec_yd",
    "rush_yd",
)
CLOCKS = ("calendar", "appearance-game")


def doc(path):
    return json.loads(path.read_bytes())


def raw_gzip(path):
    with gzip.open(path, "rb") as handle:
        return handle.read()


def game_alias(name):
    return {"WSH": "WAS", "LAR": "LA"}.get(name, name)


def verify_clocks(directory, publication, intake):
    grid = directory / "grid"
    issue = doc(publication / "forward-grid-issue.json")
    witness = doc(publication / "forward-grid-witness.json")
    packet = raw_gzip(grid / "packet.json.gz")
    check(
        sha(packet)
        == issue["private_packet_sha256"]
        == witness["private_packet_sha256"],
        "Different frozen packet",
    )
    packet = json.loads(packet)
    check(
        all(packet[k] == v for k, v in issue.items() if k in packet),
        "Inconsistent private/public commitment",
    )
    body = (publication / "forward-grid-issue.json").read_bytes()
    git_blob = hashlib.sha1(
        b"blob " + str(len(body)).encode() + b"\0" + body
    ).hexdigest()
    check(
        sha(body) == witness["public_sha256"] and git_blob == witness["blob"],
        "Different GitHub commitment",
    )
    check(
        all(
            witness["commit"] in witness[k]
            for k in ("github_raw_url", "github_contents_url")
        ),
        "Unpinned witness",
    )
    source = issue["earliest_source_cutoffs"]
    for k, p in [
        ("features_sha256", grid / "features.npz"),
        ("support_sha256", publication / "forward-grid-support.ndjson.gz"),
        ("registration_sha256", publication / "forward-grid-registration.json"),
        ("underlying_grid_registration_sha256", publication / "grid-registration.json"),
        ("parent_issue_sha256", publication / "forward-issue.json"),
        ("parent_witness_sha256", publication / "forward-witness.json"),
    ]:
        check(digest(p) == issue[k], "Changed bound source or original issue")
    check(
        all(
            source[key] == digest(intake / (key + ".ndjson.gz"))
            for key in ("history", "schedule")
        ),
        "Unbound earlier history",
    )
    parent = raw_gzip(directory / "issued.json.gz")
    check(
        sha(parent) == doc(publication / "forward-issue.json")["private_packet_sha256"],
        "Parent body changed",
    )
    parent = json.loads(parent)
    cases = parent["cases"]
    ids = list(unique(cases, lambda o: o["offer_id"]))
    check(
        ids == packet["ordered_offer_ids"]
        and token(ids)
        == witness["case_identity_sha256"]
        == issue["case_identity_sha256"],
        "Changed case order",
    )
    schedule = doc(grid / "schedule-projection.json")
    check(
        token(schedule) == issue["schedule_projection_sha256"]
        and set(schedule) == {str(c["event"]) for c in cases},
        "Changed future games",
    )
    schedule_receipt = doc(grid / "espn-scoreboard.receipt.json")
    reg = doc(grid / "registration-readback.json")
    check(
        reg["document_sha256"] == issue["registration_sha256"]
        and reg["http_status"] == 200
        and issue["registration_commit"] in reg["url"],
        "Invalid registration readback",
    )
    check(
        schedule_receipt == issue["schedule_receipt"]
        and schedule_receipt["status"] == 200,
        "Invalid schedule receipt",
    )
    issued_at = instant(issue["issued_at"])
    first = min(instant(c["kickoff"]) for c in cases)
    check(
        first
        == instant(witness["first_kickoff"])
        == instant(issue["cohort_first_kickoff"]),
        "Mismatched first kickoff",
    )
    check(
        instant(source["observed_at"]) <= issued_at
        and instant(reg["read_completed"]) <= issued_at
        and instant(schedule_receipt["observed"]) <= issued_at,
        "Post-issuance inputs",
    )
    check(
        parsedate_to_datetime(reg["http_date"]) <= issued_at
        and parsedate_to_datetime(schedule_receipt["date"]) <= issued_at,
        "Invalid source HTTP clocks",
    )
    for key in ("github_raw_date", "github_contents_date"):
        check(
            issued_at
            <= parsedate_to_datetime(witness[key])
            <= instant(witness["observed_at"])
            < first,
            "Late public witness",
        )
    for c in cases:
        game = schedule[str(c["event"])]
        check(
            (game["season"], game["season_type"], game["week"], game["state"])
            == (2026, 2, 13, "pre")
            and {game_alias(game[k]) for k in ("home", "away")}
            == {game_alias(c[k]) for k in ("team", "opponent")}
            and instant(game["kickoff"]) == instant(c["kickoff"]),
            "Invalid included event or opponent",
        )
        check(
            instant(c["source_observed"])
            <= instant(parent["issued_at"])
            <= issued_at
            < instant(c["kickoff"]),
            "Invalid offer provenance",
        )
    raw_path = grid / "espn-scoreboard.json.gz"
    if raw_path.exists():
        body = raw_gzip(raw_path)
        check(
            sha(body) == schedule_receipt["sha256"]
            and len(body) == schedule_receipt["bytes"],
            "Source scoreboard changed",
        )
        events = unique(json.loads(body)["events"], lambda e: str(e["id"]))
        for eid, g in schedule.items():
            event = events[eid]
            comp = event["competitions"]
            check(len(comp) == 1, "Ambiguous competition")
            teams = {
                r["homeAway"]: game_alias(r["team"]["abbreviation"])
                for r in comp[0]["competitors"]
            }
            check(
                all(teams[k] == game_alias(g[k]) for k in ("home", "away"))
                and instant(event["date"]) == instant(g["kickoff"])
                and (
                    event["status"]["type"]["state"],
                    event["week"]["number"],
                    event["season"]["type"],
                    event["season"]["year"],
                )
                == (g["state"], g["week"], g["season_type"], g["season"]),
                "ESPN schedule projection disagrees with source",
            )
    return cases, issue, witness


def check_laws(cases, source, arrays):
    history = rows(source / "history.ndjson.gz")
    games = rows(source / "schedule.ndjson.gz")
    current = [r for r in history if r["season"] == 2026]
    current_games = [r for r in games if r["season"] == 2026]
    check(
        max(r["week"] for r in current + current_games) < 13,
        "Target or future week entered the January-to-date source",
    )
    earlier = ReferenceHistory(current, current_games)
    square = ReferenceHistory(
        [
            dict(
                r,
                stats={k: None if v is None else v * v for k, v in r["stats"].items()},
            )
            for r in current
        ],
        current_games,
    )
    counts = Counter(
        earlier_source_appearances=len(current),
        earlier_completed_games=len(current_games),
    )
    for i, c in enumerate(cases):
        extra = int(c["offer_id"][:8], 16) % 17 == 0
        counts["additional_band_and_variance_sample_cases"] += int(extra)
        for axis, clock in enumerate(CLOCKS):
            for window in (0, *range(2 + axis, 18)):
                for component in ("P", "D", "C"):
                    vector = arrays[component][axis, window, i]

                    def compute(reference):
                        if not c["gsis"]:
                            return None
                        if component == "P":
                            return reference.personal(c, clock, window)
                        return reference.defense(c, clock, window, component == "C")

                    law = compute(earlier)
                    expected = law.point if law else None
                    close(vector[0], expected, "Changed point forecast")
                    close(
                        vector[1],
                        law.over if law else None,
                        "Changed exact-line probability",
                    )
                    if expected is not None:
                        check(
                            law.push == 0
                            and tuple(vector[2:7])
                            == (
                                law.known,
                                law.eligible,
                                law.games,
                                law.blocks,
                                law.games,
                            ),
                            "Modified support or push mass",
                        )
                        counts["supported_laws"] += 1
                    if window >= 13:
                        check(
                            expected is None
                            and np.isnan(vector[0])
                            and np.isnan(vector[1]),
                            "Early credit for unavailable history",
                        )
                        counts["abstaining_laws_width_13_through_17"] += 1
                    if extra:
                        variance = (
                            None
                            if expected is None
                            else compute(square).point - expected**2
                        )
                        close(
                            vector[7],
                            None if variance is None else math.sqrt(variance),
                            "Incorrect empirical dispersion",
                        )
                        counts["variance_checks"] += 1
                    counts["component_laws"] += 1
                if extra or window >= 13:
                    pop, defense = earlier.band_reference(
                        2026, 13, c["role"], c["category"], clock, window
                    )
                    for which, means, group, key in [
                        ("PB", "band_player_mean", pop, (c["gsis"], c["team"])),
                        ("DB", "band_defense_mean", defense, c["opponent"]),
                    ]:
                        v = group.get(key)
                        close(
                            arrays[means][axis, window, i],
                            v,
                            "Incorrect source ranking mean",
                        )
                        check(
                            arrays[which][axis, window, i]
                            == midband(v, group.values()),
                            "Wrong population or quartile tie",
                        )
                        counts["band_checks"] += 1
    return dict(counts)


def check_support(cases, arrays, publication, issue):
    panels = unique(
        rows(publication / "forward-grid-support.ndjson.gz"),
        lambda r: (r["clock"], r["player_length"], r["defense_length"], r["category"]),
    )
    category = np.array([c["category"] for c in cases])
    expected = set()
    count = Counter()
    for axis, clock in enumerate(CLOCKS):
        widths = (0, *range(4, 18))
        pairs = {(p, d) for p in widths for d in widths}
        for small in range(2 + axis, 4):
            pairs.update(((small, 0), (0, small), (small, small)))
        for p, d in pairs:
            a, b, c = (
                np.isfinite(arrays[key][axis, width, :, 1])
                for key, width in (("P", p), ("D", d), ("C", d))
            )
            for cat in CATEGORIES:
                key = (clock, p, d, cat)
                expected.add(key)
                row = panels[key]
                mask = np.full(len(cases), True) if cat == "ALL" else category == cat
                values = {
                    k: int(np.count_nonzero(mask & v))
                    for k, v in (
                        ("eligible", True),
                        ("player", a),
                        ("defense", b),
                        ("comparable_defense", c),
                        ("common_same_role", a & b),
                        ("common_expected_workload", a & c),
                    )
                }
                check(
                    all(row[k] == v for k, v in values.items()),
                    "Incorrect support or incorrect aggregation population",
                )
                if cat == "ALL":
                    supported = values["common_expected_workload"]
                    count["designs"] += 1
                    count["supported_designs"] += int(supported > 0)
                    count["empty_designs"] += int(supported == 0)
                    count["common_offer_designs"] += supported
                    if p >= 13 or d >= 13:
                        check(
                            supported == values["common_same_role"] == 0,
                            "Out-of-range design illegally supported",
                        )
                        count["width_13_or_larger_designs"] += 1
    check(
        expected == set(panels) and len(expected) == issue["category_support_rows"],
        "Missing or extra registered design",
    )
    check(
        (
            count["designs"],
            count["supported_designs"],
            count["empty_designs"],
            count["common_offer_designs"],
        )
        == tuple(
            issue[k]
            for k in (
                "designs",
                "common_expected_workload_designs",
                "unsupported_expected_workload_designs",
                "common_expected_workload_offer_designs",
            )
        ),
        "Public top-line counters disagree",
    )
    return dict(count, public_cells=len(expected))


def schema_check(publication):
    """Inspect every compressed aggregate object and schema, including nested objects."""
    forbidden = set(
        "case_id offer_id offer_ids ordered_offer_ids case_ids gsis gsis_id player_id athlete_id player_name athlete_name venue_offer_id selection_id option_ids option_id line exact_line threshold_line odds over_price under_price price prices payout payouts quote quotes credential capsule book_id members member_ids game_id player_ids raw_offer player_game_key ticket_members".split()
    )
    numeric_fields = {"player", "athlete", "players", "athletes", "games"}

    def descend(v, names):
        if isinstance(v, dict):
            for k, value in v.items():
                check(
                    k.lower() not in forbidden,
                    "Restricted schema field in published aggregate",
                )
                if k.lower() in numeric_fields:
                    check(
                        value is None or type(value) in (int, float),
                        "Non-aggregate identity field",
                    )
                names.add(k)
                if isinstance(value, (dict, list)):
                    descend(value, names)
        elif isinstance(v, list):
            for child in v:
                if isinstance(child, (dict, list)):
                    descend(child, names)

    receipts = {}
    for path in sorted(publication.glob("*.gz")):
        names = set()
        count = 0
        with gzip.open(path, "rt") as reader:
            for line in reader:
                row = json.loads(line)
                check(isinstance(row, dict), "Unexpected public row type")
                descend(row, names)
                count += 1
        receipts[path.name] = {
            "rows": count,
            "field_names_sha256": token(sorted(names)),
            "distinct_field_names": len(names),
            "file_sha256": digest(path),
        }
    return {
        "files": receipts,
        "rows": sum(r["rows"] for r in receipts.values()),
        "scope": "Schema-only review of every compressed Section 78 public report. Includes aggregate-only type checks on player, athlete and game count fields and nested schema inspection; free-text/opaque sequences are outside this check.",
    }


def run(forward, intake, publication):
    cases, issue, witness = verify_clocks(forward, publication, intake)
    with np.load(forward / "grid/features.npz", allow_pickle=False) as saved:
        arrays = {k: saved[k] for k in saved}
    check(
        all(arrays[k].shape == (2, 18, len(cases), 8) for k in ("P", "D", "C")),
        "Wrong component axes",
    )
    return {
        "schema": "s78-independent-week13-grid-qa/1",
        "method": "Reconstruct every eligible law and every width-13+ abstention from earlier official rows, with separate exact player and equal-game defense calculations. Additional variance and band checks use prefix modulo 17. Verify prospective clocks and all aggregate support panels.",
        "issue_sha256": witness["public_sha256"],
        "witness_sha256": digest(publication / "forward-grid-witness.json"),
        "witness_commit": witness["commit"],
        "packet_sha256": issue["private_packet_sha256"],
        "features_sha256": issue["features_sha256"],
        "case_identity_sha256": issue["case_identity_sha256"],
        "cases": len(cases),
        "games": len(set(c["event"] for c in cases)),
        "players": len(set(c["gsis"] for c in cases)),
        "issued_at": issue["issued_at"],
        "witnessed_at": witness["observed_at"],
        "first_kickoff": witness["first_kickoff"],
        "source_law_checks": check_laws(cases, intake, arrays),
        "support_checks": check_support(cases, arrays, publication, issue),
        "public_compressed_schemas": schema_check(publication),
    }


def main():
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--forward", type=Path, required=True)
    arg.add_argument("--intake", type=Path, required=True)
    arg.add_argument("--public", type=Path, default=ROOT / "reports/section78")
    args = arg.parse_args()
    print(
        json.dumps(
            run(args.forward, args.intake, args.public),
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
