"""Freeze and publish auditable research selection aggregates. Exact offer packets stay private."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile

from . import sources
from .selection_freeze import LAB, REG_PATH, freeze, guarded_private, load, realize, utc
from .selection_grades import grade_packet
from .selection_git import check_ledger, witness
from .selection_policy import digest, encoded

ROOT=Path(__file__).resolve().parents[1]


def atomic_json(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        tmp.write(encoded(value))
        name=tmp.name
    os.replace(name,path)


def sealed_grade(folder,write_folder,private,packet,seal,outcomes,checked,gate):
    archives=folder/'grades'
    previous=sorted(archives.glob('*.json'),key=lambda p:load(p)['evaluated_at'])
    for item in previous:
        stored=load(item)
        expected=digest({k:v for k,v in stored.items() if k not in ('grade_revision','evaluated_at')})
        if expected!=item.stem or stored.get('grade_revision')!=expected or stored.get('private_packet_sha256')!=seal['private_packet_sha256']:
            raise ValueError('Invalid historical selection grade commitment')
    prior=load(previous[-1]) if previous else None
    if prior and prior.get('persistence_gate')==gate and outcomes is None:
        return prior
    admitted=gate['state']=='VERIFIED_PRE_SLATE'
    rows,derived,authorities,ranked=grade_packet(packet,seal,outcomes if admitted else None,checked)
    grade={'schema':'selection-grade-v2','private_packet_sha256':seal['private_packet_sha256'],
           'case_outcome_sha256':digest(derived),'outcome_sources':authorities,'rows':rows,
           'persistence_gate':gate,'ranked_dispositions':ranked}
    if admitted and prior and not authorities and prior['outcome_sources']:
        return prior
    key=digest(grade)
    for path in ((archives/(key+'.json')),(write_folder/'grades'/(key+'.json'))):
        if path.exists():
            old=load(path)
            if {k:v for k,v in old.items() if k not in ('evaluated_at','grade_revision')}!=grade:
                raise ValueError('Historical grade receipt conflicts with outcome digest')
            return old
    out={**grade,'evaluated_at':checked,'grade_revision':key}
    private_grade=private/str(seal['season'])/f"w{seal['week']:02}"/seal['source_revision']/'grades'/(key+'.json')
    sources.immutable_write(private_grade,encoded({'grade_revision':key,'case_outcomes':derived}))
    sources.immutable_write(write_folder/'grades'/(key+'.json'),encoded(out))
    return out


def public_members(packet,seal,grade,private):
    source=load(private/str(seal['season'])/f"w{seal['week']:02}"/seal['source_revision']/'board.json')
    names={(str(p['game_id']),str(p['id'])):p.get('name') for p in source['players']}
    by_id={c['id']:c for c in packet['cases']}
    exported=[]
    for selected in packet['lists']:
        if selected['selector']!='top12':
            continue
        arm,side=selected['arm'],selected['side']
        dispositions=grade['ranked_dispositions'][arm+'/'+side]
        for rank,(member,g) in enumerate(zip(selected['members'],dispositions,strict=True),1):
            c=by_id[member['id']]
            exported.append({'season':seal['season'],'week':seal['week'],'policy':selected['policy'],'arm':arm,
                             'side':side,'rank':rank,'first_six':rank<=6,'player':names[(c['event'],c['player_id'])],
                             'player_id':c['player_id'],'event':c['event'],'team':c['team'],'opponent':c['opponent'],
                             'position':c['position'],'category':c['category'],'kickoff':c['kickoff'],'model':seal['model'],
                             'decision_at':seal['source_issued_at'] if arm=='original' else seal['created_at'],
                             'sealed_at':seal['persisted_at'],'source_revision':seal['source_revision'],
                             'statistical_grade':g['statistical'],'venue_grade':g['venue'],
                             'status':grade['persistence_gate']['state']})
    return exported


def coverage(seal):
    cols=('season','week','model','state','registered_at','created_at','persisted_at','source_issued_at','source_cutoff',
          'source_committed_at','first_lab_board_observation','slate_deadline','source_revision','source_prop_rows',
          'exact_real_offers','primary_real_offers','missing_offer_rows','private_packet_sha256','masks_sha256')
    return {**{k:seal.get(k) for k in cols},'policies_by_selector_and_side':len(seal['memberships']),
            'qualified_probability_variants':0,'source_url':seal['source_url'],
            'status':seal['state'],'origin':seal['origin']}


def publish(out,summaries,covers,members,as_of):
    definitions=[
        ('selection_grades','Frozen selections and whole-ticket grades',summaries,
         'Each row is one policy, ordinary or ranked selection, and side. Original ordinary leans cover the primary source line. Lab ordinary policies also include the separately saved alternate book offers. Ranked variants share the Website primary-line selector. The first six are an ordered prefix. Statistical wins, losses, pushes and DNPs use qualified game outcomes. Venue settlement needs separate book evidence.'),
        ('frozen_selection_members','Frozen ordered Top Picks',members,
         'One authorized slot per ranked side and policy. First-six membership uses the original order. Player and event identities tie to the sealed board. Exact lines, price details, eligibility masks and scores remain available in the private replay package.'),
        ('selection_coverage','Selection freeze chronology',covers,
         'One sealed observation per slate. The source board, original observed lists, Lab registration, creation, and persistence each have a separate clock. The immutable commitments bind the private terms, candidate masks and ordered membership.')
    ]
    manifest={'schema_version':1,'as_of':as_of,'datasets':[]}
    previous=load(out/'index.json') if (out/'index.json').is_file() else {'datasets':[]}
    retained=set()
    for key,title,rows,desc in definitions:
        partitions=[]
        periods=sorted({(r['season'],r['week']) for r in rows})
        for season,week in periods:
            batch=[r for r in rows if (r['season'],r['week'])==(season,week)]
            data=encoded(batch)
            sha=hashlib.sha256(data).hexdigest()
            rel=f'{key}/{season}-w{week:02}-{sha[:12]}.json'
            sources.immutable_write(out/rel,data)
            retained.add(rel)
            partitions.append({'season':season,'week':week,'path':rel,'sha256':sha,'rows':len(batch),
                               'source_url':f'{LAB}/blob/main/releases/selections/{season}/w{week:02}/freeze.json'})
        head=('policy','arm','selector','side','selected','stat_wins','stat_losses','stat_unresolved','stat_ticket') if key=='selection_grades' else ('season','week','origin','state','exact_real_offers','primary_real_offers','created_at','persisted_at')
        if key=='frozen_selection_members':
            head=('arm','side','rank','player','team','opponent','category','first_six','statistical_grade','venue_grade')
        keys=list(dict.fromkeys([*head,*(k for r in rows for k in r)]))
        manifest['datasets'].append({'id':key,'title':title,'description':desc,'status':'Prospective research',
                                     'source_url':f'{LAB}/tree/main/releases/selections','as_of':as_of,
                                     'columns':[{'key':k,'label':k.replace('_',' ').capitalize()} for k in keys],
                                     'row_count':len(rows),'partitions':partitions})
    atomic_json(out/'index.json',manifest)
    for ds in previous['datasets']:
        for p in ds['partitions']:
            rel=Path(p['path'])
            if not rel.is_absolute() and '..' not in rel.parts and rel.as_posix() not in retained:
                (out/rel).unlink(missing_ok=True)
    return manifest


def update(root,cache_root,revision,origin,*,private_root,output=None,outcomes=None,ledger_stage=None):
    """Use output=stage/'selections' and ledger_stage=stage/'release-ledger' under the canonical writer.

    Paths beneath ledger_stage are relative to root/releases. Merge those immutable files only after
    the enclosing release validates. Rebuild private memberships on an ephemeral runner from pinned
    source bytes. Existing season/week commitments always take precedence over subsequent revisions.
    """
    root=Path(root).resolve()
    cache_root=Path(cache_root).resolve()
    private=guarded_private(root,private_root)
    if cache_root.is_relative_to(root):
        raise ValueError('Private board cache must reside outside the public checkout')
    if revision!=origin['revision']:
        raise ValueError('Selection source revision and origin disagree')
    reg=check_ledger(root)
    storage=root/'releases/selections'
    writes=(Path(ledger_stage)/'selections') if ledger_stage else storage
    sub=Path(str(origin['season']))/f"w{origin['week']:02}"
    existing=storage/sub/'freeze.json'
    if existing.exists():
        cap=load(existing)
        if (cap['season'],cap['week'])!=(origin['season'],origin['week']):
            raise ValueError('Misplaced selection seal')
        pair=cap,realize(root,cache_root,private,cap)
    else:
        pair=freeze(root,cache_root,private,origin,writes/sub)
    datasets={p.parent.relative_to(storage):(load(p),None) for p in storage.glob('*/w*/freeze.json')}
    datasets[sub]=pair
    covers,rows,members,clocks=[],[],[],[]
    for period,(seal,packet) in sorted(datasets.items()):
        folder=storage/period
        write_folder=writes/period
        row=coverage(seal)
        covers.append(row)
        clocks.append(seal['persisted_at'])
        if seal['state']!='FROZEN_PREGAME':
            continue
        gate=witness(root,folder,write_folder,seal,reg)
        row.update(first_git_state=gate['state'],first_git_at=gate.get('first_git_at'),first_git_commit=gate.get('first_git_commit'),
                   public_persistence_at=gate.get('public_persistence_at'),persistence_evidence_url=gate.get('persistence_evidence_url'))
        if packet is None:
            packet=realize(root,cache_root,private,seal)
        if ledger_stage and seal["season"]==2026 and 16<=seal["week"]<=18:
            from . import s89_forward
            s89_forward.update(root,folder,write_folder,private,seal,packet,gate,outcomes,utc)
        grade=sealed_grade(folder,write_folder,private,packet,seal,outcomes,utc(),gate)
        rows.extend({**r,'first_git_state':gate['state'],'grade_revision':grade['grade_revision'],
                     'grade_observed_at':grade['evaluated_at']} for r in grade['rows'])
        members.extend(public_members(packet,seal,grade,private))
        clocks.append(grade['evaluated_at'])
    return publish(Path(output) if output else root/'site/data/selections',rows,covers,members,max(clocks))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--cache',type=Path,required=True)
    parser.add_argument('--private',type=Path,required=True)
    parser.add_argument('--origin',type=Path,required=True)
    args=parser.parse_args()
    origin=load(args.origin)
    from .release import single_writer
    with single_writer(args.root/'.git/release.lock'):
        manifest=update(args.root,args.cache,origin['revision'],origin,private_root=args.private)
    print(json.dumps({d['id']:d['row_count'] for d in manifest['datasets']}))


if __name__=='__main__':
    main()
