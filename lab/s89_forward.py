"""Supplement to the existing selection writer. Only hashes and aggregates leave the private store."""
from collections import Counter
from pathlib import Path

from . import selection_git
from .selection_grades import grade_packet, disposition
from .s89_panel import CATS, ARMS, SIDES, old, select, active, require, read, sha, instant, digest, encoded, immutable_write

PROTOCOL='edab6b88cf9f93384b0eb6e0813859709d9f533d0ed6c1d83eebc83f23d5c3ee'


def supported(season,week):
    # Later seasons require a new annual source check.
    return season==2026 and 16<=week<=18


def plan(board,packet,seal):
    require((board['season'],board['week'])==(seal['season'],seal['week']) and
            digest(packet)==seal['private_packet_sha256'] and seal['state']=='FROZEN_PREGAME'
            and min(instant(g['kickoff']) for g in board['games'])==instant(seal['slate_deadline']),
            'Wrong parent or slate')
    rows=[]
    for c in packet['cases']:
        if not c['primary'] or not c['book'] or c['category'] not in CATS:continue
        i,j=c['source_indexes']
        player=board['players'][i]
        prop=player['props'][j]
        require(not player.get('late') and c['book'] in ('dk','sleeper') and c['period']=='full_game'
                and (c['event'],c['player_id'],c['category'],c['book'],c['line'])==
                (str(player['game_id']),str(player['id']),prop['key'],prop['line_from'],prop['line'])
                and instant(seal['persisted_at'])<instant(c['kickoff']),'Incompatible offer')
        raw=old.literal_projection(player,prop)
        if c['base_source']!='provider_projection' or raw!=c['base']:raw=None
        rows.append(dict(id=c['id'],athlete=c['player_id'],category=c['category'],raw=raw,
                         full=c['point'],half=c['arms']['half']['point'],line=c['line']))
    orders={}
    for cat in CATS:
        group=[r for r in rows if r['category']==cat]
        for side in SIDES:
            for arm in ARMS:
                for mode in ('own','fixed'):
                    orders['/'.join([cat,side,arm,mode])]=select(group,side,arm,mode=='fixed')
    return dict(parent=digest(seal),protocol=PROTOCOL,rows=rows,orders=orders)


def receipts(body):
    return dict(protocol=PROTOCOL,parent=body['parent'],order=digest(body['orders']),
                private_packet=digest(body),terms=len(body['rows']),supported=sum(map(active,body['rows'])),
                lists={k:dict(eligible=len(v),filled=min(6,len(v)),ordered=digest(v[:6]))
                       for k,v in body['orders'].items()})


def aggregate(body,packet,derived):
    cases={c['id']:c for c in packet['cases']}
    out={}
    for k,ids in body['orders'].items():
        side=k.split('/')[1]
        picked=ids[:6]
        c=Counter(disposition(side,derived[i]['actual'],cases[i]['line'],derived[i]['state']) for i in picked)
        out[k]=dict(requested=6,filled=len(picked),unfilled=6-len(picked),**{s:c[s] for s in ('WIN','LOSS','DNP','UNKNOWN','PUSH')})
    return out


def update(root,folder,writing,private,seal,packet,gate,outcomes,clock):
    if not supported(seal['season'],seal['week']):return
    reg=root/'reports/section89/forward-protocol.json'
    require(sha(reg.read_bytes())==PROTOCOL,'Changed prospective registration')
    location=private/str(seal['season'])/folder.name/seal['source_revision']
    raw=(location/'board.json').read_bytes()
    require(sha(raw)==seal['board_sha256'],'Changed source')
    body=plan(read(location/'board.json'),packet,seal)
    archive=folder/'category-89'
    dest=writing/'category-89'
    issued=archive/'issue.json'
    if not issued.exists():
        if (folder/'freeze.json').exists():return  # never backfill
        immutable_write(location/'category-89.json',encoded(body))
        when=clock()
        if instant(when)>=instant(seal['slate_deadline']):return
        require(instant(when)>=instant(seal['persisted_at']),'Pre-parent clock')
        immutable_write(dest/'issue.json',encoded(dict(receipts(body),issued=when)))
        return
    doc=read(issued)
    require(doc==dict(receipts(body),issued=doc['issued']) and
            instant(seal['persisted_at'])<=instant(doc['issued'])<instant(seal['slate_deadline']),'Changed issue')
    if gate['state']!='VERIFIED_PRE_SLATE' or outcomes is None:return
    first=selection_git.verified_history(root,issued.relative_to(root))
    parent=selection_git.verified_history(root,(folder/'freeze.json').relative_to(root))
    require(first and parent and first['commit']==parent['commit'],'Unwitnessed supplement')
    now=clock()
    _,derived,authorities,_=grade_packet(packet,seal,outcomes,now)
    if not authorities:return
    table=aggregate(body,packet,derived)
    prior=sorted((read(p) for p in (archive/'grades').glob('*.json')),key=lambda x:instant(x['observed']))
    qualified=sorted(digest([digest(doc),key]) for key,value in derived.items() if value['state'] in ('KNOWN','DNP'))
    new=dict(issue=digest(doc),gate=gate,sources=authorities,credits=digest(derived),results=table,
             qualified=len(qualified),qualified_sha256=digest(qualified),qualified_tokens=qualified)
    if prior:
        last=prior[-1]
        if all(last[k]==v for k,v in new.items()):return
        # Quarantine partial source regressions until owner review.
        if (len(qualified)<last['qualified'] or
            any(v['UNKNOWN']>last['results'][k]['UNKNOWN'] for k,v in table.items())):return
        if len(qualified)==last['qualified'] and digest(qualified)!=last['qualified_sha256']:return
        if len(qualified)>last['qualified']:
            # Recheck prior outcomes through masked identity commitments.
            if not set(last['qualified_tokens']).issubset(qualified):return
        require(instant(now)>instant(last['observed']),'Grade time reversal')
    new.update(observed=now,previous=digest(prior[-1]) if prior else None)
    immutable_write(dest/'grades'/(digest(new)+'.json'),encoded(new))
