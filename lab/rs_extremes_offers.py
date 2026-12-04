"""Bind an actual W13 offer snapshot to earlier published original sequence laws, owner-private."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from . import rs_extremes as m, rs_extremes_issue as origin

REG = "reports/ranking-supplement/extremes-w13-offers-registration.json"
REG_SHA = "b5a40f62a7d0b53be79764ed8ec1b07d7ac77e41f00520c6db3627d252a86991"
REV = "4c5d6a5114309a709aba924d3a4696b371ad787c"
ISSUE = "reports/ranking-supplement/extremes-w13-offers-issue.json"
LAW_ISSUE = "c36be60b8fc5328665b34d30875fd0da7cbd31de8e53e743e793920ef598afad"
MARKET = "8ba0630269d09e55a0ba8ea40f9d3952be7bf83ac0d9d0fea26fdc18c2a7c8cb"
SCHEDULE = "d8fb6d1f5407575bdbfde009cd559c7279a46fbf4e6ed0b5bb1a52206467c506"
SOURCE_BRIDGES = {
    "peer-identity-cache/playerids.csv":"e511ecb282c1e5a42d27c4d4398c6be45355d8f4ea29371bf329283d668d3dcd",
    "audit3/revised/roster_weekly_2026.csv.gz":"829906fbb5d4e4ccf0254571258545e2b497f2c445a7f56e12d531acfd5f1ccf",
    "audit4/expanded/inputs/provider_cases.json":m.PINS["inputs/provider_cases.json"],
}


def bridges(evidence):
    ids=defaultdict(set)
    for path,digest in SOURCE_BRIDGES.items():
        loc=evidence/path
        if sha256(loc.read_bytes()).hexdigest()!=digest:
            raise ValueError("Prior stable identity source changed")
        if path.endswith(".json"):
            for r in json.loads(loc.read_bytes()):
                if r.get("gsis") and r.get("player_id"):
                    ids[str(r["player_id"])].add(r["gsis"])
        else:
            op=gzip.open if path.endswith(".gz") else open
            with op(loc,"rt",encoding="utf-8-sig") as f:
                for r in csv.DictReader(f):
                    if "week" in r and (int(r["week"])>12 or r["season"]!="2026" or r["game_type"]!="REG"):
                        continue
                    if r["sleeper_id"] not in ("","NA") and r["gsis_id"] not in ("","NA"):
                        ids[r["sleeper_id"]].add(r["gsis_id"])
    return ids


def read_market(folder, receipt_name, body_name, body_sha):
    source=next(r for r in json.loads((folder/receipt_name).read_bytes()) if r["name"]==body_name)
    b=(folder/"bodies"/(body_name+".gz")).read_bytes()
    data=gzip.decompress(b)
    if (source["sha256"]!=body_sha or sha256(data).hexdigest()!=body_sha or
        sha256(b).hexdigest()!=source["compressed_sha256"] or len(data)!=source["bytes"]):
        raise ValueError("Source quote intake digest changed")
    return json.loads(data),source


def original_rows(path, issue):
    data=gzip.decompress(path.read_bytes())
    if sha256(data).hexdigest()!=issue["case_sha256"] or sha256(path.read_bytes()).hexdigest()!=issue["gzip_sha256"]:
        raise ValueError("Original sequence forecast altered")
    return [json.loads(s) for s in data.splitlines()]


def probabilities(law, line):
    atoms=law["yards"]
    masses=[math.fsum(p for v,p in atoms if v>line),math.fsum(p for v,p in atoms if v<line),
            math.fsum(p for v,p in atoms if v==line)]
    action=math.fsum(masses)
    clear=masses[0]+masses[1]
    if not math.isclose(action+law["nonqualification"],1.,abs_tol=1e-10) or any(x<0 for x in masses):
        raise ValueError("Invalid statistical settlement mass")
    return dict(positive_offensive_appearance=[law["nonqualification"],*masses],
                given_catch=[x/action for x in masses] if action else None,
                given_catch_decisive_over=masses[0]/clear if clear else None)


def source_games(calendar, packet):
    ref={g["event"]:g for g in packet["games"]}
    out={}
    for s in calendar:
        if int(s["week"])!=13:
            continue
        gid=s["game_id"]
        matching=[g for name,g in ref.items()
                  if tuple(m.team(t) for t in name.split("_")[2:])==(m.team(s["away"]),m.team(s["home"]))
                  and origin.utc(g["kickoff"]).astimezone(ZoneInfo("America/New_York")).date().isoformat()==s["date"]]
        if len(matching)!=1 or gid in out:
            raise ValueError("Unbound original Sleeper team/date/game ID")
        out[gid]=matching[0]
    if len(out)!=len(ref) or len({v["event"] for v in out.values()})!=len(ref):
        raise ValueError("Schedule is incomplete")
    return out


def prepare(evidence, law_file, market_folder):
    packet=m.pinned(m.ROOT/origin.ISSUE, LAW_ISSUE)
    m.pinned(m.ROOT/REG,REG_SHA)
    laws=original_rows(law_file,packet)
    roster={(r["event"],r["player"],r["team"],r["role"]):r for r in laws if r["target"]==m.LONG}
    ids=bridges(evidence)
    markets,receipt=read_market(market_folder,"expanded-source-intake.json","sleeper-expanded.json",MARKET)
    calendar,schedule_ref=read_market(market_folder,"season-source-intake.json","sleeper-season-schedule.json",SCHEDULE)
    games=source_games(calendar,packet)
    rows=[]
    seen=set()
    for group in markets:
        if (group["sport"],group["season"],group["season_type"],group["wager_type"],group["subject_type"],
            group["line_type"],group["status"],group["game_status"],group["outcome_type"])!=(
                "nfl","2026","regular","longest_reception","player","normal","active","pre_game","over_under"):
            continue
        options=sorted(group["options"],key=lambda o:o["outcome"])
        if [o["outcome"] for o in options]!=["over","under"] or len({o["line_id"] for o in options})!=2:
            raise ValueError("Original longest pair changed")
        for o in options:
            cols=("status","game_status","subject_id","game_id","sport","season","season_type","market_type","subject_type","wager_type","outcome_type","line_type")
            if any(o.get(k)!=group.get(k) for k in cols):
                raise ValueError("Conflicting exact sibling option")
        if len({(o["outcome_value"],o["subject_team"],o["subject_position"]) for o in options})!=1:
            raise ValueError("Exact lines or roles differ across directions")
        o=options[0];line=o["outcome_value"]
        if not isinstance(line,(float,int)) or not math.isfinite(line):
            raise ValueError("Non-numeric offer threshold")
        sid,role,club=group["subject_id"],o["subject_position"],m.team(o["subject_team"])
        game=games[group["game_id"]]
        if club not in set(map(m.team,game["teams"])):
            raise ValueError("Source option team contradicts schedule")
        key=(group["game_id"],sid,group["market_type"],tuple(o["line_id"] for o in options))
        if key in seen:
            raise ValueError("Duplicate immutable source-group identity")
        seen.add(key)
        prior_ids=ids[sid]
        pid=next(iter(prior_ids)) if len(prior_ids)==1 else None
        law=roster.get((game["event"],pid,club,role))
        updated=datetime.fromtimestamp(group["updated_at"]/1000,timezone.utc).isoformat()
        if not origin.utc(updated)<=origin.utc(receipt["observed"])<origin.utc(packet["issued_utc"])<origin.utc(game["kickoff"]):
            raise ValueError("Source/law order invalid")
        state=("matched original" if law else "stable player ID ambiguous" if len(prior_ids)>1 else
               "stable player ID unavailable" if not pid else "absent from original same-role cohort")
        rows.append(dict(season=2026,week=13,sleeper_game=group["game_id"],event=game["event"],espn=game["espn"],
                         player=pid,sleeper=sid,role=role,team=club,opponent=next(m.team(t) for t in game["teams"] if m.team(t)!=club),
                         kickoff=game["kickoff"],threshold=line,stat="longest_reception",period="full_game",state=state,
                         options=[dict(direction=v["outcome"],line_id=v["line_id"],payout_multiplier=v["payout_multiplier"]) for v in options],
                         source_updated_utc=updated,source_collected_utc=receipt["observed"],base_law_issued_utc=packet["issued_utc"],
                         forecasts={k:probabilities(v,line) for k,v in (law["forecasts"] if law else {}).items()}))
    if len(rows)!=110:
        raise ValueError("Original quote population changed")
    return sorted(rows,key=lambda r:(r["event"],r["sleeper"],r["options"][0]["line_id"])),packet,receipt,schedule_ref


def create(args):
    rfile=m.ROOT/ISSUE
    if args.cases.exists() or rfile.exists() or args.cases.resolve().is_relative_to(m.ROOT):
        raise ValueError("Original exists or file destination is public")
    url=f"{origin.URL}/{REV}/{REG}"
    with urlopen(Request(url,headers={"User-Agent":"NFL-Lab-research"}),timeout=30) as resp:
        if sha256(resp.read()).hexdigest()!=REG_SHA:
            raise ValueError("Offer registration not verified")
    witness=datetime.now(timezone.utc).isoformat()
    rows,packet,receipt,sch=prepare(args.evidence,args.laws,args.market)
    now=datetime.now(timezone.utc).isoformat()
    if not origin.utc(witness)<=origin.utc(now)<origin.utc(packet["first_kickoff"]):
        raise ValueError("Late prospective overlay")
    cases=sha256();keys=sha256()
    with args.cases.open("xb") as fp,gzip.GzipFile(fileobj=fp,mode="wb",filename="",mtime=0) as out:
        for r in rows:
            data=m.canonical(r);out.write(data);cases.update(data)
            keys.update(m.canonical([r["sleeper_game"],r["sleeper"],[o["line_id"] for o in r["options"]]]))
    persisted=datetime.now(timezone.utc).isoformat()
    if origin.utc(persisted)>=origin.utc(packet["first_kickoff"]):
        raise ValueError("Issue persisted after the first kickoff")
    final=dict(schema="longest-reception-Sleeper-statistical-overlay/1",registration_commit=REV,registration_sha256=REG_SHA,
               registration_observed_utc=witness,source_sha256=MARKET,source_observed_utc=receipt["observed"],calendar_sha256=SCHEDULE,
               calendar_observed_utc=sch["observed"],underlying_pregame_law_sha256=LAW_ISSUE,
               underlying_law_origin_utc=packet["issued_utc"],issued_utc=now,first_persisted_utc=persisted,
               first_kickoff=packet["first_kickoff"],groups=len(rows),options=2*len(rows),games=len({r["event"] for r in rows}),
               match_status=dict(Counter(r["state"] for r in rows)),
               available={a:sum(a in r["forecasts"] for r in rows) for a in m.ARMS},
               case_sha256=cases.hexdigest(),case_keys_sha256=keys.hexdigest(),gzip_sha256=sha256(args.cases.read_bytes()).hexdigest(),
               statistical_class_order=["no_catch","over","under","push"],given_catch_class_order=["over","under","push"],
               verified_venue_contracts=0,no_vig_price_pairs_qualified=0,source_bridge_sha256=SOURCE_BRIDGES)
    with rfile.open("xb") as f:f.write(m.canonical(final))
    return final


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--evidence",type=Path,required=True);ap.add_argument("--laws",type=Path,required=True)
    ap.add_argument("--market",type=Path,required=True);ap.add_argument("--cases",type=Path,required=True)
    ap.add_argument("--replay",action="store_true")
    args=ap.parse_args()
    if args.replay:
        packet=json.loads((m.ROOT/ISSUE).read_bytes())
        rows,_,_,_=prepare(args.evidence,args.laws,args.market)
        orig=original_rows(args.cases,packet)
        if rows!=orig or sha256(b"".join(map(m.canonical,rows))).hexdigest()!=packet["case_sha256"]:
            raise ValueError("Immutable offer laws changed")
        print(len(rows),packet["case_sha256"])
    else:
        p=create(args);print(p["issued_utc"],p["match_status"],p["case_sha256"])


if __name__=="__main__":
    main()
