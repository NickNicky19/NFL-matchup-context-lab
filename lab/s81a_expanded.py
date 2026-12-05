"""Reconcile event-credited maxima, first-five carries and individual versus team punts."""
from collections import Counter, defaultdict
import argparse
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path

from .expanded_controls_sources import opportunities
from .rs_period_ranks_roles import correct_roles
from .reproduce_rates import team_code
from .s81a_expanded_scores import report

ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "reports/section81a/expanded-registration.json"
TARGETS = {"QB": ("longest_completion", "longest_rush"), "RB": ("longest_rush", "longest_reception", "first_five"), "WR": ("longest_reception",), "TE": ("longest_reception",)}


def enc(x):
    return (json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def table(path):
    with gzip.open(path, "rt", newline="") as f:
        yield from csv.DictReader(f)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def credits(ledger, r, target):
    field = "longest_rush" if target == "first_five" else target
    seq = sorted(ledger[r["event"],r["team"],r["gsis_id"]][field])
    if target == "first_five":
        top = seq[:5]
        partial = sum(v for _,_,v in top)
        value = partial if len(top)==5 else None
        if value != r["first_five_qualified"] or [p for _,p,_ in top] != r["carry_sequence"][:5]:
            raise ValueError("first-five carry identity mismatch")
        return value, len(seq), [[p,v] for _,p,v in top], partial
    value = max((v for _,_,v in seq), default=None)
    top = [(p,v) for _,p,v in seq if v == value]
    count_field = {"longest_rush":"rush_att","longest_reception":"rec","longest_completion":"pass_cmp"}[field]
    count = r["periods"]["FULL"].get(count_field,0)
    if count != len(seq) or (target in r and value != r[target]) or (field+"_plays" in r and sorted(p for p,_ in top) != sorted(r[field+"_plays"])):
        raise ValueError("credited maximum or attaining play mismatch")
    return value,len(seq),top,None


def punter_rows(s, assets, season, lock):
    def rows(pattern):
        file = assets / pattern.replace("YEAR", str(season))
        lock[file.name] = digest(file)
        return table(file)
    by_game = {(r["event"],r["team"]):r for r in s["period_team_games"]}
    official = defaultdict(list)
    blocked = Counter()
    for g,play,_,_,owners in s["period_credit_plays"]:
        for team,person,st in owners:
            if st.get("punts"):
                if st["punts"]!=1: raise ValueError("ambiguous official punt")
                official[g,team].append((play,person))
            blocked[g,team]+=st.get("punts_blocked",0)
    crosswalk = defaultdict(set)
    for r in rows("roster_weekly_YEAR.csv.gz"):
        if r["game_type"]=="REG" and r["pfr_id"] and r["gsis_id"]:
            crosswalk[int(r["week"]),team_code(r["team"]),r["pfr_id"]].add(r["gsis_id"])
    snaps = defaultdict(set)
    for r in rows("snap_counts_YEAR.csv.gz"):
        game,t = r["game_id"],team_code(r["team"])
        if (game,t) in by_game and r["position"]=="P" and int(r["st_snaps"] or 0)>0:
            ids=crosswalk[int(r["week"]),t,r["pfr_player_id"]]
            snaps[game,t].add(next(iter(ids)) if len(ids)==1 else "unresolved:"+r["pfr_player_id"])
    pbp = {}
    for r in rows("play_by_play_YEAR.csv.gz"):
        if (r["game_id"],team_code(r["posteam"])) in by_game and r["punt_attempt"]=="1":
            k=(r["game_id"],int(float(r["play_id"])))
            if k in pbp: raise ValueError("duplicate punt play")
            pbp[k] = (r["punter_player_id"],r["punt_blocked"]=="1",r["play_type"]=="no_play")
    out=[]; coverage=Counter()
    for (g,t),r in sorted(by_game.items()):
        plays=official[g,t]
        if not r["qualified"].get("punts"):
            raise ValueError("unqualified team punt population")
        count=r["periods"]["FULL"].get("punts",0)
        if count != len(plays): raise ValueError("team total mismatch")
        complete=all(person and pbp.get((g,p),(None,))[0]==person for p,person in plays)
        coverage["team_games"]+=1;coverage["fully_punter_identity_matched_team_games"]+=complete
        coverage["official_punts"]+=count;coverage["blocked_separate_stat_credits"]+=blocked[g,t]
        coverage["official_punts_with_matching_pbp_punter"]+=sum(pbp.get((g,p),(None,))[0]==person and bool(person) for p,person in plays)
        coverage["official_punts_with_pbp_block_flag"]+=sum(pbp.get((g,p),(None,False))[1] for p,_ in plays)
        base=dict(season=season,week=r["week"],event=g,team=t,opponent=r["opponent"])
        out.append(dict(**base,person=t,position="TEAM",target="team_punts",state="known",value=count,opportunities=count,plays=[[p,1] for p,_ in plays],partial=None))
        for person in sorted(snaps[g,t] | {pid for _,pid in plays if pid}):
            pplays=[(p,1) for p,pid in plays if pid==person]
            named=person in snaps[g,t]
            known=complete and not person.startswith("unresolved:")
            out.append(dict(**base,person=person,position="P" if named else "OTHER_CREDITED",
                            target="named_punts",state="known" if known else "missing",value=len(pplays) if known else None,
                            opportunities=len(pplays),plays=pplays,partial=None))
    return out,dict(coverage)


def extract(supp, assets, destination):
    reg=json.loads(REG.read_bytes()); cases=[]; locks={}; diagnostics={}
    for year in (2025,2026):
        src=supp/str(year)/"inputs.json.gz"
        if digest(src)!=reg["sources"][str(year)]:raise ValueError("different ranking cohort")
        inp=correct_roles(json.loads(gzip.decompress(src.read_bytes())),season=year)
        indexed=opportunities(inp["period_credit_plays"]); lock={"ranking-inputs":digest(src)}
        for r in inp["period_player_games"]:
            for target in TARGETS.get(r["position"],()):
                v,n,plays,partial=credits(indexed,r,target)
                cases.append(dict(season=year,week=r["week"],event=r["event"],person=r["gsis_id"],team=r["team"],opponent=r["opponent"],
                                  position=r["position"],target=target,state="known" if v is not None else "incomplete" if target=="first_five" else "undefined",
                                  value=v,opportunities=n,plays=plays,partial=partial))
        punts,counts=punter_rows(inp,assets/str(year),year,lock)
        cases.extend(punts);locks[str(year)]=lock;diagnostics[str(year)]=counts
    cases.sort(key=lambda r:(r["season"],r["week"],r["event"],r["team"],r["person"],r["target"]))
    ids={(r["season"],r["event"],r["team"],r["person"],r["target"]) for r in cases}
    if len(ids)!=len(cases):raise ValueError("duplicate case identity")
    obj=dict(cases=cases,locks=locks,punts=diagnostics)
    destination.mkdir(parents=True,exist_ok=True)
    (destination/"credited-games.json.gz").write_bytes(gzip.compress(enc(obj),mtime=0))


def main():
    p=argparse.ArgumentParser(__doc__);p.add_argument("private",type=Path);p.add_argument("output",type=Path)
    p.add_argument("--extract",type=Path);p.add_argument("--assets",type=Path);p.add_argument("--forecasts-out",type=Path)
    a=p.parse_args()
    if a.extract:extract(a.extract,a.assets,a.private)
    f=a.private/"credited-games.json.gz";data=json.loads(gzip.decompress(f.read_bytes()));forecasts=[];out=report(data["cases"],forecasts)
    frozen=gzip.compress(b"".join(enc(row) for row in forecasts),mtime=0)
    out["statistical_forecasts_sha256"]=sha256(frozen).hexdigest()
    out["statistical_forecasts"]=len(forecasts)
    if a.forecasts_out: a.forecasts_out.write_bytes(frozen)
    out.update(schema="s81a-credited-expanded-statistics/1",source_locks=data["locks"],punter_credit_audit=data["punts"],case_capsule_sha256=digest(f),registration_sha256=digest(REG))
    a.output.write_bytes(enc(out))


if __name__=="__main__":
    main()
