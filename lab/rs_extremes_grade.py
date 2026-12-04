"""Append-only owner grading of both frozen W13 sequence issues against authenticated finals."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime,timezone
import fcntl
from hashlib import sha256
import json
import math
from pathlib import Path

from . import outcome_feed, play_grade,play_grade_extended,play_grade_integrity,sources
from . import rs_extremes as m, rs_extremes_issue as issue,rs_extremes_offers as quotes
from . import rs_extremes_offer_projection as projection,rs_extremes_scores as scores

WITNESSES={
    issue.ISSUE:("reports/ranking-supplement/extremes-w13-readback.json",
                "b1ad085cfa48a472698dd2bfd2add64211e5c516",quotes.LAW_ISSUE),
    quotes.ISSUE:("reports/ranking-supplement/extremes-w13-offers-readback.json",
                 "7142a94794a6776165743a3529cb7acfb3ddbda4",projection.OFFER_ISSUE_DIGEST),
}


def digest(x):return sha256(m.canonical(x)).hexdigest()


def reopen_issue(root, rel, path):
    ref,commit,expected=WITNESSES[rel]
    packet=m.pinned(root/rel,expected)
    host=json.loads((root/ref).read_bytes())
    if (host["commit"]!=commit or host["sha256"]!=expected or host["case_sha256"]!=packet["case_sha256"]
        or host["case_keys_sha256"]!=packet["case_keys_sha256"] or
        not issue.utc(packet["first_persisted_utc"])<=issue.utc(host["commit_utc"])<=issue.utc(host["observed_utc"])<issue.utc(packet["first_kickoff"])):
        raise ValueError("Forecast lacks an immutable pregame host binding")
    return packet,quotes.original_rows(path,packet)


def classify(r, target):
    """Reconciled final player-period profile. Nonqualification is a known state."""
    if r is None:
        return dict(appearance=False,state="Unresolved appearance or historical role",actual=None,count=None)
    if r["appearance"]!="Positive offensive participation":
        raise ValueError("Unexpected appearance class in official period ledger")
    if target==m.FIRST:
        count=r["periods"]["FULL"]["rush_att"]
        value=r["first_five_qualified"]
        if count is None or r["first_five_count"]!=min(5,count) or len(r["carry_sequence"])!=min(5,count):
            value=None
        elif count<5:
            if value is not None:raise ValueError("Fabricated complete five-carry statistic")
            value=m.NO_QUAL
    else:
        count=r["periods"]["FULL"]["rec"]
        value=r["longest_reception"]
        if count is None:
            value=None
        elif count==0:
            if value is not None:raise ValueError("Empty receiving outcome produced signed maximum")
            value=m.NO_QUAL
        elif not r.get("longest_reception_plays"):
            value=None
    state=("Known nonqualification" if value==m.NO_QUAL else "Known signed credit" if value is not None
           else "Unreconciled official credit")
    return dict(appearance=True,state=state,actual=value,count=count)


def extract(qualified, players, teams, frozen):
    sides={(r["event"],r["team"]):r["opponent"] for r in teams}
    if len(sides)!=len(teams) or len(sides)!=2*len(qualified) or {g for g,t in sides}!=set(qualified):
        raise ValueError("Ambiguous final team sides")
    pi={(r["event"],r["team"],r["gsis_id"]):r for r in players}
    if len(pi)!=len(players):raise ValueError("Duplicate final player identity")
    result=defaultdict(dict)
    for i,r in enumerate(frozen):
        if r["event"] not in qualified:continue
        g,t=r["event"],r["team"]
        if sides[g,t]!=r["opponent"]:raise ValueError("Final event opponent mismatch")
        row=pi.get((g,t,r["player"]))
        if row and row["position"]!=r["role"]:row=None
        result[g][str(i)]=classify(row,r["target"])
    return result


def available(root,cache,frozen):
    packet,_=play_grade.load_packet(root)
    batches=[outcome_feed.materialize(v,cache,sources.read_url) for v in outcome_feed.history(root/"releases/outcomes/2026/w13")]
    if not any(g.get("state")=="post" and g.get("completed") is True for b in batches for g in b.games.values()):
        return {},None
    observed={}
    def accept(qualified,players,teams,refs):
        observed.update(extract(qualified,players,teams,frozen))
    _,refs=play_grade_extended.collect(root,packet,batches,cache,on_qualified=accept)
    if not observed:return {},None
    source=play_grade_integrity.source_bundle(root,batches,refs)
    play_grade_integrity.validate_source(source,source["packets"],batches,datetime.now(timezone.utc).isoformat())
    return observed,source


def choose(earlier,new):
    keep={};held=[]
    for game,edition in new.items():
        old=earlier.get(game,{})
        if old and set(old)!=set(edition):raise ValueError("Final-case population changed")
        if any(v["actual"] is not None and edition[k]["actual"] is None for k,v in old.items()):
            held.append(game)
        elif old!=edition:
            keep[game]=edition
    return keep,sorted(held)


def chain(folder,bindings):
    entries={}
    for p in folder.glob("*.json"):
        body=p.read_bytes();entry=json.loads(body)
        if sha256(body).hexdigest()!=p.stem or entry["origins"]!=bindings or digest(entry["source"])!=entry["outcome_revision"]:
            raise ValueError("Invalid frozen grade receipt or source binding")
        if entry["previous"] in entries:raise ValueError("Forked independent outcome history")
        entries[entry["previous"]]=(p.stem,entry)
    prev=None;last=None;labels={}
    while prev in entries:
        h,r=entries.pop(prev)
        if last:
            if issue.utc(last["collected_utc"])>issue.utc(r["collected_utc"]):raise ValueError("Outcome collection clock regressed")
            play_grade_integrity.check_asset_clocks(last["source"]["assets"],r["source"]["assets"])
        updates,held=choose(labels,r["updates"])
        if held or set(updates)!=set(r["updates"]):raise ValueError("Illegal stored partial or repeated update")
        labels.update(updates);prev=h;last=r
    if entries:raise ValueError("Missing prior outcome revision")
    return prev,last,labels


def assessment(law, label, threshold):
    action=label["actual"]
    if action is None:return None
    outcome=0 if action==m.NO_QUAL else 1 if action>threshold else 2 if action<threshold else 3
    prob=law["positive_offensive_appearance"]
    row=dict(four_class_brier=sum((p-(i==outcome))**2 for i,p in enumerate(prob)),
             four_class_log_loss=scores.logloss(prob[outcome]))
    if outcome and law["given_catch"]:
        p=law["given_catch"]
        row.update(catch_three_class_brier=sum((v-(i==outcome-1))**2 for i,v in enumerate(p)),
                   catch_three_class_log_loss=scores.logloss(p[outcome-1]))
    if outcome in (1,2) and law["given_catch_decisive_over"] is not None:
        p=law["given_catch_decisive_over"]
        row.update(decisive_binary_brier=scores.binary(p,outcome==1),
                   decisive_log_loss=scores.logloss(p if outcome==1 else 1-p),
                   direction_correct=None if p==.5 else int((p>.5)==(outcome==1)))
    return outcome,row


def offer_summary(rows,frozen,labels,draws=4000):
    idx={(r["event"], r["team"], r["role"], r["player"]):str(i) for i,r in enumerate(frozen) if r["target"]==m.LONG}
    states=Counter();track=defaultdict(list);pair=defaultdict(list)
    groups=defaultdict(list)
    for r in rows:
        k=idx.get((r["event"],r["team"],r["role"],r["player"]))
        val=labels.get(r["event"],{}).get(k)
        if val is None or val["actual"] is None:
            states[r["state"] if not r["forecasts"] else "Unresolved final or appearance"]+=1
            continue
        seen={}
        for arm,law in r["forecasts"].items():
            label,metrics=assessment(law,val,r["threshold"])
            seen[arm]=metrics
            track[arm].append((label,metrics))
        if not seen:continue
        states[["known_no_catch","statistical_over","statistical_under","statistical_push"][label]]+=1
        for k in ("decisive_binary_brier","four_class_brier"):
            if all(k in seen.get(a,{}) for a in ("opponent","opportunity")):
                pair[k].append(seen["opponent"][k]-seen["opportunity"][k]);groups[k].append(r)
    contrasts=[]
    for k,values in pair.items():
        ci,_=scores.interval(groups[k],values,draws)
        contrasts.append(dict(metric=k,matched=len(values),delta=sum(values)/len(values),game_ci95=ci))
    summaries=[]
    for arm in m.ARMS:
        ls=track[arm]; mtr=defaultdict(list)
        for _,v in ls:
            for k,z in v.items():
                if k=="direction_correct" and z is None:continue
                mtr[k].append(z)
        summary={}
        for k,v in mtr.items():
            inf=sum(x is None for x in v)
            summary[k]=dict(n=len(v),avg=None if inf else sum(v)/len(v),infinite=inf)
        summaries.append(dict(model=arm,available=sum(arm in r["forecasts"] for r in rows),scored=len(ls),scores=summary))
    return dict(all_original_groups=len(rows),states=dict(states),arms=summaries,comparisons=contrasts,
                venue_settlement_verified=0)


def run(lawfile,offerfile,cache,folder):
    packet,frozen=reopen_issue(m.ROOT,issue.ISSUE,lawfile)
    quoted,markets=reopen_issue(m.ROOT,quotes.ISSUE,offerfile)
    if folder.resolve().is_relative_to(m.ROOT):raise ValueError("Grade storage must remain outside the public tree")
    folder.mkdir(parents=True,exist_ok=True);cache.mkdir(parents=True,exist_ok=True)
    bindings=dict(player_law=packet["case_sha256"],offer_law=quoted["case_sha256"])
    state=dict(origins=bindings,original_statistical_targets=len(frozen),original_offer_groups=len(markets),
               final_games=0,statistical_keys_known=0,venue_settlements_verified=0)
    with (folder/".lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        previous,prior,labels=chain(folder,bindings)
        if datetime.now(timezone.utc)<issue.utc(packet["first_kickoff"]):
            if previous:raise ValueError("Premature original grade")
            return state|dict(state="Awaiting first kickoff",offer=offer_summary(markets,frozen,{}))
        observed,src=available(m.ROOT,cache,frozen)
        update,held=choose(labels,observed)
        if update:
            if prior:
                play_grade_integrity.check_asset_clocks(prior["source"]["assets"],src["assets"])
                if prior["outcome_revision"]==digest(src):raise ValueError("Same outcome source changed calculations")
            payload=dict(schema="owner-private-sequence-grade/1",origins=bindings,previous=previous,
                         source=src,outcome_revision=digest(src),collected_utc=datetime.now(timezone.utc).isoformat(),
                         updates=update,held_partial=held)
            data=m.canonical(payload);previous=sha256(data).hexdigest()
            with (folder/(previous+".json")).open("xb") as fp:fp.write(data)
            labels.update(update)
        scored=[]
        for i,r in enumerate(frozen):
            x=labels.get(r["event"],{}).get(str(i),{})
            scored.append(r|dict(offensive_appearance=x.get("appearance",False),outcome_known=x.get("actual") is not None,
                                 actual=x.get("actual"),actual_count=x.get("count")))
        return state|dict(state="Retained official final grade" if labels else "Awaiting qualified final credits",
                          final_games=len(labels),statistical_keys_known=sum(r["outcome_known"] for r in scored),
                          held_partial=held,latest_grade=previous,dimensions=scores.evaluate(scored),
                          offer=offer_summary(markets,frozen,labels))


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    for arg in ("laws","offers","cache","out"):ap.add_argument("--"+arg,required=True,type=Path)
    args=ap.parse_args()
    print(json.dumps(run(args.laws,args.offers,args.cache,args.out),sort_keys=True,allow_nan=False))
