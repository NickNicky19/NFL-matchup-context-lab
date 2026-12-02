"""Read-only SQL across the private Website ledger, workbook migration and multiseason NFL records."""
import argparse
import json
from pathlib import Path
import sqlite3


def connect(website, workbooks, nflverse):
    db = sqlite3.connect(':memory:',uri=True)
    for name, path in [('website',website),('workbooks',workbooks),('nflverse',nflverse)]:
        db.execute(f'ATTACH DATABASE ? AS {name}', (Path(path).resolve(strict=True).as_uri()+'?mode=ro',))
    db.executescript("""
        CREATE TEMP VIEW event_crosswalk AS
            SELECT e.event_id, w.espn, w.season, w.week, w.kickoff_utc, w.game_id AS nflverse_game,
                   w.identity, w.source_hash
            FROM website.event e JOIN nflverse.website_event w ON e.provider='espn' AND e.provider_event_id=w.espn;
        CREATE TEMP VIEW issued_matchups AS
            SELECT s.season,s.week,m.event_id,c.nflverse_game,m.player_id,m.display_name,m.position,m.team,m.opponent,
                   f.category_id,f.model_id,f.base_type,f.base,f.source_factor,f.point,f.origin,v.issued_at,v.cutoff,
                   v.persisted_at, sf.revision,sf.sha256
            FROM website.forecast f JOIN website.membership m ON m.evidence_id=f.subject
            JOIN website.evidence_clock v ON v.id=m.evidence_id JOIN website.source_file sf ON sf.id=v.source_id
            JOIN website.schedule s ON s.event_id=m.event_id JOIN website.evidence_clock sc ON sc.id=s.evidence_id
            LEFT JOIN event_crosswalk c ON c.event_id=m.event_id AND c.season=s.season AND c.week=s.week
            WHERE sc.source_id=v.source_id;
        PRAGMA query_only=ON;
    """)
    return db


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('website','workbooks','nflverse'):
        p.add_argument('--'+arg,type=Path,required=True)
    p.add_argument('--sql',help='Optional single read-only SQL query. Output can contain private source records.')
    a=p.parse_args()
    db=connect(a.website,a.workbooks,a.nflverse)
    try:
        if a.sql:
            # Expose only SELECTs, joins and CTEs over the three read-only databases.
            db.set_authorizer(lambda op,*args: sqlite3.SQLITE_OK if op in
                {sqlite3.SQLITE_SELECT,sqlite3.SQLITE_READ,sqlite3.SQLITE_FUNCTION,sqlite3.SQLITE_RECURSIVE} else sqlite3.SQLITE_DENY)
            cur=db.execute(a.sql)
            cols=[k[0] for k in cur.description]
            for row in cur: print(json.dumps(dict(zip(cols,row))))
        else:
            tables=('event_crosswalk','issued_matchups','workbooks.sheet','nflverse.games','nflverse.player_game','nflverse.injury_report')
            print(json.dumps({t:db.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in tables},indent=2))
    finally:
        db.close()


if __name__=='__main__':
    main()
