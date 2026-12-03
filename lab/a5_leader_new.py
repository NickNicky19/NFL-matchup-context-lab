"""New fifth-audit panels use their registered, separately attributed historical comparisons."""

import hashlib
import json
from .a5_leader_scores import H1_PERIOD, ratio, scored_data, source
from .a5_leader_policies import VIEW, confidence

PROB_ORIGIN = "Audit 5 fixed historical H1 replay"
EXP_ORIGIN = "Audit 5 strongest earlier-week controls"
LOCAL_LOCKS = {
    "advanced-results": "cfec67007cb91e04beff32aa90cf8fd50a05454b875f1e412774ff9a35447a0b",
    "probability-results": "380c9eb418f9e43d621b2c7e9b073522e2e5b1c52c61f9c22c32a49f9c55bbf7",
    "probability-confidence": "6db10be1e0b5c9addee0de5cb03092dd270e28d9c5f5b9f6507fdf2ff009c337",
    "expanded-results": "45b12557ecdad7fa677331e4ce2baa75318053fb891e3aac76a29e97d4a41d68",
}
ARMS = {"neutral", "1_cal", "0_cal", "fixed_half_deviation", "same_issue_centered_half"}


def extend(root, by_type, refs):
    data = {}
    for name, sha in LOCAL_LOCKS.items():
        raw = (root / (name + ".json")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != sha:
            raise ValueError("Audit 5 leaderboard source changed: " + name)
        blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        refs[name] = {
            "sha256": sha,
            "git_blob": blob,
            "url": f"https://github.com/NickNicky19/NFL-matchup-context-lab/blob/05eedd1d2a7caff70432c23b06cee87017cb3762/reports/audit5/{name}.json",
        }
        data[name] = json.loads(raw)
    for i, r in enumerate(data["advanced-results"]["comparison"]):
        for model, vals in r["scores"].items():
            frame = r["scoring"]
            for metric in scored_data(vals, ("mae", "rmse", "bias")):
                row = dict(
                    origin="Audit 5 earlier-week yardage consensus",
                    window="2026 W6–12",
                    season=2026,
                    view="Final provider statistical grades",
                    category=r["category"],
                    period="Game",
                    mask="Both prior opponent features and a literal provider point",
                    model=model,
                    eligible=r["eligible"]["cases"],
                    issued=r["available"]["cases"],
                    scored=frame["cases"],
                    games=frame["games"],
                    players=frame["distinct_players"],
                    weeks=frame["weeks"],
                    source="advanced-results",
                    source_record=f"/comparison/{i}/scores/{model}",
                    **metric,
                )
                if model == "median" and metric["objective"] == "MAE":
                    pair = r["median_minus_comparator"]["none"]
                    row.update(
                        reference="none",
                        paired_delta=pair["delta_mae"],
                        ci_low=pair["game"][0],
                        ci_high=pair["game"][1],
                        interval="Registered equal-game cluster interval against the raw provider",
                    )
                by_type["leader_points"].append(row)
    h1 = data["probability-results"]
    for i, r in enumerate(h1["score_panels"]):
        if r["arm"] not in ARMS or not r["graded"]:
            continue
        if r["graded"] != r["known_outcomes"]:
            raise ValueError(
                "Numerical H1 challenger lacks complete coverage of this graded frame"
            )
        base = dict(
            origin=PROB_ORIGIN,
            window=H1_PERIOD,
            season=2026,
            view=VIEW[r["view"]],
            category=r["category"],
            period="Game",
            mask="Same decisive H1 cases, fixed dispersion study",
            model=r["arm"],
            eligible=r["eligible"],
            issued=r["available"],
            scored=r["graded"],
            games=r["scored_games"],
            players=r["scored_players"],
            weeks=len(r["scored_weeks"]),
            detail="Original frozen laws are fixed controls for two later retrospective contractions. W8 intercept support and exact offers stay fixed.",
            **source("probability-results", "score_panels", i),
        )
        for k, metric in [
            ("binary_brier", "Binary Over Brier"),
            ("natural_log_loss", "Binary natural-log loss"),
        ]:
            by_type["leader_distributions"].append(
                dict(
                    base,
                    objective=metric,
                    direction="lower",
                    value=r[k],
                    value_state="Positive infinity"
                    if k == "natural_log_loss" and r["infinite_log_loss"]
                    else "Finite",
                )
            )
    for i, r in enumerate(h1["ordinary_directions"]):
        by_type["leader_ordinary"].append(
            dict(
                origin=PROB_ORIGIN,
                window=H1_PERIOD,
                season=2026,
                view=VIEW[r["view"]],
                category="all",
                period="Game",
                mask="Own strict direction on the common H1 frame",
                side=r["side"],
                model=r["arm"],
                objective="Wins per eligible offer",
                direction="higher",
                value=ratio(r["wins"], r["eligible"]),
                eligible=r["eligible"],
                issued=r["issued"],
                scored=r["graded"],
                wins=r["wins"],
                losses=r["losses"],
                unknown=r["unresolved"],
                dnp=r["dnp"],
                abstentions=r["tied"] + r["source_missing"],
                observed_hit=ratio(r["wins"], r["graded"]),
                coverage=ratio(r["issued"], r["eligible"]),
                ci_low=r["game_ci95"][0] if r["game_ci95"] else None,
                ci_high=r["game_ci95"][1] if r["game_ci95"] else None,
                interval="95% game-block interval for decided hit rate",
                games=r["games"],
                players=r["players"],
                weeks=4,
                **source("probability-results", "ordinary_directions", i),
            )
        )
    for _, r in confidence({"confidence": data["probability-confidence"]}):
        r.update(
            origin=PROB_ORIGIN,
            source="probability-confidence",
            source_record=r["source_record"].removeprefix("/confidence"),
            mask="Own confidence subset, fixed dispersion study",
        )
        by_type["leader_confidence"].append(r)
    for i, c in enumerate(data["expanded-results"]["primary"]):
        for which in ("baseline", "candidate"):
            vals = c[which + "_scores"]
            base = dict(
                origin=EXP_ORIGIN,
                window=f"{c['season']} W6–{18 if c['season'] == 2025 else 12}",
                season=c["season"],
                view="Audit 5 expanded historical labels",
                category=c["target"],
                period="GAME",
                mask=c["contrast"] + " paired controls",
                model=c[which],
                eligible=c["frame"],
                issued=c["both_forecasts"],
                scored=c["both_scored"],
                games=c["games"],
                players=c["players"],
                weeks=c["weeks"],
                source="expanded-results",
                source_record=f"/primary/{i}/{which}_scores",
            )
            for metric in scored_data(
                vals, ("mae", "rmse", "bias", "brier", "log_loss", "crps")
            ):
                obj = metric["objective"]
                target = (
                    "leader_points"
                    if obj in ("MAE", "RMSE", "Absolute bias")
                    else "leader_distributions"
                )
                row = dict(base, **metric)
                if (
                    which == "candidate"
                    and obj
                    == {"crps": "CRPS", "brier": "Three-class Brier (sum)"}[c["metric"]]
                ):
                    row.update(
                        reference=c["baseline"],
                        paired_delta=c["delta"],
                        ci_low=c["game_ci"][0],
                        ci_high=c["game_ci"][1],
                        interval="Registered game-cluster interval for this primary contrast",
                    )
                by_type[target].append(row)
            for threshold in (20, 30):
                for key, objective in [
                    ("brier", "Binary threshold Brier"),
                    ("log_loss", "Binary threshold natural-log loss"),
                ]:
                    field = f"{key}_ge_{threshold}"
                    if field not in vals:
                        continue
                    failed = vals.get(field + "_infinite_cases", 0)
                    if vals[field] is not None or failed:
                        by_type["leader_distributions"].append(
                            dict(
                                base,
                                objective=f"{objective} (≥{threshold} yards)",
                                direction="lower",
                                value=vals[field],
                                value_state="Positive infinity" if failed else "Finite",
                                zero_mass_cases=failed,
                            )
                        )
