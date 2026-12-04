"""Score frozen prior-season forecasts on explicit pairwise common populations."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

import numpy as np

from .s78_prior import FORECASTS, FRAME_LINE, GRADES, METHODS
from .s78_prior_sources import ROOT, digest, dump, read_rows


def finite_mean(a):
    return float(np.mean(a)) if len(a) else None


def scores(a, line, points, prob, week, games, players, ess, states):
    available = np.isfinite(points) | np.isfinite(prob)
    known = np.isfinite(a)
    point = known & np.isfinite(points)
    law = known & np.isfinite(prob)
    y = a > line
    side = np.where(np.isfinite(prob), np.sign(prob-.5), np.sign(points-line))
    issued = np.isfinite(side) & (side != 0)
    directional = known & issued
    correct = ((side > 0) == y) & directional
    available_known = known & available
    p = prob[law]
    truth = y[law]
    likelihood = np.where(truth, p, 1-p)
    zero = int((likelihood == 0).sum())
    err = points[point]-a[point]
    n = len(a)
    return dict(eligible=n,forecast_available=int(available.sum()),abstentions=int((~available).sum()),
                directional_abstentions=int((~issued).sum()),decided=int(known.sum()),graded=int(available_known.sum()),
                missing=int((~known).sum()),statistical_dnp=int((states=="statistical DNP").sum()),
                numeric_graded=int(point.sum()),probability_graded=int(law.sum()),
                games=len(set(games[available_known])),players=len(set(players[available_known])),weeks=len(set(week[available_known])),
                forecast_coverage=float(available.mean()),outcome_coverage=float(known.mean()),scoring_coverage=float(available_known.mean()),
                decisions=int(directional.sum()),issued_directions=int(issued.sum()),hits=int(correct.sum()),
                accuracy=finite_mean(correct[directional]),wins_per_eligible=float(correct.sum()/n),
                overs=int((directional & (side>0)).sum()),under_hits=int((correct & (side<0)).sum()),
                unders=int((directional & (side<0)).sum()),over_hits=int((correct & (side>0)).sum()),
                brier=finite_mean((p-truth)**2),mae=finite_mean(abs(err)),bias=finite_mean(err),
                rmse=float(np.sqrt((err**2).mean())) if len(err) else None,
                mean_effective_n=finite_mean(ess[available & np.isfinite(ess)]),
                zero_mass_events=zero,log_loss_state="infinite" if zero else ("finite" if len(p) else "unavailable"),
                log_loss=None if zero or not len(p) else -float(np.log(likelihood).mean()))


def intervals(d, groups, corrected=False):
    """Each case has unit weight. Whole clusters are resampled or scored together."""
    units, inverse = np.unique(groups,return_inverse=True)
    if len(units) < 2:
        return None
    values = np.bincount(inverse, weights=d)
    counts = np.bincount(inverse)
    if corrected:
        rng = np.random.default_rng(7804)
        repeated = rng.integers(0,len(units),(4096,len(units)))
        delta = values[repeated].sum(axis=1)/counts[repeated].sum(axis=1)
        a = .05 / (2 * 30)
        return [float(x) for x in np.quantile(delta, [a,1-a])]
    m = d.mean()
    # Unadjusted, analytic cluster normal interval. Few independent weeks can give poor coverage.
    se = np.sqrt(len(units)/(len(units)-1)*np.sum((values-m*counts)**2))/len(d)
    return [float(m-1.959963984540054*se),float(m+1.959963984540054*se)]


def reliability(p, a, line, games, week):
    rows = []
    for mode in ["over_probability", "selected_confidence"]:
        fitted = p.copy() if mode == "over_probability" else np.maximum(p,1-p)
        valid = np.isfinite(fitted)
        if mode == "selected_confidence":
            valid &= p != .5
        for i in range(10):
            lower, upper = i/10, (i+1)/10
            exists = valid & (fitted >= lower) & ((fitted < upper) if i<9 else (fitted <= upper))
            mask = exists & np.isfinite(a)
            truth = a[mask] > line[mask]
            if mode == "selected_confidence":
                truth = truth == (p[mask] > .5)
            forecast = finite_mean(fitted[mask])
            actual = finite_mean(truth)
            rows.append(dict(mode=mode,lower=lower,upper=upper,available=int(exists.sum()),known=int(mask.sum()),
                             games=len(set(games[mask])),weeks=len(set(week[mask])),mean_forecast=forecast,
                             observed=actual,calibration_gap=None if actual is None else actual-forecast))
    return rows


def common(metric, y, line, p, v, q, z):
    if metric == "binary_brier":
        mask = np.isfinite(y) & np.isfinite(p) & np.isfinite(q)
        truth = y[mask] > line[mask]
        return mask, (p[mask]-truth)**2, (q[mask]-truth)**2
    if metric == "mae":
        mask = np.isfinite(y) & np.isfinite(v) & np.isfinite(z)
        return mask, abs(v[mask]-y[mask]), abs(z[mask]-y[mask])
    aa = np.where(np.isfinite(p), np.sign(p-.5), np.sign(v-line))
    bb = np.where(np.isfinite(q), np.sign(q-.5), np.sign(z-line))
    mask = np.isfinite(y) & np.isfinite(aa) & np.isfinite(bb) & (aa!=0) & (bb!=0)
    truth = y[mask] > line[mask]
    return mask, ((aa[mask]>0)==truth).astype(float), ((bb[mask]>0)==truth).astype(float)


def compare(identity, method, bench, metric, eligible, observed, line, vals, ref, week, games, players):
    mask, a, b = common(metric,observed,line,vals[:,1],vals[:,0],ref[:,1],ref[:,0])
    n = len(a)
    primary = (identity["frame"] == FRAME_LINE and method.startswith("shrink4_") and bench=="current"
               and metric=="binary_brier")
    d = a-b
    return dict(**identity,method=method,baseline=bench,metric=metric,eligible=eligible,matched=n,
                games=len(set(games[mask])),players=len(set(players[mask])),weeks=len(set(week[mask])),
                evaluation_weeks=sorted(map(int,set(week[mask]))),
                method_value=finite_mean(a),baseline_value=finite_mean(b),difference=finite_mean(d),
                game_interval=intervals(d,games[mask],primary),week_interval=intervals(d,week[mask],primary),
                interval_type="4096-block-percentile/Bonferroni30" if primary else "exploratory-95%-cluster-normal",
                favorable="higher" if metric=="direction_accuracy" else "lower")


def score(out, public):
    receipt = json.loads((out/"freeze.json").read_text())
    if digest(out/FORECASTS)!=receipt["forecast_sha256"] or digest(out/GRADES)!=receipt["grade_sha256"]:
        raise ValueError("Frozen predictions or grade bytes do not match their commitments")
    labels = {l["id"]:l for l in read_rows(out/GRADES)}
    panel = defaultdict(list)
    for o in read_rows(out/FORECASTS):
        l = labels.pop(o["id"])
        a = l["actual"]
        panel[o["frame"],o["season"],o["category"]].append((a, o["line"], o["game"], o["week"], o["player"] or "",
                       o["stratum"], l["state"], [o["predictions"].get(m, [None,None,None]) for m in METHODS]))
    if labels or sum(map(len,panel.values())) != receipt["cases"]:
        raise ValueError("Ambiguous or incomplete forecast-to-grade binding")
    summary, pairs, calibration, strata, cohorts = [], [], [], [], []
    for (frame, year, cat), data in sorted(panel.items()):
        group = dict(frame=frame,season=year,category=cat)
        fields = list(zip(*data))
        a, line = (np.array(f,dtype=float) for f in fields[:2])
        game, week, pid, subgroup, states = map(np.asarray,fields[2:7])
        predictions = np.asarray(fields[7],dtype=float)
        n = len(data)
        cohorts.append(dict(**group,eligible=n,states=dict(sorted(Counter(states.tolist()).items())),
                            games=len(set(game)),players=len({p for p in pid if p}),weeks=sorted(map(int,set(week)))))
        for j, method in enumerate(METHODS):
            v = predictions[:,j,:]
            summary.append({**group,"method":method,**scores(a,line,v[:,0],v[:,1],week,game,pid,v[:,2],states)})
            if frame==FRAME_LINE and method in ("current","last_only","shrink4_1","shrink4_2","shrink4_3","long_all"):
                calibration.extend({**group,"method":method,**r} for r in reliability(v[:,1],a,line,game,week))
                for sub in sorted(set(subgroup)):
                    mask = subgroup==sub
                    strata.append({**group,"method":method,"subgroup":sub,**scores(a[mask],line[mask],v[mask,0],v[mask,1],
                                 week[mask],game[mask],pid[mask],v[mask,2],states[mask])})
            if method in ("league","neutral","provider"):
                continue
            for bench in (("current","provider","league","neutral") if frame==FRAME_LINE else ("current","league","neutral")):
                if bench == method:
                    continue
                for metric in ("binary_brier","mae","direction_accuracy"):
                    if (bench == "provider" and metric == "binary_brier") or (bench == "neutral" and metric != "binary_brier"):
                        continue
                    pairs.append(compare(group,method,bench,metric,n,a,line,v,predictions[:,METHODS.index(bench),:],
                                         week,game,pid))
    touchdown = ROOT/"reports/audit4/integrity-touchdown-fantasy.json"
    td = json.loads(touchdown.read_text())
    contracts = [
        dict(category="anytime_td",status="unsupported exact offer",eligible_exact_offers=0,qualified_settlements=0,
             credited_events=td["scoring_plays"],games=td["final_games"],rushing=td["types"]["rushing"],
             receiving=td["types"]["receiving"],return_td=td["types"]["return"],other_td=td["types"]["other"],
             missing="Source qualification of ordinary exact two-sided historical offer, eligible touchdown types, action and venue settlement. A qualified credited touchdown census is available."),
        dict(category="fpts",status="unsupported exact inherited chart-PPR",eligible_exact_offers=0,qualified_settlements=0,
             candidate_component_fields=len(td["chart_candidate_field_coverage"]),component_rows=td["weekly_bound_player_game_rows"],
             missing="Authenticated applicable chart weighting, bonuses, rounding, nonadditive scoring components and action. Generic nflverse fantasy_points_ppr is a different target.")
    ]
    output = dict(schema="s78-carryover-scores/1",registration="s78-multiseason-player-empirical-v1",revision="474fb107e22a2674694b2aac2d4e4be7e26c64f6",
                  freeze=receipt,summary=summary,pairs=pairs,calibration=calibration,subgroups=strata,
                  populations=cohorts,contracts=contracts,contract_evidence_sha256=digest(touchdown),
                  status="retrospective development; no scientific admission, external market settlement or new fit",
                  sources="carryover-sources.json",reference="carryover-registration.json")
    dump(public/"carryover-results.json",output)
    return output


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--public",type=Path,required=True)
    flags=p.parse_args()
    result=score(flags.out,flags.public)
    print("summary",len(result["summary"]),"pairs",len(result["pairs"]),"reliability",len(result["calibration"]))
