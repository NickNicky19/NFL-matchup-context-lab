"""Score original W13 forecast issues against a separately bound owner-local final revision.

Inputs are immutable. The public Lab release and the local NFL publisher observation
have independent clocks. Stage chain candidates outside the repository.
"""

import argparse
import gzip
from hashlib import sha256
import json
import math
import re
from pathlib import Path
import shutil
import subprocess

from . import rs_period_ranks_roles, rs_source, s77_grade, s77_owner_refresh
from . import s82_shadow_grade
from . import s83_future_grade, s84_grades
from .evaluate import instant
from .peer_identity import team
from .selection_policy import digest, encoded
from .sources import immutable_write

ROOT = s77_grade.ROOT
REPORT = ROOT / "reports"
GRADER = "section85-owner-final-source-reconciliation/1"
PRIOR = "9ca9ee6a4d8b24a10b288b3a28a6d7c7009c6c79c285735b950a789048f6ef0f"
NUMERIC = {"over", "under", "push"}
require = s82_shadow_grade.require


def read(path):
    return json.loads(
        gzip.decompress(path.read_bytes())
        if path.suffix == ".gz"
        else path.read_bytes()
    )


def compressed(path, data):
    immutable_write(path, gzip.compress(encoded(data), mtime=0))


def save(path, value):
    immutable_write(path, encoded(value))


def observed(source_dir):
    srcfile = source_dir / "full-week-source.json"
    src = read(srcfile)
    at = src["observed"]
    raw = srcfile.read_bytes()
    pointer = dict(revision=src["revision"], receipt_sha256=sha256(raw).hexdigest())
    s77_owner_refresh.validate_source(pointer, raw)
    assets = rs_source.load_assets(
        2026,
        source_dir / "asset-cache",
        captured=src["assets"],
        directory=source_dir / "asset-cache",
    )
    require(
        all(instant(s["updated_at"]) <= instant(at) for s, _ in assets.values()),
        "Future statistical input",
    )
    data = read(source_dir / "prepared.json.gz")
    require(
        set(data["events"]) == set(src["events"]),
        "Prepared final census differs from official source",
    )
    return src, at, assets, data


def records(assets, key):
    with rs_source.records(assets[key][1], rs_source.src.LOCK[key]) as rows:
        return list(rows)


def schedule_for(assets):
    games = {}
    for r in records(assets, rs_source.src.SCHEDULE):
        require(r["game_id"] not in games, "Duplicate game ID")
        games[r["game_id"]] = r
    return games


def sleeper_units(issue, src, at, assets, data, inactive):
    cases = issue["cases"]
    games = schedule_for(assets)
    rows, finals, withheld = s77_grade.outcome_units(data, games, cases, at)
    personnel = {}
    for game, club, gsis, role, state in data["sequence_personnel"]:
        if game in finals:
            key = game, team(club), gsis
            require(key not in personnel, "Duplicate terminal athlete")
            personnel[key] = (role, state)
    roster = records(assets, rs_source.src.ROLE)
    inactive_by_identity = {}
    units = {}
    for row, (state, value) in zip(cases, rows, strict=True):
        game, club, athlete = key = row["game"], row["team"], row["gsis"]
        if game in withheld:
            result = ["unresolved game identity", None]
        elif game not in finals:
            result = ["awaiting final", None]
        else:
            if key not in inactive_by_identity:
                side = dict(
                    team=club,
                    opponent=row["opponent"],
                    home=club == team(games[game]["home_team"]),
                )
                inactive_by_identity[key] = s82_shadow_grade.inactive_evidence(
                    inactive,
                    roster,
                    dict(game=side, player=athlete),
                    at,
                    role=row["role"],
                )
            if inactive_by_identity[key]:
                require(
                    value is None
                    and personnel.get(key)
                    != (row["role"], "observed_positive_offense"),
                    "Explicit inactive contradicts positive offensive participation",
                )
                result = ["statistical DNP", None]
            elif state in NUMERIC:
                require(type(value) is int, "Missing statistical credit")
                result = [state, value]
            elif personnel.get(key) == (row["role"], "observed_zero_offense"):
                result = ["verified zero offensive snaps", None]
            else:
                result = ["unknown participation or credit", None]
        units[row["offer_id"]] = result
    return units, finals, withheld


