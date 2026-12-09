"""Verify and grade the sealed W13 Section 77 issue without publishing quotes or player-case labels."""
from __future__ import annotations

import argparse
import base64
from collections import Counter, defaultdict
from contextlib import contextmanager
import fcntl
import gzip
import hashlib
import hmac
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from .evaluate import instant
from .peer_identity import team
from . import rs_source, s77_forward
from .selection_policy import digest, encoded
from .sources import immutable_write

ROOT = Path(__file__).resolve().parents[1]
REPORT = Path("reports/section77")
OUT = Path("releases/section77/forward-grades")
ISSUE_SHA = "33b9e11446f168a9a42bedbb97a94470c2a04e8a9de08c37b499b3b63e16eee1"
WITNESS_SHA = "cf8b6b616e2aa241e338b3e61b7c8acdc1edad1cd44637b2e6c90922058f7890"
REG_SHA = "6276caff92de7d24a3616b56a155c6f07bc4fae44d7b3d2b22967604db929913"
CAPSULE_SHA = "8bd81119567675205acd5e98c91cffd3b604378f2b7ada0f144b665f849c6a88"
ENV = "S77_PRIVATE_GRADE_CAPSULE"
DIRECTIONS = ("abstain","over","under")
STATES = ("win","loss","push","dnp","unresolved")
COMPONENTS = {"rush_rec_yd":("rush_yd","rec_yd")}
RESEARCH_VERSION = "official-sequence-period-update/1"


def hashed(raw):
    return hashlib.sha256(raw).hexdigest()


def pinned(path,expected):
    raw=path.read_bytes()
    if hashed(raw)!=expected:raise ValueError("Changed original commitment or pregame witness")
    return json.loads(raw)


def binding(root=ROOT):
    issue=pinned(root/REPORT/"forward-issue.json",ISSUE_SHA)
    witness=pinned(root/REPORT/"forward-witness.json",WITNESS_SHA)
    pinned(root/REPORT/"forward-registration.json",REG_SHA)
    if (issue["registration_sha256"]!=REG_SHA or witness["public_sha256"]!=ISSUE_SHA or
        witness["private_content_sha256"]!=issue["private_packet_sha256"] or
        witness["case_sha256"]!=issue["case_identity_sha256"] or
        witness["ordered_sha256"]!=issue["ordered_membership_sha256"] or
        not instant(issue["issued_at"])<=instant(witness["observed_utc"])<instant(issue["cohort_first_kickoff"])):
        raise ValueError("Original issue is inconsistent with its pregame GitHub readback")
    return issue


def project(body,issue):
    if hashed(body)!=issue["private_gzip_sha256"]:
        raise ValueError("Changed original private issue")
    raw=gzip.decompress(body)
    if hashed(raw)!=issue["private_packet_sha256"]:raise ValueError("Changed original issue content")
    packet=json.loads(raw);cases=packet["cases"]
    ids=[r["offer_id"] for r in cases]
    if (digest(ids)!=issue["case_identity_sha256"] or len(ids)!=len(set(ids)) or
        digest(packet["lists"])!=issue["ordered_membership_sha256"]):raise ValueError("Changed original cases or ranking")
    indices={value:i for i,value in enumerate(ids)}
    arms=sorted({arm for r in cases for arm in r["decisions"]})
    games=sorted({(r["game"],r["event"],r["kickoff"]) for r in cases})
    points=[]
    for r in cases:
        if set(r["decisions"])!=set(arms):raise ValueError("An original model identity disappeared")
        sides="".join(str(DIRECTIONS.index((r["decisions"][arm] or {}).get("side") or "abstain")) for arm in arms)
        points.append([games.index((r["game"],r["event"],r["kickoff"])),r["gsis"],r["player"],r["team"],r["opponent"],
                       r["role"],r["category"],int(2*r["line"]),sides])
    lists=[[r["model"],r["side"],r["capacity"],[indices[i] for i in r["ordered"]]] for r in packet["lists"]]
    # Salt is derived only from private native option identifiers. Public grade receipts contain tags, never the source IDs.
    salt=hashed(encoded([r["options"][side]["id"] for r in cases for side in ("over","under")]))
    return dict(schema="s77-private-statistical-grading-capsule/1",issue=ISSUE_SHA,models=arms,games=games,
                targets=points,lists=lists,commitment_salt=salt)


