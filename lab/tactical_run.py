"""Build the pinned defensive and tactical research checkpoint from private source bytes."""

import argparse
from collections import Counter, defaultdict
import csv
import gzip
import json
from pathlib import Path

from . import tactical_inputs as src
from . import tactical_plays, tactical_ranks, tactical_study
from .tactical_credits import Ledger, measure, team


def verified_archives(root):
    data = {}
    for wk in range(6, 13):
        spec = next(r for r in src.NATIVE["files"] if r["path"] == f"output/data/archive/2026_w{wk:02}.json")
        d = json.loads(src.check((root / spec["path"]).read_bytes(), spec))
        games = {str(g["id"]): {team(g["home"]), team(g["away"])} for g in d["games"]}
        for p in d["players"]:
            key = wk, str(p["game_id"]), str(p["id"])
            sides = team(p["team"]), team(p["opp"])
            if key in data or set(sides) != games.get(key[1]):
                raise ValueError("Ambiguous archived forecast team or event")
            data[key] = (*sides, p["pos"])
    return data


def enrich_native(rows, ledger, overlay, dnps):
    ov = {(r["week"], r["event"], r["player"]): r for r in overlay}
    for r in rows:
        e, w, t, p = r["event"], r["week"], r["team"], r["player_id"]
        g = ledger.espn.get(e)
        delta = ov.get((w, e, p), {})
        if not g or not ledger.side(g, t, r["opponent"]) or ledger.games[g]["week"] != str(w):
            raise ValueError("Native event disagrees with independent schedule")
        mapped = ledger.sleeper.get((w, t, p))
        alt = delta.get("gsis_id")
        gsis = (
            next(iter({x for x in (mapped, alt) if x}), None)
            if not (mapped and alt and mapped != alt)
            else None
        )
        stats, off, _, present = ledger.person_stats(g, t, gsis) if gsis else ({}, None, None, False)
        r.update(
            nflverse_game=g,
            gsis=gsis,
            independent_value=measure(stats, r["category"]),
            independent_off_snaps=off,
        )
        r["participation_state"] = (
            "Documented statistical DNP"
            if (w, e, p) in dnps
            else "Unbound person"
            if not gsis
            else "Offensive snaps"
            if off and off > 0
            else "Offensive credit without linked offensive snaps"
            if gsis and ledger.credit_by_game.get((g, t, gsis))
            else "Nonoffensive snaps only"
            if present and off == 0
            else "Unknown offensive participation"
        )
        r["exit_evidence"] = (
            "Documented injury-shortened"
            if (w, p, g) == (2, "12508", "2026_02_NYG_LA")
            else "No adjudicated exit in this audit"
        )
        if r["native"] is None:
            r["correction_state"] = (
                "Recovered explicit zero"
                if r["corrected"] == 0
                else "Recovered numeric"
                if r["corrected"] is not None
                else "Still unknown in overlay"
            )
        elif r["source_conflict"]:
            r["correction_state"] = "Conflicting source evidence retained"
        else:
            r["correction_state"] = "Original literal"
    return rows


def ranking(rows, value, key, group, benefit):
    grouped = defaultdict(list)
    for r in rows:
        grouped[tuple(r[k] for k in group)].append(r)
    for members in grouped.values():
        vals = [r.get(value) for r in members if r.get(value) is not None]
        vals.sort(reverse=benefit(members[0]))
        ranks = {}
        for i, v in enumerate(vals, 1):
            ranks.setdefault(v, i)
        for r in members:
            r[key] = ranks.get(r.get(value))


def current_matchups(board, plays, ledger, classic_dir):
    hist = tactical_study.History()
    home = {g: team(r["home_team"]) for g, r in ledger.games.items()}
    for w in range(1, 13):
        hist.learn_week(w, [r for r in plays if r[0] == w], home)
    games = {str(r["id"]): team(r["home"]) for r in board["games"]}
    with (classic_dir / "current_target_factor_audit.csv").open() as f:
        factor_rows = list(csv.DictReader(f))
    desc = board["history_admission"]["factor_bundle"]
    b = src.check((board["_cache"] / desc["path"]).read_bytes(), desc)
    bundle = json.loads(gzip.decompress(b) if desc["path"].endswith(".gz") else b)
    traces = dict(zip(bundle["record_sha256"], bundle["records"], strict=True))
    result = []
    board_index = {
        (str(p["id"]), q["key"]): (str(p["game_id"]), p)
        for p in board["players"]
        for q in p.get("props", [])
        if q.get("mf") is not None
    }
    for r in factor_rows:
        event, p = board_index[r["player_id"], r["category"]]
        trace = traces[r["factor_trace_sha256"]]
        n = trace["distinct_game_count"]
        raw = trace["raw_ratio"]
        f = 1.0 if raw is None else round(max(0.75, min(1.25, 1 + (raw - 1) * n / (n + 8))), 3)
        base = float(r["base"])
        published = float(r["forecast"])
        classic = float(r["factor"])
        row = dict(
            week=13,
            season=2026,
            event=event,
            player=r["player"],
            player_id=r["player_id"],
            team=team(r["team"]),
            opponent=team(r["opponent"]),
            position=r["position"],
            category=r["category"],
            base=base,
            factor=classic,
            point=published,
            peer_rows=int(r["peer_player_games"]),
            peer_games=n,
            game_shrink_factor=f,
            game_shrink_point=round(base * f, 2),
            neutral_reason=trace["neutral_reason"],
            trace_sha=r["factor_trace_sha256"],
            model="Classic verified-history-v3",
            status="Reproduced published point",
            alternative_status="Unissued sensitivity",
        )
        if row["category"] in tactical_study.CATEGORIES:
            t, sid = row["team"], row["player_id"]
            pid = ledger.sleeper.get((13, t, sid))
            if not pid:
                prev = {
                    v
                    for (week, club, s), v in ledger.sleeper.items()
                    if week < 13 and club == t and s == sid and v
                }
                if len(prev) == 1:
                    pid = prev.pop()
            if pid:
                record = hist.issue(
                    13,
                    pid,
                    t,
                    row["opponent"],
                    row["category"],
                    "home" if games[event] == row["opponent"] else "away",
                )
                row.update(record)
                if "tactical_factor" in record:
                    row["research_point"] = round(base * record["tactical_factor"], 2)
        result.append(row)
    return result


