"""Apply explicit terminal DNPs and corroborated RB/HB credits in a separate outcome edition."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from urllib.request import Request, urlopen

from .s81a_licensed import STAT, table
from .s82_prop import dump_rows, raw_rows, read
from .s82_prop_inputs import digest, gzip_bytes
from .s82_prop_labels import rows
from .selection_policy import encoded
from .statistical_completion_sources import roster_rows

BASE = "b70f944a2722b51d77fd3a93ceeae40e87d06db7ebfa0daab6ebe93c83a86fb7"
LOCKS = {
    "final-events.json": "d9d1718729b5ac22bd7f179ebd3a6273ef2ea34922844004c9f2c38df95a6307",
    "rosters.json": "57fe2e89cb1f4688a09b60df829f6212c7a3d5b874856b16515cf004722e36a7",
    "historical-role-decisions.json": "6ac877f9781eca5d6a5b77dd322f4de94d92617214b82705212d99a82501504e",
    "snap_counts_2026.csv.gz": "0430d1ab75ff536bb6b793a4ef932a2dcd5eaf16f02f6ff0aa88718724410b57",
    "period_credit_plays.json": "bd9b2a6fc3cabad908d0b99a95558f21aa631626e29ff69decfb49d68a117c6a",
    "stats_player_week_2026.csv.gz": "9965441e498f196037fba1493bd58739d9f8df87364f2db717a2ccfe21d3914e",
    "roster_weekly_2026.csv.gz": "e75a1ec73bb9aaf13d9f63ebce203a3115513326a6bd1129e53f25522b5177b0",
}
TEAMS = {"LA": "LAR"}


def fetch_roster(event, tid, cache, online):
    key = f"roster-{event}-{tid}"
    url = f"https://sports.core.api.espn.com/v2/sports/football/leagues/nfl/events/{event}/competitions/{event}/competitors/{tid}/roster?limit=150"
    body = cache / key
    receipt = cache / (key + ".receipt.json")
    if not body.exists():
        if not online:
            return {}, dict(url=url, status="source not retained")
        try:
            with urlopen(
                Request(
                    url,
                    headers={
                        "User-Agent": "NFL Matchup and Context Lab public source verification"
                    },
                ),
                timeout=12,
            ) as stream:
                data = stream.read()
                if stream.status != 200:
                    raise ValueError("Unsuccessful final-roster request")
                roster_rows(data, event, tid)
                meta = dict(
                    url=url,
                    observed=datetime.now(timezone.utc).isoformat(),
                    response_date=stream.headers.get("Date"),
                    status=stream.status,
                )
                cache.mkdir(exist_ok=True, parents=True)
                body.write_bytes(data)
                meta["sha256"] = digest(body)
                receipt.write_bytes(encoded(meta))
        except (OSError, ValueError, KeyError) as err:
            return {}, dict(
                url=url,
                status="acquisition failed",
                reason=str(err),
                observed=datetime.now(timezone.utc).isoformat(),
            )
    meta = json.loads(receipt.read_bytes())
    if meta["sha256"] != digest(body) or meta["url"] != url:
        raise ValueError("Changed retained roster")
    return roster_rows(body.read_bytes(), event, tid), meta


def extract(evidence, folder, online=False):
    files = {
        "final-events.json": evidence / "audit4/integrity/sources",
        "rosters.json": evidence / "audit4/integrity/sources",
        "historical-role-decisions.json": evidence / "audit4/integrity/result",
        "period_credit_plays.json": evidence / "ranking-supplement/2026/period",
    }
    for nm in LOCKS:
        files[nm] = files.get(nm, evidence / "external") / nm
        if digest(files[nm]) != LOCKS[nm]:
            raise ValueError("Changed retained qualification source: " + nm)
    if digest(folder / "outcomes.ndjson.gz") != BASE:
        raise ValueError("Different original grading edition")
    cases = [r for r in rows(folder / "outcomes.ndjson.gz") if r["state"] == "unknown"]
    games = {
        g["game"]: (e, g)
        for e, g in json.loads(files["final-events.json"].read_bytes()).items()
        if g["status"] == "STATUS_FINAL"
    }
    cached = {
        (r["event"], r["team"]): r
        for r in json.loads(files["rosters.json"].read_bytes())
    }
    confirmed = {
        (r["event"], r["player"]): r
        for r in json.loads(files["historical-role-decisions.json"].read_bytes())
    }
    roster = {
        (r["week"], r["gsis_id"]): r
        for r in table(files["roster_weekly_2026.csv.gz"])
        if r["week"] in ("2", "3")
    }
    snap = {
        (r["game_id"], r["pfr_player_id"]): r
        for r in table(files["snap_counts_2026.csv.gz"])
        if r["week"] in ("2", "3")
    }
    week = {
        (r["game_id"], r["player_id"]): r
        for r in table(files["stats_player_week_2026.csv.gz"])
        if r["week"] in ("2", "3")
    }
    plays = defaultdict(list)
    for ev, pl, order, period, credits in json.loads(
        files["period_credit_plays.json"].read_bytes()
    ):
        for t, gs, sc in credits:
            plays[ev, gs].append([pl, TEAMS.get(t, t), sc])
    selected = {}
    attempted = {}
    for r in cases:
        game, ath = r["event"], r["athlete"]
        if (game, ath) in selected:
            continue
        ev, g = games[game]
        team = TEAMS.get(r["team"], r["team"])
        opp = TEAMS.get(r["opponent"], r["opponent"])
        if {team, opp} != set(g["teams"]):
            raise ValueError("Roster lookup wrong opponent")
        role = roster[str(r["week"]), ath]
        if (
            role["espn_id"] != r["espn_player"]
            or TEAMS.get(role["team"], role["team"]) != team
        ):
            raise ValueError("Roster ID mismatch")
        s = snap.get((game, role["pfr_id"]))
        w = week.get((game, ath))
        if s and {
            TEAMS.get(s["team"], s["team"]),
            TEAMS.get(s["opponent"], s["opponent"]),
        } != {team, opp}:
            raise ValueError("Snap game mismatch")
        snaps = (
            {k: int(s[k]) for k in ("offense_snaps", "defense_snaps", "st_snaps")}
            if s
            else None
        )
        positive = bool(s and any(snaps.values()))
        if w and (
            TEAMS.get(w["team"], w["team"]),
            TEAMS.get(w["opponent_team"], w["opponent_team"]),
        ) != (team, opp):
            raise ValueError("Weekly game-team mismatch")
        h = confirmed.get((game, ath))
        reported = cached.get((ev, team))
        meta = None
        member = None
        if reported:
            source = reported["source"]
            tid = g["teams"][team]
            body = evidence / "audit4/integrity/source-cache" / source
            m = json.loads((body.parent / (source + ".receipt.json")).read_bytes())
            if digest(body) != m["sha256"]:
                raise ValueError("Changed original roster evidence")
            reopened = roster_rows(body.read_bytes(), ev, tid)
            if reopened != reported["members"]:
                raise ValueError("Recipient and raw roster facts disagree")
            member = reopened.get(r["espn_player"])
            meta = m
        elif not positive and not w and not plays.get((game, ath)):
            k = ev, g["teams"][team]
            if k not in attempted:
                attempted[k] = fetch_roster(
                    *k, folder.parent / "participation-source-cache", online
                )
            members, meta = attempted[k]
            member = members.get(r["espn_player"])
        selected[game, ath] = dict(
            event=game,
            athlete=ath,
            team=r["team"],
            opponent=r["opponent"],
            position=r["position"],
            espn_player=r["espn_player"],
            espn_event=ev,
            team_id=g["teams"][team],
            scheduled_kickoff=g["kickoff"],
            terminal_event=g["status"],
            pfr_player=role["pfr_id"],
            pfr=snaps,
            pfr_team=s["team"] if s else None,
            role_receipt=h,
            weekly_exist=w is not None,
            weekly={k: w[v] for k, v in STAT.items()} if w else None,
            weekly_position=w["position"] if w else None,
            source_plays=plays.get((game, ath), []),
            terminal_roster_member=member,
            terminal_roster_receipt=meta,
        )
    result = dict(
        source_sha256=LOCKS,
        original_labels_sha256=BASE,
        cases=list(selected.values()),
        bounded_additional_team_rosters=len(attempted),
    )
    gzip_bytes(folder / "participation-input.json.gz", encoded(result))


def revised(r, q):
    if r["actual"] is not None or r["state"] != "unknown":
        raise ValueError("May only amend unresolved records")
    if (
        r["event"],
        r["athlete"],
        r["team"],
        r["opponent"],
        r["espn_player"],
        r["position"],
    ) != tuple(
        q[k]
        for k in ("event", "athlete", "team", "opponent", "espn_player", "position")
    ):
        raise ValueError("Amendment identity mismatch")
    if q["terminal_event"] != "STATUS_FINAL":
        raise ValueError("Nonfinal event")
    member = q["terminal_roster_member"]
    sp = q["pfr"] or {}
    plays = q["source_plays"]
    role = q["role_receipt"]
    w = q["weekly"]
    if member and member["did_not_play"]:
        if member["starter"] or any(sp.values()) or plays or q["weekly_exist"]:
            return "unknown", None, "explicit DNP conflicts with participation"
        return (
            "dnp",
            None,
            "explicit terminal roster DNP; no game snaps, weekly statistical record, or play credit",
        )
    if sp.get("offense_snaps", 0) > 0:
        if not role or not (
            role["confirmed"]
            == role["strict_v3"]
            == q["position"]
            == q["weekly_position"]
            and role["off_snap"] == sp["offense_snaps"]
        ):
            return (
                "unknown",
                None,
                "positive offensive snaps; role or credited-population qualification unresolved",
            )
        if TEAMS.get(q["pfr_team"], q["pfr_team"]) != TEAMS.get(r["team"], r["team"]):
            return "unknown", None, "snap team conflict"
        cat = r["category"]
        total = sum(c.get(cat, 0) for _, _, c in plays)
        if (
            not w
            or w[cat] in (None, "")
            or Decimal(w[cat]) != total
            or total != role["official_credits"].get(cat, 0)
            or any(t != TEAMS.get(r["team"], r["team"]) for _, t, _ in plays)
        ):
            return "unknown", None, "play/weekly/official role/credit disagreement"
        return (
            "known",
            total,
            "prior independently qualified terminal RB/HB role with positive snaps and matched literal play/weekly totals",
        )
    if any(sp.values()):
        return (
            "unknown",
            None,
            "only nonoffensive snaps observed under positive-offense contract",
        )
    return (
        "unknown",
        None,
        "no explicit terminal DNP or qualified positive offensive use",
    )


def supplier_amendment_counts(folder, amendments):
    changes = {(r["event"], r["athlete"], r["category"]): r for r in amendments}
    by_id = {}
    for quote in rows(folder / "observations.ndjson.gz"):
        key = quote["event"], quote["athlete"], quote["category"]
        if key in changes:
            for rid in quote["ids"]:
                by_id[rid] = changes[key]
    counts = Counter()
    for r in raw_rows(folder / "nfl-v1.csv.gz"):
        outcome = by_id.get(r["outcome_id"])
        if not outcome:
            continue
        if r["actual_value"] == "":
            comparison = "supplier_value_missing"
        elif outcome["state"] == "dnp":
            comparison = "supplier_number_on_statistical_DNP"
        else:
            comparison = (
                "numeric_agreement"
                if Decimal(r["actual_value"]) == outcome["actual"]
                else "numeric_disagreement"
            )
        counts[outcome["state"] + "_" + comparison] += 1
    return dict(counts)


def apply(folder, public):
    if digest(folder / "outcomes.ndjson.gz") != BASE:
        raise ValueError("Missing original outcome edition")
    obj = read(folder / "participation-input.json.gz")
    if obj["source_sha256"] != LOCKS or obj["original_labels_sha256"] != BASE:
        raise ValueError("Incompatible supporting edition")
    cases = {(r["event"], r["athlete"]): r for r in obj["cases"]}
    result = []
    amendments = []
    counter = Counter()
    for r in rows(folder / "outcomes.ndjson.gz"):
        if r["state"] == "unknown":
            q = cases[r["event"], r["athlete"]]
            state, value, reason = revised(r, q)
            counter[reason] += 1
            if state != "unknown":
                r = {
                    **r,
                    "actual": value,
                    "state": state,
                    "reason": reason,
                    "external_credit_witness": "participation-input.json.gz",
                }
                amendments.append(r)
        result.append(r)
    dump_rows(folder / "outcomes-v2.ndjson.gz", result)
    dump_rows(folder / "participation-amendments.ndjson.gz", amendments)
    out = dict(
        original_labels_sha256=BASE,
        labels_v2_sha256=digest(folder / "outcomes-v2.ndjson.gz"),
        amendments_sha256=digest(folder / "participation-amendments.ndjson.gz"),
        source_projections_sha256=digest(folder / "participation-input.json.gz"),
        original_raw_source_sha256=LOCKS,
        supplier_rows_for_amended_terms=supplier_amendment_counts(folder, amendments),
        adjudications=dict(counter),
        original_states=dict(
            Counter(r["state"] for r in rows(folder / "outcomes.ndjson.gz"))
        ),
        revised_states=dict(Counter(r["state"] for r in result)),
        new_qualified=dict(Counter(r["state"] for r in amendments)),
        source_roster_distinct_new_requests=obj["bounded_additional_team_rosters"],
        new_requests_with_authenticated_response=len(
            {
                r["terminal_roster_receipt"]["sha256"]
                for r in obj["cases"]
                if r["terminal_roster_receipt"]
                and r["terminal_roster_receipt"].get("status") == 200
            }
        ),
        distinct_reopened_games=len({r["event"] for r in obj["cases"]}),
        distinct_reopened_athlete_games=len(cases),
        original_forecasts_changed=0,
    )
    (public / "propline-participation.json").write_bytes(encoded(out))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private", type=Path, required=True)
    p.add_argument("--reports", type=Path, required=True)
    p.add_argument("--extract-from", type=Path)
    p.add_argument("--source-online", action="store_true")
    a = p.parse_args()
    if a.extract_from:
        extract(a.extract_from, a.private, a.source_online)
    apply(a.private, a.reports)
