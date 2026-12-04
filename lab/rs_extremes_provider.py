"""Independently reopen original pre-slate raw provider points; retain minimum stable statistical bindings."""
import argparse
from collections import Counter,defaultdict
import gzip
from hashlib import sha1,sha256
import json
import math
from pathlib import Path

from . import rs_extremes as m
from .rs_extremes_issue import utc

SUPPLEMENT="reports/ranking-supplement/extremes-provider-bindings.json"
SUPPLEMENT_SHA="4a1d7e0e589a842b57741a66b4e1ee608cf151dc50b36e2dc4435872a9b75b88"
SUPPLEMENT_REV="e432a315aeb03dc271fe197efb999e040b3be76d"
REGISTRY="registry/shared-evidence-v1.json"
REGISTRY_SHA="f3d246e11fe59bd5d2d5bbefe5263c1df4c52390430c09e750332ed1734c61aa"
BINDINGS_SHA="94af11c26cf77a761a5c7f7f6b707f2a2df83529d186b04c185b60c686682712"
PROJECTION_SHA="e0f7721faa25c152c7af623612d5b61e60ad8a8f1d996bf4c143bf4c1bfaeaf8"


def stable(rows):
    groups=defaultdict(set)
    for r in rows:
        if r["gsis_id"]:
            groups[str(r["sleeper_player"])].add(r["gsis_id"])
    return groups


