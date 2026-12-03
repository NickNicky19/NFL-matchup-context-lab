"""Partitioned public derivatives for period production, scientific results and the distinct prospective issue."""

from collections import defaultdict
from pathlib import Path
import argparse, json
from statistics import mean
from math import sqrt
from .chart_amendment import REL, FLAGS
from . import tactical_inputs as src
from .tactical_export import ASOF, SCORES
from .release import validate_pack
from .play_grade import load_packet
from .opportunity_allocation import load as load_allocation

LAB = "https://github.com/NickNicky19/NFL-matchup-context-lab"
REG = LAB + "/blob/53122cf/docs/registrations/play-distribution-period-v1.json"
ROLE = LAB + "/blob/0994032/docs/registrations/role-peer-control-v1.json"
GRID = LAB + "/blob/306190d/docs/registrations/offense-rank-vs-value-v1.json"
FIELD = LAB + "/blob/main/registry/period-field-sources-v1.json"
URL = LAB + "/blob/36037e3/docs/receipts/play-distribution-2026-w13-first.json"
COLUMNS = "team opponent event player player_id position gsis_id week season"
V = {
    "period_defense": (
        "Period production and efficiency",
        "Rank compares one position, category and period. Rank 1 allows the least defensive production or represents the highest interception pressure. Select offense to reverse the perspective. Opponent residuals use at least three earlier games, and each period carries its own denominator. OT covers only actual overtime games.",
        "team side position category period production_rank production efficiency_rank efficiency adjusted_rank adjusted adjusted_efficiency_rank adjusted_efficiency games known_games unknown verified_zeros opportunities game_appearances credited_period_participants adjusted_games status season week",
        REG,
    ),
    "period_players": (
        "Player quarter and half histories",
        "Observed statistical totals for verified offensive participants. A zero in a played quarter records zero credited output for that player. A player’s physical presence in every quarter is unobserved. H1 + H2 = regulation. Full game additionally includes played overtime.",
        COLUMNS
        + " period pass_yd pass_att pass_cmp pass_td sacks_taken sack_yards rush_att rush_yd rush_td rec rec_tgt rec_yd rec_td target_share",
        REG,
    ),
    "special_team_games": (
        "Team and opponent game and period statistics",
        "Read one team, game and period at a time. Punts are official attempts. Punt opportunities include blocked plays. Punts forced use the opposing team’s official attempts. Scoring splits classify the scoring play and keep conversions on their own unit. Offensive and defensive sacks use separate credits.",
        "team opponent event period plays drives pass_att rush_att sacks_taken sack_yards def_sacks punts punts_forced punt_opportunities punts_blocked aborted red_zone goal_line third_attempts third_converted third_rate score_points points_offense points_defense points_special points_unclassified week season",
        REG,
    ),
    "expanded_player_stats": (
        "Passing efficiency, longest plays and first-five carries",
        "NFL passer rating uses four bounded components and one decimal. First five means the player’s first five chronological credited carries, including losses. A short appearance retains its partial sum. Longest plays and ratios remain undefined without an eligible play or denominator.",
        COLUMNS
        + " passer_rating completion_pct pass_ypa pass_ypc pass_td_rate interception_rate rush_ypc rec_ypt rec_ypr longest_completion longest_reception longest_rush first_five_count first_five_partial first_five_qualified halves_100 h1_pass_yards h2_pass_yards offense_snaps appearance",
        REG,
    ),
    "prospective_play_distributions": (
        "Frozen Week 13 team play forecasts",
        "Each row was issued before kickoff. The mixture samples complete earlier team-game vectors, half from the offense and half from the opposing defense. Exclusive snaps share a joint sample. Contributing games are measured for each target. The frozen pool size includes games with missing values. Marginal 10th/90th percentiles need not add. Actuals and grades have a separate revision.",
        "team opponent category point share p10 p90 support_games pool_games source_mass share_denominator model event nflverse_game kickoff issuance cutoff season week status",
        URL,
    ),
    "coherent_player_opportunities": (
        "Frozen player shares of each team’s opportunity budget",
        "In each scenario, players plus all remaining or unassigned credits equal the team total. Each player mean includes earlier games without individual opportunities. Percentiles show variation across earlier scenario counts and shares. Pass attempts, rush attempts and targets have separate budgets. There is no venue action assumption.",
        "team opponent category player player_id position point team_budget share p10 p90 event kickoff issuance cutoff model status season week",
        LAB + "/blob/c8de9b6/docs/registrations/coherent-opportunity-allocation-v1.json",
    ),
    "prospective_player_periods": (
        "Frozen Week 13 player period controls",
        "Conditional on offensive appearance and at least three recent games for the same player, team and role. QB probabilities use both regulation halves from the same prior game. Longest-play and five-carry means condition on qualifying opportunities. Separate player means can exceed a team budget when added. Use the coherent opportunities table for team allocations. Unbound or lightly observed players abstain.",
        "player team opponent position category period point p0 p1 p2 prior_games player_id event kickoff issuance cutoff status season week",
        URL,
    ),
    "play_distribution_results": (
        "Team play-volume and period forecast errors",
        "Rolling W6–12 estimates use strictly earlier weeks. League, full offense history, last four offense games and a 50/50 offense/defense empirical mixture are scored on common team-games. Lower MAE and CRPS are better. Coverage measures the fraction inside the forecast 10th–90th percentile interval. Negative differences favor matchup conditioning.",
        "category model known games weeks mae delta_team game_low game_high rmse bias crps interval_coverage season status",
        REG,
    ),
    "role_peer_results": (
        "Comparable players weighted by workload and efficiency",
        "Same-position peers are weighted by similarity in prior workload and efficiency. Compare player-game and equal-NFL-game weighting against raw, half and full on identical rows. Equal-game minus raw MAE uses game- and week-block 99.5% intervals across ten categories.",
        SCORES,
        ROLE,
    ),
    "volume_player_results": (
        "Does forecast play volume improve player points?",
        "Scale the unchanged provider by the matchup-to-historical volume ratio with fixed limits. Raw, half, full and the volume arm share identical rows in each category. Negative paired MAE favors the candidate.",
        "category model available known unknown games weeks mae delta_raw rmse bias season status",
        REG,
    ),
    "halves_probability_results": (
        "Quarterback regulation-half probability scores",
        "The outcome is zero, one or two halves with at least 100 passing yards. Compare league QB history and the player’s last eight using multiclass-sum Brier and natural-log loss. A null log loss with positive infinite cases means true infinite loss.",
        "category model eligible known games weeks brier_sum log_loss infinite_cases season status",
        REG,
    ),
    "rank_magnitude_results": (
        "Offense versus defense ranks and numerical values",
        "Two top quartiles means top-quartile offensive production meets top-quartile defensive allowance using earlier weeks only. Compare offense alone, actual yardage means, and percentile ranks mapped to prior outcomes. Missing complete histories can eliminate an entire cohort.",
        "category cohort model known games weeks mae delta_magnitude low high rmse bias season status",
        GRID,
    ),
    "field_matrix": (
        "Field-level source coverage",
        "Each field is counted in its pinned source. Reported zeros and false flags include source codes. Unknowns and row availability remain explicit. Some datasets cover multiple seasons. Predictive credit requires a separate measured comparison.",
        "source_dataset field description available_seasons eligible known missing reported_zero_or_false coverage timing feature_test rights source_update observed_release_at source_sha256 status",
        FIELD,
    ),
    "target_contracts": (
        "Statistical target contracts",
        "The original twelve retain priority. Additional targets have separate official-credit, period, denominator and appearance rules. Each contract states whether a descriptive statistic or a forecast is available.",
        "id role priority definition qualification forecast periods source",
        REG,
    ),
}


