"""Append-only intake of weekly actuals, independent of the numerical board revision."""
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from urllib.parse import urlencode

from . import sources
from .evaluate import instant
from .export_history import identify, normalized, observed_stats, participation
from .store import native_actual
from .origin_audit import tree_object


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode()


def digest(value):
    return hashlib.sha256(value).hexdigest()


def weekly_path(season, week):
    if type(season) is not int or type(week) is not int or season < 2000 or not 1 <= week <= 22:
        raise ValueError('Invalid weekly outcome identity')
    return f'output/data/weeks/{season}_w{week:02}.json'


def receipt_path(record):
    return Path('outcomes')/str(record['season'])/f"w{record['week']:02}"/(digest(encode(record))+'.json')


@dataclass
class Week:
    receipt: dict
    games: dict
    players: dict


def parse_week(record, raw):
    if not raw and record['state']=='FILE_ABSENT':
        return Week(record, {}, {})
    if (sources.git_blob(raw), digest(raw), len(raw)) != (record['git_blob'],record['sha256'],record['bytes']):
        raise ValueError('Outcome bytes disagree with the recorded upstream file')
    batch = json.loads(raw)
    season, week = record['season'], record['week']
    if (batch['season'],batch['week']) != (season,week):
        raise ValueError('Outcome file season/week mismatch')
    games, players = {}, {}
    for game in batch['games']:
        event = str(game['id'])
        if not event.isdecimal() or event in games:
            raise ValueError('Invalid or duplicated outcome event')
        kickoff = instant(game['kickoff'])
        if game['state']=='post' and kickoff >= instant(record['source_committed_at']):
            raise ValueError('Outcome source claims final before kickoff')
        games[event] = game
    for row in batch['players']:
        bound = identify(row,games,season,week)
        key = bound['event'],bound['player_id']
        if key in players:
            raise ValueError('Duplicate outcome player/event')
        # A native evidence wrapper can carry its own identity and source week.
        wrapper = (row.get('st') or {}).get('_presence') or {}
        original = wrapper.get('original_row') or {}
        context = wrapper.get('source_context') or {}
        conflicts = (original.get('player_id') is not None and str(original['player_id']) != key[1]
                     or any(original.get(field) and normalized(original[field]) != bound[label]
                            for field, label in [('team','team'),('opponent','opponent')])
                     or context.get('season',season) != season or context.get('week',week) != week)
        players[key] = None if conflicts else observed_stats(row)
    return Week(record,games,players)


class OutcomeBook:
    def __init__(self, weeks):
        self.weeks = weeks  # Oldest to newest, per season and week.

    def receipts(self, season, week):
        return [batch.receipt for batch in self.weeks.get((season,week),[])]

    def lookup(self, season, week, event, player, category, kickoff):
        last_seen = None
        played = False
        batches = self.weeks.get((season,week),[])
        for index,batch in enumerate(reversed(batches)):
            game = batch.games.get(str(event))
            if not game:
                continue
            rec = batch.receipt
            final = game['state']=='post' and game.get('completed') is True
            answer = dict(state='UNRESOLVED', actual=None, final=final, kickoff=game['kickoff'],
                          appearance='UNKNOWN',source_revision=rec['file_revision'],source_sha256=rec['sha256'],
                          retained=index>0)
            if str(game.get('detail','')).strip().casefold() in ('canceled','cancelled','postponed','suspended') or game['state'] in ('canceled','cancelled','postponed','suspended'):
                return dict(answer,state='GAME_CANCELLED' if 'cancel' in (game['state']+' '+str(game.get('detail'))).casefold() else 'GAME_INTERRUPTED',final=False)
            if instant(game['kickoff'])!=instant(kickoff):
                return dict(answer,state='KICKOFF_CONFLICT',final=False)
            if not final:
                return dict(answer,state='NOT_FINAL')
            key = str(event),str(player)
            if key in batch.players and batch.players[key] is None:
                return dict(answer,state='SOURCE_IDENTITY_CONFLICT')
            stats = batch.players.get(key) or {}
            positive = participation(stats)=='Positive appearance evidence'
            played |= positive
            if played:
                answer['appearance'] = 'PLAYED'
            if last_seen is None:
                last_seen = answer
            value, _ = native_actual(stats,category,positive)
            if value is not None:
                return dict(answer,state='KNOWN',actual=value)
        if last_seen:
            return dict(last_seen,appearance='PLAYED' if played else 'UNKNOWN')
        return dict(state='UNRESOLVED',actual=None,appearance='UNKNOWN',final=False,kickoff=kickoff,
                    source_revision=None,source_sha256=None,retained=False)


