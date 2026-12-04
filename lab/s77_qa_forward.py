"""Independent validation of the original Section 77 partial-slate packet and its first Git witness."""

import argparse
from copy import deepcopy
from collections import defaultdict
from email.utils import parsedate_to_datetime
from fractions import Fraction
from statistics import median
import gzip
import hashlib
import json
from pathlib import Path

from .s77_qa import ROOT, check, checked_json, instant, packed, sha, unique

NATIVE = dict(
    pass_att="passing_attempts",
    pass_cmp="pass_completions",
    pass_int="interceptions",
    pass_td="passing_touchdowns",
    pass_yd="passing_yards",
    rush_yd="rushing_yards",
    rush_att="rushing_attempts",
    rec="receptions",
    rec_yd="receiving_yards",
    rush_rec_yd="rushing_and_receiving_yards",
)


def safe_bytes(v):
    return packed(v) + b"\n"


def frame(pub, witness, pack, sources, meta, facts):
    cases = pack["cases"]
    epoch = instant(pack["issued_at"])
    first = instant(pub["cohort_first_kickoff"])
    check(
        pub["issued_at"] == pack["issued_at"] == witness["issued_utc"],
        "Issued clock changed",
    )
    for clock in ("github_contents_date", "github_raw_date"):
        check(
            epoch <= parsedate_to_datetime(witness[clock]) < first,
            "First GitHub observation after deadline or before issuance",
        )
    check(
        epoch <= instant(witness["observed_utc"]) < first,
        "Post-deadline or backdated capture",
    )
    check(
        sha(safe_bytes(pack))
        == witness["private_content_sha256"]
        == pub["private_packet_sha256"],
        "Altered issued body",
    )
    check(
        sha(safe_bytes(pub)) == witness["public_sha256"]
        and hashlib.sha1(
            b"blob " + str(len(safe_bytes(pub))).encode() + b"\0" + safe_bytes(pub)
        ).hexdigest()
        == witness["blob"],
        "Altered public source binding",
    )
    check(
        sha(safe_bytes(pack["lists"]))
        == witness["ordered_sha256"]
        == pub["ordered_membership_sha256"],
        "Altered ordered lists",
    )
    check(
        sha(safe_bytes([c["offer_id"] for c in cases]))
        == witness["case_sha256"]
        == pub["case_identity_sha256"],
        "Altered case identities",
    )
    check(pub["observations"] == meta, "Lock differs from witnessed public release")
    check(
        sha(safe_bytes(meta)) == pack["source_lock_sha256"],
        "Source-lock content is unbound",
    )
    for n, r in meta["inputs"].items():
        check(
            r["status"] == 200
            and instant(r["started"]) <= instant(r["observed"]) <= epoch,
            "Late original HTTP source",
        )
        check(
            parsedate_to_datetime(r["date"]) <= epoch,
            "Source HTTP service clock is after issuance",
        )
    rev = meta["revision"]
    check(
        sources["website-board-commit"][0]["sha"] == rev
        and f"/{rev}/output/data/week.json" in meta["inputs"]["website-board"]["url"],
        "Source board revision differs",
    )
    games = unique(facts["games"], lambda g: g["event"])
    espn = unique(sources["espn-scoreboard"]["events"], lambda e: str(e["id"]))
    board = unique(sources["website-board"]["games"], lambda g: str(g["id"]))
    roster = {
        (str(r["sleeper_id"]), r["gsis_id"], r["position"], r["team"])
        for r in facts["roster"]
    }
    eligible = {
        eid
        for eid, g in games.items()
        if eid != "401873096" and instant(g["kickoff"]) > epoch
    }
    check(
        len(eligible) == pub["eligible_games"] == 13
        and set(pub["games"]) == {games[e]["game"] for e in eligible},
        "Invalid eligible slate or included closed event",
    )
    for eid in eligible:
        e = espn[eid]
        g = games[eid]
        b = board[eid]
        check(
            e["status"]["type"]["state"] == b["state"] == "pre"
            and not b["completed"]
            and instant(g["kickoff"]) == instant(e["date"]) == instant(b["kickoff"])
            and (e["season"]["year"], e["season"]["type"], e["week"]["number"])
            == (2026, 2, 13),
            "Wrong game or nonpregame source",
        )
    opts = {}
    for group in sources["native-regular"]:
        for o in group["options"]:
            if not o.get("line_id"):
                continue
            o_key = str(o["line_id"])
            if o_key not in opts:
                opts[o_key] = (group, o)
            else:
                check(opts[o_key] == (group, o), "Conflicting exact native line ID")
    unique(cases, lambda c: c["offer_id"])
    source_ids = set()
    for c in cases:
        eid = c["event"]
        g = games[eid]
        check(
            eid in eligible
            and c["game"] == g["game"]
            and instant(c["kickoff"]) == instant(g["kickoff"])
            and c["category"] in NATIVE
            and c["period"] == "FULL",
            "Wrong event, kickoff, period or category",
        )
        check(
            (c["player"], c["gsis"], c["role"], c["team"]) in roster,
            "Wrong native/GSIS identity",
        )
        check(
            c["source_observed"] == meta["inputs"]["native-regular"]["observed"]
            and 0
            < c["source_updated_ms"]
            <= instant(c["source_observed"]).timestamp() * 1000
            and instant(c["source_observed"]) < epoch,
            "Late or altered native source update",
        )
        check(
            set(c["options"]) == {"over", "under"}
            and c["line"] >= 0
            and c["line"] % 1 == 0.5,
            "Inactive or mismatched paired option",
        )
        for side, record in c["options"].items():
            check(record["id"] not in source_ids, "Duplicate exact native side")
            source_ids.add(record["id"])
            group, o = opts[record["id"]]
            market = f"{NATIVE[c['category']]}_over_under_player_{c['player']}"
            check(
                group["market_type"] == o["market_type"] == market
                and o.get("metadata") in ({}, None)
                and o["outcome"] == side
                and o["outcome_value"] == c["line"]
                and str(o["game_id"]) == g["sleeper_game"]
                and str(o["subject_id"]) == c["player"]
                and o["subject_position"] == c["role"]
                and (
                    o["status"],
                    o["line_type"],
                    o["game_status"],
                    o["subject_type"],
                    o["outcome_type"],
                )
                == ("active", "normal", "pre_game", "player", "over_under")
                and float(o["payout_multiplier"]) == record["source_multiplier"]
                and group["updated_at"] == c["source_updated_ms"],
                "Original full-game native side identity/price/period differs",
            )
        for w, s in c["windows"].items():
            min_week = 1 if w == "all" else 13 - int(w)
            for game in list(s["player_games"]) + list(s["peer_ids"]):
                check(
                    isinstance(game, str) and min_week <= int(game.split("_")[1]) < 13,
                    "Future event or earlier-than-window game in prospective features",
                )
    arm_order = {a for c in cases for a in c["decisions"]}
    expected = set(
        (a, s, n)
        for a in arm_order
        for s in ("over", "under", "mixed")
        for n in (6, 12)
    )
    order = unique(pack["lists"], lambda x: (x["model"], x["side"], x["capacity"]))
    check(set(order) == expected, "Missing or duplicated prospective order")
    for (a, side, n), obj in order.items():
        members = []
        rows = sorted(
            (
                (-v["rank_score"], c["offer_id"], c["gsis"])
                for c in cases
                if (v := c["decisions"].get(a))
                and v["side"]
                and (side == "mixed" or side == v["side"])
            )
        )
        seen = set()
        for _, case, person in rows:
            if person not in seen:
                seen.add(person)
                members.append(case)
            if len(members) == n:
                break
        check(
            members == obj["ordered"],
            "Changed ordinal membership or replacement of abstention",
        )
    return dict(
        qualified_games=len(eligible),
        excluded_started_games=1,
        forecast_cases=len(cases),
        source_side_ids=len(source_ids),
        all_predeadline_source_bodies=len(sources),
        verified_venue_settlements=0,
        exact_ordered_lists=len(order),
        issued_at=pack["issued_at"],
        first_remote=witness["github_contents_date"],
        first_kickoff=pub["cohort_first_kickoff"],
        public_sha256=witness["public_sha256"],
        immutable_implementation_witness=witness["commit"],
        scope="Private side/price and event/roster confirmation. All grades in this partial-slate audit remain prospective.",
    )


