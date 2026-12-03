"""Recheck explicit participation evidence and enumerate every remaining grading exclusion."""
from collections import Counter, defaultdict
from html import unescape
import json
import re
import sqlite3

from .outcome_repairs_inputs import team, unique
from .reproduce_rates import Observation


def participation(ev,dart):
    case=json.loads((ev.cache/'ADJUDICATIONS_V1.json').read_bytes())['cases']['higgins_participation']
    witness=json.loads((ev.cache/'espn-dnp.json').read_bytes())
    ident=case['identity']
    article=witness['article']
    text=' '.join(unescape(re.sub('<[^>]+>',' ',article['story'])).split())
    gid=ev.binding(ident['player_id'])[0]
    if (witness['header']['id']!=ident['game_id'] or case['event']['game_id']!=ident['game_id']
            or case['fact']['participation']!='dnp' or case['fact']['quote'] not in text
            or str(article['id'])!=str(case['fact']['article_id'])
            or unique(r['espn_id'] for r in ev.by_gsis[gid])!=ident['espn_athlete_id']):
        raise ValueError('Explicit postgame DNP witness or athlete identity changed')
    report=(ev.cache/'giants_dart_2026_week2.html').read_text().lower()
    if not all(r in report for r in ('opening drive','knee injury','ruled out at halftime')):
        raise ValueError('Recorded injury-shortened appearance is unsupported')
    pdf=ev.specs['nfl_2026_week2_nyg_lar_gamebook.pdf']
    if pdf['historical_capture_sha256']!=pdf['sha256']:
        raise ValueError('Official gamebook differs from retained source')
    return dict(
        documented_early_exit=1,early_exit_gamebook_bytes_match_original=True,
        original_actual_retained=True,recap_verified_dnp_player_games=1,
        recap_publication_utc=case['fact']['article_published'],recap_revision_utc=case['fact']['article_revised'],
        original_grading_source_observed_utc=case['source']['observed_at_utc'],
        later_recap_capture_utc=ev.specs['espn-dnp.json']['collected_at'],
        exact_venue_action_and_void_state='Unknown',authority='Grading-only final source')


def missing_grades(rows,raw,db_path,ev,credits,verified):
    direct={(w,r.event,r.player):r for w,h in raw.items() for r in h}
    meta=defaultdict(set)
    with sqlite3.connect(db_path.resolve().as_uri()+'?mode=ro',uri=True) as c:
        for w,e,p,t,o,pos in c.execute('SELECT "Week","Game ID","Player ID","Team","Opponent","Position" '
                                       'FROM wb_primary_player_week_history'):
            meta[int(w),e,p].add((t,o,pos))
    by_cause=Counter()
    for k,r in rows.items():
        if r['actual'] is not None or r['grade']=='dnp' or k in verified:
            continue
        origin=k[:3]
        obs=direct.get(origin)
        vintage='retained player game'
        if obs is None:
            vintage='archive-only target'
            if len(meta[origin])!=1:
                by_cause[vintage,'Missing unambiguous event/roster binding']+=1
                continue
            t,o,pos=next(iter(meta[origin]));obs=Observation(*origin,pos,t,o,{})
        gsis,method=ev.binding(obs.player)
        schedule=ev.event(obs)
        if not gsis or schedule is None:
            cause='Missing stable player/event map'
        else:
            gid=schedule['game_id']
            box=ev.box.get((gid,gsis,team(obs.team),team(obs.opponent)))
            snaps=ev.player_snap(gid,gsis,obs.team,obs.opponent)
            if box is None:
                cause='No exact external player-game box'
            elif snaps is None or snaps<=0:
                cause='Positive offensive participation unresolved'
            elif not credits.get((gid,gsis,team(obs.team))):
                cause='Named play-credit binding unavailable'
            else:
                cause='Statistic, role scope or denominator unresolved'
        by_cause[vintage,cause]+=1
    return [dict(source_scope=k[0],reason=k[1],unresolved=v) for k,v in sorted(by_cause.items())]


# Exact unresolved selections at the original reviewed origin. These four cases were reopened as a set.
DNP_CASES = (
    (9,'401873046','11635','LAC','HOU','chargers-week9.html','active against the texans but did not play',
     'mcconkey was active, but had back spasms before kickoff and didn\'t play','Active pregame, no appearance'),
    (10,'401873058','8151','KC','ATL','chiefs-week10.html','9 rb kenneth walker',
     'ruling out kenneth walker on saturday','Inactive'),
    (12,'401873090','9487','JAX','TEN','jaguars-week12.html','inactive sunday: wide receiver parker washington',
     'without their top two playmakers, receiver parker washington','Inactive'),
    (12,'401873091','8183','SF','SEA','49ers-week12.html','qb brock purdy (ankle) and wr jordan watkins (groin) were ruled out',
     'brock purdy out with an ankle injury','Inactive'),
)


