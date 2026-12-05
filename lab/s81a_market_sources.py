"""Project pinned native boards and research populations into the private Addendum A venue audit."""
from collections import Counter
import gzip
import json
import lzma
from pathlib import Path
from shutil import copyfile

from .s77_intake import boards
from .s77_windows import ROOT, digest, encode, gz_records, put
from .s80_policy import locked

PINS={
 "section77/intake/offers.ndjson.gz":"984f69ed3cf8a1cff5bfd5449bd1b59c00cc768767f607827f497341b3d4974d",
 "section77/intake/labels.ndjson.gz":"657ce1e9e6cb17334de518a7ee4609002b361e25803155cec601da8563fa1ec8",
 "ranking-supplement/market/qualified-thresholds.json":"29588d2b9f0aa413d26495195c304bbffe689dda4a0a3602d048311c7cfd3edd",
 "ranking-supplement/period-eval/market-issue-private.json.gz":"c7900fd6cd152117a4293352d18ab33701080add207c4b3403cdc114226cd363",
 "ranking-supplement/extremes/w13-offer-laws.ndjson.gz":"c236a2be3bd512b9984bcf818832b0dce5b282adca6dc8d5be967e844784fed9",
 "ranking-supplement/extremes/case-laws.ndjson.gz":"1819908210dabf232550b19b595449782b8243a118095f8a6a12aefbfa7037d7",
 "ranking-supplement/period-eval/period-eval-cases.ndjson.gz":"35651a9d1f7b7202181c25136620915eb91dbeb33da18a2303f490e71536262d",
 "ranking-supplement/2025/inputs.json.gz":"c571a394d5d234ff1795ec1199aea29bdfa28fc787b36176f7348a76a29c37ab",
 "ranking-supplement/2026/inputs.json.gz":"2a0fb4fa6eb29c5d28bb57df8c83ab612d3518763ec099da9981e8a1bc5b70c8"
}
SCOPE="ranking-supplement/market"
VENUES={"dk":"DraftKings","ESPN_DraftKings_100":"DraftKings","sleeper":"Sleeper","Sleeper":"Sleeper","ours":"Website House",
        "pinnacle":"Pinnacle","PrizePicks":"PrizePicks","prizepicks":"PrizePicks",None:"Unattributed","unknown":"Unattributed"}


def read(p):
    opener={".gz":gzip.open,".xz":lzma.open}.get(p.suffix,open)
    with opener(p,"rt") as fp:
        return json.load(fp)


def stub(scope,season,week,target,role,period,venue,kind,**values):
    return dict(source_scope=scope,season=season,week=week,target=target,role=role or "Unknown",period=period,
                venue=venue,kind=kind,**values)


def board_rows(src,scope,edition,rev):
    games={str(g["id"]):g for g in src["games"]}
    for p in src["players"]:
        event=str(p.get("game_id"))
        common=dict(player=str(p.get("id")),event=event,team=p.get("team"),opponent=p.get("opp"),revision=rev,
                    board_time=src.get("generated_at") or src.get("saved_at"),kickoff=games.get(event,{}).get("kickoff"))
        if edition=="stat file":
            for k,line in (p.get("lines") or {}).items():
                if type(line) not in (int,float): continue
                yield stub(scope,src["season"],src["week"],k,p.get("pos"),"player_game","Unattributed","partial",
                           line=line,clock="later outcome/stat edition",sides=[],**common)
        else:
            for x in p.get("props") or ():
                if type(x.get("line")) not in (int,float):continue
                code=x.get("line_from")
                if code not in VENUES:raise ValueError(f"Unreviewed primary book label {code!r}")
                venue=VENUES[code]
                kind="internal" if venue=="Website House" else "partial" if venue=="Unattributed" or edition=="later" else edition
                yield stub(scope,src["season"],src["week"],x.get("key"),p.get("pos"),x.get("period") or "player_game",
                           venue,kind,line=x["line"],clock=edition,sides=[],native_board_point=x.get("adj"),
                           **common)


