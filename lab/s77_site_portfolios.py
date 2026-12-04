"""Translate registered pregrade selection and ticket policies without reopening their private legs."""

from .s77_portfolios import EXPOSURE_FIELDS, iter_aggregate
from .s77_site import HISTORICAL, INSUFFICIENT, add, selected
from .s77_site_windows import attributes

RANK = "ranked-results.json"
PORT = "portfolio-results.json"


def include(load, rows):
    registration = load("portfolio-registration.json")
    for code, definition in registration["rules"].items():
        add(
            rows,
            "window_qualification",
            {
                "season": 2026,
                "portfolio": code,
                "objective": "Registered portfolio construction",
                "status": "Registered research rule",
                "conclusion": definition,
            },
            source_name="portfolio-registration.json",
        )
    for code, sizes in registration["schedules"].items():
        add(
            rows,
            "window_qualification",
            {
                "season": 2026,
                "schedule": code,
                "objective": "Registered portfolio schedule",
                "status": "Registered research rule",
                "entries": len(sizes),
                "slots": sum(sizes),
                "conclusion": "Ordered ticket sizes " + ", ".join(map(str, sizes)),
            },
            source_name="portfolio-registration.json",
        )

    reg = {r["arm_id"]: attributes(r) for r in load("windows-results.json")["registry"]}
    origin = "Registered pre-slate statistical policy"
    for file, table in ((RANK, "window_ranked"), (PORT, "window_portfolios")):
        report = load(file)
        if {s["family"] for s in report["source_exactly_matched"]} != {
            "original_preslate"
        }:
            raise ValueError("Policy report combines multiple forecast origins")
        for r in iter_aggregate(report):
            model = r["method"]
            attrs = reg.get(model, {"model": model, "method": model})
            base = {
                **attrs,
                **selected(
                    r,
                    "window",
                    "side",
                    "category",
                    "eligible",
                    "selected",
                    "wins",
                    "losses",
                    "push",
                    "dnp",
                    "unknown",
                    "void",
                    "unfilled",
                    "represented_weeks",
                    "unavailable_weeks",
                ),
                "season": 2026,
                "origin": origin,
                "comparison": r["mask"],
                "eligibility": r["gate"],
                "status": HISTORICAL,
            }
            n = r["wins"] + r["losses"]
            if table == "window_ranked":
                cap = r["capacity"]
                eligible = r["eligible"]
                selection = (
                    "Ordinary directions"
                    if cap == "ordinary"
                    else f"First {cap}"
                    if cap != 12
                    else "Top 12"
                )
                base.update(
                    capacity=cap,
                    selection=selection,
                    scored=n,
                    observed_hit=r["wins"] / n if n else None,
                    coverage=r["selected"] / eligible if eligible else None,
                    **selected(
                        r,
                        "source_opportunities",
                        "fully_decisive_completed_lists",
                        "unfilled_lists",
                    ),
                    tickets_won=r["all_hit_completed_lists"],
                    tickets_lost=r["guaranteed_loss_completed_lists"],
                    tickets_unresolved=r["unresolved_completed_lists"],
                )
                if not r["selected"]:
                    base["status"] = INSUFFICIENT
            else:
                base.update(
                    portfolio=r["policy"],
                    schedule=r["schedule"],
                    ticket_size=r["size"],
                    selection="Rank-first portfolio",
                    tickets_won=r["all_hit"],
                    tickets_lost=r["guaranteed_loss"],
                    tickets_unresolved=r["unresolved"],
                    coverage=r["selected"] / r["slots"] if r["slots"] else None,
                    **selected(
                        r,
                        "entries",
                        "slots",
                        "full",
                        "full_decisive",
                        "unfilled_entries",
                        "loss_with_other_unresolved",
                        "incomplete_with_known_loss",
                        "weeks_with_confirmed_hit",
                        "weeks_zero_possible",
                        "weeks_zero_confirmed",
                        "weeks_with_unresolved_possible_hit",
                        *EXPOSURE_FIELDS,
                        "all_hit_diff_mean",
                        "all_hit_diff_lo",
                        "all_hit_diff_hi",
                        "hit_week_diff_mean",
                        "hit_week_diff_lo",
                        "hit_week_diff_hi",
                    ),
                )
                if not r["full"]:
                    base["status"] = INSUFFICIENT
            add(rows, table, base, source_name=file)
            # Curate direct within-procedure entry points. The full table contains every method, mask and capacity.
            if r["gate"] != "all" or r["mask"] != "own" or r["window"] != "W09-12":
                continue
            if (
                table == "window_ranked"
                and model in {"saved-website", "window-c08-combined", "saved-c-1_cal"}
                and r["category"] == "all"
                and r["capacity"] in {"ordinary", 6, 12}
            ):
                add(
                    rows,
                    "window_leaders",
                    {
                        **base,
                        "metric": "Decided side accuracy",
                        "value": base["observed_hit"],
                        "admitted": False,
                        "conclusion": "Each method uses its own issued direction and capacity",
                    },
                    source_name=file,
                )
            if (
                table == "window_portfolios"
                and model == "saved-website"
                and r["schedule"] == "3x6+10x2"
                and r["size"] == "all"
            ):
                add(
                    rows,
                    "window_leaders",
                    {
                        **base,
                        "metric": "Confirmed all-hit tickets",
                        "value": r["all_hit"],
                        "admitted": False,
                        "conclusion": "Realized statistical ticket count within this schedule",
                    },
                    source_name=file,
                )


