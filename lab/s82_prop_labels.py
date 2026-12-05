"""Independently join terminal NFL evidence and audit supplier assertions for confirmed eligible subjects."""

import argparse
from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction
import gzip
import json
from pathlib import Path

from .s81a_licensed import CATS, CSV_SHA
from .s82_prop import Identities, classify, dump_rows, number, raw_rows, read
from .s82_prop_inputs import digest
from .selection_policy import encoded


def qualified(subject, ref, category):
    if ref is None or ref["offense_snaps"] is None or ref["offense_snaps"] <= 0:
        return None, "missing qualified positive offensive appearance"
    expected = (subject["team"], subject["opponent"], subject["position"])
    observed = tuple(
        "LA" if ref[k] == "LAR" else ref[k] for k in ("team", "opponent")
    ) + (ref["position"],)
    if expected != observed:
        return None, "final team, opponent or role disagrees"
    credited = ref["credited"][category]
    if credited is None:
        return None, "credited outcome unknown"
    val = Decimal(str(credited))
    if val != val.to_integral_value() or not val.is_finite():
        raise ValueError("Invalid discrete NFL statistic")
    weekly = ref["weekly"]
    if weekly and weekly[category] not in ("", None):
        if val != Decimal(str(weekly[category])):
            return None, "weekly and official credited total disagree"
        return int(
            val
        ), "positive offensive use and matching weekly and full-game credited totals"
    return int(
        val
    ), "positive offensive use and full-game credited total; weekly field unavailable"


def decision(actual, side, line):
    v, t = Decimal(str(actual)), Decimal(str(line))
    if side == "at_least":
        return "won" if v >= t else "lost"
    if v == t:
        return "push"
    return "won" if (v > t) == (side == "over") else "lost"


def rows(path):
    with gzip.open(path, "rt") as f:
        yield from map(json.loads, f)


