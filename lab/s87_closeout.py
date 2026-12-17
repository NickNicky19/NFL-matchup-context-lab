"""Offline W14 closeout from original offers and December 17 final evidence.

Usage: python -m lab.s87_closeout OWNER DEC17_SNAPSHOT EMPTY_PRIVATE_STAGE
Only the public/ and ledger-export/ children contain aggregate candidates.
This module never promotes a ledger pointer or issues a new forecast.
"""
import argparse
from collections import defaultdict
from email.utils import parsedate_to_datetime
import gzip
from hashlib import sha256
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

from . import rs_source, s85_sources as nfl, s86_grades as prior, s86_shadow as shadow
from .evaluate import instant
from .selection_policy import digest, encoded
from .s85_grades import ROOT, compressed, read, records, require, save


GAME = "2026_14_PIT_JAX"
SOURCE = "fd39594520a937a0a0015d3a8246b701e8066f925b20071dd88210d6c178d3e0"
PREPARED = "8aacc094328d0d922b8f9e2b2b201214d9a00bc3df1132db63492dec27f94796"
# Reuse the exact previously witnessed commitments, without new network reads.
LOCKS = {
    78: ("0d333cb3524850458f2c6d1ad212e2ce0f8d6cee4a2cd2c39c74e060b587af67",
         "d2c3b5d5464643f6d5e646071c236301b140ae8afb7e13b22d0a814244cdec33"),
    79: ("13a33d5975fe6f74a14bae22a7c5789a773dd54dea599a9e3396ecc909cefc0b",
         "1ffe1abefb8bc9bba46c30a9b154b03d75ba7d8bbf6e3697f186ba757007be41"),
    80: ("ce6bce84fe4dc2d5b28f344d457c4eed13002869a4903a1c3f2df907570d89a0",
         "1eaf33e53ba27050f567731b540cb1bf8de053dd10d7826f93802e6b66f209bf"),
    84: ("a5fb3ce20e7fe65ecaec082ee386775cd5ef909a0ea41e3b9734a5ad3253bd8b",
         "3e3a2e109032f88f7895d5edbe14f0da2b7e9e327a7fb8a77b240c07044b998c"),
}
PREDECESSORS = {
    "native": "99ea3ecacf034e76a9eed693d68b9f5dd34fd7bac26783d55b011478d25ddf8b",
    "supplemental": "efe33b0de09439e0618444a687dfe1b0b8c4ecc49af18509e6042526151ae31f",
}
OBSERVATIONS = {
    "game.pdf": "ea1a3591d5d83c015838efe25177211034058a9445a99b5617a4182121d75f6a",
    "game.html": "169c267d0ac8b5caeaeef9cdb8118a84b922bd91b60a70f31ef6bcc650c41130",
}
BOOK = {
    "game.pdf": "99144387386db36fd0013c282b2ce404cd325a553ef48da626a1a724e9953e66",
    "game.html": "527423bc0a21ae6186e194dd5b194412f99fc777b7781b8d6fd983d0e865b076",
}


def originals(owner):
    packets, issues = {}, {}
    for n, (issue_sha, trace_sha) in LOCKS.items():
        root = prior.public(n)
        doc, trace = root / "issue.json", root / "witness.json"
        require(sha256(doc.read_bytes()).hexdigest() == issue_sha
                and sha256(trace.read_bytes()).hexdigest() == trace_sha,
                "Original commitment or witness changed")
        packet = prior.original(owner, n) / "issued.json.gz"
        p, pub, witness = read(packet), read(doc), read(trace)
        require(gzip.decompress(packet.read_bytes()) == encoded(p)
                and digest(p) == pub["private_packet_sha256"]
                and instant(pub["issued_at"]) <= instant(witness["observed_at"])
                < instant(pub["cohort_first_kickoff"]), "Frozen issue or witness clock changed")
        packets[n], issues[n] = p, pub
    prior.align(packets[78], [packets[n] for n in (79, 80, 84)])
    cases = packets[78]["cases"]
    require(len({(r["game"], r["gsis"], r["category"]) for r in cases})
            == len(cases) == 513, "Duplicate player-game-stat")
    return packets, issues


def load_snapshot(path, stage):
    src = read(path / "checked-assets.json")
    require(digest(src) == SOURCE, "Wrong December source edition")
    stamp = src["as_of"]
    ptr = dict(revision=src["revision"], receipt_sha256=digest(src))
    prior.intake.validate_source(ptr, encoded(src))
    assets = rs_source.load_assets(2026, path / "stats", src["assets"], path / "stats")
    with TemporaryDirectory(dir=stage) as folder:
        data = rs_source.prepare(assets, 2026, stamp, Path(folder))
    data = prior.rs_refresh.correct_roles(data, season=2026)
    require(digest(data) == PREPARED and set(data["events"]) == set(src["events"]),
            "Prepared grades diverged from the audited source")
    return src, assets, data


