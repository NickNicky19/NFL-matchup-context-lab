"""Section 57 audit of incumbent factors and their historical error, with no model fit."""

import argparse
import gzip
import json
from collections import Counter, defaultdict
from math import isfinite, sqrt
from pathlib import Path
from random import Random
from statistics import mean, median

from . import tactical_inputs as src
from .reproduce_evaluation import alpha_point, model_for
from .reproduce_inputs import Inputs, PANEL_REF
from .reproduce_rates import POSITION_CATEGORIES, team_code
from .tactical_credits import DEN
from .tactical_study import INPUTS, provider_cases


CLASSIC = "sleeper-matchup-classic-verified-history-v3"
SCORING = "2f99a10341024de523853d71011737d40b88edde1781bb45d2b9dadf5ae617a9"
CURRENT = "0c73fdc2aa2c4dedec91e5d9f0e79f0f07f09653a7ab141d04a298d219cf6771"
NATIVE = "f3d7a893fafc9ee0c31ab0c0acdf1eaf3eb723004bf189c9f54ada309f3d402b"
VIEWS = ("as_issued", "verified_zero_fill", "verified_value_fill")
BANDS = (
    "lower_clip",
    "below_0.90",
    "0.90_to_below_1",
    "neutral",
    "above_1_to_1.10",
    "above_1.10",
    "upper_clip",
)


def band(factor):
    if not 0.75 <= factor <= 1.25 or round(factor, 3) != factor:
        raise ValueError("Unqualified Classic factor")
    if factor == 0.75:
        return BANDS[0]
    if factor < 0.9:
        return BANDS[1]
    if factor < 1:
        return BANDS[2]
    if factor == 1:
        return BANDS[3]
    if factor <= 1.10:
        return BANDS[4]
    return BANDS[5] if factor < 1.25 else BANDS[6]


def estimate(rows, n=None):
    """Match the saved order and repeated sums of the producer."""
    if not rows:
        return 1.0, 1.0
    observed = expected = 0.0
    for row in rows:
        observed += row["actual"]
        expected += row["other_average"]
    if expected <= 0:
        raise ValueError("Nonpositive qualified peer baseline")
    n = len(rows) if n is None else n
    shrunk = 1 + (observed / expected - 1) * n / (n + 8)
    return round(max(0.75, min(1.25, shrunk)), 3), shrunk


def locked(path, sha):
    data = path.read_bytes()
    if src.digest(data) != sha:
        raise ValueError(f"Audit source digest mismatch: {path.name}")
    return data


def artifact(directory, descriptor):
    blob = src.check((directory / descriptor["path"]).read_bytes(), descriptor)
    if "raw_sha256" in descriptor:
        blob = src.check(
            gzip.decompress(blob), {"sha256": descriptor["raw_sha256"], "bytes": descriptor["raw_bytes"]}
        )
    return json.loads(blob)


def played(entry):
    stats = entry.get("stats") or {}
    proof = entry.get("_history_admission_v1", {})
    return any(
        type(stats.get(k)) in (int, float) and isfinite(stats[k]) and stats[k] > 0 for k in ("gp", "off_snp")
    ) or (
        proof.get("version") == "verified-history-admission-v1"
        and proof.get("participation_state") == "source_verified_played"
        and bool(proof.get("participation_evidence"))
    )


def independent_index(rows):
    people, games = {}, {}
    for row in rows:
        key = row["week"], row["player_id"], row["category"]
        if key in people:
            raise ValueError("Multiple possible player-game identities")
        people[key] = row
        for t, o in ((row["team"], row["opponent"]), (row["opponent"], row["team"])):
            game_key = row["week"], team_code(t), team_code(o)
            event = str(row["event"]), row["nflverse_game"]
            if None in event or games.setdefault(game_key, event) != event:
                raise ValueError("Team-week lookup has inconsistent event identity")
    return people, games