def normalized(root):
    labels={r["offer_id"]:r for r in gz_records(root/"section77/intake/labels.ndjson.gz")}
    latest={r["case_id"]:r for r in gz_records(locked(root,"grades"))}
    for key,r in latest.items():
        if labels[key]["actual"]!=r["actual"] or labels[key]["state"]!=r["source_state"]:
            raise ValueError("Current statistical grade differs from original retained projection")
    seen=set()
    forecasts=set()
    for r in gz_records(locked(root,"residual")):
        if r["laws"].get("s79-local-residual-half-v1", [None])[0] is not None:
            forecasts.add(r["case_id"])
    for r in gz_records(root/"section77/intake/offers.ndjson.gz"):
        key=r["offer_id"]
        if key in seen:raise ValueError("Duplicate Section 77 original edition and term")
        seen.add(key);grade=labels[key]
        sides=[s for s in ("over","under") if r[s+"_price"] is not None]
        kind="recovered" if r["slate_clock_qualified"] else "partial"
        if kind=="recovered" and not (r["source_commit_at"]<=r["cutoff"]<r["kickoff"]):raise ValueError("Unestablished historical board cutoff")
        yield stub("Section 77 "+r["edition"],r["season"],r["week"],r["category"],r["role"],r["period"],VENUES[r["book"]],kind,
                   offer_id=key,original_model=r["original_model"],player=r["gsis"] or r["player"],provider_player=r["player"],
                   event=r["event"],game=r["game"],line=r["line"],sides=sides,team=r["team"],opponent=r["opponent"],
                   revision=r["source_revision"],source_sha256=r["source_board_sha256"],board_time=r["issued_at"],
                   quote_time=r["quote_at"],commit_time=r["source_commit_at"],archive_time=r["archive_at"],kickoff=r["kickoff"],
                   score_point=r["literal_provider"] if kind=="recovered" else None,law=key in forecasts,
                   actual=grade["actual"],outcome_state=grade["state"],venue_settlement=grade["venue_disposition"],
                   action=grade["verified_venue_action"])
    if seen!=set(labels):raise ValueError("Historical grade identity mismatch")


def expanded(root):
    masks=read(root/SCOPE/"qualified-thresholds.json")
    issues=read(root/"ranking-supplement/period-eval/market-issue-private.json.gz")["rows"]
    periods={r["source"]["market_id"]:r for r in issues}
    largest={}
    for r in gz_records(root/"ranking-supplement/extremes/w13-offer-laws.ndjson.gz"):
        if r["state"]=="matched original":
            k=(r["event"],r["player"],r["role"],r["threshold"])
            if k in largest:raise ValueError("Duplicate native Sleeper threshold")
            largest[k]=r
    for r in masks:
        ident=r["market_id"]
        issue=periods.get(ident)
        own=largest.get((r["game"],r["gsis"],r["role"],r["threshold"])) if r["source"]=="Sleeper" else None
        laws=(issue["forecasts"] if issue else own["forecasts"] if own else {}) or {}
        forecast=any((v.get("p") is not None if issue else v.get("given_catch") is not None) for v in laws.values() if isinstance(v,dict) and v.get("donor_rows",1)>0)
        if issue:forecast=any(v.get("p") is not None for m,v in laws.items() if m!="neutral" and isinstance(v,dict))
        if r["observed_utc"]>=r["kickoff"]:raise ValueError("Late W13 market")
        yield stub("W13 expanded witnessed native terms",r["season"],r["week"],r["category"],r["role"],r["period"],
                   VENUES[r["source"]],"witnessed",offer_id=ident,event=r["event"],game=r["game"],player=r["gsis"],
                   team=r["team"],opponent=r["opponent"],line=r["threshold"],variant=r["kind"],comparator=r["comparator"],
                   sides=r["offered_sides"],observed=r["observed_utc"],quote_time=r["source_update_utc"],kickoff=r["kickoff"],
                   source_sha256=r["source_body_sha256"],law=forecast,
                   scope_note="Exact conclusion about availability at witnessed receipt. Prior separately identified graders own terminal updates.")


