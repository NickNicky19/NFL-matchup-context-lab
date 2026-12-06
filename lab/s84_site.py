"""Publish allowlisted fit comparisons, current punts and original statistical grades."""
from pathlib import Path
from tempfile import TemporaryDirectory
from .rs_refresh import safe_repo_update
from .s77_site import ROOT, source, write_study_pack
from .s83_site import public_row, PUBLIC_FIELDS, LABELS

TABLES = {
    "fit_points": ("Approved receiving-yard correction", "Original numeric forecasts on training, diagnostic and exposed replication cases. Compare the supported population and full policy with raw fallbacks separately."),
    "fit_probabilities": ("Approved reception calibration", "Binary half-point probabilities on qualified offensive appearances. Original offer weighting and athlete-game sensitivity have different denominators."),
    "fit_effects": ("Fitted methods against fixed controls", "Paired losses on identical cases. Negative differences favor the fitted candidate. Game and week intervals retain football dependence."),
    "fit_selections": ("First-six effects of calibration and point correction", "Fixed-side rankings change order within a common side pool. Complete policies can change side, membership and coverage. Every arm requests six slots."),
    "fit_reliability": ("Reception confidence and observed accuracy", "Predicted probabilities and observed frequencies on the stated historical population. Empty and small groups retain their actual support."),
    "current_punts": ("Current Week 13 team-punt outlook", "Half the earlier offense mean plus half the actual opponent's earlier punts forced. Complete Weeks 1–12 only, at least three known games per component. Expected team counts."),
    "current_grades": ("Original prospective issues at the current final-source check", "Frozen original issues retain every case and order. Count shared offers and games once when judging the amount of future evidence.")
}
PUNT_FIELDS = {
    "rank", "team", "opponent", "expected", "offense_mean", "forced_mean",
    "offense_games", "offense_known", "defense_games", "defense_known",
    "kickoff_america_chicago", "history_first_week", "history_last_week"
}
FIT_FIELDS = PUBLIC_FIELDS | set("""
    split period phase population frame comparison weighting model observations rows numeric supported fallback fallbacks
    binary_brier brier brier_binary binary_over_brier log_loss auc mean_probability observed_frequency
    over_bias probability_bias squared_error interval_lower interval_upper count n capacity
    mode comparator supported_decisions declined reason diagnostic replication lower upper coverage
    multiclass_sum_brier log_loss_infinite loss brier_gain mae_gain mean_predicted actual_rate category games athletes weeks
    requested_per_list lists selected filled correct confirmed correct_per_requested
    probability primary metric endpoints calibration_bin predicted actual cases units
    available fallback selected observed_utc other_side zero_offense unconfirmed zero_mass athlete_game_units issued abstentions mean_over observed_over
    parent_eligible possible_per_slot all_hit_upper complete_decided complete_qualified bin
""".split())

def scalar(row, fields):
    result = {k:v for k,v in row.items() if k in fields and not isinstance(v,(list,dict))}
    if isinstance(row.get("weeks"), list):
        result["weeks"] = ", ".join(map(str, row["weeks"]))
    for field,prefix in (("game_interval","game"),("week_interval","week")):
        if row.get(field) is not None:
            result[prefix+"_low"],result[prefix+"_high"]=row[field]
    return result

def build(reports=ROOT/"reports/section84", out=ROOT/"site/data/section84"):
    datasets, sources = {}, {}
    doc,sources["fit-site.json"]=source(reports,"fit-site.json",section="section84")
    for group,dataset in (("numerical","fit_points"),("probability","fit_probabilities"),("effects","fit_effects"),("selection","fit_selections"),("reliability","fit_reliability")):
        datasets[dataset]=[dict(scalar(r,FIT_FIELDS),source_report="fit-site.json") for r in doc[group]]
    doc,sources["punt-outlook.json"]=source(reports,"punt-outlook.json",section="section84")
    datasets["current_punts"]=[dict(scalar(r,PUNT_FIELDS),season=doc["season"],week=doc["week"],
        observed_utc=doc["observed_utc"],source_report="punt-outlook.json") for r in doc["remaining"]]
    doc,sources["grade-site.json"]=source(reports,"grade-site.json",section="section84")
    datasets["current_grades"]=[dict(scalar(r,FIT_FIELDS),source_report="grade-site.json") for r in doc["grades"]]
    out.parent.mkdir(parents=True,exist_ok=True)
    labels=dict(LABELS,expected="Expected team punts",offense_mean="Earlier offense mean",forced_mean="Earlier opponent punts forced",
        kickoff_america_chicago="Kickoff Central",offense_games="Earlier offense games",defense_games="Earlier defense games")
    with TemporaryDirectory(dir=out.parent) as folder:
        stage=Path(folder)
        result=write_study_pack(stage/"pack",datasets,sources,TABLES,{},[],{},"section84",
            "Two approved single fits and original prospective grading",{"current_punts","current_grades"},labels)
        safe_repo_update([(stage/"pack",out)],stage)
    return result

if __name__=="__main__":
    for item in build()["datasets"]:
        print(item["id"],item["rows"],"aggregate rows")