def capsule(owner_packet,root=ROOT):
    raw=encoded(project(owner_packet.read_bytes(),binding(root)))
    return base64.b64encode(gzip.compress(raw,mtime=0)).decode(),hashed(raw)


def unpack(value,root=ROOT):
    raw=gzip.decompress(base64.b64decode(value.strip(),validate=True))
    if hashed(raw)!=CAPSULE_SHA:raise ValueError("Private grade capsule did not match its source-bound commitment")
    issue=binding(root)
    d=json.loads(raw)
    games=d["games"];arms=d["models"]
    if d["issue"]!=ISSUE_SHA or sorted({g[0] for g in games})!=issue["games"]:
        raise ValueError("Capsule attached to another original issue")
    rows=[]
    for idx,pid,sleeper,club,opp,pos,cat,double,direction in d["targets"]:
        g,event,kickoff=games[idx]
        if instant(issue["issued_at"])>=instant(kickoff) or int(double)%2!=1 or cat not in s77_forward.CATEGORIES.values():
            raise ValueError("Invalid original statistical target or kickoff")
        line=double/2; oid=digest([2026,13,g,pid,cat,"FULL","sleeper",line])
        if len(direction)!=len(arms) or not set(direction)<={"0","1","2"}:raise ValueError("Invalid registered decisions")
        rows.append(dict(game=g,event=event,kickoff=kickoff,gsis=pid,player=sleeper,team=club,opponent=opp,role=pos,
                         category=cat,line=line,offer_id=oid,sides={arm:DIRECTIONS[int(direction[i])] for i,arm in enumerate(arms)}))
    keys=[r["offer_id"] for r in rows]
    ordered=[dict(model=a,side=s,capacity=n,ordered=[keys[j] for j in indices]) for a,s,n,indices in d["lists"]]
    if len(rows)!=issue["case_count"] or len(set(keys))!=len(rows) or digest(keys)!=issue["case_identity_sha256"] or digest(ordered)!=issue["ordered_membership_sha256"]:
        raise ValueError("Private case identities or fixed order changed")
    for o,w in zip(ordered,issue["lists"],strict=True):
        if digest(o["ordered"])!=w["sha256"] or len(o["ordered"])!=w["filled"]:raise ValueError("Changed individual original list")
    for a in issue["coverage"]:
        count=Counter(r["sides"][a["model"]] for r in rows)
        if (count["over"],count["under"],count["abstain"])!=(a["over"],a["under"],a["abstentions"]):
            raise ValueError("Original availability, decisions or abstentions changed")
    return rows,d


W13_CASES_SHA = "58de5795b85019f85ea23235eb7a8b06a7d99876881e8d6ace7d2983017210fe"
W13_RECLASSIFIED_ASSETS = "1986f9f923265c04f922e9c873ef9725f95996fd42d74875f07e927423293a38"


def original_w13_role_view(data, cases, source_revision):
    """Recover original role support only for the five frozen, identical W13 case sets."""
    if digest([c["offer_id"] for c in cases]) != W13_CASES_SHA:
        return data
    players = data.get("period_player_games", [])
    identity = lambda row: (row["event"], row["team"], row["gsis_id"])
    present = {identity(row) for row in players} & rs_source.REVIEWED_BACKFIELD_ROLES.keys()
    amendments = data.get("backfield_role_amendments")
    if amendments is None:
        if source_revision == W13_RECLASSIFIED_ASSETS and present:
            raise ValueError("Missing originally adjudicated role evidence for amended W13 players")
        return data
    changed = {tuple(key) for key in amendments}
    if len(changed) != len(amendments) or not changed <= rs_source.REVIEWED_BACKFIELD_ROLES.keys():
        raise ValueError("Unknown or duplicated W13 backfield role amendment")
    if source_revision == W13_RECLASSIFIED_ASSETS and not present <= changed:
        raise ValueError("Incomplete backfield role provenance for this exact original W13 source")
    seen = set()
    for row in players:
        key = identity(row)
        if key in changed and key in seen:
            raise ValueError("Duplicate amended player in the original W13 role view")
        seen.add(key)
        if key in changed and row["position"] != rs_source.REVIEWED_BACKFIELD_ROLES[key]:
            raise ValueError("W13 amended role differs from its bound player and event")
    # All four amended source records originally had Unknown position. The native
    # player table omitted those records. A later source with an ordinary unambiguous
    # role has no amendment and retains the independently qualified position.
    return dict(data, period_player_games=[r for r in players if identity(r) not in changed])


