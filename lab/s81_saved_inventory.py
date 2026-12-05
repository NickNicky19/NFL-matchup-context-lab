"""Create the Section 81 method and mandatory-target inventory from frozen public evidence."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from .s77_windows import CATS, ROOT, digest, encode
from .s81_saved import C_METHODS, H1_PATH, PRIMARY, REF


def method(owner, names, status, categories, information, horizon, estimation, output, access, refs):
    return dict(owner=owner,methods=names,status=status,categories=categories,information=information,
                horizon=horizon,training_calibration=estimation,output=output,access_and_issuance=access,
                immutable_evidence=refs)


def projected(panel, **conditions):
    for values in panel["rows"]:
        row=dict(zip(panel["columns"],values))
        if all(row[k]==v for k,v in conditions.items()):
            yield row


def matrix(result, prior):
    rows=[]
    for category in CATS:
        blocker=prior["mandatory_empty_targets"].get("chart_ppr" if category=="fpts" else category)
        row=dict(category=category,historical_original_2026_W5_W12_archive_terms=prior["exact_offer_population"].get(category,0),
                 target="Exact external full-game half point, statistical positive offensive appearance",
                 historical_weeks=[9,10,11,12],sides=["over","under","mixed"],
                 qualification="Unsupported inherited offer contract" if blocker else "Development-exposed matched H1 statistical outcomes",
                 missing_evidence=blocker or "Historical timestamped pregame readback and authenticated action/settlement. Strict and broader offer support differ.")
        if blocker:
            row["sides"]=[]
            row["next_evidence"]=blocker["missing"]
        else:
            row["next_evidence"]="Independently witnessed identical upcoming board with both offered sides, same origin and terminal positive-use evidence."
        for frame in ("strict","broad"):
            rows_p=list(projected(result["probability"],category=category,frame=frame,policy="common-supported"))
            candidate=next(d for d in rows_p if d["method"]==PRIMARY)
            point_rows=list(projected(result["numerical"],category=category,frame=frame,policy="common-supported"))
            first_six=list(projected(result["selection"],category=category,frame=frame,policy="common-supported",capacity=6))
            row[frame]=dict(eligible=candidate["eligible"],positive_use_decided=candidate["graded"],
                            states=candidate["states"],graded_games=candidate["games"],
                            graded_athletes=candidate["athletes"],graded_weeks=candidate["weeks"],
                            probability={d["method"]:{k:d[k] for k in ("issued","graded","brier","log_loss","log_loss_state","auc","bias")} for d in rows_p if d["issued"]},
                            points={d["method"]:{k:d[k] for k in ("graded","mae","rmse","bias")} for d in point_rows if d["available"]},
                            six=[{k:d[k] for k in ("method","comparison","side","requested","filled","wins","losses","dnp","push","unknown","unconfirmed","unfilled","all_hit")} for d in first_six if d["method"] in (PRIMARY,"raw-provider","website",REF) and d["available"]])
        rows.append(row)
    return rows


def verify_native(evidence, freeze):
    transport = evidence / "section81/saved-source/C-H1-v1-probabilities.json.gz"
    retained = evidence / H1_PATH
    if digest(transport) != freeze["probabilities_sha256"] or digest(retained) != freeze["historical_tactical_metadata_sha256"]:
        raise ValueError("C H1 v1 pregrade source or retained transport changed")
    with gzip.open(transport, "rt") as raw:
        before = json.load(raw)
    later = json.loads(retained.read_bytes())
    indexed = {r["id"]: r for r in later}
    identifiers = {r["id"] for r in before}
    if len(before) != len(identifiers) or len(indexed) != len(later) or identifiers != set(indexed):
        raise ValueError("Duplicate or missing original C identity")
    fields = Counter()
    laws = Counter()
    for native in before:
        same = indexed[native["id"]]
        for key, value in native.items():
            if key not in same or same[key] != value:
                raise ValueError("Retained transport changed an original C H1 field")
            fields[key] += 1
        laws.update(k for k, value in native["probs"].items() if value is not None)
    return dict(schema="s81-original-C-probability-binding/1", original_commit=freeze["source_issue"],
                original_grade_commit=freeze["original_grades"], original_body_sha256=digest(transport),
                retained_case_sha256=digest(retained), distinct_ids=len(identifiers),
                field_equalities=dict(fields), available_native_laws=dict(laws),
                grade_inputs_from_pregrade_transport=0,
                origin_scope="Producer's historical H1 pregrade probability body. Calendar-week pregame publication of the C retrospective reconstruction is unwitnessed.")


def build(evidence,public):
    prior=json.loads((ROOT/"reports/section79/assets-and-targets.json").read_bytes())
    original=json.loads((ROOT/"reports/audit5/probability-registration.json").read_bytes())["freeze"]
    verification=verify_native(evidence,original)
    (public/"saved-source-verification.json").write_bytes(encode(verification))
    readback=evidence/"section81/coordination/public-readback.json"
    if digest(readback)!="6341a9a3913fbfeafe0ed19be21e575a2e0ec7eac897142d297cf5bca769af01":
        raise ValueError("Changed December 5 upstream readback")
    today=json.loads(readback.read_bytes())
    sources=today["public_methods_reopened"]
    old={s["url"]:s["sha256"] for s in prior["reopened"]}
    if {s["url"]:s["sha256"] for s in sources}!=old or len(sources)!=17:
        raise ValueError("Changed pinned cross-owner public method bodies")
    by_owner={o:[s["url"] for s in sources if s["owner"]==o] for o in ("A","B","C","Website")}
    accepted="34077f038d560d0d56b718e663065aa5203936ef"
    local=lambda path:f"https://github.com/NickNicky19/NFL-matchup-context-lab/blob/{accepted}/{path}"
    historical="2026 W9–12 H1, exact source-revision/offer key, favorable or unfavorable results retain historical exposure"
    terms="Ordinary ten supported original categories"
    private="Statistical half-points conditional on positive offensive use; restricted case records. Retained archived issue has no independent original pregame clock."
    C_refs=[local("reports/audit5/probability-registration.json"),*by_owner["C"][-3:]]
    stages=[
        method("Website",["raw-provider","half-classic","website"],"Archived numerical issues and reconstructed ranking re-executed",terms,
               "Literal provider and Classic verified-history-v3 none/half/full matchup. Native scales, rounding, original side and tie rules.",
               historical,"Provider training unobservable. Classic has fixed earlier-history peer rules.",
               "Points and side-aligned scaled-gap order; no calibrated probability implicit in point.",private,
               [local("reports/section80/policy-registration.json"),*by_owner["Website"]]),
        method("Website",["O1 context opportunity shadow"],"Registered separately; no matching executable O1 H1 case set in this comparison","QB passing yards",
               "Website-owned matchup opportunity shadow protocol","W14–18 separate live obligation","Owner-fixed protocol and prospective study",
               "Numerical challenger","Website owns protected weekly issues. Requires original common clock.",by_owner["Website"][:2]),
        method("C",[m for m in C_METHODS if m!="C-direct"],"Saved H1 v1 case vectors re-executed; smooth siblings are diagnostic only",terms,
               "Website raw/half/full centers and earlier played integer residual distributions; prior/smoothing or the W8 intercept calibration where registered.",
               historical,"W6–7 estimation, W8 calibration and frozen fallback, W9–12 readout.","Three-class UNDER/PUSH/OVER at observed threshold; half-point push is zero.",private,C_refs),
        method("C",["C-direct"],"Saved H1 full-Classic reception bins re-executed; 583 source terms","receptions",
               "Website full Classic and earlier category/threshold bin law. Distinct from native H2 direct boosting.",
               historical,"W6–7 frozen direct bins; W9–12 readout.","Direct statistical threshold probability",private,C_refs),
        method("Lab",["local-residual","contracted-residual"],"Saved S79 forecasts re-executed",terms,
               "Earlier literal-provider residual exceeds line minus raw. Match role, prior snap estimate ±15 and half–double raw magnitude. Category pseudocount, local pooling weight 16. Contracted p=.25+.5*local_p.",
               historical,"Expanding strictly earlier weeks. At least 20 category donors in four games. Fixed rules; zero fits here.",
               "Conditional threshold probability; rank may remain identical under contraction.",private,
               [local("lab/s79_residual.py"),local("reports/section79/forward-registration.json")]),
        method("Lab",["player-only","player50","receptions-current","receptions-prior","earlier-prevalence","neutral"],"Saved exact-rational controls re-executed",terms+"; prior/current carryover restricted here to receptions",
               "Earlier player outcomes, equal-game opponent law, one prior-season player history. Neutral=.5. Earlier prevalence is the S78/S80 edition.",
               historical,"Expanding same-season earlier information; prior1 uses 2025 where prior evidence qualifies. No estimated parameters here.",
               "Statistical event probability, own directions, and requested-side ordering",private,
               [local("reports/section78/carryover-registration.json"),local("lab/s80_policy.py")]),
        method("A",prior["methods"]["A"]["models"],"Native fitted and scored artifacts; zero source-fingerprint matches for exact H1 replay", "Native count and signed yardage categories, anytime TD",
               "Typed count, signed-yardage, separate participation, conditional production; native inputs and source family.",
               "Native decision clocks; zero matching native source fingerprints in the prior handoff.",
               "Protected native execution. Anytime TD 2023–24 scored on 10,157 supported labels. No new common-H1 fit or calibration.",
               "Conditional means, quantiles and some exact-offer probabilities","No compatible H1 case bodies. Conditional play alone does not establish original venue action.",by_owner["A"]),
        method("B",prior["methods"]["B"]["models"],"Native saved and graded outputs; zero qualified preslate matches on inspected direct/Leaf completion overlap","Native categories including completions and receiving yards",
               "Earlier native typed empirical Leaf counts, direct GLM, FTN; finite/Poisson mixture. Mean and lower-median functionals differ.",
               "H2 kickoff-left-limit, W13 native source; incompatible with H1 preslate.","Native cumulative W5–7 panels, later frozen source handoff. H1-equivalent estimation/calibration unavailable.",
               "Typed CDF and registered functionals","148 original shared completion terms/146 known; 69 nominal Website overlaps for each method. Different clock excludes all 69.",by_owner["B"]),
        method("C",["H1 v2"],"Qualified producer reports; no authorized native-body replay here",terms,
               "Native probability edition and private support; 505 historic panels across saved variants cannot be inverted into individual forecasts.",
               "Original W12 mask; a shared calendar label cannot authenticate a matching issue.",
               "W6–9 estimation, W10–11 calibration, W12 evaluation on 618 native opportunities.",
               "Private exact-threshold probabilities","Protected bodies and native grading remain C-owned. Need exact case probabilities, corrected outcome binding and original issue clock.",C_refs),
        method("C",["native M3","H-MULTI","Leaf/typed laws","count/yardage priors","monotone direct threshold boosting"],
               "Previously executed native methods or registered variants, individual status in CANDIDATES.json; no common qualified H1 body","Native supported player categories",
               "C archival workloads, target depth, opponent effects and native feature sets; overlapping rather than independent upstream evidence.",
               "Native H2 and owner-specific clock; historical horizon must match exactly.","Per-method settings and split IDs in C owner registration; no common H1 OOF matrix.",
               "Distributions, registered functionals or direct terms","Source code and native score records accessible. Private bodies require separate C disposition.",by_owner["C"]),
    ]
    for name,category,features,dates,output,path in [
        ("receiving-yardage-residual-ridge-proposal-v1","receiving yards","Tactical-minus-raw and equal-game peer-minus-raw, training RMS scaling, no intercept, fixed ridge.",
         "413 W6–8 training, 168 W9 diagnostic, 544 W10–12 exposed replication.","Point correction only","reports/audit5/advanced-fit-request.json"),
        ("proposed-reception-provider-error-calibration-v1","receptions","One fixed penalized constrained calibration of the saved local residual probability, athlete-game weighting.",
         "708 W6–8 observed training decisions from the W5–8 frame, 271 W9 diagnostic, 823 W10–12 exposed replication.","Exact-threshold probability","reports/section79/fit-request.json")]:
        stages.append(method("Lab",[name],"Owner-authorized specification. Zero charged fits as of the clock in fit-authority.json.",category,features,
                             "H1 subject to common future input and pregame readback.",dates,output,
                             "C-owned private nonduplication remains the per-fit gate. Terms/coefficients remain private where applicable.",
                             [local(path),"fit-authority.json","fit-preflight.json"]))
    result=json.loads((public/"saved-results.json").read_bytes())
    target=public/"saved-inventory.json"
    target.write_bytes(encode(dict(schema="s81-evidence-inventory/1",checked=today["checked"],
        readback_sha256=digest(readback),heads=today["heads"],reopened=sources,Section80_implementation=accepted,
        C_v1_original=original,source_grade_sha256=result["source_grade_sha256"],
        groups=stages,categories=matrix(result,prior),prospective="No newly witnessed prospective candidate or issue in the saved historical comparison. See forward-status.json for the separate original prospective registrations.",
        expanded=prior["expanded_targets"],scope="Public source readback qualifies documentation and identity. Private model equivalence, coverage at a new clock, consumer adoption and prospective predictive benefit each require separate evidence.")))
    return target


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence",type=Path,required=True)
    parser.add_argument("--public",type=Path,required=True)
    args=parser.parse_args()
    path=build(args.evidence,args.public)
    print(path,digest(path))
