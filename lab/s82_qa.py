"""Independent offer, exact-line, ordering and grade checks for the Section 82 archive."""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta
from fractions import Fraction as F
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from .s82_qa_sources import BOOKS, NY, instant, load, records, require, team, verify_observations

LEAGUE, PLAYER, MARKET = "league-2025", "player-shrink8", "paired-book-no-vig"
CATEGORIES = ("pass_yd", "rush_yd", "rec", "rec_yd")
DONORS = "65e5ab96ae38791528ad5f4d52ce31a3f526e60c5d14283bf83e37bfddd6cc38"


def historical_laws(hist, player, threshold):
    n, m = len(hist), len(player)

    def survival(cut):
        more = n - bisect_right(hist, cut)
        base = F(2 * more + 1, 2 * (1 + n))
        return base, (8 * base + m - bisect_right(player, cut)) / (8 + m)

    low, high = (threshold-F(1,2), threshold+F(1,2)) if threshold.denominator == 1 else (threshold, threshold)
    vectors = [(1-a, a-b, b) for a,b in zip(survival(low), survival(high), strict=True)]
    mean = F(sum(hist), n)
    return vectors, (mean, (8*mean + sum(player)) / (8+m))


def market_law(row, line):
    q = row["observations"]
    if row["book"] not in BOOKS or line.denominator == 1 or set(q) != {"over", "under"}:
        return None
    if instant(q["over"]["quote_at"]) != instant(q["under"]["quote_at"]):
        return None
    probs = []
    for side in ("under", "over"):
        price = q[side]["price_american"]
        if type(price) is not int or abs(price) < 100:
            return None
        probs.append(F(100,100+price) if price > 0 else F(price,price-100))
    return (probs[0]/sum(probs), F(0), probs[1]/sum(probs))


def grade(actual, line, milestone):
    if milestone:
        return "attained" if actual >= line else "missed"
    return "push" if actual == line else "over" if actual > line else "under"


def ordered(board, config):
    offers = []
    for row in board:
        laws = row["laws"]
        if not {LEAGUE, PLAYER}.issubset(laws) or (config["mask"] == "paired-price" and MARKET not in laws):
            continue
        if config["category"] not in ("all",row["category"]):
            continue
        method = config["method"]
        pool = LEAGUE if config["comparison"] == "fixed-side" else method
        p_less, _, p_more = map(F, laws[pool])
        if p_less == p_more:
            continue
        pick = "over" if p_more > p_less else "under"
        if config["side"] not in ("mixed", pick):
            continue
        aligned = F(laws[method][-1 if pick == "over" else 0])
        tie = (row["athlete"],row["event"],row["category"],F(row["line"]),row["case"])
        offers.append(((-aligned,*tie),pick))
    best_by_player = {}
    for rank, side in offers:
        athlete = rank[1]
        if athlete not in best_by_player or rank < best_by_player[athlete][0]:
            best_by_player[athlete] = (rank, side)
    order = [[rank[-1],side] for rank,side in sorted(best_by_player.values())[:6]]
    return len(offers),order


def reference_board(path):
    """Rebuild frame membership from all source snapshots, including competing later and ambiguous lines."""
    latest={}
    sundays={}
    for r in records(path):
        kickoff=instant(r["scheduled_kickoff"]).astimezone(NY)
        if kickoff.weekday()==6:
            require(sundays.setdefault(r["week"],kickoff.date())==kickoff.date(), "Multiple slate Sundays")
    weekly={w:datetime.combine(d,time(12,30),NY) for w,d in sundays.items()}
    for r in records(path):
        stamp, kickoff=instant(r["quote_at"]),instant(r["scheduled_kickoff"])
        ordinary = r["variant"]=="over-under"
        frames = [("game-K30-side" if ordinary else "game-K30-milestone",kickoff-timedelta(minutes=30))]
        if ordinary and r["book"] in BOOKS:
            frames.append(("weekly-standard", weekly[r["week"]]))
        for frame, cutoff in frames:
            if not cutoff - timedelta(hours=24) <= stamp <= cutoff < kickoff:
                continue
            group=(frame,r["book"],r["event"],r["athlete"],r["category"],r["side"])
            if group not in latest or latest[group][0]<stamp:
                latest[group]=(stamp,{})
            if latest[group][0]==stamp:
                line=F(r["line"])
                require(line not in latest[group][1], "Repeated source observation on a side")
                latest[group][1][line]=(stamp,frozenset(r["ids"]),r["price_american"])
    rows=defaultdict(dict)
    for (*group,side),(_stamp,lines) in latest.items():
        if len(lines)==1:
            line,obs=next(iter(lines.items()))
            rows[(*group,line)][side]=obs
    return {key:values for key,values in rows.items() if key[0]!="weekly-standard" or set(values)=={"over","under"}}


