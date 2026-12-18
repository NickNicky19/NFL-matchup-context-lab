"""Section 88. Build matched pools before credit. Restricted inputs stay off Git."""
from decimal import Decimal
from collections import Counter
from email.utils import parsedate_to_datetime
import gzip
import hashlib
import json
from pathlib import Path

from . import s87_selection as old
from .evaluate import instant
from .peer_identity import team
from .selection_policy import digest, encoded, number
from .sources import immutable_write

REPORT = old.ROOT/'reports/section88'
REG = 'c1212ad925d5bfc972f24727df4ff9eb9d7885283b092ea110946bd18fe4f7b9'
SIDES = ('over','under')
read = lambda path: json.loads(path.read_bytes())
sha = lambda b: hashlib.sha256(b).hexdigest()
D = lambda value: Decimal(str(value))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def features(player, week):
    proj = player.get('proj') or {}
    target = proj.get('rec_tgt')
    if not number(target) or target < 0:
        return None, None
    meta = proj.get('_presence')
    if not meta:
        return target, None
    require('rec_tgt' in meta['present_fields'] and 'rec_tgt' not in meta['invalid_fields']
            and meta['original_components']['rec_tgt']==target, 'Unbound provider targets')
    hist = sorted(player.get('log', []), key=lambda r:r['w'])
    require(all(0<r['w']<week for r in hist) and len({r['w'] for r in hist})==len(hist),
            'Duplicate, same-week or future log')
    if len(hist)<3:
        return target, None
    total = 0
    for row in hist[-3:]:
        st = row['st']
        evidence = st.get('_presence',{})
        ctx = evidence.get('source_context') or {}
        orig = evidence.get('original_row') or {}
        stats = orig.get('stats') or {}
        if not (ctx.get('season')==2026 and ctx.get('week')==row['w']
                and str(orig.get('player_id'))==str(player['id']) and orig.get('team')
                and team(orig['team'])==team(player['team']) and orig.get('opponent')
                and team(orig['opponent'])==team(row['opp'])
                and all(number(stats.get(k)) for k in ('rec_tgt','off_snp','tm_off_snp'))
                and stats['rec_tgt']==st.get('rec_tgt') and stats['rec_tgt']>=0
                and stats['off_snp']==row.get('snp') and stats['tm_off_snp']==row.get('tsnp')
                and 0<stats['off_snp']<=stats['tm_off_snp']):
            return target, None
        total += stats['rec_tgt']
    return target, total


def enrich(board, rows, selected):
    week = board['week']
    games = {str(g['id']):g for g in board['games']}
    keys = {(r['event'],r['athlete']):r for r in rows}
    require(len(keys)==len(rows)==len({r['athlete'] for r in rows}) and
            len({r['id'] for r in rows})==len(rows), 'Repeated offer or athlete')
    panel = []
    for p in board['players']:
        key = str(p['game_id']),str(p['id'])
        if key not in keys:
            continue
        r = keys.pop(key)
        g = games[key[0]]
        t, = [x for x in p['props'] if x['key']=='rec']
        require((t['line_from'],t['line'],t['adj'])==(r['book'],r['line'],r['full'])
                and r['week']==week and r['category']=='rec' and board['season']==2026
                and (team(p['team']),team(p['opp']))==(team(r['team']),team(r['opponent']))
                and {team(p['team']),team(p['opp'])}=={team(g['home']),team(g['away'])}
                and instant(board['generated_at'])<instant(g['kickoff']), 'Term mismatch')
        tgt,total = features(p,week)
        side,rank = selected.get(r['id'],(None,None))
        item = {k:r[k] for k in ('id','athlete','event','week','line','raw','full','book')}
        item.update(side=side,rank=rank,position=p['pos'],targets=tgt,prior_sum=total)
        require(not side or direction(item,'full')==side, 'Original direction changed')
        panel.append(item)
    require(not keys and set(selected)<={x['id'] for x in panel}, 'Missing primary terms')
    return panel


def margin(r,model,side):
    return (D(r[model])-D(r['line']))*(1 if side=='over' else -1)


def direction(r,model):
    if not number(r[model]):
        return None
    delta = margin(r,model,'over')
    return 'over' if delta>0 else 'under' if delta<0 else None


def keep(r):
    if r['targets'] is None or r['prior_sum'] is None:
        return False
    diff = 3*D(r['targets'])-D(r['prior_sum'])
    return diff>0 if r['side']=='over' else diff<0


