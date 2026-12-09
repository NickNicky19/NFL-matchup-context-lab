"""Fixed Section 84 W14 inference from qualified parent cases. No fitting or updating."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction as F
from statistics import median
from email.utils import parsedate_to_datetime
import gzip
import hashlib
import json
import math
from pathlib import Path

from . import rs_source, s78_forward as parent, s79_forward as original, s79_forward_grade
from . import s79_residual, s83_future, selection_policy, tactical_plays, tactical_role_study, tactical_study
from .evaluate import instant
from .tactical_credits import team
from .s77_grade import locked_folder
from .s81_fits_run import sigmoid
from .sources import immutable_write
from .tactical_credits import Ledger, measure, num

ROOT=Path(__file__).resolve().parents[1]
REG="7a782a51ba11f22ac803cf02ccb8079d117d0749ee22b3e2920229a86cc110b2"
FIT_RECEIPT="eadea309f860343623ac5e452354cb86e4d4f968ed8f7d297698012380599af8"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return s83_future.load(path)


def load_models(owner):
    folder=ROOT/"reports/section84"
    require(sha(folder/"forward-registration.json")==REG and sha(folder/"fit-consumption.json")==FIT_RECEIPT,
            "Changed Section 84 registration or consumption receipt")
    reg=load(folder/"forward-registration.json")
    fits=load(folder/"fit-consumption.json")["fits"]
    models=[]
    for model,fit in zip(reg["models"],fits,strict=True):
        path=owner/"section81/fits"/model["id"]
        require(model["id"]==fit["model_id"] and fit["charged_fits"]==1 and
                sha(path/"consumed.json")==fit["consumption_sha256"] and sha(path/"fit-receipt.json")==fit["fit_receipt_sha256"] and
                model["solution_sha256"]==fit["files"]["solution.json"]==sha(path/"solution.json"),
                "Changed authorized fixed fit")
        models.append(load(path/"solution.json"))
    return models


def ridge_point(raw,tactical,equal_game,solution):
    if raw is None:
        return None
    if tactical is None or equal_game is None:
        return raw
    return raw+math.fsum(c*(v-raw)/s for c,v,s in zip(solution["coefficients"],(tactical,equal_game),solution["rms"],strict=True))


def calibrate(contracted,solution):
    if contracted is None:
        return None,None
    # The exact stored Section 79 law is 1/4 + local/2, prior to any rounding.
    q=2*(F(*contracted)-F(1,4))
    require(0<q<1,"Original smoothed local provider-error law outside its domain")
    probability=sigmoid(solution["intercept"]+solution["slope"]*(math.log(q.numerator)-math.log(q.denominator-q.numerator)))
    return [q.numerator,q.denominator],probability


def features(source,assets_dir,season,week,at):
    require(instant(source["observed"])<=instant(at) and source["season"]==season and
            all(instant(v["updated_at"])<=instant(at) for v in source["assets"].values()),
            "Feature evidence later than origin")
    paths={}
    for k,v in source["assets"].items():
        path=assets_dir/v["sha256"]/k
        require(sha(path)==v["sha256"],"Changed feature source bytes")
        paths[k]=path
    def records(_,name):
        with rs_source.records(paths[name],rs_source.src.LOCK[name]) as rows:
            yield from rows
    events=set(source["events"])
    require(events and all(g.split("_")[0]==str(season) and 0<int(g.split("_")[1])<week for g in events),
            "Same-week or future feature game")
    credit=rs_source.CREDIT
    ledger=Ledger(assets_dir,paths[credit],read=records,season=season,event_ids=events,credit_spec=source["assets"][credit])
    require(set(ledger.games)==events and len(ledger.team_box)==2*len(events),"Incomplete earlier game source")
    home={g:team(r["home_team"]) for g,r in ledger.games.items()}
    plays=defaultdict(list)
    seen=set()
    for r in records(None,rs_source.src.PLAY):
        g=r["game_id"]
        if g not in events:continue
        key=g,int(r["play_id"])
        require(key not in seen and int(r["week"])==int(ledger.games[g]["week"]), "Duplicate or mismatched play")
        seen.add(key)
        # Same scrimmage-snap gate, depth bins and credited targets as tactical_plays.prepare.
        if r["play_type"] not in ("pass","run","qb_kneel","qb_spike") or any(tactical_plays.flag(r,k) for k in
            ("play_deleted","two_point_attempt","qb_kneel","qb_spike")):
            continue
        own,opp=team(r["posteam"]),team(r["defteam"])
        require(ledger.side(g,own,opp),"Play team mismatch")
        eligible=[(pid,v) for (club,pid),v in ledger.credit_by_play.get(key,{}).items() if club==own and pid and v["rec_tgt"]]
        require(len(eligible)<=1 and all(v["rec_tgt"]==1 for _,v in eligible),"Ambiguous credited target")
        for pid,v in eligible:
            plays[int(r["week"])].append((int(r["week"]),g,own,opp,pid,"rec_yd",tactical_plays.depth(num(r["air_yards"])),v["rec_yd"]))
    require(ledger.full_credit_keys<=seen,"Unbound earlier source play")
    hist=tactical_study.History()
    units=defaultdict(list)
    for g,t,p in ledger.people:units[int(ledger.games[g]["week"])].append((g,t,p))
    past=defaultdict(list);peers=defaultdict(list)
    for w in range(1,week):
        hist.learn_week(w,plays[w],home)
        pending=[]
        for g,t,p in sorted(units[w]):
            role=ledger.position(g,t,p)
            if "rec_yd" not in tactical_role_study.POSITION_CATEGORIES.get(role,()):continue
            stats,off,_,_=ledger.person_stats(g,t,p)
            y,n=measure(stats,"rec_yd"),measure(stats,"rec_tgt")
            if off is None or off<=0 or n is None or y is None or n<=0:continue
            k=(p,t,role)
            prior=tactical_role_study.prior(past[k])
            if prior:
                peers[ledger.opponent(g,t),role].append((g,p,prior,y,n))
            pending.append((k,(y,n)))
        for k,value in pending:past[k].append(value)
    return hist,past,peers


def pair_terms(rows,expected,season,week):
    ids=[r["offer_id"] for r in rows]
    require(ids==[r["offer_id"] for r in expected] and len(ids)==len(set(ids)), "Frozen parent term order changed")
    keys=parent.CASE_FIELDS+("option_commitment",)
    require(all(tuple(r[k] for k in keys)==tuple(c[k] for k in keys) and r["season"]==season and r["week"]==week
                and r["book"]=="sleeper" and r["period"]=="FULL" and F(str(r["line"])).denominator==2
                for r,c in zip(rows,expected)),"Source/selection/threshold contract mismatch")


def calculate(rows,board,source,models,hist,past,peers):
    results=[]
    ridge,calibration=models
    games={str(g["id"]):team(g["home"]) for g in board["games"]}
    for r in rows:
        cat=r["category"];raw=r["literal_provider"];classic=r["classic"] or {}
        p=r["probability"]
        q=p.get(s79_residual.PRIMARY)
        local,cal=calibrate(q,calibration) if cat=="rec" else (None,None)
        score=None;support=None;tactical=equal=None
        if cat=="rec_yd" and raw is not None:
            t,o,role,pid=team(r["team"]),team(r["opponent"]),r["role"],r["gsis"]
            if "rec_yd" in tactical_role_study.POSITION_CATEGORIES.get(role,()):
                tactical_support=hist.issue(r["week"],pid,t,o,cat,"home" if games[str(r["event"])]==o else "away")
                require(tactical_support["last_feature_week"]==r["week"]-1,"Wrong tactical-history cutoff")
                tf=tactical_support.get("tactical_factor")
                if tf is not None:tactical=round(raw*tf,2)
                target=tactical_role_study.prior(past[pid,t,role])
                ef,n,k=tactical_role_study.predictions(peers[o,role],pid,target)
                if "equal_game" in ef:equal=round(raw*ef["equal_game"],2)
                support={"tactical":tactical_support,"peer_games":n,"peer_rows":k,"peer_target":target}
            score=ridge_point(raw,tactical,equal,ridge)
        fitpoint=score if cat=="rec_yd" else raw
        fitprob=F(str(cal)) if cal is not None else (None if cat=="rec" or q is None else F(*q))
        line=F(str(r["line"]));margins={};directions={}
        for m,val in (("classic",classic.get("full")),("raw",fitpoint),("contracted",fitprob),
                      ("unmodified_raw",raw),("unmodified_contracted",F(*q) if q is not None else None)):

            if m in ("contracted","unmodified_contracted"):
                margin=None if val is None else val-F(1,2)
                active=margin is not None and margin!=0
            else:
                gap=None if val is None else F(str(val))-line
                margin=None if gap is None else gap/F(str(selection_policy.PICK_LIMITS[cat][0]))
                active=margin is not None and abs(margin)>=F(35,100) and abs(gap)>F(str(board["categories"][cat]["lean"]))
            directions[m]=("over" if margin>0 else "under") if active else "abstain"
            margins[m]=s83_future.pair(margin)
        results.append(dict(r,source_revision=source["revision"],tactical=tactical,equal_game=equal,ridge=score,
            median_point=median((raw,tactical,equal)) if raw is not None and tactical is not None and equal is not None else None,
            ridge_support=support,ridge_fallback=cat=="rec_yd" and raw is not None and (tactical is None or equal is None),
            local=local,calibration_over=cal,calibration_under=None if cal is None else 1-cal,
            margins=margins,directions=directions))
    return results,rankings(results)


def rankings(results):
    lists=s83_future.orders(results)
    name={"classic":"Website full","raw":"literal raw with receiving-yard ridge","contracted":"contracted with reception calibration"}
    for group in lists:
        group["method"]=name[group["method"]];group["comparator"]=name[group["comparator"]]
        group["fixed_side_origin"]="Website full" if group["mode"]=="fixed_side" else None
    # Direct matched contrasts for each fitted method versus its unmodified comparator.
    for fitted,baseline in (("raw","unmodified_raw"),("contracted","unmodified_contracted")):
        reframed=[]
        for r in results:
            reframed.append(dict(r,margins=dict(r["margins"],classic=r["margins"][baseline]),
                                 directions=dict(r["directions"],classic=r["directions"][baseline])))
        for group in s83_future.orders(reframed):
            if group["comparator"]!=fitted:continue
            group["method"]=baseline if group["method"]=="classic" else name[fitted]
            group["comparator"]=name[fitted]+" versus "+baseline
            group["fixed_side_origin"]=baseline if group["mode"]=="fixed_side" else None
            lists.append(group)
    return lists


def prep(owner,sources,capture,components,week=14):
    """Outcome-blind dry preparation by the integration writer. Creates no issue receipt."""
    raw=load(components)["cases"]
    board=load(capture/"website-board.json.gz");lock=load(capture/"source-lock.json")
    check=load(capture/"grid-history/grid-input.json")
    path=capture/"grid-history/history.ndjson.gz"
    require(sha(path)==check["history"] and board["season"]==2026 and board["week"]==week and
            lock["week"]==week and check["observed_at"]>=board["generated_at"],"Stale preflight board")
    history=list(original.read_rows(path))
    require(all(r["season"]==2026 and 0<r["week"]<week and r["appearance"]=="Positive offensive participation" for r in history),
            "Unqualified historical donor")
    require(week==14,"Later weeks require witnessed intervening S78 donor issues")
    historical=owner/"section79/residual/residual-donors.ndjson.gz"
    require(sha(historical)==original.DONORS,"Changed original historical donor set")
    donors=list(s79_residual.read_donors(historical))
    w13,_=parent.read_w13(owner/"section77/forward/issued.json.gz")
    donors.extend(original.recent_donors(w13["cases"],history))
    prior=original.prior_receptions(owner/"section78/carryover/history.ndjson.gz",history)
    rows,_,_=original.calculate(raw,board,{"upstream_revision":lock["revision"]},donors,prior)
    pair_terms(rows,[parent.make_case(r) for r in raw],2026,week)
    src=load(sources/"full-week-source.json")
    require(check["official_assets"]=={k:v["sha256"] for k,v in src["assets"].items()},"Different earlier sources")
    params=load_models(owner)
    feat=features(src,sources/"asset-cache",2026,week,check["observed_at"])
    values,lists=calculate(rows,board,src,params,*feat)
    return values,lists,dict(feature_revision=src["revision"],upstream_revision=lock["revision"],
        source_lock_sha256=sha(capture/"source-lock.json"),grid_sha256=sha(capture/"grid-history/grid-input.json"),
        original_donors_sha256=original.DONORS)


def gate(owner,week=14):
    """A fit is never charged here. Reopen the canonical witnessed S79 body or explicitly withhold."""
    path=original.public_dir(2026,week)
    if not (path/"witness.json").is_file():
        return None,"Section 79 weekly issue and required external witness unavailable"
    frozen,pub,witness=s79_forward_grade.reopen(2026,week,owner/"section79/forward/weekly/2026"/f"w{week:02d}")
    now=parent.now()
    require(instant(witness["observed_at"])<=instant(now)<instant(pub["cohort_first_kickoff"]),"Parent pregame clock expired")
    return (frozen,pub,witness),None


def public(issue):
    rows=issue["cases"];lists=issue["lists"];meta=issue["source"]
    require(issue["registration_sha256"]==REG and rows and len({r["offer_id"] for r in rows})==len(rows),"Incorrect shadow issue")
    return dict(schema="s84-fixed-fit-issue/1",season=issue["season"],week=issue["week"],issued_at=issue["issued_at"],
        cohort_first_kickoff=min((r["kickoff"] for r in rows),key=instant),registration_sha256=REG,
        private_packet_sha256=selection_policy.digest(issue),case_identity_sha256=selection_policy.digest([r["offer_id"] for r in rows]),
        ordered_membership_sha256=selection_policy.digest(lists),source=meta,eligible=len(rows),
        games=len({r["game"] for r in rows}),athletes=len({r["gsis"] for r in rows}),
        eligible_categories=dict(Counter(r["category"] for r in rows)),
        ridge_eligible=sum(r["category"]=="rec_yd" for r in rows),
        ridge_jointly_supported=sum(r["ridge"] is not None and not r["ridge_fallback"] for r in rows),
        ridge_fallbacks=sum(r["ridge_fallback"] for r in rows),reception_eligible=sum(r["category"]=="rec" for r in rows),
        reception_supported=sum(r["calibration_over"] is not None for r in rows),
        list_commitments=[dict(method=g["method"],mode=g["mode"],comparator=g["comparator"],side=g["side"],
         fixed_side_origin=g["fixed_side_origin"],common=g["common"],side_eligible=g["side_eligible"],requested=6,filled=len(g["first6"]),
         order_sha256=selection_policy.digest(g["ordered"]),first6_sha256=selection_policy.digest(g["first6"])) for g in lists],
        missing_controls="No authenticated compatible C H1 forecast body or executable standalone two-sided moneyline on Sleeper entry terms.",
        scope="All fixed models share the identified original parent quote observation, full-game statistical action and immediate first-six rules. No native payout or settlement is inferred.")


def stage(owner,sources,week=14):
    owner=parent.private(owner); require(week in range(14,19),"Outside 2026 registered issues")
    out=owner/f"section84/forward/weekly/2026/w{week:02}"
    publish=ROOT/f"releases/section84/forward/2026/w{week:02}"
    with locked_folder(out):
        dest=out/"issued.json.gz"
        if dest.exists():
            pub=public(load(dest))
            if not (publish/"issue.json").exists() and instant(parent.now())>=instant(pub["cohort_first_kickoff"]):
                raise ValueError("Previously private issue lacked eligible public persistence")
            immutable_write(publish/"issue.json",selection_policy.encoded(pub))
            return pub
        parent_record,why=gate(owner,week)
        if why:return {"state":why}
        frozen,pub,wit=parent_record
        old=owner/f"section78/forward/weekly/2026/w{week:02}"
        pub78=original.public_dir(2026,week,78)
        original.s78_forward_grade.authenticate_documents(pub78/"issue.json",pub78/"witness.json")
        p78,i78,w78=parent.verified_issue(old/"issued.json.gz",pub78/"issue.json",pub78/"witness.json")
        require(pub["source"]["parent_issue_sha256"]==selection_policy.digest(i78) and
                pub["source"]["parent_witness_sha256"]==selection_policy.digest(w78),"S79 and S78 parent mismatch")
        b,components,_=original.source_snapshot(old,i78,p78,2026,week)
        rows=frozen["cases"];pair_terms(rows,[parent.make_case(r) for r in components],2026,week)
        src=load(sources/"full-week-source.json")
        grid_files=[p for p in old.glob("sources/*/grid-history/grid-input.json")
                    if sha(p)==i78["source"]["grid_input_sha256"]]
        require(len(grid_files)==1,"Missing or ambiguous parent feature-source ledger")
        grid=load(grid_files[0])
        require(pub["source"]["outcome_revision"]==src["revision"]==grid["official_revision"]
                and grid["official_assets"]=={k:v["sha256"] for k,v in src["assets"].items()}
                and i78["source"]["upstream_revision"]==pub["source"]["board_revision"],
                "Changed source data after parent forecast")
        fit=load_models(owner)
        # The prediction cutoff is the parent quote/source capture, even though calculation and persistence are later.
        feature_at=min((r["source_observed"] for r in rows),key=instant)
        require(instant(feature_at)==instant(i78["source"]["native_offer_observed_at"]),"Source-term observation clock mismatch")
        feat=features(src,sources/"asset-cache",2026,week,feature_at)
        forecast,lists=calculate(rows,b,src,fit,*feat)
        schedule_dir=out/"schedule"/parent.now().replace(":","-")
        url=f"https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?seasontype=2&week={week}&dates=2026"
        original.s77_observe.capture(schedule_dir,"espn-scoreboard",url)
        clock=load(schedule_dir/"espn-scoreboard.receipt.json")
        games=parent.schedule_view(load(schedule_dir/"espn-scoreboard.json.gz"),{r["event"] for r in rows})
        at=parent.now()
        require(clock["status"]==200 and clock["url"]==url and instant(clock["started"])<=instant(clock["observed"])<=instant(at)
                and parsedate_to_datetime(clock["date"])<=instant(at),"Unqualified fresh forecast clock")
        parent.qualify(rows,games,clock["observed"],at,2026,week)
        binding=dict(parent79_public_sha256=selection_policy.digest(pub),parent79_witness_sha256=selection_policy.digest(wit),
                     parent78_public_sha256=selection_policy.digest(i78),parent78_witness_sha256=selection_policy.digest(w78),
                     source_lock_sha256=i78["source"]["parent_source_lock_sha256"],quote_observed=feature_at,
                     source_revision=src["revision"],website_revision=pub["source"]["board_revision"],
                     solution_sha256=[m["solution_sha256"] for m in load(ROOT/"reports/section84/forward-registration.json")["models"]],
                     native_option_sha256=selection_policy.digest([r["option_commitment"] for r in rows]),
                     feature_assets={k:v["sha256"] for k,v in src["assets"].items()},schedule_sha256=clock["sha256"])
        issue=dict(schema="s84-saved-fit-shadow/1",season=2026,week=week,registration_sha256=REG,
                   issued_at=at,cases=forecast,lists=lists,source=binding)
        s83_future.save(dest,issue)
        result=public(load(dest))
        require(instant(parent.now())<instant(result["cohort_first_kickoff"]),"Private persistence exceeded first kickoff")
        immutable_write(publish/"issue.json",selection_policy.encoded(result))
        return result


def witness(week):
    from . import s77_owner_refresh as remote
    from .sources import git_blob
    base=ROOT/f"releases/section84/forward/2026/w{week:02}"
    path=(base/"issue.json").relative_to(ROOT).as_posix()
    head=s79_forward_grade.main_head()
    contents,record=remote.get_file(path,head,remote.fetch)
    raw,trace=remote.fetch(f"https://raw.githubusercontent.com/NickNicky19/NFL-matchup-context-lab/{head}/{path}",maximum=500_000,accept="application/json")
    issue=load(base/"issue.json")
    require(raw==contents==selection_policy.encoded(issue) and issue["registration_sha256"]==REG and
            (issue["season"],issue["week"])==(2026,week),"External issue bytes mismatch")
    now=parent.now()
    for t in (instant(now),parsedate_to_datetime(record["http_date"]),parsedate_to_datetime(trace["http_date"])):
        require(instant(issue["issued_at"])<=t<instant(issue["cohort_first_kickoff"]),"Late external testimony")
    proof=dict(schema="s84-original-issue-readback/1",commit=head,path=path,git_blob=git_blob(raw),
        sha256=hashlib.sha256(raw).hexdigest(),private_packet_sha256=issue["private_packet_sha256"],registration_sha256=REG,
        observed_at=now,github_contents_date=record["http_date"],github_raw_date=trace["http_date"])
    immutable_write(base/"witness.json",selection_policy.encoded(proof))
    return proof


def dry(owner,sources,capture,components,out):
    out=parent.private(out)
    rows,lists,binding=prep(owner,sources,capture,components)
    data=dict(rows=rows,lists=lists,binding=binding,status="Private inference preparation only")
    s83_future.save(out/"prepared.json.gz",data)
    result=dict(registered=REG,eligible=len(rows),receiving_yard_terms=sum(r["category"]=="rec_yd" for r in rows),
        ridge_supported=sum(r["ridge"] is not None and not r["ridge_fallback"] for r in rows),
        ridge_raw_fallbacks=sum(r["ridge_fallback"] for r in rows),reception_terms=sum(r["category"]=="rec" for r in rows),
        calibration_supported=sum(r["calibration_over"] is not None for r in rows),lists=len(lists),
        private_binding=selection_policy.digest(data),solver_calls=0)
    s83_future.save(out/"preflight.json",result)
    return result


def export(owner,out,week):
    """Owner-only derived handoff. Native quote bodies and athlete identities stay local."""
    owner=parent.private(owner)
    out=parent.private(out)
    root=ROOT/f"releases/section84/forward/2026/w{week:02}"
    issue=load(owner/f"section84/forward/weekly/2026/w{week:02}/issued.json.gz")
    proof=load(root/"witness.json")
    pub=load(root/"issue.json")
    require(public(issue)==pub and sha(root/"issue.json")==proof["sha256"]
            and pub["private_packet_sha256"]==proof["private_packet_sha256"],
            "Derived handoff requires exact original issue and bound witness")
    cases=issue["cases"]
    athletes={v:i for i,v in enumerate(sorted({r["gsis"] for r in cases}))}
    games={v:i for i,v in enumerate(sorted({r["event"] for r in cases}))}
    fields=("offer_id","category","tactical","equal_game","median_point","ridge","ridge_fallback",
            "local","calibration_over","calibration_under","margins","directions","probability","literal_provider","classic")
    rows=[{k:r[k] for k in fields}|dict(athlete_index=athletes[r["gsis"]],event_index=games[r["event"]]) for r in cases]
    require(selection_policy.digest([r["offer_id"] for r in rows])==pub["case_identity_sha256"]
            and selection_policy.digest(issue["lists"])==pub["ordered_membership_sha256"],
            "Export changed case identities or selection orders")
    projection=dict(schema="s84-owner-fixed-output-view/1",private_packet_sha256=pub["private_packet_sha256"],
        public_issue_sha256=proof["sha256"],public_witness_sha256=sha(root/"witness.json"),issued_at=issue["issued_at"],
        source=issue["source"],registration_sha256=REG,week=week,season=2026,cases=rows,lists=issue["lists"],
        scope="Owner/auditor-only derived inference. Event and athlete indices retain the original tie order. No native quotation bodies, prices, personal identities, source files or venue settlement.")
    s83_future.save(out/"fixed-output.json.gz",projection)
    return dict(file="fixed-output.json.gz",sha256=sha(out/"fixed-output.json.gz"),
        cases=len(rows),lists=len(issue["lists"]),private_packet_sha256=pub["private_packet_sha256"],
        public_issue_sha256=proof["sha256"],public_witness_sha256=projection["public_witness_sha256"])


def replay_view(view,issue,witness,ridge_solution=None,calibration_solution=None):
    packet,pub,proof=map(load,(view,issue,witness))
    require(packet["public_issue_sha256"]==proof["sha256"]==sha(issue)
            and packet["public_witness_sha256"]==sha(witness)
            and packet["private_packet_sha256"]==pub["private_packet_sha256"]==proof["private_packet_sha256"]
            and packet["source"]==pub["source"] and packet["registration_sha256"]==pub["registration_sha256"]==REG,
            "Derived view provenance mismatch")
    rows=packet["cases"]
    require(selection_policy.digest([r["offer_id"] for r in rows])==pub["case_identity_sha256"]
            and len(rows)==pub["eligible"],"Changed derived case identities")
    groups=rankings([dict(r,gsis=r["athlete_index"],event=r["event_index"]) for r in rows])
    require(groups==packet["lists"] and selection_policy.digest(groups)==pub["ordered_membership_sha256"],
            "Derived full rank or first-six membership differs from the original commitment")
    require(bool(ridge_solution)==bool(calibration_solution),"Both original solution files are required for numerical replay")
    n_ridge=n_calibration=0
    if ridge_solution:
        require([sha(ridge_solution),sha(calibration_solution)]==pub["source"]["solution_sha256"],"Changed frozen solutions")
        ridge,cal=load(ridge_solution),load(calibration_solution)
        for r in rows:
            if r["category"]=="rec_yd":
                p=ridge_point(r["literal_provider"],r["tactical"],r["equal_game"],ridge)
                require(r["ridge"]==p,"Derived numerical point differs")
                n_ridge+=p is not None
            elif r["category"]=="rec":
                q,p=calibrate(r["probability"][s79_residual.PRIMARY],cal)
                require((q,p,None if p is None else 1-p)==(r["local"],r["calibration_over"],r["calibration_under"]),
                        "Derived exact-line probability differs")
                n_calibration+=p is not None
    return dict(cases=len(rows),reproduced_lists=len(groups),checked_ridge_points=n_ridge,
                checked_calibrated_reception_probabilities=n_calibration,solver_calls=0,
                source="Derived original forecast outputs. Native source reopening and new future grades remain separate.")


def issue_summary(owner,week):
    base=ROOT/f"releases/section84/forward/2026/w{week:02}"
    issue=load(parent.private(owner)/f"section84/forward/weekly/2026/w{week:02}/issued.json.gz")
    pub=load(base/"issue.json")
    witness=load(base/"witness.json")
    require(public(issue)==pub and witness["sha256"]==sha(base/"issue.json"),"Unverified private issue")
    body={k:pub[k] for k in ("season","week","issued_at","cohort_first_kickoff","eligible","games","athletes",
            "ridge_eligible","ridge_jointly_supported","ridge_fallbacks","reception_eligible","reception_supported",
            "private_packet_sha256","ordered_membership_sha256","eligible_categories")}
    contrasts=[]
    for cat,a,b in (("rec_yd","unmodified_raw","raw"),("rec","unmodified_contracted","contracted")):
        part=[r for r in issue["cases"] if r["category"]==cat]
        transitions=Counter((r["directions"][a],r["directions"][b]) for r in part)
        modes=defaultdict(list)
        for group in issue["lists"]:
            if group["comparator"].endswith(" versus "+a):
                modes[group["mode"],group["side"]].append(group)
        lists=[]
        for (mode,side),(old,new) in sorted(modes.items()):
            require(old["method"]==a and old["common"]==new["common"],"Paired report masks differ")
            lists.append(dict(mode=mode,side=side,board_common=old["common"],
                        reference_eligible_for_side=old["side_eligible"],candidate_eligible_for_side=new["side_eligible"],
                        requested_per_arm=6,filled=[len(g["first6"]) for g in (old,new)],
                        shared_members=len(set(old["first6"])&set(new["first6"])),
                        identical_positions=sum(x==y for x,y in zip(old["first6"],new["first6"]))))
        contrasts.append(dict(category=cat,terms=len(part),
            direction_changes=[dict(reference=x,candidate=y,cases=n) for (x,y),n in sorted(transitions.items())],
            mixed_board_first_six=lists))
    return body|dict(witness=witness,comparisons=contrasts,solver_calls_this_issue=0,
        scope="Prospective predictions frozen before kickoff. The side transitions are category-specific. Ordered comparisons are complete mixed-category boards. Future performance, participation and native action require later grades.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    modes=p.add_subparsers(dest="mode",required=True)
    d=modes.add_parser("prepare")
    for arg in ("owner","sources","capture","components","out"):
        d.add_argument(arg,type=Path)
    t=modes.add_parser("stage")
    t.add_argument("owner",type=Path)
    t.add_argument("sources",type=Path)
    t.add_argument("week",type=int)
    w=modes.add_parser("witness")
    w.add_argument("week",type=int)
    x=modes.add_parser("export")
    x.add_argument("owner",type=Path)
    x.add_argument("out",type=Path)
    x.add_argument("week",type=int)
    v=modes.add_parser("replay-view")
    for arg in ("view","issue","witness"):
        v.add_argument(arg,type=Path)
    v.add_argument("--ridge-solution",type=Path)
    v.add_argument("--calibration-solution",type=Path)
    a=modes.add_parser("issue-summary")
    a.add_argument("owner",type=Path)
    a.add_argument("week",type=int)
    args=vars(p.parse_args())
    command=args.pop("mode")
    receipt={"prepare":dry,"stage":stage,"witness":witness,"export":export,"replay-view":replay_view,
             "issue-summary":issue_summary}[command](**args)
    print(json.dumps(receipt,sort_keys=True))
