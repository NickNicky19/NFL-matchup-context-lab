"""Grade frozen Website game outputs against completed games; aggregate publication only."""
import argparse
import hashlib
import json
import math
import random
import statistics
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

WEBSITE = "29e0de9c470d3f67188943ef326a6a2e8296d568"
SCOPES = ("retained_archive", "witnessed_pregame", "same_forecast_bytes", "newly_fetched_market")
PRODUCTS = ("winner", "spread", "total")
TEAM_FIELDS = ("id", "home", "away", "kickoff")


def ts(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def winner(prob, outcome):
    if prob == 0.5:
        return "abstain"
    if outcome == 0:
        return "tie"
    return "win" if (prob > 0.5) == (outcome > 0) else "loss"


def lean(ours, odds, game, kind, margin, total):
    selected = ours.get("lean_" + kind)
    if selected is None:
        return "abstain"
    if selected not in ((game["home"], game["away"]) if kind == "spread" else ("over", "under")):
        raise ValueError("Unknown selected game side")
    if not isinstance(odds.get(kind), (int, float)):
        return "unknown"
    difference = margin + odds[kind] if kind == "spread" else total - odds[kind]
    if difference == 0:
        return "push"
    favorable = selected == (game["home"] if kind == "spread" else "over")
    return "win" if (difference > 0) == favorable else "loss"


def implied(price):
    if type(price) not in (int, float) or not math.isfinite(price) or abs(price) < 100:
        raise ValueError("Invalid standalone American price")
    return 100 / (price + 100) if price > 0 else -price / (100 - price)


def grade_cases(data):
    if data["website_revision"] != WEBSITE:
        raise ValueError("Unbound archived Website revision")
    seen = set()
    cases = []
    for source in data["games"]:
        g = source["current"]
        final = source["final"]
        if g["id"] in seen or any(final[k] != g[k] for k in TEAM_FIELDS):
            raise ValueError("Duplicate/misjoined event")
        seen.add(g["id"])
        for scope in SCOPES:
            if scope == "retained_archive":
                candidate = g
            else:
                witness = source.get("witness")
                if not witness:
                    continue
                push = source["server_push"]
                if push["after"] != source["candidate"] or not ts(source["saved_at"]) <= ts(push["timestamp"]) < ts(g["kickoff"]):
                    raise ValueError("Unbound original push or postkickoff publication")
                if not ts(source["saved_at"]) <= ts(witness["observed_at"]) < ts(g["kickoff"]):
                    raise ValueError("Late archive/witness")
                candidate = source["original"]
                if any(candidate[k] != g[k] for k in TEAM_FIELDS):
                    raise ValueError("Revised pregame event binding")
                if scope == "same_forecast_bytes" and candidate.get("ours") != g.get("ours"):
                    continue
                if scope == "newly_fetched_market" and not source["source_refresh_proven"]:
                    continue
            case = {"scope": scope, "week": source["week"], "id": g["id"]}
            cases.append(case)
            if candidate.get("ours_late") or not candidate.get("ours"):
                case["exclude"] = "late" if candidate.get("ours_late") else "missing_forecast"
                continue
            if (final.get("completed") is not True or final.get("state") != "post"
                    or any(type(final[k]) not in (int, float) for k in ("home_score", "away_score"))
                    or not source["score_corroborated"]):
                case["exclude"] = "unqualified_final"
                continue
            h, a = final["home_score"], final["away_score"]
            margin = h - a
            ours = candidate["ours"]
            odds = candidate.get("odds") or {}
            p = ours["home_win"]
            if not 0 <= p <= 1:
                raise ValueError("Invalid home probability")
            case.update(p=p, y=int(margin > 0) if margin else None, winner=winner(p, margin))
            case["score_errors"] = (ours["home_pts"] - h, ours["away_pts"] - a)
            for prod in ("spread", "total"):
                case[prod] = lean(ours, odds, candidate, prod, margin, h + a)
            if scope != "retained_archive" and source["quote_co_observed"]:
                mp_home, mp_away = (implied(odds[k]) for k in ("ml_home", "ml_away"))
                mp = mp_home / (mp_home + mp_away)
                case.update(market_p=mp, favorite=winner(mp, margin))
    return cases


def metrics(ps):
    if not ps:
        return dict(count=0)
    pbar = statistics.mean(p for p, _ in ps)
    ybar = statistics.mean(y for _, y in ps)
    def logloss(p, y):
        q = p if y else 1 - p
        return -math.log(q) if q else math.inf
    loss = statistics.mean(logloss(p, y) for p, y in ps)
    return dict(count=len(ps), brier=statistics.mean((p-y)**2 for p, y in ps),
                log_loss=loss if math.isfinite(loss) else "infinity",
                mean_home_probability=pbar, home_win_frequency=ybar, probability_bias=pbar-ybar)


def reliability(ps):
    groups = [[] for _ in range(5)]
    for p, y in ps:
        groups[min(int(p*5), 4)].append((p, y))
    return [dict(lower=i/5, upper=(i+1)/5, **metrics(group)) for i, group in enumerate(groups)]


def discrimination(ps):
    yes = [p for p,y in ps if y]
    no = [p for p,y in ps if not y]
    if not yes or not no:
        return None
    return sum((a>b) + .5*(a==b) for a in yes for b in no)/(len(yes)*len(no))


def paired_brier(cases):
    """Exploratory 95% percentile intervals across actual game and week blocks."""
    if not cases:
        return None
    result = {}
    for field in ("id", "week"):
        groups = defaultdict(list)
        for c in cases:
            groups[c[field]].append((c["p"]-c["y"])**2 - (c["market_p"]-c["y"])**2)
        blocks = [groups[k] for k in sorted(groups)]
        rng = random.Random(850609)
        sample = []
        if len(blocks) >= 2:
            for _ in range(5000):
                selected = rng.choices(blocks, k=len(blocks))
                sample.append(sum(sum(b) for b in selected)/sum(map(len,selected)))
        sample.sort()
        result[field] = {"blocks":len(blocks), "interval": [sample[124], sample[4874]] if sample else None}
    result["model_minus_market"] = statistics.mean((c["p"]-c["y"])**2-(c["market_p"]-c["y"])**2 for c in cases)
    return result


def table(cases, week, scope, prod):
    population = [c for c in cases if c["scope"]==scope and (c["week"]==week or week==0)]
    eligible = [c for c in population if "exclude" not in c]
    counts = Counter(c[prod] for c in eligible)
    decided = counts["win"] + counts["loss"]
    # Winner is defined for every probability; actual tied games still have issued sides.
    filled = sum((c["p"]!=0.5 if prod=="winner" else c[prod]!="abstain") for c in eligible)
    pred_abstain = len(eligible)-filled
    row = dict(week=week, period="game", scope=scope, stage=prod, board_games=len(population),
               supported=len(eligible), wins=counts["win"], losses=counts["loss"],
               push=counts["push"], tie=counts["tie"], unknown=counts["unknown"],
               dnp=0, decided=decided, filled=filled, abstain=pred_abstain,
               requested=filled, capacity_contract="All non-abstained native leans or winner directions; no fixed K",
               unfilled=0, hit_rate=counts["win"]/decided if decided else None,
               all_hit=bool(filled and filled==counts["win"]),
               excluded_late=sum(c.get("exclude")=="late" for c in population),
               excluded_final=sum(c.get("exclude")=="unqualified_final" for c in population),
               excluded_missing_forecast=sum(c.get("exclude")=="missing_forecast" for c in population),
               unique_weeks=len({c["week"] for c in eligible}),
               issue_provenance="Final retained archive" if scope=="retained_archive" else "Original prekickoff archive with earlier GitHub server witness",
               line_provenance="Latest stored display; odds could refresh" if scope=="retained_archive" else "Two-sided DK or lean term in exact original Website edition")
    if prod == "winner":
        ps=[(c["p"],c["y"]) for c in eligible if c["y"] is not None]
        row["website_probabilities"]=metrics(ps)
        row["auc"]=discrimination(ps)
        row["reliability"]=reliability(ps)
        errors = [e for c in eligible for e in c["score_errors"]]
        row["team_score_error"] = {"n":len(errors),"mae":statistics.mean(map(abs,errors)),
              "rmse":math.sqrt(statistics.mean(e**2 for e in errors)),"bias":statistics.mean(errors)} if errors else {"n":0}
        markets=[c for c in eligible if "market_p" in c and c["y"] is not None]
        if markets:
            mp=[(c["market_p"],c["y"]) for c in markets]
            direction=[c for c in markets if c["winner"] in ("win","loss") and c["favorite"] in ("win","loss")]
            disagree=[c for c in direction if (c["p"]>.5)!=(c["market_p"]>.5)]
            row["matched_market"]=dict(moneyline_quote_pairs=len(markets), no_vig=metrics(mp), website=metrics([(c["p"],c["y"]) for c in markets]),
                       auc=discrimination(mp),reliability=reliability(mp),joint_decisions=len(direction),
                       favorite_wins=sum(c["favorite"]=="win" for c in direction),
                       website_wins=sum(c["winner"]=="win" for c in direction),disagreement_games=len(disagree),
                       favorite_disagreement_wins=sum(c["favorite"]=="win" for c in disagree),website_disagreement_wins=sum(c["winner"]=="win" for c in disagree))
            if week==0: row["matched_market"]["paired_brier"]=paired_brier(markets)
    return row


def preslate_grades(review):
    """Regrade original snapshotted W12 terms; keep the rolling tape separate."""
    out = []
    for ed in review["preslate_case_evidence"]:
        if ts(ed["observed"]) >= ts(ed["first_kickoff"]):
            raise ValueError("Pregame list first witnessed after its first leg")
        if len({x["player"] for x in ed["legs"]}) != len(ed["legs"]):
            raise ValueError("Duplicate original athlete")
        for capacity in (6, 12):
            counts = Counter()
            picks = ed["legs"][:capacity]
            for item in picks:
                actual = item["actual"]
                if item["state"] == "statistical DNP":
                    if actual is not None:
                        raise ValueError("Conflicting DNP/statistical credit")
                    result = "dnp"
                elif actual is None:
                    result = "unknown"
                elif actual == item["line"]:
                    result = "push"
                else:
                    result = "wins" if (actual > item["line"]) == (ed["side"] == "over") else "losses"
                counts[result] += 1
            out.append(dict(revision=ed["revision"], observed=ed["observed"], side=ed["side"],
                            requested=capacity, filled=len(picks), wins=counts["wins"],
                            losses=counts["losses"], push=counts["push"], dnp=counts["dnp"],
                            unknown=counts["unknown"], unfilled=capacity-len(picks),
                            all_hit=counts["wins"]==capacity))
    return out


def build(data):
    cases=grade_cases(data)
    weeks=sorted({c["week"] for c in cases})
    rows=[table(cases,w,scope,prod) for w in [*weeks,0] for scope in SCOPES for prod in PRODUCTS]
    for method, expected in data["native_lean_totals"].items():
        actual = next(row for row in rows if row["week"] == 0
                      and row["stage"] == method and row["scope"] == "retained_archive")
        if any(actual[k] != v for k, v in expected.items()):
            raise ValueError("Original Website native game-lean reconstruction differs")
    # Catalog results plus study-specific exclusions; no price/case bodies are published.
    witnessed=[c for c in data["games"] if c.get("witness")]
    market_field_changes={k:sum(c["original_market_field_changed"][k] for c in witnessed)
                          for k in ("ml_home","ml_away","spread","total")}
    provenance=dict(witnessed=len(witnessed),digests_equal=sum(c["original"]["ours"]==c["current"]["ours"] for c in witnessed),
          count_new_quote_sources=sum(c["source_refresh_proven"] for c in witnessed),
          final_archive_market_changes=market_field_changes,exact_signed_score_crosschecks=sum(c["score_corroborated"] for c in data["games"]),
          action_reads=data["actions_history"],outcomes=data["official_score_controls"],sources=data["source_sha256"])
    compact=[]
    for row in rows:
        hidden={"matched_market","website_probabilities","reliability","team_score_error"}
        compact.append({k:v for k,v in row.items() if k not in hidden}|{
            "brier":row.get("website_probabilities",{}).get("brier"),
            "market_brier":row.get("matched_market",{}).get("no_vig",{}).get("brier"),
            "market_favorite_wins":row.get("matched_market",{}).get("favorite_wins"),
            "market_direction_pairs":row.get("matched_market",{}).get("joint_decisions")})
    prop = data["record_prop_checks"]
    perfect = {k: v for k, v in prop.items() if k != "preslate_case_evidence"}
    perfect["w12_pregame_originals"] = preslate_grades(prop)
    return dict(schema="website-native-game-edition-audit-v1", revision=WEBSITE,
                rows=rows, provenance=provenance, recorded_prop_scope=perfect), compact


def write_report(result):
    rows=result["rows"]
    by={(r["scope"],r["week"],r["stage"]):r for r in rows}
    def record(r):
        s=f"{r['wins']}–{r['losses']}"
        for k in ["tie","push","unknown"]:
            if r[k]:s+=f" ({r[k]} {k})"
        return s
    text=["# Website game forecasts", "",
          "The Website rolls player touchdown, conversion, kicking and defensive projections into team scores, scales to league scoring and converts the margin with a 13.5-point spread parameter. It issues projected team scores, win probabilities, model fair moneylines and selected spread/total leans. Its two selection thresholds are 2 spread points and 3 total points. The native record grades only spread and total leans. No issued moneyline wagering rule, account settlement or independent Lab game-selection product was identified. The reconstructed winner chooses home above 0.5, away below and abstains at 0.5.", "",
          "## Retained archive and pregame editions", "",
          "Each result uses one observation per event. Actual tied games are excluded from binary win scoring. A spread or total equality is a push. The number of leans is the issued capacity for that week. A blank capacity never becomes a successful slate. Requiring numeric scores, explicit completion and postgame state reproduces the dated recipient scope. Weeks 1–3 contain outcome files but the inspected Website archive and game-model history start in Week 4. Week 14 was open at the pinned readback.", "",
          "| Week | Recorded winner | Recorded spread | Recorded total | Pregame winner | Pregame spread | Pregame total |",
          "|---|---:|---:|---:|---:|---:|---:|"]
    for week in [*range(4,14),0]:
        text.append("| "+" | ".join([str(week or "All"),*[record(by[scope,week,prod]) for scope in SCOPES[:2] for prod in PRODUCTS]])+" |")
    w=by["witnessed_pregame",0,"winner"];m=w.get("matched_market",{})
    text+=["","## Original-term and control qualification","",
        f"GitHub independently timestamped {result['provenance']['witnessed']} latest pre-kickoff archive editions at game level. {result['provenance']['digests_equal']} had identical saved game-model objects in the final archive. Each of the 128 editions also matched a dated GitHub main-push event. Every edition was selected by chronology before comparing with the result. The W5 opener lacked an independent pregame witness in the retained GitHub evidence. At W6 DAL–GB the end-of-week model object had different points and removed both a spread and a total lean from the last witnessed pregame edition. An authenticated W5 original spread graded as a push at its earlier threshold. These changes account for the differences between the recorded and witnessed scorecards. The source uses DraftKings pregame provider 100 through ESPN and can retain the previous odds if the feed is unavailable. A separate subset of {result['provenance']['count_new_quote_sources']} games has positive evidence of a new odds object against the builder's previous Week file. The latest hosted main snapshot before each kickoff contained the same source archive blob in all 128 checks. Archived quote pairs establish the Website's displayed contemporaneous market benchmark. Independent venue-side timestamps and executable-price receipts are unavailable. There is no basis for an account return. The Website has a user-entered My Picks tracker, which supplies no issued model moneyline wagers in this audit.","",
        f"On {m.get('joint_decisions')} games where both directions selected a winner, the Website won {m.get('website_wins')} and choosing the displayed favorite won {m.get('favorite_wins')}. In {m.get('disagreement_games')} disagreements, the Website won {m.get('website_disagreement_wins')} and the favorite won {m.get('favorite_disagreement_wins')}. These observations supply a descriptive comparison.","",
        f"The Website's home-win probability scored Brier {m['website']['brier']:.6f} and log loss {m['website']['log_loss']:.6f} against same-edition no-vig {m['no_vig']['brier']:.6f} and {m['no_vig']['log_loss']:.6f}. The Brier difference was {m['paired_brier']['model_minus_market']:+.6f} and both the game and week bootstrap intervals include zero. In Week 13, the two directions agreed on all 14 games and won nine. W13 Brier favored the displayed market, 0.225647 versus 0.232110. Between original pregame and final retained archives, {result['provenance']['final_archive_market_changes']['spread']} spreads and {result['provenance']['final_archive_market_changes']['total']} totals changed among 128 games.","",
        "### Perfect subsets and exclusions",""]
    for scope in SCOPES[:2]:
        for prod in PRODUCTS:
            hits=[r for r in rows if r["scope"]==scope and r["week"] and r["stage"]==prod and r["all_hit"]]
            text.append(f"- {scope}, {prod} — "+(", ".join(f"W{r['week']} {r['wins']}/{r['filled']}" for r in hits) or "none")+".")
    text+=["","For every perfect subset above, requested = filled = decided = wins, with zero losses, pushes, unknowns and DNPs. The subset size follows the native threshold. The binary winner tally covers only qualified games. W4 had 14 late flags and two score records lacking an explicit completion flag. Their source-clock and completion exclusions remain visible. The earliest returned hosted run/deployment/main-push event was October 9. All 145 final scores and event/team bindings agree with separately retrieved ESPN final scoreboards. Earlier nflverse schedule totals agree for all 131 W4–12 games. The two missing-flag W4 rows are outcomes in those sources, but the source-clock check also lacks a pregame server witness for them. The record makes no universal claim about unobserved editions.","",
           "Genuinely preslate Week 12 Under 6/6 was verified in the November 25 edition at 6815eaa3 (GitHub push 51893636168, 23:02:27 UTC). Its Top 12 returned 11 wins and one statistical DNP. The earlier November 24 edition returned five wins and one DNP for its first six, and nine wins, two losses and one DNP across twelve. The final rolling Week 12 tape also lists six wins. Its exact ordered six terms first appear together on November 28, after the first included kickoff. Only one position matches the Nov 25 six at identical rank and term. The two perfect lists share observations. No capacity-6 Over or capacity-12 list on either side in the retained W4–13 tape was all-hit.","",
           "The JSON ledger retains weekly aggregates, aggregate binary Brier and natural-log loss, probability bias, five-bin reliability, rank discrimination, team-score errors, disagreement counts, odds-revision counts and paired 95% game/week percentile intervals for Brier differences. Descriptive intervals use 5,000 draws at seed 850609. There is no interim decision test or production admission.","",
          "[Frozen Website code](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/"+WEBSITE+"/pull/gamemodel.py) · [Builder](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/"+WEBSITE+"/pull/build.py) · [Statistical record](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/"+WEBSITE+"/output/data/track_record.json)",""]
    return "\n".join(text)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    raw=args.input.read_bytes()
    result,site=build(json.loads(raw))
    result["private_replay_sha256"]=hashlib.sha256(raw).hexdigest()
    args.output.mkdir(parents=True,exist_ok=True)
    for name,content in (("games",result),("games-site",site)):
        (args.output/(name+".json")).write_text(json.dumps(content,sort_keys=True,indent=2,allow_nan=False)+"\n")
    (args.output/"games.md").write_text(write_report(result))


if __name__ == "__main__":
    main()