def verify_evaluation(private, census, prior=None, board=None):
    with census.open("rb") as f:
        require(hashlib.file_digest(f,"sha256").hexdigest() == DONORS, "Wrong positive-use source")
    donors = defaultdict(list)
    games = defaultdict(set)
    finals = {}
    for r in records(census):
        if r["role"] == "Team":
            continue
        if r["season"] == 2026:
            key = (r["player"],r["event"])
            require(key not in finals, "Repeated official player-game")
            finals[key] = r
        if r["season"] == 2025:
            for cat in CATEGORIES:
                val = r["full"].get(cat)
                if val is None:
                    continue
                for k in ((r["role"],cat),(r["role"],cat,r["player"])):
                    donors[k].append(F(str(val)))
                    games[k].add(r["event"])
    for d in donors.values():
        d.sort()
    @lru_cache(maxsize=None)
    def expected(role, cat, athlete, line):
        group = (role, cat)
        person = (*group,athlete)
        if len(donors[group]) < 20 or len(games[group]) < 4:
            return None
        past = donors[person] if len(games[person]) >= 4 else []
        return historical_laws(donors[group],past,line)
    freq = Counter()
    labels = {}
    for l in records(private / "labels.ndjson.gz"):
        require(l["case"] not in labels, "Repeated grade")
        labels[l["case"]] = l
    shared = defaultdict(set)
    if prior:
        for old in records(prior):
            key = (old["event"],old["athlete"],old["position"],old["category"],F(old["line"]))
            shared[key].add(tuple((m,tuple(map(F,v))) for m,v in sorted(old["laws"].items())))
    weekly = defaultdict(list)
    unique = set()
    totals = defaultdict(lambda: [F(0),0])
    selections = Counter()
    for row in records(private / "predictions.ndjson.gz"):
        cid = row["case"]
        require(cid not in unique and cid in labels, "Repeated or unmatched statistical case")
        unique.add(cid)
        week = row["week"]
        kick,cut = instant(row["scheduled_kickoff"]),instant(row["cutoff"])
        require(cut < kick and set(row["observations"]) == set(row["sides"]), "Elapsed game or side coverage")
        if row["frame"] == "weekly-standard":
            local = cut.astimezone(NY)
            require(local.weekday()==6 and (local.hour,local.minute,local.second)==(12,30,0)
                    and row["book"] in BOOKS and set(row["sides"])=={"over","under"}, "Weekly cutoff, book or side mismatch")
            weekly[row["book"], week].append(row)
        else:
            require(kick-cut == timedelta(minutes=30), "Wrong game-specific clock")
        for obs in row["observations"].values():
            require(cut-timedelta(days=1) <= instant(obs["quote_at"]) <= cut and obs["ids"], "Invalid quote origin")
        line = F(row["line"])
        milestone = row["frame"]=="game-K30-milestone"
        if milestone:
            require(row["sides"] == ["at_least"] and line.denominator==1, "Invented milestone side or line")
        threshold = line - F(1,2) if milestone else line
        require(threshold == F(row["law_threshold"]), "Wrong event boundary")
        pos,cat,athlete,event = (row[k] for k in ("position","category","athlete","event"))
        key = (pos,cat)
        person = (pos,cat,athlete)
        require((len(donors[key]),len(games[key]),len(donors[person]),len(games[person])) ==
                tuple(row[k] for k in ("league_observations","league_games","personal_observations","personal_games")),
                "Incorrect donor support")
        exp = expected(pos,cat,athlete,threshold)
        expected_methods = set()
        if exp is not None:
            for method,vec,mean in zip((LEAGUE,PLAYER),*exp,strict=True):
                require(tuple(map(F,row["laws"][method])) == vec and sum(vec)==1 and min(vec)>=0
                        and F(row["points"][method])==mean, "Incorrect prior law or point")
                expected_methods.add(method)
                freq["independently_calculated_empirical_laws_and_means"] += 1
            require(row["personal_fallback"] == (len(games[person]) < 4), "Wrong fallback decision")
        market = market_law(row,line)
        if market is not None:
            expected_methods.add(MARKET)
            require(tuple(map(F,row["laws"].get(MARKET,[]))) == market, "Wrong paired bookmaker law")
            freq["same_instant_de_vigged_laws"] += 1
        require(expected_methods == set(row["laws"]), "Extra or missing probability law")
        shared_key = (event,athlete,pos,cat,threshold)
        if shared_key in shared and exp:
            frozen = tuple((m,tuple(map(F,row["laws"][m]))) for m in sorted((LEAGUE,PLAYER)))
            require(frozen in shared[shared_key], "Shared statistical term differs from Section 81A coherent law")
            freq["cross_platform_forecasts_matching_81a_same_player_event_stat_threshold"] += 1
        label = labels[cid]
        if label["actual"] is not None:
            official = finals[athlete,event]
            require((team(official["team"]),team(official["opponent"]),official["role"])==(team(row["team"]),team(row["opponent"]),pos),
                    "Different team, opponent or position in official grade")
            actual = F(str(official["full"][cat]))
            state = grade(actual,line,milestone)
            require(label["state"] == state and F(label["actual"]) == actual, "Bad statistical grade")
            freq["independent_official_statistical_grades"] += 1
            freq["verified_zero_at_qualified_positive_use"] += actual == 0
            if threshold.denominator != 1 and row["frame"] == "weekly-standard" and row["book"] == "draftkings":
                for m,v in row["laws"].items():
                    loss=(F(v[2])-int(state=="over"))**2
                    totals[m][0]+=loss
                    totals[m][1]+=1
        else:
            require(label["state"] in ("unknown","dnp"), "Missing final misclassified")
            freq["withheld_missing_finals"] += 1
        if board is not None:
            k=(row["frame"],row["book"],event,athlete,cat,line)
            refs={side:(instant(v["quote_at"]),frozenset(v["ids"]),v["price_american"]) for side,v in row["observations"].items()}
            require(k in board and board.pop(k)==refs, "Wrong historical offer after cutoff, price or side qualification")
        freq["forecast_cases"] += 1
    require(not board, "Eligible forecast omitted")
    require(len(unique)==len(labels), "Orphan statistical grade")
    order_ids = set()
    for config in records(private / "orders.ndjson.gz"):
        group = tuple(config[k] for k in ("book","week","mask","comparison","side","category","method"))
        require(group not in order_ids, "Duplicate list identity")
        order_ids.add(group)
        n, picks = ordered(weekly[config["book"],config["week"]], config)
        require(config["eligible"] == n and config["members"]==picks, "Original exact order or capacity differs")
        freq["independently_reconstructed_ranked_lists"] += 1
        freq["ordered_selections"] += len(picks)
        if config["book"]=="draftkings" and config["mask"]=="full" and config["category"]=="all" and config["comparison"]=="complete-policy":
            key = (config["side"],config["method"])
            selections[*key,"requested"] += 6
            for cid,picked in picks:
                outcome=labels[cid]["state"]
                state=("wins" if picked==outcome else "losses") if outcome in ("under","over") else outcome
                selections[*key,state] += 1
    return {"counts":dict(sorted(freq.items())),
            "draftkings_weekly_noninteger_brier":{m:{"n":n,"brier":float(s/n)} for m,(s,n) in sorted(totals.items())},
            "draftkings_complete_policy":{"/".join(k):v for k,v in sorted(selections.items())}}


