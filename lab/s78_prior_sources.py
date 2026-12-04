"""Bind the carryover experiment to the retained official and corrected histories."""

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3

from .environment_db import franchise
from .s77_intake import number
from .workload_study_snaps import joined_rows


ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "reports/section78/carryover-registration.json"
EXPECTED_REG = "7c9a688fcd8cfab71be195e9e0f9259e6b74662c6f7d279e1a8aee1c065ed7ab"
STATS = {
    "pass_yd": "passing_yards", "pass_td": "passing_td", "pass_cmp": "completions",
    "pass_att": "attempts", "pass_int": "passing_int", "rush_yd": "rushing_yards",
    "rush_att": "carries", "rec": "receptions", "rec_yd": "receiving_yards",
}
ROLES = {"RB", "TE", "WR", "QB"}
HISTORY = "history.ndjson.gz"
GAMES = "schedule.ndjson.gz"
OFFERS = "offers.ndjson.gz"
LABELS = "labels.ndjson.gz"


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def registration():
    if digest(REG) != EXPECTED_REG:
        raise ValueError("Carryover protocol digest differs from registration.")
    return json.loads(REG.read_text())


def write_rows(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as out:
        for row in rows:
            out.write((json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode())


def read_rows(path):
    with gzip.open(path, "rt") as f:
        for line in f:
            yield json.loads(line)


def dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n")


def raw_database(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def make_inputs(evidence, out, public):
    reg = registration()
    paths = [evidence / name for name in reg["inputs"]]
    for name, h in reg["inputs"].items():
        if digest(evidence / name) != h:
            raise ValueError(f"Input lock failed: {name}")
    envfile = evidence / "environment/context-history-861f182bfcc82c70.sqlite"
    extfile = evidence / "external/registered-v1.sqlite"
    db, ext = raw_database(envfile), raw_database(extfile)
    statistics = []
    source_counts = Counter()
    donors, games = [], []
    for season in range(2017, 2025):
        schedule, merged, coverage = joined_rows(db, ext, season)
        for week, rows in sorted(schedule.items()):
            for r in rows:
                games.append(dict(season=season, week=week, game=r["game_id"],
                                  home=franchise(r["home"]), away=franchise(r["away"])))
        for week, records in merged.items():
            for r in records.values():
                if r.get("position") not in ROLES or not (r.get("snap") or 0) > 0:
                    continue
                values = {cat: r.get(field) for cat, field in STATS.items()}
                a, b = values["rush_yd"], values["rec_yd"]
                values["rush_rec_yd"] = a + b if number(a) and number(b) else None
                donors.append(dict(season=season, week=week, game=r["game_id"], player=r["gsis_id"],
                                   team=franchise(r["team"]), role=r["position"], values=values))
        statistics.append(dict(season=season, source="weekly/snap/roster exact join",
                               schedule_games=sum(map(len, schedule.values())), **coverage))
    history = evidence / "section77/intake"
    for row in read_rows(history / HISTORY):
        if row["appearance"] != "Positive offensive participation" or row["role"] not in ROLES:
            raise ValueError("Unqualified corrected historical donor")
        values = {k: row["stats"].get(k) for k in [*STATS, "rush_rec_yd"]}
        donors.append(dict(season=row["season"], week=row["week"], game=row["game"], player=row["gsis"],
                           team=franchise(row["team"]), role=row["role"], values=values))
        source_counts[row["season"]] += 1
    for row in read_rows(history / GAMES):
        games.append(dict(season=row["season"], week=row["week"], game=row["game"],
                          home=franchise(row["home"]), away=franchise(row["away"])))
    for y, n in sorted(source_counts.items()):
        statistics.append(dict(season=y, source="qualified Section 77 positive offensive history",
                               qualified_player_games=n, schedule_games=sum(r["season"] == y for r in games)))
    games.sort(key=lambda r: (r["season"], r["week"], r["game"]))
    donors.sort(key=lambda r: (r["season"], r["week"], r["game"], r["player"], r["team"]))
    keys = [(r["game"], r["player"]) for r in donors]
    if len(set(keys)) != len(keys) or len({g["game"] for g in games}) != len(games):
        raise ValueError("Duplicate event-player or schedule identity")
    event = {r["game"]: r for r in games}
    for r in donors:
        g = event[r["game"]]
        if (g["season"], g["week"]) != (r["season"], r["week"]) or r["team"] not in (g["away"], g["home"]):
            raise ValueError("Donor is outside its game")
    offers = []
    for r in read_rows(history / OFFERS):
        if r["edition"] == "original_preslate":
            offers.append(dict(id=r["offer_id"], game=r["game"], season=r["season"], week=r["week"],
                               player=r["gsis"], team=franchise(r["team"]), role=r["role"],
                               category=r["category"], line=r["line"], provider=r["literal_provider"]))
    ids = {o["id"] for o in offers}
    labels = [dict(id=r["offer_id"], actual=r["actual"] if r["offensive_appearance"] else None,
                   state=r["state"]) for r in read_rows(history / LABELS) if r["offer_id"] in ids]
    if len(ids) != len(offers) or sorted(ids) != sorted(r["id"] for r in labels):
        raise ValueError("Offer/label mismatch or duplicate")
    for name, records in [(HISTORY, donors), (GAMES, games), (OFFERS, sorted(offers, key=lambda r: r["id"])),
                          (LABELS, sorted(labels, key=lambda r: r["id"]))]:
        write_rows(out / name, records)
    counts = {}
    for r in donors:
        key = r["season"]
        if key not in counts:
            counts[key] = Counter()
        counts[key]["positive_offense"] += 1
        for c, v in r["values"].items():
            counts[key][c + "_known"] += number(v)
            counts[key][c + "_zero"] += number(v) and v == 0
    for row in statistics:
        row.update(counts[row["season"]])
    def asset_list(conn, query):
        return [dict(r) for r in conn.execute(query)]
    native_stats = asset_list(db, "SELECT sha256,label,url,source_updated_at,collection_receipt_at,vintage FROM sources ORDER BY label,sha256")
    extensions = asset_list(ext, "SELECT name,digest,asset_id,collected,updated,source_url FROM source ORDER BY name")
    db.close()
    ext.close()
    receipt = dict(schema="s78-carryover-qualification/1", registration_sha256=EXPECTED_REG,
                   raw_inputs={p.relative_to(evidence).as_posix():digest(p) for p in paths},
                   normalized_inputs={n:digest(out/n) for n in (HISTORY,GAMES,OFFERS,LABELS)},
                   seasons=statistics, retained_source_inventory=dict(context=native_stats,extension=extensions),
                   source_clocks="Donor eligibility by credited event week. Source archive and row revision clocks are later-retained. Reanalysis cannot certify the original availability of each revised credit.",
                   roles="Stable GSIS and matching role. Older roster-snap rows with missing or conflicting role are excluded. Earlier team differences can demonstrate different prior teams; their cause is not inferred.",
                   context_limits="The archives include weekly rosters/workloads and qualified snaps for 2017–26. Qualified full credited PBP inputs for current expanded target laws cover 2025–26. No authenticated historical pregame QB/coordinator/defensive personnel change classifications or earlier dated prop/point boards for 2017–25 are supplied by these sources.")
    for path in [public / "carryover-sources.json", out / "sources.json"]:
        dump(path, receipt)



def source_overlap(evidence,out,public):
    """Quantify the statistical-series change on two seasons covered by both sources."""
    reg=registration()
    sqlite_files=("environment/context-history-861f182bfcc82c70.sqlite","external/registered-v1.sqlite")
    for name in sqlite_files:
        if digest(evidence/name)!=reg["inputs"][name]:
            raise ValueError("Overlap comparison database changed")
    db,ext=map(raw_database,(evidence/p for p in sqlite_files))
    received={r["season"]:{} for r in read_rows(out/HISTORY) if r["season"]>=2025}
    for r in read_rows(out/HISTORY):
        if r["season"] in received:
            received[r["season"]][r["game"],r["player"]]=r
    panels=[]
    for y,corrected in sorted(received.items()):
        _,byweek,_=joined_rows(db,ext,y)
        old={(r["game_id"],r["gsis_id"]):r for by_id in byweek.values() for r in by_id.values() if (r.get("snap") or 0)>0}
        both=set(old)&set(corrected)
        concordant=[key for key in sorted(both)
                    if (old[key]["team"],old[key]["position"])==(corrected[key]["team"],corrected[key]["role"])]
        for category in [*STATS,"rush_rec_yd"]:
            coverage=Counter()
            for key in concordant:
                r=old[key]
                av=r.get(STATS.get(category,"unused"))
                if category=="rush_rec_yd":
                    a,b=r.get("rushing_yards"),r.get("receiving_yards")
                    av=a+b if number(a) and number(b) else None
                bv=corrected[key]["values"].get(category)
                if av is not None and bv is not None:
                    coverage["both_numeric"]+=1
                    coverage["numeric_agreement" if av==bv else "numeric_disagreement"]+=1
                elif av is None and bv is not None:
                    coverage["corrected_only_zero" if bv==0 else "corrected_only_nonzero"]+=1
                elif av is not None:
                    coverage["weekly_only_numeric"]+=1
                else:
                    coverage["both_unknown"]+=1
            panels.append(dict(season=y,category=category,weekly_snap_player_games=len(old),
                               corrected_player_games=len(corrected),matched_player_games=len(both),
                               matched_team_role=len(concordant),**coverage))
    db.close();ext.close()
    dump(public/"carryover-source-overlap.json",dict(scope="Diagnostic source seam on overlapping full seasons. Official feed snapshots are correlated; agreement does not constitute independent corroboration. The carryover experiment preserves the originally registered source priority.",panels=panels,raw_inputs=reg["inputs"]))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--public", type=Path, required=True)
    p.add_argument("--cross-check", action="store_true")
    flags = p.parse_args()
    if flags.cross_check:
        source_overlap(flags.evidence,flags.out,flags.public)
    else:
        make_inputs(flags.evidence, flags.out, flags.public)