def labels(folder, public):
    lock = json.loads((folder / "source-lock.json").read_bytes())
    prior = json.loads((public / "propline.json").read_bytes())
    if (
        prior["source_sha256"] != CSV_SHA
        or digest(folder / "source-lock.json") != prior["source_lock_sha256"]
    ):
        raise ValueError("Changed outcome or input edition")
    for nm, sha in lock["private_inputs"].items():
        if digest(folder / nm) != sha:
            raise ValueError("Pinned input changed: " + nm)
    ob = folder / "observations.ndjson.gz"
    if digest(ob) != prior["normalized_sha256"]:
        raise ValueError("Blinded data changed")
    ids = read(folder / "identities.json.gz")
    resolve = Identities(ids)
    pinned = read(folder / "official-label-reference.json.gz")
    finals = {(r["event"], r["athlete"]): r for r in pinned}
    if len(finals) != len(pinned):
        raise ValueError("Repeated NFL final record")
    keys = {}
    src_ids = {}
    for o in rows(ob):
        k = (o["event"], o["athlete"], o["category"])
        identity = {
            key: o[key]
            for key in (
                "week",
                "team",
                "opponent",
                "position",
                "espn_player",
                "source_event",
            )
        }
        if keys.setdefault(k, identity) != identity:
            raise ValueError("Changed source athlete identity")
        for rid in o["ids"]:
            if src_ids.setdefault(rid, k) != k:
                raise ValueError("Nonunique original outcome_id")
    labels_by_key = {}
    summary = Counter()
    for k, subject in sorted(keys.items()):
        ev, ath, cat = k
        value, reason = qualified(subject, finals.get((ev, ath)), cat)
        labels_by_key[k] = dict(
            event=ev,
            athlete=ath,
            category=cat,
            actual=value,
            reason=reason,
            state="unknown" if value is None else "known",
            **subject,
        )
        summary[reason] += 1
    dump_rows(folder / "outcomes.ndjson.gz", labels_by_key.values())
    counts = Counter()
    by_cat = defaultdict(Counter)
    by_book = defaultdict(Counter)
    values = defaultdict(set)
    bad_rows = []
    rejected = []
    economic = defaultdict(Counter)
    quote_window = {phase: Counter() for phase in ("opening", "closing")}
    outcome_grade = Counter()
    for r in raw_rows(folder / "nfl-v1.csv.gz"):
        if r["bookmaker"] == "prizepicks":
            continue
        econ = economic[r["bookmaker"]]
        econ["raw_side_rows"] += 1
        for col in ("price_decimal", "price_american", "payout_multiplier"):
            if r[col]:
                econ[col + "_present_on_undated_source_row"] += 1
        subj, err, w = resolve.resolve(
            r["home_team"],
            r["away_team"],
            r["commence_time"],
            r["player_id"],
            r["player_name"],
        )
        if err:
            rejected.append(
                [
                    r["outcome_id"],
                    r["event_id"],
                    r["bookmaker"],
                    r["player_name"],
                    r["player_id"],
                    r["market"],
                    err,
                ]
            )
            continue
        game = ids["games"][subj[0]]
        if (game["home_score"], game["away_score"]) != (
            r["home_score"],
            r["away_score"],
        ):
            raise ValueError("Supplier vs NFL terminal game score disagrees")
        rid = r["outcome_id"]
        cat = CATS[r["market"]]
        parsed = classify(r["outcome_name"], cat, r["dfs_odds_type"])
        if not parsed:
            rejected.append(
                [
                    rid,
                    r["event_id"],
                    r["bookmaker"],
                    r["player_name"],
                    r["player_id"],
                    r["market"],
                    "unqualified_side_or_variant",
                ]
            )
            continue
        if rid not in src_ids:
            continue
        k = src_ids[rid]
        if (subj[0], subj[3], cat) != k:
            raise ValueError("Source identity changed on readback")
        true = labels_by_key[k]["actual"]
        scopes = (counts, by_cat[cat], by_book[r["bookmaker"]])

        def inc(field):
            for c in scopes:
                c[field] += 1

        inc("eligible_raw_assertions")
        raw = r["actual_value"]
        if not raw:
            inc("supplier_value_missing")
            continue
        val = number(raw)
        values[k].add(val)
        if true is None:
            inc("official_outcome_unresolved")
            continue
        match = Decimal(val) == true
        inc(
            "matching_supplier_numeric_rows"
            if match
            else "conflicting_supplier_numeric_rows"
        )
        variant, side, n = parsed
        line = r["line"] if variant == "over-under" else n
        if line:
            new = decision(true, side, line)
            old = decision(val, side, line)
            if new != old:
                inc("changed_statistical_grade_at_undated_headline_row")
            if old != r["resolution"]:
                inc(
                    "supplier_resolution_differs_from_simple_statistical_headline_grade"
                )
                outcome_grade[
                    old + "_by_literal_headline__" + r["resolution"] + "_by_supplier"
                ] += 1
                for f in ("opening", "closing"):
                    if r[f + "_point"] and r[f + "_at"]:
                        quote_window[f][
                            "resolution_matches_"
                            + str(
                                decision(val, side, r[f + "_point"]) == r["resolution"]
                            )
                        ] += 1
        if not match:
            bad_rows.append(
                dict(
                    event=k[0],
                    athlete=k[1],
                    category=k[2],
                    supplier_value=val,
                    qualified_value=true,
                    supplier_id=rid,
                    book=r["bookmaker"],
                    supplier_resolution=r["resolution"],
                    untimed_headline_line=line,
                    untimed_headline_side=side,
                )
            )
    bad_by_id = {r["supplier_id"]: r for r in bad_rows}
    amended = []
    for r in rows(ob):
        differences = [bad_by_id[rid] for rid in r["ids"] if rid in bad_by_id]
        if not differences:
            continue
        result = decision(differences[0]["qualified_value"], r["side"], r["line"])
        original = {
            decision(x["supplier_value"], r["side"], r["line"]) for x in differences
        }
        scopes = (counts, by_cat[r["category"]], by_book[r["book"]])
        for c in scopes:
            c["observations_with_discrepant_supplier_stat"] += 1
            if original != {result}:
                c["timed_statistical_classifications_changed"] += 1
        amended.append(
            {
                k: r[k]
                for k in (
                    "event",
                    "athlete",
                    "category",
                    "quote_at",
                    "side",
                    "variant",
                    "line",
                    "book",
                    "ids",
                )
            }
            | dict(supplier_value_grade=sorted(original), corrected_value_grade=result)
        )
    dump_rows(folder / "identity-quarantine.ndjson.gz", sorted(rejected))
    dump_rows(
        folder / "supplier-amendments.ndjson.gz",
        sorted(bad_rows, key=lambda r: r["supplier_id"]),
    )
    dump_rows(folder / "timed-amendments.ndjson.gz", amended)
    unique = Counter()
    bad = set()
    for k, lbl in labels_by_key.items():
        obs = values[k]
        o = lbl["actual"]
        if o is None:
            state = "official_unknown"
        elif not obs:
            state = "supplier_unknown"
        elif all(Decimal(v) == o for v in obs):
            state = "all_supplier_assertions_match"
        else:
            state = "at_least_one_supplier_value_disagrees"
            bad.add(k)
        unique[state] += 1
        if len(obs) > 1:
            unique["mutually_conflicting_supplier_actuals"] += 1
    checked = len(keys)
    known = sum(r["actual"] is not None for r in labels_by_key.values())
    report = dict(
        edition="s82-propline-positive-use-statistical-label-v1",
        source_csv_sha256=CSV_SHA,
        blinded_observations_sha256=prior["normalized_sha256"],
        input_hashes=lock["private_inputs"],
        official_source_hashes=lock["underlying_official_sha256"],
        files={
            nm: digest(folder / nm)
            for nm in (
                "outcomes.ndjson.gz",
                "supplier-amendments.ndjson.gz",
                "timed-amendments.ndjson.gz",
                "identity-quarantine.ndjson.gz",
            )
        },
        checked_unique_athlete_game_categories=checked,
        official_known=known,
        official_unknown=checked - known,
        qualified_true_zeros=sum(r["actual"] == 0 for r in labels_by_key.values()),
        by_reason=dict(summary),
        supplier_case_comparison=dict(unique),
        reconciliation_by_source_row_and_timed_observation=dict(counts),
        discrepancies=dict(
            athlete_game_categories=len(bad),
            distinct_athletes=len({x[1] for x in bad}),
            distinct_games=len({x[0] for x in bad}),
        ),
        per_category=by_cat,
        per_platform=by_book,
        untimed_headline_resolution_disagreements=dict(outcome_grade),
        phase_substitution_sensitivity_on_headline_disagreements=quote_window,
        raw_economics_by_platform=economic,
        economics="Last-seen American and decimal fields and Underdog per-pick multiplier without matched version-specific entry terms remain in the raw file only. Signed phase prices on conventional sportsbook observations are version-bound, while platform rules, executable entry, payout, native settlement and return all remain unqualified.",
        comparisons="Terminal official positive offensive participation and full-game credits; independent weekly totals checked when available. Supplier actuals and untimed headline resolution retained independently. Timed grades are calculated statistical comparisons solely to trace changed source values; they are not native venue or financial results. Source assertions and all prior editions preserved. Missing positive-use evidence remains unresolved.",
    )
    (public / "propline-outcomes.json").write_bytes(encoded(report))


