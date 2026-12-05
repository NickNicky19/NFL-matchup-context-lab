"""Audit retained native venues; keep retrospective term recovery and market coverage distinct."""
import argparse
from collections import Counter,defaultdict
from fractions import Fraction
import json
from pathlib import Path
from .s77_windows import ROOT, digest, encode, gz_records, put
from .s81a_market_sources import extract, read

PROJECTION_SHA="ee3c77b7d64c13eae1ef17ec644100aa184c9a0a9126afc89bce1ac5475deb5e"
DIMENSIONS=("source_scope","season","week","target","role","period","venue")
FIELDS=("source_records","exact_terms","witnessed_terms","recovered_terms","partial_terms","internal_terms","fixed_research_cases",
        "sides_both","sides_more_only","sides_less_only","sides_milestone","sides_unestablished","matched_points","matched_laws",
        "statistical_more","statistical_less","statistical_tie","statistical_dnp","statistical_unknown","use_unconfirmed",
        "numeric_value_without_qualified_grade","venue_settled")
ROLES=("QB","RB","WR","TE")
EXTRA={
 "team_first_five":("Team","Whole offense opening five credited carries"),
 "named_punter_punts":("Punter","Player credited punts; distinct from team count and punt submarkets"),
 "punts_inside_20":("Punter","Named punter punts finishing inside the 20"),
 "longest_punt":("Punter","Named punter longest credited punt"),
 "gross_punt_yards":("Punter","Named punter gross punt yards"),
 "punts_50plus":("Punter","Named punter credited punts of at least fifty yards"),
 "prizepicks_offensive_fantasy":("Offensive skill","Owner-supplied chart; separate scoring edition"),
 "prizepicks_kicker_fantasy":("Kicker","Owner-supplied kicker chart; separate scoring edition"),
 "team_pass_yd":("Team","Team period passing yards"),"team_rush_yd":("Team","Team period rushing yards"),
}
CLASS_FIELDS={"witnessed":"witnessed_terms","recovered":"recovered_terms","partial":"partial_terms","internal":"internal_terms","fixed":"fixed_research_cases"}


def number(x):
    return type(x) in (int,float)


def counts(r):
    kind=r["kind"]
    is_term=number(r.get("line"))
    c=Counter(source_records=1)
    c[CLASS_FIELDS[kind]]=1
    if is_term and kind in ("witnessed","recovered"):
        c["exact_terms"]=1
    if kind!="fixed":
        sides=frozenset(r.get("sides") or ())
        if not sides:side_class="sides_unestablished"
        elif sides=={"at_least"}:side_class="sides_milestone"
        elif sides=={"over","under"}:side_class="sides_both"
        elif sides=={"over"}:side_class="sides_more_only"
        elif sides=={"under"}:side_class="sides_less_only"
        else:raise ValueError("Unknown side semantics")
        c[side_class]=1
    c["matched_points"]=int(is_term and number(r.get("score_point")))
    c["matched_laws"]=int(is_term and bool(r.get("law")))
    if r.get("venue_settlement") not in (None,"unknown","unverified"):c["venue_settled"]=1
    if r.get("action") is not None:raise ValueError("Existing action requires a separately qualified settlement case")
    if not is_term:return c
    state=r.get("outcome_state")
    y=r.get("actual")
    if state=="statistical DNP":
        c["statistical_dnp"]=1
    elif state=="qualified offensive appearance" and number(y):
        lhs,rhs=Fraction(str(y)),Fraction(str(r["line"]))
        c["statistical_more" if lhs>rhs else "statistical_less" if lhs<rhs else "statistical_tie"]=1
    elif state=="known statistical outcome; offensive use unconfirmed":
        c["use_unconfirmed"]=1
    else:
        c["statistical_unknown"]=1
        if number(y):c["numeric_value_without_qualified_grade"]=1
    return c