def history(directory):
    """Check content addresses and the single predecessor chain. Reject forks or lost history."""
    records = {}
    for f in directory.glob('*.json'):
        raw = f.read_bytes()
        row = json.loads(raw)
        if f.stem!=digest(raw) or raw!=encode(row) or receipt_path(row).parts[-3:]!=f.parts[-3:]:
            raise ValueError('Invalid outcome receipt address')
        records[f.stem] = row
    tails = set(records) - {r['previous'] for r in records.values()}
    if not records:
        return []
    if len(tails)!=1:
        raise ValueError('Ambiguous outcome history')
    key = tails.pop()
    chain = []
    while key is not None:
        if key not in records:
            raise ValueError('Missing outcome predecessor')
        row = records.pop(key)
        chain.append(row)
        key = row['previous']
    if records:
        raise ValueError('Unlinked outcome evidence')
    chain.reverse()
    for i,row in enumerate(chain):
        if row['source_repository']!=sources.REPO or row['path']!=weekly_path(row['season'],row['week']):
            raise ValueError('Unexpected outcome source')
        if i and instant(row['first_observed_at'])<instant(chain[i-1]['first_observed_at']):
            raise ValueError('Outcome observation chronology regressed')
    return chain


def pinned_week_index(head, cache, get):
    """A complete nonrecursive directory tree distinguishes file absence from request failure."""
    prefix = sources.API_ROOT
    def load(rel, url):
        path = cache/'outcome-git'/rel
        if not path.exists():
            sources.immutable_write(path,encode(get(url)))
        return json.loads(path.read_bytes())
    commit = load(head+'.json',prefix+'/git/commits/'+head)
    if commit['sha']!=head:
        raise ValueError('Unbound outcome head')
    tree = sources.immutable_revision(commit['tree']['sha'])
    root_tree = tree
    for part in ['output','data','weeks',None]:
        data = load('trees/'+tree+'.json',prefix+'/git/trees/'+tree)
        if data['sha']!=tree or data.get('truncated') is not False:
            raise ValueError('Incomplete tree for independent outcomes')
        entries = {x['path']:x for x in data['tree']}
        if len(entries)!=len(data['tree']) or tree_object(entries.items())!=tree:
            raise ValueError('Invalid outcome Git tree identity')
        if part is None:
            return root_tree,entries,commit['committer']['date']
        if entries[part]['type']!='tree':
            raise ValueError('Unexpected outcome tree type')
        tree = sources.immutable_revision(entries[part]['sha'])


def materialize(record, cache, read):
    if record['state']=='FILE_ABSENT':
        return parse_week(record,None)
    revision = sources.immutable_revision(record['file_revision'])
    target = cache/'outcome-bytes'/record['git_blob']
    other = cache/revision/record['path']
    raw = target.read_bytes() if target.exists() else (other.read_bytes() if other.exists() else
          read(f"{sources.RAW_ROOT}/{revision}/{record['path']}"))
    batch = parse_week(record,raw)
    sources.immutable_write(target,raw)
    return batch


