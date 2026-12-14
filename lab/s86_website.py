"""Read-only replay of the two original selection freezes and the early W14 QB shadow.

Inputs are the producer archive, dated Website readback, and event credit receipts.
Write only a separate statistical edition, never the Website's native settlement ledger.
"""

from collections import Counter, defaultdict
import gzip
import json
import math
from pathlib import Path
import random
from statistics import fmean
from zipfile import ZipFile

from . import outcome_feed, s85_grades, s86_credit, selection_grades
from .evaluate import instant
from .export_history import participation
from .peer_identity import team
from .s85_selection import validated, compare, label
from .s85_webprops import Bundle, read, require, sha
from .selection_freeze import registration
from .selection_policy import build_packet, digest, encoded, direction
from .sources import git_blob, immutable_write
from .store import native_actual

HEAD = "c7708345b171184cc67788d40654d5c0f97aef48"
PRIOR = {
    13: "303e1c38a139627de3ef5d5e9a6288aad24b599d476523269afeec140e276af4",
    14: "ab2c9d7e15454f67ddd11defb5a32b642af59b055039c0c88fd2472527608182",
}
FIRST = "f3504d938acbdd5e2d127814d02915f9be8d7e6ae1caebbbfd9189851c2fd54c"


def authenticate(w):
    bodies = read(w / "website-source.json")
    tree = read(w / "live-tree.json")
    require(
        tree["sha"] == HEAD
        and not tree["truncated"]
        and sha((w / "live-tree.json").read_bytes()) == bodies["live-tree.json"]["sha256"],
        "Tree mismatch",
    )
    blobs = {r["path"]: r["sha"] for r in tree["tree"]}
    paths = read(w / "additional-sources.json") | read(w / "grade-sources.json")
    files = {Path(p).name: (p, r) for p, r in paths.items()}
    for name in ["index.json", "protocol.md"]:
        files[name] = bodies[name]["url"].split("/" + HEAD + "/")[1], bodies[name]
    require("output/data/weeks/2026_w14.json" not in blobs, "New weekly file needs its own edition")
    for name, (path, r) in files.items():
        b = (w / name).read_bytes()
        require(sha(b) == r["sha256"] and git_blob(b) == blobs[path], "Wrong Website edition")
    return {p: r for p, r in files.values()}


def prior(root, week, seal, revision):
    folder = root / f"releases/selections/2026/w{week}"
    record = read(folder / "grades" / f"{revision}.json")
    require(
        record["grade_revision"]
        == revision
        == digest({k: v for k, v in record.items() if k not in ("grade_revision", "evaluated_at")})
        and record["private_packet_sha256"] == seal["private_packet_sha256"],
        "Prior edition does not bind to the issue",
    )
    gate = record["persistence_gate"]
    witness = read(folder / "first_git.json")["public_persistence"]
    require(
        gate["state"] == "VERIFIED_PRE_SLATE"
        and gate["public_persistence_at"] == witness["available_at"],
        "Missing prior persistence",
    )
    return record


def replay_native(packet, seal, record, book):
    rows, values, _, ranked = selection_grades.grade_packet(packet, seal, book, record["evaluated_at"])
    require(
        rows == record["rows"]
        and digest(values) == record["case_outcome_sha256"]
        and ranked == record["ranked_dispositions"],
        "Historical grades do not reproduce",
    )
    return values


