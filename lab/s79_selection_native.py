"""Independent, version-bound reconstruction of the original Website producer order."""
import argparse
import ast
from collections import Counter, defaultdict
import gzip
from hashlib import sha1, sha256
import json
from pathlib import Path

from .s77_windows import ROOT, digest, gz_records, put
from .s79_selection import CAPS, WEEKS, LockedSources, write
from .s79_selection_scores import GRADES, outcome
from .selection_policy import MIN_PPR, PICK_LIMITS, UNAVAILABLE

SOURCE_REPO = "https://github.com/NickNicky19/nicks-expert-nfl-picks"
ARMS = ("issued-full","source-unadjusted","literal-provider","half-classic")


def blob(raw):
    return sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()


def minimize(out, archive, original):
    src = LockedSources(archive)
    index = {(r["week"], r["event"],r["player"],r["category"],r["book"],r["line"]):r
             for r in src.rows("input/section77/retained/windows/offer-index.ndjson.gz")
             if r["edition"]=="original_preslate" and r["primary"]}
    pins = {r["week"]:r for r in json.loads((ROOT/"reports/section77/intake.json").read_bytes())["sources"]
            if r["edition"]=="original_preslate"}
    normalized = []
    metas = []
    for week in WEEKS:
        p = (original/"section77/week5/5.json.gz" if week==5 else
             original/f"ranking-supplement/extremes/provider-boards/{week}.json.gz")
        raw = gzip.decompress(p.read_bytes())
        b = json.loads(raw)
        pin = pins[week]
        if blob(raw)!=pin["blob"] or sha256(raw).hexdigest()!=pin["sha256"] or b["generated_at"]!=pin["issued_at"]:
            raise ValueError("Native origin changed")
        files={}
        for name in ("build","scoring","matchup"):
            content = (out/"engines"/f"w{week}-{name}.py").read_bytes()
            files[name]=dict(git_blob=blob(content),sha256=sha256(content).hexdigest(),
                 url=SOURCE_REPO+f"/blob/{pin['revision']}/pull/{name}.py")
            tree=ast.parse(content)
            if name=="scoring":
                assignments = {t.targets[0].id:ast.literal_eval(t.value) for t in tree.body
                        if isinstance(t,ast.Assign) and isinstance(t.targets[0],ast.Name)
                        and t.targets[0].id in ("CATEGORIES","PICKABLE")}
                if set(PICK_LIMITS)!=assignments["PICKABLE"]:
                    raise ValueError("Different historical category set")
                definitions = assignments["CATEGORIES"]
            if name=="build":
                constants = {t.targets[0].id:ast.literal_eval(t.value) for t in tree.body
                        if isinstance(t,ast.Assign) and isinstance(t.targets[0],ast.Name)
                        and t.targets[0].id in ("TOP_N","MIN_PICK_SCORE","PICK_MIN_SNAP_SHARE","PICK_MIN_PROJ_PPR","PICK_PROJ_RANGE","UNAVAILABLE")}
                if constants!={"TOP_N":12,"MIN_PICK_SCORE":.35,"PICK_MIN_SNAP_SHARE":.5,"PICK_MIN_PROJ_PPR":MIN_PPR,
                               "PICK_PROJ_RANGE":(.4,2.5),"UNAVAILABLE":UNAVAILABLE}:
                    raise ValueError("Different eligibility contract")
                files[name]["functions"]={n.name:sha256(ast.get_source_segment(content.decode(),n).encode()).hexdigest()
                    for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ("player_props","apply_book","pick_candidates","build_picks")}
        original_order={}
        for side,picks in b["picks"].items():
            original_order[side]=[]
            for rank,r in enumerate(picks,1):
                key=week,str(r["game_id"]),str(r["player_id"]),r["key"],r["line_from"],r["line"]
                case=index[key]
                if (case["website_rank"],case["website_side"],case["website_score"])!=(rank,side,r["score"]):
                    raise ValueError("Original order and historical offer disagree")
                original_order[side].append(case["case_id"])
        for j, player in enumerate(b["players"]):
            for k, prop in enumerate(player["props"]):
                cat=prop["key"]
                if cat not in PICK_LIMITS or prop.get("line_from") not in ("dk","sleeper"):
                    continue
                key=week,str(player["game_id"]),str(player["id"]),cat,prop["line_from"],prop["line"]
                case=index.get(key,{})
                d=definitions[cat]
                if (d["scale"],d["min_pick"])!=PICK_LIMITS[cat] or d["lean"]!=b["categories"][cat]["lean"]:
                    raise ValueError("Historical source scaling or margin changed")
                normalized.append(dict(week=week,case_id=case.get("case_id"),event=key[1],player=key[2],category=cat,
                    player_index=j,prop_index=k,line=prop["line"],book=prop["line_from"],scale=d["scale"],min_line=d["min_pick"],
                    lean_margin=d["lean"],source_lean=prop["lean"],raw=prop["proj"],literal=case.get("literal_provider"),
                    half=case.get("half"),issued=prop["adj"],factor=prop.get("mf"),source_model=case.get("original_model"),
                    injury=player.get("injury"),snap_share=player.get("snap_share"),games_played=player["games_this_season"],
                    projected_ppr=player.get("proj_ppr"),position=player["pos"]))
        metas.append(dict(week=week,pin=pin,files=files,original_order=original_order,
                          original_totals={s:len(o) for s,o in original_order.items()}))
    write(out/"native-meta.json",dict(weeks=metas,input_rows=len(normalized),parent_files=src.used))
    put(out/"native-inputs.ndjson.gz", normalized,immutable=True)


