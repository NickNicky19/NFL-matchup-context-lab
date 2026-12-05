"""Apply saved individual maximum/sequence laws at matched, source-recovered thresholds."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime
from fractions import Fraction
import json
from math import fsum, isclose, log
from pathlib import Path
from statistics import mean

from .rs_extremes_offers import probabilities
from .s77_windows import digest, gz_records, put


REPORT = Path(__file__).resolve().parents[1] / "reports/section81a"
REG = REPORT / "expanded-law-protocol.json"
REGSHA = "bcdb136abb53c83d7bf4ee6cef2bd8d2bd221c08b6e44ec4f34cc2188dd2b6c0"
TERMS = "3bc36d062d5dce9e64269328d5f831923f92f48d8749435e7ceb5027b5ecff2a"
CREDITS = "988607f685645d2eef9d70b4d75bd28b7c78382429b9a8535237f0e3fff329ce"
FILES = {
    "historical_sequence": "ranking-supplement/extremes/case-laws.ndjson.gz",
    "w13_sequence": "ranking-supplement/extremes/w13-case-laws.ndjson.gz",
    "historical_rush": "audit4/expanded/results/case-forecasts.ndjson.gz",
    "w13_rush": "audit4/expanded/w13-case-forecasts.ndjson.gz",
}
TARGET = {
    "longest_reception": ("receiver_longest", "longest_reception"),
    "longest_rb_rush": ("longest_rush", "longest_rush"),
    "personal_first_five": ("rb_first_five", "first_five"),
}
CLASS = {
    "historical_game_bound_clock_side_variant_unresolved": "A. Publisher statistics, game bound; historical terms incomplete",
    "previously_displayed_edition_replaced_without_original_bytes": "B. Replaced publisher edition, no preserved original bytes",
    "pregame_publisher_observation_missing_sides_and_native_id": "C. Current publisher observation, sides and contract unresolved",
}


def check(path, sha):
    if digest(path) != sha:
        raise ValueError("Changed frozen input: " + path.name)


def write(path, obj):
    path.write_text(json.dumps(obj, sort_keys=True, indent=2, allow_nan=False) + "\n")


def prepare(root, out):
    check(REG, REGSHA)
    t = root / "section81a/expanded-recovery/expanded-publisher-terms.json"
    check(t, TERMS)
    terms = json.loads(t.read_bytes())["rows"]
    needed = {
        (r["game"], r["entity"], TARGET[r["market"]][0])
        for r in terms
        if r.get("game") and r["market"] in TARGET
    }
    rows = []
    pins = json.loads(REG.read_bytes())["sources"]
    for origin, loc in FILES.items():
        path = root / loc
        check(path, pins[origin])
        for k in gz_records(path):
            if (k["event"], k["player"], k["target"]) not in needed or not k[
                "forecasts"
            ]:
                continue
            feat = k.get("last_feature_week", k.get("latest_feature_week"))
            if int(feat) >= k["week"] or k["role"] != "RB" or k["season"] != 2026:
                raise ValueError("Saved law chronology or target role mismatch")
            if origin.endswith("rush") and k["target"] != "longest_rush":
                continue
            rows.append(
                dict(
                    origin=origin,
                    event=k["event"],
                    week=k["week"],
                    person=k["player"],
                    team=k["team"],
                    opponent=k["opponent"],
                    role=k["role"],
                    target=k["target"],
                    forecasts=k["forecasts"],
                    last_feature_week=feat,
                )
            )
    out.mkdir(parents=True, exist_ok=True)
    # Limit the saved source projection to the two assigned pages. Private public-article leads are separate.
    for name, values in (("terms", terms), ("laws", rows)):
        put(out / (name + ".ndjson.gz"), values, immutable=True)
    return terms


def forecast(terms, laws):
    lookup = {(r["event"], r["person"], r["target"]): r for r in laws}
    if len(lookup) != len(laws) or len(terms) != len({r["term_id"] for r in terms}):
        raise ValueError("Duplicate forecast or source term")
    preds = []
    evaluated = set()
    for r in terms:
        key = r["term_id"]
        record = dict(
            term_id=key,
            market=r["market"],
            event=r["game"],
            person=r["entity"],
            team=r["team"],
            opponent=r.get("opponent"),
            threshold=r.get("threshold"),
            source_state=r["state"],
            cohort=CLASS.get(r["state"], "No bound numerical comparison"),
            period=r.get("period"),
            more=r["more"],
            less=r["less"],
            variant=r.get("variant"),
            native_id=r.get("native_id"),
            publisher_source_sha256=r.get("source_sha256"),
            publisher_observed=r.get("last_observed_by_publisher"),
            lab_observed=r.get("observed_utc"),
            law=None,
        )
        reason = None
        if not r.get("game"):
            reason = "no_exact_event"
        elif r.get("threshold") is None:
            reason = "no_numeric_threshold"
        elif r["market"] not in TARGET:
            reason = "no_compatible_expanded_law"
        elif r["state"] not in CLASS:
            reason = "insufficient_term_binding"
        else:
            typ = TARGET[r["market"]][0]
            src = lookup.get((r["game"], r["entity"], typ))
            if not src:
                reason = "no_saved_eligible_earlier_player_law"
            elif (src["team"], src["opponent"], src["week"]) != (
                r["team"],
                r["opponent"],
                r["week"],
            ):
                raise ValueError("Mismatching player game, team or opponent")
            else:
                threshold = Fraction(r["threshold"])
                distinct = (r["game"], r["entity"], typ, threshold)
                if distinct in evaluated:
                    reason = "duplicate_statistical_term_other_edition"
                else:
                    evaluated.add(distinct)
                    record.update(
                        origin=src["origin"],
                        feature_through_week=src["last_feature_week"],
                    )
                    if src["origin"].startswith("w13"):
                        read = json.loads(
                            (
                                REPORT.parent
                                / "ranking-supplement/extremes-w13-readback.json"
                            ).read_bytes()
                        )
                        times = [
                            read["observed_utc"],
                            r["observed_utc"],
                            r["kickoff_utc"],
                        ]
                        if any(v is None for v in times) or not all(
                            datetime.fromisoformat(a.replace("Z", "+00:00"))
                            < datetime.fromisoformat(b.replace("Z", "+00:00"))
                            for a, b in zip(times, times[1:])
                        ):
                            raise ValueError(
                                "Existing W13 law or new publisher readback was late"
                            )
                    record["law"] = {}
                    for model, law in src["forecasts"].items():
                        if typ == "longest_rush":
                            atoms = law.get("law")
                            if not atoms:
                                raise ValueError(
                                    "Referenced positive-carry maximum law missing"
                                )
                            condition = [
                                fsum(p for y, p in atoms if y > threshold),
                                fsum(p for y, p in atoms if y < threshold),
                                fsum(p for y, p in atoms if y == threshold),
                            ]
                            if not isclose(sum(condition), 1, rel_tol=1e-9):
                                raise ValueError(
                                    "Invalid positive-carry probability mass"
                                )
                            clear = condition[0] + condition[1]
                            record["law"][model] = dict(
                                conditional=condition,
                                binary=condition[0] / clear if clear else None,
                                appearance=None,
                            )
                        else:
                            projected = probabilities(law, threshold)
                            record["law"][model] = dict(
                                conditional=projected["given_catch"],
                                binary=projected["given_catch_decisive_over"],
                                appearance=projected["positive_offensive_appearance"],
                            )
        record["status"] = reason or "saved_law_matched"
        preds.append(record)
    return preds


def extract_grades(root, private, terms):
    p = root / "section81a/expanded/credited-games.json.gz"
    check(p, CREDITS)
    import gzip

    data = json.load(gzip.open(p, "rt"))["cases"]
    needed = {
        (r["game"], r["entity"], TARGET[r["market"]][1])
        for r in terms
        if r.get("game") and r["market"] in TARGET
    }
    rows = [r for r in data if (r["event"], r["person"], r["target"]) in needed]
    put(private / "credits.ndjson.gz", rows, immutable=True)


def grade(predictions, terms, credits):
    known = {(r["event"], r["person"], r["target"]): r for r in credits}
    source = {r["term_id"]: r for r in terms}
    results = []
    scores = defaultdict(list)
    for p in predictions:
        r = source[p["term_id"]]
        target = TARGET.get(r["market"])
        c = known.get((r["game"], r["entity"], target[1])) if target else None
        if c and (c["team"], c["opponent"], c["position"]) != (
            r["team"],
            r["opponent"],
            "RB",
        ):
            raise ValueError("Official credited identity mismatch")
        actual = c["value"] if c else None
        state = (
            "not_evaluated"
            if p["law"] is None
            else "awaiting_final"
            if c is None and r.get("week") == 13
            else "unknown"
            if c is None
            else "qualified_statistic"
            if actual is not None
            else c["state"]
        )
        if p["law"] and c:
            if actual is not None and r.get("publisher_actual") is not None:
                match = Fraction(str(actual)) == Fraction(str(r["publisher_actual"]))
            else:
                match = None
            for method, probs in p["law"].items():
                line = Fraction(r["threshold"])
                cls = (
                    None
                    if actual is None
                    else (0 if actual > line else 1 if actual < line else 2)
                )
                common = dict(
                    event=r["game"],
                    person=r["entity"],
                    term_id=r["term_id"],
                    method=method,
                    target=r["market"],
                    cohort=p["cohort"],
                )
                if probs["appearance"] is not None and (
                    cls is not None or c["state"] in ("undefined", "incomplete")
                ):
                    scores[
                        "four_class_positive_use", r["market"], method, p["cohort"]
                    ].append(
                        (common, probs["appearance"], 0 if cls is None else cls + 1)
                    )
                if cls is not None and probs["conditional"] is not None:
                    scores[
                        "three_class_defined", r["market"], method, p["cohort"]
                    ].append((common, probs["conditional"], cls))
                    if cls in (0, 1) and probs["binary"] is not None:
                        scores[
                            "binary_decisive", r["market"], method, p["cohort"]
                        ].append((common, [probs["binary"], 1 - probs["binary"]], cls))
        else:
            match = None
        results.append(
            dict(
                term_id=p["term_id"],
                target=r["market"],
                cohort=p["cohort"],
                event=r["game"],
                person=r["entity"],
                status=p["status"],
                grade_state=state,
                official_actual=actual if p["law"] else None,
                publisher_actual_matches=match,
            )
        )
    aggregates = []
    for (objective, target, method, cohort), sample in sorted(scores.items()):
        q = [p[i] for _, p, i in sample]
        b = [
            fsum((v - int(j == i)) ** 2 for j, v in enumerate(p))
            / (2 if objective == "binary_decisive" else 1)
            for _, p, i in sample
        ]
        binary = objective == "binary_decisive"
        decisions = (
            [(int(p[1] > p[0]), i) for _, p, i in sample if p[0] != p[1]]
            if binary
            else []
        )
        ag = dict(
            objective=objective,
            target=target,
            method=method,
            cohort=cohort,
            n=len(sample),
            games=len({r["event"] for r, p, i in sample}),
            distinct_players=len({r["person"] for r, p, i in sample}),
            brier=mean(b),
            log_loss=-mean(log(v) for v in q) if min(q) > 0 else None,
            log_loss_state="finite" if min(q) > 0 else "positive_infinity",
            zero_mass_contradictions=q.count(0),
            correct=sum(a == b for a, b in decisions),
            incorrect=sum(a != b for a, b in decisions),
            abstentions=len(sample) - len(decisions) if binary else None,
            accuracy=mean(a == b for a, b in decisions) if decisions else None,
            over=sum(a == 0 for a, b in decisions),
            under=sum(a == 1 for a, b in decisions),
        )
        aggregates.append(ag)
    return results, aggregates


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--evidence", type=Path, required=True)
    ap.add_argument("--private-out", type=Path, required=True)
    ap.add_argument("--report", type=Path, required=True)
    ap.add_argument("--prepare-from", type=Path)
    a = ap.parse_args()
    check(REG, REGSHA)
    if a.prepare_from:
        prepare(a.prepare_from, a.evidence)
    else:
        locks = json.loads((REPORT / "expanded-law-inputs.json").read_bytes())
        for k, sha in locks["minimized"].items():
            check(a.evidence / k, sha)
    terms = list(gz_records(a.evidence / "terms.ndjson.gz"))
    laws = list(gz_records(a.evidence / "laws.ndjson.gz"))
    preds = forecast(terms, laws)
    a.private_out.mkdir(parents=True, exist_ok=True)
    forecast_path = a.private_out / "forecasts.ndjson.gz"
    put(forecast_path, preds, immutable=True)
    if a.prepare_from:
        extract_grades(a.prepare_from, a.evidence, terms)
        write(
            REPORT / "expanded-law-inputs.json",
            dict(
                registration_sha256=REGSHA,
                source_projection_sha256=TERMS,
                official_credit_source_sha256=CREDITS,
                minimized={
                    k: digest(a.evidence / k)
                    for k in ("terms.ndjson.gz", "laws.ndjson.gz", "credits.ndjson.gz")
                },
            ),
        )
    rows, scores = grade(
        preds, terms, list(gz_records(a.evidence / "credits.ndjson.gz"))
    )
    score_path = a.private_out / "group-scores.ndjson.gz"
    put(score_path, scores, immutable=True)
    public_scores = []
    for result in scores:
        row = dict(result)
        if row["n"] == 1:
            for k in (
                "brier",
                "log_loss",
                "log_loss_state",
                "zero_mass_contradictions",
                "correct",
                "incorrect",
                "abstentions",
                "accuracy",
                "over",
                "under",
            ):
                row[k] = None
            row["disclosure"] = (
                "Single captured term; complete scores in the owner evidence."
            )
        public_scores.append(row)
    grade_path = a.private_out / "grades.ndjson.gz"
    put(grade_path, rows, immutable=True)
    counts = Counter(
        (r["target"], r["cohort"], r["status"], r["grade_state"]) for r in rows
    )
    kind = Counter(p["source_state"] for p in preds)
    public = dict(
        id="s81a-recovered-expanded-personal-lines-saved-laws-v1",
        registration_sha256=REGSHA,
        populations=[
            dict(target=k[0], cohort=k[1], status=k[2], grade_state=k[3], source_rows=v)
            for k, v in sorted(counts.items())
        ],
        scores=public_scores,
        source_evidence=kind,
        support=dict(
            source_rows=len(terms),
            matched_terms=sum(r["status"] == "saved_law_matched" for r in rows),
            qualified_statistical_terms=sum(
                r["grade_state"] == "qualified_statistic" for r in rows
            ),
            independently_matched_publisher_actuals=sum(
                r["publisher_actual_matches"] is True for r in rows
            ),
            disagreeing_publisher_actuals=sum(
                r["publisher_actual_matches"] is False for r in rows
            ),
            confirmed_native_pregame_terms=0,
            qualified_historical_venue_actions=0,
            verified_venue_settlements=0,
            prospective_selection_issues=0,
            fit_calls=0,
        ),
        commitments={
            "predictions": digest(forecast_path),
            "grades": digest(grade_path),
            "complete_scores": digest(score_path),
        },
        qualification="Partial third-party publisher terms, scored only as a full-game statistical sensitivity. Original period, sides, and original historical quote clock are incompletely bound. Different thresholds against one athlete-game share an outcome. The disappeared page edition has its own weaker provenance and cohort. No Top Six, repeatable predictive improvement, genuine historical selectable-side results, or venue settlement follows from these records.",
    )
    write(a.report, public)


if __name__ == "__main__":
    main()