def week13(root, s85, w):
    folder = s85 / "selected"
    seal = read(root / "releases/selections/2026/w13/freeze.json")
    packet = validated(read(folder / "memberships.json.gz"), seal)
    history = outcome_feed.history(root / "releases/outcomes/2026/w13")
    native = {}
    for revision, source in [
        (FIRST, s85 / "webprops/sources/a64b03b609e4dc1cfe9f500c455d0ca3ff216532"),
        (PRIOR[13], w / "2026_w13.json"),
    ]:
        record = prior(root, 13, seal, revision)
        raw = source.read_bytes()
        (m,) = [r for r in history if r.get("sha256") == sha(raw)]
        book = outcome_feed.OutcomeBook({(2026, 13): [outcome_feed.parse_week(m, raw)]})
        native[revision] = replay_native(packet, seal, record, book)
    audit = root / "reports/section85"
    amendment = read(audit / "selection-amendment.json")
    observations = {}
    for kind, path, report in [
        ("prior", folder / "sleeper-id-only-labels.json.gz", folder / "sleeper-id-only-summary.json"),
        ("revised", folder / "final-labels.json.gz", audit / "selection-reconciliation.json"),
    ]:
        observation = read(path)
        require(
            amendment[kind + "_labels_sha256"] == sha(path.read_bytes())
            and amendment[kind + "_summary_sha256"] == sha(report.read_bytes())
            and compare(packet, seal, observation) == read(report),
            "Unbound Section 85 evidence",
        )
        observations[kind] = observation["terms"]
    require(
        sum(v != observations["prior"][k] for k, v in observations["revised"].items())
        == amendment["changed"],
        "Correction count differs",
    )
    return packet, seal, record, dict(native=native, **observations), amendment


def week14(root, s85):
    seal = read(root / "releases/selections/2026/w14/freeze.json")
    raw = gzip.decompress((s85 / "forward/new-source-preflight/website-board.json.gz").read_bytes())
    require(
        sha(raw) == seal["board_sha256"] and git_blob(raw) == seal["board_blob"], "Changed Week 14 source"
    )
    board = json.loads(raw)
    packet = validated(build_packet(board, seal["source_revision"], registration(root)), seal)
    record = prior(root, 14, seal, PRIOR[14])
    native = replay_native(packet, seal, record, outcome_feed.OutcomeBook({}))
    f = read(root / "reports/section85/forward-receipt.json")
    path = s85 / "forward/website-artifact.zip"
    require(f["website_zip_sha256"] == sha(path.read_bytes()), "Changed QB ZIP")
    with ZipFile(path) as z:
        raw_points = z.read("qb-shadow.json")
        body = z.read("companions/selections.json.gz")
        require(sha(body) == f["companion_hashes"]["selections.json.gz"], "Changed QB companions")
    qb = json.loads(raw_points)
    arms = json.loads(gzip.decompress(body))
    require(
        sha(raw_points) == f["website_packet_sha256"] == arms["point_packet_sha256"]
        and qb["track"] == "EARLY_SHADOW"
        and qb["source"]["board_sha256"] == seal["board_sha256"]
        and qb["source"]["board_ref"] == seal["source_revision"] == f["website"]
        and instant(qb["issued_at"])
        <= instant(arms["issued_at"])
        <= instant(f["website_witness_at"])
        < instant(f["cutoff"]),
        "QB origin mismatch",
    )
    return packet, seal, record, native, board, qb, arms, f


def participant(person, rosters):
    rows = [r for r in rosters if team(r["team"]) == team(person["team"])]
    s = [r for r in rows if r["sleeper_id"] == person["id"]]
    e = [r for r in rows if r["espn_id"] and r["espn_id"] == person.get("espn_id")]
    require(
        len(e) <= 1 and len(s) <= 1 and (s or e) and (not s or not e or s == e), "Ambiguous roster join"
    )
    (row,) = s or e
    require(
        row["gsis_id"] and row["position"] == person["pos"] and (s or row["full_name"] == person["name"]),
        "Unverified role or alternate identity",
    )
    return row["gsis_id"], "sleeper" if s else "espn"


def native_stat(case, stats):
    item = stats.get(case["player"])
    if not item:
        return None, "Absent native row"
    native = item["stats"]["_presence"]
    origin, raw = native["source_context"], native["original_row"]
    require(
        origin["week"] == 14
        and origin["season"] == 2026
        and origin["adapter"] == "sleeper-week-stats-v1"
        and instant(origin["observed_at_utc"]) > instant(case["kickoff"])
        and raw["player_id"] == case["player"]
        and team(raw["team"]) == team(item["team"]) == case["team"]
        and raw["position"] == case["role"]
        and team(raw["opponent"]) == team(item["opp"]) == case["opponent"],
        "Native source identity or clock conflict",
    )
    return native_actual(
        raw["stats"], case["category"], participation(raw["stats"]) == "Positive appearance evidence"
    )