def final_table(path, schedule, clock):
    proof = {}
    for name, sha in BOOK.items():
        meta = read(path / (name + ".receipt"))
        body = (path / name).read_bytes()
        require(digest(meta) == OBSERVATIONS[name]
                and meta["sha256"] == sha256(body).hexdigest() == sha
                and len(body) == meta["size"]
                and instant(schedule["kickoff"]) < parsedate_to_datetime(meta["http_date"])
                <= instant(meta["observed"]) <= instant(clock), "Invalid gamebook bytes or clock")
        proof[name] = meta
    require(proof["game.pdf"]["url"].startswith("https://static.www.nfl.com/")
            and proof["game.html"]["url"] == "https://www.nfl.com/games/steelers-at-jaguars-2026-reg-14"
            and proof["game.pdf"]["url"].encode() in (path / "game.html").read_bytes(),
            "Official gamebook not linked to this game")
    text, scores = nfl.gamebook(path / "game.pdf")
    require("12/14/2026" in text and (schedule["away_team"], schedule["home_team"]) == ("PIT", "JAX")
            and scores == [int(schedule[k + "_score"]) for k in ("away", "home")],
            "NFL final differs from game or date")
    box = {}
    for index, _, name, values in nfl.final_rows(text):
        club = ("PIT", "JAX")[index]
        for category, value in values.items():
            key = club, name, category
            require(key not in box, "Ambiguous individual final row")
            box[key] = value
    return box, proof


def one(rows):
    require(len(rows) == 1, "Missing or ambiguous crosswalk")
    return rows[0]


def verify_monday(cases, units, assets, box):
    roster, snaps, weekly = defaultdict(list), defaultdict(list), defaultdict(list)
    names = defaultdict(set)
    for r in records(assets, rs_source.src.ROLE):
        if (r["season"], r["week"], r["game_type"]) == ("2026", "14", "REG"):
            roster[r["team"], r["sleeper_id"]].append(r)
    for r in records(assets, rs_source.src.SNAP):
        if r["game_id"] == GAME:
            snaps[r["team"], r["pfr_player_id"]].append(r)
    for r in records(assets, rs_source.src.PLAYER):
        if r["game_id"] == GAME:
            weekly[r["team"], r["player_id"]].append(r)
            names[r["team"], r["player_name"]].add(r["player_id"])
    checked = []
    for c, (state, actual) in zip(cases, units, strict=True):
        if c["game"] != GAME:
            continue
        t, cat, pid = c["team"], c["category"], c["gsis"]
        r = one(roster[t, c["player"]])
        s = one(snaps[t, r["pfr_id"]])
        p = one(weekly[t, pid])
        name = p["player_name"]
        require(pid == r["gsis_id"] and r["pfr_id"] and c["role"] == r["position"]
                and c["opponent"] == s["opponent"] == p["opponent_team"]
                and names[t, name] == {pid} and int(s["offense_snaps"]) > 0,
                "Monday participation or identity disagreement")
        require(state in prior.g.NUMERIC and type(actual) is int
                and actual == int(p[nfl.WEEKLY_FIELDS[cat]]) == box[t, name, cat],
                "Monday official credit disagreement")
        checked.append(c["offer_id"])
    require(len(set(checked)) == len(checked) == 18, "Incomplete Monday offer census")
    return digest(checked)


def append_units(cases, old, new):
    """Only the Monday event may change. Earlier supplemental evidence survives."""
    updated = []
    for c, old_unit, unit in zip(cases, old, new, strict=True):
        previous = tuple(old_unit)
        if c["game"] == GAME:
            require(previous == ("unresolved", None) and unit[0] in prior.g.NUMERIC,
                    "Not a new Monday decision")
            updated.append(unit)
        else:
            require(unit == previous or unit == ("unresolved", None),
                    "Earlier statistical credit changed")
            updated.append(previous)
    return updated


def copy_ledger(owner, private, n, pub):
    before = prior.original(owner, n) / "ledger"
    stage = prior.original(private, n) / "ledger"
    prev, _, dangling = prior.ledger.reopen(
        before / "grades", issue_sha=digest(pub), input_sha=pub["private_packet_sha256"])
    expected = (ROOT / "reports/section80/forward-grades/2026/w14.json"
                if n == 80 else prior.public(n) / "grades/current.json")
    require(not dangling and prev == read(expected)["private_grade_sha256"],
            "Grade pointer has moved or private ledger incomplete")
    copytree(before, stage)
    return stage


def stage_native(owner, stage, packets, pub, src, labels, grades):
    for n in LOCKS:
        dest = copy_ledger(owner, stage / "private", n, pub[n])
        if n == 80:
            # The ledger adds the predecessor hash to its immutable parent.
            grades[80] = prior.balanced.scored(
                packets[80], pub[80], grades[79], labels, src["as_of"]
            )
            compressed(dest / "labels" / (digest(labels) + ".json.gz"), labels)
            value = prior.ledger.persist(dest / "grades", grades[n], issue_sha=digest(pub[n]),
                                         input_sha=pub[n]["private_packet_sha256"])
        else:
            value = prior.persist(dest, pub[n], grades[n], labels, src)
        grades[n] = value
        view = prior.sanitized(value)
        if n == 80:
            view["primary"] = [{k: v for k, v in r.items() if k != "game_wins_difference"}
                               for r in value["primary"]]
            view["detailed_list_count"] = len(value["lists"])
            view["detailed_lists_sha256"] = digest(value["lists"])
            view["lists"] = [r for r in value["lists"] if r["trial"].endswith("/all") and r["capacity"] == 6]
        save(stage / "ledger-export" / str(n) / (digest(view) + ".json"), view)