def collect(releases, cache, head, populations, *, now=None, get=None, read=sources.read_url):
    """Return an in-memory grading view and new public receipts for the atomic release stage."""
    cache = Path(cache)
    head = sources.immutable_revision(head)
    get = get or (lambda url: json.loads(read(url)))
    root_tree,entries,head_time = pinned_week_index(head,cache,get)
    checked = now or datetime.now(timezone.utc).isoformat()
    if instant(head_time)>instant(checked):
        raise ValueError('Outcome head committed after observation')
    weeks, writes = {}, {}
    for season,week in sorted(set(populations)):
        path = weekly_path(season,week)
        directory = Path(releases)/'outcomes'/str(season)/f'w{week:02}'
        chain = history(directory)
        old = chain[-1] if chain else {}
        if old and instant(old['first_observed_at'])>instant(checked):
            raise ValueError('Existing outcome evidence follows requested observation')
        item = entries.get(Path(path).name)
        blob = sources.immutable_revision(item['sha']) if item else None
        if item and item['type']!='blob':
            raise ValueError('Outcome path is not a file')
        # Reappearance after withdrawal creates a new revision link, even for identical bytes.
        if not old or old['git_blob']!=blob:
            record = dict(schema='lab-week-outcome-v1',source_repository=sources.REPO,
                          season=season,week=week,path=path,observed_head=head,root_tree=root_tree,
                          first_observed_at=checked,previous=digest(encode(old)) if old else None,
                          state='FILE_PRESENT' if item else 'FILE_ABSENT',git_blob=blob,
                          file_revision=None,source_committed_at=None,sha256=None,bytes=None)
            if item:
                changes = get(sources.API_ROOT+'/commits?'+urlencode(dict(sha=head,path=path,per_page=1)))
                change, = changes
                revision = sources.immutable_revision(change['sha'])
                committed = change['commit']['committer']['date']
                if instant(committed)>instant(checked):
                    raise ValueError('Outcome revision committed after observation')
                source = cache/revision/path
                raw = source.read_bytes() if source.exists() else read(f'{sources.RAW_ROOT}/{revision}/{path}')
                if sources.git_blob(raw)!=blob or len(raw)!=item['size']:
                    raise ValueError('Latest weekly revision differs from the observed Git tree')
                record.update(file_revision=revision,source_committed_at=committed,sha256=digest(raw),bytes=len(raw))
                parse_week(record,raw)
                sources.immutable_write(cache/'outcome-bytes'/blob,raw)
            if now is None:
                record['first_observed_at'] = datetime.now(timezone.utc).isoformat()
            chain.append(record)
            writes[receipt_path(record)] = encode(record)
        weeks[season,week] = [materialize(r,cache,read) for r in chain]
    return OutcomeBook(weeks),writes


def grade_snapshot(origin, outcome_book, rows, *, private_cache):
    chain = outcome_book.receipts(origin['season'],origin['week'])
    case_rows = []
    for event,player,cat,point,kickoff,scope in origin['points']:
        result = (outcome_book.lookup(origin['season'],origin['week'],event,player,cat,kickoff) if
                  scope=='OBSERVED_PREGAME' else None)
        case_rows.append([event,player,cat,point,kickoff,scope,result])
    case_raw = encode(dict(revision=origin['revision'],columns=['event','player','category','point','kickoff','scope','statistical_outcome'],rows=case_rows))
    case_digest = digest(case_raw)
    sources.immutable_write(Path(private_cache)/'point-grades'/(case_digest+'.json'),case_raw)
    grades = {'schema':'lab-statistical-point-grade-v2','private_cases_sha256':case_digest,'case_count':len(case_rows),'forecast_revision':origin['revision'],
              'issued_at':origin['issued_at'],'outcome_receipts':[digest(encode(r)) for r in chain],
              'rows':rows}
    rel = Path('grades')/str(origin['season'])/f"w{origin['week']:02}"/origin['revision']/(digest(encode(grades))+'.json')
    return rel,encode(grades)