def observe(credit, w, board, packet, qb):
    source, _, assets, _ = s85_grades.observed(credit)
    schedule = s85_grades.schedule_for(assets)
    roster = [
        r
        for r in s85_grades.records(assets, "roster_weekly_2026.csv.gz")
        if r["season"] == "2026" and r["week"] == "14" and r["game_type"] == "REG"
    ]
    stats = read(w / "stats_2026_14.json")
    index = read(w / "index.json")
    require(
        index["week"] == board["week"] == 14 and index["season"] == board["season"] == 2026, "Wrong week"
    )
    current = {g["id"]: g for g in index["games"]}
    data, absent, proof = s86_credit.reconcile(credit)
    events = {}
    for g in board["games"]:
        event = g["id"]
        (game,) = [
            x
            for x in schedule.values()
            if x["espn"] == event and x["week"] == "14" and x["season"] == "2026"
        ]
        final = game["game_id"] in data["events"]
        now = current[event]
        require(
            all(g[k] == now[k] for k in ("id", "kickoff", "home", "away"))
            and g["state"] == "pre"
            and now["completed"] == final
            and (now["state"] == "post") == final
            and all(
                team(g[k]) == team(game[k + "_team"])
                and (not final or now[k + "_score"] == int(game[k + "_score"]))
                for k in ("home", "away")
            ),
            "Frozen event identity or final status changed",
        )
        events[event] = game["game_id"], g
    players = {p["id"]: p for p in board["players"]}
    require(len(players) == len(board["players"]), "Duplicate player")
    queue = []
    for c in packet["cases"]:
        if c["book"]:
            i, j = c["source_indexes"]
            p = board["players"][i]
            require(
                (p["id"], p["game_id"], p["props"][j]["key"], c["period"])
                == (c["player_id"], c["event"], c["category"], "full_game"),
                "Frozen offer mismatch",
            )
            queue.append((p, c["id"], c["category"], c["line"]))
    for q in qb["points"]:
        p = players[q["p"]]
        require(
            (p["game_id"], p["team"], p["opp"], p["pos"]) == (q["g"], q["team"], q["opp"], "QB"),
            "QB identity mismatch",
        )
        if q.get("point") is not None:
            # No line or direction is scored for point-only records. The comparator is ignored below.
            queue.append((p, "qb/" + p["id"], "pass_yd", q["control"]))
    cases = []
    for p, key, cat, line in queue:
        gsis, binding = participant(p, roster)
        game, g = events[p["game_id"]]
        require({p["team"], p["opp"]} == {g["home"], g["away"]}, "Player from wrong game")
        cases.append(
            dict(
                id=key,
                season=2026,
                week=14,
                game=game,
                event=p["game_id"],
                kickoff=g["kickoff"],
                role=p["pos"],
                player=p["id"],
                team=team(p["team"]),
                opponent=team(p["opp"]),
                gsis=gsis,
                category=cat,
                line=line,
                identity=binding,
            )
        )
    units, finals, held = s86_credit.supplement(cases, data, absent, proof, schedule)
    require(not held, "Withheld final")
    roles = {(e, t, pid): state for e, t, pid, _, state in data["sequence_personnel"] if e in finals}
    values = {}
    for c, (state, actual) in zip(cases, units, strict=True):
        key = c["game"], c["team"], c["gsis"]
        if state == "dnp":
            state = "statistical DNP" if absent[key]["status"] == "inactive" else "did not play"
        elif c["game"] not in finals:
            state = "pending"
        elif actual is not None:
            state = "known"
        else:
            state = roles.get(key, "unresolved")
        value, why = native_stat(c, stats) if c["game"] in finals else (None, "pending")
        require(value is None or value == actual, "Official and Website credits disagree")
        require(c["id"] not in values, "Repeated issue term")
        values[c["id"]] = dict(
            state=state,
            actual=actual,
            game=c["game"],
            gsis=c["gsis"],
            source=source["revision"],
            identity=c["identity"],
            native=value,
            native_reason=why,
        )
    return values, proof


