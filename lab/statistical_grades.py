"""Grade the precommitted statistical controls using independent final-event and nflverse revisions."""
import argparse
from collections import Counter, defaultdict
import json
from math import log
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from . import environment_db, outcome_feed, sources
from .environment_io import REGISTRY, get, sha, timestamp
from .environment_refresh import view
from .evaluate import instant
from .pages import API, REPO
from .release import ROOT, encoded, put, validate_pack
from .selection_git import verified_history
from .statistical_shadow import FREEZE, MODELS, REG_COMMIT, SOURCE, check_registration, make_cases, require
from .workload_study import grade_label

FILE = 'stats_player_week_2026.csv.gz'
TAG = 'https://api.github.com/repos/nflverse/nflverse-data/releases/tags/stats_player'
FOLDER = ROOT/FREEZE.parent
PACK = ROOT/'site/data/statistical_results'


def witnessed_origin(root, *, authority=None):
    freeze = root/FREEZE
    anchor = freeze.with_name('first_git.json')
    require(verified_history(root,anchor.relative_to(root)), 'Missing immutable external witness')
    proof = json.loads(anchor.read_bytes())
    original = json.loads(freeze.read_bytes())
    first = verified_history(root,FREEZE)
    run = proof['run']
    require(first and (first['blob'],first['commit'],sha(freeze.read_bytes()),original['exact_private_case_sha256'],REG_COMMIT)
            ==(proof['freeze_git_blob'],proof['freeze_commit'],proof['freeze_sha256'],proof['case_sha256'],proof['registration']),
            'Statistical origin disagrees with Git')
    require(run['event']=='push' and run['head_branch']=='main' and run['head_sha']==first['commit']
            and instant(original['issued_at'])<=instant(run['created_at'])<=instant(proof['verified_reachable_at'])<instant(original['first_kickoff'])
            and proof['first_kickoff']==original['first_kickoff'],'Ineligible statistical forecast witness')
    if authority:
        live = authority(f"{API}/actions/runs/{run['id']}")
        require(live['repository']['full_name']==REPO and all(live[k]==v for k,v in run.items()),'Server-generated push witness differs')
    return original


def asset():
    metadata=json.loads(get(TAG))
    require(metadata['id']==236670328 and metadata['tag_name']=='stats_player','Unexpected nflverse release')
    row,=[r for r in metadata['assets'] if r['name']==FILE]
    base=json.loads(REGISTRY.read_bytes())['releases'][FILE]
    url=row['browser_download_url']
    require(row['state']=='uploaded' and url==base['url'] and isinstance(row['digest'],str)
            and row['digest'].startswith('sha256:') and 0<row['size']<=32*1024*1024,'Invalid annual player-stat metadata')
    return dict(url=url,tag='stats_player',asset_id=row['id'],bytes=row['size'],sha256=row['digest'][7:],updated_at=row['updated_at'])


def season_slice(cache,stat,fetch,*,private_cases=None):
    """The last-known aggregate is retained if a later vintage cannot reproduce the committed pregame cases."""
    lock=json.loads(REGISTRY.read_bytes())
    subset={'schedule_blobs':lock['schedule_blobs'],'releases':{FILE:stat},
            'website':{'output/data/week.json':lock['website']['output/data/week.json']}}
    with sqlite3.connect(':memory:') as db:
        db.row_factory=sqlite3.Row
        environment_db.build(db,cache,cache,subset,fetch)
        if private_cases is None:
            cases,_=make_cases(db)
        else:
            cases=json.loads(private_cases.read_bytes())
        actuals={}
        for r in db.execute('SELECT p.* FROM player_game p JOIN games g USING(game_id) WHERE g.season=2026 AND g.week=13'):
            key=(r['game_id'],r['gsis_id'],r['team'])
            require(key not in actuals,'Conflicting player-game rows')
            actuals[key]=dict(r)
    return cases,actuals