def cleaned(text):
    return ' '.join(unescape(re.sub('<[^>]+>',' ',text)).lower().split())


def targeted_nonappearance(ev):
    """Require final game, named game-bound recap, official participation statement and stable identity."""
    cases={}
    for w,event,player,own,opp,doc,official_text,recap_text,raw_state in DNP_CASES:
        schedule=ev.event(Observation(w,event,player,'',own,opp,{}))
        gsis,method=ev.binding(player)
        game=json.loads((ev.cache/f'espn-box-{event}.json').read_bytes())
        comp=game['header']['competitions'][0]
        roster=ev.by_gsis.get(gsis,[])
        if (not schedule or not gsis or not unique(r['espn_id'] for r in roster) or
            game['header']['id']!=event or comp['status']['type']['state']!='post'
            or {team(c['team']['abbreviation']) for c in comp['competitors']}!={team(own),team(opp)}
            or official_text not in cleaned((ev.cache/doc).read_text())
            or recap_text not in cleaned(game['article']['story'])):
            raise ValueError(f'Missing game-bound nonappearance evidence for {event}')
        pfr=unique(r['pfr_id'] for r in roster)
        snaps=ev.snaps.get((schedule['game_id'],pfr,team(own),team(opp)),[])
        if any(any(int(float(r[k] or 0))>0 for k in ('offense_snaps','defense_snaps','st_snaps')) for r in snaps):
            raise ValueError('Documented DNP contradicted by recorded workload')
        official=ev.specs[doc]
        cases[w,event,player]=dict(grade='dnp',pregame_designation=raw_state,gsis=gsis,method=method,
            official_source=doc,official_revision=official['sha256'],official_source_time=official['source_article_published'],
            final_source=f'espn-box-{event}.json',final_recap_revised=game['article']['lastModified'],
            source_capture_utc=max(official['collected_at'],ev.specs[f'espn-box-{event}.json']['collected_at']),
            venue_settlement='unknown',use='Retrospective grade only')
    return cases


def alternative_appearance(rows,raw,ev,credits,verified):
    """Separate statistical outcome lane for ST/defensive-only appearances and proven offensive plays."""
    from .outcome_repairs_inputs import FIELDS,to_int
    from .outcome_repairs import espn_witness
    native={(w,r.event,r.player):r for w,h in raw.items() for r in h}
    extra={}
    for k,case in rows.items():
        if case['actual'] is not None or case['grade']=='dnp' or k in verified or k[:3] not in native:
            continue
        r=native[k[:3]];gsis,method=ev.binding(r.player);sc=ev.event(r)
        if not gsis or not sc or method=='Board ESPN to GSIS':
            continue
        gid=sc['game_id'];box=ev.box.get((gid,gsis,team(r.team),team(r.opponent)))
        cr=credits.get((gid,gsis,team(r.team)))
        if not box or cr is None:
            continue
        fields=('rush_yd','rec_yd') if k[3]=='rush_rec_yd' else (k[3],)
        if any(to_int(box[FIELDS[f]]) is None or to_int(box[FIELDS[f]])!=cr[f] for f in fields):
            continue
        pfr=unique(x['pfr_id'] for x in ev.by_gsis[gsis])
        snaps=ev.snaps.get((gid,pfr,team(r.team),team(r.opponent)),[])
        mode=None
        if len(snaps)==1 and to_int(snaps[0]['offense_snaps'])==0 and any(
            (to_int(snaps[0][f]) or 0)>0 for f in ('st_snaps','defense_snaps')):
            mode='Nonoffensive snaps only'
        elif f'espn-box-{r.event}.json' in ev.specs:
            game=json.loads((ev.cache/f'espn-box-{r.event}.json').read_bytes())
            official=espn_witness(game,r.event,gsis,r,ev)
            if any((official.get(f) or 0)>0 and cr[f]==official[f] for f in ('rush_att','rec_tgt','rec','pass_att')):
                mode='Explicit final offensive play, snap count unknown'
        if mode:
            extra[k]=dict(value=sum(to_int(box[FIELDS[f]]) for f in fields),appearance=mode,gsis=gsis,
                event=gid,action='unknown',usage='Grading only. No workload imputed.')
    return extra
