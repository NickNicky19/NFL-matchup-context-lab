"""Issue the registered one-slate editorial statistical forecast and verify its original bytes."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

from .reproduce_rates import team_code
from .s77_windows import ROOT, digest, encode
from .s81a_licensed import NICK
from .s81a_recovered import MODELS, TRAIN, direction
from .s82_eval import attach_laws, stamp
from .s82_eval_october import donors
from .sources import immutable_write

NAME = "s82-w13-first-party-editorial-statistical-forecast-v1"
REG = "8852c155cfdc3c100d93c0e89596970a322941b5c14aa055cebf72cb14d1b6ca"
READBACK = "b0fa5ac7c77b2ef97225de0feaf26eff2061094b"
BINDINGS = "9ca25207a709458ffef3685fb07bc9b27fbfddfd7319ea38605abd87cefa84c8"
PROJECTION = "753c178a4d1b1b1b6a98b76d52c834f6bd4b86b659b6d7d83d4e5c7cfac706b9"
MARKETS = {
    "Pass Yards": "pass_yd",
    "Pass Completions": "pass_cmp",
    "Rush Yards": "rush_yd",
    "Rec Yards": "rec_yd",
    "Receptions": "rec",
    "Recs": "rec",
    "Anytime TDs": "anytime_td",
}
PUBLIC = ROOT / "reports/section82"


def orders(rows):
    result = []
    for name in MODELS:
        candidates = {"over": [], "under": []}
        for r in rows:
            if r["status"] != "supported":
                continue
            law = [Fraction(v) for v in r["laws"][name]]
            side = direction(law)
            if side:
                key = (
                    -law[2 if side == "over" else 0],
                    r["athlete"],
                    r["event"],
                    r["category"],
                    Fraction(r["line"]),
                    r["case"],
                )
                candidates[side].append(key)
        for side, items in candidates.items():
            members = []
            seen = set()
            for _, ath, _, _, _, i in sorted(items):
                if ath in seen:
                    continue
                members.append(i)
                seen.add(ath)
                if len(members) == 6:
                    break
            result.append(
                dict(
                    method=name,
                    statistical_side=side,
                    members=members,
                    requested=6,
                    unfilled=6 - len(members),
                    selectable_venue_slots=0,
                )
            )
    return result


def reconstruct(sources, census, public, issued_at):
    registered = public / "editorial-shadow-registration.json"
    custody = public / "editorial-registration-readback.json"
    r = json.loads(custody.read_bytes())
    if (
        digest(registered) != REG
        or r["commit"] != READBACK
        or len(r["files"]) != 1
        or r["files"][0]["sha256"] != REG
    ):
        raise ValueError("Unverified registered law identity")
    src = sources / "editorial-projections.json"
    bound = sources / "editorial-bindings.json"
    if (
        digest(src) != PROJECTION
        or digest(bound) != BINDINGS
        or digest(census) != TRAIN
    ):
        raise ValueError("Changed source, identity or prior-season donor corpus")
    raw = json.loads(src.read_bytes())
    bindings = json.loads(bound.read_bytes())
    observed = datetime.strptime(raw["observed"], "%Y-%m-%d %H:%M:%S UTC").replace(
        tzinfo=timezone.utc
    )
    issued = stamp(issued_at)
    if not observed <= stamp(r["readback_utc"]) < issued:
        raise ValueError("Source/readback/issuance chronology conflict")
    rows = []
    seen = set()
    for projection, n in zip(raw["rows"], bindings, strict=True):
        if (
            any(n[k] != v for k, v in projection.items())
            or n["source_observation"] != raw["observed"]
        ):
            raise ValueError("Unbound or conflicting editorial transcription")
        t, opp = team_code(NICK[n["team"]]), team_code(NICK[n["opponent"]])
        season, week, away, home = n["game"].split("_")
        if (
            (season, week) != ("2026", "13")
            or {team_code(away), team_code(home)} != {t, opp}
            or not n["player"].startswith("00-")
        ):
            raise ValueError("Incorrect week, game, teams or player join")
        if any(
            n[k] is not None
            for k in (
                "market_period",
                "original_quote_clock",
                "quoted_side",
                "settlement",
            )
        ):
            raise ValueError("Changed editorial source qualification")
        cat = MARKETS[n["market"]]
        k = (n["player"], n["game"], cat, Fraction(n["threshold"]))
        if k in seen:
            raise ValueError("Repeated editorial athlete-game term")
        seen.add(k)
        case = sha256(
            encode(
                [
                    NAME,
                    PROJECTION,
                    n["article"],
                    n["line_reference"],
                    n["player"],
                    n["game"],
                    cat,
                    n["threshold"],
                ]
            )
        ).hexdigest()
        status = (
            "elapsed"
            if stamp(n["kickoff"]) <= issued
            else "unsupported"
            if cat == "anytime_td"
            else "eligible"
        )
        rows.append(
            dict(
                case=case,
                athlete=n["player"],
                team=t,
                opponent=opp,
                position=n["role"],
                event=n["game"],
                kickoff=n["kickoff"],
                season=2026,
                week=13,
                category=cat,
                line=n["threshold"],
                statistical_period="full-game",
                period_evidence="explicit research assumption",
                venue_period=None,
                venue_sides=[],
                venue_settlement=None,
                tier=n["tier"],
                article=n["article"],
                line_reference=n["line_reference"],
                status=status,
                positive_offense_required=True,
                points={},
                laws={},
            )
        )
    eligible = [r for r in rows if r["status"] == "eligible"]
    for term in eligible:
        term.update(
            frame="editorial-statistical",
            book="PrizePicks Playbook editorial",
            observations={},
        )
    attach_laws(eligible, census, donors(census))
    for term in eligible:
        term["status"] = (
            "supported" if all(m in term["laws"] for m in MODELS) else "unsupported"
        )
        del term["observations"]
    return dict(
        id=NAME,
        issued_at=issued_at,
        source_observed=observed.isoformat(),
        registration=REG,
        source_locks=dict(
            projection=PROJECTION,
            bound_terms=BINDINGS,
            earlier_statistics=TRAIN,
            registration_commit=READBACK,
            readback=digest(custody),
        ),
        probability_order=["less", "equal", "more"],
        predictions=rows,
        statistical_orders=orders(rows),
    )


def commitment(issue):
    raw = encode(issue)
    rows = issue["predictions"]
    supported = [r for r in rows if r["status"] == "supported"]
    return dict(
        schema="s82-editorial-prekickoff-commitment/1",
        id=NAME,
        private_issue_sha256=sha256(raw).hexdigest(),
        private_bytes=len(raw),
        registration_sha256=REG,
        issued_utc=issue["issued_at"],
        source_observed_utc=issue["source_observed"],
        source_locks=issue["source_locks"],
        source="PrizePicks Playbook, two first-party December 5 public articles; this issue interprets their quoted numbers as full-game statistical thresholds.",
        source_terms=len(rows),
        distinct_games=len({r["event"] for r in rows}),
        athletes=len({r["athlete"] for r in rows}),
        forecast_terms=len(supported),
        supported_games=len({r["event"] for r in supported}),
        direct_personal=sum(not r["personal_fallback"] for r in supported),
        personal_league_fallback=sum(r["personal_fallback"] for r in supported),
        status_counts=dict(Counter(r["status"] for r in rows)),
        by_category=dict(Counter(r["category"] for r in supported)),
        earliest_kickoff=min(r["kickoff"] for r in rows),
        model_term_forecasts=sum(len(r["laws"]) for r in rows),
        statistical_order_sha256=sha256(
            encode(issue["statistical_orders"])
        ).hexdigest(),
        venue_selection_slots=0,
        venue_settlements=0,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sources", type=Path, required=True)
    p.add_argument("--census", type=Path, required=True)
    p.add_argument("--private", type=Path, required=True)
    p.add_argument("--public", type=Path, default=PUBLIC)
    p.add_argument("--verify-only", action="store_true")
    a = p.parse_args()
    file = a.private / "issue.json"
    out = a.public / "editorial-shadow-commitment.json"
    if a.verify_only:
        original = json.loads(file.read_bytes())
        rebuilt = reconstruct(a.sources, a.census, a.public, original["issued_at"])
        if file.read_bytes() != encode(rebuilt) or out.read_bytes() != encode(
            commitment(rebuilt)
        ):
            raise ValueError("Sealed editorial issue or external commitment mismatch")
    else:
        if file.exists() or out.exists():
            raise ValueError(
                "This one-slate issue is already present. Verify its original bytes."
            )
        issue = reconstruct(
            a.sources, a.census, a.public, datetime.now(timezone.utc).isoformat()
        )
        if any(
            stamp(r["kickoff"]) <= datetime.now(timezone.utc)
            for r in issue["predictions"]
            if r["status"] == "supported"
        ):
            raise ValueError("Kickoff elapsed while computing issue")
        immutable_write(file, encode(issue))
        immutable_write(out, encode(commitment(issue)))
    print(digest(file), digest(out))


if __name__ == "__main__":
    main()