def merge_final_observation(cases, previous, observation, new_finals, observed):
    """Overlay certified completed games, retaining earlier known terms during partial-source reads."""
    keys = {c["offer_id"]: c for c in cases}
    require(
        len(keys) == len(cases)
        and keys.keys() == observation.keys() == previous["units"].keys(),
        "Original issue membership changed",
    )
    require(
        instant(previous["observed"]) <= instant(observed),
        "Grading clock moved backwards",
    )
    for key, (state, value) in observation.items():
        if state not in s83_future_grade.KNOWN:
            continue
        c = keys[key]
        require(
            c["game"] in new_finals and instant(c["kickoff"]) < instant(observed),
            "Missing final or early game grade",
        )
        if state in NUMERIC:
            require(
                type(value) is int
                and state
                == (
                    "over"
                    if value > c["line"]
                    else "under"
                    if value < c["line"]
                    else "push"
                ),
                "Final numeric credit does not grade the original line",
            )
        else:
            require(value is None, "Nonparticipation cannot have a statistical outcome")
    retained, held = s83_future_grade.preserve(previous["units"], observation)
    return retained, held, sorted(set(previous["finals"]) | set(new_finals))


def denominators(cases, units):
    return dict(
        unique_athletes=len({c["gsis"] for c in cases}),
        unique_athlete_game_stats=len(
            {(c["gsis"], c["game"], c["category"]) for c in cases}
        ),
        unique_games=len({c["game"] for c in cases}),
        weeks=int(bool(cases)),
        numerical_zeros=sum(units[c["offer_id"]][1] == 0 for c in cases),
        pending=sum(units[c["offer_id"]][0] == "awaiting final" for c in cases),
        unknown_credit_or_participation=sum(
            units[c["offer_id"]][0].startswith(("unknown", "unresolved")) for c in cases
        ),
    )


def metrics(issue, units, category):
    cases = [
        c for c in issue["cases"] if category == "all" or c["category"] == category
    ]
    reduced = dict(cases=cases, lists=[])
    stats = s83_future_grade.summary(reduced, units)
    for row in stats["points"]:
        m = row["method"]
        complete = row["mask"] == "matched raw/classic"
        supported = [
            r
            for r in cases
            if r[m] is not None
            and (not complete or (r["raw"] is not None and r["classic"] is not None))
        ]
        pairs = {
            (r["game"], r["gsis"], r["category"]): r[m] - units[r["offer_id"]][1]
            for r in supported
            if units[r["offer_id"]][0] in NUMERIC
        }
        row["rmse"] = (
            math.sqrt(sum(e * e for e in pairs.values()) / len(pairs))
            if pairs
            else None
        )
    return dict(
        category=category,
        eligible=len(cases),
        points=stats["points"],
        probability=stats["probability"],
        **denominators(cases, units),
    )