def reduce_list(members, side, values, capacity):
    counts = Counter()
    for c in members:
        o = values[c["id"]]
        grade = label(side, c["line"], o["state"], o["actual"])
        if grade == "unknown" and o["state"] == "pending":
            grade = "pending"
        counts[grade] += 1
        counts["verified_zeros"] += o["actual"] == 0
    n = len(members)
    decided = counts["wins"] + counts["losses"]
    return dict(
        selected=n,
        decided=decided,
        decided_accuracy=counts["wins"] / decided if decided else None,
        wins_per_slot=counts["wins"] / capacity if capacity else None,
        all_hit=counts["wins"] == capacity if capacity else None,
        games=len({c["event"] for c in members}),
        athletes=len({c["player_id"] for c in members}),
        athlete_game_stats=len({(c["player_id"], c["event"], c["category"]) for c in members}),
        capacity=capacity,
        unfilled=capacity - n if capacity else None,
        venue_unknown=n,
        **{
            k: counts[k]
            for k in (
                "wins",
                "losses",
                "push",
                "dnp",
                "did_not_play",
                "unknown",
                "pending",
                "verified_zeros",
            )
        },
    )


def scored_lists(packet, seal, record, values):
    validated(packet, seal)
    cases = {c["id"]: c for c in packet["cases"] if c["book"]}
    require(cases.keys() == values.keys(), "Offer census changed")
    results, composition = [], []
    for frozen, policy, old in zip(seal["memberships"], packet["lists"], record["rows"], strict=True):
        require(all(old[k] == v for k, v in frozen.items()), "Grade belongs to another list")
        members = [cases[m["id"]] for m in policy["members"]]
        side = policy["side"]
        stats = reduce_list(members, side, values, policy["capacity"])
        require(
            stats["selected"] == frozen["selected"]
            and stats["unfilled"] == frozen["unfilled"]
            and old["venue_unknown"] == stats["venue_unknown"],
            "Capacity or settlement changed",
        )
        row = dict(
            frozen,
            **dict(
                week=seal["week"],
                issue=seal["private_packet_sha256"],
                prior_grade=record["grade_revision"],
                decision_at=old["decision_at"],
                prior_wins=old["stat_wins"],
                prior_losses=old["stat_losses"],
                prior_push=old["stat_push"],
                prior_dnp=old["stat_dnp"],
                prior_unknown=old["stat_unresolved"],
            ),
        )
        row.update(stats)
        row["changed"] = any(
            row[k] != row["prior_" + k] for k in ("wins", "losses", "dnp", "push", "unknown")
        )
        results.append(row)
        for cat in sorted({m["category"] for m in members}):
            group = [m for m in members if m["category"] == cat]
            composition.append(
                dict(
                    arm=row["arm"],
                    week=row["week"],
                    selector=row["selector"],
                    side=side,
                    category=cat,
                    **reduce_list(group, side, values, None),
                )
            )
    return results, composition


def error_metrics(rows):
    errors = [p - a for _, p, a in rows if a is not None]
    return dict(
        known=len(errors),
        games=len({g for g, _, a in rows if a is not None}),
        mae=fmean(abs(e) for e in errors) if errors else None,
        bias=fmean(errors) if errors else None,
        rmse=math.sqrt(fmean(e * e for e in errors)) if errors else None,
        overestimate=sum(e > 0 for e in errors),
        underestimate=sum(e < 0 for e in errors),
        exact=errors.count(0),
    )


