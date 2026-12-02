"""Allowlisted, derived research partitions. Source bodies and private receipts stay in the evidence store."""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

from .reproduce import BOARD_ISSUE
from .reproduce_inputs import BOARD_REF, PANEL_REF, REVIEW_REF, ROOT

BASE = "https://github.com/NickNicky19/"
WEEK = BASE + "nicks-expert-nfl-picks/tree/" + BOARD_REF + "/output/data"
PANEL = BASE + "nicks-expert-nfl-picks/tree/" + PANEL_REF + "/reports/matchup-strength-2026-w1-w12-v1/provider-check"
REVIEW = BASE + "NFL-forecasting-V2/tree/" + REVIEW_REF + "/reports/website-w1w12-strength-review-20261202/B/provider-v1"
PANEL_TIME = "2026-12-02T18:05:18Z"
REVIEW_TIME = "2026-12-02T19:03:51Z"

SPECS = {
    "rate_factors": (
        "Player opportunity-rate estimates",
        "Each model uses earlier weeks and same-position peers within half to double the target’s prior rate. "
        "Rank 1 is toughest within each week, category, position and method. Source histories were retained after games. "
        "Qualified v0 rows have numerical research points in Week 13. OAR has a numerical product only for passing yards. Omit-one-game bounds show sensitivity where every deletion preserves support.",
        WEEK, BOARD_ISSUE,
        "player team opponent position category model rank factor prior_games peer_games peer_rows eligible denominator research_point status "
        "sensitivity_low sensitivity_high event player_id week season"),
    "adjusted_defense": (
        "Defense by opportunity-conditioned efficiency",
        "All 32 teams per category and position. Compare observed peer production with each peer’s rate-based expectation. "
        "Rank 1 allows the least production. For interceptions rank 1 represents the greatest interception pressure. "
        "Schedule, personnel and future workload effects remain open research questions.",
        WEEK, BOARD_ISSUE,
        "team position category rank factor model peer_games peer_rows eligible raw_ratio denominator status week season"),
    "adjustment_comparison": (
        "Classic strength comparisons",
        "The full Week 13 point is the published v3 reference. Counterfactual arms reuse the exact saved base. "
        "The multiplier is clipped to [0.75, 1.25], rounded to three decimals and applied before two-decimal point rounding.",
        WEEK, BOARD_ISSUE,
        "player team opponent category none half full factor base_type week position status model event player_id season"),
    "oar_comparables": (
        "W13 OAR comparable player-games",
        "Each qualified target is linked to every used peer appearance. Expected production uses the peer’s "
        "earlier-week rate times its observed workload in the peer game. The target game’s future workload stays unknown.",
        WEEK, BOARD_ISSUE,
        "player team opponent category peer prior_week prior_event denominator observed_workload observed expected "
        "prior_rate target_prior_rate position model status event player_id peer_id week season"),
    "accuracy": (
        "Matched forecast error and coverage",
        "Each row identifies the source cohort, strength, known outcomes, missing outcomes and fallback count. "
        "Provider adjudication, native-only v0 replay and the supported passing-yard pilot use distinct populations. "
        "Pooled rows group only the named cohort. MAE, RMSE and signed bias use the original category units.",
        PANEL, PANEL_TIME,
        "cohort category arm known eligible games mae rmse bias missing_actual dnp abstained fallback period model status week season"),
    "top_picks": (
        "Retained Top 12 and ordered first-six results",
        "All four historical v2 common-origin weeks, with separate Over and Under lists for each strength. "
        "Each arm used its own ordered list. Grades refer to statistical outcomes. Bookmaker action and payment remain unverified.",
        REVIEW, REVIEW_TIME,
        "week side strength selected hit miss unresolved dnp push first_six_hit first_six_miss first_six_unresolved "
        "first_six_push first_six_dnp all_six_hit membership_sha256 model status season"),
    "ordinary_sides": (
        "Ordinary Over and Under results",
        "Own-side statistical grades across the full W6–12 provider study frame. Each side is evaluated at the saved external line. "
        "Strict selection uses a positive forecast gap. Margin selection applies the inherited category-specific minimum. "
        "Missing-line, unavailable and abstention counts refer to the full arm and repeat across the two sides.",
        PANEL, PANEL_TIME,
        "period category policy side arm hit miss decided observed_hit_rate push unknown dnp eligible literal abstained "
        "missing_external_line unavailable model week status season"),
    "experiments": (
        "Registered matchup experiments",
        "Results retain their outcome exposures, cohort and product scope. All alternative point and selection arms remain research-only.",
        REVIEW, REVIEW_TIME,
        "model context_type cohort outcome finding status season"),
}
LABELS = {
    "peer": "Comparable player", "prior_week": "Peer week", "prior_event": "Peer event",
    "factor": "Factor", "rank": "Rank (1 toughest)", "prior_games": "Target prior games",
    "eligible": "Eligible", "peer_rows": "Usable peer observations", "peer_games": "Distinct peer games",
    "research_point": "Research point", "sensitivity_low": "Omit-one-game low", "sensitivity_high": "Omit-one-game high",
    "none": "No adjustment", "half": "Half adjustment", "full": "Full adjustment",
    "mae": "MAE", "rmse": "RMSE", "bias": "Signed bias", "dnp": "DNP",
    "coverage": "Coverage", "first_six_dnp": "First-six DNP", "model": "Model",
    "membership_sha256": "Ordered membership SHA-256", "all_six_hit": "All six hit",
    "fallback": "Provider fallbacks", "raw_ratio": "Observed / expected", "peer_id": "Peer player ID",
    "prior_rate": "Peer rate before game", "observed": "Peer production", "expected": "Expected peer production",
}


def encode(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n").encode()


def publish(tables, folder, report):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    tables["experiments"] = json.loads((ROOT / "registry/factors-experiments.json").read_text())["site_results"]
    index = {"schema_version": 1, "as_of": REVIEW_TIME, "datasets": []}
    for name, (title, description, source, asof, fields) in SPECS.items():
        keys = fields.split()
        groups = defaultdict(list)
        for r in tables[name]:
            row = {k: r[k] for k in keys if k in r}
            row["season"] = 2026
            if name == "accuracy":
                row["status"] = "development-exposed retrospective"
                row["period"] = "weekly" if r["week"] is not None else "pooled by cohort and control"
            if name == "top_picks":
                row["model"] = "sleeper-matchup-classic-presence-strict-v2"
            groups[row.get("week")].append(row)
        record = dict(id=name, title=title, description=description, source_url=source,
                      status="research", as_of=asof, columns=[
                          dict(key=k, label=LABELS.get(k,k.replace("_", " ").capitalize())) for k in keys], partitions=[])
        for wk, rows in sorted(groups.items(), key=lambda item: item[0] or 0):
            for offset in range(0, len(rows), 800):
                part = rows[offset:offset + 800]
                label = f"w{wk:02}" if wk is not None else "pooled"
                path = f"{name}/{label}-{1+offset//800:02}.json"
                payload = encode(part)
                dest = folder / path
                dest.parent.mkdir(exist_ok=True)
                dest.write_bytes(payload)
                record["partitions"].append(dict(path=path, rows=len(part), bytes=len(payload), season=2026, week=wk,
                                                 sha256=hashlib.sha256(payload).hexdigest()))
        record["row_count"] = sum(p["rows"] for p in record["partitions"])
        index["datasets"].append(record)
    (folder / "index.json").write_bytes(encode(index))
