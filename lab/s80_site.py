"""Publish the balanced selection study from allowlisted aggregate inputs."""
from collections import defaultdict
from pathlib import Path
import tempfile

from .rs_refresh import safe_repo_update
from .s77_site import HISTORICAL, LABELS, ROOT, interval, selected, source, write_study_pack

TABLES = {
    "balanced_policy": ("Over and Under selection performance", "Ranking-only holds each Website side pool fixed. Complete-policy gives each arm the same jointly available board, then each chooses its own sides. Compare the two arms within one challenger, scope, category and capacity. Each athlete occupies at most one slot per list. Statistical DNPs, pushes, unresolved and unfilled slots earn zero confirmed wins per requested slot."),
    "balanced_primary": ("First-six paired comparisons", "Historical challenger-minus-Website differences use each comparison’s jointly available board. Family-adjusted intervals preserve games and weeks as separate blocks. Prospective superiority has its own registered gates."),
    "balanced_bridge": ("Where Over and Under results changed", "Follow the same cases from Website to challenger. First reorder the original side pool, then allow challenger directions and gates. The two changes sum to the change in confirmed wins. Each total retains the requested slots."),
    "balanced_errors": ("Forecast error on the selected sides", "Signed margins and errors are oriented toward the selected side. Category rows use the statistic’s native unit. Pooled rows use Website category scales. Realized workloads and final errors describe historical results."),
    "balanced_history": ("History length by side", "Window zero includes all earlier same-season information. Calendar weeks and qualifying player appearances or defensive games use different clocks. Target weeks lists the evaluated weeks. Compare counts on matched masks to isolate a window effect."),
    "balanced_scoring": ("Probability quality on original statistical thresholds", "Each decisive half-point outcome contributes once to binary Over Brier and natural-log loss. Probabilities apply to statistical outcomes. A lower score measures probability quality. Ranking and whole-list performance have their own tables."),
    "balanced_reliability": ("Confidence and observed accuracy by side", "Mean confidence and observed statistical accuracy use the selected direction. The lower and upper columns delimit a probability bin. Cases recur across related methods."),
    "balanced_tickets": ("Complete first-six lists", "Count each complete all-hit list once. Report observed losses, incomplete grading and shared-game pairs separately. The local and contracted residual laws retain the same frozen orders."),
    "balanced_forward": ("Prospective Over and Under confirmation", "Raw and contracted-residual complete policies each face Website on both sides. The primary endpoint is confirmed wins per six requested slots. Admission requires eight independently witnessed fully observed weeks, forty contributing games, 48 requested slots per side, at least 90% finally qualifiable coverage per arm and favorable family-adjusted intervals under both block definitions."),
}

PUBLIC = """
scope comparison arm method category side capacity period support_status eligible supported requested filled wins losses dnp
push unknown unfilled athletes games weeks all_hit complete_graded abstentions accuracy correct_per_slot forecast_coverage
outcome_coverage lower upper reference_wins fixed_ranking_wins complete_policy_wins ranking_delta side_policy_delta total_delta
stage raw_margin half_increment full_increment actual_minus_full actual_margin earlier_matched point_matched known
raw_abs_error half_abs_error full_abs_error full_error half_error raw_error direction_flip_raw_full mean_earlier_dispersion
clock window contrast ref mask scheduled_weeks target_weeks qualifying_weeks tied directed unsupported
possible_correct_per_slot available graded issued issued_over issued_under mean_p_over observed_over over_calibration_gap
brier log_loss log_loss_state auc multiclass_sum_brier mae rmse bias no_forecast known_outcomes known_unconfirmed_use
zero_mass_actuals mean_confidence observed potential_all_hit observed_loss_lists fully_qualified_lists side_pool disagreement preference_abstained decided qualified_per_requested delta_lower delta_upper
week_ci_low week_ci_high game_ci_low game_ci_high fully_decided with_shared_game same_game_pairs
within_list_pairs website_wins challenger_wins delta game_low game_high week_low week_high
distinct_games requested_slots challenger_final_coverage website_final_coverage fully_observed_weeks gate_passed
support_qualified checked_at target_week observed_week registered_at registration_sha256 qualified_outcomes status state issue_count witnessed_weeks source_revision
""".split()
LABEL = dict(LABELS, scope="Comparison", comparison="Challenger", arm="Policy evaluated", period="Target period",
             requested="Requested slots", filled="Filled slots", correct_per_slot="Wins per requested slot",
             outcome_coverage="Outcome coverage", complete_graded="Fully graded lists", all_hit="All-hit lists",
             clock="Input history clock", window="Earlier observations", target_weeks="Evaluated weeks",
             qualifying_weeks="Weeks with support", support_status="Support", lower="Lower bound", upper="Upper bound",
             brier="Binary Over Brier", over_calibration_gap="Predicted minus observed Over rate",
             ranking_delta="Change from reranking", side_policy_delta="Change from side and eligibility", delta="Paired difference",
             game_low="Adjusted game low", game_high="Adjusted game high", week_low="Adjusted week low", week_high="Adjusted week high")
