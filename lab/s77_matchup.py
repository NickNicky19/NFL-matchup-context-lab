"""Prior-only exact-line matchup diagnostics under the frozen Section 77 pilot protocol."""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import gzip
import json
import math
from pathlib import Path
from statistics import fmean, median

from . import s77_intake as intake

SEASON=("season",None)
SIDE=("over","under")
PEERS=("realized","expected")


def restrict(rows,week,window,kind):
    unit,k=window
    if unit=="season" and k is None:return tuple(r for r in rows if r["week"]<week)
    if type(k) is not int or k<1 or unit not in ("calendar",kind):
        raise ValueError("Unsupported chronological window")
    earlier=tuple(r for r in rows if (week-k<=r["week"]<week if unit=="calendar" else r["week"]<week))
    return earlier[-k:] if unit==kind else earlier


def counts(actual,line):
    return tuple(sum(test(v,line) for v in actual) for test in
                 (lambda x,l:x>l,lambda x,l:x<l,lambda x,l:x==l))


def three_snap(rows):
    if len(rows)<3 or any(not intake.number(r["snaps"]) or r["snaps"]<0 for r in rows[-3:]):return None
    return median(r["snaps"] for r in rows[-3:])


class History:
    """Owns one immutable view. Defense-game windows cut the specified schedule before screening peers."""
    def __init__(self,people,schedule):
        self.players=defaultdict(list);self.matchups=defaultdict(list);self.defenses=defaultdict(list)
        self.expected={};self.clubs=defaultdict(set)
        seen=set()
        for g in sorted(schedule,key=lambda r:(r["season"],r["week"],r["kickoff"],r["game"])):
            if g["game"] in seen or g["home"]==g["away"]:raise ValueError("Duplicate or impossible game")
            seen.add(g["game"])
            for club in (g["home"],g["away"]):
                self.defenses[g["season"],club].append(g);self.clubs[g["season"]].add(club)
        seen=set()
        for r in sorted(people,key=lambda a:(a["season"],a["week"],a["game"],a["gsis"])):
            unit=r["game"],r["gsis"],r["team"]
            if unit in seen or r["team"]==r["opponent"]: raise ValueError("Duplicate or conflicting historical appearance")
            seen.add(unit)
            if r["appearance"]!="Positive offensive participation":continue
            pair=(r["season"],r["gsis"],r["team"],r["role"])
            history=self.players[pair]
            if history and history[-1]["week"]==r["week"]:raise ValueError("Ambiguous earlier-only appearance order")
            self.expected[unit]=three_snap(history)
            self.players[pair].append(r)
            self.matchups[r["game"],r["opponent"],r["role"]].append(r)

    def individual(self,o,window=SEASON):
        return restrict(self.players[o["season"],o["gsis"],o["team"],o["role"]],o["week"],window,"appearances")

    @lru_cache(maxsize=50000)
    def profiles(self,season,week,role,cat,line,estimate,window,peer_basis):
        if peer_basis not in PEERS:raise ValueError("Unknown comparable-player method")
        result={}
        for club in sorted(self.clubs[season]):
            blocks=[];missing=0;no_match=0;unknown_workload=0;unevaluated=0;empty_category=0
            previous=restrict(self.defenses[season,club],week,window,"games")
            for g in previous:
                candidates=self.matchups[g["game"],club,role]
                if candidates and not any(c["group_qualified"].get(cat,False) for c in candidates):
                    missing+=1;continue
                matched=[]
                for p in candidates:
                    work=p["snaps"] if peer_basis=="realized" else self.expected[p["game"],p["gsis"],p["team"]]
                    if not intake.number(work):
                        unknown_workload+=1;continue
                    if not estimate/2<=work<=2*estimate:continue
                    if not p["group_qualified"].get(cat,False):
                        unevaluated+=1;continue
                    y=p["stats"].get(cat)
                    if not intake.number(y):empty_category+=1;continue
                    matched.append((p["gsis"],y,work))
                if not matched:no_match+=1;continue
                n=len(matched)
                a,b,e=counts([y for _,y,_ in matched],line)
                blocks.append((g["game"],n,a,b,e,tuple((p,w) for p,_,w in matched)))
            total=len(blocks)
            rates={s:(fmean(a[i]/a[1] for a in blocks) if blocks else None) for i,s in ((2,"over"),(3,"under"),(4,"push"))}
            result[club]=dict(rates=rates,games=total,peer_appearances=sum(a[1] for a in blocks),
                              calendar_games=len(previous),unqualified_games=missing,zero_supported_peer_games=no_match,
                              missing_peer_workload=unknown_workload,unknown_peer_y=empty_category,unqualified_peer=unevaluated,
                              peer_games=blocks)
        return result


