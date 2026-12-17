"""Blinded, descriptive Website follow-up. No reordering or slot replacement."""
from collections import Counter
from email.utils import parsedate_to_datetime
import gzip
import hashlib
import json
from pathlib import Path

from . import s77_forward, selection_freeze, selection_policy as policy
from .evaluate import instant
from .s77_intake import literal_projection
from .s78_forward import ROOT, private, now, schedule_view
from .peer_identity import team
from .sources import immutable_write

ROOT87 = ROOT / 'reports/section87'
REG = '0b88ecc7b5b3a8d108a8217e0bc5c4a726cfd5e29c2355e6a2c8663dfc82861e'
BOARD = '42ec4e04dc96ed9aec63ee480c4f1bb3b079c148'
CAPS = (1,2,3,4,6,12)
SIDES = ('over','under')


def check(condition, message):
    if not condition:
        raise ValueError(message)


def agree(row):
    return policy.direction(row['raw'], row['line'], 0) == row['side']


def slots(rows, side, capacity, selective):
    check(side in SIDES and capacity in CAPS, 'Unregistered list')
    ordered = [r for r in rows if r['side'] == side]
    check([r['rank'] for r in ordered] == list(range(1, len(ordered)+1))
          and len(ordered) <= 12
          and len({r['athlete'] for r in ordered}) == len(ordered), 'Repeated athlete or reordered list')
    return [r['id'] if not selective or agree(r) else None for r in ordered[:capacity]] + [
        None for _ in range(max(0, capacity-len(ordered)))]


def bind(board, revision):
    packet = policy.build_packet(board, revision, selection_freeze.registration(ROOT))
    by_id = {}
    for c in packet['cases']:
        if not c['primary'] or c['book'] not in ('dk','sleeper') or c['category'] not in policy.PICK_LIMITS:
            continue
        i, j = c['source_indexes']
        player = board['players'][i]
        prop = player['props'][j]
        raw = literal_projection(player, prop)
        if prop.get('forecast_base_source') != 'provider_projection' or prop.get('forecast_base') != raw:
            raw = None
        check(c['period']=='full_game' and policy.number(c['line']) and not player.get('late')
              and c['id'] not in by_id, 'Invalid original term')
        by_id[c['id']] = dict(id=c['id'],week=board['week'],season=board['season'],
            athlete=c['player_id'],raw=raw,full=c['point'],
            **{k:c[k] for k in ('event','category','line','period','position','book','team','opponent','kickoff')})
    ranked = []
    for side in SIDES:
        order, = [g for g in packet['lists'] if (g['arm'],g['selector'],g['side']) == ('original','top12',side)]
        for rank, member in enumerate(order['members'], 1):
            r = by_id[member['id']]
            check(policy.direction(r['full'], r['line'], 0)==side, 'Original published side changed')
            ranked.append(dict(r,side=side,rank=rank))
    return ranked, [r for r in by_id.values() if r['category']=='rec'], policy.digest(packet)


def make(board, revision, schedule, issued):
    week = board['week']
    check(board['season']==2026 and 15<=week<=18 and (week!=15 or revision==BOARD),
          'Wrong weekly board')
    if week!=15:
        seal = json.loads((ROOT / f'releases/selections/2026/w{week}/freeze.json').read_bytes())
        check(seal['source_revision']==revision,'Different first origin')
    games = schedule_view(schedule,{str(r['id']) for r in board['games']})
    check(len(games)==len(board['games'])>0,'Duplicate or empty board')
    for g in board['games']:
        r = games[str(g['id'])]
        check((r['season'],r['season_type'],r['week'],r['home'],r['away'],r['state'])
              == (2026,2,week,team(g['home']),team(g['away']),'pre') and
              g['state']=='pre' and not g.get('completed') and
              instant(board['generated_at'])<=instant(issued)<instant(g['kickoff'])==instant(r['kickoff']),
              'Elapsed or mismatched board')
    ranked, rec, original = bind(board, revision)
    for r in ranked+rec:
        g = games[r['event']]
        check({team(r['team']),team(r['opponent'])}=={g['away'],g['home']},'Offer identity mismatch')
    lists = [dict(side=s,capacity=k,selective=f,ordered=slots(ranked,s,k,f))
             for s in SIDES for k in CAPS for f in (False,True)]
    return dict(season=2026,week=week,source_revision=revision,registration_sha256=REG,
                original_packet_sha256=original,first_kickoff=min((r['kickoff'] for r in games.values()),key=instant),
                issued_at=issued,ranked=ranked,receptions=rec,lists=lists)


def commit(packet):
    ranked = packet['ranked']
    check(packet['registration_sha256']==REG and
          instant(packet['issued_at']) < instant(packet['first_kickoff']), 'Invalid registration or clock')
    check([(g['side'],g['capacity'],g['selective']) for g in packet['lists']]==
          [(s,k,f) for s in SIDES for k in CAPS for f in (False,True)], 'List panel changed')
    check(len({r['id'] for r in ranked})==len(ranked) and
          all(r['side'] in SIDES and policy.direction(r['full'],r['line'],0)==r['side']
              for r in ranked), 'Repeated or redirected selection')
    check(len({r['id'] for r in packet['receptions']})==len(packet['receptions']) and
          all(r['category']=='rec' for r in packet['receptions']), 'Invalid reception population')
    decisions=[]
    for g in packet['lists']:
        s,k,f = g['side'],g['capacity'],g['selective']
        check(g['ordered']==slots(ranked,s,k,f),'Changed order or refill')
        orig=[r for r in ranked if r['side']==s and r['rank']<=k]
        filled=[r for r in orig if r['id'] in g['ordered']]
        decisions.append(dict(side=s,requested=k,agreement_only=f,filled=len(filled),
                              unfilled_original=k-len(orig),abstained=len(orig)-len(filled),
                              receptions=sum(r['category']=='rec' for r in filled),
                              order_sha256=policy.digest(g['ordered'])))
    return dict(schema='s87-original-prefix-commitment/1',
                **{k:packet[k] for k in ('season','week','registration_sha256','source_revision',
                      'issued_at','original_packet_sha256','first_kickoff','source_lock_sha256')},
                packet_sha256=policy.digest(packet),lists=decisions,
                reception_terms=len(packet['receptions']),
                reception_order_sha256=policy.digest(packet['receptions']),
                literal_reception_points=sum(r['raw'] is not None for r in packet['receptions']),
                scope='Statistical Website thresholds only. No confirmation of venue action, prices or two selectable sides.')


