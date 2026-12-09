"""Owner-local weekly continuation of the fixed Section 79 confirmation on witnessed Section 78 terms."""

import argparse
from collections import defaultdict
from email.utils import parsedate_to_datetime
from fractions import Fraction
import gzip
import json
from pathlib import Path

from . import s77_forward, s77_grade, s77_observe
from . import s78_forward as parent, s78_forward_grade, s78_forward_weekly as weekly
from . import s79_residual as residual, selection_policy as website
from .environment_db import franchise
from .peer_identity import team as canonical_club
from .evaluate import instant
from .s78_prior_sources import read_rows
from .selection_policy import digest, encoded
from .sources import immutable_write

ROOT = parent.ROOT
REPORT = ROOT / "reports/section79"
REG = "21ccac639965d8ca59836a009b0a7386959f274baec6af7e72be8973ad095498"
REG_COMMIT = "de53c0b4a2e0c27f93973cec2d3827c36228a4c0"
DONORS = "5b77e437eaf6034a2dbc9fa3974440d330ef606cf608e6b2d802696006ee63e3"
PRIOR = "2ff2704663a70278e640e6a8d3aeee1b960181de7552bbf55e0a21037db69d4f"
MODEL = "s79-provider-residual-confirmation-v1"


def unpack(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def public_dir(season, week, section=79):
    return ROOT / f"releases/section{section}/forward/{season}/w{week:02d}"


def source_snapshot(old, pub, packet, season, week):
    snaps = [
        p.parent
        for p in old.glob("sources/*/source-lock.json")
        if s77_grade.hashed(p.read_bytes())
        == pub["source"]["parent_source_lock_sha256"]
    ]
    if len(snaps) != 1:
        raise ValueError("Missing or ambiguous canonical weekly source")
    snap = snaps[0]
    _, src = s77_forward.source_files(snap, pub["issued_at"], season=season, week=week)
    components = unpack(snap / "component-inputs.json.gz")
    if [parent.make_case(r) for r in components] != packet["cases"]:
        raise ValueError("Component inputs differ from the witnessed parent")
    hist = snap / "grid-history"
    meta = json.loads((hist / "grid-input.json").read_bytes())
    path = hist / "history.ndjson.gz"
    if (
        digest(meta) != pub["source"]["grid_input_sha256"]
        or s77_grade.hashed(path.read_bytes()) != meta["history"]
    ):
        raise ValueError("Earlier-only official history digest differs")
    history = list(read_rows(path))
    if any(
        r["season"] != season
        or not 0 < r["week"] < week
        or r["event"].split("_")[:2] != [str(season), f"{r['week']:02d}"]
        or r["appearance"] != "Positive offensive participation"
        for r in history
    ):
        raise ValueError(
            "Prior player-game source contains an unqualified appearance or week"
        )
    return src["website-board"], components, history


def recent_donors(prior_cases, history):
    """Derive newly observed positive-use final residuals from intact earlier forecast issues."""
    appearances = {}
    for r in history:
        key = r["event"], r["gsis"], canonical_club(r["team"]), r["role"], canonical_club(r["opponent"])
        if key in appearances:
            raise ValueError("Duplicate prior credited identity")
        appearances[key] = r
    groups = defaultdict(list)
    for c in prior_cases:
        actual = appearances.get(
            (c["game"], c["gsis"], canonical_club(c["team"]), c["role"], canonical_club(c["opponent"]))
        )
        raw = (c["decisions"]["raw"] or {}).get("point")
        y = actual["stats"].get(c["category"]) if actual else None
        if raw is not None and type(y) is int:
            ident = (
                c["season"],
                c["week"],
                c["game"],
                "gsis:" + c["gsis"],
                c["category"],
            )
            groups[ident].append(
                (
                    c["role"],
                    c["team"],
                    residual.frac(raw),
                    Fraction(y),
                    residual.frac(c["windows"]["all"]["expected_snaps"]),
                    residual.frac(c["line"]),
                )
            )
    result = []
    for ident, rows in sorted(groups.items()):
        states = {r[:5] for r in rows}
        if len(states) != 1:
            continue
        role, team, point, outcome, snaps = states.pop()
        cuts = {r[-1] for r in rows}
        prevalence = Fraction(sum(outcome > cut for cut in cuts), len(cuts))
        result.append(
            residual.Donor(*ident, role, team, point, outcome, snaps, prevalence)
        )
    return result


def prior_receptions(path, history):
    if s77_grade.hashed(path.read_bytes()) != PRIOR:
        raise ValueError("Prior-season statistical donors changed")
    current, previous = defaultdict(list), defaultdict(list)
    for r in read_rows(path):
        if r["season"] == 2025 and r["values"].get("rec") is not None:
            previous[r["player"], r["role"]].append(r["values"]["rec"])
    for r in history:
        if r["stats"].get("rec") is not None:
            current[r["gsis"], r["role"], franchise(r["team"])].append(
                r["stats"]["rec"]
            )
    return current, previous


def reception_control(row, prior):
    current, previous = prior
    a = current.get((row["gsis"], row["role"], franchise(row["team"])), ())
    b = previous.get((row["gsis"], row["role"]), ())
    if row["category"] != "rec" or min(len(a), len(b)) < 4:
        return None
    h = sum(i > row["line"] for i in a)
    last = Fraction(sum(i > row["line"] for i in b), len(b))
    return (h + 4 * last) / (len(a) + 4)


def native_view(board, revision, rows):
    reg = json.loads((ROOT / "reports/selections-registration-v1.json").read_bytes())
    engine = board["execution_model"]
    if (
        engine["model"] != website.MODEL
        or engine["engine_sha256"].get("pull/build.py") != reg["build_sha256"]
        or engine["engine_sha256"].get("pull/scoring.py") != reg["scoring_sha256"]
    ):
        raise ValueError("Website selection engine changed")
    cases = website.compile_cases(board, revision)
    ordered = website.ranked(cases, "full")
    original = website.original_picks(board, cases, ordered)
    target_key = lambda r: (
        r["event"],
        r["player"],
        r["category"],
        r["book"],
        r["line"],
    )
    by_terms = {target_key(r): r for r in rows}
    if len(by_terms) != len(rows):
        raise ValueError("Duplicate original book/line identity")
    forecast = {}
    link = {}
    for c in cases:
        key = c["event"], c["player_id"], c["category"], c["book"], c["line"]
        row = by_terms.get(key)
        if not row:
            continue
        if (c["position"], canonical_club(c["team"]), canonical_club(c["opponent"]), instant(c["kickoff"])) != (
            row["role"],
            canonical_club(row["team"]),
            canonical_club(row["opponent"]),
            instant(row["kickoff"]),
        ):
            raise ValueError("Website term clashes with the athlete, game or kickoff")
        forecast[row["offer_id"]] = {
            k: c["arms"][k]["point"] for k in ("none", "half", "full")
        }
        # Earlier native terms must already have been updated by the producer's issue.
        # Equality of two line values alone cannot establish this compatibility.
        if (
            row["source_updated_ms"] / 1000
            <= instant(board["generated_at"]).timestamp()
        ):
            link[c["id"]] = row["offer_id"]
    # Keep every native gate-passing primary offer in source order. Applying the producer's
    # one-athlete consolidation before intersecting support can erase a valid runner-up.
    pool = []
    for c in cases:
        arm = c["arms"]["full"]
        if (
            c["id"] in link
            and all(c["top_gates"].values())
            and arm["score_gate"]
            and arm["margin"] == "under"
        ):
            pool.append(
                dict(
                    offer_id=link[c["id"]],
                    athlete=c["player_id"],
                    event=c["event"],
                    score=arm["rounded_score"],
                    unrounded=arm["scaled_score"],
                )
            )
    first = [
        dict(source_id=v["id"], offer_id=link.get(v["id"]))
        for v in original["under"][:6]
    ]
    return forecast, pool, first


def native_order(pool):
    best = {}
    for row in pool:
        key = row["event"], row["athlete"]
        previous = best.get(key)
        if previous is None or abs(row["unrounded"]) > abs(previous["score"]):
            best[key] = row
    return sorted(best.values(), key=lambda row: -abs(row["score"]))


def membership(cases, native_pool):
    by_id = {c["offer_id"]: c for c in cases}
    order = [r["offer_id"] for r in native_pool]
    if (
        len(by_id) != len(cases)
        or len(set(order)) != len(order)
        or not set(order) <= by_id.keys()
    ):
        raise ValueError("Duplicate or unknown case in prospective ordering")
    pool = [
        r
        for r in native_pool
        if by_id[r["offer_id"]]["probability"].get(residual.PRIMARY) is not None
    ]
    groups = defaultdict(list)
    for row in pool:
        groups[
            Fraction(*by_id[row["offer_id"]]["probability"][residual.PRIMARY])
        ].append(row)
    # Ascending P(Over) is exactly descending P(Under). Run the native comparator on
    # each exact tie group, retaining the stable board order for tied stored scores.
    challenger = [r for p in sorted(groups) for r in native_order(groups[p])]

    def top6(ranked):
        players, result = set(), []
        for item in ranked:
            i = item["offer_id"]
            athlete = by_id[i]["gsis"]
            if athlete not in players:
                result.append(i)
                players.add(athlete)
            if len(result) == 6:
                break
        return result

    return {
        "common-website-first-six-under": top6(native_order(pool)),
        "common-residual-first-six-under": top6(challenger),
    }


def calculate(components, board, source, donors, prior):
    banks = defaultdict(list)
    for d in donors:
        banks[d.category].append(d)
    banks = {cat: residual.ResidualBank(rows) for cat, rows in banks.items()}
    classic, order, original = native_view(
        board, source["upstream_revision"], components
    )
    cases = []
    for row in components:
        c = parent.make_case(row)
        raw = (c["methods"]["raw"] or {}).get("point")
        laws, support = {}, {}
        snaps = residual.frac(row["windows"]["all"]["expected_snaps"])
        p075 = c["methods"]["p75d25"]["over"]
        if raw is not None:
            bank = banks.get(c["category"])
            if bank:
                laws, support = bank.forecast(
                    season=c["season"],
                    week=c["week"],
                    person="gsis:" + c["gsis"],
                    role=c["role"],
                    raw=residual.frac(raw),
                    line=residual.frac(c["line"]),
                    snaps=snaps,
                    p075=Fraction(*p075) if p075 else None,
                )
        probs = {
            a: c["methods"][a]["over"]
            for a in ("neutral", "player", "p75d25", "p50d50")
        }
        for arm in (residual.PRIMARY, residual.CATEGORY, residual.PREV):
            probs[arm] = parent.fraction_pair(laws[arm][0]) if arm in laws else None
        probs["rec-shrink4-last-season"] = parent.fraction_pair(
            reception_control(c, prior)
        )
        cases.append(
            {k: c[k] for k in parent.CASE_FIELDS}
            | dict(
                option_commitment=c["option_commitment"],
                probability=probs,
                literal_provider=raw,
                classic=classic.get(c["offer_id"]),
                support=support,
                residual_point=parent.fraction_pair(laws[residual.PRIMARY][1])
                if residual.PRIMARY in laws
                else None,
            )
        )
    return cases, membership(cases, order), original


def public_issue(packet):
    cases = packet["cases"]
    return dict(
        schema="s79-public-issue/1",
        model=MODEL,
        season=packet["season"],
        week=packet["week"],
        issued_at=packet["issued_at"],
        registration_sha256=REG,
        registration_commit=REG_COMMIT,
        private_packet_sha256=digest(packet),
        case_identity_sha256=digest([r["offer_id"] for r in cases]),
        ordered_membership_sha256=digest(
            [packet["lists"], packet["original_first_six"]]
        ),
        case_count=len(cases),
        supported=sum(
            c["probability"].get(residual.PRIMARY) is not None for c in cases
        ),
        cohort_first_kickoff=min((r["kickoff"] for r in cases), key=instant),
        distinct_games=len({r["game"] for r in cases}),
        distinct_players=len({r["gsis"] for r in cases}),
        filled={k: len(v) for k, v in packet["lists"].items()},
        source=packet["source"],
        comparators="S78 observed mixture and neutral controls, frozen literal provider/Classic terms where matched, prior-season reception shrinkage. No compatible future A/B/C exact-origin comparison without an independently delivered original.",
        native_original_status=dict(
            original=len(packet["original_first_six"]),
            matched=sum(
                r["offer_id"] is not None for r in packet["original_first_six"]
            ),
        ),
    )


def stage(season, week, owner, *, probe=weekly.preflight):
    if season != 2026 or week not in range(14, 19):
        raise ValueError(
            "Original W14–18 season is eligible; future seasons require qualified sources"
        )
    s77_grade.pinned(REPORT / "forward-registration.json", REG)
    owner = parent.private(owner)
    out = owner / "section79/forward/weekly" / str(season) / f"w{week:02d}"
    release = public_dir(season, week)
    with s77_grade.locked_folder(out):
        issued = out / "issued.json.gz"
        if issued.exists():
            packet = unpack(issued)
            public = public_issue(packet)
            if (
                packet["season"] != season
                or packet["week"] != week
                or packet["model"] != MODEL
                or packet["registration_sha256"] != REG
            ):
                raise ValueError("Frozen issue belongs to a different identity")
            if not (release / "issue.json").exists() and instant(
                parent.now()
            ) >= instant(public["cohort_first_kickoff"]):
                raise ValueError("Public issue was missing at deadline")
            immutable_write(release / "issue.json", encoded(public))
            return {"state": "original retained", "public_sha256": digest(public)}
        source = probe(season, week)
        if not source["qualified"]:
            return {"state": "awaiting qualified board", **source}
        p = public_dir(season, week, 78)
        old = owner / "section78/forward/weekly" / str(season) / f"w{week:02d}"
        if not (p / "witness.json").exists():
            progress = weekly.stage(
                season,
                week,
                owner / "section78/forward/weekly",
                p / "issue.json",
                owner / "section77/forward/grading-assets",
                probe=lambda *_: source,
            )
            return {
                "state": "Awaiting original Section 78 pregame publication and witness",
                "parent": progress,
            }
        s78_forward_grade.authenticate_documents(p / "issue.json", p / "witness.json")
        packet, pub, witness = parent.verified_issue(
            old / "issued.json.gz", p / "issue.json", p / "witness.json"
        )
        if instant(parent.now()) >= instant(pub["cohort_first_kickoff"]):
            return {"state": "First frozen parent-slate kickoff elapsed; no new issue"}
        board, components, history = source_snapshot(old, pub, packet, season, week)
        donorfile = owner / "section79/residual/residual-donors.ndjson.gz"
        if s77_grade.hashed(donorfile.read_bytes()) != DONORS:
            raise ValueError("Historical residual donors changed")
        donors = list(residual.read_donors(donorfile))
        # Every added forecast origin is independently persisted before its game. Read W13 once across five overlapping issues.
        original, _ = parent.read_w13(owner / "section77/forward/issued.json.gz")
        prior_cases = list(original["cases"])
        for earlier in range(14, week):
            prefix = public_dir(season, earlier, 78)
            if not (prefix / "witness.json").exists():
                continue
            prev = old.parent / f"w{earlier:02d}"
            s78_forward_grade.authenticate_documents(
                prefix / "issue.json", prefix / "witness.json"
            )
            pkt, pp, _ = parent.verified_issue(
                prev / "issued.json.gz", prefix / "issue.json", prefix / "witness.json"
            )
            _, comps, _ = source_snapshot(prev, pp, pkt, season, earlier)
            prior_cases.extend(comps)
        later = recent_donors(prior_cases, history)
        donors.extend(later)
        prior = prior_receptions(
            owner / "section78/carryover/history.ndjson.gz", history
        )
        cases, lists, original_order = calculate(
            components, board, pub["source"], donors, prior
        )
        # A new status read is necessary because the research issue has its own actual clock.
        url = f"https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?seasontype=2&week={week}&dates={season}"
        snapshot = out / "schedule" / parent.now().replace(":", "-")
        s77_observe.capture(snapshot, "espn-scoreboard", url)
        fresh = unpack(snapshot / "espn-scoreboard.json.gz")
        schedule = parent.schedule_view(fresh, {c["event"] for c in cases})
        receipt = json.loads((snapshot / "espn-scoreboard.receipt.json").read_bytes())
        at = parent.now()
        if not (
            receipt["status"] == 200
            and receipt["url"] == url
            and instant(receipt["started"])
            <= instant(receipt["observed"])
            <= instant(at)
            and parsedate_to_datetime(receipt["date"]) <= instant(at)
            and instant(witness["observed_at"]) <= instant(at)
        ):
            raise ValueError("Late or unqualified service receipt")
        parent.qualify(cases, schedule, receipt["observed"], at, season, week)
        binding = dict(
            parent_issue_sha256=digest(pub),
            parent_witness_sha256=digest(witness),
            board_revision=pub["source"]["upstream_revision"],
            board_issued_at=board["generated_at"],
            outcome_revision=pub["source"]["canonical_outcome_source"],
            donor_archive_sha256=DONORS,
            later_donors=len(later),
            later_donors_sha256=digest([residual.donor_record(d) for d in later]),
            total_donors=len(donors),
            prior_season_sha256=PRIOR,
            grid_input_sha256=pub["source"]["grid_input_sha256"],
            schedule_sha256=receipt["sha256"],
        )
        frozen = dict(
            model=MODEL,
            season=season,
            week=week,
            registration_sha256=REG,
            issued_at=at,
            source=binding,
            cases=cases,
            lists=lists,
            original_first_six=original_order,
            schedule=schedule,
            schedule_observed=receipt["observed"],
        )
        pub = public_issue(frozen)
        immutable_write(issued, gzip.compress(encoded(frozen), mtime=0))
        if instant(parent.now()) >= instant(pub["cohort_first_kickoff"]):
            raise ValueError(
                "Actual local persistence missed the deadline; no public issue"
            )
        immutable_write(release / "issue.json", encoded(pub))
        return {
            "state": "staged; independent public witness required",
            "eligible": len(cases),
            "public_sha256": digest(pub),
        }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("season", type=int)
    p.add_argument("week", type=int)
    p.add_argument("evidence", type=Path)
    a = p.parse_args()
    print(json.dumps(stage(a.season, a.week, a.evidence), sort_keys=True))
