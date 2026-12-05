"""Authenticate balanced weekly issues, reuse qualified final labels, and retain each grade edition."""

from collections import Counter
from email.utils import parsedate_to_datetime
import gzip
from . import s77_grade as ledger, s77_owner_refresh as github
from . import s79_forward_grade as original, s80_forward as f
from .evaluate import instant
from .selection_policy import encoded, digest
from .sources import git_blob, immutable_revision, immutable_write


def check_witness(issue, w):
    path = f.public(issue["season"], issue["week"]) / "issue.json"
    rel = path.relative_to(f.ROOT).as_posix()
    if (
        w["schema"] != "s80-github-pregame-witness/1"
        or w["path"] != rel
        or issue["schema"] != "s80-public-issue/1"
        or issue["model"] != f.MODEL
        or issue["registration_sha256"] != f.REG
        or issue["registration_commit"] != f.REG_COMMIT
        or w["public_sha256"] != digest(issue)
        or w["blob"] != git_blob(encoded(issue))
        or any(
            w[k] != issue[k]
            for k in (
                "issued_at",
                "private_packet_sha256",
                "ordered_membership_sha256",
                "case_identity_sha256",
            )
        )
    ):
        raise ValueError("Altered issue or witness binding")
    sha = immutable_revision(w["commit"])
    if (
        w["raw_url"]
        != f"https://raw.githubusercontent.com/NickNicky19/NFL-matchup-context-lab/{sha}/{rel}"
    ):
        raise ValueError("Independent witness names a different raw resource")
    if w["contents_url"] != f"{github.API}/contents/{rel}?ref={sha}":
        raise ValueError("Independent witness names a different Git resource")
    for at in (
        instant(w["observed_at"]),
        parsedate_to_datetime(w["raw_date"]),
        parsedate_to_datetime(w["contents_date"]),
    ):
        if (
            not instant(issue["issued_at"])
            <= at
            < instant(issue["cohort_first_kickoff"])
        ):
            raise ValueError("Issue was not independently observed before kickoff")


def witness(season, week):
    base = f.public(season, week)
    rel = (base / "issue.json").relative_to(f.ROOT).as_posix()
    sha = original.main_head()
    raw, contents, trace = f.live_bytes(rel, sha)
    issue = f.read(base / "issue.json")
    if raw != encoded(issue) or (issue["season"], issue["week"]) != (season, week):
        raise ValueError("Incorrect published week or bytes")
    dest = base / "witness.json"
    if dest.exists():
        w = f.read(dest)
        check_witness(issue, w)
        return w
    w = {
        k: issue[k]
        for k in (
            "issued_at",
            "private_packet_sha256",
            "ordered_membership_sha256",
            "case_identity_sha256",
        )
    }
    w.update(
        schema="s80-github-pregame-witness/1",
        commit=sha,
        path=rel,
        blob=git_blob(raw),
        public_sha256=digest(issue),
        raw_url=trace["url"],
        contents_url=contents["url"],
        raw_date=trace["http_date"],
        contents_date=contents["http_date"],
        observed_at=f.shared.now(),
    )
    check_witness(issue, w)
    immutable_write(dest, encoded(w))
    return w


def reopen(evidence, season, week):
    base = f.public(season, week)
    pub, trace = f.read(base / "issue.json"), f.read(base / "witness.json")
    check_witness(pub, trace)
    if (pub["season"], pub["week"]) != (season, week):
        raise ValueError("Foreign weekly issue")
    body, _ = github.get_file(trace["path"], trace["commit"], github.fetch)
    proof, _ = github.get_file(
        (base / "witness.json").relative_to(f.ROOT).as_posix(),
        original.main_head(),
        github.fetch,
    )
    if body != encoded(pub) or proof != encoded(trace):
        raise ValueError("Source commitments failed independent readback")
    frozen = f.previous.unpack(f.owner_dir(evidence, season, week) / "issued.json.gz")
    if (
        f.public_issue(frozen) != pub
        or f.selections(frozen["native"]) != frozen["trials"]
    ):
        raise ValueError("Frozen forecasts or membership changed")
    f.shared.qualify(
        frozen["cases"],
        frozen["schedule"],
        frozen["schedule_observed"],
        frozen["issued_at"],
        season,
        week,
    )
    return frozen, pub, trace


