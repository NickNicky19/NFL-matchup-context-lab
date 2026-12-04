"""Build private, disjoint historical offer frames and a chronology-safe official statistics panel."""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime
import gzip
from hashlib import sha1, sha256
from io import StringIO
import json
import math
from pathlib import Path
from zoneinfo import ZoneInfo

from .peer_identity import team
from .reproduce_evaluation import alpha_point
from .selection_policy import PICK_LIMITS
from .sources import immutable_write

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = "original_preslate"
ARCHIVE = "later_week_archive"
CATEGORIES = tuple(PICK_LIMITS) + ("anytime_td", "fpts")
UNSUPPORTED = {"anytime_td", "fpts"}
ROLES = {"QB", "RB", "WR", "TE"}
ARCHIVE_REV = "6894e30222fd6523c31a4bcc726deadd91375fb3"
ARCHIVE_HASH = {
    5:"6eaa1900be68bec5b274e7da96d91d6969d7113e5e3c99a50e8efb86ce76e6a7",
    6:"5cdc487f196801b7f087d8e4dc3a9def18f95d0bec2140dfe37db96c76f5bda1",
    7:"a4c409ebaeca593ad2d63093129109fded281a3c9323358f0e9c87f328be8a2f",
    8:"41a46ce4262e5193d534ac155c16d847bf6d7ff017e07be7ea2ee72c2c5623b4",
    9:"e6c2c7a9a7fb215eb7f7c5fbc8213f5bd4e83f1581ee61bae398b0bca6e06a60",
    10:"97499eea3aff621c3a2b635952ae0287714868bb48c99ef2a4bf51b9bc6c15f2",
    11:"bc098be22713866595e0855104c60c20a323525fbeb151a5b92a6badc837e944",
    12:"a56658a6c61cb68898465ce015e02e055adb3f3a42b4802afff0f8ff313c0a78",
}
PINS = {
    "audit4/expanded/derived_schedule.json":"089fa49bd2cc5b8709aba38d78f470c08c52c960880aff93fd73402ff3ba8fd0",
    "ranking-supplement/2025/period/period_player_games.json":"b6c304a4994e75f18014611b8a9432c1b743138e9a6315f2591e71894a607c30",
    "ranking-supplement/2026/period/period_player_games.json":"377e5c8c07bc58ab18dca74f6b9a6abb72f3349b1e59d14284a1a847e2dea518",
    "ranking-supplement/2025/period/period_position_games.json":"137eb56885d530ccaf5317cc6561ea0edc4c193ef0041c1117b9e22098f4d7a4",
    "ranking-supplement/2026/period/period_position_games.json":"42e1a2fe077937b28889dc8db0fd002bedc94c6c59c985b8f1601d706976b255",
    "audit3/result/position_games.json":"6338878ff487640d82aa063e42a04627f6a02cdb0d744858792ae74bc707f697",
    "audit3/revised/roster_weekly_2026.csv.gz":"829906fbb5d4e4ccf0254571258545e2b497f2c445a7f56e12d531acfd5f1ccf",
    "audit3/shared-owner-exports/identity-bridge.ndjson":"5035530d4ce482f2addf5ed5c889f478e000798386bf001ee5c05221797e2df2",
    "audit3/shared-owner-exports/corrected-grade-bindings.ndjson":"94af11c26cf77a761a5c7f7f6b707f2a2df83529d186b04c185b60c686682712",
    "audit5/inactives/assertions.json":"4ff4b6fe4e2cbe5c08173e20520a71d8383138d78fac18b9bc62120e8706bd06",
}
REG = "reports/section77/pilot-protocol.json"
REG_SHA = "b6c441b63965c01329e257bb696107c84fbb6ca1f7d6a05d1533fd79acf2adb8"
REGISTRY = "registry/shared-evidence-v1.json"
REGISTRY_SHA = "f3d246e11fe59bd5d2d5bbefe5263c1df4c52390430c09e750332ed1734c61aa"
W5_REV = "50c3852cf39ea8334893535d3b1568a85bf6990b"
W5_SHA = "c493015a72c804fde8dfd9bd52922588dfebcc439ee944dde034f30d0eb98e08"
W5_BLOB = "a9fbd72f27d71f1041abd6aad2ecf54633332a25"

