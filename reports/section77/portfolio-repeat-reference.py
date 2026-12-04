"""Check all original-list repeated entries from the source offer and label ledgers."""
import argparse
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path


def rows(path):
    with gzip.open(path,'rt') as f:
        yield from map(json.loads,f)


def check(intake,study,root):
    reg=json.loads((root/'reports/section77/portfolio-registration.json').read_bytes())
    fields=('entries','slots','selected','unfilled','full','full_decisive','full_all_numeric',
            'all_hit','guaranteed_loss','unresolved','unfilled_entries','loss_with_other_unresolved',
            'incomplete_with_known_loss','wins','losses','push','dnp','unknown','void')
    by_id={v['offer_id']:v for v in rows(intake/'labels.ndjson.gz')}
    sides=defaultdict(dict)
    for o in rows(intake/'offers.ndjson.gz'):
        if o['edition']!='original_preslate' or o['website_rank'] is None:
            continue
        key=o['week'],o['website_side'].lower()
        slot=o['website_rank']
        if slot in sides[key]:
            raise ValueError('duplicate original ordinal')
        label=by_id[o['offer_id']]
        if label['actual'] is None:
            state='dnp' if label['state']=='statistical DNP' else 'unknown'
        elif label['actual']==o['line']:
            state='push'
        else:
            state='wins' if (label['actual']>o['line'])==(key[1]=='over') else 'losses'
        sides[key][slot]=(o['player'],state)
    expected={}
    full=Counter()
    for (w,side),source in sides.items():
        if sorted(source)!=list(range(1,13)) or len({p for p,_ in source.values()})!=12:
            raise ValueError('first twelve unique native ranks required in this original-list cross-check')
        for schedule,sizes in reg['schedules'].items():
            total=Counter()
            for size in sizes:
                grades=[source[i][1] for i in range(1,size+1)]
                c=Counter(grades)
                c['entries']=c['full']=1
                c['slots']=c['selected']=size
                c['full_decisive']=int(c['wins']+c['losses']==size)
                c['full_all_numeric']=int(c['wins']+c['losses']+c['push']==size)
                if c['losses']:
                    c['guaranteed_loss']=1
                    c['loss_with_other_unresolved']=int(not c['full_decisive'])
                elif c['wins']==size:
                    c['all_hit']=1
                else:
                    c['unresolved']=1
                total.update(c)
            expected[w,side,schedule]=[total[k] for k in fields]
            full.update(total)
    count=0
    for w,g,m,mask,side,schedule,size,observed,_,_ in rows(study/'repeat-weekly.ndjson.gz'):
        if g!='all' or m!='original-website-selection' or mask!='own' or size!='all':
            continue
        if observed!=expected.pop((w,side,schedule)):
            raise ValueError('native repeated-ticket aggregate mismatch')
        count+=1
    if expected or count!=64:
        raise ValueError('missing native week or schedule rows')
    return {'source_week_side_lists':len(sides),'original_picks':sum(map(len,sides.values())),
            'independently_graded_week_side_schedule_cells':count,'requested_entries':full['entries'],
            'leg_occurrences':full['slots'],'confirmed_all_hit_occurrences':full['all_hit'],
            'known_loss_occurrences':full['guaranteed_loss'],'unresolved_occurrences':full['unresolved'],
            'unfilled_occurrences':full['unfilled_entries'],'aggregate_grade_mismatches':0,
            'scope':'Original ordered side lists under all four repeat-control schedules. Methods using reconstructed orders and source provenance use separate review.'}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for field in ('intake','study','checkout','report'):
        p.add_argument('--'+field,type=Path,required=True)
    a=p.parse_args()
    report=check(a.intake,a.study,a.checkout)
    data=(json.dumps(report,sort_keys=True,separators=(',',':'))+'\n').encode()
    a.report.write_bytes(data)
    print(hashlib.sha256(data).hexdigest())
