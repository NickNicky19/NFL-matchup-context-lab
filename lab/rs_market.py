"""Freeze exact W13 observed statistical thresholds, provenance and explicit exclusions."""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import json
from math import isfinite
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from .reproduce_rates import team_code

ROOT = Path(__file__).resolve().parents[1]
MARKETS = {
    "Longest Reception (incl. overtime)": (
        "longest_reception",
        "FULL",
        "normal",
        ("RB", "WR", "TE"),
    )
}
for phrase, period in (("1st Quarter", "Q1"), ("1st Half", "H1")):
    for action, category, role in (
        ("Passing", "pass_yd", "QB"),
        ("Rushing", "rush_yd", "RB"),
    ):
        MARKETS[f"{phrase} Total {action} Yards"] = category, period, "normal", (role,)
        MARKETS[f"{action} Yards Milestones - {phrase}"] = (
            category,
            period,
            "milestone",
            (role,),
        )
ROSTER = "e75a1ec73bb9aaf13d9f63ebce203a3115513326a6bd1129e53f25522b5177b0"
SCHEDULE = "1563df29815013e192eb67536440be2b799da9c610945afd72b82b6ee70e3f4e"
BOARD = "7c3af519575177b4c150de2d3298133f2bb714b8"


def canon(x):
    return json.dumps(
        x, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def sha(x):
    return hashlib.sha256(x).hexdigest()


def dump(path, x):
    b = canon(x) + b"\n"
    if path.suffix == ".gz":
        with (
            path.open("wb") as fp,
            gzip.GzipFile(filename="", mtime=0, mode="wb", fileobj=fp) as f,
        ):
            f.write(b)
    else:
        path.write_bytes(b)
    return sha(b)


def ts(value):
    if not value:
        return None
    if isinstance(value, int):
        return datetime.fromtimestamp(value / 1000, timezone.utc)
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.utcoffset() is None:
        raise ValueError("unqualified timezone")
    return dt


def numeric(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and isfinite(x)


def raw(data, receipt):
    with gzip.open(data / (receipt["name"] + ".gz")) as f:
        b = f.read()
    if sha(b) != receipt["sha256"] or len(b) != receipt["bytes"]:
        raise ValueError("source hash or size differs")
    return json.loads(b)


def event_map(board, calendar, sleeper):
    bg = {g["id"]: g for g in board["games"]}
    out = {}
    for r in calendar:
        if (r["season"], r["game_type"], r["week"]) != ("2026", "REG", "13"):
            continue
        e = r["espn"]
        b = bg[e]
        h, a = team_code(r["home_team"]), team_code(r["away_team"])
        kt = ts(b["kickoff"]).astimezone(ZoneInfo("America/New_York"))
        if (b["home"], b["away"], kt.strftime("%Y-%m-%d"), kt.strftime("%H:%M")) != (
            h,
            a,
            r["gameday"],
            r["gametime"],
        ):
            raise ValueError("event conflict")
        matches = [
            n
            for n in sleeper
            if n["week"] == 13
            and n["date"] == r["gameday"]
            and (team_code(n["home"]), team_code(n["away"])) == (h, a)
        ]
        if len(matches) != 1:
            raise ValueError("ambiguous native schedule")
        game = str(matches[0]["game_id"])
        if game in out:
            raise ValueError("duplicate native event")
        out[game] = dict(
            event=e,
            game=r["game_id"],
            home=h,
            away=a,
            kickoff=b["kickoff"],
            sleeper_game=game,
        )
    if len(out) != len(bg) or len(bg) != 14:
        raise ValueError("incomplete W13 schedule")
    return out


def ref_id(value, noun):
    m = re.search("/" + noun + r"/(\d+)(?:[/?]|$)", value or "")
    return m[1] if m else None


def extract(directory, board, roster, schedule):
    receipts = [
        r
        for n in [
            "expanded-source-intake",
            "expanded-source-pages",
            "season-source-intake",
        ]
        for r in json.loads((directory / (n + ".json")).read_bytes())
    ]
    data = directory / "bodies"
    native = next(r for r in receipts if r["name"] == "sleeper-season-schedule.json")
    b = board.read_bytes()
    if (
        hashlib.sha1(f"blob {len(b)}\0".encode() + b).hexdigest() != BOARD
        or sha(roster.read_bytes()) != ROSTER
        or sha(schedule.read_bytes()) != SCHEDULE
    ):
        raise ValueError("baseline changed")
    with gzip.open(schedule, "rt") as f:
        games = event_map(json.loads(b), csv.DictReader(f), raw(data, native))
    with gzip.open(roster, "rt") as f:
        members = [
            {
                k: team_code(x[k]) if k == "team" else x[k]
                for k in ("gsis_id", "sleeper_id", "espn_id", "position", "team")
            }
            for x in csv.DictReader(f)
            if (x["season"], x["week"], x["game_type"]) == ("2026", "13", "REG")
        ]
    targets = []
    slates = defaultdict(Counter)
    pages = defaultdict(list)
    incomplete = []
    for rec in receipts:
        n = rec["name"]
        rows = raw(data, rec)
        if n == "sleeper-season-schedule.json":
            continue
        if n == "sleeper-expanded.json":
            for i, x in enumerate(rows):
                if x.get("sport") != "nfl":
                    continue
                eid = games.get(str(x.get("game_id")), {}).get("event")
                label = x.get("wager_type", "UNKNOWN")
                slates["Sleeper/" + str(eid)][label] += 1
                if label != "longest_reception":
                    continue
                opts = x.get("options") or []
                keep = (
                    "status",
                    "game_status",
                    "subject_type",
                    "season",
                    "sport",
                    "subject_position",
                    "subject_team",
                    "subject_id",
                    "outcome",
                    "outcome_value",
                    "payout_multiplier",
                    "line_type",
                    "game_id",
                    "line_id",
                    "outcome_type",
                    "wager_type",
                )
                targets.append(
                    dict(
                        source="Sleeper",
                        event=eid,
                        sleeper_game=str(x["game_id"]),
                        category="longest_reception",
                        period="FULL",
                        kind="normal",
                        sleeper=str(x.get("subject_id", "")),
                        label=label,
                        line=opts[0].get("outcome_value") if opts else None,
                        status=x.get("status"),
                        options=[{k: o.get(k) for k in keep} for o in opts],
                        source_updated=x.get("updated_at"),
                        observed=rec["observed"],
                        ref=[n, 1, i],
                        source_sha=rec["sha256"],
                    )
                )
            continue
        e = rec["event"]
        pg = rows["pageIndex"]
        pages[e].append([rows["count"], rows["pageCount"], pg, len(rows["items"])])
        for i, x in enumerate(rows["items"]):
            label = x.get("type", {}).get("name", "UNKNOWN")
            slates["DK/" + e][label] += 1
            if label not in MARKETS:
                continue
            a, p, k, _ = MARKETS[label]
            t = (x.get("current") or {}).get("target", {})
            if (
                ref_id(x.get("provider", {}).get("$ref"), "casinos") != "100"
                or ref_id(x.get("competition", {}).get("$ref"), "competitions") != e
            ):
                raise ValueError("different provider or event")
            targets.append(
                dict(
                    source="ESPN_DraftKings_100",
                    event=e,
                    category=a,
                    period=p,
                    kind=k,
                    label=label,
                    espn=ref_id(x.get("athlete", {}).get("$ref"), "athletes"),
                    line=t.get("value"),
                    display=t.get("displayValue"),
                    source_updated=x.get("lastUpdated"),
                    observed=rec["observed"],
                    ref=[n, pg, i],
                    source_sha=rec["sha256"],
                    type_id=x.get("type", {}).get("id"),
                )
            )
    for e, p in pages.items():
        ng = {r[1] for r in p}
        inds = {r[2] for r in p}
        if len(ng) != 1 or inds != set(range(1, max(ng) + 1)) or len(inds) != len(p):
            raise ValueError("missing source page")
        if len({v[0] for v in p}) != 1 or sum(r[3] for r in p) != p[0][0]:
            incomplete.append(e)
    if len(pages) != 14:
        raise ValueError("missing ESPN event")
    return dict(
        receipts=receipts,
        games=list(games.values()),
        roster=members,
        target_rows=targets,
        slates=slates,
        pages=pages,
        page_population_changed=incomplete,
    )


def qualify(r, events, roster):
    g = events.get(r["event"])
    observed = ts(r["observed"])
    update = ts(r["source_updated"])
    bad = []
    if not g:
        bad.append("unresolved event")
    elif r["source"] == "Sleeper" and r.get("sleeper_game") != g["sleeper_game"]:
        bad.append("native event differs from schedule")
    if not observed:
        bad.append("missing observation time")
    elif g and observed >= ts(g["kickoff"]):
        bad.append("not recorded before kickoff")
    if not update:
        bad.append("missing source update")
    elif observed and update > observed:
        bad.append("reported update after observation")
    if not numeric(r["line"]):
        bad.append("missing numeric threshold")
    pay = {}
    if r["source"] == "Sleeper":
        pid = r["sleeper"]
        roles = ("RB", "WR", "TE")
        if (r["category"], r["period"], r["kind"], r["label"]) != (
            "longest_reception",
            "FULL",
            "normal",
            "longest_reception",
        ):
            bad.append("target differs from source contract")
        opts = r["options"]
        sides = {o["outcome"]: o for o in opts}
        if not (
            len(opts) == 2
            and set(sides) == {"over", "under"}
            and r["status"] == "active"
            and all(
                str(o["subject_id"]) == pid
                and str(o["game_id"]) == r["sleeper_game"]
                and str(o["season"]) == "2026"
                and o["sport"] == "nfl"
                and o["line_type"] == "normal"
                and o["game_status"] == "pre_game"
                and o["wager_type"] == r["label"]
                and o["outcome_type"] == "over_under"
                and o["subject_type"] == "player"
                and o["outcome_value"] == r["line"]
                and o["status"] == "active"
                for o in opts
            )
        ):
            bad.append("incomplete active two-sided contract")
        have = roster.get(("sleeper_id", pid), set())
        for o in opts:
            have = {
                h
                for h in have
                if h[2] == team_code(o["subject_team"])
                and h[3] == o["subject_position"]
            }
        pay = {}
        for name, o in sides.items():
            try:
                pay[name] = float(o["payout_multiplier"])
            except (TypeError, ValueError):
                pay[name] = None
        if not all(numeric(v) and v > 0 for v in pay.values()):
            bad.append("missing source payout")
    else:
        contract = MARKETS.get(r["label"])
        roles = contract[3] if contract else ()
        if (
            r["source"] != "ESPN_DraftKings_100"
            or not contract
            or contract[:3] != (r["category"], r["period"], r["kind"])
        ):
            bad.append("target differs from source contract")
        have = roster.get(("espn_id", r["espn"]), set())
        disp = str(r.get("display") or "")
        try:
            v = float(disp.removesuffix("+") if r["kind"] == "milestone" else disp)
        except ValueError:
            v = None
        if v != r["line"] or (
            r["kind"] == "milestone"
            and (not disp.endswith("+") or v is None or not v.is_integer())
        ):
            bad.append("unqualified milestone or display")
    if g:
        have = {h for h in have if h[2] in (g["home"], g["away"])}
    who = next(iter(have)) if len(have) == 1 else (None,) * 5
    if len(have) != 1:
        bad.append("unresolved stable player or team")
    elif who[3] not in roles:
        bad.append("position outside requested target")
    return bad, who, pay


def evaluate(facts):
    events = {r["event"]: r for r in facts["games"]}
    roster = defaultdict(set)
    for r in facts["roster"]:
        if not r["gsis_id"]:
            continue
        for k in ("sleeper_id", "espn_id"):
            if r[k]:
                roster[k, r[k]].add(
                    (
                        r["gsis_id"],
                        r["sleeper_id"],
                        r["team"],
                        r["position"],
                        r["espn_id"],
                    )
                )
    pending = defaultdict(list)
    dropped = []
    counts = Counter()
    for r in facts["target_rows"]:
        bad, who, pay = qualify(r, events, roster)
        if bad:
            counts.update(bad)
            dropped.append(dict(source_ref=r["ref"], event=r["event"], reasons=bad))
            continue
        key = (
            r["source"],
            r["event"],
            who[0],
            r["category"],
            r["period"],
            r["kind"],
            r["line"],
        )
        pending[key].append((r, who, pay))
    out = []
    for key, items in sorted(pending.items()):
        src, e, gsis, c, period, k, line = key
        g = events[e]
        r, who, pay = items[0]
        if len({z for _, z, _ in items}) != 1 or (src == "Sleeper" and len(items) > 1):
            raise ValueError("conflicting market identity")
        out.append(
            dict(
                market_id=sha(canon(key)),
                source=src,
                event=e,
                game=g["game"],
                season=2026,
                week=13,
                gsis=gsis,
                sleeper=who[1],
                team=who[2],
                opponent=g["away"] if who[2] == g["home"] else g["home"],
                role=who[3],
                espn=who[4],
                category=c,
                period=period,
                kind=k,
                threshold=line,
                comparator=">=" if k == "milestone" else "over/under/equal",
                source_payout_multipliers=pay,
                offered_sides=sorted(pay)
                if pay
                else ["at_least"]
                if k == "milestone"
                else [],
                venue_action="unknown",
                venue_settlement="unknown",
                source_update_utc=sorted(
                    {ts(x["source_updated"]).isoformat() for x, _, _ in items}
                ),
                observed_utc=min(x["observed"] for x, _, _ in items),
                kickoff=g["kickoff"],
                source_rows=sorted(x["ref"] for x, _, _ in items),
                source_body_sha256=sorted({x["source_sha"] for x, _, _ in items}),
            )
        )
    groups = Counter(
        (r["source"], r["category"], r["period"], r["kind"], r["role"]) for r in out
    )
    return (
        out,
        dropped,
        dict(
            raw_target_rows=len(facts["target_rows"]),
            eligible_source_rows=sum(len(r["source_rows"]) for r in out),
            unique_thresholds=len(out),
            excluded_raw_rows=len(dropped),
            exclusions=counts,
            unique_events=len({r["event"] for r in out}),
            unique_players=len({r["gsis"] for r in out}),
            by_target=[
                dict(source=s, category=c, period=p, kind=k, role=r, count=n)
                for (s, c, p, k, r), n in sorted(groups.items())
            ],
        ),
    )


def replay(facts, private, public):
    if private.resolve().is_relative_to(ROOT):
        raise ValueError("exact quotes require private output")
    private.mkdir(parents=True, exist_ok=True, mode=0o700)
    qualified, rejected, summary = evaluate(facts)
    psha = dump(private / "qualified-thresholds.json", qualified)
    rsha = dump(private / "quarantined-rows.json", rejected)
    raw_sha = sha(canon(facts) + b"\n")
    body_rows = [
        {
            k: r.get(k)
            for k in (
                "name",
                "bytes",
                "sha256",
                "compressed_sha256",
                "event",
                "observed",
                "http_date",
                "last_modified",
                "url",
            )
        }
        for r in facts["receipts"]
    ]
    total = Counter()
    for _, cnt in facts["slates"].items():
        total.update(cnt)
    h = dict(
        schema="lab-observed-expanded-market-mask/1",
        raw_private_sources=body_rows,
        normalized_facts_sha256=raw_sha,
        qualified_ordered_threshold_sha256=psha,
        excluded_source_rows_sha256=rsha,
        **summary,
        espn_raw_all_market_rows=sum(
            sum(row.values())
            for src, row in facts["slates"].items()
            if src.startswith("DK/")
        ),
        sleeper_nfl_market_groups=sum(
            sum(row.values())
            for src, row in facts["slates"].items()
            if src.startswith("Sleeper/")
        ),
        distinct_raw_market_labels=len(total),
        page_count=sum(len(z) for z in facts["pages"].values()),
        page_population_changed=facts["page_population_changed"],
        market_labels_by_source_group={k: len(v) for k, v in facts["slates"].items()},
        source_schedule={
            "website_git_blob": BOARD,
            "nflverse_schedule_sha256": SCHEDULE,
            "nflverse_weekly_roster_sha256": ROSTER,
        },
        ordering="source, ESPN event, GSIS player, numerical category, period, normal/milestone and exact threshold; SHA-256 binds the complete private ordered projection including threshold values, prices when present and UTC observations",
        scope="Contemporaneous quote observation only. Bookmaker prices absent on ESPN. Sleeper payouts are pick-product multipliers. Actual settlement and appearance/void contract unverified. Duplicate ESPN threshold rows do not establish two offered prices. Explicit >= milestones remain separate.",
    )
    public.parent.mkdir(parents=True, exist_ok=True)
    dump(public, h)
    return h


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--facts", type=Path, required=True)
    parser.add_argument("--private", type=Path, required=True)
    parser.add_argument("--public", type=Path, required=True)
    parser.add_argument("--capture", type=Path)
    for v in ("board", "roster", "schedule"):
        parser.add_argument("--" + v, type=Path)
    args = parser.parse_args()
    if args.capture:
        if args.facts.resolve().is_relative_to(ROOT):
            raise ValueError("facts require private retention")
        facts = extract(args.capture, args.board, args.roster, args.schedule)
        dump(args.facts, facts)
    else:
        with gzip.open(args.facts, "rt") as f:
            facts = json.load(f)
    result = replay(facts, args.private, args.public)
    print(
        json.dumps(
            {
                k: result[k]
                for k in (
                    "unique_thresholds",
                    "qualified_ordered_threshold_sha256",
                    "exclusions",
                )
            }
        )
    )
