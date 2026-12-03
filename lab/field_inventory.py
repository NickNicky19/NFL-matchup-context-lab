"""Offline field-level provenance, completeness, dictionary bindings and research qualification."""

from collections import Counter
import argparse, csv, gzip, io, json
from pathlib import Path
from . import tactical_inputs as src

OTHER = (
    "depth_charts_2026.csv.gz",
    "injuries_2026.csv.gz",
    "advstats_week_def_2026.csv.gz",
    "advstats_week_pass_2026.csv.gz",
    "advstats_week_rush_2026.csv.gz",
    "advstats_week_rec_2026.csv.gz",
    "ngs_passing.csv.gz",
    "ngs_rushing.csv.gz",
    "ngs_receiving.csv.gz",
    "ep_weekly_2026.csv",
)
PRIOR = "play_by_play_2025.csv.gz"
MISS = {"", "NA", "NaN", "nan", "NULL", "None"}
DICTS = [
    ("play_by_play", "pbp"),
    ("participation", "participation"),
    ("ftn", "ftn_charting"),
    ("roster", "rosters"),
    ("snap", "snap_counts"),
    ("injuries", "injuries"),
    ("depth", "depth_charts"),
    ("ngs", "nextgenstats"),
    ("stats_player", "playerstats"),
    ("stats_team", "playerstats"),
    ("games", "schedules"),
    ("ep_weekly", "ffopps"),
    ("advstats_week_pass", "pfr_passing"),
    ("players", "players"),
]
FEATURES = {
    "run_location",
    "run_gap",
    "pass_location",
    "air_yards",
    "receiver_player_id",
    "qb_dropback",
    "pass_attempt",
    "rush_attempt",
    "yards_gained",
    "sack",
    "qb_scramble",
    "sacks_suffered",
    "offense_snaps",
    "carries",
    "attempts",
    "targets",
    "receiving_yards",
    "rushing_yards",
    "passing_yards",
}


def decode(path):
    f = (
        gzip.open(path, "rt", encoding="utf-8-sig", newline="")
        if path.suffix == ".gz"
        else path.open(encoding="utf-8-sig", newline="")
    )
    return f


def run(external, other, field_sources, out):
    src.private(out)
    spec = json.loads((src.ROOT / "registry/period-field-sources-v1.json").read_bytes())
    docs = {}
    for name, s in spec["files"].items():
        if not name.endswith(".csv"):
            continue
        text = src.check((field_sources / name).read_bytes(), s).decode("utf-8-sig")
        sep = ";" if ";" in text.splitlines()[0] and "," not in text.splitlines()[0] else ","
        m = {}
        for row in csv.DictReader(io.StringIO(text), delimiter=sep):
            r = {k.lower(): v for k, v in row.items() if k}
            field = r.get("field") or r.get("field_name")
            if field:
                m[field] = r.get("description") or ""
        docs[name] = m
    inventory = []
    summary = {}
    for name in (
        src.PLAY,
        src.CHART,
        src.PLAYER,
        src.TEAM,
        src.SNAP,
        src.ROLE,
        src.SCHEDULE,
        src.HISTORICAL,
        *OTHER,
        PRIOR,
    ):
        rec = spec["files"][name] if name == PRIOR else src.LOCK[name] | src.REVISIONS.get(name, {})
        path = (field_sources if name == PRIOR else other if name in OTHER else external) / name
        src.check(path.read_bytes(), rec)
        dictionary = next(("dictionary_" + d + ".csv" for prefix, d in DICTS if prefix in name), None)
        defs = docs.get(dictionary, {})
        known = Counter()
        zero = Counter()
        n = 0
        years = set()
        weeks = set()
        games = set()
        with decode(path) as io_:
            reader = csv.DictReader(io_)
            columns = reader.fieldnames
            for r in reader:
                season = r.get("season") or str(r.get("nflverse_game_id", ""))[:4]
                kind = r.get("season_type") or r.get("game_type")
                if season and season.isdigit() and int(season) > 2026:
                    continue
                if kind and kind not in ("REG", "Regular Season", "Regular", "2"):
                    continue
                n += 1
                if season:
                    years.add(season)
                if r.get("week"):
                    weeks.add((season, r["week"]))
                if r.get("game_id") or r.get("nflverse_game_id"):
                    games.add(r.get("game_id") or r.get("nflverse_game_id"))
                for k in columns:
                    if r[k] is None or r[k] in MISS:
                        continue
                    known[k] += 1
                    zero[k] += r[k] in ("0", "0.0", "0.00", "FALSE", "False")
        rights = (
            "FTN Data via nflverse, CC BY-SA 4.0"
            if name.startswith("ftn")
            else "ffverse expected opportunity, CC BY-SA 4.0"
            if name.startswith("ep_weekly")
            else "NFL Next Gen Stats via nflverse, derived coverage only"
            if name.startswith("ngs")
            else "Pro Football Reference via nflverse, derived coverage only"
            if name.startswith(("advstats", "snap_"))
            else "nflverse with original source attribution, derived coverage only"
        )
        dates = sorted(x for x in years if x.isdigit())
        years_label = f"{dates[0]}–{dates[-1]}" if dates else "See release dataset season"
        clock = rec.get("updated_at") or rec.get("source_updated_at")
        for k in columns:
            inventory.append(
                dict(
                    source_dataset=name,
                    field=k,
                    description=defs.get(k) or "See versioned source schema; field mapping is unverified",
                    dictionary=dictionary if k in defs else None,
                    eligible=n,
                    known=known[k],
                    missing=n - known[k],
                    reported_zero_or_false=zero[k],
                    coverage=known[k] / n if n else None,
                    source_sha256=rec["sha256"],
                    available_seasons=years_label,
                    observed_release_at=rec.get("observed_at") or spec["checked_at"],
                    source_update=clock,
                    rights=rights,
                    timing="Retrospective release; row clock not assumed at forecast cutoff",
                    feature_test="Included in a registered feature family; individual effect unidentified"
                    if k in FEATURES
                    else "No isolated predictive value established",
                    status="Documented field" if k in defs else "Field meaning requires source review",
                )
            )
        summary[name] = dict(
            rows=n,
            fields=len(columns),
            known_fields=sum(known[k] > 0 for k in columns),
            years=years_label,
            games=len(games),
            season_weeks=len(weeks),
            sha256=rec["sha256"],
        )
    src.put(out / "fields.json", inventory)
    src.put(out / "field_summary.json", summary)
    return dict(fields=len(inventory), families=len(summary), historical=summary[PRIOR])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for k in ("external", "other", "field-sources", "out"):
        cli.add_argument("--" + k, type=Path, required=True)
    print(json.dumps(run(**vars(cli.parse_args())), sort_keys=True))