def impact(folder, forecasts, public):
    """Trace only discrepant raw assertions into previously frozen case/list identities."""
    frozen = json.loads((forecasts / "freeze.json").read_bytes())
    for key, nm in [
        ("predictions", "predictions.ndjson.gz"),
        ("orders", "orders.ndjson.gz"),
    ]:
        if frozen[key] != digest(forecasts / nm):
            raise ValueError("Forecasts or membership changed")
    corrections = {
        r["supplier_id"]: r for r in rows(folder / "supplier-amendments.ndjson.gz")
    }
    affected = []
    for r in rows(forecasts / "predictions.ndjson.gz"):
        matching = {
            rid
            for group in r["observations"].values()
            for rid in group["ids"]
            if rid in corrections
        }
        if not matching:
            continue
        suppliers = {int(corrections[rid]["supplier_value"]) for rid in matching}
        corrected = {corrections[rid]["qualified_value"] for rid in matching}
        if len(corrected) != 1:
            raise ValueError("Conflicting independent player/game/category grades")
        v = corrected.pop()
        line = Fraction(r["line"])
        changes = {}
        for side in r["sides"]:
            fn = (
                (lambda val: val >= line)
                if side == "at_least"
                else (lambda val: val > line)
                if side == "over"
                else (lambda val: val < line)
            )
            before = {fn(x) for x in suppliers}
            if before != {fn(v)}:
                changes[side] = dict(before=sorted(before), corrected=fn(v))
        affected.append(
            dict(
                case=r["case"],
                book=r["book"],
                frame=r["frame"],
                athlete=r["athlete"],
                event=r["event"],
                category=r["category"],
                source_rows=sorted(matching),
                signed_classification_changes=changes,
            )
        )
    ids = {r["case"] for r in affected}
    list_hits = sum(
        any(case in ids for case, side in r["members"])
        for r in rows(forecasts / "orders.ndjson.gz")
    )
    dump_rows(folder / "frozen-amendment-impact.ndjson.gz", affected)
    obj = dict(
        forecasts=frozen["predictions"],
        orders=frozen["orders"],
        labels=digest(folder / "outcomes.ndjson.gz"),
        private_impact_sha256=digest(folder / "frozen-amendment-impact.ndjson.gz"),
        frozen_cases_with_relevant_vendor_assertion=len(affected),
        changed_statistical_cases=sum(
            bool(r["signed_classification_changes"]) for r in affected
        ),
        impacted_case_frames=dict(Counter(r["frame"] for r in affected)),
        first_six_orders_with_affected_member=list_hits,
        interpretation="All frozen predictions and memberships were determined from blind source observations. This trace compares statistical classifications under the original supplier-reported and qualified official numbers; each edition is retained. Original Section 81A PrizePicks results have separate labels.",
    )
    (public / "propline-amendment-impact.json").write_bytes(encoded(obj))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private", type=Path, required=True)
    p.add_argument("--reports", type=Path, required=True)
    p.add_argument("--forecast-trace", type=Path)
    a = p.parse_args()
    if a.forecast_trace:
        impact(a.private, a.forecast_trace, a.reports)
    else:
        labels(a.private, a.reports)
