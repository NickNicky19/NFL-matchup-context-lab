"""Reopen missing identities and stat components into a retrospective, revision-bound overlay."""
import argparse
from collections import Counter, defaultdict
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sqlite3

from .environment_io import encoded, sealed
from .outcome_repairs_inputs import Evidence, FIELDS, play_evidence, unique, team, to_int
from .reproduce_inputs import Inputs, BOARD_REF, ROOT
from .reproduce_rates import observations, POSITION_CATEGORIES, EXPOSURES, numeric

# ESPN reports the unit and the component explicitly in each athlete line of its final game box.
ESPN_KEYS = {'receptions':'rec','receivingYards':'rec_yd','receivingTargets':'rec_tgt',
             'rushingAttempts':'rush_att','rushingYards':'rush_yd','passingYards':'pass_yd',
             'passingTouchdowns':'pass_td','interceptions':'pass_int'}


def espn_witness(data,event,gsis,obs,ev):
    header = data['header']
    game = header['competitions'][0]
    if (str(header['id'])!=event or game['status']['type']['state']!='post'
            or header['season']['year']!=2026 or header['season']['type']!=2
            or {team(c['team']['abbreviation']) for c in game['competitors']}!={team(obs.team),team(obs.opponent)}):
        raise ValueError('ESPN event, status or participants disagree')
    athlete = unique(r['espn_id'] for r in ev.by_gsis[gsis])
    result = {}
    for t in data['boxscore']['players']:
        if team(t['team']['abbreviation'])!=team(obs.team):
            continue
        for group in t['statistics']:
            if group['name'] not in ('receiving','rushing','passing'):
                continue
            for r in group['athletes']:
                if athlete != str(r['athlete']['id']):
                    continue
                for key,value in zip(group['keys'],r['stats'],strict=True):
                    if key=='completions/passingAttempts':
                        cmp_,att = value.split('/')
                        result.update(pass_cmp=int(cmp_),pass_att=int(att))
                    elif key in ESPN_KEYS:
                        result[ESPN_KEYS[key]] = to_int(value)
    return result


def conflict_rows(db):
    with sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True) as c:
        sql = """SELECT r.key_json,p.values_json,s.values_json
            FROM reconciliation r JOIN source_assertion p USING(cohort,key_json)
            JOIN source_assertion s USING(cohort,key_json)
            WHERE cohort='historical_native' AND disposition='field_conflict'
            AND p.side='primary' AND s.side='comparison' ORDER BY r.key_json"""
        return {(int(w),e,p,cat):[json.loads(a)['actual'],json.loads(b)['actual']]
                for key,a,b in c.execute(sql) for _,w,e,p,cat,_ in [json.loads(key)]}


def source_components(box,credits,snaps):
    """Supplement only linked literal numeric box fields reconciled to credited plays."""
    if box is None or credits is None or snaps is None or snaps<=0:
        return {}
    return {field:to_int(box[col]) for field,col in FIELDS.items()
            if to_int(box[col]) is not None and to_int(box[col])==credits[field]}


