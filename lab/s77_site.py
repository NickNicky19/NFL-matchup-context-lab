"""Publish the registered history-window study from aggregate score reports only."""

from collections import defaultdict
from hashlib import sha1, sha256
from io import BytesIO, TextIOWrapper
import argparse
import csv
import gzip
import json
import math
import tempfile
from pathlib import Path

from .release import validate_pack
from .rs_refresh import safe_repo_update
from .tactical_inputs import put

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/NickNicky19/NFL-matchup-context-lab"
BLOBS = "https://api.github.com/repos/NickNicky19/NFL-matchup-context-lab/git/blobs/"
HISTORICAL = "Development-exposed retrospective"
INSUFFICIENT = "Insufficient evidence"
TABLES = {
    "window_leaders": (
        "Category and policy comparisons",
        "Each row keeps its own category, objective, source window, support and reference. A lower error or larger historical hit rate alone cannot establish a preferred history length.",
    ),
    "window_bands": (
        "Player production and defensive allowance",
        "Compare prior player production and opponent allowance with the original threshold. Strong production can still fall below a high line. Paired comparisons use the exact offers where both rules issued a decision.",
    ),
    "window_points": (
        "Point error by history length",
        "MAE, RMSE and signed bias use known matched statistical outcomes. Coverage measures forecast or outcome availability within the documented eligibility frame.",
    ),
    "window_scores": (
        "Probability scores and ordinary sides",
        "Probability scores require a statistical law. Historical directional results retain separate counts for wins, losses, pushes, DNP and unknown where the source supports them.",
    ),
    "window_confidence": (
        "High-confidence results",
        "Observed hit rates and game-cluster intervals use known selected statistical outcomes in each probability bin. Coverage uses the full eligible offer count.",
    ),
    "window_paired": (
        "Matched effects and uncertainty",
        "Candidate minus reference uses both methods on the same cases. Intervals and samples apply to the specified metric, history unit and grade edition.",
    ),
    "window_support": (
        "History available at forecast origin",
        "Support and abstention counts refer to available pregame history. A calendar week, a player appearance and a defensive game are distinct history units.",
    ),
    "window_ranked": (
        "Ranked Overs, Unders and mixed selections",
        "Season windows include every recorded category, mask and capacity. Weekly browser rows cover all-category ordinary, first-six and Top 12 lists on own/common eligibility. The complete weekly download also includes category and paired-mask counts.",
    ),
    "window_portfolios": (
        "Portfolio outcomes and concentration",
        "Season windows include every registered schedule and size. Weekly browser rows show full portfolios on own/common eligibility. The complete weekly download includes individual entry sizes and paired masks. A known losing leg resolves a filled statistical ticket.",
    ),
    "window_portfolio_pairs": (
        "Portfolios on identical original offers",
        "Weekly ticket and hit-week differences compare the candidate with the saved Website benchmark. Both use the same original offered cases and registered capacity. Intervals resample whole weeks.",
    ),
    "window_expanded": (
        "First-five, longest and period comparisons",
        "Historical football statistics use the stated qualification such as reaching five carries or recording a catch. The paired result, distinct games and dependence-aware intervals refer to the same source mask.",
    ),
    "window_expanded_scores": (
        "Weekly expanded target scores",
        "Method-specific support, numerical errors, binary Brier, log loss and directional totals by target and period. Exact matched method effects have their own table.",
    ),
    "window_forecasts": (
        "Pregame research issuance",
        "Published coverage retains the issue clock, origin and grade status. Future results enter only after a separately authenticated game outcome.",
    ),
    "window_qualification": (
        "Scientific and source qualification",
        "Missing venue, price, calibration or forecast-origin evidence limits the interpretation of each historical or pregame product.",
    ),
}
LABELS = {
    "metric": "Scoring objective",
    "window": "Evaluation window",
    "status": "Evidence status",
    "calendar_window": "Prior calendar weeks",
    "player_window": "Prior player appearances",
    "defense_window": "Prior defensive games",
    "recency": "History weights",
    "method": "Matchup method",
    "selection": "Selection policy",
    "portfolio": "Portfolio policy",
    "comparison": "Eligibility and comparison",
    "mae": "MAE",
    "rmse": "RMSE",
    "bias": "Signed bias",
    "games": "Distinct games",
    "eligible": "Eligible",
    "available": "Available",
    "scored": "Scored",
    "matched": "Matched cases",
    "reference": "Reference",
    "value": "Method value",
    "reference_value": "Reference value",
    "difference": "Difference",
    "ci_low": "Interval low",
    "ci_high": "Interval high",
    "dnp": "DNP",
    "unknown": "Unknown outcomes",
    "unfilled": "Unfilled slots",
    "source_sha256": "Source SHA-256",
    "source_url": "Source report",
}
COMMON = (
    "season",
    "week",
    "position",
    "category",
    "period",
    "side",
    "model",
    "family",
    "window",
    "window_unit",
    "window_length",
    "player_window",
    "defense_window",
    "calendar_window",
    "recency",
    "method",
    "selection",
    "portfolio",
    "capacity",
    "origin",
    "cohort",
    "comparison",
    "metric",
    "status",
    "eligible",
    "available",
    "scored",
    "matched",
    "games",
    "wins",
    "losses",
    "push",
    "dnp",
    "void",
    "unknown",
    "unfilled",
    "coverage",
    "observed_hit",
    "mae",
    "rmse",
    "bias",
    "value",
    "reference",
    "reference_value",
    "difference",
    "ci_low",
    "ci_high",
    "conclusion",
)


