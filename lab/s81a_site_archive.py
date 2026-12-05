"""Public aggregates for the separately recovered 2026 Weeks 2–3 line archive."""
from .s77_site import interval


def archive_rows(read, add, pooled):
    name = "licensed-archive.json"
    source = read(name)
    cohort = source["cohort"]
    common = dict(venue="PrizePicks", season=2026, period="Full game", source_scope="PropLine licensed historical sample",
        horizon="2026 Weeks 2–3", observed_at=source["release"]["huggingface"]["observed"],
        generated_at=source["release"]["huggingface_release"],
        status="Retrospective archive with source-reported quote clocks; venue settlement unverified")
    add("additional_licensed", name, dict(common, category="all", source_records=cohort["raw_rows"],
        observations=cohort["deduplicated_observations"], same_instant_pairs=cohort["two_side_same_instant_standard_terms"],
        player_game_categories=cohort["two_side_same_instant_player_game_categories"], athletes=cohort["distinct_athletes"],
        games=cohort["independent_games"], venue_settled=cohort["venue_settlements"]))
    for market in cohort["markets"]:
        add("additional_licensed", name, dict(common, category=market["category"], source_records=market["raw_sides"],
            observations=market["observations"], standard=market["standard"], active_known=market["active_known"],
            distinct_player_games=market["distinct_player_games"]))

    name = "recovered-results.json"
    results = read(name)
    for row in results["coherence"]:
        add("additional_coherence", name, dict(row, edition="Original recovered-line law"))
    note_name = "recovered-coherence-note.json"
    note = read(note_name)
    add("additional_coherence", note_name, dict(edition="Original recovered-line law", status=note["finding"]))
    for measure, table in (("coverage","additional_recovered_support"), ("population","additional_recovered_support"),
        ("ordinary","additional_recovered_selection"), ("probability","additional_recovered_probability"),
        ("points","additional_player_results"), ("selection","additional_recovered_selection"),
        ("paired","additional_recovered_effects"), ("reliability","additional_recovered_reliability")):
        for source_row in results[measure]:
            row = pooled(source_row)
            row["venue"] = "PrizePicks"
            row["status"] = "Retrospective forecast reconstruction at the archived origin"
            if measure == "paired":
                row.update(objective=source_row["primary"], method=source_row["challenger"],
                           frame="weekly-standard", variant="standard")
            elif measure in ("probability", "population"):
                states = source_row["states"]
                row.update(over=states.get("over",0), under=states.get("under",0), push=states.get("push",0),
                           dnp=states.get("dnp",0), unknown=states.get("unknown",0))
            elif measure == "ordinary":
                row["comparison"] = "ordinary directions"
            if measure == "points":
                row["stage"] = "Numerical forecast on recovered lines"
            for block in ("game","week"):
                interval(row, source_row.get(block + "_interval"), block + "_low", block + "_high")
            add(table, name, row)

    name = "recovered-coherence-sensitivity.json"
    sensitivity = read(name)
    spelling = {"original":"Original frozen law", "amended":"Post-score integer-line sensitivity"}
    for measure, stage in (("probability", "Probability sensitivity"), ("selection", "Selection sensitivity")):
        for row in sensitivity[measure]:
            identity = {k:v for k,v in row.items() if k not in spelling}
            for edition, label in spelling.items():
                add("additional_amendment", name, pooled(dict(identity | row[edition], stage=stage, edition=label)))
    for row in sensitivity["checks"]:
        add("additional_amendment", name, dict(row, stage="Integer-law checks", edition=spelling["amended"]))
    for row in sensitivity["order_changes"]:
        add("additional_amendment", name, dict(row, stage="Change in original memberships", edition=spelling["amended"]))
    for row in sensitivity["amended_coherence"]:
        add("additional_coherence", name, dict(row, edition=spelling["amended"]))

    name = "expanded-recovery.json"
    for row in read(name)["rows"]:
        add("additional_personal_history", name, dict(target=row["market"], status=row["status"],
            source_scope="Individual publisher pages", eligible=row["observations"], exact_terms=row["numeric_terms"],
            game_bound=row["game_bound"], supported_sides_verified=row["selectable_sides_verified"],
            venue_settled=row["settlements"]))
    name = "w13-partial-capture.json"
    witness = read(name)
    witness_binding = read("w13-partial-readback.json")
    add("additional_personal_history", name, dict(season=2026, week=witness["week"], source_records=1,
        source_scope="Separately observed upcoming publisher term", observed_at=witness["lab_retrieved"],
        generated_at=witness["publisher_last_observed"], scheduled_kickoff=witness["scheduled_kickoff"],
        prospective_issues_created=witness["prospective_issues_created"], issued=witness["forecasts_created"],
        source="https://github.com/NickNicky19/NFL-matchup-context-lab/commit/" + witness_binding["commit"],
        witnessed_at=witness_binding["readback_utc"], rule_status="Native square, side and action unverified", status=witness["offer_universe"]))

    name = "expanded-law-results.json"
    expanded = read(name)
    for row in expanded["populations"]:
        add("additional_personal_history", name, dict(pooled(row), source_records=row["source_rows"]))
    for row in expanded["scores"]:
        add("additional_personal_scores", name, pooled(row))