def game_comparison(pairs):
    by_game = defaultdict(list)
    for game, delta in pairs:
        by_game[game].append(delta)
    draws = []
    if len(by_game) >= 2:
        rng = random.Random(20261202)
        for _ in range(1000):
            draw = rng.choices(sorted(by_game), k=len(by_game))
            draws.append(fmean(x for g in draw for x in by_game[g]))
        draws.sort()
    return dict(
        games=len(by_game),
        known=len(pairs),
        delta=fmean(d for _, d in pairs) if pairs else None,
        improved=sum(d < 0 for _, d in pairs),
        worsened=sum(d > 0 for _, d in pairs),
        equal=sum(d == 0 for _, d in pairs),
        game_interval95=[draws[24], draws[974]] if draws else None,
        week_interval=None,
    )


def points(qb, values):
    supported = [r for r in qb["points"] if r["point"] is not None]
    require(all((q["control"] is None) == (q["point"] is None) for q in qb["points"]), "Unsupported pair")
    results = []
    for source in ("native", "actual"):
        for base in ("all", "provider_projection", "qualified_history_average"):
            group = [
                (r, values["qb/" + r["p"]])
                for r in supported
                if base == "all" or r["base_source"] == base
            ]
            for arm, field in [("O0", "control"), ("O1", "point")]:
                errors = [(r["g"], r[field], o[source]) for r, o in group]
                states = Counter(o["state"] for _, o in group if o[source] is None)
                results.append(
                    dict(
                        arm=arm,
                        base=base,
                        source=source,
                        issued=len(group),
                        states=dict(states),
                        pending=states["pending"],
                        dnp=states["statistical DNP"] + states["did not play"],
                        unknown=sum(states.values())
                        - states["pending"]
                        - states["statistical DNP"]
                        - states["did not play"],
                        fallbacks=sum(r["state"] == "CONTROL_FALLBACK" for r, _ in group),
                        **error_metrics(errors),
                    )
                )
    contrasts = {}
    for source in ("native", "actual"):
        pairs = []
        for r in supported:
            y = values["qb/" + r["p"]][source]
            if y is not None:
                pairs.append((r["g"], round(abs(r["point"] - y) - abs(r["control"] - y), 8)))
        contrasts[source] = game_comparison(pairs)
    return results, contrasts


def qb_lists(packet, arms, values, issue):
    real = [c for c in packet["cases"] if c["book"]]
    terms = {
        (c["player_id"], c["event"], c["category"], c["book"], c["line"], c["kickoff"]): c for c in real
    }
    require(
        len(terms) == len(real) and arms["scope"] == "EARLY_SHADOW", "Duplicate or unsupported QB scope"
    )
    rows, ids = [], {}
    for arm in ["O0", "O1"]:
        ordered = arms["arms"][arm]
        require(ordered["first_six_under"] == ordered["picks"]["under"][:6], "Under ticket differs")
        for side in ["over", "under"]:
            for n in (6, 12):
                picks = ordered["picks"][side][:n]
                require(
                    all(
                        r["direction"] == side and instant(r["selected_at"]) < instant(r["kickoff_utc"])
                        for r in picks
                    ),
                    "Wrong side or late selection",
                )
                members = [
                    terms[
                        r["player_id"],
                        r["game_id"],
                        r["key"],
                        r["line_from"],
                        r["line"],
                        r["kickoff_utc"],
                    ]
                    for r in picks
                ]
                ident = arm + "/" + side + "/" + str(n)
                ids[ident] = [c["id"] for c in members]
                stats = reduce_list(members, side, values, n)
                common = len(set(ids["O0/" + side + "/" + str(n)]) & set(ids[ident]))
                rows.append(
                    dict(
                        arm=arm,
                        side=side,
                        week=14,
                        selector="first6" if n == 6 else "top12",
                        issue=issue,
                        ordered_membership_sha256=digest(picks),
                        decision_at=arms["issued_at"],
                        eligible=None,
                        abstentions=None,
                        shared_with_o0=common,
                        **stats,
                    )
                )
    return rows, ids