def canon(obj):
    return (json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()

def digest(data):
    return sha256(data).hexdigest()

def check(body, expected):
    if digest(body) != expected:
        raise ValueError("Bound evidence bytes changed")
    return body

def read(root,name):
    body=check((root/name).read_bytes(),PINS[name])
    if name.endswith(".ndjson"):
        return [json.loads(s) for s in body.splitlines()]
    if name.endswith(".csv.gz"):
        return csv.DictReader(StringIO(gzip.decompress(body).decode("utf-8-sig")))
    return json.loads(body)

def instant(value):
    t=datetime.fromisoformat(value.replace("Z","+00:00"))
    if t.utcoffset() is None: raise ValueError("Naive source timestamp")
    return t

def number(x):
    return type(x) in (int,float) and math.isfinite(x)

def role(x):
    return {"HB":"RB","FB":"RB","HB/FB":"RB"}.get(x,x)

def normalize_history(root):
    schedule=[]
    for k,r in sorted(read(root,"audit4/expanded/derived_schedule.json").items()):
        t=datetime.fromisoformat(r["gameday"]+"T"+r["gametime"]).replace(tzinfo=ZoneInfo("America/New_York"))
        schedule.append(dict(season=int(r["season"]),week=int(r["week"]),game=k,event=str(r["espn"]),
                             home=team(r["home_team"]),away=team(r["away_team"]),kickoff=t.astimezone(ZoneInfo("UTC")).isoformat()))
    games={r["game"]:r for r in schedule}
    high={}; people=[]
    for season in (2025,2026):
        for r in read(root,f"ranking-supplement/{season}/period/period_position_games.json"):
            if r["period"]=="FULL":
                high[r["event"],team(r["team"]),r["position"],r["category"]]=number(r["actual"])
        for r in read(root,f"ranking-supplement/{season}/period/period_player_games.json"):
            if r["position"] not in ROLES: continue
            g=games[r["event"]]
            t,o=team(r["team"]),team(r["opponent"])
            if {g["home"],g["away"]}!={t,o} or r["week"]!=g["week"]:
                raise ValueError("Historical schedule/opponent mismatch")
            st=r["periods"]["FULL"]
            values={k:st.get(k) for k in CATEGORIES}
            values["rush_rec_yd"]=st["rush_yd"]+st["rec_yd"] if number(st["rush_yd"]) and number(st["rec_yd"]) else None
            people.append(dict(season=season,week=g["week"],game=g["game"],event=g["event"],team=t,opponent=o,
                               gsis=r["gsis_id"],role=r["position"],snaps=r["offense_snaps"],appearance=r["appearance"],
                               stats=values,opportunities={k:st.get(k) for k in ("pass_att","rush_att","rec_tgt","rec")}))
    # Earlier independent full-game position-group reconciliation includes combined yards and unassigned players.
    for r in read(root,"audit3/result/position_games.json"):
        high[r["event"],team(r["team"]),r["position"],r["category"]]=number(r["group_total"])
    for r in people:
        pre=(r["game"],r["team"],r["role"])
        r["group_qualified"]={k:high.get(pre+(k,),False) for k in CATEGORIES}
    keys={(r["game"],r["team"],r["gsis"]) for r in people}
    if len(keys)!=len(people): raise ValueError("Duplicate positive-offense player-game")
    return people,schedule

def boards(root):
    weeks=json.loads(check((ROOT/REGISTRY).read_bytes(),REGISTRY_SHA))["literal_provider_origin"]["weeks"]
    evidence=[]
    for w in range(5,13):
        if w==5:
            p=root/"section77/week5/5.json.gz"
            meta=dict(revision=W5_REV,board_git_blob=W5_BLOB,generated_utc="2026-10-06T19:05:35Z",
                      git_commit_utc="2026-10-06T19:05:41Z",study_cutoff_utc="2026-10-08T23:45:00Z")
        else:
            p=root/f"ranking-supplement/extremes/provider-boards/{w}.json.gz";meta=weeks[str(w)]
        raw=gzip.decompress(p.read_bytes());blob=sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
        if blob!=meta["board_git_blob"] or (w==5 and digest(raw)!=W5_SHA):
            raise ValueError("Board Git identity changed")
        board=json.loads(raw)
        if board["generated_at"]!=meta["generated_utc"] or board["week"]!=w:
            raise ValueError("Board issue or slate identity changed")
        if not instant(meta["generated_utc"])<=instant(meta["git_commit_utc"])<=instant(meta["study_cutoff_utc"]):
            raise ValueError("Source board after decision cutoff")
        for g in board["games"]:
            if instant(g["kickoff"])<=instant(meta["study_cutoff_utc"]):raise ValueError("Late pre-slate frame")
            if w!=5 and meta["game_kickoffs"].get(str(g["id"]))!=g["kickoff"]:raise ValueError("Kickoff revision differs")
        evidence.append((ORIGINAL,w,board,dict(revision=meta["revision"],blob=blob,sha256=digest(raw),
                         issued_at=meta["generated_utc"],source_commit_at=meta["git_commit_utc"],cutoff=meta["study_cutoff_utc"],archive_at=None)))
        raw=check((root/f"audit3/website/output/data/archive/2026_w{w:02}.json").read_bytes(),ARCHIVE_HASH[w])
        archived=json.loads(raw)
        if archived["week"]!=w:raise ValueError("Archive week mismatch")
        evidence.append((ARCHIVE,w,archived,dict(revision=ARCHIVE_REV,blob=sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest(),
                         sha256=digest(raw),issued_at=None,source_commit_at=None,cutoff=None,archive_at=archived["saved_at"])))
    return evidence

def offered(prop):
    """One original book/line at a time. Prices apply only to the matching source line."""
    primary=prop.get("line_from"),prop.get("line")
    items={}
    if primary[0] in ("dk","sleeper") and number(primary[1]):
        items[primary]=(None,None)
    sl=prop.get("sleeper") or {}
    if number(sl.get("line")):
        items["sleeper",sl["line"]]=(sl.get("over") if number(sl.get("over")) else None,
                                     sl.get("under") if number(sl.get("under")) else None)
    return [(b,x,b==primary[0] and x==primary[1],*prices) for (b,x),prices in sorted(items.items())]

def original_picks(board):
    result={}
    for side in ("over","under"):
        for rank,p in enumerate(board["picks"][side],1):
            if p.get("direction")!=side: raise ValueError("Original pick side mismatch")
            key=(str(p["game_id"]),str(p["player_id"]),p["key"],p["line_from"],p["line"])
            if key in result: raise ValueError("Duplicated source-ordered original pick")
            result[key]=dict(website_side=side,website_rank=rank,website_score=p.get("score"))
    return result

def authority(root):
    prior=read(root,"audit3/shared-owner-exports/identity-bridge.ndjson")
    bindings=read(root,"audit3/shared-owner-exports/corrected-grade-bindings.ndjson")
    ids=defaultdict(set);weekly=defaultdict(set)
    for r in prior+bindings:
        if r["gsis_id"]: ids[str(r["sleeper_player"])].add(r["gsis_id"])
    for r in read(root,"audit3/revised/roster_weekly_2026.csv.gz"):
        if r["game_type"]=="REG" and r["sleeper_id"] and r["gsis_id"]:
            ids[r["sleeper_id"]].add(r["gsis_id"])
            weekly[int(r["week"]),team(r["team"]),r["sleeper_id"]].add((r["gsis_id"],role(r["position"])))
    return ids,weekly,bindings

def literal_projection(person,prop):
    key=prop["key"]
    source=person.get("proj")
    if not isinstance(source,dict):return None
    native=source.get("_presence",{}).get("original_components",source)
    if key=="rush_rec_yd":
        if not all(number(native.get(k)) for k in ("rush_yd","rec_yd")):return None
        n=native["rush_yd"]+native["rec_yd"]
    else:n=native.get(key)
    val=prop.get("proj")
    return val if number(val) and number(n) and abs(val-n)<=.011 else None

def normalize(root):
    check((ROOT/REG).read_bytes(),REG_SHA)
    people,schedule=normalize_history(root);dates={r["event"]:r for r in schedule if r["season"]==2026}
    ids,roster,bindings=authority(root)
    offers=[]; labels=[]; sources=[]; weekly_counts=[]
    official={(r["game"],r["team"],r["gsis"],r["role"]):r for r in people}
    repaired={(str(r["espn_event"]),str(r["sleeper_player"]),r["category"]):r for r in bindings}
    inactive={(str(r["event"]),str(r["player"])) for r in read(root,"audit5/inactives/assertions.json") if r["edition"]=="dnp"}
    seen=set()
    for edition,week,board,source in boards(root):
        picks=original_picks(board);gc={str(g["id"]):g for g in board["games"]}
        matched_picks=set();n=Counter()
        for p in board["players"]:
            pid=str(p["id"]); event=str(p["game_id"]); g=dates[event];club=team(p["team"]);opp=team(p["opp"]);pos=role(p["pos"])
            if week!=g["week"] or {club,opp}!={g['home'],g['away']} or {club,opp}!={team(gc[event]['home']),team(gc[event]['away'])}:
                raise ValueError("Board player identity does not match the game's franchises")
            # The source's own kickoff remains separate from subsequent schedule revisions.
            kickoff=gc[event]["kickoff"]
            if not number(p.get("snap_share")) and p.get("snap_share") is not None:raise ValueError("Unexpected source snap-share type")
            stable=ids[pid];gsis=next(iter(stable)) if len(stable)==1 else None
            exact=roster.get((week,club,pid),set())
            disposition=("conflicting stable IDs" if len(stable)>1 else "no stable IDs" if not gsis else
                         "weekly role or person conflicts" if exact and exact!={(gsis,pos)} else
                         "weekly roster confirmed" if exact else "stable ID and original source role")
            if disposition=="weekly role or person conflicts":gsis=None
            for prop in p["props"]:
                cat=prop["key"]
                if cat not in CATEGORIES:continue
                raw=prop.get("proj");full=prop.get("adj")
                literal=literal_projection(p,prop)
                for book,line,primary,over,under in offered(prop):
                    key=(edition,source["revision"],week,event,pid,cat,book,line,"player_game")
                    if key in seen:raise ValueError("Duplicate exact original displayed offer identity")
                    seen.add(key);oid=digest(canon(key));pickkey=event,pid,cat,book,line
                    pick=picks.get(pickkey)
                    if pick is not None:matched_picks.add(pickkey)
                    case=dict(offer_id=oid,edition=edition,season=2026,week=week,event=event,game=g["game"],player=pid,gsis=gsis,
                              role=pos,team=club,opponent=opp,identity_status=disposition,category=cat,book=book,period="player_game",
                              line=line,primary=primary,over_price=over,under_price=under,price_type="Source multiplier" if over is not None or under is not None else None,
                              over_source_id=None,under_source_id=None,quote_at=None,provider=raw if number(raw) else None,
                              literal_provider=literal,full=full if number(full) else None,half=alpha_point(cat,raw,prop["mf"],.5) if number(raw) and number(prop.get("mf")) and cat in PICK_LIMITS else None,
                              factor=prop.get("mf"),scaled_gap=(full-line)/PICK_LIMITS[cat][0] if number(full) and cat in PICK_LIMITS else None,
                              website_side=None,website_rank=None,website_score=None,original_model=p.get("reference_model") or board.get("execution_model",{}).get("reference_model"),
                              issued_at=source["issued_at"],cutoff=source["cutoff"],source_commit_at=source["source_commit_at"],archive_at=source["archive_at"],
                              kickoff=kickoff,source_revision=source["revision"],slate_clock_qualified=edition==ORIGINAL,
                              source_late=p.get("late"),source_board_sha256=source["sha256"])
                    if pick:case.update(pick)
                    offers.append(case)
                    ref=repaired.get((event,pid,cat),{})
                    unit=official.get((g["game"],club,gsis,pos))
                    value=unit["stats"].get(cat) if unit and cat not in UNSUPPORTED else None
                    separate=ref.get("revised_grade") if (ref.get("gsis_id"),team(ref.get("team")),ref.get("position"))==(gsis,club,pos) else None
                    state=("unsupported statistical contract" if cat in UNSUPPORTED else "unbound identity" if not gsis else
                           "source conflict" if number(value) and number(separate) and value!=separate else
                           "qualified offensive appearance" if number(value) else
                           "statistical DNP" if ref.get("grade_state")=="dnp" or (event,pid) in inactive else
                           "known statistical outcome; offensive use unconfirmed" if number(separate) else "unresolved")
                    actual=value if state=="qualified offensive appearance" else separate if state.startswith("known statistical") else None
                    labels.append(dict(offer_id=oid,actual=actual,state=state,offensive_appearance=bool(unit),verified_zero=actual==0 if actual is not None else False,
                                       revised_provider_value=separate,official_value=value,verified_venue_action=None,venue_disposition=None,
                                       revision="official-period-v1+earlier-corrected-provider-v1+official-inactives-v1"))
                    n["external_groups"]+=1;n["primary_external"]+=int(primary);n["secondary_external"]+=int(not primary)
                    n["both_sides_priced"]+=int(over is not None and under is not None);n["threshold_only"]+=int(over is None and under is None)
                    n["stable_player_role"]+=int(bool(gsis));n["known_statistical"]+=int(number(actual));n["statistical_DNP"]+=int(state=="statistical DNP")
        weekly_counts.append(dict(edition=edition,week=week,**dict(n),source_ordered_picks=len(picks),source_picks_bound_to_external=len(matched_picks)))
        sources.append(dict(edition=edition,week=week,**source))
    receipt=dict(schema="section77-original-offers-and-statistical-evidence/1",registration_sha256=REG_SHA,
                 sources=sources,earlier_asset_sha256=PINS,history_rows=len(people),schedule_games=len(schedule),weeks=weekly_counts,
                 note="Original public board and later archive populations overlap. Never pool editions or treat a missing quote identifier, quote update, price, or bookmaker settlement as authenticated.")
    return offers,labels,people,schedule,receipt

def load(evidence_root):
    offers,_,people,schedule,receipt=normalize(Path(evidence_root))
    return offers,people,schedule,receipt

def public_receipt(receipt, offers, labels):
    """Rights-safe intake coverage, including the distinction between a board point and a literal provider."""
    observed={r["offer_id"]:r for r in labels}
    tally={}
    for edition in (ORIGINAL,ARCHIVE):
        members=[r for r in offers if r["edition"]==edition]
        grades=[observed[r["offer_id"]] for r in members]
        tally[edition]=dict(
            groups=len(members),primary=sum(r["primary"] for r in members),
            original_source_unadjusted_points=sum(number(r["provider"]) for r in members),
            independently_bound_literal_provider_points=sum(number(r["literal_provider"]) for r in members),
            original_full_points=sum(number(r["full"]) for r in members),
            both_sides_priced=sum(number(r["over_price"]) and number(r["under_price"]) for r in members),
            source_price_timestamps=sum(bool(r["quote_at"]) for r in members),
            known_venue_actions=sum(r["verified_venue_action"] is not None for r in grades),
            verified_venue_settlements=sum(r["venue_disposition"] is not None for r in grades),
            outcome_states=dict(sorted(Counter(r["state"] for r in grades).items())),
            player_role_binding=dict(sorted(Counter(r["identity_status"] for r in members).items())),
            category_external_groups={cat:sum(r["category"]==cat for r in members) for cat in CATEGORIES},
        )
    return receipt|dict(
        edition_coverage=tally,
        identity_and_chronology="Only historical stable-ID crosswalks and weekly roster checks use retrospective identity evidence. Original source-stated role, team, opponent and kickoff stay bound to their forecast. One contradictory weekly-roster binding is withheld. Earlier feature histories never consume target-week statistics or snap results. Independent third-party row-availability clocks for earlier historical statistics are unknown.",
        histories="The two regular-season historical editions contain 10,559 positive offensive player-games and 451 completed games. A late supplement of official inactive declarations contributes explicit DNP labels. Other missing player appearances remain unavailable. Each offer may repeat the same player-game outcome across source, line or book and must retain its own exact group identity.",
        price_and_points="An original Website unadjusted prop point is the archived or pre-slate Website prop.proj. Only explicit matching underlying provider components qualify as literal_provider. The later archive lacks these extra component bodies. A provider-volume or provider-superiority test has a different coverage denominator. DK source threshold presentations do not identify individual bettable side prices. Only matching Sleeper subordinate side multipliers are retained, with no moneyline/no-vig conversion.",
        exclusions="Returns-based anytime TD and exact inherited chart PPR are unavailable under this statistical panel. An unsourced numeric zero, unobserved side, missing offer update, named-selection score for another book or another line, unresolved participation, game DNP and a bookmaker void remain distinct."
    )


def archive_rows(path,rows):
    data=b"".join(map(canon,rows)); buf=gzip.compress(data,mtime=0)
    immutable_write(path,buf)
    return dict(rows=len(rows),sha256=digest(data),gzip_sha256=digest(buf))

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--evidence",required=True,type=Path);ap.add_argument("--out",required=True,type=Path)
    ap.add_argument("--public",type=Path)
    args=ap.parse_args()
    if args.out.resolve().is_relative_to(ROOT):raise ValueError("Restricted offer bodies must remain private")
    offers,labels,people,schedule,receipt=normalize(args.evidence)
    args.out.mkdir(parents=True,exist_ok=True)
    receipt["private_projections"]={n:archive_rows(args.out/(n+".ndjson.gz"),s) for n,s in
                                    (("offers",offers),("labels",labels),("history",people),("schedule",schedule))}
    immutable_write(args.out/"intake.json",canon(receipt))
    if args.public:immutable_write(args.public,canon(public_receipt(receipt,offers,labels)))
    print({n:r["rows"] for n,r in receipt["private_projections"].items()})
