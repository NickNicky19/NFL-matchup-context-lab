"""Check original context cutoffs and later-week perturbations on real pinned NFL evidence."""
import argparse
from copy import deepcopy
from datetime import timedelta
import json
from pathlib import Path
import random

from . import origin_audit
from .context_snapshot import board_context, area_forecasts, events_for, summary_by_kind
from .environment import get_weather, PACKET_SHA
from .environment_io import REGISTRY
from .evaluate import instant
from .export import Snapshot
from .export_history import summarize_history
from .sources import PIN


def ranking_views(teams, weeklies, season, current_week):
    views = {}
    def collect(kind,week,rows):
        if kind in ("offense","defense"):
            ranks = [[r[k] for k in (("team","offense_rank","defense_rank") if kind=="offense" else
                      ("team","position","category","rank","rate_rank"))] for r in rows]
            views[week,kind] = {"rows":len(rows),"all_fields_sha256":origin_audit.sha(origin_audit.encode(rows)),
                                "rank_order_sha256":origin_audit.sha(origin_audit.encode(ranks))}
    summarize_history(teams,weeklies,season,current_week,collect)
    return views


def perturb_week(body, week):
    """Adversarial test data exists only in memory and never becomes a historical input."""
    sample = deepcopy(body)
    for index,g in enumerate(sample["games"]):
        g["home_score"],g["away_score"] = (index+week)*7, (index+3)*2
    for i, player in enumerate(sample["players"]):
        values = dict(gp=1,off_snp=55,tm_off_snp=60,pass_att=20,pass_cmp=11,pass_yd=40+i%29,
                      pass_int=i%4,pass_td=i%3,rush_att=i%11,rush_yd=i%35,rec_tgt=11,rec=i%9,rec_yd=i%29)
        player["st"] = values
    return sample


def rank_mutation(snap, board, depth, focal=10):
    teams = set(depth["teams"])
    season,stop = board["season"],board["week"]
    if not 1<focal<stop:
        raise ValueError("Audit focal week requires both earlier and later completed data")
    weeks = {w:snap.json(f"output/data/weeks/{season}_w{w:02}.json") for w in range(1,stop)}
    expected = ranking_views(teams,weeks,season,stop)
    changed = {w:(perturb_week(body,w) if w>=focal else body) for w,body in weeks.items()}
    tested = ranking_views(teams,changed,season,stop)
    shuffled = deepcopy(weeks)
    rng = random.Random(20261202)
    for body in shuffled.values():
        rng.shuffle(body["players"])
        rng.shuffle(body["games"])
    invariant = ranking_views(teams,shuffled,season,stop)
    if expected!=invariant:
        raise ValueError("A retained row permutation changed an offensive or defensive rank")
    for key,row in expected.items():
        if key[0]<=focal and row!=tested[key]:
            raise ValueError("Current/future performance changed an earlier raw, opportunity or residual rank")
    if any(tested[focal+1,k]==expected[focal+1,k] for k in ("offense","defense")):
        raise ValueError("Earlier eligible changes failed to affect the following week's ranks")
    return {"season":season,"focal_week":focal,"held_weeks":list(range(focal,stop)),
            "prior_and_focal_partitions_unchanged":sum(w<=focal for w,_ in expected),
            "row_permutation_partitions_unchanged":len(expected),
            "focal_baseline":{k:expected[focal,k] for k in ("offense","defense")},
            "following_week_positive_control":{k:{"baseline":expected[focal+1,k],"changed":tested[focal+1,k]}
                                               for k in ("offense","defense")}}


def run(root, cache, weather_cache, fetch=False):
    snap = Snapshot(cache,PIN)
    snap.verify_manifest()
    board,depth = snap.json("output/data/week.json"), snap.json("output/data/teams.json")
    archive = root/"releases"/str(board["season"])/f"w{board['week']:02}"/PIN
    origin, proof, _, anchor, _, _, _ = origin_audit.first_evidence(root,archive)
    for path in ("output/data/week.json","output/data/teams.json"):
        original = next(r for r in proof["files"] if r["path"]==path)
        origin_audit.same_bytes(snap.payload(path),original)
    persisted = (instant(anchor["git_committed_at"])+timedelta(seconds=1)).isoformat()
    available = json.loads((Path(cache)/PIN/"commit.json").read_bytes())["committed_at"]
    facts = board_context(board,depth,revision=PIN,available=available,
                          first_captured=origin["first_captured_at"],first_persisted=persisted)
    packet = get_weather(weather_cache,json.loads(REGISTRY.read_bytes()),fetch)
    if packet["board_sha256"]!=origin_audit.sha(snap.payload("output/data/week.json")):
        raise ValueError("Weather packet belongs to a different board")
    rel = f"evidence-public/weather/{PACKET_SHA}.json"
    commits = origin_audit.git(root,"log","--first-parent","--format=%H","HEAD","--",rel).decode().splitlines()
    if len(commits)!=1 or origin_audit.sha(origin_audit.git(root,"show",commits[0]+":"+rel))!=PACKET_SHA:
        raise ValueError("Could not establish the first Git persistence of the immutable area weather packet")
    weather_git = origin_audit.git(root,"show","-s","--format=%cI",commits[0]).decode().strip()
    weather_known = (instant(weather_git)+timedelta(seconds=1)).isoformat()
    facts.extend(area_forecasts(packet,revision=PACKET_SHA,first_persisted=weather_known))
    events = events_for(board)
    cutoff = board["history_admission"]["forecast_cutoff_utc"]
    # Availability-only sensitivity at the earliest conservative common Git persistence bound.
    later = max(persisted,weather_known,key=instant)
    early_counts = summary_by_kind(facts,events,cutoff,origin["issued_at"])
    later_counts = summary_by_kind(facts,events,later,later)
    if any(probe["eligible"] for probe in early_counts.values()) or not all(r["eligible"] for r in later_counts.values()):
        raise ValueError("Original and later context admission positive/negative controls failed")
    return {"version":"inherited-context-clock-audit-v1","board_revision":PIN,"board_blob":origin["board_blob"],
            "source_scope":"Numerical W13 origin, Website dated reports and board-listed depth, NWS FAA-bound area weather.",
            "original_cutoff":cutoff,"original_issue":origin["issued_at"],"original_context_admission":early_counts,
            "later_counterfactual_cutoff":later,"later_eligibility_only":later_counts,
            "first_weather_persistence":{"commit":commits[0],"committed_at":weather_git,"packet_sha256":PACKET_SHA},
            "first_personnel_persistence":{"commit":anchor["commit"],"committed_at":anchor["git_committed_at"]},
            "rank_mutation":rank_mutation(snap,board,depth)}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache",type=Path,required=True)
    parser.add_argument("--weather-cache",type=Path,required=True)
    parser.add_argument("--fetch",action="store_true")
    args=parser.parse_args()
    result=run(Path(__file__).resolve().parents[1],args.cache,args.weather_cache,args.fetch)
    print(json.dumps(result,indent=2,sort_keys=True))