def fill_state(value, obs, official):
    """Classify a proposed supplement before exposing its numeric value."""
    if value is not None:
        return "original_known"
    if not obs:
        return "no_admitted_historical_role"
    if not official:
        return "no_matched_player_category"
    if official["source_conflict"]:
        return "source_conflict"
    if any(team_code(obs[k]) != team_code(official[k]) for k in ("team", "opponent")):
        return "team_or_opponent_conflict"
    if obs["position"] != official["position"]:
        return "historical_position_conflict"
    if not official["gsis"]:
        return "unresolved_gsis"
    if obs["event_id"] is not None and str(obs["event_id"]) != str(official["event"]):
        return "event_conflict"
    y = official["corrected"]
    if y is None or y != official["independent_value"]:
        return "no_corroborated_corrected_value"
    return "qualified_zero" if y == 0 else "qualified_nonzero"


def read_history(website, manifest, bundle, native, scoring):
    people, games = independent_index(native)
    observations = bundle["observations"]
    by_week = {(p, r["week"]): r for p, records in observations.items() for r in records}
    all_rows, fills, availability, snaps = defaultdict(dict), [], Counter(), {}
    seen_weeks = set()
    for part in manifest["weekly_inputs"]:
        week = part["week"]
        if part["season"] != src.SEASON or not 1 <= week < src.WEEK:
            raise ValueError("Out-of-scope factor history")
        if week in seen_weeks:
            raise ValueError("Duplicate source week")
        seen_weeks.add(week)
        for pid, entry in artifact(website, part["derived"]).items():
            if not played(entry):
                continue
            obs = by_week.get((pid, week))
            counts = [scoring["component"](entry["stats"], col)["value"] for col in ("off_snp", "tm_off_snp")]
            snaps[pid, week] = (
                counts[0] / counts[1]
                if None not in counts and counts[1] > 0 and 0 <= counts[0] <= counts[1]
                else None
            )
            for cat in DEN:
                original = scoring["stat_value"](cat, entry["stats"])
                official = people.get((week, pid, cat))
                state = fill_state(original, obs, official)
                if obs and cat in POSITION_CATEGORIES[obs["position"]]:
                    availability[state] += 1
                extra = official["corrected"] if state in ("qualified_zero", "qualified_nonzero") else None
                if extra is not None:
                    fills.append(
                        dict(
                            player_id=pid,
                            week=week,
                            category=cat,
                            gsis=official["gsis"],
                            event=official["event"],
                            nflverse_game=official["nflverse_game"],
                            value=extra,
                            source_state=official["correction_state"],
                        )
                    )
                all_rows[pid, cat][week] = (
                    original,
                    0 if extra == 0 else original,
                    extra if extra is not None else original,
                )
    peers = [defaultdict(list) for _ in VIEWS]
    for pid, obs in observations.items():
        for cat in DEN:
            for mode in range(len(VIEWS)):
                nums = [all_rows[pid, cat][o["week"]][mode] for o in obs]
                for i, o in enumerate(obs):
                    if nums[i] is None:
                        continue
                    others = [x for j, x in enumerate(nums) if j != i and x is not None]
                    if not others:
                        continue
                    # This preserves the production algorithm's complete-history arithmetic.
                    avg = (
                        (sum(nums) - nums[i]) / len(others)
                        if len(others) == len(nums) - 1
                        else sum(others) / len(others)
                    )
                    if avg <= 0:
                        continue
                    g = games.get((o["week"], team_code(o["team"]), team_code(o["opponent"])))
                    stored_event = o["event_id"]
                    if stored_event and g and str(stored_event) != g[0]:
                        raise ValueError("Source and recovered game identities conflict")
                    official = people.get((o["week"], pid, cat))
                    verified_exit = bool(
                        official
                        and g
                        and official["gsis"]
                        and g[0] == str(official["event"])
                        and official["position"] == o["position"]
                        and team_code(official["team"]) == team_code(o["team"])
                        and official["exit_evidence"] == "Documented injury-shortened"
                    )
                    peers[mode][o["opponent"], o["position"], cat].append(
                        dict(
                            player_id=pid,
                            week=o["week"],
                            event_source=stored_event,
                            source_observation_ref=[pid, i],
                            source_feature_sha256=o["feature_stats_sha256"],
                            team=o["team"],
                            opponent=o["opponent"],
                            historical_position=o["position"],
                            original_snap_share=snaps[pid, o["week"]],
                            event_checked=g[0] if g else None,
                            nflverse_game=g[1] if g else None,
                            documented_shortened=verified_exit,
                            actual=nums[i],
                            other_average=avg,
                        )
                    )
    return all_rows, peers, fills, availability


