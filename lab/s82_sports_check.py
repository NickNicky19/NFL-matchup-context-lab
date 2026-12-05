"""Independent SQL reconciliation of the two licensed MLB shards and public inventory."""

import argparse
import csv
import gzip
import json
from pathlib import Path
import sqlite3


def verify(folder, inventory):
    published = json.loads(inventory.read_text())
    records = published["mlb"]
    raw = 0
    raw_pp = 0
    sql = sqlite3.connect(":memory:")
    sql.execute("""CREATE TABLE offers
        (event, athlete, market, tier, side, start, opoint, odate, cpoint, cdate, home, away)""")
    for path in sorted(folder.glob("mlb_graded_props_14d_part*.csv.gz")):
        batch = []
        with gzip.open(path, "rt", newline="") as handle:
            for row in csv.DictReader(handle):
                raw += 1
                if row["bookmaker"] != "prizepicks":
                    continue
                raw_pp += 1
                fields = ("event_id", "player_id", "market", "dfs_odds_type", "outcome_name",
                          "commence_time", "opening_point", "opening_at", "closing_point",
                          "closing_at", "home_team", "away_team")
                batch.append(tuple(row[k] for k in fields))
        sql.executemany("INSERT INTO offers VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", batch)
    # UTC stamps in this actual provider edition have fixed day/time prefixes. Comparing the
    # first 19 characters plus microseconds via ISO text gives the open/close ordering. Replace
    # the optional fractional part with six digits for exact within-second ordering.
    def as_utc(s):
        if not s:
            return None
        assert s.endswith("+00:00")
        unzoned = s[:-6]
        second, _, fraction = unzoned.partition(".")
        return second + "." + fraction.ljust(6, "0")
    sql.create_function("as_utc", 1, as_utc)
    sql.execute("""CREATE TEMP VIEW pregame AS
        SELECT DISTINCT event, athlete, market, tier, side, CAST(point AS NUMERIC) AS point, as_utc(stamp) AS seen
        FROM (
          SELECT *, opoint AS point, odate AS stamp FROM offers
          UNION ALL
          SELECT *, cpoint AS point, cdate AS stamp FROM offers
        )
        WHERE event <> '' AND athlete <> '' AND market <> '' AND home <> '' AND away <> ''
          AND side IN ('Over','Under') AND point <> '' AND as_utc(stamp) < as_utc(start)
    """)
    observations, players, games = sql.execute(
        "SELECT COUNT(*), COUNT(DISTINCT athlete), COUNT(DISTINCT event) FROM pregame"
    ).fetchone()
    pairs = sql.execute("""SELECT COUNT(*) FROM (
        SELECT event, athlete, market, point, seen FROM pregame WHERE tier='standard'
        GROUP BY event, athlete, market, point, seen HAVING COUNT(DISTINCT side)=2
    )""").fetchone()[0]
    actual = (raw, raw_pp, observations, players, games, pairs)
    expected = (records["raw_side_version_rows"], records["raw_by_book"]["prizepicks"],
                records["prizepicks_distinct_pregame_side_observations"],
                records["prizepicks_pregame_native_athletes"], records["prizepicks_pregame_distinct_events"],
                records["prizepicks_exact_clock_standard_pairs"])
    if actual != expected:
        raise ValueError(f"Licensed archive and aggregate differ: {actual} != {expected}")
    scopes = {(r["sport"], r["period"]) for r in published["sport_periods"]}
    if len(scopes) != 19 or not all((league, period) in scopes for league in ("NFL", "NBA")
                                    for period in ("Q1", "H1", "full game")):
        raise ValueError("Missing sport/period identity")
    if len({r[0] for r in scopes}) != 15:
        raise ValueError("Missing sport")
    return dict(raw=raw, raw_prizepicks=raw_pp, pregame_pp_observations=observations,
                pp_players=players, pp_games=games, same_instant_standard_pairs=pairs,
                sport_periods=len(scopes), sports=len({s[0] for s in scopes}))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("evidence", type=Path)
    cli.add_argument("inventory", type=Path)
    args = cli.parse_args()
    print(json.dumps(verify(args.evidence, args.inventory), sort_keys=True))