def outcome_units(data,source_schedule,cases,at,*,native_book=None,season=2026,week=13):
    """The source loader already requires final scores, four periods, official END GAME and valid credits."""
    events=data["events"]
    finals=set(events)&{c["game"] for c in cases}
    if finals and (data.get("source_quality",{}).get("exceptions") or data.get("unfinished_targets")):
        raise ValueError("Official final snapshot has unreconciled target credits")
    games={c["game"]:(c["event"],c["kickoff"],frozenset((c["team"],c["opponent"]))) for c in cases}
    judged=set();withheld={}
    for game in finals:
        event,kick,sides=games[game];cur=source_schedule.get(game);e=events[game]
        if not (cur and cur["game_type"]=="REG" and int(cur["season"])==season and int(cur["week"])==week and
                str(cur["espn"])==str(event)==str(e["espn"]) and e["game_id"]==game and int(e["week"])==week and
                {team(cur["home_team"]),team(cur["away_team"])}==sides=={team(e["home_team"]),team(e["away_team"])} and
                rs_source.start_utc(cur) and instant(rs_source.start_utc(cur))==instant(kick) and instant(kick)<instant(at)):
            withheld[game]="Game, kickoff, final revision or team identity did not match witnessed origin";continue
        judged.add(game)
    team_totals={}
    for r in data.get("period_team_games",[]):
        if r["event"] not in judged:continue
        k=(r["event"],team(r["team"]))
        if k in team_totals or int(r["week"])!=week or {team(r["team"]),team(r["opponent"])}!=games[r["event"]][2]:
            raise ValueError("Duplicate/unbound official final team side")
        if not {"Q1","Q2","Q3","Q4","FULL"}<=r["periods"].keys():
            raise ValueError("Incomplete final team periods")
        team_totals[k]=r
    if any((g,t) not in team_totals for g in judged for t in games[g][2]):
        raise ValueError("Missing official final team-side credits")
    player={}
    for r in data.get("period_player_games",[]):
        if r["event"] not in judged:continue
        k=r["event"],team(r["team"]),r["gsis_id"]
        if (k in player or int(r["week"])!=week or r["appearance"]!="Positive offensive participation" or
            {team(r["team"]),team(r["opponent"])}!=games[r["event"]][2]):
            raise ValueError("Conflicting final identity or offensive appearance")
        player[k]=r
    units=[]
    for c in cases:
        g,t=c["game"],c["team"]
        actual=None;state="unresolved"
        if g in judged:
            p=player.get((g,t,c["gsis"]));qt=team_totals[g,t]
            fs=COMPONENTS.get(c["category"],(c["category"],))
            if p and team(p["opponent"])==c["opponent"] and p["position"]==c["role"]:
                vals=[p["periods"]["FULL"].get(k) for k in fs]
                if all(qt["qualified"].get(k) is True and type(v) is int for v,k in zip(vals,fs)):
                    actual=sum(vals);state="over" if actual>c["line"] else "under" if actual<c["line"] else "push"
            if native_book is not None:
                from .selection_grades import statistical
                ob=native_book.lookup(season,week,c["event"],c["player"],c["category"],c["kickoff"])
                _,status=statistical(c,ob,at)
                if status=="DNP":
                    if p:raise ValueError("Verified nonappearance contradicts qualified offensive use")
                    state="dnp"
                elif status=="KNOWN" and actual is not None and ob["actual"]!=actual:
                    raise ValueError("Statistical source and independently bound final credits conflict")
        units.append((state,actual))
    return units,sorted(judged),withheld


def selection_state(side,state):
    if state in ("unresolved","push","dnp"):return state
    return "win" if side==state else "loss"


