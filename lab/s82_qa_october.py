"""Owner-local independent audit of the original dated October projections before minimization."""
import argparse
from collections import Counter,defaultdict
from datetime import timedelta
from fractions import Fraction as F
import json
from pathlib import Path

from .s82_qa import grade,historical_laws,LEAGUE,PLAYER
from .s82_qa_sources import instant,records,require,team

CATEGORIES = {"pass_yd","pass_td","pass_cmp","pass_att","pass_int","rec","rec_yd","rush_att","rush_yd","rush_rec_yd",
              "longest_completion","longest_reception","longest_rush"}
ROLES = {"longest_completion":{"QB"},"longest_reception":{"WR","TE","RB"},"longest_rush":{"RB","QB"}}


def verify(terms,census,evaluation):
    latest = defaultdict(dict)
    price_readback=defaultdict(set)
    boards=set()
    for r in records(terms):
        require(r["side"]=="over" and r["period"]=="full-game statistical","Unsupported published side or period")
        cat=r["category"]
        if r["exchange"] or cat not in CATEGORIES or cat in ROLES and r["position"] not in ROLES[cat]:
            continue
        stamp=instant(r["quote_at"]);cut=instant(r["scheduled_kickoff"])-timedelta(minutes=30)
        boards.add((r["book"],r["event"],r["week"]))
        if not cut-timedelta(hours=24)<=stamp<=cut:
            continue
        key=r["book"],r["event"],r["athlete"],cat,r["variant"]
        latest[key].setdefault(stamp,set()).add(F(r["line"]))
        price_readback[(*key,stamp,F(r["line"]))].add(r["price_american"])
    retained={(*key,line) for key,clocks in latest.items() for lines in [clocks[max(clocks)]] if len(lines)==1 for line in lines}
    grouped=defaultdict(list);games=defaultdict(set);final={}
    for r in records(census):
        if r["role"]=="Team":
            continue
        if r["season"]==2026:
            final[r["event"],r["player"]]=r
        elif r["season"]==2025:
            for cat in CATEGORIES:
                val=r["full"].get(cat)
                if val is None or cat in ROLES and r["role"] not in ROLES[cat]:
                    continue
                for k in ((r["role"],cat),(r["role"],cat,r["player"])):
                    grouped[k].append(F(str(val)));games[k].add(r["event"])
    for v in grouped.values():
        v.sort()
    labels={l["case"]:l for l in records(evaluation/"october-labels.ndjson.gz")}
    total=Counter();rows=defaultdict(list)
    for r in records(evaluation/"october-predictions.ndjson.gz"):
        line=F(r["line"]);g=r["event"];ath=r["athlete"];cat=r["category"];pos=r["position"]
        key=(r["book"],g,ath,cat,r["variant"],line)
        require(key in retained and r["sides"]==["over"],"Source/decision offer missing or duplicated")
        retained.remove(key)
        timed=r["observations"]["over"];observed=instant(timed["quote_at"])
        require(observed==max(latest[key[:-1]]),"Ineligible October clock")
        if timed["price_american"] is not None:
            require(price_readback[(*key[:-1],observed,line)] == {timed["price_american"]},"Mismatched October price phase")
        p=pos,cat,ath;k=pos,cat
        supported=len(grouped[k])>=20 and len(games[k])>=4
        past=grouped[p] if len(games[p])>=4 else []
        if supported:
            laws,means=historical_laws(grouped[k],past,line)
            for m,v,mean in zip((LEAGUE,PLAYER),laws,means,strict=True):
                require(tuple(map(F,r["laws"][m]))==v and F(r["points"][m])==mean,"Wrong October donor law or point")
                total["laws_and_points"]+=1
            rows[r["book"],g,r["week"]].append(r)
        else:
            require(not r["laws"],"Unsupported forecast")
        label=labels.pop(r["case"])
        if label["actual"] is None:
            require(label["state"] in ("unknown","dnp"),"Missing final misclassified")
            total["missing"]+=1
        else:
            o=final[g,ath]
            require((o["role"],team(o["team"]),team(o["opponent"]))==(pos,team(r["team"]),team(r["opponent"])),
                    "Official athlete identity conflict")
            val=F(str(o["full"][cat]))
            require(val==F(label["actual"]) and label["state"]==grade(val,line,False),"Incorrect positive-use statistical grade")
            total["known"]+=1
        total["forecasts"]+=1
    require(not retained and not labels,"Incomplete source or grade join")
    seen=set()
    for o in records(evaluation/"october-orders.ndjson.gz"):
        b=(o["book"],o["event"],o["week"]);m=o["method"];policy=o["comparison"]
        require(b in boards and (*b,m,policy) not in seen and o["side"]=="over","Invalid game-level order")
        seen.add((*b,m,policy))
        ranks=[]
        for r in rows[b]:
            lo,_,hi=map(F,r["laws"][m])
            if policy=="complete-policy" and lo>=hi:
                continue
            ranks.append((-hi,r["athlete"],r["category"],F(r["line"]),r["case"]))
        best={}
        for k in ranks:
            if k[1] not in best or k<best[k[1]]:
                best[k[1]]=k
        members=[[k[-1],"over"] for k in sorted(best.values())[:6]]
        require(o["members"]==members and o["candidates"]==len(ranks),"Ranked game board differs")
        total["ranked_lists"]+=1;total["ranked_slots"]+=len(members)
    require(len(seen)==4*len(boards),"Missing book/game list")
    return {"schema":"section82-october-local-reference/1","verified":dict(sorted(total.items())),
            "scope":"Original, recovered owner-local Over-only publisher projections. Independent pooling, earlier-donor laws, points, positive-use grades and per-game ordering. Offline distribution contains statistical sufficient records for score replay. Source-level requalification requires independently permitted access to the publisher edition."}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("terms","census","evaluation","out"):
        p.add_argument(name,type=Path)
    a=p.parse_args();a.out.write_text(json.dumps(verify(a.terms,a.census,a.evaluation),sort_keys=True,indent=2)+"\n")
