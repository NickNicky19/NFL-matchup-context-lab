"""Historical policy objectives on their original masks and pre-existing weekly orders."""

from .a5_leader_scores import H1, H1_PERIOD, ratio, source

VIEW = {"final": "final", "later": "earlier_corrected", "original": "original"}
FIXED = {
    "website",
    "0_rank_only",
    "0.5_rank_only",
    "1_rank_only",
    "tactical_website_mask",
}
ELIGIBILITY = {
    "website": "Original full-strength Website eligibility and direction",
    "alpha_0": "Website no-adjustment eligibility and direction",
    "alpha_0.5": "Website half-strength eligibility and direction",
    "0": "C no-adjustment own eligibility and probability direction",
    "0.5": "C half-strength own eligibility and probability direction",
    "1": "C full-strength own eligibility and probability direction",
    "tactical_c0_mask": "C no-adjustment eligibility with tactical probability direction",
}


def selectors(data):
    by_key = {
        (r["view"], r["week"], r["side"], r["capacity"], r["model"]): r
        for r in data["selection_grades"]
    }
    if len(by_key) != len(data["selection_grades"]):
        raise ValueError("Repeated source selection key")
    for i, r in enumerate(data["selection_grades"]):
        k = r["capacity"]
        if (
            r["week"] is not None
        ):  # Source includes weekly rows and their exact pooled version.
            continue
        if r["model"] == "alpha_1":
            orig = by_key[r["view"], None, r["side"], k, "website"]
            if any(v != orig[key] for key, v in r.items() if key != "model"):
                raise ValueError(
                    "Full-strength Website alias differs in grades or capacity"
                )
            continue
        nominal = k * r["weeks"]
        if r["selected"] + r["unfilled"] != nominal or r["selected"] != sum(
            r[g] for g in ("wins", "losses", "push", "dnp", "unknown")
        ):
            raise ValueError("The frozen prefix does not reconcile to available slots")
        masks = []
        if r["model"] in FIXED:
            masks.append(
                (
                    "Same Website eligibility and side",
                    "Original full-strength Website eligibility and direction",
                )
            )
        if r["model"] in ELIGIBILITY:
            masks.append(
                ("Own procedure at equal weekly capacity", ELIGIBILITY[r["model"]])
            )
        if not masks:
            raise ValueError("Unclassified ranked selection method")
        for mask, eligibility in masks:
            base = dict(
                origin=H1,
                window=H1_PERIOD,
                season=2026,
                view=VIEW[r["view"]],
                category="all",
                period="Game",
                model=r["model"],
                side=r["side"],
                mask=mask,
                eligibility_rule=eligibility,
                capacity=k,
                eligible=None,
                scheduled_slots=nominal,
                issued=r["selected"],
                scored=r["decided"],
                unfilled=r["unfilled"],
                wins=r["wins"],
                losses=r["losses"],
                unknown=r["unknown"],
                dnp=r["dnp"],
                push=r["push"],
                games=r["games"],
                weeks=r["weeks"],
                observed_hit=ratio(r["wins"], r["decided"]),
                coverage=ratio(r["selected"], nominal),
                **source("probability-final-labels", "selection_grades", i),
            )
            yield (
                "leader_selections",
                dict(
                    base,
                    objective="Leg wins per scheduled slot",
                    direction="higher",
                    value=ratio(r["wins"], nominal),
                    detail="Decided hit rate excludes statistical DNPs, pushes and unknowns. The slot yield uses the full weekly capacity.",
                ),
            )
            if k in (6, 12):
                unfilled_tickets = r["weeks"] - sum(
                    r[f"tickets_{t}"] for t in ("won", "lost", "unresolved")
                )
                if unfilled_tickets < 0:
                    raise ValueError("Inconsistent ticket states")
                yield (
                    "leader_tickets",
                    dict(
                        base,
                        objective="All-hit tickets per scheduled week",
                        direction="higher",
                        value=ratio(r["tickets_won"], r["weeks"]),
                        tickets_won=r["tickets_won"],
                        tickets_lost=r["tickets_lost"],
                        tickets_unresolved=r["tickets_unresolved"],
                        tickets_unfilled=unfilled_tickets,
                        detail="One original ordered ticket per week. Leg counts and games belong to these tickets. No joint ticket probability or book disposition is qualified.",
                    ),
                )