def diagnostic(offer,engine,*,minimum=4,player_window=SEASON,defense_window=SEASON,peer_basis="realized",detail=False):
    if not isinstance(player_window,tuple) or not isinstance(defense_window,tuple):
        raise ValueError("Use named immutable windows")
    o=offer;cat=o["category"];line=o["line"]
    out=dict(offer_id=o["offer_id"],week=o["week"],role=o["role"],category=cat,run_minimum=minimum,
             side=None,qualified=False,reasons=[],player_window=player_window,defense_window=defense_window,
             peer_basis=peer_basis,player_appearances=0,player_n=0,last3_hits=None,defense_games=0,
             rankable_defenses=0,defense_rank=None,player_rate=None,defense_rate=None,rank_score=None,rank_mean=None)
    if not o.get("gsis") or o["role"] not in intake.ROLES:
        out["reasons"].append("unbound_player_role");return out
    if cat in intake.UNSUPPORTED or cat not in intake.CATEGORIES:
        out["reasons"].append("unsupported_statistical_contract");return out
    if not intake.number(line):out["reasons"].append("no_exact_line");return out
    raw,full=o.get("provider"),o.get("full")
    side=("over" if intake.number(raw) and intake.number(full) and min(raw,full)>line else
          "under" if intake.number(raw) and intake.number(full) and max(raw,full)<line else None)
    out["side"]=side
    if not side:out["reasons"].append("raw_full_disagreement_or_point_unavailable")
    if not o.get("primary",True):out["reasons"].append("not_original_primary_threshold")
    if not math.isclose(line-math.floor(line),.5,abs_tol=1e-10):out["reasons"].append("not_half_point")
    hist=engine.individual(o,player_window)
    # The latest three always come from the original pre-slate, cutting even when a category is missing.
    out["player_appearances"]=len(hist);known=[p for p in hist if intake.number(p["stats"].get(cat))]
    values=[p["stats"][cat] for p in known]
    a,b,e=counts(values,line);n=len(values)
    out.update(player_n=n,player_unknown=len(hist)-n,player_over=a,player_under=b,player_equal=e,
               estimate_snaps=(estimate:=three_snap(hist)))
    if n<minimum:out["reasons"].append("insufficient_player_history")
    if estimate is None or estimate<15:out["reasons"].append("below_snap_support")
    if detail:out["player_games"]=[dict(game=p["game"],week=p["week"],snaps=p["snaps"],actual=p["stats"].get(cat)) for p in hist]
    if estimate is None or not side:return out
    idx=0 if side=="over" else 1
    hits=(a,b)[idx];out["player_rate"]=hits/n if n else None
    if not n or hits/n<.6:out["reasons"].append("player_side_rate_below_threshold")
    recent=[p["stats"].get(cat) for p in hist[-3:]]
    out["last3_hits"]=counts([v for v in recent if intake.number(v)],line)[idx]
    if len(recent)<3 or out["last3_hits"]<2:out["reasons"].append("fewer_than_two_last_three_hits")
    ranks=engine.profiles(o["season"],o["week"],o["role"],cat,line,estimate,defense_window,peer_basis)
    available=[d for d in ranks.values() if d["games"]>=3]
    out["rankable_defenses"]=len(available)
    local=ranks.get(o["opponent"])
    if not local:out["reasons"].append("defense_missing");return out
    out.update(defense_games=local["games"],peer_appearances=local["peer_appearances"],defense_rate=local["rates"][side],
               defense_over_rate=local["rates"]["over"],defense_under_rate=local["rates"]["under"],
               defense_push_rate=local["rates"]["push"],defense_scheduled_games=local["calendar_games"],
               unqualified_position_games=local["unqualified_games"],games_without_supported_peers=local["zero_supported_peer_games"],
               missing_peer_workload=local["missing_peer_workload"],missing_peer_category=local["unknown_peer_y"])
    if detail:out["defense_game_evidence"]=local["peer_games"]
    if local["games"]<3:out["reasons"].append("insufficient_distinct_defense_games")
    if len(available)<16:out["reasons"].append("insufficient_rankable_defenses")
    r=local["rates"][side]
    if r is None or r<.6:out["reasons"].append("defense_side_rate_below_threshold")
    if r is not None and local["games"]>=3:
        rank=1+sum(d["rates"][side]>r+1e-12 for d in available);out["defense_rank"]=rank
        if 2*rank>len(available):out["reasons"].append("outside_side_favorable_half")
        smoothed=[(hits+2)/(n+4),(r*local["games"]+2)/(local["games"]+4)]
        out["rank_score"]=min(smoothed);out["rank_mean"]=fmean(smoothed)
    out["qualified"]=not out["reasons"]
    return out


