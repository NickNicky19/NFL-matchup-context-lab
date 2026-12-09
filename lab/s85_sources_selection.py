"""Second calculation of all sealed selection totals and original top-list identity against recipient evidence."""
from argparse import ArgumentParser
from collections import Counter,defaultdict
from decimal import Decimal
import csv
import gzip
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

from .peer_identity import team
from .s85_sources import WEEKLY_FIELDS, gamebook, final_rows, recipient, require
from .selection_policy import encoded


def verify(sources, freeze, labels, report):
    recipient(sources/"NFL_SUNDAY_PRIVATE_GRADE_REVIEW_20261207.zip")
    with ZipFile(sources/"NFL_SUNDAY_PRIVATE_GRADE_REVIEW_20261207.zip") as original:
        sunday=json.loads(original.read("grades/original_website_dec2.json"))["private_rows"]
    with ZipFile(freeze) as original:
        p=json.loads(original.read("private/memberships.json"))
        board=json.loads(original.read("private/board.json"))
        seal=json.loads(original.read("receipts/freeze.json"))
    score=json.loads(report.read_bytes())
    codes=json.loads(gzip.decompress(labels.read_bytes()))
    require(codes["packet_sha256"]==seal["private_packet_sha256"]==score["seal_sha256"],"Case-set identity mismatch")
    expected={c["id"]:c for c in p["cases"] if c["book"]}
    require(expected.keys()==codes["terms"].keys(),"Missing term or unexpected term")
    keyed={}; positions=0; components=defaultdict(Counter)
    for n, (observed,issue) in enumerate(zip(score["lists"],p["lists"],strict=True)):
        members=issue["members"]
        h=hashlib.sha256(encoded(members)).hexdigest()
        require(h==observed["membership_sha256"]==seal["memberships"][n]["ordered_membership_sha256"],"Reordered membership")
        key=issue["arm"],issue["selector"],issue["side"]
        require(key==(observed["method"],observed["stage"],observed["side"]),"Mismatched method/side")
        keyed[key]=[expected[m["id"]] for m in members]
        values=Counter()
        for m in members:
            i=m["id"]; row=expected[i]; fact=codes["terms"][i]; v=fact["actual"]
            if v is None:
                k={"statistical DNP":"dnp","did not play":"did_not_play"}.get(fact["state"],"unknown")
            elif v==row["line"]: k="push"
            else:
                side="over" if v>row["line"] else "under"
                k="wins" if side==issue["side"] else "losses"
            subgroup=components[key+(row["category"],)]
            subgroup[k]+=1;subgroup["filled"]+=1;subgroup["verified_zeros"]+=v==0
            values[k]+=1
            values["verified_zeros"]+=v==0
        require(all(values[k]==observed[k] for k in ("wins","losses","dnp","unknown","did_not_play","push","verified_zeros")),"Outcome tally mismatch")
        nslots=issue["capacity"];dec=values["wins"]+values["losses"]
        require(observed["filled"]==len(members) and observed["requested"]==nslots and observed["decided"]==dec and
                observed["unfilled"]==(nslots-len(members) if nslots is not None else None) and
                observed["all_hit"]==(values["wins"]==nslots if nslots is not None else None) and
                observed["wins_per_slot"]==(values["wins"]/nslots if nslots else None) and
                observed["decided_accuracy"]==(values["wins"]/dec if dec else None),"Slot/prefix or denominator mismatch")
        positions+=len(members)
    for row in score["mixed_list_composition"]:
        loc=(row["method"],row["stage"],row["side"],row["category"])
        count=components[loc]
        require(row["requested"] is None and all(row[k]==count[k] for k in
                ("filled","wins","losses","dnp","unknown","did_not_play","push","verified_zeros")), "Category allocation differs")
    completed=0; pending=0; final_states=Counter()
    monday_rows=final_rows(gamebook(sources/"gamebooks/2026_13_DAL_SEA/gamebook.pdf")[0])
    names={"Jaxon Smith-Njigba":(1,"J.Smith-Njigba"),"Dak Prescott":(0,"D.Prescott"),"Javonte Williams":(0,"J.Williams")}
    for r in sunday:
        case=keyed["original","top12",r["side"]][r["rank"]-1]
        require((case["book"],case["player_id"],case["event"],case["category"],case["line"],team(case["team"]),team(case["opponent"]))==
                (r["book"],r["player_id"],r["game_id"],r["category"],r["line"],team(r["team"]),team(r["opponent"])),"Dec 2 original identity mismatch")
        fact=codes["terms"][case["id"]]
        if r["statistical_grade"]=="PENDING_MONDAY":
            pend_side,name=names[r["player"]]
            v,=[values[case["category"]] for side,group,abbr,values in monday_rows
                if side==pend_side and abbr==name and case["category"] in values]
            require(v==fact["actual"],"Monday official final differs")
            pending+=1
            final_states["win" if (r["side"]=="over")== (v>r["line"]) else "loss"]+=1
        else:
            require(r["actual"]==fact["actual"],"Sunday actual changed")
            if r["actual"] is None:require(fact["state"]=="statistical DNP" and "DNP" in r["statistical_grade"],"DNP missing")
            elif r["actual"]!=r["line"]:
                require(r["statistical_grade"]==("WIN" if (r["side"]=="over")==(r["actual"]>r["line"]) else "LOSS"),"Changed Sunday direction")
            completed+=1
    require(len(sunday)==24 and pending==3 and len(keyed)==34,"Scope changed")
    # Different implementation and linkage than the Website player-id lookup: native same-week roster
    # Sleeper ID -> GSIS ID, then exact official event/team/opponent weekly statistical record.
    def rows(name):
        paths=list((sources/"asset-cache").glob("*/"+name+".csv.gz"))
        require(len(paths)==1,"Ambiguous source edition")
        with gzip.open(paths[0],"rt") as f: yield from csv.DictReader(f)
    game_ids={str(x["espn"]):x["game_id"] for x in rows("games") if x["game_id"].startswith("2026_13_")}
    ids=defaultdict(set)
    for x in rows("roster_weekly_2026"):
        if (x["week"],x["season"],x["game_type"])==("13","2026","REG") and x["sleeper_id"]:
            ids[team(x["team"]),x["sleeper_id"]].add(x["gsis_id"])
    weekly={(r["game_id"],team(r["team"]),team(r["opponent_team"]),r["player_id"]):r
            for r in rows("stats_player_week_2026") if r["game_id"] in set(game_ids.values()) and r["player_id"]}
    rosters={}
    for r in rows("roster_weekly_2026"):
        if (r["season"],r["week"],r["game_type"])==("2026","13","REG") and r["espn_id"]:
            rosters.setdefault((team(r["team"]),r["espn_id"]),[]).append(r)
    full = json.loads(gzip.decompress((sources/"prepared.json.gz").read_bytes()))
    appearances={(row["event"],team(row["team"]),row["gsis_id"]):row for row in full["period_player_games"]}
    pdf_body={eid:gamebook(sources/"gamebooks"/eid/"gamebook.pdf")[0] for eid in (
        "2026_13_DAL_SEA","2026_13_BUF_NE","2026_13_CAR_MIN","2026_13_MIA_DEN","2026_13_KC_LA")}
    require(len(final_rows(pdf_body["2026_13_DAL_SEA"]))>0,"Missing Monday final statistics")
    names_inactive={"00-0041512":("2026_13_DAL_SEA","SEA","RB 8 J.Price"),
                    "00-0039901":("2026_13_BUF_NE","BUF","WR 0 K.Coleman"),
                    "00-0040506":("2026_13_CAR_MIN","MIN","WR 4 M.Price")}
    checks=Counter(); discrep=[]
    for c in expected.values():
        names=ids[team(c["team"]),c["player_id"]]
        k=c["category"]
        cols=("rush_yd","rec_yd") if k=="rush_rec_yd" else (k,)
        used_espn=False
        if not names:
            board_player=board["players"][c["source_indexes"][0]]
            espn=rosters.get((team(c["team"]),str(board_player.get("espn_id"))),[])
            if len(espn)==1 and espn[0]["position"]==c["position"] and espn[0]["full_name"]==board_player["name"]:
                names={espn[0]["gsis_id"]}; used_espn=True
        if len(names)!=1 or any(col not in WEEKLY_FIELDS for col in cols):
            checks["outside_unique_weekly_join"]+=1
            continue
        box=weekly.get((game_ids[c["event"]],team(c["team"]),team(c["opponent"]),next(iter(names))))
        if box is None or any(not box[WEEKLY_FIELDS[col]] for col in cols):
            gsis=next(iter(names));eid=game_ids[c["event"]]
            if gsis in names_inactive:
                ge,cl,token=names_inactive[gsis]
                require((ge,cl)==(eid,team(c["team"])) and
                        token in pdf_body[eid].split("Not Active",1)[1].split("Field Goals",1)[0] and
                        codes["terms"][c["id"]]["state"]=="statistical DNP","Official inactive mismatch")
                checks["explicit_gamebook_inactives"]+=1
            elif gsis=="00-0034348":
                require(eid=="2026_13_MIA_DEN" and team(c["team"])=="DEN" and c["position"]=="WR" and
                        c["category"] in {"rec","rec_yd"} and "C.Sutton" in pdf_body[eid] and
                        appearances[eid,"DEN",gsis]["offense_snaps"]==39 and
                        appearances[eid,"DEN",gsis]["periods"]["FULL"][c["category"]]==0==codes["terms"][c["id"]]["actual"],
                        "Sutton zero qualification differs")
                checks["positive_participation_reconciled_zero"]+=1
            else: checks["no_explicit_weekly_player_credit"]+=1
            continue
        v=sum(int(box[WEEKLY_FIELDS[col]]) for col in cols)
        val=codes["terms"][c["id"]]["actual"]
        if val is None:
            checks["weekly_credit_outside_original_qualification"]+=1
        elif v==val: checks["weekly_espn_id_matches" if used_espn else "weekly_sleeper_id_matches"]+=1
        else:
            checks["disagreements"]+=1
            discrep.append(dict(id=c["id"],game=c["event"],category=k,filled=val,weekly=v))
    all_group,=[g for g in score["adjustment"] if g["group"]=="all" and g["value"]=="all"]
    n=Counter()
    numerical=set(WEEKLY_FIELDS)|{"rush_rec_yd"}
    for c in p["cases"]:
        if not c["primary"] or c["category"] not in numerical: continue
        raw=c["arms"]["none"]; full=c["arms"]["full"]
        if None in (raw["point"],full["point"]):continue
        f=codes["terms"][c["id"]]
        n["offers"]+=1
        if f["actual"] is None:n[f["state"]]+=1;continue
        n["known"]+=1
        actual=Decimal(str(f["actual"])); dr=abs(Decimal(str(raw["point"]))-actual);df=abs(Decimal(str(full["point"]))-actual)
        n["nearer" if df<dr else ("further" if df>dr else "same_error")]+=1
        if actual==Decimal(str(c["line"])):n["actual_equal"]+=1;continue
        side="over" if actual>Decimal(str(c["line"])) else "under"
        n["raw_correct"]+=side==raw["strict"];n["full_correct"]+=side==full["strict"]
        n["changed_direction"]+=raw["strict"]!=full["strict"]
        n["gained_correct"]+=side!=raw["strict"] and side==full["strict"]
        n["lost_correct"]+=side==raw["strict"] and side!=full["strict"]
    require(all(n[k]==all_group.get(k,0) for k in n),"Movement attribution does not reproduce")
    return dict(schema="section85-independent-selection-check/1",sealed_packet_sha256=seal["private_packet_sha256"],
                original_dec2_boards=1,ranked_lists_and_ordinary_populations=len(keyed),scored_positions_including_overlap=positions,
                total_distinct_terms=len(expected),category_composition_rows=len(score["mixed_list_composition"]),
                decimal_movement_attribution=dict(n),dec2_original_top12_members_confirmed=len(sunday),
                independently_reconciled_sunday_final_or_inactive=completed,independently_read_monday_finals=pending,
                monday_dec2_membership_dispositions=dict(final_states),distinct_offer_weekly_credit_check=dict(checks),
                reviewed_summary_sha256=hashlib.sha256(report.read_bytes()).hexdigest(),
                scope="Recounted all memberships and denominators from original sealed identities and retained classifications. Both original Top 12 orders, 21 Sunday classifications and three Monday final cells verified separately. Rechecked available weekly explicit numeric credits under a native ID join. This producer check does not add independently graded weeks or venue settlement."),discrep


if __name__=="__main__":
    ap=ArgumentParser(description=__doc__)
    for key in ("sources","freeze","labels","score","output","private"): ap.add_argument(key,type=Path)
    a=ap.parse_args()
    report,disagreements=verify(a.sources,a.freeze,a.labels,a.score)
    a.output.write_bytes(encoded(report));a.private.write_bytes(encoded(disagreements))