ALIASES = {"statistical_dnp":"dnp","pushes":"push","players":"athletes","distinct_athletes":"athletes",
           "fully_graded":"complete_graded","decided_accuracy":"accuracy","win":"wins","loss":"losses"}
DEFAULTS = {
    "balanced_policy":{"scope":"complete-policy","comparison":"raw-provider","category":"all","capacity":6,"mask":"Qualified side terms"},
    "balanced_bridge":{"method":"raw-provider","capacity":6}, "balanced_errors":{"category":"all","capacity":6,"method":"raw-provider"},
    "balanced_history":{"category":"all","capacity":6,"clock":"calendar","mask":"retained-threshold"},
    "balanced_scoring":{"category":"all","mask":"common"}, "balanced_tickets":{"category":"all","mask":"common"},
    "balanced_reliability":{"category":"all","mask":"common"},
}


def project(row):
    row = dict(row)
    for key, dest in ALIASES.items():
        if key in row and dest not in row:
            row[dest] = row[key]
    for key, dest in (("weeks","target_weeks"),("support_weeks","qualifying_weeks")):
        if isinstance(row.get(key), list):
            weeks = row.pop(key)
            if not all(type(week) is int and 1 <= week <= 18 for week in weeks):
                raise ValueError("Unexpected week list in public aggregate")
            row[dest] = ", ".join(map(str,weeks)) or "None"
            if key == "weeks":
                row["weeks"] = len(weeks)
    result = selected(row, *PUBLIC)
    if row.get("category") in {"fpts","anytime_td"} and not row.get("supported") and not row.get("graded"):
        result["support_status"] = "Exact statistical contract unqualified"
    elif "supported" in row:
        result["support_status"] = "Forecast support available" if row["supported"] else "No supported forecast"
    if isinstance(row.get("week"), int):
        result["week"] = row["week"]
    return result