def historical(root):
    rows = []
    for mask, folder in [("strict", ""), ("statistical", "policy-statistical")]:
        file = root / "reports/section80" / folder / "policy-primary.json"
        document = read(file)
        for r in document["primary"]:
            if r["comparison"] != "raw-provider":
                continue
            a, b = r["arms"]["challenger"], r["arms"]["website"]
            require(
                a["requested"] == b["requested"] == 48
                and a["eligible"] == b["eligible"] == document["freeze"]["eligible"],
                "Section 80 mask mismatch",
            )
            rows.append(
                dict(
                    mask=mask,
                    side=r["side"],
                    requested=a["requested"],
                    offers=a["eligible"],
                    source_sha256=sha(file.read_bytes()),
                    intervals=r["intervals"],
                    **{
                        name + "_" + k: arm[k]
                        for name, arm in [("raw", a), ("website", b)]
                        for k in [
                            "wins",
                            "losses",
                            "unfilled",
                            "filled",
                            "push",
                            "dnp",
                            "unknown",
                            "abstentions",
                        ]
                    },
                )
            )
    return rows


def qb_directions(packet, board, qb, values):
    players = {q["p"]: q for q in qb["points"] if q["control"] is not None}
    offers = [c for c in packet["cases"] if c["book"] and c["primary"] and c["category"] == "pass_yd"]
    require(
        all(players[c["player_id"]]["control"] == c["point"] for c in offers), "Different O0 reference"
    )
    output = []
    for rule, margin in [("strict", 0), ("margin", board["categories"]["pass_yd"]["lean"])]:
        for arm, field in [("O0", "control"), ("O1", "point")]:
            by_side = defaultdict(list)
            for c in offers:
                by_side[direction(players[c["player_id"]][field], c["line"], margin)].append(c)
            for side in ("over", "under"):
                output.append(
                    dict(
                        arm=arm,
                        side=side,
                        selector=rule,
                        eligible=len(offers),
                        abstentions=len(by_side["abstain"]),
                        **reduce_list(by_side[side], side, values, None),
                    )
                )
    return output


def later_website(w, seal):
    """Identify what the Website's appended grades cover, without borrowing their board."""
    ref = read(next(w.glob("GRADE-*.json")))
    strength = read(next(w.glob("STRENGTH-GRADE-*.json")))
    ranks = read(next(w.glob("RANKING-*.json")))
    source = ref["input_bindings"]
    require(
        source == strength["input_bindings"]
        and source["final_games_sha256"] == sha((w / "index.json").read_bytes())
        and source["native_stats_sha256"] == sha((w / "stats_2026_14.json").read_bytes())
        and ranks["display_board_sha256"] == strength["shared_board"]["canonical_sha256"]
        and instant(ranks["prepared_at"]) > instant(seal["source_issued_at"])
        and not any(g["original_forecasts_changed"] for g in [ref, *strength["arms"]]),
        "Later issue not bound",
    )
    rows = []
    for arm in strength["arms"]:
        for side in ("over", "under"):
            r = arm["full_selection"]["top_" + side]
            require(
                len(r["picks"]) == r["hit"] + r["miss"] + r["unresolved"] + r["push"] + r["dnp"],
                "Website tally conflict",
            )
            rows.append(
                dict(
                    alpha=arm["alpha"],
                    side=side,
                    selected=len(r["picks"]),
                    wins=r["hit"],
                    losses=r["miss"],
                    unknown=r["unresolved"],
                    dnp=r["dnp"],
                    push=r["push"],
                )
            )
    return dict(
        prepared_at=ranks["prepared_at"],
        board=ranks["display_board_sha256"],
        reference=ref["original_packet_sha256"],
        strength=strength["frozen_strength_sha256"],
        native_final_games=len(source["qualified_final_games"]),
        primary_activation=strength["primary_activation"],
        native_top12=rows,
        scope="Later Website issue, readback only. Excluded from original Lab grades.",
    )


