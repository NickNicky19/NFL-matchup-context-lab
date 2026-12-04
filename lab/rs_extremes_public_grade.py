"""Grade the public reduction of the original W13 native statistical projections on qualified final snapshots."""
from collections import Counter,defaultdict
from datetime import datetime,timezone
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path

from . import rs_extremes as m,rs_extremes_grade as owner,rs_extremes_issue as issue,rs_extremes_offers as offers

FROZEN="reports/ranking-supplement/extremes-w13-public.ndjson.gz"
OUT=Path("releases/ranking-supplement/sequence-w13-grades")
PUBLIC_SHA="0db4618c973f07cd9d43ba429e8068d8584087d85db40eacbe74567d19c47a27"
KEY=("season","week","event","team","opponent","role","player","target")
NATIVE=tuple(a for a in m.ARMS if a!="provider_opportunity")


def publish(owner_laws, destination):
    packet,rows=owner.reopen_issue(m.ROOT,issue.ISSUE,owner_laws)
    reduced=[]
    for r in rows:
        forecasts={a:{k:f[k] for k in ("qualification","nonqualification","joint_thresholds","conditional_point")}
                   for a,f in r["forecasts"].items() if a in NATIVE}
        reduced.append({k:r[k] for k in KEY}|dict(forecasts=forecasts))
    if sha256(b"".join(m.canonical([r[k] for k in KEY]) for r in reduced)).hexdigest()!=packet["case_keys_sha256"]:
        raise ValueError("Original statistical case membership changed")
    with destination.open("xb") as fp,gzip.GzipFile(fileobj=fp,mode="wb",filename="",mtime=0) as out:
        for r in reduced:out.write(m.canonical(r))
    return sha256(destination.read_bytes()).hexdigest()


def reopen(root):
    packet=m.pinned(root/issue.ISSUE,offers.LAW_ISSUE)
    body=(root/FROZEN).read_bytes()
    if sha256(body).hexdigest()!=PUBLIC_SHA:
        raise ValueError("Frozen public projection changed")
    rows=[json.loads(l) for l in gzip.decompress(body).splitlines()]
    keys=[tuple(r[k] for k in KEY) for r in rows]
    if len(keys)!=len(set(keys)) or len(keys)!=packet["cases"] or sha256(b"".join(map(m.canonical,keys))).hexdigest()!=packet["case_keys_sha256"]:
        raise ValueError("Original cohort mismatch")
    return packet,rows


def grade(root,data,*,source_revision,observed_at):
    if not source_revision:
        raise ValueError("Missing independent final-source revision")
    packet,rows=reopen(root)
    games={r["event"]:r for r in packet["games"]}
    finals=set(data["events"]) & games.keys()
    if any(issue.utc(games[g]["kickoff"])>=issue.utc(observed_at) for g in finals):
        raise ValueError("A claimed completed game has not yet begun")
    players=[r for r in data["period_player_games"] if r["event"] in finals]
    teams=[r for r in data["period_team_games"] if r["event"] in finals]
    labels=owner.extract(finals,players,teams,rows)
    cases=[];states=Counter();series=defaultdict(lambda:defaultdict(list))
    for i,r in enumerate(rows):
        observed=labels.get(r["event"],{}).get(str(i),{})
        actual=observed.get("actual")
        state=observed.get("state","Awaiting qualified final")
        states[state]+=1
        cases.append(dict(index=i,state=state,signed_yards=actual if isinstance(actual,int) else None,
                          qualification=None if actual is None else actual!=m.NO_QUAL,
                          offensive_appearance=observed.get("appearance")))
        if actual is None:continue
        hit=actual!=m.NO_QUAL
        for a,f in r["forecasts"].items():
            group=series[r["target"],r["role"],a]
            group["qualification_brier"].append((f["qualification"]-hit)**2)
            for t,p in zip(m.THRESHOLDS,f["joint_thresholds"]):
                group[f"joint_ge_{t}_brier"].append((p-int(hit and actual>=t))**2)
            if hit and f["conditional_point"] is not None:
                error=f["conditional_point"]-actual
                group["conditional_mae"].append(abs(error));group["conditional_bias"].append(error)
                group["conditional_squared_error"].append(error*error)
    panels=[]
    for (target,role,arm),metrics in sorted(series.items()):
        summary={}
        for k,v in metrics.items():
            avg=math.fsum(v)/len(v)
            out="conditional_rmse" if k=="conditional_squared_error" else k
            summary[out]=dict(n=len(v),value=math.sqrt(avg) if k=="conditional_squared_error" else avg)
        panels.append(dict(target=target,role=role,model=arm,scores=summary))
    return dict(schema="sequence-target-public-statistical-grades/1",original_forecast_sha256=offers.LAW_ISSUE,
                original_case_sha256=packet["case_sha256"],public_projection_sha256=PUBLIC_SHA,source_revision=source_revision,
                observed_at=observed_at,qualified_final_games=sorted(finals),eligible=len(rows),
                known=sum(c["qualification"] is not None for c in cases),outcome_states=dict(states),
                case_grades=cases,score_panels=panels,venue_settlements_verified=0,
                scope="Five native statistical arms. Original complete signed laws/CRPS, separate provider arm and actual exact-quote grades remain in the owner audit workflow.")


def persist(root,data,*,source_revision,observed_at):
    """Called only in the canonical single-writer transaction after rs_source final validation."""
    result=grade(root,data,source_revision=source_revision,observed_at=observed_at)
    loc=root/OUT
    loc.mkdir(parents=True,exist_ok=True)
    pointer=loc/"current.json"
    previous=None
    if pointer.exists():
        link=json.loads(pointer.read_bytes());previous=link["sha256"]
        path=loc/(previous+".json")
        if sha256(path.read_bytes()).hexdigest()!=previous:raise ValueError("Previous public grade changed")
        old=json.loads(path.read_bytes())
        if old["original_forecast_sha256"]!=offers.LAW_ISSUE or old["public_projection_sha256"]!=PUBLIC_SHA:
            raise ValueError("Public grade applied to a different origin")
        if set(old["qualified_final_games"])-set(result["qualified_final_games"]):
            raise ValueError("Incomplete revision lost qualified final games")
        for a,b in zip(old["case_grades"],result["case_grades"],strict=True):
            if a["index"]!=b["index"] or a["qualification"] is not None and b["qualification"] is None:
                raise ValueError("Incomplete revision lost a formerly known statistical target")
        if old["source_revision"]==source_revision:
            if old["case_grades"]!=result["case_grades"]:raise ValueError("Same revision changed official grades")
            return old
        if issue.utc(observed_at)<issue.utc(old["observed_at"]):
            raise ValueError("Independent outcome clock regressed")
    result["previous_grade_sha256"]=previous
    raw=m.canonical(result);identity=sha256(raw).hexdigest()
    file=loc/(identity+".json")
    if file.exists():
        if file.read_bytes()!=raw:raise ValueError("Grade content changed")
    else:
        with file.open("xb") as f:f.write(raw)
    tmp=loc/"current.json.pending"
    tmp.write_bytes(m.canonical(dict(sha256=identity,source_revision=source_revision,known=result["known"])))
    tmp.replace(pointer)
    return result
