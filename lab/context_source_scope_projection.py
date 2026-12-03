"""Rebuild the owner projection from the locked full database using exact source row IDs."""

from contextlib import closing
from pathlib import Path
import os
import sqlite3
import tempfile
from .external import file_sha

FULL_HASH = "41ee738835d2fd529b48c0639ec6dfa3eaca27f945b45904e8f3414ed0342365"


def project(full, dest, games):
    if file_sha(full) != FULL_HASH:
        raise ValueError("External evidence database differs from the registered release")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        with closing(sqlite3.connect(temp.resolve().as_uri(), uri=True)) as db:
            db.execute("ATTACH DATABASE ? AS upstream", (full.resolve().as_uri() + "?mode=ro",))
            db.executescript("""
              CREATE TABLE player_native AS SELECT event,team,position,kind,revision,source_row,
                 json_object('offense_snaps',json_extract(metrics,'$.offense_snaps'),
                             'defense_snaps',json_extract(metrics,'$.defense_snaps')) AS metrics
               FROM upstream.player_native WHERE revision='snap_counts_2026.csv.gz' ORDER BY source_row;
              CREATE TABLE player_fact AS SELECT event,gsis,team,kind,revision,source_row,
                 CASE WHEN kind='ngs_passing' THEN json_object('avg_time_to_throw',json_extract(metrics,'$.avg_time_to_throw'),
                         'attempts',json_extract(metrics,'$.attempts')) ELSE NULL END AS metrics
               FROM upstream.player_fact WHERE event LIKE '2026_%' AND kind IN ('snap_counts','ngs_passing','pfr_def','pfr_rush','pfr_pass')
               ORDER BY revision,source_row;
              CREATE INDEX pfr_row ON player_fact(revision,source_row);
              CREATE TABLE roster AS SELECT DISTINCT season,week,team,gsis,position,listed_status FROM upstream.roster
               WHERE season=2026 AND week<=13 AND position IN ('C','G','T','LG','RG','LT','RT','OG','OT','OL')
               ORDER BY week,team,gsis,position,listed_status;
              CREATE TABLE depth_pick(event TEXT,team TEXT,dt TEXT,gsis TEXT,position TEXT,slot TEXT,rank TEXT);
            """)
            for event, g in sorted(games.items()):
                for team in sorted((g["home"], g["away"])):
                    cutoff = g["cutoff"].replace("+00:00", "Z")
                    # The whole team's latest source update is selected first, even if it drops an OL.
                    dt = db.execute(
                        "SELECT MAX(dt) FROM upstream.depth WHERE team=? AND dt<? AND season=2026",
                        (team, cutoff),
                    ).fetchone()[0]
                    if dt:
                        db.execute(
                            """INSERT INTO depth_pick SELECT ?,team,dt,gsis,position,slot,rank FROM upstream.depth
                           WHERE season=2026 AND team=? AND dt=? AND formation='3WR 1TE'
                           AND position IN ('C','G','T','LG','RG','LT','RT','OG','OT','OL') ORDER BY source_row""",
                            (event, team, dt),
                        )
            db.commit()
        try:
            os.link(temp, dest)
        except FileExistsError:
            if file_sha(dest) != file_sha(temp):
                raise ValueError("Immutable source projection collision")
    finally:
        temp.unlink(missing_ok=True)
