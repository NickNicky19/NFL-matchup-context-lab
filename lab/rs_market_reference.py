"""Reconstruct the exact observed W13 market key set from the minimized source with independent SQL joins."""

import argparse
import collections
import datetime
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3


def epoch(value):
    if isinstance(value, str):
        instant = datetime.datetime.fromisoformat(value)
        if instant.utcoffset() is None:
            raise ValueError("clock without offset")
        return instant.timestamp()
    return value / 1000 if value else None


def provider_contract(row):
    longest = ("longest_reception", "FULL", "normal")
    label = row["label"]
    if row["source"] == "Sleeper":
        return longest if label == "longest_reception" else None
    if row["source"] != "ESPN_DraftKings_100":
        return None
    if label == "Longest Reception (incl. overtime)":
        return longest
    ordinary = re.fullmatch(r"1st (Quarter|Half) Total (Passing|Rushing) Yards", label)
    milestone = re.fullmatch(
        r"(Passing|Rushing) Yards Milestones - 1st (Quarter|Half)", label
    )
    if ordinary:
        period, stat = ordinary.groups()
        kind = "normal"
    elif milestone:
        stat, period = milestone.groups()
        kind = "milestone"
    else:
        return None
    return (
        "pass_yd" if stat == "Passing" else "rush_yd",
        "Q1" if period == "Quarter" else "H1",
        kind,
    )


def audit(facts, issued):
    db = sqlite3.connect(":memory:")
    db.executescript("""
      create table game(id primary key, home, away, kickoff real, native_id);
      create table roster(gsis, sleeper, espn, pos, team);
      create table raw(i integer primary key, book, event, native, subject_team, subject_role, cat, period, kind, target real, obs real, upd real, valid integer);
    """)
    db.executemany(
        "insert into game values(?,?,?,?,?)",
        [
            (g["event"], g["home"], g["away"], epoch(g["kickoff"]), g["sleeper_game"])
            for g in facts["games"]
        ],
    )
    db.executemany(
        "insert into roster values(?,?,?,?,?)",
        [
            (p["gsis_id"], p["sleeper_id"], p["espn_id"], p["position"], p["team"])
            for p in facts["roster"]
            if p["gsis_id"]
        ],
    )
    for i, r in enumerate(facts["target_rows"]):
        is_sleeper = r["source"] == "Sleeper"
        t = r["line"]
        valid = (
            isinstance(t, (int, float))
            and not isinstance(t, bool)
            and math.isfinite(t)
            and provider_contract(r) == (r["category"], r["period"], r["kind"])
        )
        who = r["sleeper"] if is_sleeper else r["espn"]
        tm = pos = None
        if is_sleeper:
            opts = r["options"]
            valid = (
                valid
                and len(opts) == 2
                and sorted(o["outcome"] for o in opts) == ["over", "under"]
                and r["status"] == "active"
                and db.execute(
                    "select 1 from game where id=? and native_id=?",
                    (r["event"], r["sleeper_game"]),
                ).fetchone()
                is not None
            )
            for o in opts:
                a = {"LA": "LAR", "JAC": "JAX", "WSH": "WAS"}.get(
                    o["subject_team"], o["subject_team"]
                )
                if tm is None:
                    tm, pos = a, o["subject_position"]
                try:
                    payout = float(o["payout_multiplier"])
                except (ValueError, TypeError):
                    payout = float("nan")
                valid = (
                    valid
                    and (tm, pos) == (a, o["subject_position"])
                    and math.isfinite(payout)
                    and payout > 0
                    and (o["status"], o["game_status"], o["subject_type"])
                    == ("active", "pre_game", "player")
                    and (str(o["season"]), o["sport"], o["line_type"])
                    == ("2026", "nfl", "normal")
                    and (o["outcome_type"], o["wager_type"])
                    == ("over_under", "longest_reception")
                    and o["outcome_value"] == t
                    and str(o["game_id"]) == r["sleeper_game"]
                    and str(o["subject_id"]) == who
                )
        else:
            s = r.get("display") or ""
            if r["kind"] == "milestone":
                valid = valid and s.endswith("+") and float(t).is_integer()
                s = s.removesuffix("+")
            try:
                valid = valid and float(s) == t
            except ValueError:
                valid = False
        db.execute(
            "insert into raw values(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                i,
                r["source"],
                r["event"],
                who,
                tm,
                pos,
                r["category"],
                r["period"],
                r["kind"],
                t,
                epoch(r["observed"]),
                epoch(r["source_updated"]),
                bool(valid),
            ),
        )
    rows = db.execute("""
      with candidates as (
        select distinct i, book,event,native,gsis,pos,team,sleeper,espn,cat,period,kind,target,obs,upd
        from raw join game on game.id=raw.event join roster on
          ((book='Sleeper' and native=sleeper and subject_team=team and subject_role=pos)
          or (book='ESPN_DraftKings_100' and native=espn))
          and team in (home,away)
        where raw.valid=1 and upd<=obs and obs<kickoff
      ), unique_roles as (select i from candidates group by i having count(*)=1)
      select book,event,gsis,cat,period,kind,target,count(*) from candidates join unique_roles using(i)
        where (cat='pass_yd' and pos='QB') or (cat='rush_yd' and pos='RB') or (cat='longest_reception' and pos in ('RB','WR','TE'))
        group by book,event,gsis,cat,period,kind,target order by book,event,gsis,cat,period,kind,target
    """).fetchall()
    expected = {tuple(r[:-1]): r[-1] for r in rows}
    actual = {}
    for r in issued:
        key = tuple(
            r[k]
            for k in (
                "source",
                "event",
                "gsis",
                "category",
                "period",
                "kind",
                "threshold",
            )
        )
        if key in actual:
            raise ValueError("duplicate published qualification key")
        actual[key] = len(r["source_rows"])
        if r["venue_settlement"] != "unknown" or r["venue_action"] != "unknown":
            raise ValueError("unproved book determination")
    if actual != expected:
        raise ValueError(
            "independent provider clock, roster, identity or threshold disagreement"
        )
    result = {
        "schema": "expanded-market-independent-sql/1",
        "target_source_rows": len(facts["target_rows"]),
        "exact_key_agreements": len(expected),
        "eligible_source_rows": sum(expected.values()),
        "quarantined_raw_rows": len(facts["target_rows"]) - sum(expected.values()),
        "duplicate_qualified_source_rows": sum(expected.values()) - len(expected),
        "by_source": dict(collections.Counter(k[0] for k in expected)),
        "mismatches": 0,
    }
    db.close()
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("facts", "issued", "out"):
        p.add_argument("--" + n, type=Path, required=True)
    a = p.parse_args()
    with gzip.open(a.facts) as f:
        facts = json.load(f)
    cases = a.issued.read_bytes()
    r = audit(facts, json.loads(cases))
    r["checked_case_sha256"] = hashlib.sha256(cases).hexdigest()
    a.out.write_text(json.dumps(r, indent=2, sort_keys=True) + "\n")
    print(json.dumps(r, sort_keys=True))
