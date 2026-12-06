"""Owner-local fixed-origin Sleeper shadow. Quote intake and issuance have distinct clocks."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import timedelta
from email.utils import parsedate_to_datetime
from fractions import Fraction as F
import gzip
import hashlib
import json
from pathlib import Path
from statistics import median
import time

from . import s77_forward as base, s77_observe as observation, s78_forward_weekly as weekly
from . import s79_forward as prior, s79_residual as residual, selection_policy as website
from .evaluate import instant
from .peer_identity import team
from .s77_intake import literal_projection
from .sources import immutable_write, immutable_revision
from .selection_policy import digest, encoded

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports/section83"
REG = "21b6c9909c45f1d40dc937fe8ffb22147817f1377d9d6d3954c8f64bfa4f7763"
SIDES = ("over", "under")
MODELS = ("classic", "raw", "contracted")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load(p):
    return json.loads(gzip.decompress(p.read_bytes()) if p.suffix == ".gz" else p.read_bytes())


def save(p, obj):
    content = encoded(obj)
    immutable_write(p, gzip.compress(content, mtime=0) if p.suffix == ".gz" else content)


def fraction(x):
    return None if x is None else F(str(x))


def pair(x):
    return None if x is None else [x.numerator, x.denominator]


def window(start, end, slot):
    t = instant(slot)
    require(t.weekday() == 6 and (t.hour,t.minute,t.second,t.microsecond) == (4,18,0,0), "Wrong Sunday cutoff")
    require(t <= instant(start) <= t + timedelta(seconds=5) and instant(start) <= instant(end) <= t + timedelta(seconds=30), "Unavailable cutoff")


def capture(directory, slot):
    require(not directory.resolve().is_relative_to(ROOT), "Private intake required")
    directory.mkdir(parents=True,exist_ok=True)
    witness = load(REPORT / "future-registration-readback.json")
    require(sha(REPORT / "future-registration.json") == REG == witness["files"][0]["sha256"] and instant(witness["readback_utc"]) < instant(slot), "Unwitnessed design")
    window(slot,slot,slot)
    while (wait := (instant(slot) - instant(observation.now())).total_seconds()) > 0:
        time.sleep(min(wait,1))
    start = observation.now()
    window(start,start,slot)
    with (directory/"native-attempt.json").open("x") as f:
        json.dump(dict(start=start,registration=witness["commit"],cutoff=slot),f)
    require(not (directory/"native-regular.receipt.json").exists(), "Directory reused")
    receipt,_ = observation.capture(directory,"native-regular",observation.NATIVE)
    window(receipt["started"],receipt["observed"],slot)
    return receipt


def context(directory, season, week):
    srcs, rec = {}, {}
    for name in ("website-board","website-board-commit","espn-scoreboard","native-schedule","native-regular"):
        r = load(directory/(name+".receipt.json"))
        body = gzip.decompress((directory/(name+".json.gz")).read_bytes())
        require(r["status"] == 200 and hashlib.sha256(body).hexdigest() == r["sha256"] and len(body)==r["bytes"] and instant(r["started"]) <= instant(r["observed"]), "Unverified source "+name)
        srcs[name],rec[name] = json.loads(body),r
    nr = rec["native-regular"]
    attempt = load(directory/"native-attempt.json")
    rb = load(REPORT/"future-registration-readback.json")
    require(sha(REPORT/"future-registration.json")==REG==rb["files"][0]["sha256"] and rb["commit"]==attempt["registration"] and instant(rb["readback_utc"])<instant(attempt["start"])<=instant(nr["started"]), "Registration/attempt clock mismatch")
    window(nr["started"],nr["observed"],attempt["cutoff"])
    require(abs((parsedate_to_datetime(nr["date"])-instant(nr["observed"])).total_seconds())<=30, "Unqualified native HTTP clock")
    revision=immutable_revision(srcs["website-board-commit"][0]["sha"])
    urls={"native-regular":observation.NATIVE,"website-board":f"https://raw.githubusercontent.com/NickNicky19/nicks-expert-nfl-picks/{revision}/output/data/week.json","espn-scoreboard":f"https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?seasontype=2&week={week}&dates={season}","native-schedule":f"https://api.sleeper.com/schedule/nfl/regular/{season}","website-board-commit":"https://api.github.com/repos/NickNicky19/nicks-expert-nfl-picks/commits?path=output%2Fdata%2Fweek.json&sha=main&per_page=1"}
    for name,r in rec.items():
        require(r["url"]==urls[name] and (name=="native-regular" or instant(r["observed"])<=instant(nr["started"])), "Late or wrong source "+name)
    board=srcs["website-board"]
    require((board["season"],board["week"])==(season,week) and instant(board["generated_at"]) <= instant(rec["website-board"]["observed"]), "Stale week or future publication")
    return srcs,rec,revision


def census(groups,games,roster,observed,season,week):
    unique, versions = {}, defaultdict(list)
    rejected, targets, singles = Counter(),Counter(),Counter()
    nfl=[g for g in groups if g.get("sport")=="nfl"]
    for group in nfl:
        cat=group.get("wager_type") or "unknown"
        targets[cat]+=1
        sides={o.get("outcome") for o in group.get("options") or ()}
        if len(sides)==1: singles[cat]+=1
        row,reason=base.offered(group,games,roster,observed,season=season,week=week)
        if not reason and any(o.get("updated_at") is not None and (not isinstance(o["updated_at"],(float,int)) or not 0<o["updated_at"]<=instant(observed).timestamp()*1000) for o in group["options"]):
            reason="option timestamp invalid"
        if reason: rejected[reason]+=1
        else: versions[row["offer_id"]].append(row)
    for k,rs in versions.items():
        if len({digest(r) for r in rs})==1:
            unique[k]=rs[0]
            if len(rs)>1:rejected["identical duplicate"]+=len(rs)-1
        else:rejected["conflicting duplicate"]+=len(rs)
    require(sum(rejected.values())+len(unique)==len(nfl),"Unbalanced qualification funnel")
    return [unique[k] for k in sorted(unique)],dict(response_groups=len(groups),nfl_groups=len(nfl),nfl_groups_by_market=dict(targets),single_side_groups=dict(singles),exclusions=dict(rejected),eligible=len(unique))


def native_inputs(board,revision,rows):
    original_reg=load(ROOT/"reports/selections-registration-v1.json")
    engine=board["execution_model"]
    require(engine["model"]==website.MODEL and engine["engine_sha256"]["pull/build.py"]==original_reg["build_sha256"] and engine["engine_sha256"]["pull/scoring.py"]==original_reg["scoring_sha256"],"Unqualified point engine")
    cs=website.compile_cases(board,revision)
    original=website.original_picks(board,cs,website.ranked(cs,"full"))
    by_case={c["id"]:c for c in cs}
    links={(r["event"],r["player"],r["category"],r["book"],r["line"]):r for r in rows}
    native={}
    for side,members in original.items():
        native[side]=[]
        for m in members:
            c=by_case[m["id"]]
            r=links.get((c["event"],c["player_id"],c["category"],c["book"],c["line"]))
            valid=r and r["source_updated_ms"]/1000<=instant(board["generated_at"]).timestamp() and (r["team"],r["opponent"],r["role"])==(team(c["team"]),team(c["opponent"]),c["position"])
            native[side].append(dict(source_id=m["id"],offer_id=r["offer_id"] if valid else None))
    players={}
    for player in board["players"]:
        for prop in player["props"]:
            key=(str(player["game_id"]),str(player["id"]),team(player["team"]),team(player["opp"]),player["pos"],prop["key"])
            require(key not in players,"Duplicate native point identity")
            players[key]=player,prop
    for r in rows:
        p,q=players.get((r["event"],r["player"],r["team"],r["opponent"],r["role"],r["category"]),(None,None))
        raw=literal_projection(p,q) if p else None
        if q and (q.get("forecast_base_source")!="provider_projection" or raw != q.get("forecast_base")):raw=None
        r.update(raw=raw,classic=q.get("adj") if q else None,lean=board["categories"][r["category"]]["lean"])
    return native


def prepare(directory,assets,history_file,prior_file,season,week):
    srcs,rec,revision=context(directory,season,week)
    def records(p):
        with gzip.open(p,"rt") as f: yield from csv.DictReader(f)
    board=srcs["website-board"]
    roster=assets/f"roster_weekly_{season}.csv.gz"
    calendar=assets/"games.csv.gz"
    facts,logical=weekly.target_facts(season,week,records(calendar),records(roster),srcs["native-schedule"],board)
    at=rec["native-regular"]["observed"]
    games,skipped=base.future_games(facts,srcs["espn-scoreboard"],board,at,season=season,week=week)
    rows,coverage=census(srcs["native-regular"],games,logical,at,season,week)
    original=native_inputs(board,revision,rows)
    rolling=None
    if (season,week)==(2026,13):
        require(sha(history_file)==load(ROOT/"reports/section77/intake.json")["private_projections"]["history"]["gzip_sha256"],"Wrong earlier data")
        require(sha(calendar)=="a5807eb81a4dc8fcf740cf1c23bdee73b8a214f5b1a96fd691b5e3bd992ab548" and sha(roster)=="829906fbb5d4e4ccf0254571258545e2b497f2c445a7f56e12d531acfd5f1ccf","Wrong pre-origin W13 identity assets")
    else:
        require(season==2026 and 14<=week<=18,"Annual source requalification required")
        rolling=load(directory/"rolling.json.gz")
        require((rolling["season"],rolling["week"])==(season,week) and instant(rolling["created"])<instant(rec["native-regular"]["started"]),"Later Section 79 donors missed registered origin")
        require(sha(history_file)==rolling["history_sha256"] and sha(calendar)==rolling["calendar_sha256"] and sha(roster)==rolling["roster_sha256"],"Unbound rolling history/calendar/roster")
    with gzip.open(history_file,"rt") as f: history=[json.loads(line) for line in f]
    history=[h for h in history if h["season"]==season and h["week"]<week and h["appearance"]=="Positive offensive participation"]
    seen,hist=set(),defaultdict(list)
    for h in history:
        key=(h.get("game") or h["event"],h["gsis"],h["team"])
        require(key not in seen,"Duplicate player-game")
        seen.add(key);hist[h["gsis"],team(h["team"]),h["role"]].append(h)
    prior_refs=prior.prior_receptions(prior_file,history)
    for r in rows:
        values=[h["snaps"] for h in sorted(hist[r["gsis"],r["team"],r["role"]],key=lambda h:(h["week"],h.get("game") or h["event"]))[-3:]]
        r["expected_snaps"]=median(values) if len(values)==3 and all(type(v) in (float,int) and v>0 for v in values) else None
        r["rec_control"]=pair(prior.reception_control(r,prior_refs))
        r["option_commitment"]=digest(r.pop("options"))
    result=dict(season=season,week=week,observed=at,website_generated=board["generated_at"],website_revision=revision,sources=rec,qualified_games=len(games),noneligible_games=skipped,calendar_sha256=sha(calendar),roster_sha256=sha(roster),history_sha256=sha(history_file),prior_sha256=sha(prior_file),donors_sha256=prior.DONORS,coverage=coverage,original=original,rows=rows)
    if rolling is not None:
        result["rolling"]=rolling
    return result


def score(rows,donors,season,week):
    groups=defaultdict(list)
    for d in donors:groups[d.category].append(d)
    banks={c:residual.ResidualBank(ds) for c,ds in groups.items()}
    cases=[]
    for r in rows:
        cat,line=r["category"],fraction(r["line"])
        bank=banks.get(cat)
        laws,support=({}, {})
        if bank:
            laws,support=bank.forecast(season=season,week=week,person="gsis:"+r["gsis"],role=r["role"],raw=fraction(r["raw"]),line=line,snaps=fraction(r["expected_snaps"]))
        p=laws.get(residual.PRIMARY,(None,None))[0]
        prob=dict(contracted=pair(p),neutral=[1,2],earlier_prevalence=pair(getattr(bank,"prevalence",None)),rec_shrink4=r["rec_control"])
        margins,sides={},{}
        for m in MODELS:
            if m=="contracted":
                margin=p-F(1,2) if p is not None else None
                favored=margin is not None and margin!=0
            else:
                gap=fraction(r[m])-line if r[m] is not None else None
                margin=gap/fraction(website.PICK_LIMITS[cat][0]) if gap is not None else None
                favored=gap is not None and abs(gap)>fraction(r["lean"]) and abs(margin)>=F(35,100)
            sides[m]=("over" if margin>0 else "under") if favored else "abstain"
            margins[m]=pair(margin)
        cases.append(dict(r,probability_over=prob,support=support,directions=sides,margins=margins))
    return cases


def orders(cases):
    result=[]
    for challenger in ("raw","contracted"):
        common=[r for r in cases if r["margins"]["classic"] is not None and r["margins"][challenger] is not None]
        for mode in ("complete","fixed_side"):
            for method in ("classic",challenger):
                for side in SIDES:
                    selected=[r for r in common if r["directions"]["classic" if mode=="fixed_side" else method]==side]
                    sign=1 if side=="over" else -1
                    order=sorted(selected,key=lambda r:(-sign*F(*r["margins"][method]),r["event"],r["gsis"],r["category"],r["offer_id"]))
                    athletes,ids=set(),[]
                    for r in order:
                        if r["gsis"] not in athletes:ids.append(r["offer_id"]);athletes.add(r["gsis"])
                    result.append(dict(comparator=challenger,mode=mode,method=method,side=side,common=len(common),side_eligible=len(selected),opposite_or_abstain=sum(r["directions"][method]!=side for r in selected),ordered=ids,first6=ids[:6]))
    return result


def freeze(inputs,donor_file,issued):
    require(sha(donor_file)==inputs["donors_sha256"]==prior.DONORS,"Residual donor identity mismatch")
    rows=inputs["rows"]
    require(len({r["offer_id"] for r in rows})==len(rows) and instant(inputs["observed"])<=instant(issued) and all(instant(issued)<instant(r["kickoff"]) for r in rows),"Repeated or elapsed offer")
    donors=list(residual.read_donors(donor_file))
    if inputs["week"]>13:
        rolling=inputs["rolling"]
        require(instant(rolling["created"])<instant(inputs["observed"]),"Rolling donor input is late")
        for record in rolling["additional_donors"]:
            item=dict(record)
            for key in ("raw","actual","snaps","prevalence"):
                item[key]=F(*item[key]) if item[key] is not None else None
            donors.append(residual.Donor(**item))
    cases=score(rows,donors,inputs["season"],inputs["week"])
    return dict(schema="s83-sleeper-observed-sunday/1",registration_sha256=REG,inputs_sha256=digest(inputs),season=inputs["season"],week=inputs["week"],issued_at=issued,observed=inputs["observed"],cases=cases,lists=orders(cases),original_website=inputs["original"])


def public(inputs,issue):
    cs=issue["cases"]
    return dict(schema=issue["schema"],registration_sha256=REG,issue_sha256=digest(issue),inputs_sha256=digest(inputs),season=issue["season"],week=issue["week"],issued_at=issue["issued_at"],observed=inputs["observed"],earliest_kickoff=min((r["kickoff"] for r in cs),key=instant,default=None),website_revision=inputs["website_revision"],website_generated=inputs["website_generated"],source_receipts=inputs["sources"],history_sha256=inputs["history_sha256"],prior_sha256=inputs["prior_sha256"],donors_sha256=inputs["donors_sha256"],coverage=inputs["coverage"],games=len({r["game"] for r in cs}),athletes=len({r["gsis"] for r in cs}),distinct_games_available=inputs["qualified_games"],excluded_games=len(inputs["noneligible_games"]),categories=dict(Counter(r["category"] for r in cs)),unsupported_fields={"anytime_td":"Event and action contract outside this ordinary source scope","chart_ppr":"Exact inherited scoring and action contract unavailable","punt":"Excluded from ten registered categories; see full NFL market census","no_vig":"Native entry multipliers do not supply executable standalone paired odds","session_A_B_C":"No authenticated exact same term, appearance and decision-time forecast body in this source origin."},supported={m:sum(r["margins"][m] is not None for r in cs) for m in MODELS},directions={m:dict(Counter(r["directions"][m] for r in cs)) for m in MODELS},probability_support={m:sum(r["probability_over"][m] is not None for r in cs) for m in ("neutral","contracted","earlier_prevalence","rec_shrink4")},category_pool_fallback=sum(bool(r["support"]) and r["support"]["local_n"]==0 and r["margins"]["contracted"] is not None for r in cs),source_margin_disposition="Full Classic/verified literal provider evaluated at this new native exact line; earlier published Website lists have separate commitments.",original_website={s:dict(length=len(v),native_term_revision_matches=sum(r["offer_id"] is not None for r in v),sha256=digest(v)) for s,v in issue["original_website"].items()},case_order_sha256=digest([r["offer_id"] for r in cs]),membership_sha256=digest(issue["lists"]),lists=[{k:v for k,v in row.items() if k not in ("ordered","first6")}|dict(ordered_count=len(row["ordered"]),requested=6,filled=len(row["first6"]),order_sha256=digest(row["ordered"]),first6_sha256=digest(row["first6"])) for row in issue["lists"]])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="cmd",required=True)
    q=sub.add_parser("capture");q.add_argument("private_dir",type=Path);q.add_argument("slot")
    q=sub.add_parser("prepare")
    for name in ("directory","assets","history","prior","output"):q.add_argument(name,type=Path)
    q.add_argument("--season",type=int,required=True);q.add_argument("--week",type=int,required=True)
    q=sub.add_parser("freeze")
    for name in ("inputs","donors","output","public"):q.add_argument(name,type=Path)
    q.add_argument("--at",help="Offline replay clock from a prior witnessed issue")
    q.add_argument("--replay-commitment",type=Path,default=REPORT/"future-issue.json")
    q.add_argument("--replay-witness",type=Path,default=REPORT/"future-issue-readback.json")
    a=parser.parse_args()
    if a.cmd=="capture":capture(a.private_dir,a.slot)
    elif a.cmd=="prepare":
        require(not a.output.resolve().is_relative_to(ROOT),"Private inputs path required")
        save(a.output,prepare(a.directory,a.assets,a.history,a.prior,a.season,a.week))
    else:
        require(not a.output.resolve().is_relative_to(ROOT),"Private issue path required")
        ins=load(a.inputs);issue=freeze(ins,a.donors,a.at or observation.now())
        aggregate=public(ins,issue)
        if a.at:
            original=load(a.replay_commitment)
            proof=load(a.replay_witness)
            records=[r for r in proof["files"] if r["path"].endswith("/"+a.replay_commitment.name)]
            require(len(records)==1 and records[0]["sha256"]==sha(a.replay_commitment) and original==aggregate and
                    instant(original["issued_at"])<=instant(proof["readback_utc"])<instant(original["earliest_kickoff"]),
                    "A caller-supplied clock is valid only for a byte-identical already witnessed issue")
        save(a.output,issue);save(a.public,aggregate)


if __name__=="__main__":
    main()