def historical_views(raw,ev,credits,conflicts):
    cohort_details, component_counts = [],Counter()
    corrected = {'six':{}, 'components':{}, 'target_sensitivity':{}}
    disagreements = Counter()
    verified_outcomes = {}
    seen_conflicts = set()
    for w,history in raw.items():
        batches = {k:[] for k in corrected}
        for row in history:
            key = (w,row.event,row.player)
            gsis,method = ev.binding(row.player)
            sr = ev.event(row)
            box = creds = snaps = None
            gid = None
            if gsis and sr:
                gid = sr['game_id']
                box = ev.box.get((gid,gsis,team(row.team),team(row.opponent)))
                creds = credits.get((gid,gsis,team(row.team)))
                snaps = ev.player_snap(gid,gsis,row.team,row.opponent)
            component_scope = {'rush_td','rec_td'}
            for cat in POSITION_CATEGORIES[row.position]:
                component_scope.update(({'rush_yd','rec_yd'} if cat=='rush_rec_yd' else {cat}))
                component_scope.update(EXPOSURES[cat][0].split('+'))
            additions = {f:v for f,v in source_components(box,creds,snaps).items() if f in component_scope
                         and method!='Board ESPN to GSIS'}
            disputed = {k[3]:v for k,v in conflicts.items() if k[:3]==key}
            external = {}
            differing = {f:v for f,v in additions.items() if numeric(row.stats.get(f)) and row.stats[f]!=v}
            if disputed or differing:
                ext = f'espn-box-{row.event}.json'
                if ext in ev.specs and gsis:
                    external = espn_witness(json.loads((ev.cache/ext).read_bytes()),row.event,gsis,row,ev)
            established = {f for f,v in disputed.items() if f in additions and v[1]==additions[f]==external.get(f)}
            seen_conflicts.update((*key,c) for c in established)
            alternative = {f:v for f,v in differing.items() if external.get(f)==v}
            six = {'off_snp':snaps} if established and row.stats.get('off_snp') is None else {}
            all_delta = {f:v for f,v in additions.items() if row.stats.get(f) is None}
            for f,v in additions.items():
                if numeric(row.stats.get(f)) and row.stats[f]!=v:
                    disagreements[f] += 1
            if additions and row.stats.get('off_snp') is None:
                all_delta['off_snp'] = snaps
            for f,v in all_delta.items():
                component_counts[f, 'zero' if v==0 else 'nonzero'] += 1
            if additions:
                direct = dict(additions)
                if 'rush_yd' in direct and 'rec_yd' in direct:
                    direct['rush_rec_yd'] = direct['rush_yd'] + direct['rec_yd']
                for cat,val in direct.items():
                    if cat in POSITION_CATEGORIES[row.position]:
                        verified_outcomes[*key,cat] = val
            if all_delta or disputed or differing:
                cohort_details.append(dict(week=w,event=row.event,player=row.player,gsis_id=gsis,
                    game_id=gid,player_id_method=method,team=row.team,opponent=row.opponent,
                    positive_offensive_snaps=snaps,disputed_source_assertions=disputed,
                    independently_confirmed=sorted(established),verified_box_fields={f:external[f] for f in established},
                    added=all_delta,alternative_values=alternative,
                    differing_source_counts=differing,espn_for_differing={f:external.get(f) for f in differing},original={f:row.stats.get(f) for f in set(all_delta)|set(disputed)|set(differing)},
                    claim='Later retained and cross-checked; historical availability unknown'))
            for name,delta in [('six',six),('components',all_delta),('target_sensitivity',{**all_delta,**alternative})]:
                batches[name].append(replace(row,stats={**row.stats,**delta}) if delta else row)
        for name in batches:
            corrected[name][w] = batches[name]
    return corrected,cohort_details,verified_outcomes,{
        'source_conflicts':len(conflicts),'corroborated_conflict_cells':len(seen_conflicts),
        'unresolved_conflict_cells':len(conflicts.keys()-seen_conflicts),
        'six_player_game_witnesses':sum(bool(d['independently_confirmed']) for d in cohort_details),
        'component_additions':{k:dict((s,component_counts[k,s]) for s in ('zero','nonzero'))
                               for k in sorted({k for k,_ in component_counts})},
        'existing_nonmissing_value_disagreements_preserved':dict(disagreements),
        'existing_differing_values_corroborated_by_final_box':sum(r['espn_for_differing'][f]==r['original'][f] for r in cohort_details for f in r['differing_source_counts']),
        'different_values_corroborated_by_final_box':sum(len(r['alternative_values']) for r in cohort_details),
        'compatible_later_outcome_keys':len(verified_outcomes)}


def peer_checks(ev,path):
    baseline = json.loads((ROOT/'reports/peer-event-crosswalk.json').read_bytes())
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest()!=baseline['comparison_detail_sha256']:
        raise ValueError('Prior peer crosswalk SHA-256 mismatch')
    summary = defaultdict(Counter)
    cases = []
    for r in json.loads(data):
        gsis,method = ev.binding(r['player_id'])
        box = ev.box.get((r['candidate_game'],gsis,team(r['team']),team(r['opponent']))) if gsis else None
        cols = ('rushing_yards','receiving_yards') if r['category']=='rush_rec_yd' else (FIELDS[r['category']],)
        val = None
        if box and all(to_int(box[c]) is not None for c in cols):
            val = sum(to_int(box[c]) for c in cols)
        ok = val is not None and val==float(r['recorded_actual'])
        old = r['box_state']
        s = summary['missing_event' if r['native_event'] is None else 'explicit_event']
        s['peer_stat_cells'] += 1
        s['id_recovered'] += int(not r['gsis'] and gsis and ok or 0)
        s['confirmed_numeric_value'] += int(ok)
        s['old_missing_or_conflicting_id'] += int(r['gsis'] is None)
        s['unresolved_id'] += int(gsis is None)
        s['role_conflicts_retained'] += int(old=='Role differs')
        if old!='Statistic agrees':
            cases.append(dict(player=r['player_id'],week=r['week'],event=r['candidate_espn'],category=r['category'],
                              source_gsis=r['gsis'],checked_gsis=gsis,method=method,old_status=old,
                              exact_statistic_agrees=ok,native_event=r['native_event']))
    return cases,dict(summary)


def anonymous_summary(details):
    return dict(weekly_rows=len(details),seasons=len({r['season'] for r in details}),
                multiple_games_in_blank_gsis_group=sum(r['distinct_source_games']>1 for r in details),
                multiple_penalty_credit_games=sum(r['penalty_credit_games']>1 for r in details),
                exact_penalty_counts_and_yards=sum(r['penalty_count_matches'] and r['penalty_yards_match'] for r in details),
                with_display_name=sum(r['has_display_name'] for r in details),
                with_short_name=sum(r['has_short_name'] for r in details),
                with_nonzero_target_component=sum(r['target_category_nonzero'] for r in details),
                qualified_player_assignments=0,
                scope='Source groups by season/week/GSIS ID and takes the first game and team per group.')