def summarize(cases,packet,units):
    arms=packet["models"]; ordinary=[]
    for a in arms:
        for side in ("over","under"):
            selected=[i for i,c in enumerate(cases) if c["sides"][a]==side]
            f=Counter(selection_state(side,units[i][0]) for i in selected)
            ordinary.append(dict(model=a,side=side,eligible=len(cases),selected=len(selected),
                                 abstentions=sum(c["sides"][a]=="abstain" for c in cases),
                                 **{k:f[k] for k in STATES}))
    lists=[]
    for a,s,n,idx in packet["lists"]:
        f=Counter(selection_state(cases[i]["sides"][a],units[i][0]) for i in idx)
        status=("unfilled" if len(idx)<n else "one_or_more_losses" if f["loss"] else
                "all_hit" if f["win"]==n else "awaiting_outcomes" if f["unresolved"] else "interrupted_statistically")
        lists.append(dict(model=a,side=s,capacity=n,selected=len(idx),unfilled=n-len(idx),
                          **{k:f[k] for k in STATES},ticket=status,ordered_membership_sha256=digest([cases[i]["offer_id"] for i in idx])))
    paired=[]
    for side in ("all","over","under"):
        ids=[i for i,c in enumerate(cases) if all(c["sides"][a] in ("over","under") for a in ("mixed-all","player-all")) and
             (side=="all" or c["sides"]["mixed-all"]==side)]
        eligible=[i for i in ids if units[i][0] in ("over","under")]
        matches=Counter((cases[i]["sides"]["mixed-all"]==units[i][0],cases[i]["sides"]["player-all"]==units[i][0]) for i in eligible)
        from .rs_extremes_scores import interval
        deltas=[int(cases[i]["sides"]["mixed-all"]==units[i][0])-int(cases[i]["sides"]["player-all"]==units[i][0]) for i in eligible]
        ci,_=interval([{"event":cases[i]["game"]} for i in eligible],deltas,4000,1)
        paired.append(dict(stratum=side,side_defined_by="mixed-all",available=len(ids),known_decisions=len(eligible),
                           paired_game_interval95=ci,paired_week_interval=None,
                           supported_games=len({cases[i]["game"] for i in eligible}),distinct_weeks=int(bool(eligible)),
                           agreements=sum(cases[i]["sides"]["mixed-all"]==cases[i]["sides"]["player-all"] for i in ids),
                           both_right=matches[True,True],both_wrong=matches[False,False],mixed_only=matches[True,False],player_only=matches[False,True],
                           paired_accuracy_delta=((matches[True,False]-matches[False,True])/len(eligible) if eligible else None)))
    return ordinary,lists,paired


def score(cases,packet,units,finals,withheld,*,revision,clock,sources):
    ordinary,lists,paired=summarize(cases,packet,units)
    salt=bytes.fromhex(packet["commitment_salt"]);marks=[]
    for c,(state,value) in zip(cases,units,strict=True):
        if state!="unresolved":
            marks.append(hmac.new(salt,c["offer_id"].encode(),hashlib.sha256).hexdigest())
    return dict(schema="s77-public-statistical-grade/1",forecast_issue_sha256=ISSUE_SHA,grade_input_sha256=CAPSULE_SHA,source_revision=revision,
                observed_at=clock,source_assets=sources,qualified_final_games=finals,withheld_events=withheld,eligible=len(cases),known=len(marks),
                outcome_states=dict(Counter(s for s,_ in units)),known_case_commitments=sorted(marks),
                outcome_commitment=hmac.new(salt,encoded(units),hashlib.sha256).hexdigest(),
                ordinary=ordinary,ordered_lists=lists,primary_paired=paired,venue_settlements_verified=0,whole_ticket_probability=None,
                evidence_scope="Statistical only. Unavailable positive offensive status is unresolved. Anonymous case commitments detect support loss. Zero bookmaker action/settlement confirmations.")


@contextmanager
def locked_folder(out):
    out.mkdir(parents=True,exist_ok=True)
    fd=os.open(out,os.O_RDONLY)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX);yield
    finally:os.close(fd)


def reopen(out, *, issue_sha=ISSUE_SHA, input_sha=CAPSULE_SHA):
    records={};successors={}
    for p in out.glob("*.json"):
        if p.name=='current.json':continue
        raw=p.read_bytes();k=hashed(raw);r=json.loads(raw)
        if p.stem!=k or r["forecast_issue_sha256"]!=issue_sha or r["grade_input_sha256"]!=input_sha:raise ValueError("Stored grade revision or original was altered")
        previous=r["previous_grade_sha256"]
        if previous in successors:raise ValueError("Forked grade revision chain")
        successors[previous]=k;records[k]=r
    prev=None;old=None;visited=0
    while prev in successors:
        k=successors[prev];r=records[k]
        marks=r["known_case_commitments"]
        if len(marks)!=len(set(marks)) or r["known"]!=len(marks):raise ValueError("Conflicting previous grade support")
        if old and (instant(r["observed_at"])<instant(old["observed_at"]) or set(old["known_case_commitments"])-set(marks) or
                    set(old["qualified_final_games"])-set(r["qualified_final_games"])):raise ValueError("Regressive prior grade history")
        prev=k;old=r;visited+=1
    if visited!=len(records):raise ValueError("Incomplete grade history")
    point=out/"current.json"
    # A stopped writer can leave exactly one complete content-addressed receipt beyond its pointer.
    # The next call may promote it only after replaying the identical immutable source.
    dangling=False
    if point.is_file():
        mark=json.loads(point.read_bytes());k=mark.get("grade")
        if k not in records or mark!={"grade":k,"known":records[k]["known"],"source_revision":records[k]["source_revision"]}:
            raise ValueError("Invalid grade current pointer")
        if k!=prev:
            if old["previous_grade_sha256"]!=k:raise ValueError("More than one uncommitted grade after the pointer")
            dangling=True
    elif len(records)>1:raise ValueError("Missing initial grade pointer")
    elif records:dangling=True
    return prev,old,dangling