def selected(pool, target_average, fallback, unbanded=False):
    lower, upper = (target_average * 0.5, target_average * 2) if target_average else (fallback, float("inf"))
    return [p for p in pool if unbanded or lower <= p["other_average"] <= upper]


def current(website, classic, native_cases):
    native = json.loads(locked(native_cases, NATIVE))
    cases = json.loads(locked(classic / "current_target_factor_audit.json", CURRENT))
    descriptor = next(v for v in src.NATIVE["files"] if v["path"] == src.sources.BOARD_PATH)
    board = artifact(website, descriptor)
    desc = board["history_admission"]
    bundle = artifact(website, desc["factor_bundle"])
    manifest = artifact(website, desc["feature_input"])
    if bundle["cutoff"] != desc["forecast_cutoff_utc"] or bundle["input_binding"] != desc["feature_input"]:
        raise ValueError("Current factor origin mismatch")
    scoring = {"__name__": "incumbent_scoring_contract"}
    exec(compile(locked(website / "pull/scoring.py", SCORING), "scoring.py", "exec"), scoring)
    hist, peers, fills, availability = read_history(website, manifest, bundle, native, scoring)
    traces = dict(zip(bundle["record_sha256"], bundle["records"], strict=True))
    event_by_binding = {}
    for p in board["players"]:
        for q in p["props"]:
            if q.get("mf") is not None:
                binding = q["factor_binding_sha256"]
                if binding in event_by_binding or not p.get("game_id"):
                    raise ValueError("Missing or duplicate current forecast identity")
                event_by_binding[binding] = str(p["game_id"])
    peer_traces, results = {}, []
    for case in cases:
        trace_id = case["factor_trace_sha256"]
        trace = traces[trace_id]
        pid, cat = case["player_id"], case["category"]
        binding = bundle["target_bindings"][case["factor_binding_sha256"]]
        if binding["factor_trace_sha256"] != trace_id or binding["player_id"] != pid:
            raise ValueError("Current target binding mismatch")
        r = {
            k: case[k]
            for k in (
                "factor_trace_sha256",
                "factor_binding_sha256",
                "player_id",
                "category",
                "position",
                "opponent",
                "team",
                "factor",
                "peer_player_games",
                "peer_distinct_games",
                "peer_snap_below_50pct",
                "peer_missing_exact_event_id",
                "peer_with_unknown_other_components",
                "peer_only_one_other_known",
                "peer_current_roster_proxy",
                "target_unknown_history",
            )
        }
        r.update(
            event=event_by_binding[case["factor_binding_sha256"]],
            interval=band(case["factor"]),
            rounded_to_bound=case["factor"] in (0.75, 1.25) and 0.75 < trace["shrunk_factor"] < 1.25,
            raw_ratio=trace["raw_ratio"],
            shrunk=trace["shrunk_factor"],
            exclusions=trace["exclusion_counts"],
        )
        subset = [u for u in trace["included"] if u["actual"] == 0]
        r["original_included_zero_uses"] = len(subset)
        for mode, name in enumerate(VIEWS):
            yy = [round(v[mode], 2) for v in hist[pid, cat].values() if v[mode] is not None]
            avg = mean(yy) if yy else None
            pool = peers[mode][case["opponent"], case["position"], cat]
            fallback = scoring["CATEGORIES"][cat]["min_pick"] or 0.5
            used = selected(pool, avg, fallback)
            factor, _ = estimate(used)
            r[name] = factor
            r[name + "_n"] = len(used)
            if mode == 0:
                if avg != binding["target_average"] or len(hist[pid, cat]) != binding["eligible_games"]:
                    raise ValueError("Source target history mismatch")
                lookup = {(v["player_id"], v["week"]): v for v in used}
                ordered = [lookup[p["player_id"], p["week"]] for p in trace["included"]]
                if len(lookup) != len(used) or len(ordered) != len(used):
                    raise ValueError("Source peer population mismatch")
                for a, b in zip(ordered, trace["included"], strict=True):
                    if any(a[k] != b[k] for k in ("actual", "other_average")):
                        raise ValueError("Source peer outcome mismatch")
                if factor != case["factor"] or estimate(ordered)[0] != factor:
                    raise ValueError("Saved factor mismatch")
                peer_traces[trace_id] = ordered
                r["row_supported_neutral"] = factor == 1 and bool(used)
                r["unsupported_neutral"] = not used
                r["reconciled_event_ids"] = len({p["nflverse_game"] for p in used if p["nflverse_game"]})
                r["unresolved_peer_event_rows"] = sum(v["nflverse_game"] is None for v in used)
                r["documented_shortened_uses"] = sum(p["documented_shortened"] for p in used)
                r["exact_source_event_ids"] = len({p["event_source"] for p in used if p["event_source"]})
                r["game_count_shrink_only"] = estimate(ordered, case["peer_distinct_games"])[0]
                r["unbanded_positive_comparisons"] = estimate(pool)[0]
                r["omit_known_low_snap_peers"] = estimate(
                    [
                        v
                        for v in ordered
                        if v["original_snap_share"] is None or v["original_snap_share"] >= 0.5
                    ]
                )[0]
                games = sorted({p["nflverse_game"] for p in used if p["nflverse_game"]})
                omitted = [estimate([p for p in ordered if p["nflverse_game"] != g])[0] for g in games]
                r["omit_one_game_min"] = min(omitted) if omitted else None
                r["omit_one_game_max"] = max(omitted) if omitted else None
            elif name == "verified_value_fill":
                original_band = selected(pool, binding["target_average"], fallback)
                r["verified_value_fill_with_original_target_band"] = estimate(original_band)[0]
        results.append(r)
    if len({(r["event"], r["player_id"], r["category"]) for r in results}) != len(cases):
        raise ValueError("Duplicate current target")
    return (
        results,
        peer_traces,
        fills,
        dict(
            admitted_role_category_history=availability,
            board=descriptor["sha256"],
            bundle=desc["factor_bundle"]["sha256"],
            feature_input=desc["feature_input"]["sha256"],
            native_case_input=NATIVE,
            independent_target_replay=CURRENT,
            cutoff=desc["forecast_cutoff_utc"],
        ),
    )