def confidence(data):
    for i, r in enumerate(data["confidence"]):
        if r["group"] != "at_least":
            continue
        wins = round(r["graded"] * r["observed_hit"]) if r["graded"] else 0
        if r["graded"] and abs(wins / r["graded"] - r["observed_hit"]) > 1e-12:
            raise ValueError(
                "The observed frequency has no corresponding integral number of hits"
            )
        if r["issued"] != r["graded"] + r["unknown"] + r["statistical_dnp"]:
            raise ValueError(
                "Confidence tier does not conserve the original offer counts"
            )
        lo, hi = r.get("game_ci95") or [None, None]
        yield (
            "leader_confidence",
            dict(
                origin=H1,
                window=H1_PERIOD,
                season=2026,
                view=VIEW[r["view"]],
                category=r["category"],
                period="Game",
                mask="Each model’s selections above its minimum probability",
                model=r["arm"],
                side=r["side"],
                minimum_probability=r["low"],
                objective="Observed hit frequency",
                direction="coverage varies",
                value=r["observed_hit"],
                eligible=r["eligible"],
                issued=r["issued"],
                scored=r["graded"],
                wins=wins,
                losses=r["graded"] - wins,
                dnp=r["statistical_dnp"],
                unknown=r["unknown"],
                coverage=ratio(r["issued"], r["eligible"]),
                mean_probability=r["mean_named_probability_graded"],
                ci_low=lo,
                ci_high=hi,
                games=r["graded_games"],
                players=r["graded_players"],
                weeks=len(r["graded_weeks"]),
                **source("probability-final-labels", "confidence", i),
            ),
        )


def chosen_accuracy(data):
    for i, r in enumerate(data["score_panels"]):
        if r["view"] not in ("final", "earlier_corrected") or r["graded"] == 0:
            continue
        issued = r["available"] - r["direction_ties"]
        yield (
            "leader_ordinary",
            dict(
                origin=H1,
                window=H1_PERIOD,
                season=2026,
                view=r["view"],
                category=r["category"],
                period="Game",
                mask="Own chosen direction on the common H1 frame",
                side="chosen",
                model=r["arm"],
                objective="Wins per eligible offer",
                direction="higher",
                value=ratio(r["strict_correct"], r["eligible"]),
                eligible=r["eligible"],
                issued=issued,
                scored=r["strict_decided"],
                abstentions=r["eligible"] - issued,
                wins=r["strict_correct"],
                losses=r["strict_decided"] - r["strict_correct"],
                coverage=ratio(issued, r["eligible"]),
                observed_hit=ratio(r["strict_correct"], r["strict_decided"]),
                games=r["scored_games"],
                weeks=len(r["scored_weeks"]),
                detail="Strictly larger side, abstain at 0.50. Game and week counts describe the scored probability frame.",
                **source("probability-final-labels", "score_panels", i),
            ),
        )


def qualifications(data):
    final = next(r["final"] for r in data["revisions"] if r["category"] == "all")
    contracts = [
        ("Verified book action", "venue_action_qualified"),
        ("Verified exact venue settlements", "venue_settlements"),
    ]
    if any(final[k] for _, k in contracts):
        raise ValueError("The historical venue qualification requires a new edition")
    for title, key in contracts:
        yield (
            "leader_qualifications",
            dict(
                origin=H1,
                window=H1_PERIOD,
                season=2026,
                view="final",
                category="all",
                period="Game",
                model="Independent venue evidence",
                mask="Frozen half-point H1 offers",
                objective=title,
                direction="qualification",
                value=None,
                eligible=final["cases"],
                issued=0,
                scored=0,
                games=final["games"],
                weeks=len(final["weeks"]),
                detail="Zero verified venue records in the frame. Payment and void rules require separate venue-specific evidence.",
                **source("probability-final-labels", "revisions", 0),
            ),
        )
    for i, r in enumerate(data["unsupported"]):
        yield (
            "leader_qualifications",
            dict(
                origin=H1,
                window=H1_PERIOD,
                season=2026,
                view="final",
                category=r["category"],
                period="Game",
                model="No comparable saved law",
                mask="Frozen half-point H1 offers",
                objective="Exact statistical probability law",
                direction="qualification",
                value=None,
                eligible=r["cases"],
                issued=0,
                scored=0,
                detail=r["reason"],
                **source("probability-final-labels", "unsupported", i),
            ),
        )
