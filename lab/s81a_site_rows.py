"""Source-specific projection into the public Addendum A aggregate tables."""


from .s77_site import interval
from .s81a_site_archive import archive_rows


def pooled(row):
    """A pooled cohort remains unassigned to any single NFL season."""
    row = dict(row)
    for clock in ("season", "week"):
        if row.get(clock) in (0, "all", "pooled", None):
            row.pop(clock, None)
    if isinstance(row.get("weeks"), list):
        weeks = row["weeks"]
        if not all(type(week) is int and 1 <= week <= 18 for week in weeks):
            raise ValueError("Unexpected weekly count in public output")
        row["weeks"] = len(set(weeks))
    return row


def collect(read, add):
    archive_rows(read, add, pooled)
    name = "expanded-results.json"
    expanded = read(name)
    for row in expanded["panels"]:
        add("additional_products", name, pooled(row))

    for row in expanded["paired"]:
        for method in ("personal_recent4", "league", "full_policy"):
            item = dict(season=row["season"], target=row["target"], method=method, stage="Numerical forecast",
                        games=row["games"], weeks=row["weeks"], athletes=row["athletes"], matched=row["matched"],
                        policy="All eligible with league fallback" if method=="full_policy" else "Matched earlier player history",
                        **row[method])
            add("additional_player_results", name, pooled(item))
        item = dict(season=row["season"], target=row["target"], stage="Paired numerical difference", method="personal_recent4",
                    reference="league", matched=row["matched"], difference=row["paired_mae"])
        interval(item, row["game_interval"], "game_low", "game_high")
        interval(item, row["week_interval"], "week_low", "week_high")
        add("additional_player_results", name, item)
    name = "ranking-supplement/extremes-w13-issue.json"
    extremes = read(name)
    for row in extremes["supported"]:
        add("additional_frozen", name, dict(season=2026, week=13, issued_at=extremes["issued_utc"],
            target=row["target"], position=row["role"], method=row["model"], supported=row["n"],
            status="Original separately persisted statistical forecasts"))
    name = "ranking-supplement/period-eval-w13-issue.json"
    periods = read(name)
    for target, count in periods["by_target"].items():
        add("additional_frozen", name, dict(season=2026, week=13, issued_at=periods["first_local_persistence_utc"],
            target=target, eligible=count, supported=periods["available_nonconstant_by_target"].get(target),
            method="Registered period and team controls", status="Original separately persisted statistical forecasts"))

    name = "scoring.json"
    for row in read(name)["rows"]:
        add("additional_scoring", name, pooled(row))
        for component, count in row["missing_components"].items():
            add("additional_components", name, dict(season=row["season"], product=row["product"],
                component=component, eligible=row["player_games"], missing_components_count=count))

    name = "scoring-reference.json"
    for row in read(name)["rows"]:
        common = dict(season=row["season"], target=row["product"] + " fantasy", supported=row["issued_pairs"],
                      matched=row["matched_complete"], games=row["games"], athletes=row["players"], weeks=row["weeks"])
        for method in ("personal", "position"):
            add("additional_player_results", name, pooled(dict(common, **row[method], method=method,
                stage="Numerical forecast", status="Historical fantasy scoring controls; venue settlement unknown")))
        item = pooled(dict(common, method="personal", reference="position", stage="Paired MAE difference",
                           difference=row["paired_mae"]))
        interval(item, row["game_interval"], "game_low", "game_high")
        interval(item, row["week_interval"], "week_low", "week_high")
        add("additional_player_results", name, item)

    name = "market-coverage.json"
    market = read(name)
    for row in market["coverage"]:
        add("additional_lines", name, pooled(row))
    for row in market["registry"]:
        cohorts = row["eligible_subject_games_by_scope_and_role"] or [
            {"role":row["role"], "source_scope":"No qualified subject-game count", "subject_games":None}]
        for cohort in cohorts:
            add("additional_registry", name, dict(target=row["id"], role=cohort["role"], contract=row["definition"],
                eligible=cohort["subject_games"], source_scope=cohort["source_scope"],
                witnessed_terms=row["captured_PrizePicks_terms_in_these_archives"],
                line_status="No venue market census" if row["PrizePicks_market_denominator"] is None
                else "Market population known", status=row["qualification"],
                forecast_status=row["statistical_product"]))

    name = "source-status.json"
    status = read(name)
    for rule in status["rules"]:
        add("additional_rules", name, rule)
    for source in status["market_support"]:
        add("additional_lines", name, dict(target=source["target"], source_scope="Later official editorial reads",
            venue="PrizePicks", source_records=source["quoted"], witnessed_terms=source["admitted_offers"],
            matched_points=source["matched_forecasts"], known=source["known"], statistical_more=source["more"],
            statistical_less=source["less"], statistical_tie=source["equal"], venue_settled=source["settled"],
            status="Partial original market terms; selected editorial examples"))
    capture = status["capture"]
    add("additional_rules", name, dict(topic="Native PrizePicks board coverage", status=capture["status"],
        finding=capture["scope"], source="Board-source retrieval and terms review"))

    name = "tactical-results.json"
    tactical = read(name)
    for row in tactical["situations"]:
        for play_type in ("pass", "rush"):
            count = row.get(play_type + "_epa_known")
            add("additional_efficiency", name, dict(season=row["season"], down=row["down"], distance=row["distance"],
                clock=row["clock"], field=row["field"], score_group=row["score"], play_type=play_type,
                plays=row["plays"], epa_count=count,
                epa_per_play=row[play_type + "_epa_sum"] / count if count else None))
    for row in tactical["team_style"]:
        add("additional_style", name, pooled(row))
    for row in tactical["team_metrics"]:
        add("additional_team_errors", name, pooled(row))
    for key, stage in (("points", "Numerical forecast"), ("probability", "Probability quality"),
                       ("selection", "Ranked selections and complete policy")):
        for row in tactical[key]:
            item = dict(pooled(row), stage=row.get("mode", stage), policy=row["population"], mask=row["mask"])
            if key == "points":
                item["matched"] = row["n"]
                item["target"] = "player targets" if row["method"].startswith("targets") else "receptions"
            elif key == "selection":
                item.update(wins=row["win"], losses=row["loss"])
            elif key == "probability":
                item.update(qualified=row["qualified"], supported=row["law_available"], dnp=row["statistical_dnp"])
            add("additional_player_results", name, item)
    for row in tactical["primary_team_difference"]:
        item = pooled(dict(row, target="neutral_dropback_share", method="analog", reference="offense",
            stage="Paired MAE difference", difference=row["delta_mae"]))
        interval(item, row["game_interval"], "game_low", "game_high")
        interval(item, row["week_interval"], "week_low", "week_high")
        add("additional_team_errors", name, item)