def support(rows):
    n = len(rows)

    def mid(field):
        return median(r[field] for r in rows) if rows else None

    out = dict(
        targets=n,
        unique_traces=len({r["factor_trace_sha256"] for r in rows}),
        above_neutral=sum(r["factor"] > 1 for r in rows),
        below_neutral=sum(r["factor"] < 1 for r in rows),
        upper=sum(r["factor"] == 1.25 for r in rows),
        lower=sum(r["factor"] == 0.75 for r in rows),
        bound_by_rounding_only=sum(r["rounded_to_bound"] for r in rows),
        evidence_supported_neutral=sum(r["row_supported_neutral"] for r in rows),
        unsupported_neutral=sum(r["unsupported_neutral"] for r in rows),
        median_player_game_n=mid("peer_player_games"),
        median_distinct_games=mid("peer_distinct_games"),
        median_source_exact_events=mid("exact_source_event_ids"),
        median_reconciled_distinct_events=mid("reconciled_event_ids"),
        target_rows_with_same_game_multiple_peers=sum(
            r["peer_player_games"] > r["peer_distinct_games"] for r in rows
        ),
        target_rows_with_peer_missing_source_event=sum(r["peer_missing_exact_event_id"] > 0 for r in rows),
        target_rows_with_unresolved_peer_event=sum(r["unresolved_peer_event_rows"] > 0 for r in rows),
        target_rows_with_low_snap_peer=sum(r["peer_snap_below_50pct"] > 0 for r in rows),
        target_rows_with_peer_other_unknown=sum(r["peer_with_unknown_other_components"] > 0 for r in rows),
        target_rows_with_peer_other_n_one=sum(r["peer_only_one_other_known"] > 0 for r in rows),
        target_rows_with_peer_proxy_role=sum(r["peer_current_roster_proxy"] > 0 for r in rows),
        target_rows_with_documented_shortened_peer=sum(r["documented_shortened_uses"] > 0 for r in rows),
        target_rows_with_one_or_two_distinct_games=sum(0 < r["peer_distinct_games"] < 3 for r in rows),
        clipped_rows_staying_at_bound_after_omitting_any_matched_game=sum(
            r["factor"] in (0.75, 1.25)
            and r["omit_one_game_max"] == r["omit_one_game_min"] == r["factor"]
            and not r["unresolved_peer_event_rows"]
            for r in rows
        ),
        target_rows_with_target_unknown=sum(r["target_unknown_history"] > 0 for r in rows),
        included_zero_uses=sum(r["original_included_zero_uses"] for r in rows),
        included_peer_uses=sum(r["peer_player_games"] for r in rows),
    )
    exclusions = Counter()
    for r in rows:
        exclusions.update(r["exclusions"])
    out["exclusion_uses_not_distinct_observations"] = dict(exclusions)
    for field in (
        *VIEWS[1:],
        "verified_value_fill_with_original_target_band",
        "game_count_shrink_only",
        "unbanded_positive_comparisons",
        "omit_known_low_snap_peers",
    ):
        out[field] = dict(
            changed=sum(r[field] != r["factor"] for r in rows),
            grew=sum(r[field] > r["factor"] for r in rows),
            fell=sum(r[field] < r["factor"] for r in rows),
            lower=sum(r[field] == 0.75 for r in rows),
            upper=sum(r[field] == 1.25 for r in rows),
        )
    return out