def build(panel, source, owner):
    m.pinned(m.ROOT/SUPPLEMENT,SUPPLEMENT_SHA)
    weeks=m.pinned(m.ROOT/REGISTRY,REGISTRY_SHA)["literal_provider_origin"]["weeks"]
    if sha256(owner.read_bytes()).hexdigest()!=BINDINGS_SHA:raise ValueError("Preexisting identity table changed")
    rows=[json.loads(r) for r in owner.read_bytes().splitlines()]
    ids=stable(rows)
    binding={}
    for r in rows:
        key=(r["week"],str(r["espn_event"]),str(r["sleeper_player"]),r["category"])
        if key in binding:raise ValueError("Duplicate provider bridge")
        binding[key]=r
    candidates={(r["week"],str(r["event"]),str(r["player_id"]),r["category"]):r for r in panel}
    if len(candidates)!=len(panel) or binding.keys()!=candidates.keys():
        raise ValueError("Original 8,664-case membership mismatch")
    categories=("rec","rush_att")
    result=[];dispositions=Counter();evidence=[]
    for wk,manifest in sorted(weeks.items(),key=lambda p:int(p[0])):
        body=gzip.decompress((source/f"{wk}.json.gz").read_bytes())
        git_blob=sha1(b"blob "+str(len(body)).encode()+b"\0"+body).hexdigest()
        if git_blob!=manifest["board_git_blob"]:raise ValueError("Historical source board Git object mismatch")
        x=json.loads(body)
        if x["generated_at"]!=manifest["generated_utc"] or int(x["week"])!=int(wk):raise ValueError("Original board issuance changed")
        if not utc(manifest["generated_utc"])<=utc(manifest["git_commit_utc"])<=utc(manifest["study_cutoff_utc"]):
            raise ValueError("Historical point became available after the source cutoff")
        source_games={str(r["id"]):r for r in x["games"]}; source_player={}
        for person in x["players"]:
            k=(str(person["game_id"]),str(person["id"]))
            if k in source_player:raise ValueError("Duplicate original player in event")
            source_player[k]=person
        for key,r in candidates.items():
            week,event,sleeper,cat=key
            if week!=int(wk) or cat not in categories:continue
            bound=binding[key]
            game=source_games.get(event);pid=bound["gsis_id"]
            if not game or (event,sleeper) not in source_player:
                dispositions["missing_native_event_or_player"]+=1;continue
            person=source_player[event,sleeper];club,op=m.team(person["team"]),m.team(person["opp"])
            if (manifest["game_kickoffs"].get(event)!=game["kickoff"] or
                not utc(manifest["study_cutoff_utc"])<utc(game["kickoff"]) or
                {club,op}!={m.team(game["away"]),m.team(game["home"])}) :raise ValueError("Original board side/kickoff changed")
            if (bound["forecast_revision"],bound["board_git_blob"],bound["origin_generated_utc"],bound["study_cutoff_utc"],bound["kickoff_utc"])!=(
                  manifest["revision"],git_blob,x["generated_at"],manifest["study_cutoff_utc"],game["kickoff"]):
                raise ValueError("Literal provider clock/source binding changed")
            if not pid or ids[sleeper]!={pid}:
                dispositions["missing_or_ambiguous_stable_id"]+=1;continue
            if (m.team(bound["team"]),m.team(bound["opponent"]),bound["position"])!=(club,op,person["pos"]):
                dispositions["historical_team_or_role_disagreement"]+=1;continue
            literal=person.get("proj") or {}
            val=literal.get(cat)
            # Besides the provider's actual projection component, require the original emitted
            # board point to equal the retained reviewed no-adjustment provider value.
            req=[p for p in person.get("props",[]) if p["key"]==cat]
            presence=literal.get("_presence")
            qualified=(isinstance(val,(int,float)) and not isinstance(val,bool) and math.isfinite(val)
                       and val>=0 and len(req)==1 and req[0].get("proj")==r["none"] and val==r["none"])
            if presence and (cat not in presence["present_fields"] or cat in presence["invalid_fields"]):
                qualified=False
            if not qualified:
                dispositions["no_matching_literal_raw_and_issued_point"]+=1;continue
            target=m.FIRST if cat=="rush_att" else m.LONG
            # Gates and integer stratum only: exact projections, odds, lines and all target outcomes
            # are excluded from this export. Replaying the point magnitude uses the predecessor panel.
            result.append(dict(week=week,event=event,player_id=sleeper,gsis=pid,team=club,opponent=op,
                               position=person["pos"],category=cat,opportunity_stratum=m.bucket(target,val)))
            dispositions["qualified_original"]+=1
        evidence.append(dict(week=int(wk),source_revision=manifest["revision"],git_blob=git_blob,sha256=sha256(body).hexdigest(),
                             bytes=len(body),generated_utc=x["generated_at"],source_commit_utc=manifest["git_commit_utc"],
                             decision_cutoff_utc=manifest["study_cutoff_utc"]))
    return dict(schema="verified-original-provider-opportunity-binding/1",historical_registration=SUPPLEMENT_REV,
                source_panel_sha256=m.PINS["inputs/provider_cases.json"],owner_identity_sha256=BINDINGS_SHA,
                board_evidence=evidence,eligibility=dict(sorted(dispositions.items())),
                rows=sorted(result,key=lambda r:(r["week"],r["event"],r["player_id"],r["category"])))


def points_from_projection(panel,projection):
    claims={(r["week"],str(r["event"]),str(r["player_id"]),r["category"]):r["none"] for r in panel}
    points={}
    for r in projection["rows"]:
        target=m.FIRST if r["category"]=="rush_att" else m.LONG
        value=claims[r["week"],r["event"],r["player_id"],r["category"]]
        if m.bucket(target,value)!=r["opportunity_stratum"]:raise ValueError("Original opportunity bin changed")
        key=(r["event"],r["gsis"],r["team"],r["opponent"],r["position"],r["week"],target)
        if key in points:raise ValueError("Stable person lookup collided")
        points[key]=value
    return points


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ("private","boards","identity","out"):ap.add_argument("--"+name,type=Path,required=True)
    args=ap.parse_args()
    if args.out.resolve().is_relative_to(m.ROOT):raise ValueError("Private historical bridge in public tree")
    panel=m.pinned(args.private/"inputs/provider_cases.json",m.PINS["inputs/provider_cases.json"])
    proj=build(panel,args.boards,args.identity);data=m.canonical(proj)
    if args.out.exists() and args.out.read_bytes()!=data:raise ValueError("Previously retained original binding changed")
    args.out.write_bytes(data)
    print(sha256(data).hexdigest(),proj["eligibility"],len(points_from_projection(panel,proj)))