def source(readme, name, *, section="section77"):
    raw = (readme / name).read_bytes()
    git_object = sha1(
        b"blob " + str(len(raw)).encode() + b"\0" + raw
    ).hexdigest()  # Git object name
    return (
        (json.loads(line) for line in gzip.GzipFile(fileobj=BytesIO(raw)))
        if name.endswith(".ndjson.gz")
        else csv.DictReader(TextIOWrapper(gzip.GzipFile(fileobj=BytesIO(raw)), encoding="utf-8"))
        if name.endswith(".csv.gz")
        else json.loads(raw),
        {
            "name": name,
            "sha256": sha256(raw).hexdigest(),
            "git_blob": git_object,
            "source_url": BLOBS + git_object,
            "download_url": "https://raw.githubusercontent.com/NickNicky19/NFL-matchup-context-lab/main/reports/"
            + section + "/" + name,
        },
    )


def selected(row, *fields):
    """Only explicitly named, finite scalar fields may leave an input aggregate."""
    result = {}
    for field in fields:
        if field not in row or row[field] is None:
            continue
        value = row[field]
        if (
            isinstance(value, (int, str, bool))
            or isinstance(value, float)
            and math.isfinite(value)
        ):
            result[field] = value
        else:
            raise ValueError(f"Non-scalar or non-finite public field: {field}")
    return result


def interval(row, raw, lower="ci_low", upper="ci_high"):
    if (
        isinstance(raw, (list, tuple))
        and len(raw) == 2
        and all(isinstance(v, (int, float)) and math.isfinite(v) for v in raw)
    ):
        row[lower], row[upper] = raw


def add(rows, table, item, *, source_name):
    if table not in TABLES or not item.get("status"):
        raise ValueError("Public research table or evidence status missing")
    for k, v in item.items():
        if v is not None and (
            not isinstance(v, (bool, str, int, float))
            or isinstance(v, float)
            and not math.isfinite(v)
        ):
            raise ValueError(f"Invalid aggregate value for {table}.{k}")
    rows[table].append(
        {
            **{k: v for k, v in item.items() if v is not None},
            "source_report": source_name,
        }
    )


def edition(readme, rows, sources):
    """Build row projections using only versioned public aggregate scientific outputs."""
    from . import s77_site_rows

    s77_site_rows.extract(readme, rows, sources)


def make_pack(readme, out):
    rows = defaultdict(list)
    sources = {}
    edition(readme, rows, sources)
    if not rows.get("window_leaders"):
        raise ValueError("No source-qualified category or policy comparison")
    from .s77_site_rows import navigation

    defaults, shortcuts = navigation(rows)
    facets = {
        "window_ranked": ["window", "side", "capacity"],
        "window_portfolios": ["window", "side", "schedule"],
        "window_points": ["window", "origin", "group"],
        "window_scores": ["window", "origin", "group"],
        "window_portfolio_pairs": ["window", "side", "schedule"],
        "window_confidence": ["origin", "window"],
        "window_paired": ["origin", "window"],
        "window_expanded": ["metric", "comparison"],
        "window_expanded_scores": ["period"],
    }
    return write_study_pack(
        out, rows, sources, TABLES, defaults, shortcuts, facets,
        "section77", "Section 77 registered study",
        {"window_forecasts", "window_qualification", "window_leaders"},
    )