def analyze(packets, pub, units, src, finals, at):
    a, labels = prior.mix.score(packets[78], pub[78], units, finals, {}, src, at)
    b, b_labels = prior.residual.scored(packets[79], pub[79], units, src, finals, {}, at)
    c = prior.balanced.scored(packets[80], pub[80], b, labels, at)
    d, d_labels = shadow.score(packets[84], pub[84], units, src, finals, at)
    require(labels == b_labels == d_labels, "Cross-study final labels differ")
    require(len(c["primary"]) == 4 and all(not r[k]["filled"] for r in c["primary"]
            for k in ("website", "challenger")), "Cannot expand Section 80 eligibility")
    lookup = {r["offer_id"]: (r, v) for r, v in zip(packets[78]["cases"], units, strict=True)}
    orders = [shadow.list_grade(t, lookup, finals, t["model"], t["capacity"], t["ordered"])
              for t in packets[78]["lists"]]
    for x, y in zip(orders, a["lists"], strict=True):
        require((x["wins"], x["losses"], x["ordered_membership_sha256"])
                == (y["win"], y["loss"], y["ordered_membership_sha256"]),
                "Section 78 membership or arithmetic mismatch")
    report = dict(
        observed_at=at, source_revision=src["revision"], labels_sha256=digest(labels),
        summary=shadow.tally(list(lookup.values()), finals),
        s78_lists=orders, s78=a["primary"], s78_ordinary=a["ordinary"],
        s79=b["binary"], s79_ordinary=b["ordinary"],
        s80=[{k: v for k,v in r.items() if k != "game_wins_difference"} for r in c["primary"]],
        s84=d["scores"], categories=d["categories"], s84_lists=d["lists"], ordinary=d["ordinary"],
    )
    return report, labels, {78: a, 79: b, 80: c, 84: d}


def run(owner, path, stage):
    require(all(not p.resolve().is_relative_to(ROOT) for p in (owner, path, stage)),
            "Use owner storage outside the repository")
    stage.mkdir(parents=True, exist_ok=False)
    packets, issues = originals(owner)
    cases = packets[78]["cases"]
    src, assets, data = load_snapshot(path, stage)
    at = src["as_of"]
    schedule = prior.g.schedule_for(assets)
    units, finals, held = prior.ledger.outcome_units(data, schedule, cases, at, week=14)
    require(not held and len(finals) == 15, "Incomplete Week 14 finals")
    game = schedule[GAME]
    box, proof = final_table(path, dict(game, kickoff=rs_source.start_utc(game)), at)
    monday = verify_monday(cases, units, assets, box)
    receipt = dict(
        schema="lab-section87-week14-closeout/1", observed_at=at,
        source_revision=src["revision"], source_sha256=digest(src), prepared_sha256=digest(data),
        official=proof, newly_graded_terms=18, monday_order_sha256=monday,
        issues={str(n): dict(issue_sha256=i, witness_sha256=w) for n, (i,w) in LOCKS.items()},
        editions={}, scope="Interim statistics only. No new issues, fits, venue grades or admission.",
    )
    for mode in ("native", "supplemental"):
        prior_file = ROOT / "reports/section86" / (mode + ".json")
        predecessor = read(prior_file)
        old = read(owner / "section86/credit" / (mode + ".json"))
        require(digest(predecessor) == PREDECESSORS[mode]
                and digest(old) == predecessor["source_sha256"]
                and old["case_identity_sha256"] == issues[78]["case_identity_sha256"]
                and instant(old["observed_at"]) < instant(at)
                and set(old["finals"]) == set(finals) - {GAME},
                "Invalid Section 86 predecessor")
        current = append_units(cases, old["units"], units)
        if mode == "native":
            require(current == units, "Native support regressed")
        report, labels, grades = analyze(packets, issues, current, src, finals, at)
        for key in ("s78_lists", "s84_lists"):
            require([x["ordered_membership_sha256"] for x in report[key]]
                    == [x["ordered_membership_sha256"] for x in predecessor[key]],
                    "Replaced original membership")
        if mode == "native":
            stage_native(owner, stage, packets, issues, src, labels, grades)
            receipt["native_chain"] = {str(n): dict(previous=x["previous_grade_sha256"],
                                                      staged=digest(x)) for n,x in grades.items()}
        compressed(stage / "private" / (mode + ".json.gz"), labels)
        report.update(edition=mode, previous_report_sha256=digest(predecessor),
                      previous_evidence_sha256=digest(old))
        save(stage / "public" / (mode + ".json"), report)
        receipt["editions"][mode] = digest(report)
        print(mode, report["summary"], report["s79"])
    save(stage / "public/receipt.json", receipt)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("owner", "snapshot", "stage"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    run(args.owner, args.snapshot, args.stage)