def compare_public(review,directory):
    scores=json.loads((directory/"eval-probability.json").read_text())["probability"]
    for m,summary in review["draftkings_weekly_noninteger_brier"].items():
        mask="paired-price" if m==MARKET else "full"
        [published]=[r for r in scores if (r["frame"],r["book"],r["category"],r["mask"],r["method"])==
                     ("weekly-standard","draftkings","all",mask,m)]
        require(summary["n"]==published["binary_graded"] and abs(summary["brier"]-published["binary_brier"])<1e-12,
                "Published primary Brier or denominator differs")
    selection=json.loads((directory/"eval-selection.json").read_text())["selection"]
    for key,val in review["draftkings_complete_policy"].items():
        side,method,metric=key.split("/")
        [published]=[r for r in selection if (r["comparison"],r["mask"],r["book"],r["category"],r["side"],r["method"])==
                     ("complete-policy","full","draftkings","all",side,method)]
        require(published[metric]==val,"Published requested-slot scores differ")


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ("prop","census","evaluation","prior","output"):
        ap.add_argument("--"+name,required=True,type=Path)
    ap.add_argument("--original-reports",type=Path,help="Original grade-edition-one comparisons")
    a=ap.parse_args()
    result = {"schema":"section82-independent-evidence/1", "offer_readback":verify_observations(a.prop),
              "evaluation":verify_evaluation(a.evaluation,a.census,a.prior,reference_board(a.prop/"observations.ndjson.gz")),
              "scope":"Every supplied normalized non-PrizePicks source link, dated price, registered forecast class, ordered list and known official grade. Independently computed prior-only probability laws and points. The preceding coherent Section 81A forecasts are compared where identities and statistical thresholds coincide; platform terms and actual issuance remain separate. Source completeness and native venue settlement require separate evidence."}
    compare_public(result["evaluation"],a.original_reports or a.output.parent)
    a.output.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")


if __name__=="__main__":
    main()
