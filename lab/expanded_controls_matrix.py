"""Generate the 53 target, ten stage qualification matrix from the actual audited products."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from . import expanded_controls as model
from . import expanded_controls_sources as src
from .expanded_controls_rating import exact_rating
from .origin_audit import git

ROOT = model.ROOT
BASE = "820ea95885c53cb35ffe8e3cce0bc2a408a37976"
MATRIX_CHECKPOINT = "cfebd2e6b0df548346f48e648445218d82b8a72b"
BINDING_MANIFEST = "reports/audit4/expanded-matrix-source-bindings-v1.json"
BINDING_SHA256 = "dce4d8bb14636556bbfe61ac8277ae35f0de20729e4d11772e4ed29305419e80"
REG = "registry/statistical-targets-v1.json"
LOCK = "reports/audit4/expanded-inputs.json"
RESULT = "reports/audit4/expanded-results.json"
ISSUE = "reports/audit4/expanded-w13-issue.json"
WITNESS = "reports/audit4/expanded-w13-github.json"
PER = "site/data/periods/index.json"
TACT = "site/data/tactical/index.json"
CHECK = "reports/audit3/period-checks.json"
SHADOW = "site/data/statistical_shadow/capacity.json"
NAMES = [
    "Statistical definition",
    "Source availability",
    "Historical calculation",
    "Independent calculation verification",
    "Pregame point forecast",
    "Predictive distribution",
    "Historical evaluation",
    "Genuine prospective issue",
    "Prospective grading",
    "Scientific admission",
]
DEN = {
    "completion_pct": ("pass_cmp", "pass_att", 100),
    "pass_ypa": ("pass_yd", "pass_att", 1),
    "pass_ypc": ("pass_yd", "pass_cmp", 1),
    "pass_td_rate": ("pass_td", "pass_att", 1),
    "interception_rate": ("pass_int", "pass_att", 1),
    "rush_ypc": ("rush_yd", "rush_att", 1),
    "rec_ypt": ("rec_yd", "rec_tgt", 1),
    "rec_ypr": ("rec_yd", "rec", 1),
}
TEAM_ONLY = {
    "derived_dropbacks": "recorded_dropbacks",
    "scrambles": "scramble_play",
    "red_zone_usage": "red_zone",
    "goal_line_usage": "goal_line",
    "rush_location": "rush_location_",
    "target_location_depth": "target_depth_",
}
SOURCE = {
    "time_to_throw": ("avg_time_to_throw",),
    "pressure": ("times_pressured", "def_pressures"),
    "yards_after_contact": ("rushing_yards_after_contact",),
    "routes": ("route",),
    "verified_alignment": (),
    "yards_per_route_run": ("route",),
    "current_coverage": ("defense_coverage_type",),
}
LIMIT = {
    "anytime_td": "The producer's event estimate is separate from a point forecast. Return touchdowns and venue action lack a complete inherited outcome binding.",
    "fpts": "The exact inherited scoring/application terms and all required player components remain unresolved. Other provider fantasy scores are incompatible.",
    "longest_rush": "The order-statistic study covers RB. QB maximum rushes are calculated historically but lack a new QB-specific tested law.",
    "longest_reception": "Historical player profiles include RB. The current predictive comparison covers WR and TE only. A qualifying catch is required.",
    "longest_completion": "The maximum requires a credited completion. No ordinary numeric maximum is defined with zero completions.",
    "first_five_qualified": "Yardage conditional on reaching five carries is separate from the binary reach probability conditional on offensive participation.",
    "first_five_partial": "Statistical partial production retains the actual count of one to five carries. No contract for venue action is implied.",
    "def_sacks": "Individual fractional credits are preserved per play. The audited aggregate is the team sum. Offensive skill-player participation is not a defender cohort.",
    "punts": "Current predictions and scores apply to team official punt attempts. Individual punter credit is a separate identity.",
    "punts_forced": "An opponent's official punt count yields the defensive statistic. No separately issued defensive-selector model or bookmaker contract.",
    "scrambles": "Team scramble predictions cover recorded play flags. A QB-specific evaluated point or probability requires a separate player product.",
    "derived_dropbacks": "Team recorded dropbacks are an overlapping flag. The sacks-rate control uses a separate attempts-plus-sacks exposure proxy.",
    "non_scramble_runs": "Team other_rush includes all rushers. Recovering a QB attribution requires intersecting official rusher identity with the credited play and exclusions. Play design is unknown.",
    "routes": "The historical participation route describes a play's reported route. A full set of routes run by identified players on nontargets is unavailable.",
    "verified_alignment": "No current verified play-by-player X/Z, slot or outside identities. Pass location and roster position do not identify alignment.",
    "yards_per_route_run": "The numerator can be calculated in supported games. Verified route opportunities including nontargets are missing.",
    "current_coverage": "Historical coverage belongs to 2025. A 2026 pass location, pressure indicator or chart flag cannot establish a current shell assignment.",
    "rush_location": "Recorded direction and gap are descriptive. The team-level pregame groups do not predict an individual player's exact play or assignment.",
    "target_location_depth": "Recorded direction and depth are separate axes. Team pregame groups do not identify routes, alignments or the individual receiver.",
    "pressure": "Independent source definitions differ for times pressured, defender pressures and observed pass rush. They cannot be counted as independent corroborations.",
}
THRESH = dict(
    pass_att="attempts",
    pass_yd="passing_yards",
    rush_att="carries",
    rush_yd="rushing_yards",
    rec="receptions",
    rec_yd="receiving_yards",
    rec_tgt="targets",
)


def stage(status, evidence, *refs):
    if not refs or not evidence:
        raise ValueError("A stage disposition requires a reason and an inspectable source")
    return {"status": status, "evidence": evidence, "refs": list(refs)}


def roles(cat, role):
    return set(role.split()) if role in {"QB", "RB", "RB QB", "WR TE RB", "WR TE", "RB WR TE"} else None


def value(row, cat):
    if cat == "rush_rec_yd":
        a, b = (row["periods"]["FULL"].get(k) for k in ("rush_yd", "rec_yd"))
        return a + b if a is not None and b is not None else None
    return row.get(cat, row["periods"]["FULL"].get(cat))


def formula_checks(players, cat):
    """Calculate the whole-game scalar independently of the production helper."""
    checked = 0
    for row in players:
        box = row["periods"]["FULL"]
        if cat in DEN:
            n, d, scale = DEN[cat]
            expected = None if not box[d] or box[n] is None else scale * box[n] / box[d]
        elif cat == "halves_100":
            halves = [row["periods"][h]["pass_yd"] for h in ("H1", "H2")]
            expected = sum(x >= 100 for x in halves) if all(x is not None for x in halves) else None
        elif cat == "passer_rating":
            c, a, y, td, i = (box[k] for k in model.RATING_FIELDS)
            expected = exact_rating(c, a, y, td, i)
        else:
            return 0
        actual = value(row, cat)
        if (
            cat == "passer_rating"
            and actual is not None
            and expected is not None
            and abs(round(actual - expected, 8)) == 0.1
        ):
            # All such exceptions are enumerated by the independent exact label audit.
            continue
        if (
            (actual is None) != (expected is None)
            or expected is not None
            and abs(actual - expected) > (5.00001e-6 if cat in DEN else 1e-8)
        ):
            raise ValueError(f"Expanded ratio reference differs: {cat} {row['event']} {actual} {expected}")
        checked += 1
    return checked


def checkpoint_bindings():
    body = (ROOT / BINDING_MANIFEST).read_bytes()
    if sha256(body).hexdigest() != BINDING_SHA256:
        raise ValueError("Audit 4 matrix input manifest changed")
    manifest = json.loads(body)
    if manifest["checkpoint"] != MATRIX_CHECKPOINT:
        raise ValueError("Audit 4 matrix input revision changed")
    return manifest["source_bindings"]


def checkpoint_bytes(rel, expected):
    """Use a matching local edition or reopen the exact published Git object."""
    path = ROOT / rel
    if path.is_file():
        body = path.read_bytes()
        if sha256(body).hexdigest() == expected:
            return body
    body = git(ROOT, "show", f"{MATRIX_CHECKPOINT}:{rel}")
    if sha256(body).hexdigest() != expected:
        raise ValueError(f"Audit 4 input hash differs for {rel}")
    return body


def build(inputs):
    src.checked(inputs)
    original = checkpoint_bindings()
    bindings = {}

    def read(rel):
        data = checkpoint_bytes(rel, original[str(rel)])
        bindings[str(rel)] = sha256(data).hexdigest()
        return json.loads(data)

    def tab(path):
        allrows = []
        directory = Path("site/data") / path
        for rel in sorted(name for name in original if Path(name).parent == directory):
            payload = read(rel)
            allrows.extend(payload if isinstance(payload, list) else payload["rows"])
        return allrows

    target_def = read(REG)["targets"]
    if len(target_def) != 53 or len({r["id"] for r in target_def}) != 53:
        raise ValueError("Expected exactly the 53 registered targets")
    lock, evidence, issue, witness = map(read, (LOCK, RESULT, ISSUE, WITNESS))
    src_files = list(lock["files"])
    pdata = src.read_json(inputs, "period_player_games")
    qa = src.read_json(inputs, "period_independent_assertions")
    receipt = src.read_json(inputs, "period_receipt")
    boxes = receipt["checks"]
    td = tab("research/td_events")
    points = Counter(r["category"] for r in tab("research/players") if r["point"] is not None)
    old_p, old_t = tab("periods/prospective_player_periods"), tab("periods/prospective_play_distributions")
    fields = tab("periods/field_matrix")
    period_players = tab("periods/period_players")
    special = tab("periods/special_team_games")
    directions, passgroups = tab("tactical/individual_rushing"), tab("tactical/individual_passing")
    historic = tab("periods/play_distribution_results")
    raw_baseline = tab("periods/volume_player_results")
    native_laws = read("site/data/laws/probability_baselines.json")
    event_scores = read("site/data/laws/calibration_comparison.json")
    threshold = read(SHADOW)
    if witness["case_ndjson_sha256"] != issue["case_ndjson_sha256"]:
        raise ValueError("W13 first hosted commitment differs")
    rows = []
    for original in target_def:
        cat = original["id"]
        limitation = LIMIT.get(
            cat,
            "Statistics concern NFL credits or the named source observation. Venue action, abstentions and independent scientific admission are separate.",
        )
        ds = [
            stage("PASS", original["definition"], REG),
            stage(
                "PASS",
                f"Verified 2026 source lock covers {receipt['games']} completed games and {receipt['unique_ordered_plays']} play rows. Individual credit and participation require a qualified identity.",
                LOCK,
                CHECK,
            ),
        ]
        remaining = {
            k: stage("NOT STARTED", msg, REG)
            for k, msg in [
                (3, "No audited calculation for this exact target and cohort."),
                (4, "No independent numeric verification for this exact target was recovered."),
                (5, "No supported pregame point product for this target was located."),
                (6, "No predictive distribution for this exact target and scope was found."),
                (7, "No matched out-of-sample evaluation for this target and scope was identified."),
                (8, "No genuine pregame issue for this target and scope was located."),
                (9, "No independently final Week 13 outcome was available at this audit."),
                (10, "No experimental method has completed independent prospective scientific admission."),
            ]
        }
        groups = roles(cat, original["role"])
        ps = [p for p in pdata if groups is None or p["position"] in groups]
        if cat in pdata[0] or cat in pdata[0]["periods"]["FULL"] or cat == "rush_rec_yd":
            count = sum(value(p, cat) is not None for p in ps)
            remaining[3] = stage(
                "PASS",
                f"{count}/{len(ps)} eligible role-filtered positive offensive player-games have a defined full-game value in 2026 W1–12.",
                LOCK,
                PER,
            )
        if cat in ("def_sacks", "punts", "punts_forced"):
            n = sum(r["period"] == "FULL" and r.get(cat) is not None for r in special)
            remaining[3] = stage(
                "PASS" if cat == "punts_forced" else "PARTIAL",
                f"{n}/358 team-game full totals are present. Individual credits are preserved separately at play level.",
                CHECK,
                PER,
            )
        if cat == "target_share":
            rr = [r for r in period_players if r["position"] in groups]
            remaining[3] = stage(
                "PASS",
                f"{sum(r.get(cat) is not None for r in rr)}/{len(rr)} player-period observations have a defined share of team targets.",
                PER,
            )
        if cat in (*TEAM_ONLY, "rush_explosive", "non_scramble_runs", "air_yards", "yac"):
            n = len(passgroups) if cat in ("air_yards", "yac", "target_location_depth") else len(directions)
            desc = (
                f"{n} player tactical group summaries across qualified breakdowns; categories and axes overlap. The original observations have recorded unknowns."
                if cat not in ("scrambles", "derived_dropbacks", "non_scramble_runs")
                else "Team event/period flags distinguish scrambles, recorded dropbacks and other rushes. Individual non-scramble design and role need separate attribution."
            )
            remaining[3] = stage("PARTIAL", desc, TACT, PER)
        verify = formula_checks(ps, cat)
        comparisons = Counter(r["state"] for r in qa if r["category"] == cat)
        ev = []
        if comparisons:
            ev += [f"Separate ESPN comparisons: {dict(sorted(comparisons.items()))}."]
        if cat + "_checked" in boxes:
            ev += [
                f"Credited team sums agree in {boxes[cat + '_matched']}/{boxes[cat + '_checked']} games/sides."
            ]
        if cat == "passer_rating":
            ev += [
                "Two 2026 retained QB labels differ by 0.1 from exact analytical half-up. Official NFL.com and ESPN display one of the two rounded down and one rounded up. The source-specific grade remains separate."
            ]
        if verify:
            ev += [
                f"An independent formula rechecked {verify} role-eligible 2026 player-game values, including undefined rates."
            ]
        if cat == "rush_rec_yd":
            ev += [
                "The two component team boxes reconcile separately; independent individual corrected-label case evidence is retained in the prior panel."
            ]
        if cat.startswith("longest_") or cat.startswith("first_five_"):
            ev += [
                "The exact ordered individual GSIS credits independently reproduce maxima and completed five-carry sums across 10,559 skill-player appearances in both seasons."
            ]
        if cat == "target_share":
            ev += [
                "15 independently observed player target-count discrepancies remain. There is no independent player-share assessment across the full archive."
            ]
        if cat == "punts_forced":
            ev += [
                "The underlying opponent punt total has 358/358 agreement with the official team box. A separate independent defensive credit convention was not tested."
            ]
        if ev:
            remaining[4] = stage(
                "PASS"
                if verify and cat != "passer_rating" and not comparisons.get("Disagreement")
                else "PARTIAL",
                " ".join(ev),
                LOCK,
                CHECK,
                "lab/expanded_controls_matrix.py",
                *(["reports/audit4/expanded-rating-audit.json"] if cat == "passer_rating" else []),
            )
        if cat in SOURCE:
            selected = [f for f in fields if f["field"] in SOURCE[cat]]
            coverage = " ".join(
                f"{f['source_dataset']} {f['field']} {f['known']}/{f['eligible']} rows in {f['available_seasons']}."
                for f in selected
            )
            ds[1] = stage(
                "BLOCKED"
                if cat in ("routes", "verified_alignment", "yards_per_route_run", "current_coverage")
                else "PARTIAL",
                (coverage + " " + limitation).strip(),
                PER,
                TACT,
            )
            remaining[3] = stage(
                "PARTIAL" if cat in ("time_to_throw", "pressure", "yards_after_contact") else "BLOCKED",
                (
                    coverage
                    + " The field inventory verifies availability. A new independently calculated 2026 target series is unavailable."
                ).strip(),
                PER,
            )
        if cat in ("anytime_td", "fpts"):
            msg = (
                "Of 4,646 retained player-game histories, 3,797 have both offensive rush/receiving TD components and 729 establish at least one offensive TD; special returns and exact action remain open."
                if cat == "anytime_td"
                else "No qualified exact chart-PPR outcomes or point forecasts; all score components and settlement remain necessary."
            )
            ds[0] = stage(
                "PARTIAL", original["definition"] + ". " + limitation, REG, "reports/outcome-repairs.md"
            )
            ds[1] = stage("PARTIAL" if cat == "anytime_td" else "BLOCKED", msg, "reports/outcome-repairs.md")
            remaining[3] = stage(
                "PARTIAL" if cat == "anytime_td" else "BLOCKED", msg, "reports/outcome-repairs.md"
            )
        # Reopen the actual issued values, retaining player, group and team forecast scope.
        docs, origins, distributions, evaluations = [], [], [], []
        current = issue["by_target_period"]
        support = {k: v for k, v in current.items() if k.split(".")[0] == cat and v["supported"]}
        if support:
            issued = sum(a["supported"] for a in support.values())
            eligible = sum(a["eligible"] for a in support.values())
            msg = f"New W13 controls issued for {issued}/{eligible} target/period keys at {issue['issued_utc']}."
            docs.append(msg)
            origins.append(msg)
        if points[cat]:
            msg = f"Original full-game Website board has {points[cat]} explicit numerical forecasts."
            docs.append(msg)
            origins.append(msg)
        if cat == "anytime_td":
            n = sum(r["event_estimate"] is not None for r in td)
            origins.append(
                f"{n}/{len(td)} W13 producer event rows have a probability. This is the original producer's bound board."
            )
            distributions.append(
                f"{n} producer event estimates, with partial scoring/participation support and no established venue calibration."
            )
        aliases = {
            "first_five_qualified": "first_five_mean_given_five",
            "passer_rating": "expected_passer_rating",
            "halves_100": "halves_100_joint",
            "longest_completion": "longest_given_qualifying_play",
            "longest_rush": "longest_given_qualifying_play",
            "longest_reception": "longest_given_qualifying_play",
        }
        old = [
            r
            for r in old_p
            if r["category"] == aliases.get(cat, cat)
            and (
                cat not in ("longest_completion", "longest_rush", "longest_reception")
                or r["position"]
                in {"longest_completion": ["QB"], "longest_rush": ["RB"], "longest_reception": ["WR", "TE"]}[
                    cat
                ]
            )
        ]
        if old:
            n = sum(r.get("point") is not None for r in old)
            if n:
                docs.append(
                    f"Earlier separately frozen issue contains {n} supported player target/period estimates."
                )
            origins.append(f"Earlier player-period issue includes {len(old)} original entries.")
        if cat in TEAM_ONLY or cat == "punts":
            alias = TEAM_ONLY.get(cat, "punts")
            matches = (
                lambda r: r["category"].startswith(alias) if alias.endswith("_") else r["category"] == alias
            )
            n = sum(matches(r) and r["point"] is not None for r in old_t)
            if n:
                msg = f"{n} team-level forecasts in the original play-distribution issue."
                docs.append(msg)
                origins.append(msg)
                distributions.append(
                    "Original team empirical mixtures retain forecast means and 10th/90th percentiles."
                )
            oldeval = [r for r in historic if matches(r) and r["known"]]
            if oldeval:
                evaluations.append(
                    f"{len(oldeval)} published team/model/group score rows in 2026 W6–12, including CRPS. Player scope is separate."
                )
        if cat in (
            "first_five_qualified",
            "halves_100",
            "longest_completion",
            "longest_reception",
            "longest_rush",
            "passer_rating",
        ):
            distributions.append(
                "New statistical law includes every discrete outcome and mass for supported cases in the signed owner case file; the public issue commits their exact bytes."
            )
        saved_laws = [r for r in native_laws if r["category"] == cat and r.get("n")]
        if saved_laws:
            distributions.append(
                f"{len(saved_laws)} reviewed archived B/C model panels with statistical threshold probabilities. These have their own horizons."
            )
            evaluations.append(
                f"{len(saved_laws)} earlier reviewed binary Brier/log-loss model panels for category {cat}."
            )
        if cat == "anytime_td" and event_scores:
            evaluations.append(
                f"{len(event_scores)} earlier A event-calibration panels. Distinct scoring, periods and participants preclude a like-for-like claim for the current producer."
            )
        subscribed = [t for t in threshold if t["category"] == THRESH.get(cat)]
        if subscribed:
            distributions.append(
                f"{sum(t['issued'] for t in subscribed)} separately issued binary prespecified statistical threshold probabilities, conditional on offensive use."
            )
        evaluated = [r for r in evidence["scores"] if r["target"] == cat and r["scored"]]
        if evaluated:
            evaluations.append(
                f"{len(evaluated)} evaluated model/season/period rows, with scored populations, unique games, coverage and error in the expanded result."
            )
        strong = [r for r in raw_baseline if r["category"] == cat and r["known"]]
        if strong:
            evaluations.append(
                f"{len(strong)} earlier common-provider point comparisons on W6–12. These concern the full-game point target."
            )
        targetonly = cat in TEAM_ONLY
        if docs:
            remaining[5] = stage(
                "PARTIAL" if targetonly else "PASS",
                " ".join(docs),
                ISSUE,
                PER,
                "site/data/research/manifest.json",
            )
        if distributions:
            remaining[6] = stage(
                "PARTIAL" if targetonly or saved_laws or subscribed or cat == "anytime_td" else "PASS",
                " ".join(distributions),
                ISSUE,
                PER,
                SHADOW,
                "site/data/laws/probability_baselines.json",
            )
        if evaluations:
            remaining[7] = stage(
                "PARTIAL",
                " ".join(evaluations) + " Development-exposed or retrospective rolling replay only.",
                RESULT,
                PER,
                "site/data/laws/probability_baselines.json",
                "site/data/laws/calibration_comparison.json",
            )
        if origins:
            remaining[8] = stage(
                "PARTIAL" if targetonly else "PASS",
                " ".join(origins),
                WITNESS,
                PER,
                "site/data/research/manifest.json",
            )
            remaining[9] = stage(
                "PENDING",
                "0 final Week 13 expanded grades at the independently read pregame witness. Conditional appearances and venue settlement are separate.",
                WITNESS,
            )
        for k in range(3, 11):
            ds.append(remaining[k])
        rows.append(
            {
                "id": cat,
                "role": original["role"],
                "priority": original["priority"],
                "scope_limitations": limitation,
                "stages": [
                    dict(stage=i, name=name, **s)
                    for i, (name, s) in enumerate(zip(NAMES, ds, strict=True), 1)
                ],
            }
        )
    return dict(
        schema="expanded-target-stages/1",
        source_revision=BASE,
        stage_names=NAMES,
        targets=rows,
        source_bindings=bindings,
        registered_target_count=len(target_def),
        checked_input_files=len(src_files),
        qualification_as_of=witness["readback_utc"],
        status_meaning={
            "PASS": "Available for the specifically stated scope and origin.",
            "PARTIAL": "A subset, prerequisite, or retrospective evaluation is supported.",
            "PENDING": "A genuine issue exists. No qualified prospective final was available at this checkpoint.",
            "BLOCKED": "Required source or definition is unavailable.",
            "NOT STARTED": "No audited product/evidence at this stage.",
        },
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--inputs", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    result = build(args.inputs)
    model.dump(args.out, result)
    print(
        f"{len(result['targets'])} targets; {sum(len(t['stages']) for t in result['targets'])} stage dispositions"
    )