def tables(inp, pkt):
    read = lambda n: json.loads((inp / (n + ".json")).read_bytes())
    squads = read("period_team_games")
    rows = read("period_player_games")
    lookup = {(r["event"], r["team"]): r for r in squads}
    crosswalk = defaultdict(set)
    for r in read("native_cases"):
        if r.get("gsis"):
            crosswalk[r["gsis"]].add(r["player_id"])
    profiles = []
    expanded = []
    for r in rows:
        ident = {k: r[k] for k in ("week", "event", "team", "opponent", "player", "gsis_id", "position")}
        ids = crosswalk[r["gsis_id"]]
        ident["player_id"] = next(iter(ids)) if len(ids) == 1 else None
        expanded.append(
            {
                **r,
                "player_id": ident["player_id"],
                "h1_pass_yards": r["periods"]["H1"]["pass_yd"],
                "h2_pass_yards": r["periods"]["H2"]["pass_yd"],
            }
        )
        for per, st in r["periods"].items():
            targets = lookup[r["event"], r["team"]]["periods"][per].get("rec_tgt", 0)
            profiles.append(
                dict(
                    ident,
                    **st,
                    period=per,
                    target_share=st["rec_tgt"] / targets if targets and st["rec_tgt"] is not None else None,
                )
            )
    teamlist = []
    for r in squads:
        for per, st in r["periods"].items():
            values = {
                k: st.get(k, 0)
                for k in V["special_team_games"][2].split()
                if k not in ("team", "opponent", "event", "period", "week", "season")
            }
            values["punts_forced"] = lookup[r["event"], r["opponent"]]["periods"][per].get("punts", 0)
            values["third_rate"] = (
                values["third_converted"] / values["third_attempts"] if values["third_attempts"] else None
            )
            teamlist.append(
                dict(
                    team=r["team"],
                    opponent=r["opponent"],
                    event=r["event"],
                    week=r["week"],
                    period=per,
                    **values,
                )
            )
    issued = dict(issuance=pkt["issued_utc"], cutoff=pkt["cutoff_utc"], season=2026, week=13)
    vector = {(r["event"], r["team"]): r["v"] for r in read("distribution_vectors")}

    def support(row):
        sample = pkt["sampling_support"][row["event"] + "/" + row["team"]]
        games = {
            ident.rsplit("/", 1)[0]
            for ident, _ in sample
            if vector[tuple(ident.rsplit("/", 1))].get(row["category"]) is not None
        }
        return dict(pool_games=row["support_games"], support_games=len(games))

    pre = [
        dict(
            r,
            **support(r),
            **issued,
            model=pkt["version"],
            status="Superseded FTN sample mask"
            if r["category"] in FLAGS
            else "Frozen pregame · statistical research",
        )
        for r in pkt["team_forecasts"]
    ]
    amendment = json.loads((src.ROOT / REL).read_bytes())
    for r in amendment["team_forecasts"]:
        pre.append(
            dict(
                r,
                model=amendment["version"],
                issuance=amendment["issued_utc"],
                cutoff=amendment["cutoff_utc"],
                week=13,
                season=2026,
                status="Corrected ordinary-play chart issue",
            )
        )
    results = read("distribution_scores")
    for r in results:
        if r["category"] in FLAGS:
            r["status"] = "Original chart sample mask · superseded"
    by_flag = defaultdict(list)
    for r in read("ftn_amendment_cases"):
        for arm, v in r["forecasts"].items():
            by_flag[r["category"], arm].append((r, v))
    for (k, arm), samples in sorted(by_flag.items()):
        err = [v["point"] - r["actual"] for r, v in samples]
        results.append(
            dict(
                category=k,
                model=arm,
                known=len(samples),
                games=len({r["event"] for r, v in samples}),
                weeks=len({r["week"] for r, v in samples}),
                season=2026,
                mae=mean(map(abs, err)),
                rmse=sqrt(mean(e * e for e in err)),
                bias=mean(err),
                crps=mean(v["crps"] for r, v in samples),
                delta_team=mean(
                    abs(v["point"] - r["actual"])
                    - abs(r["forecasts"]["offense_history"]["point"] - r["actual"])
                    for r, v in samples
                ),
                interval_coverage=mean(v["p10"] <= r["actual"] <= v["p90"] for r, v in samples),
                status="Corrected ordinary chart scope · exposed",
            )
        )
    ko = {r["event"]: r["kickoff"] for r in pre}
    pl = []
    for r in pkt["player_forecasts"]:
        identity = (
            {
                k: r[k]
                for k in (
                    "event",
                    "team",
                    "opponent",
                    "player",
                    "position",
                    "player_id",
                    "prior_games",
                    "status",
                )
            }
            | issued
            | {"kickoff": ko[r["event"]]}
        )
        if not r["forecasts"]:
            pl.append(dict(identity, category="All", period="Full game", point=None))
        for key, y in r["forecasts"].items():
            cat, _, per = key.partition(".")
            if isinstance(y, list):
                pl.append(dict(identity, category=cat, period="REG", p0=y[0], p1=y[1], p2=y[2]))
            else:
                pl.append(
                    dict(
                        identity,
                        category=cat,
                        period=per or "FULL",
                        point=y.get("point") if isinstance(y, dict) else y,
                    )
                )
    allocation = load_allocation(src.ROOT)
    allocation_rows = []
    for g in allocation["groups"]:
        total = g["budget"]["point"]
        for m in g["members"]:
            allocation_rows.append(
                dict(
                    m,
                    team=g["team"],
                    opponent=g["opponent"],
                    event=g["event"],
                    category=g["category"],
                    team_budget=total,
                    share=m["point"] / total if total else None,
                    kickoff=g["kickoff"],
                    issuance=allocation["issued_utc"],
                    cutoff=allocation["cutoff_utc"],
                    model=allocation["version"],
                    status="Frozen pregame opportunity allocation",
                    season=2026,
                    week=13,
                )
            )
    return dict(
        coherent_player_opportunities=allocation_rows,
        period_defense=read("period_ranks"),
        period_players=profiles,
        expanded_player_stats=expanded,
        special_team_games=teamlist,
        prospective_play_distributions=pre,
        prospective_player_periods=pl,
        play_distribution_results=results,
        role_peer_results=read("role_peer_scores"),
        volume_player_results=read("volume_scores"),
        halves_probability_results=read("halves_scores"),
        rank_magnitude_results=read("rank_magnitude_scores"),
        field_matrix=read("fields"),
        target_contracts=json.loads((src.ROOT / "registry/statistical-targets-v1.json").read_bytes())[
            "targets"
        ],
    )


