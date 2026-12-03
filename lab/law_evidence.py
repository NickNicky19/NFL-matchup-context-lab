"""Audit already-issued law products and their applicability to the pinned W13 board. No fitting."""
from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import io
import json
import lzma
import math
from pathlib import Path
from statistics import mean

from .export import Snapshot, encoded, exact_offers
from .export_history import event_map, identify, timestamp
from .sources import BOARD_PATH, PIN, git_blob, immutable_write, read_url

ROOT = Path(__file__).resolve().parents[1]
C02 = "v2-c02-explicit-lag-block-removal-leaf-cdf-v1"
PROCEDURES = {
    C02: "C02 Leaf · H-MULTI",
    "v2-distribution-controls-reconstruction-v2:ordered_leaf_cdf": "Leaf · H-MULTI",
    "v2-distribution-controls-reconstruction-v2:regularized_glm_law": "GLM law · H-MULTI",
}


class Evidence:
    def __init__(self, cache, fetch=False, registry=ROOT / "registry/law-inputs.json"):
        self.cache = Path(cache)
        if self.cache.resolve().is_relative_to(ROOT):
            raise ValueError("Place the evidence cache outside the public repository")
        self.records = json.loads(registry.read_bytes())
        self.fetch = fetch

    def url(self, key):
        r = self.records[key]
        return f"https://github.com/{r['repo']}/blob/{r['revision']}/{r['path']}"

    def read(self, key):
        r = self.records[key]
        path = self.cache / r["revision"] / r["path"]
        if not path.exists() and self.fetch:
            raw = read_url(f"https://raw.githubusercontent.com/{r['repo']}/{r['revision']}/{r['path']}")
            self.check(raw, r)
            immutable_write(path, raw)
        raw = path.read_bytes()
        self.check(raw, r)
        return raw

    @staticmethod
    def check(raw, r):
        if (len(raw), git_blob(raw), hashlib.sha256(raw).hexdigest()) != (r["bytes"], r["git_blob"], r["sha256"]):
            raise ValueError(f"Changed probability-study source {r['path']}")

    def json(self, key):
        return json.loads(self.read(key))

    def csv(self, key):
        return list(csv.DictReader(io.StringIO(self.read(key).decode())))


def board_offers(board):
    offers = {}
    games = event_map(board["games"])
    for player in board["players"]:
        ident = identify(player, games, board["season"], board["week"])
        for prop in player["props"]:
            for book, line in exact_offers(prop):
                key = (ident["season"], ident["week"], ident["event"], ident["player_id"],
                       prop["key"], book, line, "full_game")
                if key in offers:
                    raise ValueError("Duplicate board offer identity")
                offers[key] = ident["position"]
    return offers


def c_role_contract(evidence):
    # Parse the verified public constant as data. No imported model or execution.
    body = ast.parse(evidence.read("c_contracts"))
    assignments = [node for node in body.body if isinstance(node, ast.Assign)
                   and any(isinstance(n, ast.Name) and n.id == "CATEGORIES" for n in node.targets)]
    if len(assignments) != 1:
        raise ValueError("Missing canonical C category contract")
    query = evidence.read("c_query")
    if b"query=[r for r in candidates if r['position'] in roles]" not in query:
        raise ValueError("Recheck C's prospective query role selection")
    evidence.json("c_protocol")
    return {k: set(spec[4]) for k, spec in ast.literal_eval(assignments[0].value).items()}


def eligible_roles(primary, owner, category, c_roles):
    if not primary:
        return set()
    roles = primary.get("roles")
    if isinstance(roles, list):
        return set(roles)
    if owner == "C" and category == "rec" and isinstance(roles, str) and roles.startswith("Qualified WR/TE only"):
        return {"WR", "TE"}
    if owner == "C" and (primary.get("id") or "").startswith("C-FORWARD-P2-v4/"):
        return c_roles.get(category)
    # A category contract alone cannot identify the model's qualified role population.
    return None