def weekly_and_paired(load, rows):
    from .s77_portfolios import COUNT_FIELDS, RANK_FIELDS

    registry = {
        r["arm_id"]: attributes(r) for r in load("windows-results.json")["registry"]
    }

    for file in ("rank-weekly.ndjson.gz", "portfolio-weekly.ndjson.gz"):
        for r in load(file):
            w, gate, model, mask, side = r[:5]
            if mask not in {"own", "common"}:
                continue
            b = {
                **registry.get(model, {"model": model, "method": model}),
                "season": 2026,
                "week": w,
                "origin": "Registered pre-slate statistical policy",
                "category": "all",
                "model": model,
                "comparison": mask,
                "eligibility": gate,
                "side": side,
                "status": HISTORICAL,
            }
            if file.startswith("rank"):
                cat, cap, values = r[5:]
                if cat != "all" or cap not in {6, 12, "ordinary"}:
                    continue
                stats = dict(zip(RANK_FIELDS, values, strict=True))
                n = stats["wins"] + stats["losses"]
                b.update(
                    **stats,
                    capacity=cap,
                    selection="Ordinary directions"
                    if cap == "ordinary"
                    else "First 6"
                    if cap == 6
                    else "Top 12",
                    observed_hit=stats["wins"] / n if n else None,
                    scored=n,
                )
                if not stats["selected"]:
                    b["status"] = INSUFFICIENT
                add(rows, "window_ranked", b, source_name=file)
            else:
                schedule, policy, size, values, exposures = r[5:]
                if size != "all":
                    continue
                stats = dict(zip(COUNT_FIELDS, values, strict=True))
                b.update(
                    **stats,
                    portfolio=policy,
                    schedule=schedule,
                    ticket_size=size,
                    selection="Rank-first portfolio",
                    **dict(zip(EXPOSURE_FIELDS, exposures, strict=True)),
                    tickets_won=stats["all_hit"],
                    tickets_lost=stats["guaranteed_loss"],
                    tickets_unresolved=stats["unresolved"],
                )
                if not stats["full"]:
                    b["status"] = INSUFFICIENT
                add(rows, "window_portfolios", b, source_name=file)
    file = "portfolio-paired.json"
    data = load(file)
    for r in iter_aggregate(data):
        b = {
            **registry.get(
                r["candidate"], {"model": r["candidate"], "method": r["candidate"]}
            ),
            "season": 2026,
            "window": r["window"],
            "origin": "Registered pre-slate statistical policy",
            "model": r["candidate"],
            "reference": data["baseline"],
            "eligibility": r["gate"],
            "portfolio": r["policy"],
            "schedule": r["schedule"],
            "side": r["side"],
            "comparison": "Exact common original offers",
            "metric": "Mean weekly difference in confirmed all-hit tickets",
            "difference": r["all_hit_diff_mean"],
            "ci_low": r["all_hit_diff_lo"],
            "ci_high": r["all_hit_diff_hi"],
            "status": HISTORICAL if r["represented_weeks"] else INSUFFICIENT,
            **selected(
                r,
                "represented_weeks",
                "unavailable_weeks",
                "eligible_offer_weeks",
                "candidate_selected",
                "baseline_selected",
                "candidate_full",
                "baseline_full",
                "candidate_all_hit",
                "baseline_all_hit",
                "candidate_hit_weeks",
                "baseline_hit_weeks",
                "candidate_unresolved",
                "baseline_unresolved",
                "hit_week_diff_mean",
                "hit_week_diff_lo",
                "hit_week_diff_hi",
            ),
        }
        add(rows, "window_portfolio_pairs", b, source_name=file)


def repeated(load, rows):
    """Repeated occurrences retain the same outcome. A distinct winning ticket is counted once."""
    source_name = "portfolio-repeat.json"
    report = load(source_name)
    for r in iter_aggregate(report):
        add(
            rows,
            "window_portfolio_pairs",
            {
                "season": 2026,
                "origin": "Registered pre-slate statistical policy",
                "model": r["method"],
                "reference": "U · distinct ordered tickets",
                "portfolio": "Repeated identical tickets",
                "schedule": r["schedule"],
                "ticket_size": r["size"],
                "window": r["window"],
                "side": r["side"],
                "eligibility": r["gate"],
                "comparison": r["mask"],
                "metric": "Mean weekly all-hit difference, repeated minus distinct tickets",
                "candidate_all_hit": r["all_hit"],
                "baseline_all_hit": r["distinct_policy_all_hit"],
                "difference": r["all_hit_diff_mean"],
                "ci_low": r["all_hit_diff_lo"],
                "ci_high": r["all_hit_diff_hi"],
                "status": HISTORICAL if r["full"] else INSUFFICIENT,
                **selected(
                    r,
                    "entries",
                    "slots",
                    "selected",
                    "unfilled",
                    "full",
                    "wins",
                    "losses",
                    "push",
                    "dnp",
                    "unknown",
                    "void",
                    "guaranteed_loss",
                    "unresolved",
                    "distinct_completed_tickets",
                    "duplicate_completed_tickets",
                    "distinct_all_hit_tickets",
                    "max_entries_lost_simultaneously_one_player",
                    "max_entries_lost_simultaneously_one_game",
                    "mean_pair_jaccard",
                    "hhi_player",
                    "hhi_game",
                    "represented_weeks",
                    "unavailable_weeks",
                    "hit_week_diff_mean",
                    "hit_week_diff_lo",
                    "hit_week_diff_hi",
                ),
            },
            source_name=source_name,
        )