def role_targets(role,targets):
    if role=="Team":return ("punts","punts_forced","team_first_five","team_pass_yd","team_rush_yd")
    def applicable(r):
        k,roles=r["id"],r["role"]
        if k in ("pass_yd","pass_td","pass_cmp","pass_att","pass_int"):return role=="QB"
        if k in ("rush_yd","rush_att"):return role in ("QB","RB","WR","TE")
        if k in ("rec","rec_yd","rush_rec_yd"):return role in ("RB","WR","TE")
        return role in roles.split() or roles in ("Inherited eligible scorers","Inherited roles","Eligible players","Player / teams")
    return tuple(r["id"] for r in targets if applicable(r))


def private_census(src,targets,coverage,eligible):
    """One subject-game entry listing tracked target IDs, availability and unknown-market-size semantics."""
    seen=set()
    for r in gz_records(src):
        actor=r.get("player") or r["team"]
        key=(r["season"],r["event"],r["role"],actor)
        if key in seen:raise ValueError("Duplicate positive-use target subject-game")
        seen.add(key)
        scope="Positive-use player-game research cohort" if r["role"]!="Team" else "Completed team-game research cohort"
        keys=role_targets(r["role"],targets)
        known=[k for k in keys if number(r["full"].get(k))]
        for target in keys:
            dims=(scope,r["season"],r["week"],target,r["role"],"FULL","PrizePicks")
            c=coverage[dims]
            c["sampled_research_opportunities"]+=1
            c["statistic_available_on_this_projection"]+=int(target in known)
            c["sampled_cases_without_matched_PrizePicks_quote"]+=1
            eligible[target,scope,r["role"]]+=1
        yield {k:v for k,v in r.items() if k!="full"}|dict(actor=actor,venue="PrizePicks",scope=scope,tracked=keys,
            available_statistic=known,source_outcomes={k:r["full"][k] for k in known},matched_venue_line=None,venue_market_size=None,
            reason="No native PrizePicks term in the retained Lab source families; separate official-article recovery cohort has a different population.")


def supplemental_census(inputs,coverage,eligible):
    """Use exact chart product and official individual punt subjects. Each input has a separate identity."""
    terms=(
        ("statistical-edition-1.ndjson.gz","e8a516a3884126202e621e884100fc6ae2f2c995d21791ad7fe3e62772155ffd"),
        ("credited-games.json.gz","988607f685645d2eef9d70b4d75bd28b7c78382429b9a8535237f0e3fff329ce"))
    for name,expected in terms:
        if digest(inputs/name)!=expected:
            raise ValueError("Changed independently owned football-statistic edition")
    def rows():
        for r in gz_records(inputs/terms[0][0]):
            yield ("Owner chart component cohort","prizepicks_"+("offensive" if r["product"]=="offense" else "kicker")+"_fantasy",
                   r["season"],r["week"],r["game"],r["player"],r["position"],r["score"],r["team"],r["opponent"])
        for r in read(inputs/terms[1][0])["cases"]:
            normalized={"first_five":"first_five_qualified","longest_completion":"longest_completion","longest_rush":"longest_rush",
                        "longest_reception":"longest_reception","team_punts":"punts","named_punts":"named_punter_punts"}[r["target"]]
            if r["target"]!="named_punts":
                yield ("Addendum A credited "+r["target"]+" cohort",normalized,r["season"],r["week"],r["event"],r["person"],r["position"],
                       r["value"] if r["state"]=="known" else None,r["team"],r["opponent"])
                if r["target"]=="first_five":
                    yield ("Addendum A credited first-five partial cohort","first_five_partial",r["season"],r["week"],r["event"],r["person"],
                           r["position"],r["partial"],r["team"],r["opponent"])
                continue
            for k in ("named_punter_punts","punts_inside_20","longest_punt","gross_punt_yards","punts_50plus"):
                yield ("Credited individual punt cohort", k,r["season"],r["week"],r["event"],r["person"],r["position"],
                       r["value"] if k=="named_punter_punts" and r["state"]=="known" else None,r["team"],r["opponent"])
    identities=set()
    for scope,k,season,week,event,person,role,actual,team,opp in rows():
        ident=(scope,k,season,event,person)
        if ident in identities:
            raise ValueError("Duplicate chart or named-punter player-game contract")
        identities.add(ident)
        d=coverage[scope,season,week,k,role,"FULL","PrizePicks"]
        d["sampled_research_opportunities"]+=1
        d["statistic_available_on_this_projection"]+=int(actual is not None)
        d["sampled_cases_without_matched_PrizePicks_quote"]+=1
        eligible[k,scope,role]+=1
        yield dict(season=season,week=week,actor=person,team=team,opponent=opp,event=event,role=role,
                   venue="PrizePicks",scope=scope,tracked=[k],available_statistic=[k] if actual is not None else [],
                   source_outcomes={k:actual} if actual is not None else {},matched_venue_line=None,venue_market_size=None)


