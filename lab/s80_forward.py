"""Freeze the balanced selection study from the original, witnessed weekly source issues."""

from collections import defaultdict
from email.utils import parsedate_to_datetime
from fractions import Fraction
import gzip
import json

from . import s77_grade as ledger, s77_observe, s77_owner_refresh as github
from . import s78_forward as shared, s78_forward_grade, s79_forward as previous
from . import (
    s79_forward_grade as original,
    s79_residual,
    s80_policy as policy,
    selection_policy as native,
)
from .evaluate import instant
from .selection_policy import digest, encoded
from .sources import immutable_revision, immutable_write

ROOT = previous.ROOT
REPORT = ROOT / "reports/section80"
REG_WITNESS_SHA = "9d48b894dd794881f32b986f971e94375aaeafc7b28f0b597c64a253a2172051"
REG_COMMIT = "01a4e0dd5a838d546c16f40b3b85c9296505cdba"
REG = "8949fd5cb5e60aaab9adc6e0ae7705167d32d80bfef153a9553b29de19a3d41e"
MODEL = "s80-balanced-first-six-confirmation-v1"
CAPS = (1, 2, 3, 4, 5, 6, 10, 12, 20)
PRIMARY = ("raw", "residual")
SIDES = ("over", "under")


def read(path):
    return json.loads(path.read_bytes())


def public(season, week):
    return previous.public_dir(season, week, 80)


def owner_dir(evidence, season, week, section=80):
    return (
        shared.private(evidence)
        / f"section{section}/forward/weekly"
        / str(season)
        / f"w{week:02d}"
    )


def live_bytes(relative, commit):
    body, contents = github.get_file(relative, immutable_revision(commit), github.fetch)
    raw, trace = github.fetch(
        f"https://raw.githubusercontent.com/NickNicky19/NFL-matchup-context-lab/{commit}/{relative}",
        maximum=8_000_000,
        accept="application/json",
    )
    if raw != body:
        raise ValueError("Pinned GitHub Contents and raw bytes disagree")
    return raw, contents, trace


def native_terms(board, revision, cases):
    # Also checks the engine and both intact native Top 12 lists on the complete board.
    previous.native_view(board, revision, cases)
    terms = native.compile_cases(board, revision)
    original_lists = native.original_picks(board, terms, native.ranked(terms, "full"))
    linked = {
        (r["event"], r["player"], r["category"], r["book"], r["line"]): r for r in cases
    }
    if len(linked) != len(cases):
        raise ValueError("Duplicate source term")
    rows, names = [], {}
    for term in terms:
        key = tuple(term[k] for k in ("event", "player_id", "category", "book", "line"))
        r = linked.get(key)
        if (
            r is None
            or r["source_updated_ms"] / 1000
            > instant(board["generated_at"]).timestamp()
        ):
            continue
        if r["classic"] != {
            a: term["arms"][a]["point"] for a in ("none", "half", "full")
        }:
            raise ValueError("Incompatible original point or board revision")
        names[term["id"]] = r["offer_id"]
        if all(term["top_gates"].values()) and term["point"] is not None:
            rows.append(
                dict(
                    offer_id=r["offer_id"],
                    athlete=r["gsis"],
                    game=r["game"],
                    category=r["category"],
                    line=term["line"],
                    scale=native.PICK_LIMITS[r["category"]][0],
                    lean=board["categories"][r["category"]]["lean"],
                    index=term["source_indexes"],
                    full=term["point"],
                    half=term["arms"]["half"]["point"],
                    raw=r["literal_provider"],
                    probabilities=r["probability"],
                )
            )
    orders = {
        side: [
            dict(source_id=item["id"], offer_id=names.get(item["id"]))
            for item in original_lists[side]
        ]
        for side in SIDES
    }
    return rows, orders