def freeze(owner, capture, week):
    dest=private(owner)/f'2026/w{week}/issued.json.gz'
    out=ROOT87/f'2026-w{week}-issue.json'
    reg=json.loads((ROOT87/'registration-readback.json').read_bytes())
    check(REG==hashlib.sha256((ROOT87/'registration.json').read_bytes()).hexdigest()
          ==reg['sha256']==reg['contents']['document_sha256']==reg['raw']['response_sha256'],
          'Unverified registration')
    issued=now()
    check(max(instant(reg[k]['read_completed']) for k in ('raw','contents'))<instant(issued),'Late registration')
    lock, data=s77_forward.source_files(private(capture),issued,season=2026,week=week)
    board=data['website-board']
    check(instant(board['generated_at'])<=instant(lock['inputs']['website-board']['observed']),
          'Future producer origin')
    if dest.exists():
        issued=json.loads(gzip.decompress(dest.read_bytes()))['issued_at']
    packet=make(board,lock['revision'],data['espn-scoreboard'],issued)
    packet['source_lock_sha256']=policy.digest(lock)
    check(instant(now())<instant(packet['first_kickoff']),'Late persistence')
    immutable_write(dest,gzip.compress(policy.encoded(packet),mtime=0))
    doc=commit(json.loads(gzip.decompress(dest.read_bytes())))
    check(instant(now())<instant(doc['first_kickoff']),'Missed public cutoff')
    immutable_write(out,policy.encoded(doc))
    return doc


def validate_witness(doc, proof):
    check(doc['registration_sha256']==REG and doc['season']==2026 and 15<=doc['week']<=18,
          'Registration or cohort mismatch')
    check(proof['sha256']==proof['contents']['document_sha256']==proof['raw']['response_sha256']
          ==policy.digest(doc) and proof['path']==f"reports/section87/2026-w{doc['week']}-issue.json",
          'Different issue')
    rev, path = proof['commit'], proof['path']
    check(len(rev)==40 and all(c in '0123456789abcdef' for c in rev), 'Non-canonical commit')
    repo = 'NickNicky19/NFL-matchup-context-lab'
    urls = {'raw': f'https://raw.githubusercontent.com/{repo}/{rev}/{path}',
            'contents': f'https://api.github.com/repos/{repo}/contents/{path}?ref={rev}'}
    for kind in ('raw','contents'):
        r=proof[kind]
        check(r['http_status']==200 and r['url']==urls[kind]
              and instant(doc['issued_at'])<=instant(r['read_started'])<=instant(r['read_completed'])
              and all(instant(doc['issued_at'])<=t<instant(doc['first_kickoff'])
                      for t in (parsedate_to_datetime(r['http_date']),instant(r['read_completed']))),
              'Late or unbound witness')


def summarize(ranked, weeks):
    """Score previously joined statistical labels, retaining original requested slots."""
    check(set(weeks)=={r['week'] for r in ranked} and len(weeks)==len(set(weeks)), 'Mismatched weeks')
    check(len({r['id'] for r in ranked})==len(ranked),'Repeated selection')
    output=[]
    for side in SIDES:
        for cap in CAPS:
            for filter_on in (False,True):
                used=[]
                missed=0
                unfilled=0
                perfect=0
                rec=Counter()
                for week in weeks:
                    panel=[r for r in ranked if r['week']==week]
                    order=slots(panel,side,cap,filter_on)
                    base=slots(panel,side,cap,False)
                    missed+=order.count(None)-base.count(None)
                    unfilled+=base.count(None)
                    subset=[r for r in panel if r['id'] in order]
                    check(all(r['label'] in {'win','loss','push','dnp','unknown'} for r in subset),'Unknown grade state')
                    perfect+=sum(r['label']=='win' for r in subset)==cap
                    used.extend(subset)
                    rec.update(r['label'] for r in subset if r['category']=='rec')
                counts=Counter(r['label'] for r in used)
                decided=counts['win']+counts['loss']
                requested=cap*len(weeks)
                check(len(used)+missed+unfilled==requested, 'Slot conservation failed')
                output.append(dict(side=side, capacity=cap,agreement_only=filter_on,weeks=len(weeks),requested=requested,
                                   filled=len(used),abstained=missed,original_unfilled=unfilled,
                                   wins=counts['win'],losses=counts['loss'],push=counts['push'],dnp=counts['dnp'],
                                   unknown=counts['unknown'],all_hit=perfect,decided=decided,
                                   accuracy=counts['win']/decided if decided else None,wins_per_slot=counts['win']/requested,
                                   receptions=dict(rec)))
    return output


def label(row, value, state):
    if value is None:
        return 'dnp' if state in {'statistical DNP','did not play','dnp'} else 'unknown'
    check(policy.number(value) and state in {'known','qualified offensive appearance',
           'known statistical outcome; offensive use unconfirmed'}, 'No credit on inactive or unknown')
    side=policy.direction(value,row['line'],0)
    return 'push' if side=='abstain' else 'win' if side==row['side'] else 'loss'