def fixed_cases(root):
    for src in ("period-eval/period-eval-cases.ndjson.gz","extremes/case-laws.ndjson.gz"):
        for r in gz_records(root/"ranking-supplement"/src):
            name={"rb_first_five":"first_five_qualified","receiver_longest":"longest_reception","rb_rush":"rush_yd",
                  "qb_pass":"pass_yd","team_rush":"team_rush_yd","team_pass":"team_pass_yd","team_first_five":"team_first_five"}[r["target"]]
            yield stub("Ranking supplement "+src.split("/")[0],r["season"],r["week"],name,r["role"],r.get("period","FULL"),
                       "Research statistical target","fixed",player=r["player"],event=r["event"],team=r["team"],opponent=r["opponent"],
                       actual=r.get("actual"),research_threshold=r.get("threshold"),individual_venue_quote=False,
                       fixed_source_target=r["target"],forecasts_saved=any(bool(v) for v in r["forecasts"].values()))


def census(root):
    """Actual player-game denominators only. Unobserved credit and denominator-limited ratios stay unknown."""
    for year in (2025,2026):
        data=read(root/f"ranking-supplement/{year}/inputs.json.gz")
        for r in data["period_player_games"]:
            if r["appearance"]!="Positive offensive participation":continue
            actuals=dict(r["periods"]["FULL"])
            for key in ("first_five_count","first_five_qualified","first_five_partial","longest_reception","longest_completion","longest_rush",
                        "halves_100","rush_ypc","rec_ypr","rec_ypt","pass_ypa","pass_ypc","pass_td_rate","interception_rate","passer_rating","completion_pct"):
                actuals[key]=r.get(key)
            actuals["rush_rec_yd"]=sum(actuals[k] for k in ("rush_yd","rec_yd")) if all(actuals.get(k) is not None for k in ("rush_yd","rec_yd")) else None
            yield dict(season=year,week=r["week"],player=r["gsis_id"],team=r["team"],opponent=r["opponent"],event=r["event"],
                       role=r["position"],full=actuals)
        for r in data["period_team_games"]:
            yield dict(season=year,week=r["week"],team=r["team"],opponent=r["opponent"],event=r["event"],role="Team",
                       full={"punts":r["periods"]["FULL"].get("punts") if r["qualified"].get("punts") else None})


