"""Re-derive issued prospective mixtures and lists directly from earlier credited plays."""

import argparse
from collections import Counter, defaultdict
from email.utils import parsedate_to_datetime
from fractions import Fraction
import gzip
import json
from pathlib import Path
from statistics import median

from .s77_qa import ROOT, check, instant, packed, sha, unique
from .s78_qa_grid import digest, rows
from .s78_qa import ReferenceHistory


def token(obj):
    return sha(packed(obj) + b"\n")


def rational(obj):
    if obj is None:
        return None
    check(
        len(obj) == 2 and type(obj[0]) is int and type(obj[1]) is int and obj[1] > 0,
        "Invalid fractional pair",
    )
    return Fraction(*obj)


def run(directory, parent, intake, publication):
    public = json.loads((publication / "forward-issue.json").read_bytes())
    witness = json.loads((publication / "forward-witness.json").read_bytes())
    reg = json.loads((publication / "forward-registration.json").read_bytes())
    contracts = reg["week13_source"]
    body = gzip.decompress((directory / "issued.json.gz").read_bytes())
    issue = json.loads(body)
    check(
        sha(body)
        == public["private_packet_sha256"]
        == witness["private_packet_sha256"],
        "Changed issue body",
    )
    check(
        digest(publication / "forward-issue.json") == witness["public_sha256"],
        "Wrong first witnessed public issue",
    )
    for stamp in ("github_contents_date", "github_raw_date"):
        if stamp not in witness:
            stamp = {
                "github_contents_date": "contents_date",
                "github_raw_date": "raw_date",
            }[stamp]
        check(
            instant(issue["issued_at"])
            <= parsedate_to_datetime(witness[stamp])
            < instant(public["cohort_first_kickoff"]),
            "Late issue or backdated witness",
        )
    original_gzip = parent.read_bytes()
    original_content = gzip.decompress(original_gzip)
    portable_sha = "cfa34a1232a4289eec8b9bd8a1aeb2940cf8ff61d71ddf99a9b3db5dd5c0af05"
    check(
        sha(original_content) == contracts["original_private_content"]
        or sha(original_gzip) == portable_sha,
        "Parent packet differs from both authorized original and price-minimized transports",
    )
    prior = json.loads(original_content)
    check(
        token([c["offer_id"] for c in prior["cases"]])
        == contracts["original_case_order"],
        "Different parent subjects",
    )
    old = unique(prior["cases"], lambda c: c["offer_id"])
    idx = unique(issue["cases"], lambda c: c["offer_id"])
    check(
        list(old) == list(idx) and len(idx) == public["case_count"],
        "Changed or duplicated offer order",
    )
    check(token(issue["lists"]) == public["ordered_membership_sha256"], "Unbound list")
    meta = json.loads((ROOT / "reports/section78/grid-registration.json").read_text())[
        "source"
    ]
    for name in ("history", "schedule"):
        check(
            digest(intake / (name + ".ndjson.gz")) == meta[name],
            "Historical source mismatch",
        )
    history = ReferenceHistory(
        rows(intake / "history.ndjson.gz"), rows(intake / "schedule.ndjson.gz")
    )
    counts = Counter()
    ranks = defaultdict(list)
    for oid, c in idx.items():
        o = old[oid]
        check(all(c[k] == v for k, v in o.items() if k in c), "Changed offer metadata")
        check(
            token([o["options"][s]["id"] for s in ("over", "under")])
            == c["option_commitment"],
            "Changed option identity",
        )
        source = o["windows"]["all"]
        check(
            token(source) == c["history_evidence_sha256"], "Changed original evidence"
        )
        check(
            instant(c["source_observed"])
            <= instant(prior["issued_at"])
            < instant(issue["issued_at"])
            < instant(c["kickoff"]),
            "Forecast clock mismatch",
        )
        own = sorted(
            (
                r
                for r in history.players_by_team.get(
                    (c["season"], c["gsis"], c["team"], c["role"]), ()
                )
                if r["week"] < c["week"]
            ),
            key=lambda r: (r["week"], r["game"]),
        )
        line, cat = c["line"], c["category"]
        y = [r["stats"][cat] for r in own if r["stats"].get(cat) is not None]
        snaps = [r["snaps"] for r in own[-3:]]
        expected = (
            median(snaps)
            if len(snaps) == 3 and all(x is not None and x > 0 for x in snaps)
            else None
        )
        by_game = {}
        for week, event in history.club_games[c["season"], c["opponent"]]:
            if week >= c["week"] or expected is None:
                continue
            eligible = {
                r["gsis"]: r["stats"][cat]
                for r in history.donors.get(
                    (c["season"], c["opponent"], c["role"], event), ()
                )
                if r["stats"].get(cat) is not None
                and r["snaps"] is not None
                and expected / 2 <= r["snaps"] <= expected * 2
            }
            if eligible:
                peers = history.donors[c["season"], c["opponent"], c["role"], event]
                by_game[peers[0]["game"]] = eligible
        check(
            sorted(r["game"] for r in own) == sorted(source["player_games"])
            and expected == source["expected_snaps"],
            "Wrong personal history",
        )
        check(
            {g: sorted(v) for g, v in by_game.items()}
            == {g: sorted(v) for g, v in source["peer_ids"].items()},
            "Wrong peer/game donors",
        )
        p = Fraction(2 + sum(t > line for t in y), 4 + len(y)) if len(y) >= 3 else None
        g = [(sum(t > line for t in a.values()), len(a)) for a in by_game.values()]
        d = (
            (2 + sum(Fraction(h, n) for h, n in g)) / (4 + len(g))
            if len(g) >= 3
            else None
        )
        check(
            rational(c["components"]["player"]) == p
            and rational(c["components"]["defense"]) == d,
            "Changed rational source components",
        )
        counts["case_components"] += 2
        counts["credited_peer_occurrences"] += sum(n for _, n in g)
        for model, prob in (
            ("neutral", Fraction(1, 2)),
            ("player", p),
            ("p75d25", (3 * p + d) / 4 if p is not None and d is not None else None),
            ("p50d50", (p + d) / 2 if p is not None and d is not None else None),
        ):
            heard = c["methods"][model]
            side = (
                None
                if prob is None or prob == Fraction(1, 2)
                else "over"
                if prob > Fraction(1, 2)
                else "under"
            )
            check(
                (heard is None and prob is None)
                or heard is not None
                and rational(heard["over"]) == prob
                and heard["side"] == side,
                "Different frozen probability or direction",
            )
            if side is not None:
                ranks[model, side].append((abs(prob - Fraction(1, 2)), oid, c["gsis"]))
            counts["exact_forecast_checks"] += 1
        raw = c["methods"]["raw"]
        check(raw == o["decisions"]["raw"], "Changed provider reference")
        if raw and raw["side"] in ("over", "under"):
            ranks["raw", raw["side"]].append((raw["rank_score"], oid, c["gsis"]))
    lists = unique(issue["lists"], lambda x: (x["model"], x["side"], x["capacity"]))
    for model in ("player", "p75d25", "p50d50", "raw"):
        for side in ("over", "under", "mixed"):
            possible = sum(
                (
                    ranks[model, k]
                    for k in (("over", "under") if side == "mixed" else (side,))
                ),
                [],
            )
            winning = {}
            for score, oid, p in sorted(possible, key=lambda x: (-x[0], x[1])):
                winning.setdefault(p, oid)
            for n in (1, 3, 6, 10, 12, 20):
                check(
                    lists[model, side, n]["ordered"] == list(winning.values())[:n],
                    "Altered or duplicate list member",
                )
                counts["ordered_lists"] += 1
    check(counts["ordered_lists"] == len(lists), "Extra undocumented list")
    return dict(
        checked=dict(counts),
        issue_sha256=sha(body),
        witness_public_sha256=witness["public_sha256"],
        cases=len(idx),
        games=len({c["game"] for c in idx.values()}),
        players=len({c["gsis"] for c in idx.values()}),
        status="Source-credit and independent Git-clock replay. Historical mixture and prospective empirical laws have separate identities. No target outcomes used.",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private", type=Path, required=True)
    p.add_argument("--parent", type=Path, required=True)
    p.add_argument("--intake", type=Path, required=True)
    p.add_argument("--public", type=Path, default=ROOT / "reports/section78")
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    result = run(a.private, a.parent, a.intake, a.public)
    a.out.write_bytes(packed(result) + b"\n")
    print(result["checked"])