def current_gate(board, evidence):
    readiness = evidence.json("c_readiness")
    status = {(r["owner"], r["category"]): r for r in evidence.csv("c_status") if r["lane"] == "W13_RESEARCH_CURRENT"}
    offers = board_offers(board)
    summary = {"current_offers": len(offers), "roster_checked_utc": readiness["checked_UTC"],
               "separate_thursday_origin": readiness["origin"]["id"]}
    g = readiness["origin"]["native_event"]
    summary["thursday_first_event_board_offers"] = sum(k[2] == g for k in offers)
    out = []
    c_roles = c_role_contract(evidence)
    for row in evidence.json("c_roster")["entries"]:
        owner, cat = row["owner"], row["category"]
        if owner not in {"A", "B", "C"}:
            continue
        primary = row["primary"]
        state = status[(owner, cat)]
        count = int(state["received_by_C"])
        if count or int(state["issued"]):
            raise ValueError("This checkpoint requires reopening the nonempty original packet")
        roles = eligible_roles(primary, owner, cat, c_roles)
        category = "fpts" if cat == "nick-chart-ppr-v1" else cat
        relevant = [position for k, position in offers.items() if k[4] == category]
        overlap = sum(pos in roles for pos in relevant) if roles is not None else None
        out.append({"season": 2026, "week": 13, "owner": owner, "category": category,
                    "model": (primary or {}).get("id"), "product": (primary or {}).get("functional"),
                    "board_offers": len(relevant), "role_overlap": overlap, "received": count,
                    "exact_probabilities": 0, "status": "No received original" if primary else "Unsupported"})
    if len(out) != 36 or len({(r["owner"], r["category"]) for r in out}) != 36:
        raise ValueError("Unreconciled owner/category population")
    summary["shape_overlap_by_owner"] = {owner: sum(r["role_overlap"] or 0 for r in out if r["owner"] == owner)
                                         for owner in ("A", "B", "C")}
    summary["unresolved_role_offer_counts"] = {owner: sum(r["board_offers"] for r in out if r["owner"] == owner
                                                          and r["role_overlap"] is None) for owner in ("A", "B", "C")}
    return out, summary


def c_replay(evidence):
    forecasts_bytes = evidence.read("c_forecasts")
    digest = hashlib.sha256(forecasts_bytes).hexdigest()
    run_raw = evidence.read("c_run")
    run = json.loads(run_raw)
    receipt, grades = evidence.json("c_server"), evidence.json("c_grades")
    if (not receipt["qualified_prospective"] or not receipt["fresh_GitHub_bytes_verified"]
            or digest != receipt["forecast_blob_SHA256"] or digest != grades["forecast_SHA256"]
            or receipt["run_manifest_SHA256"] != hashlib.sha256(run_raw).hexdigest()
            or timestamp(receipt["server_check_completed_UTC"]) >= timestamp(run["first_kickoff_UTC"])):
        raise ValueError("Source resolution or pregame receipt mismatch")
    predictions = json.loads(lzma.decompress(forecasts_bytes))
    actuals = {r["forecast_id"]: r for r in grades["grades"]}
    if (set(actuals) != {r["forecast_id"] for r in predictions}
            or len(actuals) != len(predictions) or len(actuals) != len(grades["grades"])):
        raise ValueError("Unmatched forecast-to-grade population")
    errors, nll, discrepancies = [], [], []
    for p in predictions:
        g = actuals[p["forecast_id"]]
        if p["run_id"] != grades["run_id"] or any(p[k] != g[k] for k in ("player_id", "game_id", "category")):
            raise ValueError("Event, player, model or target identity mismatch")
        if g["state"] != "GRADED_PLAYED":
            continue
        mu, y = p["law"]["mu"], g["actual"]
        if p["law"]["kind"] != "POISSON" or not isinstance(y, int) or y < 0 or mu <= 0:
            raise ValueError("Unsupported native grade or count law")
        error = mu - y
        score = mu - y * math.log(mu) + math.lgamma(y + 1)
        discrepancies.extend([abs(error ** 2 - g["mean_squared_error"]), abs(score - g["NLL"])])
        errors.append(error)
        nll.append(score)
    if max(discrepancies) > 1e-8 or run["forecast_rows"] != len(predictions):
        raise ValueError("Independent replay disagrees with upstream numerical grade")
    return {"season": 2026, "week": 10, "event": predictions[0]["espn_event_id"], "category": "rec",
            "model": predictions[0]["model_id"], "n": len(errors), "issued": len(predictions),
            "unknown": len(predictions) - len(errors), "games": len({p["game_id"] for p in predictions}),
            "mae": mean(map(abs, errors)), "rmse": math.sqrt(mean(e*e for e in errors)),
            "bias": mean(errors), "nll": mean(nll), "real_offers": run["real_offers"],
            "probabilities_at_line": sum(p["probability_at_line"] is not None for p in predictions),
            "status": "Pregame native replay"}


