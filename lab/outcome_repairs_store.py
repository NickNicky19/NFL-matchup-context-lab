"""Immutable, private SQLite overlay. Source assertions remain independently queryable."""
from pathlib import Path
import sqlite3
from tempfile import NamedTemporaryFile

from .environment_io import sealed
from .reproduce_inputs import BOARD_REF


def store(path,ev,inputs,rows,anon,peers):
    with NamedTemporaryFile(dir=path.parent,delete=False) as f:
        tmp=Path(f.name)
    db=sqlite3.connect(tmp)
    try:
        db.executescript("""
        PRAGMA foreign_keys=ON;
        CREATE TABLE source(source_key TEXT PRIMARY KEY,digest TEXT NOT NULL,
            source_updated_at TEXT,collected_at TEXT,url TEXT NOT NULL);
        CREATE TABLE player_game(week INTEGER,event TEXT,player TEXT,gsis TEXT,
            gsis_event TEXT,team TEXT,opponent TEXT,kickoff_utc TEXT,observation_utc TEXT,
            snap_count INTEGER,identity_method TEXT,source_weekly_sha256 TEXT NOT NULL,
            newly_required_evidence_collected_by TEXT,original_cutoff_available INTEGER NOT NULL CHECK(original_cutoff_available=0),
            PRIMARY KEY(week,event,player));
        CREATE TABLE stat_assertion(week INTEGER,event TEXT,player TEXT,category TEXT,
            source_scope TEXT,stat_value REAL,qualification TEXT NOT NULL,
            PRIMARY KEY(week,event,player,category,source_scope),
            FOREIGN KEY(week,event,player) REFERENCES player_game);
        CREATE TABLE missing_id_group(season INTEGER,week INTEGER,source_game_label TEXT,
            distinct_source_games INTEGER,penalty_credit_games INTEGER,
            reconciled_penalties INTEGER,display_name_available INTEGER,short_name_available INTEGER,
            category_nonzero INTEGER,PRIMARY KEY(season,week));
        CREATE TABLE peer_revision(player_id TEXT,week INTEGER,event TEXT,category TEXT,
            original_gsis TEXT,later_gsis TEXT,method TEXT,prior_state TEXT,stat_agrees INTEGER,native_event TEXT,
            PRIMARY KEY(player_id,week,event,category));
        CREATE VIEW later_stat_revision AS SELECT a.*,g.gsis,g.gsis_event,g.team,g.opponent,
            g.kickoff_utc,g.observation_utc,g.newly_required_evidence_collected_by,
            g.source_weekly_sha256,g.identity_method,g.original_cutoff_available
            FROM stat_assertion a JOIN player_game g USING(week,event,player)
            WHERE source_scope IN ('cross_checked_components','dispute_adjudication','differing_target_count');
        """)
        all_inputs=dict(ev.specs)
        for name,spec in ev.env_lock['releases'].items():
            if 'stats_player_week' in name:
                all_inputs[name]=spec
        for name,spec in sorted(all_inputs.items()):
            db.execute('INSERT INTO source VALUES (?,?,?,?,?)',(name,spec['sha256'],spec.get('source_updated_at',spec.get('updated_at')),
                spec.get('collected_at'),spec['url']))
        kicks={}
        weekly_hashes={}
        for w in range(1,13):
            file=f'2026_w{w:02}.json';week=inputs.read(BOARD_REF,file);rec=inputs.record(BOARD_REF,file)
            weekly_hashes[w]=rec['sha256']
            for g in week['games']:
                kicks[w,str(g['id'])]=g['kickoff']
        # The analysis used the complete locked evidence ensemble. This gives an upper bound on capture.
        captured=max(spec['collected_at'] for spec in ev.specs.values() if spec.get('collected_at'))
        for r in rows:
            key=(r['week'],r['event'],r['player'])
            db.execute('INSERT INTO player_game VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (*key,r['gsis_id'],r['game_id'],r['team'],r['opponent'],kicks[key[:2]],None,
                 r['positive_offensive_snaps'],r['player_id_method'],weekly_hashes[r['week']],captured,0))
            assertions=[]
            for field,val in sorted(r['original'].items()):
                assertions.append((*key,field,'retained_native',val,'Original field or null in the retained source'))
            for field,val in sorted(r['added'].items()):
                assertions.append((*key,field,'cross_checked_components',val,'Retrospective source, ID and event gates'))
            for field,val in sorted(r['differing_source_counts'].items()):
                assertions.append((*key,field,'alternate_source_target_definition',val,'NFL credited play target and weekly box agree'))
                assertions.append((*key,field,'reopened_final_box',r['espn_for_differing'][field],'ESPN explicitly reported receiving targets'))
            for field,val in sorted(r['alternative_values'].items()):
                assertions.append((*key,field,'differing_target_count',val,'Credit and final box concordance, separate target definition'))
            for field,pair in sorted(r['disputed_source_assertions'].items()):
                assertions.append((*key,field,'primary_workbook',pair[0],'Participation-qualified or unknown'))
                assertions.append((*key,field,'secondary_workbook',pair[1],'Literal source value'))
                if field in r['independently_confirmed']:
                    assertions.append((*key,field,'dispute_adjudication',pair[1],'Final ESPN box, credited stat and positive PFR snaps'))
            db.executemany('INSERT INTO stat_assertion VALUES (?,?,?,?,?,?,?)',assertions)
        for r in anon:
            db.execute('INSERT INTO missing_id_group VALUES (?,?,?,?,?,?,?,?,?)',
              (r['season'],r['week'],r['source_game_label'],r['distinct_source_games'],r['penalty_credit_games'],
               r['penalty_count_matches'] and r['penalty_yards_match'],r['has_display_name'],
               r['has_short_name'],r['target_category_nonzero']))
        for r in peers:
            db.execute('INSERT INTO peer_revision VALUES (?,?,?,?,?,?,?,?,?,?)',(r['player'],r['week'],r['event'],
                r['category'],r['source_gsis'],r['checked_gsis'],r['method'],r['old_status'],r['exact_statistic_agrees'],r['native_event']))
        if db.execute('PRAGMA foreign_key_check').fetchone() or db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
            raise ValueError('Repair database failed integrity checks')
        db.commit()
        db.close()
        sealed(path,tmp.read_bytes())
    finally:
        db.close()
        tmp.unlink(missing_ok=True)