def historical(science, original):
    """Bind the exact saved factor independently from the rounded no/full point ratio."""
    panel = provider_cases(science)
    inputs = Inputs(original)
    saved = {}
    versions = {}
    for week in range(6, 13):
        filename = f"W{week:02d}_POINTS.json"
        versions[week] = inputs.record(PANEL_REF, filename)["sha256"]
        for point in inputs.read(PANEL_REF, filename):
            if point[3] != "ok":
                continue
            key = (week, *point[:3])
            if key in saved:
                raise ValueError("Duplicate historical point")
            saved[key] = point
    rows = []
    for r in panel:
        key = tuple(r[k] for k in ("week", "event", "player_id", "category"))
        p = saved.pop(key)
        if (
            list(p[6:9]) != [r[k] for k in ("none", "half", "full")]
            or p[9:] != [r["book"], r["line"]]
            or [alpha_point(key[-1], p[4], p[5], a) for a in (0, 0.5, 1)] != p[6:9]
        ):
            raise ValueError("Original statistical case or forecast binding mismatch")
        rows.append({**r, "factor": p[5], "interval": band(p[5]), "source_model": model_for(r["week"])})
    if saved:
        raise ValueError("Dropped literal opportunities")
    return rows, versions


def grade(rows, category_units=False):
    known = [r for r in rows if r["actual"] is not None]
    events = defaultdict(list)
    unit_errors = defaultdict(list)
    for r in known:
        absolute = []
        actual = round(100 * r["actual"])
        for arm in ("none", "half", "full"):
            err = round(100 * r[arm]) - actual
            unit_errors[arm].append(err / 100)
            absolute.append(abs(err))
        delta = absolute[2] - absolute[0]
        events[r["event"]].append((delta / 100, int(delta < 0) - int(delta > 0)))
    diffs = [d for g in events.values() for d, _ in g]
    out = dict(
        eligible=len(rows),
        forecasts=len(rows),
        graded=len(known),
        players=len({r["player_id"] for r in known}),
        games=len(events),
        weeks=sorted({r["week"] for r in known}),
        seasons=[2026] if known else [],
        statistical_dnp=sum(r["grade"] == "dnp" for r in rows),
        missing=len(rows) - len(known) - sum(r["grade"] == "dnp" for r in rows),
        full_closer=sum(d < 0 for d in diffs),
        raw_closer=sum(d > 0 for d in diffs),
        equal_absolute_error=sum(d == 0 for d in diffs),
    )
    if category_units:
        out["point_scores"] = {
            arm: dict(mae=mean(map(abs, errs)), rmse=sqrt(mean(e * e for e in errs)), bias=mean(errs))
            for arm, errs in unit_errors.items()
        }
        out["full_minus_raw_mae"] = mean(diffs) if diffs else None
    if len(events) > 1:
        by_game = [
            (sum(d if category_units else v for d, v in events[k]), len(events[k])) for k in sorted(events)
        ]
        rng = Random(20261203)
        samples = []
        for _ in range(2000):
            batch = rng.choices(by_game, k=len(by_game))
            samples.append(sum(s for s, n in batch) / sum(n for s, n in batch))
        samples.sort()
        out["game_cluster_95_pointwise"] = [round(samples[49], 6), round(samples[1949], 6)]
    return out