def persist(output,result, *, issue_sha=ISSUE_SHA, input_sha=CAPSULE_SHA):
    with locked_folder(output):
        if result["forecast_issue_sha256"]!=issue_sha or result["grade_input_sha256"]!=input_sha:
            raise ValueError("Source grade binding differs from the original issue")
        previous,old,dangling=reopen(output,issue_sha=issue_sha,input_sha=input_sha)
        if dangling and old["source_revision"]!=result["source_revision"]:
            raise ValueError("Replay the unfinished original grade revision before accepting new data")
        if old:
            if instant(old["observed_at"])>instant(result["observed_at"]):raise ValueError("Outcome clock regressed")
            if set(old["known_case_commitments"])-set(result["known_case_commitments"]) or set(old["qualified_final_games"])-set(result["qualified_final_games"]):
                raise ValueError("Incomplete revision would discard an authenticated final or prior known target")
            from .rs_refresh import verify_progress
            verify_progress({"events":old["qualified_final_games"],"assets":old["source_assets"]},result["source_assets"],result["qualified_final_games"])
            if old["source_revision"]==result["source_revision"]:
                fields=set(result)-{"observed_at"}
                if any(old[k]!=result[k] for k in fields):raise ValueError("A source revision changed its earlier grade")
                if not dangling:return old
                result=old
        if dangling:sha=previous
        else:
            result=result|{"previous_grade_sha256":previous};raw=encoded(result);sha=hashed(raw)
            immutable_write(output/(sha+".json"),raw)
        with NamedTemporaryFile(dir=output,delete=False,prefix=".current-") as f:
            tmp=Path(f.name);f.write(encoded({"grade":sha,"known":result["known"],"source_revision":result["source_revision"]}))
        try:tmp.replace(output/"current.json")
        finally:tmp.unlink(missing_ok=True)
        return result


def hosted(root,data,assets,*,source_revision,observed_at,capsule_b64=None,output=None,native_book=None):
    """Called after independent final qualification. PUBLIC output may be a transaction staging folder."""
    issue=binding(ROOT);refs=rs_source.edition(assets,2026)
    witness=pinned(ROOT/REPORT/"forward-witness.json",WITNESS_SHA)
    if instant(observed_at)<instant(witness["observed_utc"]):
        raise ValueError("Final-source readback precedes the actual original GitHub witness")
    if (rs_source.digest([RESEARCH_VERSION,2026,refs])!=source_revision or
        any(instant(s["updated_at"])>instant(observed_at) for s in refs.values())):
        raise ValueError("Final source revision or availability clocks disagree")
    value=capsule_b64 or os.environ.get(ENV)
    if not value:
        return dict(state="Private grading input not provisioned",case_count=issue["case_count"],qualified_outcomes=None,
                    source_revision=source_revision,forecast_issue_sha256=ISSUE_SHA,reviewed_at=observed_at)
    cases,packet=unpack(value)
    with rs_source.records(assets[rs_source.src.SCHEDULE][1],rs_source.src.LOCK[rs_source.src.SCHEDULE]) as rows:
        schedule={r["game_id"]:r for r in rows if r["game_id"] in issue["games"]}
    official_revision=source_revision
    native_receipts=native_book.receipts(2026,13) if native_book is not None else []
    if native_book is not None and not native_receipts:raise ValueError("Additional DNP source requires immutable authenticated receipts")
    if any(instant(r["first_observed_at"])>instant(observed_at) or instant(r["source_committed_at"])>instant(observed_at) for r in native_receipts):
        raise ValueError("Additional final publication was observed after the assessment")
    if native_receipts:source_revision=digest([official_revision,native_receipts])
    data = original_w13_role_view(data, cases, official_revision)
    units,finals,withheld=outcome_units(data,schedule,cases,observed_at,native_book=native_book)
    result=score(cases,packet,units,finals,withheld,revision=source_revision,clock=observed_at,sources=refs)
    result.update(official_credits_revision=official_revision,authenticated_native_outcome_receipt_sha256=digest(native_receipts) if native_receipts else None)
    return persist(output if output is not None else Path(root)/OUT,result)


