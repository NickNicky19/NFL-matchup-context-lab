"""Grade sealed memberships with separate statistical and exact-venue dispositions."""
from __future__ import annotations

from collections import Counter
import re

from .evaluate import instant, ticket_status
from .selection_policy import digest, number


def statistical(case, observation, now):
    if instant(now)<instant(case['kickoff']):
        return None,'NOT_FINAL'
    if not observation:
        return None,'UNRESOLVED'
    state=observation['state']
    if state not in ('KNOWN','DNP','UNRESOLVED','GAME_CANCELLED','KICKOFF_CONFLICT','NOT_FINAL','GAME_INTERRUPTED','SOURCE_IDENTITY_CONFLICT'):
        raise ValueError('Unknown game outcome evidence state')
    if state not in ('KNOWN','DNP'):
        return None,state
    if not observation.get('final') or not observation.get('kickoff') or instant(observation['kickoff'])!=instant(case['kickoff']):
        raise ValueError('Qualified outcome lacks matching final game and kickoff')
    if not observation.get('source_revision') or not re.fullmatch(r'[a-f0-9]{64}',observation.get('source_sha256') or ''):
        raise ValueError('Qualified outcome lacks immutable source evidence')
    if state=='DNP':
        if observation['appearance']!='DNP' or observation.get('actual') is not None:
            raise ValueError('Conflicting DNP evidence')
        return None,'DNP'
    actual=observation.get('actual')
    if observation['appearance']!='PLAYED' or not number(actual):
        raise ValueError('Qualified game total lacks positive appearance or finite outcome')
    if case['category'] in ('pass_att','pass_cmp','pass_td','pass_int','rush_att','rec') and (actual<0 or int(actual)!=actual):
        raise ValueError('Invalid count in authenticated category total')
    return actual,'KNOWN'


def disposition(side, actual, line, state):
    if state=='DNP':
        return 'DNP'
    if state!='KNOWN' or not number(actual) or not number(line):
        return 'UNKNOWN'
    if actual==line:
        return 'PUSH'
    return 'WIN' if (actual>line)==(side=='over') else 'LOSS'


def venue_result(case, side, evidence):
    """An independently authenticated venue adapter must bind every term; no such feed is currently registered."""
    if evidence is None:
        return 'UNKNOWN'
    if any(evidence.get(k)!=case[k] for k in ('event','player_id','category','book','line','period')):
        raise ValueError('Venue disposition belongs to different terms')
    if not evidence.get('contract_revision') or not evidence.get('source_revision') or not re.fullmatch(r'[a-f0-9]{64}',evidence.get('source_sha256') or ''):
        raise ValueError('Missing authenticated venue settlement contract')
    result=evidence.get('outcome')
    if result in ('PUSH','VOID','UNKNOWN'):
        return result
    if result not in ('OVER','UNDER'):
        raise ValueError('Unsupported venue disposition')
    return 'WIN' if result.lower()==side else 'LOSS'


def summarize_ticket(members, capacity):
    if capacity is None:
        return None
    if len(members)<capacity:
        return 'UNFILLED'
    return ticket_status(members,size=capacity)


def grade_packet(packet,seal,outcomes,now):
    cases={r['id']:r for r in packet['cases']}
    final_by_target={}
    source_pairs=set()
    derived={}
    for c in cases.values():
        if not c['book']:
            continue
        target=c['event'],c['player_id'],c['category'],c['kickoff']
        if target not in final_by_target:
            obs=None
            if outcomes is not None and instant(now)>=instant(c['kickoff']):
                obs=outcomes.lookup(seal['season'],seal['week'],*target)
            actual,state=statistical(c,obs,now)
            pair=None
            if obs and obs.get('source_revision') and obs.get('source_sha256'):
                pair=(obs['source_revision'],obs['source_sha256'])
                source_pairs.add(pair)
            final_by_target[target]={'actual':actual,'state':state,'source':pair,'appearance':obs.get('appearance') if obs else None}
        derived[c['id']]=final_by_target[target]
    summaries=[]
    ranked_grades={}
    for row,commitment in zip(packet['lists'],seal['memberships'],strict=True):
        if digest(row['members'])!=commitment['ordered_membership_sha256']:
            raise ValueError('Selection order or terms have changed since freeze')
        stats,venues,states=[],[],Counter()
        for member in row['members']:
            ident=member['id']
            c=cases[ident]
            value=derived[ident]
            grade=disposition(row['side'],value['actual'],c['line'],value['state'])
            stats.append((ident,grade))
            # The outcome authority provides game facts. It has no authority to settle a venue contract.
            venues.append((ident,venue_result(c,row['side'],None)))
            states[value['state']]+=1
        if row['selector']=='top12':
            ranked_grades[(row['arm']+'/'+row['side'])]=[{'statistical':s[1],'venue':v[1]} for s,v in zip(stats,venues,strict=True)]
        st,vt=Counter(g for _,g in stats),Counter(g for _,g in venues)
        result={
            **commitment,'season':seal['season'],'week':seal['week'],'model':seal['model'],
            'origin':'Original Website list, Lab-observed' if row['arm']=='original' else 'New Lab research freeze',
            'decision_at':seal['source_issued_at'] if row['arm']=='original' else seal['created_at'],
            'decision_cutoff':seal['source_cutoff'] if row['arm']=='original' else seal['created_at'],
            'sealed_at':seal['persisted_at'],'registration':seal['registration'],'source_revision':seal['source_revision'],
            'stat_wins':st['WIN'],'stat_losses':st['LOSS'],'stat_unresolved':st['UNKNOWN'],
            'stat_dnp':st['DNP'],'stat_push':st['PUSH'],
            'game_cancelled':states['GAME_CANCELLED'],'game_interrupted':states['GAME_INTERRUPTED'],
            'identity_conflicts':states['SOURCE_IDENTITY_CONFLICT'],'kickoff_conflicts':states['KICKOFF_CONFLICT'],
            'stat_ticket':summarize_ticket(stats,row['capacity']),
            'venue_wins':vt['WIN'],'venue_losses':vt['LOSS'],'venue_push':vt['PUSH'],'venue_void':vt['VOID'],
            'venue_unknown':vt['UNKNOWN'],'venue_ticket':summarize_ticket(venues,row['capacity']),
            'status':'Unqualified exact probability' if row['arm']=='probability' else
                     'Statistical outcome evidence' if st['WIN']+st['LOSS']+st['PUSH']+st['DNP'] else 'Pregame freeze · outcomes unresolved',
        }
        summaries.append(result)
    sources=[{'revision':a,'sha256':b} for a,b in sorted(source_pairs)]
    return summaries,derived,sources,ranked_grades