def run(website, classic, native_cases, science, original, private_out, report):
    out = src.private(private_out)
    targets, traces, fills, provenance = current(website, classic, native_cases)
    rows, panel_refs = historical(science, original)
    for name, data in (
        ("target-cases", targets),
        ("original-peer-identities", traces),
        ("verified-history-fills", fills),
        ("historical-grade-cases", rows),
    ):
        src.put(out / f"{name}.json", data)
    by_cat = {}
    for c in sorted(DEN):
        subset = [r for r in rows if r["category"] == c]
        by_cat[c] = {
            "all": grade(subset, True),
            **{b: grade([r for r in subset if r["interval"] == b], True) for b in BANDS},
        }
    result = dict(
        schema="classic-factor-support-audit-v1",
        study_scope="Owner-requested descriptive audit; development-exposed; no fits or selection tuning.",
        current_model=CLASSIC,
        board_revision=src.BOARD,
        **provenance,
        historical_panel_revision=PANEL_REF,
        corrected_grade_inputs=INPUTS,
        historical_point_sha256=panel_refs,
        historical_model_by_week={w: model_for(w) for w in panel_refs},
        fills=dict(
            count=len(fills),
            zero=sum(r["value"] == 0 for r in fills),
            nonzero=sum(r["value"] != 0 for r in fills),
        ),
        all_targets=support(targets),
        target_by_bound={b: support([r for r in targets if r["interval"] == b]) for b in BANDS},
        target_by_category={c: support([r for r in targets if r["category"] == c]) for c in sorted(DEN)},
        target_by_position={
            p: support([r for r in targets if r["position"] == p]) for p in ("QB", "RB", "WR", "TE")
        },
        target_by_bound_and_role=[
            dict(
                position=p,
                band=b,
                **support([r for r in targets if r["position"] == p and r["interval"] == b]),
            )
            for p in ("QB", "RB", "WR", "TE")
            for b in ("upper_clip", "lower_clip")
        ],
        historical_by_category=by_cat,
        historical_all=grade(rows),
        historical_by_band={b: grade([r for r in rows if r["interval"] == b]) for b in BANDS},
        uncertainty="2,000 deterministic paired NFL-game bootstrap replicates. Category intervals estimate full minus raw MAE. Pooled unit-free intervals estimate (full closer minus raw closer)/graded. Intervals are pointwise, conditional on known outcomes. Seven exposed weeks, multiple contrasts, no admission or confirmatory test.",
        receipt={
            p.name: src.digest(p.read_bytes())
            for p in sorted(out.glob("*.json"))
            if p.name
            in {
                "target-cases.json",
                "original-peer-identities.json",
                "verified-history-fills.json",
                "historical-grade-cases.json",
            }
        },
    )
    src.put(report, result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("website", "classic", "native-cases", "science", "original", "private-out", "report"):
        parser.add_argument("--" + argument, type=Path, required=True)
    summary = run(**vars(parser.parse_args()))
    print(
        json.dumps(
            dict(
                targets=summary["all_targets"]["targets"],
                upper=summary["all_targets"]["upper"],
                lower=summary["all_targets"]["lower"],
                historical=summary["historical_all"]["graded"],
            )
        )
    )