def selections(rows):
    indices = [tuple(r["index"]) for r in rows]
    if indices != sorted(set(indices)) or len({r["offer_id"] for r in rows}) != len(
        rows
    ):
        raise ValueError("Duplicate or reordered native candidate identities")
    methods = {
        "raw": "raw-provider",
        "residual": "contracted-residual",
        "half": "half-classic",
    }
    methods.update(
        {k: k for r in rows for k in r["probabilities"] if k != s79_residual.PRIMARY}
    )
    methods.update({k: k for k in policy.RANDOM})
    values = defaultdict(dict)
    source = []
    for r in rows:
        i = r["offer_id"]
        source.append(
            dict(
                r, case_id=i, issued=r["full"], literal=r["raw"], lean_margin=r["lean"]
            )
        )
        for method, key in (("website", "full"), ("raw", "raw"), ("half", "half")):
            if r[key] is not None:
                values[method][i] = policy.Value(point=policy.decimal(r[key]))
        for method, pair in r["probabilities"].items():
            if pair is not None:
                p = Fraction(*pair)
                if not 0 <= p <= 1:
                    raise ValueError("Invalid rational probability")
                values["residual" if method == s79_residual.PRIMARY else method][i] = (
                    policy.Value(probability=p)
                )
        for method in policy.RANDOM:
            values[method][i] = policy.Value()

    trials = {}
    for method, algorithm in methods.items():
        for category in ("all", *native.PICK_LIMITS):
            pool = [
                r
                for r in source
                if category in ("all", r["category"]) and r["case_id"] in values[method]
            ]
            for kind, scope in (
                ("complete", "complete-policy"),
                ("ranking", "ranking-only"),
            ):
                for side in ("over", "under", "mixed"):
                    trial = dict(
                        method=method,
                        category=category,
                        side=side,
                        comparison=kind,
                        available=len(pool),
                    )
                    for arm, algo in (
                        ("website", "website"),
                        ("challenger", algorithm),
                    ):
                        v = values["website" if arm == "website" else method]

                        def choose(row):
                            return policy.own(algo, v[row["case_id"]], row)

                        own = [choose(r) for r in pool]
                        use = (
                            [
                                policy.own(
                                    "website", values["website"][r["case_id"]], r
                                )
                                for r in pool
                            ]
                            if kind == "ranking"
                            else own
                        )
                        candidates = [
                            (r, s)
                            for r, s in zip(pool, use, strict=True)
                            if s is not None and side in ("mixed", s)
                        ]
                        order = policy.ranking(algo, candidates, v, scope)
                        trial[arm] = [[r["case_id"], s] for r, s in order[: max(CAPS)]]
                        trial[arm + "_side_pool"] = len(candidates)
                        trial[arm + "_abstentions"] = own.count(None)
                        trial[arm + "_disagreements"] = sum(
                            choose(r) not in (None, s) for r, s in candidates
                        )
                    trials[f"{kind}/{method}/{side}/{category}"] = trial
    return trials


def public_issue(packet):
    rows = packet["cases"]
    if (
        packet["model"],
        packet["registration_sha256"],
        packet["registration_commit"],
    ) != (MODEL, REG, REG_COMMIT):
        raise ValueError("Incorrect registered research identity")
    if not rows or len({r["offer_id"] for r in rows}) != len(rows):
        raise ValueError("Empty or duplicate weekly cases")
    return dict(
        schema="s80-public-issue/1",
        model=MODEL,
        season=packet["season"],
        week=packet["week"],
        issued_at=packet["issued_at"],
        registration_sha256=REG,
        registration_commit=packet["registration_commit"],
        source=packet["source"],
        private_packet_sha256=digest(packet),
        case_identity_sha256=digest([r["offer_id"] for r in rows]),
        ordered_membership_sha256=digest([packet["trials"], packet["original"]]),
        cohort_first_kickoff=min((r["kickoff"] for r in rows), key=instant),
        case_count=len(rows),
        distinct_games=len({r["game"] for r in rows}),
        distinct_players=len({r["gsis"] for r in rows}),
        pre_direction_eligible=len(packet["native"]),
        primary=[
            dict(
                pair=t["method"],
                side=t["side"],
                joint_available=t["available"],
                requested=6,
                challenger_filled=min(6, len(t["challenger"])),
                website_filled=min(6, len(t["website"])),
            )
            for _, t in sorted(packet["trials"].items())
            if t["comparison"] == "complete"
            and t["method"] in PRIMARY
            and t["category"] == "all"
            and t["side"] in SIDES
        ],
    )


def registration():
    receipt = ledger.pinned(
        REPORT / "forward-registration-readback.json", REG_WITNESS_SHA
    )
    if receipt["sha256"] != REG or receipt["commit"] != REG_COMMIT:
        raise ValueError("Unrecognized registration receipt")
    commit = immutable_revision(receipt["commit"])
    raw, _, _ = live_bytes("reports/section80/registration.json", commit)
    if raw != (REPORT / "registration.json").read_bytes() or ledger.hashed(raw) != REG:
        raise ValueError("Preissue registration changed")
    return commit


