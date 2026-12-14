"""Curated public projections of the December 14 grade editions."""

from .s77_site import source, selected

TABLES = {
    "grade_editions": (
        "Website grades · initial and reconciled",
        "Compare the same original members and thresholds. Prior unknowns belong to the earlier grade. Pending games have separate counts. Every venue result remains unknown.",
    ),
    "frozen_outcomes": (
        "Lab · original Week 14 lists",
        "Select native for the registered source or supplemental for the separate gamebook review. The fitted lists share the parent offers. A pending slot prevents an all-hit result.",
    ),
    "frozen_metrics": (
        "Week 14 · errors and probability scores",
        "Lower MAE and binary Brier are better. Use the same mask, decision count and source edition. The Website O1 issue was an early shadow.",
    ),
    "historical_sides": (
        "Section 80 · raw versus Website by side",
        "Each arm had 48 requested slots. The 75 two-sided offers and 2,639 statistical lines support separate comparisons. Both raw advantages were on Overs.",
    ),
    "frozen_windows": (
        "Week 14 · registered history windows",
        "Calendar weeks and prior appearances use different clocks. These designs share the same games. A missing log loss with zero-mass errors means infinite loss.",
    ),
}
COLUMNS = """week edition study stage category mask mode method comparator arm selector side capacity requested selected
issued filled eligible opportunities common side_eligible abstentions unfilled wins losses dnp did_not_play push
unknown pending verified_zeros decided wins_per_slot accuracy all_hit prior_wins prior_losses prior_unknown prior_push
prior_dnp prior_grade issue ordered_membership_sha256 venue_unknown athletes games known paired available
binary_brier mae bias rmse log_loss zero_mass_errors scored_games mean_probability observed_rate
offers raw_wins raw_losses raw_dnp raw_unknown raw_filled raw_unfilled raw_abstentions website_wins website_losses
website_dnp website_unknown website_filled website_unfilled website_abstentions clock player_length defense_length
defense_family supported scored support_games zero_mass over_issued under_issued over_wins under_wins over_losses under_losses""".split()


def extend(folder, datasets, bindings, tables):
    def read(name):
        value, bindings[name] = source(folder, name, section="section86")
        return value

    def add(key, name, rows, **fields):
        for r in rows:
            result = selected(r | fields, *COLUMNS)
            datasets.setdefault(key, []).append(
                dict(season=2026, source_report=name, **result)
            )

    tables.update(TABLES)
    file = "website.json"
    website = read(file)
    for r in website["lists"]:
        if r["selected"] != sum(
            r[k]
            for k in (
                "wins",
                "losses",
                "push",
                "dnp",
                "did_not_play",
                "unknown",
                "pending",
            )
        ) or (
            r["selected"]
            != sum(
                r[k]
                for k in (
                    "prior_wins",
                    "prior_losses",
                    "prior_push",
                    "prior_dnp",
                    "prior_unknown",
                )
            )
        ):
            raise ValueError("Grade edition changed the list denominator")
    add("grade_editions", file, website["lists"], edition="Reconciled", study="Website")
    add(
        "frozen_outcomes",
        file,
        website["o1_lists"],
        study="O0/O1 early",
        week=14,
        edition="supplemental",
    )
    add(
        "frozen_metrics",
        file,
        website["o1_points"],
        study="Early QB",
        category="pass_yd",
        week=14,
        edition="supplemental",
    )
    add("historical_sides", file, website["s80"])
    for edition in ("native", "supplemental"):
        file = edition + ".json"
        grade = read(file)
        for n in (78, 84):
            add(
                "frozen_outcomes",
                file,
                grade[f"s{n}_lists"],
                study=f"Section {n}",
                week=14,
                edition=edition,
            )
        add(
            "frozen_metrics",
            file,
            grade["s84"],
            study="Section 84",
            week=14,
            edition=edition,
        )
        add(
            "frozen_metrics",
            file,
            grade["s79_ordinary"],
            study="Section 79",
            week=14,
            edition=edition,
        )
    add(
        "frozen_windows",
        "grid-panels.ndjson.gz",
        read("grid-panels.ndjson.gz"),
        week=14,
        edition="native",
    )