def prefinal(value, receipt, output):
    """Cold replay of the witnessed empty final set; no outcome body is required before the earliest original kickoff."""
    capture=pinned(receipt,"35e74771a8d56c52995f835eee226f62bef802ca7f6ba7be5bae1645cd0eac62")
    at=capture["observed_at"]; refs=capture["assets"]; source=capture["revision"];issue=binding()
    witness=pinned(ROOT/REPORT/"forward-witness.json",WITNESS_SHA)
    if (not instant(witness["observed_utc"])<=instant(at)<instant(issue["cohort_first_kickoff"]) or
            set(refs)!=set(rs_source.NAMES) or rs_source.digest([RESEARCH_VERSION,2026,refs])!=source or
            any(instant(r["updated_at"])>instant(at) for r in refs.values())):
        raise ValueError("Prefinal proof does not establish an empty independently timed outcome population")
    cases,packet=unpack(value)
    if any(instant(c["kickoff"])<=instant(at) for c in cases):raise ValueError("Cannot claim prefinal after kickoff")
    result=score(cases,packet,[("unresolved",None)]*len(cases),[],{},revision=source,clock=at,sources=refs)
    result.update(official_credits_revision=source,authenticated_native_outcome_receipt_sha256=None)
    return persist(output,result)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--prefinal",action="store_true",help="Cold replay of the original pre-kickoff assessment without publisher source bodies")
    ap.add_argument("--pack",type=Path,help="Exact owner-only frozen issued.json.gz")
    ap.add_argument("--capsule",type=Path,required=True,help="Owner-private base64 file, never publish")
    ap.add_argument("--capture",type=Path,help="Existing rs_refresh source receipt")
    ap.add_argument("--assets",type=Path,help="Directory containing that receipt's exact verified assets")
    ap.add_argument("--out",type=Path,help="Aggregate grade ledger directory")
    ap.add_argument("--observed",help="Original intake timestamp of the independent final-source receipt")
    a=ap.parse_args()
    if a.capsule.resolve().is_relative_to(ROOT):raise ValueError("A capsule must stay outside the public repository")
    if a.prefinal:
        if not all((a.capture,a.out)) or a.pack or a.assets or a.observed:
            ap.error("--prefinal requires --capture, --out and --capsule only")
        result=prefinal(a.capsule.read_text(),a.capture,a.out)
        print(json.dumps({k:result[k] for k in ("eligible","known","qualified_final_games","source_revision")}));return
    if a.pack:
        text,h=capsule(a.pack)
        if h!=CAPSULE_SHA:raise ValueError("Projection differs from anchored original")
        immutable_write(a.capsule,(text+"\n").encode());unpack(text)
        print("Verified private grade capsule",h,len(text));return
    if not all((a.capture,a.assets,a.out,a.observed)):ap.error("grading requires --capture, --assets, --out and --observed")
    capture=json.loads(a.capture.read_bytes());refs=capture.get("assets",capture)
    if capture.get("observed_at") and instant(capture["observed_at"])!=instant(a.observed):
        raise ValueError("A retained receipt was relabeled with a different observation clock")
    with TemporaryDirectory() as tmp:
        assets=rs_source.load_assets(2026,Path(tmp),refs,a.assets);revision=rs_source.digest([RESEARCH_VERSION,2026,rs_source.edition(assets,2026)])
        if capture.get("revision",revision)!=revision:raise ValueError("Original outcome receipt differs from actual assets")
        data=rs_source.prepare(assets,2026,a.observed,Path(tmp)/"period")
        from .rs_period_ranks_roles import correct_roles
        data=correct_roles(data,season=2026)
        result=hosted(ROOT,data,assets,source_revision=revision,observed_at=a.observed,capsule_b64=a.capsule.read_text(),output=a.out)
    print(json.dumps({k:result[k] for k in ("eligible","known","qualified_final_games","source_revision")}))


if __name__=="__main__":
    main()