def sort_key(row,offer):
    return (-row["rank_score"],-row["rank_mean"],-row["player_n"],-row["defense_games"],
            offer["event"],offer["player"],offer["category"],offer["book"],offer["line"],offer["edition"])


def run_offline(root,out):
    """Freeze the outcome-free source cohort before joining a distinct official grade stream."""
    source=root/"intake"
    def get(name):
        with gzip.open(source/(name+".ndjson.gz"),"rt") as f:return [json.loads(line) for line in f]
    offers=get("offers");engine=History(get("history"),get("schedule"))
    results=[]
    for edition in (intake.ORIGINAL,intake.ARCHIVE):
        for start,minimum in ((5,4),(6,5)):
            for o in offers:
                if o["edition"]!=edition or not o["primary"] or o["week"]<start:continue
                for basis in PEERS:
                    d=diagnostic(o,engine,minimum=minimum,peer_basis=basis,detail=True)
                    results.append(d|dict(edition=edition,first_week=start))
    out.mkdir(parents=True,exist_ok=True)
    meta=intake.archive_rows(out/"pilot-diagnostics.ndjson.gz",results)
    source_by={o["offer_id"]:o for o in offers}
    policy=[]
    for d in results:
        if d["qualified"]:
            o=source_by[d["offer_id"]]
            policy.append(dict(offer_id=o["offer_id"],edition=o["edition"],player=o["player"],gsis=o["gsis"],
                               week=o["week"],game=o["game"],role=o["role"],category=o["category"],
                               side=d["side"],peer_basis=d["peer_basis"],first_week=d["first_week"],
                               rank_score=d["rank_score"],rank_mean=d["rank_mean"],player_n=d["player_n"],
                               defense_games=d["defense_games"],sort_key=sort_key(d,o)))
    rank_digest=intake.archive_rows(out/"pilot-eligible.ndjson.gz",policy)
    # Grade only after both private feature and membership projections have been written.
    labs={r["offer_id"]:r for r in get("labels")}
    panels=[]
    for edition in (intake.ORIGINAL,intake.ARCHIVE):
        for start in (5,6):
            for basis in PEERS:
                pool=[p for p in policy if (p["edition"],p["first_week"],p["peer_basis"])==(edition,start,basis)]
                for s,k in (("all",None),("over",12),("under",12),("over",6),("under",6),("mixed",6)):
                    states=Counter();slots=0;tickets=0;witness=[]
                    for w in range(start,13):
                        selected=[];used=set()
                        for p in sorted((p for p in pool if p["week"]==w and (s in ("all","mixed") or p["side"]==s)),key=lambda p:p["sort_key"]):
                            if k and p["gsis"] in used:continue
                            used.add(p["gsis"]);selected.append(p)
                            if k and len(selected)==k:break
                        wins=0
                        for p in selected:
                            label=labs[p["offer_id"]];actual=label["actual"];line=source_by[p["offer_id"]]["line"]
                            if actual is None:q="dnp" if label["state"]=="statistical DNP" else "unresolved"
                            elif actual==line:q="push"
                            elif (actual>line)==(p["side"]=="over"):q="win";wins+=1
                            else:q="loss"
                            states[q]+=1
                        slots+=k-len(selected) if k else 0
                        tickets+=int(k==6 and wins==6)
                        witness.append([p["offer_id"] for p in selected])
                    panels.append(dict(edition=edition,first_week=start,peer_basis=basis,side=s,capacity=k,selected=sum(states.values()),
                                       outcome_counts=dict(states),empty_slots=slots,all_hit_sixes=tickets if k==6 else None,
                                       ordered_membership_sha256=intake.digest(intake.canon(witness))))
    report=dict(schema="s77-earlier-only-diagnostic/1",input_cases=len(offers),private_diagnostics=meta,private_qualifiers=rank_digest,
                register_sha256=intake.REG_SHA,panels=panels,scope="Independently reconstructed diagnostic. Original auditor's private memberships and implementation required for exact replication.")
    intake.immutable_write(out/"pilot-scores.json",intake.canon(report))
    return report


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("--evidence",required=True,type=Path);ap.add_argument("--out",required=True,type=Path)
    args=ap.parse_args()
    if args.out.resolve().is_relative_to(intake.ROOT):raise ValueError("Store source-bound cases privately")
    print(run_offline(args.evidence,args.out)["private_qualifiers"])