def list_metrics(members, side, cap, byid):
    picks = members[:cap]
    if any(s not in f.SIDES or side not in ("mixed", s) for _, s in picks):
        raise ValueError("Published candidate side differs from selected side")
    states = Counter(ledger.selection_state(s, byid[i]["state"]) for i, s in picks)
    n = len(picks)
    wins, loss = states["win"], states["loss"]
    return dict(
        requested=cap,
        filled=n,
        unfilled=cap - n,
        **{s: states[s] for s in ("win", "loss", "dnp", "push", "unresolved")},
        decided=wins + loss,
        decided_accuracy=wins / (wins + loss) if wins + loss else None,
        correct_per_requested=wins / cap,
        final_qualifiable=n - states["unresolved"],
        final_coverage=(n - states["unresolved"]) / cap,
        forecast_coverage=n / cap,
        outcome_coverage=(n - states["unresolved"]) / n if n else None,
        fully_graded=int(n == cap and states["unresolved"] == 0),
        fully_decided=int(wins + loss == cap),
        all_hit=int(wins == cap),
        membership_sha256=digest(picks),
    )


def scored(packet, pub, parent_grade, labels, at):
    rows = packet["cases"]
    keys = [r["offer_id"] for r in rows]
    if keys != [r["offer_id"] for r in labels] or len(set(keys)) != len(keys):
        raise ValueError("Changed or repeated original outcome identity")
    if (
        parent_grade["forecast_issue_sha256"] != packet["source"]["s79_issue_sha256"]
        or parent_grade["grade_labels_sha256"] != digest(labels)
        or parent_grade["case_identity_sha256"] != pub["case_identity_sha256"]
        or instant(at) < instant(parent_grade["observed_at"])
    ):
        raise ValueError("Unmatched parent grade edition or clock")
    finals = set(parent_grade["qualified_final_games"])
    for r, label in zip(rows, labels, strict=True):
        s, y = label["state"], label["actual"]
        if s not in ("over", "under", "push", "dnp", "unresolved"):
            raise ValueError("Invalid statistical outcome classification")
        if s in ("over", "under", "push"):
            if (
                type(y) is not int
                or ("over" if y > r["line"] else "under" if y < r["line"] else "push")
                != s
            ):
                raise ValueError("Statistic fails exact original threshold")
        elif y is not None:
            raise ValueError("Unknown or DNP cannot acquire numerical credit")
        if s != "unresolved" and (
            r["game"] not in finals or instant(at) <= instant(r["kickoff"])
        ):
            raise ValueError("Late or unauthenticated statistical settlement")
    byid = {label["offer_id"]: label for label in labels}
    lookup = {r["offer_id"]: r for r in rows}
    summaries = []
    primary = []
    for name, t in sorted(packet["trials"].items()):
        side = t["side"]
        for capacity in f.CAPS:
            a = list_metrics(t["challenger"], side, capacity, byid)
            b = list_metrics(t["website"], side, capacity, byid)
            for arm, metrics in (("challenger", a), ("website", b)):
                members = t[arm][:capacity]
                metrics["distinct_athletes"] = len(
                    {lookup[i]["gsis"] for i, _ in members}
                )
                metrics["distinct_games"] = len({lookup[i]["game"] for i, _ in members})
                metrics["contributing_weeks"] = int(bool(members))
                metrics["method_side_pool"] = t[arm + "_side_pool"]
                metrics["abstentions"] = t[arm + "_abstentions"]
                metrics["fixed_side_disagreements"] = t[arm + "_disagreements"]
                metrics["possible_correct_per_requested"] = [
                    metrics["win"] / capacity,
                    (metrics["win"] + metrics["unresolved"]) / capacity,
                ]
            summaries.append(
                dict(
                    trial=name,
                    capacity=capacity,
                    eligible=t["available"],
                    challenger=a,
                    website=b,
                    requested_difference=a["win"] - b["win"],
                )
            )
            if (
                (capacity, t["comparison"], t["category"]) != (6, "complete", "all")
                or t["method"] not in f.PRIMARY
                or side not in f.SIDES
            ):
                continue
            A, B = {i for i, _ in t["challenger"][:6]}, {i for i, _ in t["website"][:6]}
            delta = Counter()
            for i in A | B:
                name_game = lookup[i]["game"]
                delta[name_game] += int(byid[i]["state"] == side) * (
                    int(i in A) - int(i in B)
                )
            unknownA = sum(byid[i]["state"] == "unresolved" for i in A - B)
            unknownB = sum(byid[i]["state"] == "unresolved" for i in B - A)
            primary.append(
                dict(
                    pair=t["method"],
                    side=side,
                    challenger=a,
                    website=b,
                    game_wins_difference=dict(sorted(delta.items())),
                    unknown_challenger_exclusive=unknownA,
                    unknown_website_exclusive=unknownB,
                    shared_members=len(A & B),
                )
            )
    known = [r["offer_id"] for r in labels if r["state"] != "unresolved"]
    games = {r["game"] for r in rows}
    report = dict(
        schema="s80-statistical-grade/1",
        season=packet["season"],
        week=packet["week"],
        observed_at=at,
        eligible=len(rows),
        known=len(known),
        source_revision=parent_grade["source_revision"],
        source_assets=parent_grade["source_assets"],
        source_grade_sha256=digest(parent_grade),
        qualified_final_games=sorted(finals),
        fully_observed_week=games <= finals,
        observed_games=len(games & finals),
        frozen_games=len(games),
        forecast_issue_sha256=digest(pub),
        grade_input_sha256=pub["private_packet_sha256"],
        case_identity_sha256=pub["case_identity_sha256"],
        grade_labels_sha256=digest(labels),
        ordered_membership_sha256=pub["ordered_membership_sha256"],
        known_case_commitments=sorted(
            digest([pub["private_packet_sha256"], i]) for i in known
        ),
        primary=primary,
        lists=summaries,
        verified_venue_settlements=0,
        joint_probability=None,
    )
    return report