def run(external, website, science, reference, classic_dir, out):
    src.private(out)
    out.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(external, external / "play_stats_2026.rds")
    overlay = tactical_study.locked(science, "stat-overlay.json")
    native, games = tactical_ranks.native_rows(website, overlay)
    later = tactical_study.locked(science, "later-participation-grading.json")
    enrich_native(native, ledger, overlay, {tuple(r["key"]) for r in later["dnp"]})
    pg, withheld = tactical_ranks.position_games(ledger)
    ranks = tactical_ranks.reconcile(native, games, pg, reference)
    tactical, plays, eff, counts, bad = tactical_plays.prepare(ledger, external)
    tactical["prior_scheme"] = tactical_plays.prior_coverage(external)
    for dataset, metric in [("rush", "per_carry"), ("passing", "per_target")]:
        ranking(
            [r for r in tactical[dataset] if r["side"] in ("offense", "defense")],
            metric,
            "efficiency_rank",
            ["side", "context_type", "group"],
            lambda r: r["side"] == "offense",
        )
    for col in (
        "epa",
        "pass_epa",
        "rush_epa",
        "pass_opponent_adjusted_epa",
        "run_opponent_adjusted_epa",
        "success",
    ):
        ranking(tactical["teams"], col, col + "_rank", ["side"], lambda r: r["side"] == "offense")
    cases = tactical_study.issue_rows(
        eff, tactical_study.provider_cases(science), verified_archives(website), ledger
    )
    scores = tactical_study.scored(cases)
    board = json.loads((website / src.sources.BOARD_PATH).read_bytes())
    board["_cache"] = website
    factors = current_matchups(board, eff, ledger, classic_dir)
    counts.update(
        native_player_category_rows=len(native),
        native_rank_rows=len(ranks),
        native_team_scoring_rows=len(games) and 32 * 13,
        position_games=len(pg),
        complete_position_games=sum(r["group_total"] is not None for r in pg),
        withheld_position_games=dict(withheld),
        eligible_official_team_stats=len(ledger.valid),
        matched_official_team_stats=sum(ledger.valid.values()),
        player_box_rows=len(ledger.box),
        all_source_credit_rows=ledger.credit_source_rows,
        unbound_snap_rows=len(ledger.unbound_snaps),
        eligibility=dict(Counter(r["reason"] for r in native)),
        participation=dict(Counter(r["participation_state"] for r in native)),
        outcome_conflict_rows=sum(r["source_conflict"] for r in native),
        exposure_conflict_rows=sum(r["exposure_conflict"] for r in native),
        current_points=len(factors),
        unissued_game_shrink_changes=sum(r["game_shrink_point"] != r["point"] for r in factors),
        literal_provider_cases=len(cases),
        corrected_known=sum(r["actual"] is not None for r in cases),
    )
    public = dict(tactical, ranks=ranks, scores=scores, matchups=factors)
    for name, content in dict(
        tables=public,
        native_cases=native,
        position_games=pg,
        play_ledger=plays,
        provider_cases=cases,
        efficiency_cases=eff,
        credit_disagreements=ledger.anomalies,
        unbound_snaps=ledger.unbound_snaps,
        chart_rejections=bad,
        unassigned_credits=ledger.missing_credits,
        counts=counts,
    ).items():
        src.put(out / (name + ".json"), content)
    return public, counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("external", "website", "science", "reference", "classic-dir", "out"):
        parser.add_argument("--" + k, type=Path, required=True)
    args = parser.parse_args()
    _, counts = run(**vars(args))
    print(json.dumps(counts, sort_keys=True))
