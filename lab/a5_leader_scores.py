"""Score panels on documented common cases. Keep the statistical contract in each key."""

H1 = "Session C frozen H1 retrospective replay"
PROVIDER = "Website archived literal provider forecasts"
ROLLING = "Strictly earlier same-season weeks, retrospective"
H1_PERIOD = "2026 W9–12"
PROVIDER_PERIOD = "2026 W6–12"


def ratio(a, b):
    return a / b if b else None


def source(name, collection, index):
    return {"source": name, "source_record": f"/{collection}/{index}"}


def scored_data(row, metrics):
    """Signed bias keeps its sign. Absolute bias is the separate minimization criterion."""
    for metric in metrics:
        value = row.get(metric)
        infinite = metric == "log_loss" and bool(row.get("infinite_log_loss"))
        if value is None and not infinite:
            continue
        yield {
            "objective": {
                "mae": "MAE",
                "rmse": "RMSE",
                "bias": "Absolute bias",
                "crps": "CRPS",
                "brier": "Three-class Brier (sum)",
                "log_loss": "Three-class natural-log loss",
            }.get(metric, metric),
            "value": abs(value) if metric == "bias" else value,
            "direction": "lower",
            "value_state": "Positive infinity" if infinite else "Finite",
            "signed_bias": row.get("bias"),
            "zero_mass_cases": row.get("infinite_log_loss")
            if metric == "log_loss"
            else None,
        }


def provider(results):
    for ix, r in enumerate(results["provider_point_scores_and_directions"]):
        base = dict(
            origin=PROVIDER,
            window=PROVIDER_PERIOD,
            season=2026,
            view=r["edition"],
            category=r["category"],
            period="Game",
            model=r["model"],
            eligible=r["population"],
            issued=r["available"],
            scored=r["scored"],
            games=r["games"],
            weeks=r["weeks"],
            **source("integrity-summary", "provider_point_scores_and_directions", ix),
        )
        for metric in scored_data(r, ("mae", "rmse", "bias")):
            yield (
                "leader_points",
                dict(base, mask="All literal common provider grades", **metric),
            )
        states = r["states"]
        if sum(states.values()) != r["population"]:
            raise ValueError("Provider decision totals differ from the literal frame")
        for side in ("over", "under"):
            wins, losses, unknown, dnp = (
                states.get(side + "_" + s, 0) for s in ("win", "loss", "unknown", "dnp")
            )
            issued = wins + losses + unknown + dnp
            yield (
                "leader_ordinary",
                dict(
                    base,
                    mask="Own direction on the common provider frame",
                    side=side,
                    objective="Wins per eligible offer",
                    value=ratio(wins, r["population"]),
                    direction="higher",
                    issued=issued,
                    scored=wins + losses,
                    wins=wins,
                    losses=losses,
                    unknown=unknown,
                    dnp=dnp,
                    push=0,
                    abstentions=states.get("abstain", 0),
                    coverage=ratio(issued, r["population"]),
                    observed_hit=ratio(wins, wins + losses),
                    detail="The other side and ties remain in the eligible denominator. Game counts cover the source category.",
                ),
            )


def opportunity(data):
    for key, metrics in [
        ("yardage", ("mae", "rmse", "bias")),
        ("opportunities", ("mae", "rmse", "bias", "crps")),
    ]:
        for i, r in enumerate(data[key]):
            base = dict(
                origin=ROLLING,
                window=PROVIDER_PERIOD,
                season=2026,
                view="Opportunity-dependence registered labels",
                category=r["category"],
                period="Game",
                model=r["model"],
                mask=r.get(
                    "cohort",
                    "Three positive prior player games and a literal provider point",
                ),
                eligible=r["eligible"],
                issued=r.get("forecast_available"),
                scored=r["matched"],
                games=r["games"],
                players=r["players"],
                weeks=r["weeks"],
                **source("opportunity-dependence", key, i),
            )
            if key == "opportunities":
                base["prior_yardage_laws"] = r["available_yardage_laws"]
            for metric in scored_data(r, metrics):
                ds = (
                    "leader_distributions"
                    if metric["objective"] == "CRPS"
                    else "leader_points"
                )
                yield ds, dict(base, **metric)