def exact_scores(cases, historical, amendments):
    """Calculate smoothed rates from individual source credits and equal NFL games as fractions."""
    team = lambda raw: {"JAC": "JAX", "LAR": "LA", "WSH": "WAS"}.get(raw, raw)
    roles = {
        (x["event"], team(x["team"]), str(p)): v
        for x in amendments["sides"]
        for p, v in x["roles"].items()
    }
    people = defaultdict(list)
    peers = defaultdict(list)
    for h in sorted(historical, key=lambda r: (r["week"], r["event"], r["gsis_id"])):
        if (
            h["season"] != 2026
            or h["week"] >= 13
            or h["appearance"] != "Positive offensive participation"
        ):
            continue
        club = team(h["team"])
        p = h["gsis_id"]
        pos = roles.get((h["event"], club, p), h["position"])
        vals = dict(h["periods"]["FULL"])
        vals["rush_rec_yd"] = (
            (vals["rush_yd"] + vals["rec_yd"])
            if all(vals.get(k) is not None for k in ("rush_yd", "rec_yd"))
            else None
        )
        sample = (h["event"], h["week"], p, h.get("offense_snaps"), vals)
        people[p, club, pos].append(sample)
        peers[team(h["opponent"]), pos].append(sample)
    count = 0
    donors = 0
    directions = []
    for c in cases:
        for span, s in c["windows"].items():
            lo = 1 if span == "all" else 13 - int(span)
            individual = [
                r for r in people[c["gsis"], c["team"], c["role"]] if r[1] >= lo
            ]
            snaps = [r[3] for r in individual[-3:]]
            est = (
                median(snaps)
                if len(snaps) == 3 and all(k is not None and k > 0 for k in snaps)
                else None
            )
            check(
                (len(individual), est) == (s["player_appearances"], s["expected_snaps"])
                and [r[0] for r in individual] == s["player_games"],
                "Wrong earlier individual history",
            )
            cat = c["category"]
            line = c["line"]
            ys = [r[4][cat] for r in individual if r[4].get(cat) is not None]
            grouped = defaultdict(list)
            for g, w, p, work, v in peers[c["opponent"], c["role"]]:
                if (
                    w >= lo
                    and work is not None
                    and est is not None
                    and est / 2 <= work <= 2 * est
                    and v.get(cat) is not None
                ):
                    grouped[g].append((p, v[cat]))
            check(
                {g: [p for p, _ in rs] for g, rs in grouped.items()} == s["peer_ids"],
                "Wrong comparable offensive appearances",
            )
            n = len(ys)
            ng = len(grouped)
            donors += sum(map(len, grouped.values()))
            own = Fraction(2 + sum(v > line for v in ys), 4 + n) if n >= 3 else None
            df = (
                Fraction(
                    2
                    + sum(
                        Fraction(sum(v > line for p, v in g), len(g))
                        for g in grouped.values()
                    ),
                    4 + ng,
                )
                if ng >= 3
                else None
            )
            for arm, score in (
                ("player", own),
                ("defense", df),
                (
                    "mixed",
                    (own + df) / 2 if own is not None and df is not None else None,
                ),
            ):
                val = c["decisions"][arm + "-" + span]
                check(
                    (val is None) == (score is None),
                    "Different earlier-only count threshold",
                )
                if score is not None:
                    check(
                        abs(val["over_score"] - float(score)) < 1e-12,
                        "Different issued statistical rate",
                    )
                    side = (
                        "over"
                        if score > Fraction(1, 2)
                        else "under"
                        if score < Fraction(1, 2)
                        else None
                    )
                    if val["side"] != side:
                        directions.append(
                            dict(
                                arm=arm,
                                span=span,
                                offer_commitment=c["offer_id"],
                                issued=val["side"],
                                exact=side,
                            )
                        )
                count += 1
    return dict(
        checked_forecast_scores=count,
        qualified_comparable_player_game_occurrences=donors,
        exact_fraction_direction_discrepancies=directions,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence", required=True, type=Path)
    p.add_argument("--public", required=True, type=Path)
    a = p.parse_args()
    base = a.evidence / "section77/forward"
    cap = base / "current-intake"
    pub = checked_json(ROOT / "reports/section77/forward-issue.json")
    witness = checked_json(ROOT / "reports/section77/forward-witness.json")
    meta = checked_json(cap / "source-lock.json")
    sources = {}
    for n, r in meta["inputs"].items():
        b = gzip.decompress((cap / (n + ".json.gz")).read_bytes())
        check(
            sha(b) == r["sha256"] and len(b) == r["bytes"], "HTTP body digest differs"
        )
        sources[n] = json.loads(b)
    facts = checked_json(
        a.evidence / "ranking-supplement/market/minimal-market-facts.json.gz",
        pub["registered_inputs"]["roster_schedule_facts_gzip_sha256"],
    )
    pack = checked_json(base / "issued.json.gz", pub["private_gzip_sha256"])
    res = frame(pub, witness, pack, sources, meta, facts)
    hist = checked_json(
        a.evidence / "audit4/expanded/derived_players.json",
        pub["registered_inputs"]["prior_credited_player_games_sha256"],
    )
    roles = checked_json(
        ROOT / pub["registered_inputs"]["role_amendment"], pub["role_source_sha256"]
    )
    res["exact_score_recheck"] = exact_scores(pack["cases"], hist, roles)
    failures = {}

    def rejected(name, fn):
        try:
            fn()
        except ValueError as err:
            failures[name] = str(err)
        else:
            raise ValueError("Unqualified forward mutation accepted: " + name)

    # Verify independently witnessed data rejects post-deadline or identity changes.
    day_after = "Mon, 07 Dec 2026 18:00:00 GMT"
    rejected(
        "changed first service observation",
        lambda: frame(
            pub,
            witness | {"github_contents_date": day_after},
            pack,
            sources,
            meta,
            facts,
        ),
    )
    rejected(
        "changed first issue clock",
        lambda: frame(
            pub,
            witness,
            pack | {"issued_at": "2026-12-07T01:00:00Z"},
            sources,
            meta,
            facts,
        ),
    )
    case = pack["cases"][0].copy()
    case["kickoff"] = "2026-12-07T00:10:00Z"
    rejected(
        "changed forecast event kickoff",
        lambda: frame(
            pub,
            witness,
            pack | {"cases": [case, *pack["cases"][1:]]},
            sources,
            meta,
            facts,
        ),
    )
    roster_case = pack["cases"][0]
    fewer = [
        r
        for r in facts["roster"]
        if not (
            str(r["sleeper_id"]) == roster_case["player"]
            and r["gsis_id"] == roster_case["gsis"]
        )
    ]
    rejected(
        "omitted exact native player/GSIS roster mapping",
        lambda: frame(pub, witness, pack, sources, meta, facts | {"roster": fewer}),
    )
    # Loss of independent full-game option qualification must be rejected even if preserved offer IDs exist.
    altered = deepcopy(sources["native-regular"])
    changing = next(
        o
        for g in altered
        for o in g.get("options", [])
        if str(o.get("line_id")) == roster_case["options"]["over"]["id"]
    )
    changing["market_type"] = "different_period"
    rejected(
        "changed native period market keeping side ID unchanged",
        lambda: frame(
            pub, witness, pack, sources | {"native-regular": altered}, meta, facts
        ),
    )
    res["adversarial_rejections"] = failures
    remote = a.evidence / "section77/qa/forward-github-independent.json"
    if remote.exists():
        re = checked_json(remote)
        check(
            re["commit"] == witness["commit"]
            and re["git_blob"] == witness["blob"]
            and re["body_sha256"] == witness["public_sha256"]
            and parsedate_to_datetime(re["service_date"])
            < instant(res["first_kickoff"]),
            "Additional GitHub witness failed",
        )
        res["separate_public_contents_confirmation"] = re
    a.public.write_bytes(safe_bytes(res))
    print(res["forecast_cases"], res["source_side_ids"], res["exact_ordered_lists"])


if __name__ == "__main__":
    main()