def event_status(case,batches,stat_at,*,season=2026,week=13):
    """Require both an independent final and a version of the player statistics available after it."""
    observed_final=None
    disposition='Awaiting final'
    for batch in batches:
        game=batch.games.get(case['espn'])
        if not game:
            continue
        game_season, game_week, away, home = case['game'].split('_')
        expected_venue = environment_db.franchise(home), environment_db.franchise(away)
        actual_venue = environment_db.franchise(game['home']), environment_db.franchise(game['away'])
        teams = {environment_db.franchise(t) for t in (case['team'],case['opponent'])}
        if (game_season!=str(season) or game_week!=f'{week:02}' or
                batch.receipt.get('season',season)!=season or batch.receipt.get('week',week)!=week or
                actual_venue!=expected_venue or set(actual_venue)!=teams
                or instant(game['kickoff'])!=instant(case['kickoff'])):
            observed_final=None;disposition='Event or kickoff changed'
        elif game.get('state')!='post' or game.get('completed') is not True or str(game.get('detail','')).lower().strip() in {
                'cancelled','canceled','suspended','postponed'}:
            observed_final=None;disposition='Awaiting confirmed final'
        else:
            if observed_final is None:
                observed_final=instant(batch.receipt['source_committed_at'])
            disposition='Qualified final' if instant(stat_at)>=observed_final else 'Awaiting post-final statistical revision'
    return disposition


def score(cases,actuals,batches,stat_at,*,expected_hash):
    require(sha(encoded(cases))==expected_hash,'Case values or pregame support differ from the committed origin')
    groups=defaultdict(list)
    known_keys=set()
    states=Counter()
    for c in cases:
        final=event_status(c,batches,stat_at)
        y=None
        if final=='Qualified final':
            y,status=grade_label({'event':c['game'],'player':c['player'],'team':c['team'],'role':c['position'],'category':c['category']},actuals)
        else:
            status=final
        states[status]+=1
        if y is not None:
            require(y==int(y),'Fractional football statistic is outside the fixed contract')
            key=sha(encoded([c['game'],c['player'],c['team'],c['category']]))
            require(key not in known_keys,'Duplicate statistical grading identity')
            known_keys.add(key)
        groups[c['position'],c['category'],c['threshold']].append((c,y))
    result=[]
    for (role,cat,threshold),group in sorted(groups.items()):
        eligible=[(c,y) for c,y in group if c['over']]
        matched=[(c,int(y>threshold)) for c,y in eligible if y is not None]
        row=dict(season=2026,week=13,position=role,category=cat,statistical_threshold=threshold,attempted=len(group),
                 issued=len(eligible),support_abstentions=len(group)-len(eligible),known_outcomes=sum(y is not None for _,y in group),
                 graded=len(matched),issued_unknown=len(eligible)-len(matched),verified_zeros=sum(y==0 for _,y in eligible),
                 graded_games=len({c['game'] for c,y in matched}),statistical_dnp=None,venue_settlement=None)
        game_error=defaultdict(list)
        for name,model in zip(('role','player','neutral'),MODELS,strict=True):
            probs=[(c['over'][model],y) for c,y in matched]
            require(all(0<p<1 for p,y in probs),'Invalid smoothed empirical probability')
            row[name+'_brier']=sum((p-y)**2 for p,y in probs)/len(probs) if probs else None
            row[name+'_log_loss']=-sum(log(p if y else 1-p) for p,y in probs)/len(probs) if probs else None
            row[name+'_bias']=sum(p-y for p,y in probs)/len(probs) if probs else None
        for c,y in matched:
            preds=c['over']
            game_error[c['game']].append((preds[MODELS[1]]-y)**2-(preds[MODELS[0]]-y)**2)
        loo=[]
        if len(game_error)>1:
            total=sum(sum(g) for g in game_error.values())
            loo=[(total-sum(g))/(len(matched)-len(g)) for g in game_error.values()]
        row.update(player_minus_role_brier=row['player_brier']-row['role_brier'] if matched else None,
                   leave_one_game_out_min=min(loo,default=None),leave_one_game_out_max=max(loo,default=None))
        result.append(row)
    return result,sorted(known_keys),dict(states)


def show(pack,seal,rows,state,observed_at,revision):
    display=[dict(r,status=state) for r in rows]
    meta,body=view('prospective_threshold_grades','Prospective threshold grading',
                   'Statistical Brier, natural-log loss and bias on identical known outcomes. The player-minus-position difference is calculated within each role and threshold. Current coverage and harvest status accompany every comparison.',
                   SOURCE,list(display[0]),display,'grades.json',2026,13)
    meta['status']=state
    pack.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=pack.parent,prefix='.statistical-grade-') as temp:
        stage=Path(temp)/'next'
        stage.mkdir()
        (stage/'grades.json').write_bytes(body)
        put(stage/'index.json',dict(schema_version=1,as_of=observed_at,revision=revision,datasets=[meta]))
        validate_pack(stage/'index.json')
        backup=Path(temp)/'prior'
        if pack.exists():
            pack.rename(backup)
        try:
            stage.rename(pack)
        except OSError:
            if backup.exists():
                backup.rename(pack)
            raise


