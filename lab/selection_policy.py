"""Compile private exact-offer memberships against the registered Website v3 selector."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from math import isfinite

from .export import exact_offers
from .reproduce_evaluation import alpha_point

MODEL = 'sleeper-matchup-classic-verified-history-v3'
POLICY = 'lab-observed-selection-v1'
ARMS = {'none': 0, 'half': .5, 'full': 1}
SIDES = ('over', 'under')
# Source scale in normal spreads and minimum pickable primary line; category margins come from the bound board.
PICK_LIMITS = {
    'pass_yd': (30, 150.5), 'pass_td': (.6, .5), 'pass_cmp': (2.5, 12.5),
    'pass_att': (3, 20.5), 'pass_int': (.5, .5), 'rush_yd': (12, 15.5),
    'rush_att': (3, 6.5), 'rec': (1.2, 1.5), 'rec_yd': (12, 15.5), 'rush_rec_yd': (15, 25.5),
}
UNAVAILABLE = {'Out','IR','PUP','Suspended','NA','Doubtful','COV','DNR'}
MIN_PPR = {'QB':10,'RB':6,'WR':6,'TE':6}


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))+'\n').encode()


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def number(value):
    return type(value) in (int, float) and isfinite(value)


def direction(point, line, margin):
    if not number(point) or not number(line):
        return None
    delta = point-line
    if delta > margin:
        return 'over'
    if delta < -margin:
        return 'under'
    return 'abstain'


def fixed_gates(player, prop, case):
    category, line = case['category'], case['line']
    projection = prop.get('proj')
    ppr = player.get('proj_ppr')
    position = player['pos']
    return {
        'numerical_category':category in PICK_LIMITS,
        'primary_external':case['primary'] and case['book'] in ('dk','sleeper'),
        'available':player.get('injury') not in UNAVAILABLE,
        'recent_games':(player.get('games_this_season') or 0)>=2,
        'snap_share':number(player.get('snap_share')) and player['snap_share']>=.5,
        'role_ppr':position in MIN_PPR and number(ppr) and ppr>=MIN_PPR[position],
        'provider_projection':number(projection),
        'minimum_line':category in PICK_LIMITS and number(line) and line>=PICK_LIMITS[category][1],
        'projection_to_line':number(projection) and number(line) and (line<=0 or .4<=projection/line<=2.5),
        'source_not_late':not player.get('late',False),
    }


def compile_cases(board, revision):
    cases, seen_props, seen_cases = [], set(), set()
    games = {str(g['id']):g for g in board['games']}
    if len(games)!=len(board['games']) or not games:
        raise ValueError('Invalid schedule identities')
    for pi, player in enumerate(board['players']):
        event, pid = str(player['game_id']), str(player['id'])
        for qi, prop in enumerate(player['props']):
            cat = prop['key']
            identity = event, pid, cat
            if identity in seen_props or event not in games or not pid.isdecimal():
                raise ValueError('Invalid or repeated prop identity')
            seen_props.add(identity)
            quoted = sorted(exact_offers(prop))
            primary = (prop.get('line_from'),prop.get('line'))
            if not quoted:
                quoted = [(None,None)]
            for book, line in quoted:
                key = digest([revision,board['season'],board['week'],event,pid,cat,book,line,'full_game'])
                if key in seen_cases:
                    raise ValueError('Duplicate exact case')
                seen_cases.add(key)
                sl = prop.get('sleeper') or {}
                case = {
                    'id':key, 'event':event,'player_id':pid,'category':cat,'team':player['team'],'opponent':player['opp'],
                    'position':player['pos'],'kickoff':games[event]['kickoff'],'source_indexes':[pi,qi],
                    'book':book,'line':line,'period':'full_game','source_period_literal':prop.get('period'),
                    'primary':(book,line)==primary,'source_primary_book':primary[0],
                    'source_quote_time':sl.get('updated_at') if book=='sleeper' else None,
                    'source_over_price':sl.get('over') if book=='sleeper' else None,
                    'source_under_price':sl.get('under') if book=='sleeper' else None,
                    'action_contract':None,'settlement_contract':None,
                    'point':prop.get('adj'),'projection':prop.get('proj'),'base':prop.get('forecast_base'),
                    'base_source':prop.get('forecast_base_source'),'factor':prop.get('mf'),
                    'original_lean':prop.get('lean') if (book,line)==primary else None,
                }
                mask = fixed_gates(player,prop,case)
                case['top_gates']=mask
                supported = cat in PICK_LIMITS
                arms = {}
                for arm, alpha in ARMS.items():
                    point = alpha_point(cat,case['base'],case['factor'],alpha) if supported else None
                    if arm=='full' and supported and point!=case['point']:
                        raise ValueError('Full-strength arithmetic differs from the board')
                    strict=direction(point,line,0)
                    margin=direction(point,line,board['categories'][cat]['lean'])
                    scaled=(point-line)/PICK_LIMITS[cat][0] if supported and point is not None and number(line) else None
                    arms[arm]={'point':point,'strict':strict,'margin':margin,'scaled_score':scaled,
                               'rounded_score':round(scaled,2) if scaled is not None else None,
                               'score_gate':scaled is not None and abs(scaled)>=.35,
                               'margin_gate':margin in SIDES}
                case['arms']=arms
                if supported and case['primary'] and (case['original_lean'] or 'abstain')!=arms['full']['margin']:
                    raise ValueError('Original margin lean conflicts with the issued full-strength point')
                cases.append(case)
    return cases


def ranked(cases, arm):
    best = {side:{} for side in SIDES}
    for case in cases:
        values = case['arms'][arm]
        if not all(case['top_gates'].values()) or not values['score_gate'] or not values['margin_gate']:
            continue
        side = values['margin']
        key = case['event'],case['player_id']
        old = best[side].get(key)
        # Website compares the new unrounded score with the previous winner's STORED rounded score.
        if old is None or abs(values['scaled_score']) > abs(old['score']):
            best[side][key]={'id':case['id'],'score':values['rounded_score']}
    return {side:sorted(rows.values(),key=lambda r:-abs(r['score'])) for side,rows in best.items()}


def original_picks(board, cases, full):
    lookup={(c['event'],c['player_id'],c['category'],c['book'],c['line']):c for c in cases if c['primary']}
    expected={}
    for side in SIDES:
        selected=[]
        for pick in board['picks'][side]:
            case=lookup.get((str(pick['game_id']),str(pick['player_id']),pick['key'],pick['line_from'],pick['line']))
            if not case or pick['direction']!=side or pick['reference_model']!=MODEL or pick['adj']!=case['point']:
                raise ValueError('Original selected leg does not bind to its exact source case')
            selected.append({'id':case['id'],'score':pick['score']})
        if full[side][:12]!=selected:
            raise ValueError('Replayed Top 12 differs from the original saved membership, order or score')
        expected[side]=selected
    return expected


def memberships(board,cases):
    results=[]
    ranked_by={name:ranked(cases,name) for name in ARMS}
    issued = original_picks(board,cases,ranked_by['full'])
    def store(policy, arm, selector, side, capacity, eligible, abstentions, members):
        results.append(dict(policy=policy,arm=arm,selector=selector,side=side,capacity=capacity,
                            eligible=eligible,abstentions=abstentions,members=members))
    for arm in ('original',*ARMS):
        pool=[c for c in cases if c['category'] in PICK_LIMITS and c['book'] and
              (arm!='original' or c['primary'])]
        for rule in (('margin',) if arm=='original' else ('strict','margin')):
            values=[((c['original_lean'] or 'abstain') if arm=='original' else c['arms'][arm][rule],c) for c in pool]
            eligible=sum(s is not None for s,_ in values)
            for side in SIDES:
                members=[{'id':c['id'],'score':c['arms']['full' if arm=='original' else arm]['scaled_score']}
                         for s,c in values if s==side]
                store('website-issued' if arm=='original' else 'lab-shadow',arm,'ordinary_'+rule,side,None,eligible,
                      sum(s=='abstain' for s,_ in values),members)
        for side in SIDES:
            ordering=issued[side] if arm=='original' else ranked_by[arm][side]
            eligible=len(ranked_by['full' if arm=='original' else arm][side])
            for capacity in (12,6):
                store('website-issued' if arm=='original' else 'lab-shadow',arm,'top12' if capacity==12 else 'first6',
                      side,capacity,eligible,0,ordering[:capacity])
    for side in SIDES:
        for capacity in (12,6):
            store('exact-probability-withheld','probability','top12' if capacity==12 else 'first6',side,capacity,
                  0,sum(c['book'] is not None for c in cases),[])
    return results


def build_packet(board, revision, registration):
    engine=board['execution_model']
    if engine['model']!=MODEL or engine['engine_sha256'].get('pull/build.py')!=registration['build_sha256'] or engine['engine_sha256'].get('pull/scoring.py')!=registration['scoring_sha256']:
        raise ValueError('Selector source changed; a new registered implementation is required')
    cases=compile_cases(board,revision)
    return {'schema':'private-exact-selection-packet-v1','board_revision':revision,
            'cases':cases,'lists':memberships(board,cases),'raw_original_lists':board['picks']}
