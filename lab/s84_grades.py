"""Dated observation and preserved-packet grading for the Section 84 checkpoint."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
from shutil import copy2, copytree
from tempfile import TemporaryDirectory

from . import s77_owner_refresh as source, s79_forward_review as review, s81_forward
from . import s83_future_grade as sleeper, s83_grades as earlier
from .selection_policy import digest, encoded

ROOT = source.grade.ROOT
REPORT = ROOT / 'reports'
KNOWN = sleeper.KNOWN
CATEGORIES = ('pass_yd','pass_td','pass_cmp','pass_att','pass_int','rush_yd','rush_att','rec','rec_yd','rush_rec_yd','anytime_td','chart_ppr')


def read(path):
    return json.loads(gzip.decompress(path.read_bytes()) if path.suffix=='.gz' else path.read_bytes())


def require(value, message):
    if not value:
        raise ValueError(message)


def counts(units, members, side):
    states=[units[k][0] for k in members]
    wins=states.count(side)
    losses=states.count('under' if side=='over' else 'over')
    return dict(issued=len(members),decided=wins+losses,wins=wins,losses=losses,push=states.count('push'),
                dnp=states.count('statistical DNP'),zero_offense=states.count('verified zero offensive snaps'),
                unknown=sum(s not in KNOWN for s in states),decided_accuracy=wins/(wins+losses) if wins+losses else None)


def sleeper_panels(issue, grade):
    """Full-board policies and the original mixed-board first-six, without inventing category capacities."""
    rows=[]; cases=issue['cases'];units=grade['units'];by_id={c['offer_id']:c for c in cases}
    require(len(by_id)==len(cases) and units.keys()==by_id.keys(), 'Changed frozen grade population')
    for category in ('all',*CATEGORIES):
        pool=[c for c in cases if category=='all' or c['category']==category]
        for method in ('classic','raw','contracted'):
            supported=[c for c in pool if c['classic' if method=='classic' else 'raw'] is not None and
                       (method!='contracted' or c['probability_over'].get('contracted') is not None)]
            abstain=sum(c['directions'][method]=='abstain' for c in pool)
            for side in ('over','under'):
                chosen=[c for c in pool if c['directions'][method]==side]
                measure=counts(units,[c['offer_id'] for c in chosen],side)
                rows.append(dict(category=category,side=side,method=method,eligible=len(pool),supported=len(supported),
                                 abstentions=abstain,other_side=sum(c['directions'][method] not in (side,'abstain') for c in pool),
                                 selected=len(chosen),filled=len(chosen),requested=None,unfilled=0,
                                 forecast_coverage=len(supported)/len(pool) if pool else None,
                                 outcome_coverage=measure['decided']/len(chosen) if chosen else None,
                                 games=len({c['game'] for c in pool}),athletes=len({c['gsis'] for c in pool}),
                                 status='supported' if pool else 'No terms under this source contract',**measure))
    lists=[];compositions=[]
    for order in issue['lists']:
        require(all(k in by_id for k in order['first6']) and len(set(order['first6']))==len(order['first6'])
                and len({by_id[k]['gsis'] for k in order['first6']})==len(order['first6']), 'Changed original first-six identity')
        members=order['first6'];n=counts(units,members,order['side'])
        base={k:order[k] for k in ('comparator','mode','method','side','common','side_eligible','opposite_or_abstain')}
        lists.append(dict(base,requested=6,filled=len(members),selected=len(members),unfilled=6-len(members),
                          confirmed_wins_per_requested=n['wins']/6,all_hit=len(members)==6 and n['wins']==6,
                          completely_graded=len(members)==6 and all(units[k][0] in KNOWN for k in members),**n))
        for category in CATEGORIES:
            subset=[k for k in members if by_id[k]['category']==category]
            compositions.append(dict(base,category=category,allocated_slots=len(subset),
                                     description='Category membership within the original mixed list; no separate category six requested',
                                     **counts(units,subset,order['side'])))
    return dict(ordinary_by_category_side=rows,first_six=lists,first_six_category_membership=compositions)


def replay(bundle):
    """Recompute from permitted owner projections with no network or forecast changes."""
    bundle=Path(bundle)
    obs=next((bundle/'intakes').iterdir())
    (_,body,src,trace),at=source.reopen_observation(obs)
    pre=s81_forward.preflight_record(read(bundle/'w14.json'),read(bundle/'w14-requests.json'))
    regs=s81_forward.check_registrations(read(bundle/'registration-requests.json'))
    native=earlier.verified_native(bundle)
    five=read(bundle/'five-review.json')
    check=review.verify_portable(bundle/'chains',bundle/'five-review.json')
    require(five['source_revision']==src['revision'] and trace['main_commit']==five['canonical_commit'] and
            five['checked_at']==at, 'Earlier grades do not bind this observation')
    old=read(REPORT/'section83/grades.json');old_origins={r['name']:r for r in old['grade_readback']['origins']}
    same=[]
    for row in five['issues']:
        prior=old_origins[row['name']]
        require(row['packet_sha256']==prior['packet_sha256'] and row['membership_sha256']==prior['membership_sha256'],
                'Original packet or order changed')
        same.append(dict(name=row['name'],known=row['known'],eligible=row['eligible'],grade_sha256=row['grade_sha256'],
                         original_issue_sha256=row['issue_sha256'],membership_sha256=row['membership_sha256'],
                         original_grade_observed=row['observed_at'],unchanged_grade=row['grade_sha256']==prior['grade_sha256']))
    census=s81_forward.witnessed_files(trace['main_commit'])
    require(all(v['witnessed_weeks']==0 for v in census.values()), 'New original confirmation issue needs its own grade')
    issue_path=bundle/'sleeper-issue.json.gz'
    public=REPORT/'section83/future-issue.json';witness=REPORT/'section83/future-issue-readback.json'
    issue,_,_=sleeper.witnessed(issue_path,public,witness)
    with TemporaryDirectory() as tmp:
        out=Path(tmp)/'grades'
        copytree(bundle/'sleeper-prior',out)
        grade=sleeper.grade(issue_path,public,witness,obs,Path(tmp)/'cache',Path(tmp)/'inactive',out)
    require(digest(grade)==read(bundle/'sleeper-grade.json')['edition_sha256'], 'Appended Sleeper grade differs')
    require(grade['prior']==read(bundle/'sleeper-prior/current.json')['edition'], 'Missing original grade parent')
    s82=[]
    for name,_,_,_,_ in earlier.S82:
        saved=read(bundle/(name+'-head.json'))
        prior=old['section82_statistical_issues'][name]
        require(saved['known']==prior['known'] and saved['official_revision']==src['revision'] and
                saved['forecast_issue_sha256']==read(bundle/(name+'-prior-head.json'))['forecast_issue_sha256'],
                'Section 82 known grade or original issue changed')
        s82.append(dict(name=name,grade_sha256=digest(saved),eligible=saved['eligible'],known=saved['known'],
                        unchanged_grade=digest(saved)==prior['grade_sha256'],original_grade_observed=saved['observed_at']))
    panels=sleeper_panels(issue,grade)
    return dict(schema='section84-preserved-prospective-grade-observation/1',observed_utc=at,
                lab_revision=trace['main_commit'],official_revision=src['revision'],official_receipt_sha256=source.grade.hashed(body),
                official_final_games=len(src['events']),week13_final_games=[g for g in src['events'] if g.startswith('2026_13_')],
                source_readback_sha256=source.grade.hashed((obs/'readback.json').read_bytes()),
                earlier_grade_readback=dict(original_origins=same,unique_offers=check['unique_offers'],unique_players=five['eligible_players'],
                                            games=five['eligible_games'],known=check['known'],newly_known=check['known']-old['grade_readback']['known_unique'],
                                            section82=s82),
                native_source=native,original_confirmation=census,original_registrations=regs,week14=pre,
                section83=dict(issue_sha256=digest(issue),case_order_sha256=digest([c['offer_id'] for c in issue['cases']]),
                               membership_sha256=digest(issue['lists']),observed_origin=issue['observed'],issued_at=issue['issued_at'],
                               prior_grade_sha256=grade['prior'],grade_sha256=digest(grade),grade_observed=grade['observed'],
                               eligible=len(issue['cases']),athletes=len({c['gsis'] for c in issue['cases']}),games=len({c['game'] for c in issue['cases']}),
                               known=sum(s in KNOWN for s,v in grade['units'].values()),unknown=sum(s not in KNOWN for s,v in grade['units'].values()),
                               new_final_games=len(grade['finals']),summary=grade['summary'],**panels),
                earlier_sequence_period=old['public_original_issues'],native_original_obligations=old['native_source_obligations'],
                venue_settlements=0,financial_return=None,
                reference_coverage='Raw/full Classic points and unchanged contracted exact-line law, neutral, earlier prevalence and reception prior retained. No authenticated common-origin A/B/C body or executable paired standalone Sleeper prices.',
                scope='Eight existing owner-local graders reexecuted on their frozen records. Seven older heads retained; one Sleeper observation edition appended. No new qualified outcomes. Original source-specific confirmations retain zero witnessed eligible weeks. Source and ledger rechecks have actual new clocks; earlier result clocks are preserved.')


def site_rows(report):
    rows=[]
    d=report['section83']
    for r in d['ordinary_by_category_side']:
        rows.append(dict(r,study='Section 83 Sleeper',stage='Whole eligible board',season=2026,week=13,
                         observed_utc=report['observed_utc'],status='Awaiting final' if r['eligible'] else r['status']))
    for r in d['first_six']:
        rows.append(dict(r,study='Section 83 Sleeper',stage=r['mode']+' first six',category='all',season=2026,week=13,
                         observed_utc=report['observed_utc'],status='Awaiting final',games=d['games'],athletes=d['athletes']))
    for section,r in report['original_confirmation'].items():
        rows.append(dict(study=section,stage='Original confirmation',season=2026,week=14,
                         status='Unavailable source week',source_week=report['week14']['observed_week'],
                         observed_utc=report['week14']['observed_at'],witnessed_weeks=r['witnessed_weeks'],
                         requested=0,filled=0,decided=0,wins=0,losses=0,unknown=0,unfilled=0))
    return dict(grades=rows)


def apply(owner,bundle):
    """Canonical write path for the root integration writer only."""
    bundle=Path(bundle);owner=Path(owner)
    obs=next((bundle/'intakes').iterdir())
    earlier.run_ledgers(owner,obs)
    sleeper.grade(owner/'section83/future/issue.json.gz',REPORT/'section83/future-issue.json',REPORT/'section83/future-issue-readback.json',
                  obs,bundle/'asset-cache',bundle/'inactive',owner/'section83/future/grades')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('replay','apply'));parser.add_argument('bundle',type=Path);parser.add_argument('output',type=Path)
    args=parser.parse_args()
    if args.mode=='apply': apply(args.output,args.bundle)
    else:
        result=replay(args.bundle)
        args.output.write_bytes(encoded(result))
        args.output.with_name('grade-site.json').write_bytes(encoded(site_rows(result)))