def expanded(data):
    for i, test in enumerate(data["comparisons"]):
        common = {test[a]["scored"] for a in ("baseline_matched", "challenger_matched")}
        if common != {test["matched"]}:
            raise ValueError("Expanded control lost matched membership")
        for arm in ("baseline_matched", "challenger_matched"):
            r = test[arm]
            base = dict(
                origin=ROLLING,
                window=f"{r['season']} W6–{18 if r['season'] == 2025 else 12}",
                season=r["season"],
                view="Expanded registered historical labels",
                category=r["target"],
                period=r["period"],
                model=r["model"],
                mask="Paired " + test["baseline"] + " / " + test["challenger"],
                eligible=r["eligible"],
                issued=r["available"],
                scored=r["scored"],
                games=r["games"],
                players=r["players"],
                weeks=r["weeks"],
                source="expanded-common-scores",
                source_record=f"/comparisons/{i}/{arm}",
            )
            for metric in scored_data(
                r, ("mae", "rmse", "bias", "crps", "brier", "log_loss")
            ):
                ds = (
                    "leader_points"
                    if metric["objective"] in ("MAE", "RMSE", "Absolute bias")
                    else "leader_distributions"
                )
                yield ds, dict(base, **metric)


def probabilities(data):
    counts = {
        (r["category"], k): r[k]
        for r in data["revisions"]
        for k in ("final", "earlier_corrected")
    }
    for i, r in enumerate(data["score_panels"]):
        if r["view"] not in ("final", "earlier_corrected") or not r["graded"]:
            continue
        facts = counts[r["category"], r["view"]]
        decisive = facts["OVER"] + facts["UNDER"]
        if r["known_outcomes"] != decisive or r["eligible"] != facts["cases"]:
            raise ValueError(
                "H1 matched label denominator differs from public immutable frame"
            )
        complete = r["graded"] == decisive
        mask = (
            "Every decisive exact H1 offer"
            if complete
            else f"{r['arm']} availability on decisive H1 offers"
        )
        base = dict(
            origin=H1,
            window=H1_PERIOD,
            season=2026,
            view=r["view"],
            category=r["category"],
            period="Game",
            mask=mask,
            model=r["arm"],
            eligible=r["eligible"],
            issued=r["available"],
            scored=r["graded"],
            weeks=len(r["scored_weeks"]),
            games=r["scored_games"],
            players=r["scored_players"],
            unknown=r["unknown_outcomes"],
            dnp=r["statistical_dnps"],
            coverage=ratio(r["available"], r["eligible"]),
            **source("probability-final-labels", "score_panels", i),
        )
        for field, metric in [
            ("binary_brier", "Binary Over Brier"),
            ("natural_log_loss", "Binary natural-log loss"),
        ]:
            infinite = field == "natural_log_loss" and r["infinite_log_loss"]
            yield (
                "leader_distributions",
                dict(
                    base,
                    objective=metric,
                    direction="lower",
                    value=r[field],
                    value_state="Positive infinity" if infinite else "Finite",
                    zero_mass_cases=r["zero_mass_contradictions"],
                ),
            )
            # The source paired direct against neutral on these precise, restricted cases.
            if not complete and r["arm"] == "direct":
                paired_view = "later" if r["view"] == "earlier_corrected" else r["view"]
                pair = next(
                    (
                        q
                        for q in data["matched_paired_differences"]
                        if (q["category"], q["view"], q["candidate"], q["reference"])
                        == (r["category"], paired_view, "direct", "neutral")
                    ),
                    None,
                )
                if not pair or pair["cases"] != r["graded"]:
                    raise ValueError(
                        "Missing neutral anchor for restricted direct classifier"
                    )
                import math

                neutral = 0.25 if field == "binary_brier" else math.log(2)
                delta = pair[
                    "binary_brier_difference"
                    if field == "binary_brier"
                    else "natural_log_loss_difference"
                ]
                if not math.isclose(
                    r[field] - neutral, delta, rel_tol=1e-8, abs_tol=1e-12
                ):
                    raise ValueError(
                        "Neutral anchor does not reproduce the exact paired score"
                    )
                yield (
                    "leader_distributions",
                    dict(
                        base,
                        model="neutral",
                        issued=r["available"],
                        objective=metric,
                        direction="lower",
                        value=neutral,
                        value_state="Finite",
                        detail="Neutral evaluated only where the direct procedure issued. Its eligible total describes the outer frame.",
                    ),
                )