def b_evidence(evidence):
    lookup = {r["record_id"]: r for r in evidence.json("b_bins")}
    receipt = evidence.json("b_receipt")
    vals, bins = [], []
    for r in evidence.csv("b_score"):
        model = r["procedure_id"]
        if r["history_regime"] != "H-MULTI" or model not in PROCEDURES:
            continue
        n = int(r["n"])
        period = "2026 W5–7"
        vals.append({"owner": "B", "category": r["target"], "period": period, "model": PROCEDURES[model],
                     "n": n, "offers": int(r["outer_source_offers"]), "brier": float(r["candidate_brier"]),
                     "log_loss": float(r["candidate_log_loss"]), "neutral_brier": float(r["neutral_brier"]),
                     "prevalence_brier": float(r["earlier_prevalence_brier"]), "status": "Retrospective"})
        if model != C02:
            continue
        breakdown = lookup[r["source_record_id"]]["calibration_bins"]
        cells = {(x["region"], x["bin"]): x for x in breakdown}
        for side in ("over", "under", "push"):
            total = 0
            for i in range(10):
                cell = cells.get((side, i), {})
                size = cell.get("n", 0)
                total += size
                bins.append({"side": side.capitalize(), "period": period, "model": PROCEDURES[model],
                             "category": r["target"], "lower": i/10, "upper": (i+1)/10, "n": size,
                             "mean_probability": cell.get("mean_probability"), "observed_rate": cell.get("actual_frequency"),
                             "status": "Retrospective"})
            if total != n:
                raise ValueError(f"Calibration denominator differs from score for {r['target']}/{side}")
    if len(vals) != 30 or receipt["new_fits"] != 0:
        raise ValueError("Unexpected probability comparison scope")
    return vals, bins


def a_evidence(evidence):
    study = evidence.json("a_result")
    evidence.read("a_review")
    if study["independent_acceptance"]["mismatches"] or not study["state"].endswith("PASS"):
        raise ValueError("Independent source receipt changed")
    pooled = study["metrics"]["2023+2024"]
    pop = pooled["population"]
    rows = []
    for delta in study["pooled_paired_diagnostics"]:
        name = delta["candidate"]
        base = name.split("__")[0]
        fitted = pooled["methods"][name]
        difference = fitted["Brier"] - pooled["methods"][base]["Brier"]
        if not math.isclose(difference, delta["pooled_Brier_delta_minus_own_base"], abs_tol=1e-12):
            raise ValueError("Frozen calibration metrics disagree")
        rows.append({"owner": "A", "period": "2023–24 regular seasons", "category": "anytime_td", "model": name,
                     "n": pop["scored"], "eligible": pop["offered"], "brier": fitted["Brier"],
                     "log_loss": fitted["log_loss"], "base_brier": pooled["methods"][base]["Brier"],
                     "delta": difference, "ci_low": delta["Brier_week_CI95"][0], "ci_high": delta["Brier_week_CI95"][1],
                     "status": "Independently checked aggregate"})
    return rows