def grade(evidence, season, week):
    owner = f.owner_dir(evidence, season, week)
    with ledger.locked_folder(owner / "ledger"):
        packet, pub, trace = reopen(evidence, season, week)
        src = original.grade(season, week, evidence)
        old = f.owner_dir(evidence, season, week, 79) / "ledger"
        parent = f.read(old / "grades" / (src["private_grade_sha256"] + ".json"))
        if digest(parent) != src["private_grade_sha256"]:
            raise ValueError("Prior grade content address mismatch")
        labels = f.previous.unpack(
            old / "labels" / (parent["grade_labels_sha256"] + ".json.gz")
        )
        at = f.shared.now()
        if instant(at) < instant(trace["observed_at"]):
            raise ValueError("Outcome check precedes pregame witness")
        value = scored(packet, pub, parent, labels, at)
        immutable_write(
            owner / "ledger/labels" / (digest(labels) + ".json.gz"),
            gzip.compress(encoded(labels), mtime=0),
        )
        value = ledger.persist(
            owner / "ledger/grades",
            value,
            issue_sha=digest(pub),
            input_sha=pub["private_packet_sha256"],
        )
        aggregate = {
            k: v
            for k, v in value.items()
            if k not in ("source_assets", "known_case_commitments")
        }
        # Game-by-game selected win differences stay private. Cross-week CIs read the private hash-bound editions.
        aggregate["primary"] = [
            {k: v for k, v in r.items() if k != "game_wins_difference"}
            for r in value["primary"]
        ]
        aggregate["detailed_list_count"] = len(aggregate["lists"])
        aggregate["detailed_lists_sha256"] = digest(aggregate["lists"])
        aggregate["lists"] = [
            r
            for r in aggregate["lists"]
            if r["trial"].endswith("/all") and r["capacity"] == 6
        ]
        aggregate["private_grade_sha256"] = digest(value)
        immutable_write(
            f.public(season, week) / "grades" / (digest(aggregate) + ".json"),
            encoded(aggregate),
        )
        pointer = f.REPORT / "forward-grades" / str(season) / f"w{week:02d}.json"
        pointer.parent.mkdir(parents=True, exist_ok=True)
        github.write_pointer(pointer, aggregate)
        return aggregate