def reviewed_rb_credits(data, assets, book_dir):
    """Resolve the two missing CIN halfback profiles against the roster, snaps, player box and final gamebook."""
    game, club = "2026_13_CIN_CLE", "CIN"
    book = book_dir / game
    proof = read(book / "receipt.json")
    pdf = (book / "gamebook.pdf").read_bytes()
    require(
        proof["event"] == game
        and proof["season"] == 2026
        and proof["week"] == 13
        and (proof["away"], proof["home"]) == ("CIN", "CLE")
        and proof["pdf"]["status"] == 200
        and len(pdf) == proof["pdf"]["bytes"]
        and sha256(pdf).hexdigest() == proof["pdf"]["sha256"],
        "Wrong final gamebook",
    )
    text = subprocess.check_output(
        ["pdftotext", "-layout", str(book / "gamebook.pdf"), "-"]
    ).decode()
    require(
        text == (book / "gamebook.txt").read_text(),
        "Gamebook text differs from the authenticated PDF",
    )
    require("Final Individual Statistics" in text, "Missing final individual section")
    rosters = records(assets, rs_source.src.ROLE)
    boxes = records(assets, rs_source.src.PLAYER)
    snaps = records(assets, rs_source.src.SNAP)
    side_plays = rs_period_ranks_roles.contributions(data["period_credit_plays"])[
        game, club
    ]
    (box,) = [
        r for r in data["period_team_games"] if (r["event"], r["team"]) == (game, club)
    ]
    positions = {}
    people = list(data["period_player_games"])
    ids = {"00-0038597": "C.Brown", "00-0033526": "S.Perine"}
    for athlete, name in ids.items():
        (roster,) = [
            r
            for r in rosters
            if (r["gsis_id"], r["week"], r["season"], r["team"], r["game_type"])
            == (athlete, "13", "2026", club, "REG")
        ]
        (weekly,) = [
            r
            for r in boxes
            if (r["game_id"], r["player_id"], r["team"], r["opponent_team"])
            == (game, athlete, club, "CLE")
        ]
        (snap,) = [
            r
            for r in snaps
            if (r["game_id"], r["team"], r["opponent"], r["pfr_player_id"])
            == (game, club, "CLE", roster["pfr_id"])
        ]
        require(
            roster["position"] == weekly["position"] == "RB"
            and weekly["player_name"] == name
            and snap["position"] == "HB"
            and int(snap["offense_snaps"]) > 0
            and re.search(
                r"\bHB\s+"
                + re.escape(roster["jersey_number"])
                + r"\s+"
                + re.escape(name)
                + r"\b",
                text,
            ),
            "Halfback role or offensive participation unqualified",
        )
        profile = rs_period_ranks_roles.profile(
            game, club, athlete, "RB", side_plays, box
        )
        ft = profile["periods"]["FULL"]
        for cat, field in (
            ("rush_att", "carries"),
            ("rush_yd", "rushing_yards"),
            ("rec", "receptions"),
            ("rec_yd", "receiving_yards"),
        ):
            require(
                box["qualified"].get(cat) is True and ft[cat] == int(weekly[field]),
                "Official play credit and player box conflict",
            )
        old = [
            r
            for r in people
            if (r["event"], r["team"], r["gsis_id"]) == (game, club, athlete)
        ]
        if old:
            require(
                len(old) == 1
                and old[0]["position"] == "RB"
                and all(
                    old[0]["periods"]["FULL"].get(k) == ft[k]
                    for k in ("rush_att", "rush_yd", "rec", "rec_yd")
                ),
                "Earlier qualified role or value differs",
            )
        else:
            profile.update(
                player=roster["full_name"],
                offense_snaps=int(snap["offense_snaps"]),
                role_evidence="Gamebook HB, active weekly RB roster, player box and official play credits",
            )
            people.append(profile)
        positions[athlete] = digest([roster, snap, weekly])
    return dict(data, period_player_games=people), dict(
        pdf_sha256=proof["pdf"]["sha256"],
        read_at=proof["pdf"]["end"],
        bindings=positions,
    )


def append_sleeper(owner, dest, src_dir, inputs, *, reconcile_roles=False):
    src, at, assets, data = inputs
    path = owner / "section83/future"
    issue, pub, proof = s83_future_grade.witnessed(
        path / "issue.json.gz",
        REPORT / "section83/future-issue.json",
        REPORT / "section83/future-issue-readback.json",
    )
    require(
        digest(issue)
        == PRIOR
        == sha256(gzip.decompress((path / "issue.json.gz").read_bytes())).hexdigest(),
        "Wrong serialized frozen issue",
    )
    require(
        instant(proof["readback_utc"]) <= instant(at),
        "Observation precedes pregame witness",
    )
    out = dest / "section83/future/grades"
    pointer = read(out / "current.json")["edition"]
    prev = read(out / "editions" / (pointer + ".json.gz"))
    require(
        digest(prev) == pointer
        and prev["issue_sha256"] == PRIOR
        and instant(prev["observed"]) <= instant(at),
        "Broken prior grade",
    )
    role_evidence = None
    if reconcile_roles:
        data, role_evidence = reviewed_rb_credits(data, assets, src_dir / "gamebooks")
        at = max(at, role_evidence["read_at"], key=instant)
    units, finals, withheld = sleeper_units(
        issue, src, at, assets, data, src_dir / "inactive"
    )
    units, held = s83_future_grade.preserve(prev["units"], units)
    edition = dict(
        schema=GRADER,
        issue_sha256=PRIOR,
        source_revision=src["revision"],
        source_sha256=digest(src),
        observed=at,
        source_finals=len(src["events"]),
        finals=finals,
        withheld=withheld,
        prior=pointer,
        retained_known=len(held),
        units=units,
        summary=s83_future_grade.summary(issue, units),
        venue_settlements=0,
        source_contract="Owner-local re-observation of the original eight official statistical assets",
        inactive_sha256=sha256(
            (src_dir / "inactive/w13.html").read_bytes()
        ).hexdigest(),
    )
    if held:
        edition["retained_case_ids"] = sorted(held)
    if role_evidence:
        edition.update(
            role_amendment=role_evidence,
            source_contract=edition["source_contract"]
            + " plus gamebook-verified event RB/HB attribution",
        )
    if (
        prev.get("role_amendment") == role_evidence
        and prev.get("source_sha256") == edition["source_sha256"]
        and prev.get("inactive_sha256") == edition["inactive_sha256"]
    ):
        require(
            prev["units"] == edition["units"] and prev["summary"] == edition["summary"],
            "Same edition changed grade",
        )
        edition = prev
    else:
        compressed(out / "editions" / (digest(edition) + ".json.gz"), edition)
        s77_owner_refresh.write_pointer(
            out / "current.json", dict(edition=digest(edition))
        )
    return report_grade(issue, pub, proof, edition)


