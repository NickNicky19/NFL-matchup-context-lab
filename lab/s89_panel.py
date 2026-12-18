"""Frozen ordinary full-game comparisons. Run from the owner environment only."""
from pathlib import Path
from collections import Counter
import gzip
import json
from .s88_receptions import old, require, read, sha, instant, digest, encoded, immutable_write, SIDES, D
from .s77_intake import boards, ORIGINAL

ROOT=old.ROOT
REPORT=ROOT/'reports/section89'
REG='4ab3c9bf207b4d76fd211ea0dca0dc11d2a89a687d4f7c446de0e062e62e4486'
CATS=tuple(old.policy.PICK_LIMITS)
ARMS=('raw','half','full')
WEEKS=tuple(range(5,15))


def active(row):
    return all(old.policy.number(row[m]) for m in ARMS)


def sidegap(r,arm,side):
    return (D(r[arm])-D(r['line']))*(1 if side=='over' else -1)


def select(rows,side,arm,fixed=False):
    require(len({r['athlete'] for r in rows})==len(rows),'Repeated player')
    pool=[r for r in rows if active(r) and sidegap(r,'full' if fixed else arm,side)>0]
    return [r['id'] for r in sorted(pool,key=lambda r:-sidegap(r,arm,side))]


def orders(panel):
    out={}
    for cat in CATS:
        out[cat]={s:{} for s in SIDES}
        for w in WEEKS:
            rows=[r for r in panel if r['category']==cat and r['week']==w]
            for s in SIDES:
                result={prefix+m:select(rows,s,m,bool(prefix)) for prefix in ('','fixed_') for m in ARMS}
                a=sorted((r for r in rows if r['side']==s),key=lambda r:r['rank'])
                result.update({f'original{k}':[r['id']for r in a if r['rank']<=k]for k in (6,12)})
                out[cat][s][str(w)]=result
    return out


def intake(root, supplement):
    require(sha((REPORT/'registration.json').read_bytes())==REG,'Registration changed')
    folder=root/'section89'
    f=root/'section86/exchange'/read(ROOT/'reports/section86/exchange.json')['manifest_sha256']/'website_historical.ndjson.gz'
    require(sha(f.read_bytes())==read(old.ROOT87/'original-prefix-review.json')['historical_input'],'History lock')
    past=[r for r in map(json.loads,gzip.open(f)) if r['edition']==ORIGINAL and r['primary']]
    panel=[]
    locks={}
    for edition,w,b,meta in boards(root):
        if edition!=ORIGINAL:continue
        locks[w]=meta['sha256']
        source={(str(i['id']),p['key']):p for i in b['players'] for p in i['props']}
        original={(r['player'],r['category']):r for r in past if r['week']==w}
        require(len(original)==sum(r['week']==w for r in past),'Duplicate player')
        for key,p in source.items():
            if key not in original:continue
            r=original.pop(key)
            require(r['source_board_sha256']==locks[w] and r['season']==2026 and r['period']=='player_game'
                    and r['slate_clock_qualified'] and instant(r['source_commit_at'])<instant(r['kickoff'])
                    and (p['line_from'],p['line'],p['adj'])==(r['book'],r['line'],r['full']),'Board mismatch')
            panel.append(dict(id=r['offer_id'],athlete=r['player'],raw=r['literal_provider'],side=r['website_side'],
                    rank=r['website_rank'],**{k:r[k] for k in ('event','category','week','book','line','half','full')}))
        require(not original,'Lost historical terms')
    future={}
    for w,file in [(13,'section87/website/w13.json.gz'),(14,'section85/forward/new-source-preflight/website-board.json.gz')]:
        seal=read(ROOT/f'releases/selections/2026/w{w}/freeze.json')
        body=gzip.open(root/file).read()
        locks[w]=sha(body)
        require(locks[w]==seal['board_sha256'] and seal['state']=='FROZEN_PREGAME'
                and instant(seal['source_committed_at'])<instant(seal['slate_deadline']),'Late or unbound source')
        b=json.loads(body)
        original,_,parent=old.bind(b,seal['source_revision'])
        require(parent==seal['private_packet_sha256'] and (b['season'],b['week'])==(2026,w),'Altered issue')
        ranks={r['id']:(r['side'],r['rank']) for r in original}
        for c in old.policy.build_packet(b,seal['source_revision'],old.selection_freeze.registration(ROOT))['cases']:
            if not c['primary'] or not c['book'] or c['category'] not in CATS:continue
            i,j=c['source_indexes']
            player=b['players'][i]
            prop=player['props'][j]
            raw=old.literal_projection(player,prop)
            if c['base_source']!='provider_projection' or raw!=c['base']:raw=None
            side,rank=ranks.get(c['id'],(None,None))
            require(c['period']=='full_game' and not player.get('late') and
                    instant(b['generated_at'])<instant(c['kickoff']),'Late or mismatched term')
            future[c['id']]=c
            panel.append(dict(id=c['id'],athlete=c['player_id'],week=w,side=side,rank=rank,
                              raw=raw,half=c['arms']['half']['point'],full=c['point'],
                              **{k:c[k] for k in ('event','category','line','book')}))
    panel.sort(key=lambda r:r['week'])
    require(len(set(r['id'] for r in panel))==len(panel) and all(
        r['category'] in CATS and r['book'] in ('dk','sleeper') and old.policy.number(r['line']) for r in panel),'Invalid term')
    for w in WEEKS:
        for s in SIDES:
            require(sorted(r['rank'] for r in panel if r['week']==w and r['side']==s)==list(range(1,13)),'Original ranks')
    frozen=dict(panel=panel,orders=orders(panel),locks=locks,registration=REG)
    immutable_write(folder/'frozen.gz',gzip.compress(encoded(frozen),mtime=0))
    credits={r['offer_id']:r['statistical'] for r in past}
    bridge=gzip.open(root/'section86/website/case-bridge.json.gz').read()
    require(sha(bridge)==read(old.ROOT87/'original-prefix-review.json')['w13_14_credit_bridge'],'Credit lock')
    b=json.loads(bridge)
    for r in panel:
        if r['week']<13:continue
        k=r['id']
        y=(b['w13']['revised'] if r['week']==13 else b['w14_credits'])[k]
        if y['state']=='pending':
            c=future[k]
            require(r['week']==14 and r['event']==supplement.EV and y['game']==supplement.G,'Wrong pending game')
            y=dict(state='known',actual=supplement.credit(c['player_id'],c['team'],c['category'],y['gsis'],c['position']))
        credits[k]=y
    labels={k:dict(state=y['state'],y=y['actual'] if y['state'] in ('known','qualified offensive appearance') else None)
            for k,y in credits.items()}
    require(set(labels)=={r['id'] for r in panel},'Missing grade')
    immutable_write(folder/'labels.gz',gzip.compress(encoded(labels),mtime=0))
    return len(panel),Counter(y['state']for y in labels.values())