def packed(row):
    return dict(zip(DIMENSIONS,row))


def calculate(inputs,public,private):
    public.mkdir(exist_ok=True,parents=True)
    private.mkdir(exist_ok=True,parents=True)
    if digest(inputs/"reopened.json")!=PROJECTION_SHA:raise ValueError("Historical-market source binding changed")
    manifest=json.loads((inputs/"reopened.json").read_bytes())
    for name,h in manifest["derived"].items():
        if digest(inputs/name)!=h:raise ValueError("Changed historical-market projection")
    reg=json.loads((ROOT/"registry/statistical-targets-v1.json").read_bytes())
    original=json.loads((ROOT/"reports/audit4/expanded-target-matrix.json").read_bytes())
    prior={r["id"]:r for r in original["targets"]}
    targets=reg["targets"]
    if set(prior)!={r["id"] for r in targets} or len(prior)!=53:raise ValueError("Changed 53-contract registry")
    coverage=defaultdict(Counter);sources=defaultdict(Counter);native_roles=defaultdict(Counter)
    source_tags=defaultdict(Counter)
    for r in gz_records(inputs/"native-terms.ndjson.gz"):
        if r["venue"]=="PrizePicks":raise ValueError("New native PrizePicks record requires controlled qualification before evaluation")
        dims=tuple(r[k] for k in DIMENSIONS);c=counts(r)
        coverage[dims].update(c);sources[r["source_scope"],r["venue"]].update(c)
        if r["kind"]!="fixed":
            native_roles[r["target"],r["role"]][r["venue"]]+=1
        if r.get("native_evidence"):
            source_tags[r["source_scope"]].update({r["native_evidence"]:1,
                                                    "original_method_presentations":r["native_method_rows"]})
    eligible=Counter()
    def research_subjects():
        yield from private_census(inputs/"positive-use-census.ndjson.gz",targets,coverage,eligible)
        yield from supplemental_census(inputs,coverage,eligible)
    put(private/"player-team-week-prizepicks-coverage.ndjson.gz",research_subjects(), immutable=True)
    # No native defender subject enumeration is authenticated in these specific player/role sources.
    # A missing subject list still warrants an explicit source-week row, with unknown denominator.
    source_weeks=sorted({(season,week) for (scope,season,week,target,role,period,venue) in coverage if venue=="PrizePicks"})
    unavailable=[r for r in targets if not any(t==r["id"] for t,_,_ in eligible)]
    for r in unavailable:
        for season,week in source_weeks:
            coverage["No qualified subject enumeration in this archive",season,week,r["id"],r["role"],"FULL","PrizePicks"].update(
                sampled_research_opportunities=None,statistic_available_on_this_projection=None,sampled_cases_without_matched_PrizePicks_quote=None)
    updated=[]
    for r in targets+[dict(id=k,role=v[0],definition=v[1]) for k,v in EXTRA.items()]:
        k=r["id"]
        updated.append(dict(id=k,role=r["role"],definition=r["definition"],original_53=k in prior,
                            original_statistical_stages=prior[k]["stages"] if k in prior else [],
                            eligible_subject_games_by_scope_and_role=[dict(source_scope=scope,role=role,subject_games=n) for (t,scope,role),n in sorted(eligible.items()) if t==k],
                            native_record_roles={role:dict(v) for (t,role),v in native_roles.items() if t==k},
                            captured_PrizePicks_terms_in_these_archives=0,PrizePicks_market_denominator=None,
                            statistical_product="Original role-disaggregated maximum or credit. See accompanying Addendum A expanded/scoring editions for newly verified data.",
                            qualification="Separate official historical articles, live access and football statistics each have their own contract. No matched eligible PrizePicks case from the retained provider boards."))
    report=dict(schema="s81a-retained-market-audit/1",source_implementation="34077f038d560d0d56b718e663065aa5203936ef",registry=updated,
        source_input_sha256=manifest["derived"],source_binding_sha256=PROJECTION_SHA,
        definitions={"strict":"Exact terms means a witnessed or recovered source-specific numerical term. The source must additionally match the venue for any venue-specific analysis.",
                     "partial":"A numerical quotation present in an otherwise unqualified historical edition or lacking a participant/variant/original quote time. A row remains labelled with its native venue.",
                     "overs":"Statistical More/Less/tie require a positive-use numerical grade under the Section 77 edition. Unknown includes sources whose graders are independently maintained or whose action/participation is unverified.",
                     "market_size":"Counts of player appearances and team games are sampled research denominators. No complete PrizePicks market-size denominator was provided for these historical slates.",
                     "compatibility":"matched_points = original literal provider explicitly tied to this archive frame; matched_laws = frozen contracted residual at that exact W5–12 term or saved expanded W13 law at that source term. Partial/cross-venue archives do not qualify a PrizePicks comparison.",
                     "sides":"Only retained native side evidence is counted. An inclusive one-sided milestone is not an ordinary More offer. Missing prices do not imply two available sides.",
                     "overlap":"Source-scope totals are independent inventories. Different Website editions, H1 references and analytical outputs overlap and cannot be added as distinct market opportunities."},
        prizepicks=dict(scope="Retained Lab source families only. Official article provenance is reported independently.",
                        witnessed=0,recovered=0,partial_native_terms=0,venue_settled=0,historical_market_size=None,
                        separate_official_article_report="source-status.json",
                        matched_points=0,matched_laws=0,first_six_gradable=0,coverage_fraction=None,
                        selection_result=None,brier=None,log_loss=None,scored_more=0,scored_less=0,scored_ties=0),
        coverage=[],source_panels=[],native_tiers={k:dict(v) for k,v in source_tags.items()},
        private_subject_game_census_sha256=digest(private/"player-team-week-prizepicks-coverage.ndjson.gz"),
        raw_source_bindings=manifest["files"],new_statistical_input_sha256={name:digest(inputs/name) for name in ("statistical-edition-1.ndjson.gz","credited-games.json.gz")})
    for k,c in sorted(coverage.items(),key=lambda kv:tuple(str(x) for x in kv[0])):
        report["coverage"].append(packed(k)|{n:c[n] for n in FIELDS}|{n:c[n] for n in
            ("sampled_research_opportunities","statistic_available_on_this_projection","sampled_cases_without_matched_PrizePicks_quote") if n in c})
    for (scope,venue),c in sorted(sources.items()):
        report["source_panels"].append(dict(source_scope=scope,venue=venue,**{n:c[n] for n in FIELDS}))
    target=public/"market-coverage.json";target.write_bytes(encode(report))
    return target


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs",type=Path,required=True)
    parser.add_argument("--public",type=Path,required=True)
    parser.add_argument("--private",type=Path,required=True)
    parser.add_argument("--extract-from",type=Path,help="Optional full-archive source re-extraction; projected input hashes are verified for ordinary offline replay.")
    args=parser.parse_args()
    if args.extract_from:extract(args.extract_from,args.inputs)
    path=calculate(args.inputs,args.public,args.private)
    print(path,digest(path))