def preflight(board, materialized, issue_time):
    """Fail closed before any W15 transfer. This is neither a scheduler nor an issuer."""
    cutoff = instant("2026-12-16T14:30:00Z")
    deadline = instant("2026-12-16T16:00:00Z")
    if (board["season"], board["week"]) != (2026, 15):
        return "WRONG_ORIGIN"
    if board["execution_model"]["model"] != "sleeper-matchup-classic-verified-history-v3":
        return "INCOMPATIBLE_CONTROL_VERSION"
    generated = instant(board["generated_at"])
    when = instant(issue_time)
    if not generated <= instant(materialized) <= cutoff or (when - generated).total_seconds() > 86400:
        return "BOARD_AGE_OR_CUTOFF_BLOCKED"
    if not cutoff <= when <= deadline:
        return "OUTSIDE_PRIMARY_WINDOW"
    if not board["games"] or any(
        g["state"] != "pre" or instant(g["kickoff"]) <= when for g in board["games"]
    ):
        return "NOT_FULL_PRE_SLATE"
    return "PENDING_OWNER_CAPTURE_AND_EXTERNAL_READBACK"


def backcheck(s85, packet, revised):
    """Re-grade the sealed W13 cases using the event-level path independently of the weekly file."""
    source = s85 / "sources"
    data, absent, proof = s86_credit.reconcile(source, 13)
    _, _, assets, _ = s85_grades.observed(source)
    schedule = s85_grades.schedule_for(assets)
    games = {
        x["espn"]: x["game_id"] for x in schedule.values() if x["season"] == "2026" and x["week"] == "13"
    }
    roster = [
        r
        for r in s85_grades.records(assets, "roster_weekly_2026.csv.gz")
        if r["season"] == "2026" and r["week"] == "13" and r["game_type"] == "REG"
    ]
    # The later board serves strictly as an identity crosswalk. No points, prices or ranks are read.
    bundle = Bundle(s85 / "webprops")
    board = bundle.get("/BOARD-")
    players = {p["id"]: p for p in board["players"]}
    require(len(players) == len(board["players"]), "Duplicated identity in W13 crosswalk")
    cases = []
    for c in packet["cases"]:
        if not c["book"]:
            continue
        p = players[c["player_id"]]
        require(
            (p["team"], p["opp"], p["pos"], p["game_id"])
            == (c["team"], c["opponent"], c["position"], c["event"]),
            "Historical crosswalk mismatch",
        )
        gsis, binding = participant(p, roster)
        cases.append(
            dict(
                id=c["id"],
                season=2026,
                week=13,
                game=games[c["event"]],
                event=c["event"],
                kickoff=c["kickoff"],
                role=c["position"],
                player=c["player_id"],
                team=team(c["team"]),
                opponent=team(c["opponent"]),
                gsis=gsis,
                category=c["category"],
                line=c["line"],
                identity=binding,
            )
        )
    units, finals, held = s86_credit.supplement(cases, data, absent, proof, schedule)
    require(not held and {c["id"] for c in cases} == revised.keys(), "Historical population changed")
    for c, (state, value) in zip(cases, units, strict=True):
        old = revised[c["id"]]
        role = "statistical DNP" if state == "dnp" else "known" if value is not None else "unknown"
        require(
            (role, value) == (old["state"], old["actual"]),
            "Historical replay disagrees with approved correction",
        )
    return dict(
        week=13,
        issue=digest(packet),
        terms=len(cases),
        official=proof["base"],
        games=len(finals),
        crosswalk_sha256=next(r["sha256"] for r in bundle.lock if "/BOARD-" in r["path"]),
        stats=dict(Counter(x for x, _ in units)),
        identity=dict(Counter(c["identity"] for c in cases)),
        disagreements=0,
        unit_sha256=digest(units),
    )