def write_study_pack(out, rows, sources, tables, defaults, shortcuts, facets,
                     section, source_edition, mixed_status, labels=LABELS):
    """Encode aggregate reports in bounded partitions shared by history studies."""
    revision = sha256(
        json.dumps(
            {k: v["sha256"] for k, v in sources.items()}, sort_keys=True
        ).encode()
    ).hexdigest()
    datasets = []
    for table, (title, desc) in tables.items():
        records = rows[table]
        if not records:
            continue
        partition_fields = facets.get(table, [])
        buckets = defaultdict(list)
        for row in records:
            assert isinstance(row.get("week"), (type(None), int)), (
                table,
                row.get("week"),
            )
            buckets[
                (
                    row.get("season"),
                    row.get("week"),
                    row["source_report"],
                    tuple(str(row.get(k, "")) for k in partition_fields),
                )
            ].append(row)
        parts = []
        for (season, week, name, facet), bunch in sorted(
            buckets.items(),
            key=lambda kv: (kv[0][0] or 0, kv[0][1] or 0, kv[0][2], kv[0][3]),
        ):
            for offset in range(0, len(bunch), 1500):
                part = bunch[offset : offset + 1500]
                path = f"{table}/{season or 'all'}-{'pooled' if week is None else 'w' + str(week)}-{len(parts) + 1:03d}.json"
                fields = sorted(set().union(*(r.keys() for r in part)))
                constants = {
                    k: part[0][k]
                    for k in fields
                    if k in part[0] and all(k in r and r[k] == part[0][k] for r in part)
                }
                layout = [k for k in fields if k not in constants]
                put(out / path, [[r.get(k) for k in layout] for r in part])
                parts.append(
                    {
                        "path": path,
                        "season": season,
                        "week": week,
                        "rows": len(part),
                        "sha256": sha256((out / path).read_bytes()).hexdigest(),
                        "source_url": sources[name]["source_url"],
                        "constant_fields": constants,
                        "value_fields": layout,
                        "facet": dict(zip(partition_fields, facet)),
                    }
                )
        fields = set().union(*(r.keys() for r in records))
        keys = [k for k in COMMON if k in fields] + sorted(fields - set(COMMON))
        origin_files = sorted({r["source_report"] for r in records})
        url = (
            sources[origin_files[0]]["source_url"]
            if len(origin_files) == 1
            else REPO + "/tree/main/reports/" + section
        )
        datasets.append(
            {
                "id": table,
                "title": title,
                "description": desc,
                "denominator": desc,
                "complete_sources": [sources[n] for n in origin_files],
                "status": HISTORICAL
                if table
                not in mixed_status
                else "See each cohort’s evidence status",
                "source_url": url,
                "columns": [
                    {"key": k, "label": labels.get(k, k.replace("_", " ").capitalize())}
                    for k in keys
                ],
                "rows": len(records),
                "encoding": "field-arrays-v1",
                "partitions": parts,
                "default_filters": defaults.get(table, {}),
                "partition_fields": partition_fields,
                "shortcuts": shortcuts,
            }
        )
    index = {
        "schema_version": 1,
        "revision": revision,
        "dataset_sources": list(sources.values()),
        "source_edition": source_edition,
        "encoding_note": "For each partition, combine constant_fields with each JSON array indexed by value_fields. Null means the supplied aggregate has no value. The browser exports filtered records as named JSON objects.",
        "datasets": datasets,
    }
    put(out / "index.json", index)
    return validate_pack(out / "index.json")


def build(readme, out):
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".window-edition-", dir=out.parent) as tmp:
        stage = Path(tmp)
        result = make_pack(readme, stage / "pack")
        safe_repo_update([(stage / "pack", out)], stage)
        return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reports", type=Path, default=ROOT / "reports/section77")
    p.add_argument("--out", type=Path, default=ROOT / "site/data/section77")
    a = p.parse_args()
    result = build(a.reports, a.out)
    for ds in result["datasets"]:
        print(f"{ds['id']} {ds['rows']:,} rows in {len(ds['partitions'])} partitions")


if __name__ == "__main__":
    main()