def design(panel):
    require(len({r['week'] for r in panel})==1, 'One week per comparison')
    output = {}
    for side in SIDES:
        originals = sorted((r for r in panel if r['side']==side),key=lambda r:r['rank'])
        peers = {}
        for r in originals:
            pool = [p for p in panel if not p['side'] and p['event']!=r['event']
                    and r['book']==p['book'] and direction(p,'full')==side]
            exact = [p for p in pool if D(p['line'])==D(r['line'])]
            peers[r['id']] = dict(broad=[p['id'] for p in pool],exact=[p['id'] for p in exact],
                position=[p['id'] for p in exact if p['position']==r['position']])
        eligible = [p for p in panel if number(p['full']) and number(p['raw'])]
        pools = {}
        for source,model in [('full','full'),('full','raw'),('raw','raw')]:
            pool = [r for r in eligible if direction(r,source)==side]
            pools[source+'_'+model] = [r['id'] for r in sorted(pool,key=lambda r:-margin(r,model,side))]
        output[side]=dict(peers=peers,pools=pools,originals=[r['id'] for r in originals],
                          retained=[r['id'] if keep(r) else None for r in originals])
    return output


def verify_readback(file,proof,start,end):
    rev = proof['commit']
    path = file.relative_to(old.ROOT).as_posix()
    repo = 'NickNicky19/NFL-matchup-context-lab'
    urls = dict(raw=f'https://raw.githubusercontent.com/{repo}/{rev}/{path}',
                contents=f'https://api.github.com/repos/{repo}/contents/{path}?ref={rev}')
    require(proof['path']==path and sha(file.read_bytes())==proof['sha256']
            ==proof['contents']['document_sha256']==proof['raw']['response_sha256']
            and len(rev)==40 and all(c in 'abcdef0123456789' for c in rev), 'Wrong public bytes')
    for k,url in urls.items():
        r=proof[k]
        require(r['http_status']==200 and r['url']==url
                and start<=instant(r['read_started'])<=instant(r['read_completed'])<end
                and start<=parsedate_to_datetime(r['http_date'])<end, 'Late or invalid readback')


def freeze(owner,board_file,week):
    require(15<=week<=18 and not owner.resolve().is_relative_to(old.ROOT),'Restricted weekly scope')
    dest=owner/'section88'/f'w{week}.json.gz'
    path=REPORT/f'w{week}-issue.json'
    doc=read(old.ROOT87/f'2026-w{week}-issue.json')
    witness=read(old.ROOT87/f'2026-w{week}-witness.json')
    old.validate_witness(doc,witness)
    parent=json.loads(gzip.open(owner/f'section87/website/2026/w{week}/issued.json.gz').read())
    require(old.commit(parent)==doc and parent['week']==week,'Changed parent')
    board_bytes=gzip.open(board_file).read()
    b=json.loads(board_bytes)
    orig,rows,pointer=old.bind(b,doc['source_revision'])
    require((orig,rows,pointer)==(parent['ranked'],parent['receptions'],doc['original_packet_sha256'])
            and b['week']==week and min(instant(g['kickoff']) for g in b['games'])==instant(doc['first_kickoff']),
            'Different origin')
    packet=enrich(b,rows,{r['id']:(r['side'],r['rank']) for r in orig if r['category']=='rec'})
    groups=design(packet)
    issued=old.now() if not dest.exists() else json.loads(gzip.open(dest).read())['issued']
    reg=read(REPORT/'registration-readback.json')
    verify_readback(REPORT/'registration.json',reg,instant('2026-12-01T00:00Z'),instant(issued))
    require(reg['sha256']==REG and instant(witness['raw']['read_completed'])<instant(issued)
            <instant(doc['first_kickoff']) and instant(old.now())<instant(doc['first_kickoff']), 'Invalid clocks')
    meta=dict(week=week,season=2026,issued=issued,first_kickoff=doc['first_kickoff'],
              registration=REG,board=sha(board_bytes),source_revision=doc['source_revision'],
              parent=digest(doc),witness=digest(witness))
    body=dict(meta,panel=packet,groups=groups)
    immutable_write(dest,gzip.compress(encoded(body),mtime=0))
    require(gzip.open(dest).read()==encoded(body) and instant(old.now())<instant(doc['first_kickoff']),
            'Late persistence or altered packet')
    counts={s:dict(original=len(v['originals']),exact_controls_available=sum(bool(p['exact'])for p in v['peers'].values()),
                   retained=sum(x is not None for x in v['retained']))for s,v in groups.items()}
    public=dict(meta,counts=counts,terms=len(packet),qualified_history=sum(p['prior_sum'] is not None for p in packet),
                packet=digest(body),order=digest(groups),scope='Statistical follow-up to the same Week 15–18 Website panels. No new independent games.')
    immutable_write(path,encoded(public))
    return public