def extract(evidence,out):
    """Save compact source-field projections for offline replay without republishing provider bodies."""
    out.mkdir(parents=True,exist_ok=True)
    for path in ("section81a/scoring/statistical-edition-1.ndjson.gz","section81a/expanded/credited-games.json.gz"):
        cached=out/Path(path).name
        if not cached.exists():
            copyfile(evidence/path,cached)

    receipts={}
    def checked(rel,expected):
        path=evidence/rel
        h=digest(path)
        if h!=expected:raise ValueError("Changed archive "+str(rel))
        receipts[str(rel)]={"sha256":h,"bytes":path.stat().st_size}
        return path
    for path,h in PINS.items():checked(path,h)
    grades=locked(evidence,"grades")
    receipts[str(grades.relative_to(evidence))]={"sha256":digest(grades),"bytes":grades.stat().st_size}
    residual=locked(evidence,"residual")
    receipts[str(residual.relative_to(evidence))]={"sha256":digest(residual),"bytes":residual.stat().st_size}
    history=read(ROOT/"reports/ranking-supplement/market-history.json")
    group={r["name"]:r for r in history["source_groups"] if r["name"]!="witnessed current issue/week.json"}
    scope_paths={}
    for o in history["owner_source_bindings"]:
        path=checked(f"{SCOPE}/bodies/"+o["name"],o["sha256"])
        scope_paths[o["name"]]=path
    def source_rows():
        yield from normalized(evidence)
        yield from expanded(evidence)
        for edition,w,board,meta in boards(evidence):
            if edition!="original_preslate":continue
            scope=f"Website native primary board {edition}"
            receipts[f"original-preslate/W{w:02}"]={k:meta[k] for k in ("revision","blob","sha256","issued_at","source_commit_at","cutoff")}
            yield from board_rows(board,scope,"recovered",meta["revision"])
        for family,ed,prefix in (("historical weekly","stat file","weeks"),("saved Website weekly archive","later","archive")):
            for name,report in group.items():
                if not name.startswith(family+"/"):continue
                p=checked(f"audit3/website/output/data/{prefix}/"+name.split("/")[-1],report["sha256"])
                yield from board_rows(read(p),family,ed,report["revision"])
        for g in history["source_groups"]:
            if g["name"]=="witnessed current issue/week.json":
                rev=g["revision"]
                path="audit3/website/output/data/week.json" if rev=="c218236cc3a5ddeeb449828f11ea382caa35db1e" else f"upstream/{rev}/output/data/week.json"
                p=checked(path,g["sha256"])
                yield from board_rows(read(p),"W13 frozen Website board "+rev[:12],"witnessed",rev)
            if g["name"].startswith("saved W13 archive/"):
                p=checked(f"{SCOPE}/bodies/"+g["name"].split("/")[-1],g["sha256"])
                yield from board_rows(read(p),"W13 later Website archive","later",g["revision"])
        h1=group["Website seven H1 source references"]
        hpath=checked("audit3/package-stage/inputs/probability/26bc41c5fa47b143da47fb4964ff52662fc7455f/reports/probability-first-website-v1/H1_WEBSITE_REFERENCE.json.gz",h1["sha256"])
        for slate in read(hpath):
            for r in slate["offers"]:
                yield stub("Website H1 reference overlapping native board",2026,slate["week"],r["category"],r["position"],r["period"],
                           VENUES[r["book"]],"recovered",player=r["player"],event=r["game"],line=r["line"],team=r["team"],opponent=r["opponent"],
                           revision=slate["source"]["revision"],source_sha256=slate["source"]["sha256"],board_time=slate["decision_at"],sides=[])
        prior={}
        method_rows=Counter()
        for name,p in sorted(scope_paths.items()):
            if not name.startswith("C_artifacts"):continue
            for r in read(p):
                key=r["offer_id"]
                native=(r["game_id"],r["player_id"],r["category"],r["line"],r["venue"],r["product"],r["actual"])
                if key in prior and tuple(prior[key]["native"])!=native:raise ValueError("Divergent C-native offer or outcome")
                if r["venue"] not in VENUES:raise ValueError("Unreviewed native venue")
                obj=prior.setdefault(key,dict(native=native,row=stub("C native offer editions",r["season"],r["week"],r["category"],r["position"],
                    r.get("period") or "full game (C registered)",VENUES[r["venue"]],"partial",offer_id=key,player=r["player_id"],event=r["game_id"],
                    team=r["team"],opponent=r["opponent_team"],product=r["product"],line=r["line"],decision_time=r["decision_UTC"],
                    native_evidence=r["evidence_tier"],variant=r["line_tier"],native_action=r["settlement"],actual=r["actual"],
                    native_appearance=r["appearance"],sides=[],source_editions=[])))
                if name not in obj["row"]["source_editions"]:obj["row"]["source_editions"].append(name)
                method_rows[key]+=1
        for key,x in sorted(prior.items()):yield dict(x["row"],native_method_rows=method_rows[key])
        yield from fixed_cases(evidence)
    put(out/"native-terms.ndjson.gz",source_rows(),immutable=True)
    put(out/"positive-use-census.ndjson.gz",census(evidence),immutable=True)
    (out/"reopened.json").write_bytes(encode(dict(schema="s81a-market-inputs/1",files=receipts,
        previous_bodies=history["owner_source_bindings"],derived={n:digest(out/n) for n in ("native-terms.ndjson.gz","positive-use-census.ndjson.gz")})))