def stage(evidence, season, week):
    if season != 2026 or week not in range(14, 19):
        raise ValueError(
            "Annual source contracts are currently qualified for 2026 W14–18 only"
        )
    release_dir = public(season, week)
    owner = owner_dir(evidence, season, week)
    with ledger.locked_folder(owner):
        issued = owner / "issued.json.gz"
        if issued.exists():
            packet = previous.unpack(issued)
            if (packet["season"], packet["week"]) != (season, week):
                raise ValueError("Foreign retained issue")
            info = public_issue(packet)
            if not (release_dir / "issue.json").exists() and instant(shared.now()) >= instant(
                info["cohort_first_kickoff"]
            ):
                raise ValueError("Original public commitment missed kickoff")
            immutable_write(release_dir / "issue.json", encoded(info))
            return {"state": "Original retained", "issue_sha256": digest(info)}
        board_check = previous.weekly.preflight(season, week)
        if not board_check["qualified"]:
            return {"state": "Awaiting matching producer board", "source": board_check}
        reg = registration()
        prev = previous.public_dir(season, week)
        if not (prev / "witness.json").exists():
            return {
                "state": "Awaiting Section 79 pregame issue and independent witness",
                "source": board_check,
            }
        original_packet, original_issue, original_witness = original.reopen(
            season, week, owner_dir(evidence, season, week, 79)
        )
        if instant(shared.now()) >= instant(original_issue["cohort_first_kickoff"]):
            return {"state": "Pregame deadline elapsed; no new issue"}
        p78 = previous.public_dir(season, week, 78)
        upstream = owner_dir(evidence, season, week, 78)
        s78_forward_grade.authenticate_documents(
            p78 / "issue.json", p78 / "witness.json"
        )
        pack, pub, witness = shared.verified_issue(
            upstream / "issued.json.gz", p78 / "issue.json", p78 / "witness.json"
        )
        if (
            digest(pub) != original_packet["source"]["parent_issue_sha256"]
            or digest(witness) != original_packet["source"]["parent_witness_sha256"]
        ):
            raise ValueError("Section 79 source does not bind this Section 78 origin")
        board, components, _ = previous.source_snapshot(
            upstream, pub, pack, season, week
        )
        cases = original_packet["cases"]
        if [r["offer_id"] for r in components] != [r["offer_id"] for r in cases]:
            raise ValueError("Prior research origins have incompatible offers")
        native_rows, originals = native_terms(
            board, pub["source"]["upstream_revision"], cases
        )
        parent_cases = {r["offer_id"]: r for r in pack["cases"]}
        for row in native_rows:
            row["probabilities"] = dict(row["probabilities"])
            comps = parent_cases[row["offer_id"]]["components"]
            p, d = comps["player"], comps["defense"]
            row["probabilities"].update(
                defense=d,
                p25d75=shared.fraction_pair((Fraction(*p) + 3 * Fraction(*d)) / 4)
                if p and d
                else None,
            )
            shrunk = row["probabilities"].get(s79_residual.PRIMARY)
            row["probabilities"][s79_residual.LOCAL] = (
                shared.fraction_pair(2 * Fraction(*shrunk) - Fraction(1, 2))
                if shrunk
                else None
            )
        trials = selections(native_rows)
        url = f"https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?seasontype=2&week={week}&dates={season}"
        snap = owner / "schedule" / shared.now().replace(":", "-")
        s77_observe.capture(snap, "espn-scoreboard", url)
        body = previous.unpack(snap / "espn-scoreboard.json.gz")
        trace = read(snap / "espn-scoreboard.receipt.json")
        games = shared.schedule_view(body, {r["event"] for r in cases})
        at = shared.now()
        if not (
            trace["status"] == 200
            and trace["url"] == url
            and instant(trace["started"]) <= instant(trace["observed"]) <= instant(at)
            and parsedate_to_datetime(trace["date"]) <= instant(at)
            and instant(original_witness["observed_at"]) <= instant(at)
            and instant(
                read(REPORT / "forward-registration-readback.json")["observed_at"]
            )
            <= instant(at)
        ):
            raise ValueError("Unqualified pregame schedule or parent receipt")
        shared.qualify(cases, games, trace["observed"], at, season, week)
        packet = dict(
            model=MODEL,
            season=season,
            week=week,
            registration_sha256=REG,
            registration_commit=reg,
            issued_at=at,
            source=dict(
                s79_issue_sha256=digest(original_issue),
                s79_witness_sha256=digest(original_witness),
                s78_issue_sha256=digest(pub),
                board_revision=pub["source"]["upstream_revision"],
                forecast_issued_at=board["generated_at"],
                outcome_revision=pub["source"]["canonical_outcome_source"],
                schedule_sha256=trace["sha256"],
            ),
            schedule=games,
            schedule_observed=trace["observed"],
            cases=cases,
            native=native_rows,
            trials=trials,
            original=originals,
        )
        info = public_issue(packet)
        immutable_write(issued, gzip.compress(encoded(packet), mtime=0))
        if instant(shared.now()) >= instant(info["cohort_first_kickoff"]):
            raise ValueError("Private issue persistence missed kickoff")
        immutable_write(release_dir / "issue.json", encoded(info))
        return {
            "state": "Private packet and public commitment staged; independent pregame readback pending",
            "issue_sha256": digest(info),
            "eligible": len(cases),
        }