def report_grade(issue, pub, proof, edition):
    units = edition["units"]
    require(
        edition["issue_sha256"] == digest(issue) == pub["issue_sha256"],
        "Incompatible sealed grade",
    )
    require(
        edition["summary"] == s83_future_grade.summary(issue, units),
        "Fixed score replay diverged",
    )
    panels = s84_grades.sleeper_panels(issue, edition)
    by_id = {r["offer_id"]: r for r in issue["cases"]}
    for row in panels["ordinary_by_category_side"]:
        sub = [
            r
            for r in by_id.values()
            if row["category"] in ("all", r["category"])
            and r["directions"][row["method"]] == row["side"]
        ]
        row.update(denominators(sub, units))
    for orig, row in zip(issue["lists"], panels["first_six"], strict=True):
        row.update(
            denominators([by_id[k] for k in orig["first6"]], units),
            ordered_first_six_sha256=digest(orig["first6"]),
        )
    pairings = []
    for ch in ("raw", "contracted"):
        for side in ("over", "under"):
            for mode in ("complete", "fixed_side"):
                a, b = [
                    next(
                        r
                        for r in issue["lists"]
                        if (r["comparator"], r["side"], r["mode"], r["method"])
                        == (ch, side, mode, m)
                    )
                    for m in ("classic", ch)
                ]
                left, right = a["first6"], b["first6"]
                shared = set(left) & set(right)
                pairings.append(
                    dict(
                        comparator=ch,
                        side=side,
                        mode=mode,
                        shared=len(shared),
                        shared_same_rank=sum(x == y for x, y in zip(left, right)),
                        classic_only=len(set(left) - shared),
                        challenger_only=len(set(right) - shared),
                        shared_wins=sum(units[k][0] == side for k in shared),
                        classic_only_wins=sum(
                            units[k][0] == side for k in set(left) - shared
                        ),
                        challenger_only_wins=sum(
                            units[k][0] == side for k in set(right) - shared
                        ),
                        challenger_disagrees_with_fixed_side=sum(
                            by_id[k]["directions"][ch] != side for k in right
                        )
                        if mode == "fixed_side"
                        else None,
                    )
                )
    return dict(
        source_revision=edition["source_revision"],
        observed=edition["observed"],
        source_contract=edition["source_contract"],
        original_issue_sha256=PRIOR,
        grade_sha256=digest(edition),
        prior=edition["prior"],
        eligible=len(by_id),
        independent_witness_utc=proof["readback_utc"],
        membership_sha256=pub["membership_sha256"],
        states=edition["summary"]["outcomes"],
        final_games=len(edition["finals"]),
        known=sum(v[0] in s83_future_grade.KNOWN for v in units.values()),
        withheld=len(edition["withheld"]),
        **denominators(list(by_id.values()), units),
        **panels,
        categories=[
            metrics(issue, units, cat) for cat in ("all", *s84_grades.CATEGORIES)
        ],
        paired_selections=pairings,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("owner", "original_source", "staging", "output"):
        p.add_argument(key, type=Path)
    p.add_argument("--review-roles", action="store_true")
    a = p.parse_args()
    require(
        not a.staging.resolve().is_relative_to(ROOT)
        and a.staging.resolve() != a.owner.resolve(),
        "Use isolated private staging",
    )
    dest = a.staging / "section83/future/grades"
    if not dest.is_dir():
        shutil.copytree(a.owner / "section83/future/grades", dest)
    inputs = observed(a.original_source)
    save(
        a.output,
        append_sleeper(
            a.owner,
            a.staging,
            a.original_source,
            inputs,
            reconcile_roles=a.review_roles,
        ),
    )