def producer(rows, arm, gates):
    """Source compares an unrounded new score with the previous winner's stored TWO-decimal score."""
    best = defaultdict(dict)
    previous_tuple = None
    for r in rows:
        key = (r["player_index"],r["prop_index"])
        if previous_tuple is not None and key<=previous_tuple:
            raise ValueError("Native source order changed or duplicated")
        previous_tuple=key
        if r["injury"] in UNAVAILABLE or r["games_played"]<2 or (r["snap_share"] or 0)<.5:
            continue
        if (r["projected_ppr"] or 0)<MIN_PPR[r["position"]] or r["raw"] is None:
            continue
        if r["line"]<r["min_line"] or (r["line"]>0 and not .4<=r["raw"]/r["line"]<=2.5):
            continue
        gates["common_top_gate_terms"] += 1
        pt=r[{"issued-full":"issued","source-unadjusted":"raw","literal-provider":"literal","half-classic":"half"}[arm]]
        if pt is None:
            continue
        delta=pt-r["line"]
        side="over" if delta>r["lean_margin"] else "under" if delta < -r["lean_margin"] else None
        if arm=="issued-full" and side!=r["source_lean"]:
            raise ValueError("Original side and producer clause differ")
        if side is None:
            continue
        score=delta/r["scale"]
        if abs(score)<.35:
            continue
        gates["passed_side_and_score"] += 1
        player=(r["event"],r["player"])
        if player not in best[side] or abs(score)>abs(best[side][player][0]):
            best[side][player]=(round(score,2),r["case_id"])
    return {side:[cid for _,cid in sorted(best[side].values(),key=lambda x:-abs(x[0]))][:12]
            for side in ("over","under")}


def replay(out, public, archive):
    src=LockedSources(archive)
    data=defaultdict(list)
    for r in gz_records(out/"native-inputs.ndjson.gz"):
        data[r["week"]].append(r)
    meta=json.loads((out/"native-meta.json").read_bytes())
    orders=[]
    weeks=[]
    for w in meta["weeks"]:
        week=w["week"]
        for arm in ARMS:
            gates=Counter()
            ranked=producer(data[week],arm,gates)
            if arm=="issued-full" and ranked!=w["original_order"]:
                raise ValueError(f"Native order mismatch in W{week}")
            for side,members in ranked.items():
                orders.append(dict(method=arm,week=week,side=side,members=members))
            weeks.append(dict(method=arm,week=week,source_inputs=len(data[week]),**gates))
    put(out/"native-orders.ndjson.gz",orders,immutable=True)
    labels={r["case_id"]:r["statistical_side"] for r in src.rows("evidence/mixtures/grade-join.ndjson.gz")}
    totals=defaultdict(Counter)
    details=[]
    for r in orders:
        for cap in (1,2,3,4,5,6,10,12):
            picks=r["members"][:cap]
            marks=Counter(outcome(labels.get(cid,"unknown"),r["side"]) for cid in picks)
            sums={**{m:marks[m] for m in GRADES},"selected":len(picks),"slots":cap,"unfilled":cap-len(picks),
                  "all_hit":int(marks["wins"]==cap),"fully_graded":int(marks["wins"]+marks["losses"]==cap),
                  "out_of_frame":sum(x not in labels for x in picks),"lists":1}
            details.append(dict(week=r["week"],method=r["method"],side=r["side"],capacity=cap,**sums))
            for scope, keep in (("W5–12",True),("W6–12",r["week"]>=6),("W9–12",r["week"]>=9)):
                if keep:
                    totals[scope,r["method"],r["side"],cap].update(sums)
    write(public/"selection-native.json",dict(
        native_pre_game_orders_matched=len(WEEKS)*2,matched_slots=sum(sum(w["original_totals"].values()) for w in meta["weeks"]),
        source_references=[{k:x[k] for k in ("week","pin","files","original_totals")} for x in meta["weeks"]],
        evidence={"minimized_board_rows":digest(out/"native-inputs.ndjson.gz"),"native_orders":digest(out/"native-orders.ndjson.gz"),
                  "source_meta":digest(out/"native-meta.json"),"grade_join":src.used},preserved_grade_source="S78 final grade join",
        method="Run each archived candidate filter in source player/property iteration order. The within-player comparison uses a new unrounded score versus the stored rounded score. Across athletes, sort stably by absolute stored two-decimal score. All games in these boards were pre-kickoff; intragame carry-forward was inapplicable.",
        qualification="The retained native producer supports 12 selections per side. Category and mixed or 20-slot aggregate variants are reconstructions. Source-unadjusted applies archived prop.proj. Literal-provider additionally requires the specific retained underlying component match; every W5 exact offer has one here. The half arm requires the archived half reconstruction. A missing qualified half or literal point abstains.",
        gates=weeks, weekly=details, totals=[dict(window=k[0],method=k[1],side=k[2],capacity=k[3],**v) for k,v in sorted(totals.items())]))


if __name__=="__main__":
    parser=argparse.ArgumentParser(__doc__)
    parser.add_argument("--out", type=Path,required=True)
    parser.add_argument("--public", type=Path,required=True)
    parser.add_argument("--archive",type=Path,required=True)
    parser.add_argument("--original-evidence",type=Path,help="Optional extraction from exact original boards and pinned Website source. Omit for offline replay from minimized native inputs.")
    args=parser.parse_args()
    if args.original_evidence:
        minimize(args.out,args.archive,args.original_evidence)
    replay(args.out,args.public,args.archive)