def publish(inputs, destination):
    pkt, _ = load_packet(src.ROOT, git_check=False)
    content = tables(inputs, pkt)
    meta = []
    for id, (title, desc, keys, url) in V.items():
        members = content[id]
        cohorts = defaultdict(list)
        cols = keys.split()
        for r in members:
            row = {k: r[k] for k in cols if k in r}
            if "season" in cols:
                row.setdefault("season", 2026)
            cohorts[row.get("season"), row.get("week")].append(row)
        parts = []
        for (s, w), rows in sorted(cohorts.items(), key=lambda it: (it[0][0] or 0, it[0][1] or 0)):
            for i in range(0, len(rows), 512):
                chunk = rows[i : i + 512]
                path = f"{id}/{s or 0}-w{w or 0:02}-{i // 512 + 1:03}.json"
                src.put(destination / path, chunk)
                parts.append(
                    dict(
                        path=path,
                        rows=len(chunk),
                        season=s,
                        week=w,
                        sha256=src.digest((destination / path).read_bytes()),
                    )
                )
        meta.append(
            dict(
                id=id,
                title=title,
                description=desc,
                denominator=desc,
                source_url=url,
                columns=[dict(key=k, label=k.replace("_", " ").capitalize()) for k in cols],
                rows=len(members),
                partitions=parts,
                as_of=members[0]["issuance"]
                if id == "coherent_player_opportunities"
                else pkt["issued_utc"]
                if id.startswith("prospective")
                else ASOF,
                status="Prospective research"
                if id.startswith("prospective") or id == "coherent_player_opportunities"
                else "Retrospective research",
            )
        )
    src.put(destination / "index.json", dict(schema_version=1, revision=src.BOARD, as_of=ASOF, datasets=meta))
    validate_pack(destination / "index.json")
    return {d["id"]: d["rows"] for d in meta}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for k in ("inputs", "destination"):
        cli.add_argument("--" + k, type=Path, required=True)
    print(json.dumps(publish(**vars(cli.parse_args())), sort_keys=True))