def initial(seal):
    return [dict(season=2026,week=13,position=r['position'],category=r['category'],statistical_threshold=r['statistical_threshold'],
                 attempted=r['attempted'],issued=r['issued'],support_abstentions=r['support_abstentions'],known_outcomes=0,graded=0,
                 issued_unknown=r['issued'],graded_games=0,player_brier=None,role_brier=None,neutral_brier=None)
            for r in seal['summaries']]


def retain(seal,reason):
    current=PACK/'index.json'
    if current.is_file():
        m=validate_pack(current); rows=json.loads((PACK/'grades.json').read_bytes())
        show(PACK,seal,rows,reason,m['as_of'],m['revision'])
    else:
        show(PACK,seal,initial(seal),reason,seal['issued_at'],seal['exact_private_case_sha256'])


def run(cache,private_cases=None):
    check_registration()
    seal=witnessed_origin(ROOT)
    now=timestamp()
    if instant(now)<instant(seal['first_kickoff']):
        show(PACK,seal,initial(seal),'Pregame · awaiting finals',seal['issued_at'],seal['exact_private_case_sha256'])
        return 'Pregame'
    history=outcome_feed.history(ROOT/'releases/outcomes/2026/w13')
    batches=[outcome_feed.materialize(r,cache,sources.read_url) for r in history]
    if not any(g.get('state')=='post' and g.get('completed') is True for b in batches for g in b.games.values()):
        retain(seal,'Awaiting authenticated final events')
        return 'Awaiting final'
    # The hosted push record must still bind the issued cohort when grades can first be admitted.
    witnessed_origin(ROOT,authority=lambda u:json.loads(get(u)))
    stat=asset()
    require(instant(stat['updated_at'])<=instant(timestamp()),'Future statistical source update clock')
    cache_stat=cache/'statistical-thresholds'/stat['sha256']
    cases,actuals=season_slice(cache_stat,stat,True,private_cases=private_cases)
    rows,known,masks=score(cases,actuals,batches,stat['updated_at'],expected_hash=seal['exact_private_case_sha256'])
    inputs=dict(freeze_sha256=sha((ROOT/FREEZE).read_bytes()),stats=stat,
                final_event_revisions=[outcome_feed.digest(outcome_feed.encode(r)) for r in history])
    revision=sha(encoded(inputs))
    directory=FOLDER/'grades'
    record=directory/(revision+'.json')
    if record.exists():
        previous=json.loads(record.read_bytes())
        require(previous['inputs']==inputs and previous['rows']==rows and previous['known_case_hashes']==known
                and previous['masks']==masks,'Reopened statistical grade differs')
        observation=previous['first_checked_at']
    else:
        observation=now
    # A source regression keeps the earlier grade for inspection with a visible qualified status.
    earlier=set()
    for p in directory.glob('*.json'):
        item=json.loads(p.read_bytes())
        require(p.stem==sha(encoded(item['inputs'])),'Inconsistent statistical revision identity')
        if item['accepted']:
            earlier.update(item['known_case_hashes'])
    accepted=set(earlier)<=set(known)
    if not record.exists():
        sources.immutable_write(record,encoded(dict(inputs=inputs,first_checked_at=observation,rows=rows,
                                masks=masks,known_case_hashes=known,accepted=accepted)))
    if not accepted:
        retain(seal,'Degraded · partial source regression, earlier grade retained')
        return 'Degraded'
    show(PACK,seal,rows,'Prospective statistical grades',observation,revision)
    return 'Graded'


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cache',type=Path,required=True)
    p.add_argument('--private-cases',type=Path,help='Owner-retained original cases for a corrected earlier historical vintage.')
    a=p.parse_args()
    try:
        result=run(a.cache,a.private_cases)
    except (OSError,ValueError,KeyError,sqlite3.Error) as error:
        # A failed intake cannot remove a previous successful measurement.
        seal=json.loads((ROOT/FREEZE).read_bytes())
        retain(seal,'Degraded · source or origin verification failed, earlier release retained')
        print(type(error).__name__, str(error))
        raise SystemExit(2) from error
    print(result)
    raise SystemExit(2 if result=='Degraded' else 0)