DESCRIPTIONS = {
    "law_eligibility": ("Owner product and offer compatibility", "W13 snapshot checked against the C owner roster. Role overlap counts matching categories and declared positions; unknown roles stay blank. Exact probabilities require an original, time-bound query, matching book/line/action contract and calibration. Each owner is evaluated against the same offers.", "c_readiness"),
    "probability_baselines": ("Historical probability comparisons", "Session B's W5–7 development-exposed appearance-conditioned scores. Compare fixed H-MULTI challengers to neutral and earlier same-position prevalence on each category's matched rows. Outcomes include pushes under B's diagnostic. The observations overlap across models.", "b_score"),
    "reliability": ("Observed frequency by probability bin", "B's frozen C02 Leaf H-MULTI diagnostics. Within one category and side, compare mean predicted probability to observed frequency. The last bin includes 1. Empty bins have zero cases. These three-week results cannot establish W13 calibration or action under a book’s rules.", "b_bins"),
    "law_validation": ("Frozen reception law replay", "Independent evaluation of C’s pregame count law against its exact native player-game grade identities. Errors use the unrounded Poisson mean. NLL is the log loss of the observed reception count. Seven unresolved outcomes stay in the issued denominator. One game cannot establish out-of-sample generality.", "c_grades"),
    "calibration_comparison": ("Anytime touchdown calibration comparison", "A's fixed rushing-or-receiving TD event among RB/WR/TE players conditional on playing. Each calibration result uses the same eligible 2023–24 observations. Delta is calibrated minus original Brier. Bounds use A's week-block interval. Shared outcomes cannot be pooled as distinct cases.", "a_result"),
}

LABELS = {
    "n": "Known cases", "low": "Lower bound", "delta": "Brier difference", "real_offers": "Qualified offers",
    "role_overlap": "Category & role matches", "received": "Original rows received", "eligible": "Eligible rows",
    "exact_probabilities": "Qualified exact probabilities", "bias": "Mean minus actual",
    "ci_low": "95% lower (week)", "ci_high": "95% upper (week)", "nll": "Count NLL",
    "mae": "MAE", "rmse": "RMSE", "board_offers": "W13 offers", "offers": "Outer source offers",
}


def build(evidence_cache, board_cache, output, fetch=False):
    evidence = Evidence(evidence_cache, fetch)
    snap = Snapshot(board_cache, PIN)
    snap.verify_manifest()
    board = snap.json(BOARD_PATH)
    eligible, summary = current_gate(board, evidence)
    source_scope = evidence.json("c_offer_scope")
    b, bins = b_evidence(evidence)
    checked = summary["roster_checked_utc"]
    tables = {"law_eligibility": eligible, "probability_baselines": b, "reliability": bins,
              "law_validation": [c_replay(evidence)], "calibration_comparison": a_evidence(evidence)}
    summary.update({
        "exact_offer_probabilities": sum(x["exact_probabilities"] for x in eligible),
        "historical_c_inventory_views": source_scope["historical_candidate_views"],
        "historical_c_offers_admitted": source_scope["historical_qualified_offers"],
        "w10_frozen_reception_law": tables["law_validation"][0],
        "a_calibrators_worse_than_own_base": sum(v["delta"] > 0 for v in tables["calibration_comparison"]),
    })
    out = Path(output)
    if out.exists() and any(out.iterdir()):
        raise ValueError("Use an empty staging directory")
    out.mkdir(parents=True, exist_ok=True)
    datasets = []
    for name, rows in tables.items():
        title, description, ref = DESCRIPTIONS[name]
        data = encoded(rows)
        path = name + ".json"
        (out / path).write_bytes(data)
        cols = [{"key": k, "label": LABELS.get(k, k.replace("_", " ").capitalize())} for k in rows[0]]
        part = {"path": path, "rows": len(rows), "sha256": hashlib.sha256(data).hexdigest(),
                "source_url": evidence.url(ref)}
        if name == "law_eligibility":
            part.update(season=2026, week=13)
        if name == "law_validation":
            part.update(season=2026, week=10)
        datasets.append({"id": name, "title": title, "description": description, "columns": cols, "row_count": len(rows),
                         "source_url": evidence.url(ref), "status": "Research", "partitions": [part]})
    manifest = {"schema_version": 1, "as_of": checked, "season": 2026, "week": 13, "datasets": datasets,
                "revision": evidence.records["c_roster"]["revision"], "board_revision": PIN, "summary": summary}
    (out / "manifest.json").write_bytes(encoded(manifest))
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--board-cache", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--fetch", action="store_true", help="Download missing allowlisted immutable evidence")
    args = parser.parse_args()
    manifest = build(args.cache, args.board_cache, args.out, args.fetch)
    print(json.dumps(manifest["summary"], indent=2))