def run(root, evidence, dest, *, historical_check=False):
    s85, w = evidence / "section85", evidence / "section86/website"
    sources = authenticate(w)
    pkt13, seal13, rec13, past, amend = week13(root, s85, w)
    if historical_check:
        evidence13 = backcheck(s85, pkt13, past["revised"])
        immutable_write(dest / "historical-check.json", encoded(evidence13))
    pkt, seal, rec, native, board, qb, arms, forward = week14(root, s85)
    values, proof = observe(evidence / "section86/credit", w, board, pkt, qb)
    terms = {k: v for k, v in values.items() if not k.startswith("qb/")}
    rows13, c13 = scored_lists(pkt13, seal13, rec13, past["revised"])
    rows14, c14 = scored_lists(pkt, seal, rec, terms)
    early, ids = qb_lists(pkt, arms, values, forward["website_packet_sha256"])
    points_all, contrasts = points(qb, values)
    for source in past["native"].values():
        require(
            all(
                o["state"] != "KNOWN" or o["actual"] == past["revised"][k]["actual"]
                for k, o in source.items()
            ),
            "Correction requires separate attribution",
        )
    require(all(o["actual"] is None for o in native.values()), "Expected unresolved W14 predecessor")
    signed = dict(
        website_head=HEAD,
        website_inputs=sources,
        official=proof,
        prepared_sha256=sha((evidence / "section86/credit/prepared.json.gz").read_bytes()),
        w13_initial=FIRST,
        w13_revision=PRIOR[13],
        w13_supplement=amend,
        w14_predecessor=PRIOR[14],
        w14_freeze=seal["private_packet_sha256"],
        early={k: v for k, v in forward.items() if k.startswith("website") or k == "companion_hashes"},
    )
    private = dict(w13=past, w14_native=native, w14_credits=values, o1_ids=ids, bindings=signed)
    grants = dict(
        week=15,
        owner="Original Website",
        cutoff="2026-12-16T14:30:00Z",
        deadline="2026-12-16T16:00:00Z",
        board_path="output/data/week.json",
        max_age_seconds=86400,
        tools={k: v["sha256"] for k, v in sources.items() if k.endswith((".md", ".py", ".yml"))},
        existing_schedule_local="08:06 America/Chicago",
        scope="Use existing owner process only",
        preflight=preflight(
            read(w / "index.json"), sources["output/data/week.json"]["observed"], "2026-12-16T14:30:00Z"
        ),
        inputs_required=[
            "Verified v3 W15 board pinned before cutoff",
            "Exact board hash and commit",
            "Complete scheduled QB IDs and prior-week histories",
            "Fresh, unstarted event identities and source clocks",
        ],
        expected=[
            "qb-shadow.json",
            "RECEIPT.json",
            "context.json.gz",
            "companions/selections.json.gz",
            "companions/relations.json.gz",
            "companions/RECEIPT.json",
            "External pregame packet readback",
        ],
        issue=None,
        witness=None,
    )
    public = dict(
        schema="website-freezes-reconciliation/1",
        lists=rows13 + rows14,
        s80=historical(root),
        o1_lists=early,
        o1_points=[r for r in points_all if r["base"] == "all" and r["source"] == "actual"],
        o1_detail=points_all,
        o1_delta=contrasts,
        o1_directions=qb_directions(pkt, board, qb, values),
        o1_track=qb["track"],
        o1_queries=len(qb["points"]),
        w14_later=later_website(w, seal),
        w14_observed=proof["observed_at"],
        w14_terms=dict(Counter(o["state"] for o in terms.values())),
        w14_native_checks=dict(Counter(o["native_reason"] for o in terms.values())),
        w13_rows_changed=sum(r["changed"] for r in rows13),
        bindings=signed,
        next_origin=grants,
        case_sha256=digest(private),
        composition_sha256=digest(c13 + c14),
    )
    for name, data in [
        ("case-bridge.json.gz", private),
        ("composition.json.gz", c13 + c14),
        ("website.json", public),
        ("w15-owner-preflight.json", grants),
    ]:
        body = encoded(data)
        immutable_write(dest / name, gzip.compress(body, mtime=0) if name.endswith(".gz") else body)
    return public


if __name__ == "__main__":
    import argparse

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("evidence", type=Path)
    cli.add_argument("destination", type=Path)
    cli.add_argument("--historical-check", action="store_true")
    args = cli.parse_args()
    run(Path("."), args.evidence, args.destination, historical_check=args.historical_check)