def run(args):
    from .outcome_repairs_impact import impact, website
    inputs = Inputs(args.inputs)
    board = inputs.read(BOARD_REF,'week.json')
    raw = {w:observations(inputs.read(BOARD_REF,f'2026_w{w:02}.json'),2026,w) for w in range(1,13)}
    ev = Evidence(args.environment,args.identity,args.cache,board,args.fetch)
    credits,anon = play_evidence(ev)
    conflicts = conflict_rows(args.workbooks)
    arms,decisions,verified,baseline = historical_views(raw,ev,credits,conflicts)
    peer_cases,peers = peer_checks(ev,args.peer_rows)
    args.private.mkdir(parents=True,exist_ok=True)
    if args.private.resolve().is_relative_to(ROOT):
        raise ValueError('Keep the adjudication rows outside the public repository')
    for name,data in [('stat-overlay',decisions),('peer-bindings',peer_cases),('anonymous-groups',anon)]:
        sealed(args.private/(name+'.json'),encoded(data))
    from .outcome_repairs_store import store
    store(args.private/'repairs.sqlite3',ev,inputs,decisions,anon,peer_cases)
    impact_rows, totals, player_audit = impact(inputs,raw,arms,board,verified,args.tickets,ev,credits,args.workbooks,args.private)
    sealed(args.private/'player-game-impacts.json',encoded(player_audit))
    dra = None
    # Derive Dart's stable provider ID from the roster's independently identified ESPN athlete.
    for r in raw[2]:
        if r.event=='401872947' and unique(v['espn_id'] for v in ev.by_gsis[ev.binding(r.player)[0]])=='4689114':
            dra = r
            break
    if dra is None:
        raise ValueError('Documented early-exit case has no exact roster identity')
    gid=ev.event(dra)['game_id']
    gsis=ev.binding(dra.player)[0]
    obs=espn_witness(json.loads((ev.cache/'espn-box-401872947.json').read_bytes()),dra.event,gsis,dra,ev)
    def product_fields(hist):
        summary=Counter()
        for batch in hist.values():
            for row in batch:
                summary['player_games'] += 1
                if all(numeric(row.stats.get(f)) for f in board['scoring']):
                    summary['all_chart_weights_have_literal_components'] += 1
                if all(numeric(row.stats.get(f)) for f in ('rec_td','rush_td')):
                    summary['both_offensive_td_components_known'] += 1
                if any(numeric(row.stats.get(f)) and row.stats[f]>0 for f in ('rec_td','rush_td')):
                    summary['positive_rushing_or_receiving_td_evidence'] += 1
        return {k:summary[k] for k in ('player_games','both_offensive_td_components_known',
           'positive_rushing_or_receiving_td_evidence','all_chart_weights_have_literal_components')}
    from .outcome_repairs_checks import participation
    result=dict(participation_evidence=participation(ev,dra),product_contracts=dict(original=product_fields(raw),components=product_fields(arms['components']),
        chart_component_weights=board['scoring'],chart_settlement='Unqualified',
        anytime_td='Observed rush/receiving TD components only. Action and exact eligible TD types require venue rules.'),
        study='retrospective-source-adjudication-v1',participation=baseline,peer_identities=peers,
                anonymous_groups=anonymous_summary(anon),paired_impact=impact_rows,panel_controls=totals,
                injury_shortened=dict(event=dra.event,player='Jaxson Dart',week=2,offensive_snaps=ev.player_snap(gid,gsis,dra.team,dra.opponent),
                                      confirmed_passing_attempts=obs['pass_att'],confirmed_passing_yards=obs['pass_yd'],
                                      confirmed_completions=obs['pass_cmp'],classification='Officially documented early exit; actual preserved'),
                input_registry_sha256={n:hashlib.sha256((ROOT/'registry'/n).read_bytes()).hexdigest() for n in ('repair-inputs.json','repair-ticket-inputs.json')},
                private_artifact_sha256={name:hashlib.sha256((args.private/name).read_bytes()).hexdigest()
                    for name in ('stat-overlay.json','peer-bindings.json','anonymous-groups.json','player-game-impacts.json',
                                 'later-participation-grading.json','repairs.sqlite3')},
                status='Retrospective development research; no frozen forecasts rewritten')
    args.report.write_text(json.dumps(result,indent=2,sort_keys=True,allow_nan=False)+'\n')
    if args.site:
        website(result,args.site)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for flag in ('inputs','environment','identity','cache','workbooks','peer-rows','private','report'):
        p.add_argument('--'+flag,type=Path,required=True)
    p.add_argument('--tickets',type=Path,required=True,help='Reviewed original Top Picks artifact')
    p.add_argument('--site',type=Path)
    p.add_argument('--fetch',action='store_true')
    result = run(p.parse_args())
    print(json.dumps({k:result[k] for k in ('anonymous_groups','peer_identities','panel_controls')},indent=2))


if __name__=='__main__':
    main()