def make_pack(reports, out):
    records, sources = defaultdict(list), {}
    def read(name):
        body, sources[name] = source(reports, name, section="section80")
        return body
    def add(table, name, row, status=HISTORICAL):
        data = project(row)
        if not data:
            raise ValueError(f"No aggregate fields for {table}")
        records[table].append(dict(data, season=row.get("season",2026), source_report=name, status=status))

    for prefix, mask in (("","Qualified side terms"),("policy-statistical/","Statistical sensitivity")):
        name = prefix + "policy-panels.json"
        panels = read(name)
        for vector in panels["rows"]:
            row = dict(zip(panels["columns"],vector,strict=True))
            add("balanced_policy",name,{**row,"mask":mask})
        name = prefix + "policy-weekly.csv.gz"
        dimension_keys = {"scope","comparison","arm","category","side","period"}
        for values in read(name):
            row = {}
            for key,value in values.items():
                if value not in ("", "None"):
                    row[key] = value if key in dimension_keys else float(value) if "." in value else int(value)
            row["week"] = int(row["period"].removeprefix("W"))
            add("balanced_policy",name,{**row,"mask":mask})
        paired_rows(prefix, mask, read, add)
    name = "mechanism-results.json"
    mechanisms = read(name)
    for key, table in (("bridges","balanced_bridge"),("error_components","balanced_errors")):
        for row in mechanisms[key]:
            add(table,name,row)
    name = "history-panels.ndjson.gz"
    for row in read(name):
        add("balanced_history",name,row)
    name = "history-summary.json"
    for row in read(name)["site_rows"]:
        if not row["weeks"]:
            add("balanced_history",name,row)
    name = "probability-results.json"
    scores = read(name)
    for key, table in (("probability","balanced_scoring"), ("selected_side_reliability","balanced_reliability"),
                       ("first_six","balanced_tickets")):
        for row in scores[key]:
            add(table,name,row)
    forward_rows(read, add, sources)
    for table, default in DEFAULTS.items():
        if not any(all(r.get(k)==v for k,v in default.items()) for r in records[table]):
            raise ValueError(f"Empty default filters in {table}: {default}")
    return write_study_pack(out, records, sources, TABLES, DEFAULTS, [],
                            {"balanced_policy":["category","scope","mask"], "balanced_history":["category","mask"]},
                            "section80", "Paired Over and Under selection research", {"balanced_forward"}, LABEL)


def paired_rows(prefix, mask, read, add):
    name = prefix + "policy-primary.json"
    for pair in read(name)["primary"]:
        row = dict(pair, **pair["paired"], website_wins=pair["arms"]["website"]["wins"],
                   challenger_wins=pair["arms"]["challenger"]["wins"],
                   requested=pair["arms"]["website"]["requested"], distinct_games=pair["distinct_selected_game_union"],
                   mask=mask)
        for axis in ("week","game"):
            interval(row,pair["intervals"][axis]["4"],axis+"_low",axis+"_high")
        add("balanced_primary", name, row)


def forward_rows(read, add, sources):
    registration = read("registration.json")
    digest = sources["registration.json"]["sha256"]
    if read("forward-registration-readback.json")["sha256"] != digest:
        raise ValueError("Prospective registration failed its immutable readback")
    name = "forward-confirmation.json"
    confirmation = read(name)
    if confirmation["registration_sha256"] != digest:
        raise ValueError("Prospective comparisons refer to a different registration")
    expected = {(r["challenger"],r["side"]) for r in registration["primary"]}
    if {(r["pair"],r["side"]) for r in confirmation["primary"]} != expected or len(confirmation["primary"]) != 4:
        raise ValueError("Incomplete prospective comparison family")
    for row in confirmation["primary"]:
        data = dict(row, season=None, method=row["pair"],capacity=6,registration_sha256=digest,
                    witnessed_weeks=confirmation["witnessed_weeks"])
        interval(data,row["bounds"],"lower","upper")
        for axis in ("week","game"):
            if row["intervals"]:
                interval(data,row["intervals"][axis]["4"],axis+"_low",axis+"_high")
        add("balanced_forward",name,data,confirmation["admission"])
    name = "forward-current.json"
    current = read(name)
    if current["registration_sha256"] != digest:
        raise ValueError("Current preflight refers to another prospective registration")
    add("balanced_forward",name,{"registration_sha256":digest, "state":current["state"], "season":current["season"],
                                "checked_at":current["checked_at"],"target_week":current["target_week"],
                                "observed_week":current["source"].get("observed_week"),
                                "witnessed_weeks":current["witnessed_weeks"]}, current["state"])


def build(reports=ROOT/"reports/section80", out=ROOT/"site/data/section80"):
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent,prefix=".section80-") as tmp:
        stage = Path(tmp)
        result = make_pack(reports,stage/"pack")
        safe_repo_update([(stage/"pack",out)],stage)
    return result


if __name__ == "__main__":
    for ds in build()["datasets"]:
        print(f"{ds['id']} {ds['rows']:,} aggregate rows")
