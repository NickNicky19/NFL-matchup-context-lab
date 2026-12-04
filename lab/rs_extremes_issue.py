"""Freeze/reopen the owner-private pregame sequence-target laws and public commitments."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
from hashlib import sha256
import json
from pathlib import Path
from urllib.request import Request, urlopen

from . import rs_extremes as model
from .a5_expanded_external import pinned_input

ADDENDUM = "reports/ranking-supplement/extremes-w13-registration.json"
ADDENDUM_SHA = "d7184a9ff44f433addaf30f87b20158421137e105589d619ed44615c96b389b2"
ADDENDUM_COMMIT = "6349af0e1ba3e090aaf717eb409d8ad211451365"
PARENT = "reports/audit4/expanded-w13-issue.json"
PARENT_SHA = "90837597545974a8273f07f9f5275122a3df7e9914156ffb0a67785d81fbcdec"
RAW_BASES = "0c73fdc2aa2c4dedec91e5d9f0e79f0f07f09653a7ab141d04a298d219cf6771"
ISSUE = "reports/ranking-supplement/extremes-w13-issue.json"
URL = "https://raw.githubusercontent.com/NickNicky19/NFL-matchup-context-lab"


def utc(clock):
    value = datetime.fromisoformat(clock.replace("Z", "+00:00"))
    if value.utcoffset() is None:
        raise ValueError("UTC time is required")
    return value.astimezone(timezone.utc)


def frozen_keys(path, parent):
    h = sha256()
    keys = {}
    with gzip.open(path, "rb") as stream:
        for line in stream:
            h.update(line)
            r = json.loads(line)
            if r["period"] != "GAME" or r["target"] not in ("first_five_reach","longest_reception"):
                continue
            for target in ((model.FIRST,model.LONG) if r["role"] == "RB" else (model.LONG,)):
                key = r["event"], r["team"], r["opponent"], r["role"], r["player"], target
                if key in keys:
                    raise ValueError("Original prospective case key duplicated")
                keys[key] = (r["espn"], r["prior_player_events"])
    if h.hexdigest() != parent["case_ndjson_sha256"]:
        raise ValueError("Original individual forecasts changed")
    return keys


def source_point_map(panel, raw_bases, public_board):
    stable = defaultdict(set)
    for r in panel:
        if r.get("gsis") and r.get("player_id"):
            stable[str(r["player_id"])].add(r["gsis"])
    public = {}
    for row in public_board:
        key = str(row["player_id"]),row["category"],row["position"],row["team"],row["opponent"]
        if key in public:
            raise ValueError("Duplicate published point identity")
        public[key] = row
    result = {}
    for r in raw_bases:
        if r["forecast_base_source"] != "provider_projection" or r["category"] not in ("rec","rush_att"):
            continue
        sid = str(r["player_id"])
        if len(stable[sid]) != 1:
            continue
        key = sid,r["category"],r["position"],r["team"],r["opponent"]
        b = public.get(key)
        if b is None or b["base_source"] != "provider_projection" or (b["point"], b["factor"]) != (r["forecast"], r["factor"]):
            raise ValueError("Pre-kickoff source ledger disagrees with literal board")
        gsis = next(iter(stable[sid]))
        kind = model.FIRST if r["category"] == "rush_att" else model.LONG
        key = (str(b["event"]),gsis,model.team(b["team"]),model.team(b["opponent"]),b["position"],13,kind)
        if key in result:
            raise ValueError("Duplicate provider identity")
        result[key] = r["base"]
    return result


def build(private, factor_audit):
    parent = model.pinned(model.ROOT / PARENT,PARENT_SHA)
    model.pinned(model.ROOT / ADDENDUM,ADDENDUM_SHA)
    people,schedule,panel = model.inputs(private)
    keys = frozen_keys(private/"w13-case-forecasts.ndjson.gz", parent)
    base = model.pinned(factor_audit,RAW_BASES)
    public = json.loads(pinned_input(model.ROOT, "site/data/research/players/2026-w13.json"))
    points = model.provider_points(panel)
    points.update(source_point_map(panel, base, public))
    for g in parent["games"]:
        team1,team2 = g["teams"]
        if g["event"] in schedule:
            raise ValueError("Week 13 later final in pregame feature input")
        schedule[g["event"]] = dict(season=2026,week=13,espn=g["espn"],home_team=team1,away_team=team2)
    rows = []
    for r in model.stream(people,schedule,points,seasons=(2026,),stop=(2026,13)):
        if r["week"] != 13:
            continue
        key = tuple(r[k] for k in ("event","team","opponent","role","player","target"))
        if keys.pop(key,None) != (r["espn"],r["prior_player_events"]):
            raise ValueError("W13 roster, schedule or feature history changed")
        if "actual" in r or "outcome_known" in r:
            raise ValueError("Prospective case includes a target-game outcome")
        rows.append(r)
    if keys:
        raise ValueError("Inherited Week 13 roster lost cases")
    return rows,parent


def registration_observed():
    link = f"{URL}/{ADDENDUM_COMMIT}/{ADDENDUM}"
    req = Request(link, headers={"User-Agent":"NFL-Matchup-Context-Lab-research"})
    with urlopen(req,timeout=30) as response:
        data = response.read()
    if sha256(data).hexdigest()!=ADDENDUM_SHA:
        raise ValueError("Hosted original addendum failed SHA check")
    return dict(url=link, sha256=ADDENDUM_SHA, commit=ADDENDUM_COMMIT,
                observed_utc=datetime.now(timezone.utc).isoformat())


def issue(private, factor, case_file):
    public_file = model.ROOT/ISSUE
    if case_file.exists() or public_file.exists() or case_file.resolve().is_relative_to(model.ROOT):
        raise ValueError("Original already exists or case destination is public")
    registered = registration_observed()
    rows, parent = build(private, factor)
    case_file.parent.mkdir(parents=True, exist_ok=True)
    clock = datetime.now(timezone.utc).isoformat()
    if not utc(registered["observed_utc"]) <= utc(clock) < utc(parent["first_kickoff"]):
        raise ValueError("Late forecast creation")
    ids = model.write_cases(case_file, rows)
    persisted = datetime.now(timezone.utc).isoformat()
    if utc(persisted) >= utc(parent["first_kickoff"]):
        raise ValueError("Late forecast persistence")
    counts = Counter((r["target"],r["role"],arm) for r in rows for arm in r["forecasts"])
    packet=dict(
        schema="sequence-hurdle-W13/1", registration=model.REG_SHA, addendum=registered,
        parent_issue_sha256=PARENT_SHA, parent_cases_sha256=parent["case_ndjson_sha256"],
        private_source_inputs=model.PINS, private_current_raw_bases_sha256=RAW_BASES,
        provider_point_eligibility="Literal unchanged pregame provider volume only; exact game, stable player, historical role and team binding.",
        cutoff_utc=clock, issued_utc=clock, first_persisted_utc=persisted, first_kickoff=parent["first_kickoff"],
        games=parent["games"],cases=len(rows), individual_players=len({r["player"] for r in rows}), **ids,
        original_role_targets=[dict(role=role,target=target,n=n) for (role,target),n in sorted(Counter((r["role"],r["target"]) for r in rows).items())],
        supported=[dict(target=t,role=r,model=a,n=n) for (t,r,a),n in sorted(counts.items())],
        scope="All fixed methods issued under the new observed pregame origin. Statistical threshold/no-qualifier distribution conditional on affirmative offensive appearance; actual settlement unknown.",
    )
    with public_file.open("xb") as f:
        f.write(model.canonical(packet))
    return packet


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--private",required=True,type=Path)
    ap.add_argument("--factor",required=True,type=Path)
    ap.add_argument("--cases",required=True,type=Path)
    ap.add_argument("--replay",action="store_true")
    args=ap.parse_args()
    if args.replay:
        rows,parent=build(args.private,args.factor)
        packet=json.loads((model.ROOT/ISSUE).read_bytes())
        if parent["case_ndjson_sha256"]!=packet["parent_cases_sha256"] or len(rows)!=packet["cases"]:
            raise ValueError("Parent issue changed")
        digest=sha256()
        for r in rows:
            digest.update(model.canonical(r))
        if digest.hexdigest()!=packet["case_sha256"] or sha256(args.cases.read_bytes()).hexdigest()!=packet["gzip_sha256"]:
            raise ValueError("Immutable original case digest mismatch")
        print(digest.hexdigest(),len(rows))
    else:
        p=issue(args.private,args.factor,args.cases)
        print(p["issued_utc"],p["cases"],p["case_sha256"],p["first_kickoff"])


if __name__=="__main__":
    main()
