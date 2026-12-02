"""Crosswalk shared statistical summaries. Definitions differing in scope keep separate identities."""
import re

from .migrate_sources import read_rows, row_projection, prior_revision


def compare_aggregates(db, comp, role, season, board):
    primary = role=='primary'
    side = 'primary' if primary else 'comparison'
    week = next(iter(read_rows(db,role,'Current players' if primary else 'Current Players')))['Week']
    for r in read_rows(db,role,'Coverage'):
        fields = (['Games','Saved factor rows','Observed weather games','Exploratory rate factors (research tab)',
                   'Ranked team-category groups'] if primary else ['Scheduled games','Saved factors','Observed weather games',
                                                                  'Shadow support rows','Ranked defense groups'])
        vals = row_projection(r,fields,['games','saved_factors','observed_weather','rate_support','ranked_defenses'])
        comp.add('weekly_coverage',side,r,(season,r['Week']),vals)
    title = 'Category status' if primary else 'Category Coverage'
    for r in read_rows(db,role,title):
        if not primary and r['Week']!=week:
            continue
        field = 'Numerical factors' if primary else 'Current published numerical count'
        comp.add('category_current',side,r,(season,week,r['Category'],board),{'numeric_forecasts':r[field]},revision=board)
    title = 'Team context splits' if primary else 'Team Context Splits'
    for r in read_rows(db,role,title):
        fields = (['Games','Points for/game','Points allowed/game','Offense rank (≥3)','Defense rank (≥3)']
                  if primary else ['Games','Points scored/game','Points allowed/game','Offense rank (PF/game)',
                                   'Defense rank (PA/game)'])
        if primary:
            as_of = r['As-of week']
        else:
            cut = re.match('W1[–-]([0-9]+) observed outcomes',r['Interpretation'] or '')
            as_of = int(cut[1])+1 if cut else None
        key = (season,as_of,r['Team'],r['Condition split' if primary else 'Condition'])
        comp.add('situational_splits',side,r,key,row_projection(r,fields,['games','pf','pa','off_rank','def_rank']),
                 revision=None if primary else r['Schedule blob'])

    # Only these four measurements have aligned definitions across the two reports.
    env = {
        'Wind 15+ mph vs 0–7 mph':'wind_15plus_vs_0to7_combined_points',
        'Historical wind':'wind_15plus_vs_0to7_combined_points',
        'Dome/closed vs outdoors source code':'dome_closed_vs_outdoors_combined_points',
        'Historical roof code':'dome_closed_vs_outdoors_combined_points',
        'Home advantage, reverse fixtures':'reverse_fixture_home_margin',
        'Home advantage':'reverse_fixture_home_margin',
        'Within-team home minus away scoring':'within_team_home_away_scoring',
        'Within-team home scoring':'within_team_home_away_scoring',
    }
    for r in read_rows(db,role,'Environment evidence' if primary else 'Environment Evidence'):
        label = r['Comparison' if primary else 'Topic']
        key = (r['Seasons' if primary else 'Period'],env.get(label,role+'/'+label))
        fields = ['Observed difference','95% lower','95% upper'] if primary else [
            'Observed difference','Low interval','High interval']
        comp.add('environment_studies',side,r,key,row_projection(r,fields,['difference','lo','hi']))

    if primary:
        for r in read_rows(db,role,'Reviewed strength'):
            revision = prior_revision(r['Source'])
            label = r['Category / product']
            scope = 'W9–12 strict-v2'
            if r['Scope']=='W9–12 provider pairs':
                vals = row_projection(r,['Known cases','None MAE','Half MAE','Full MAE'],
                                      ['matched','none_mae','half_mae','full_mae'])
                comp.add('reviewed_ablation',side,r,(season,scope,label,revision),vals,revision=revision)
            else:
                product = {'Top 12 Overs':'Top 12 Over','Top 12 Unders':'Top 12 Under',
                           'First-six Unders':'First-six Under'}.get(label)
                for strength in ('None','Half','Full'):
                    score = re.fullmatch(r'([0-9]+)/([0-9]+)', r[f'{strength} W/decided'] or '')
                    if score and product:
                        vals = {'wins':int(score[1]),'decided':int(score[2])}
                        comp.add('selection_controls',side,r,(season,scope,product,strength,revision),vals,revision=revision)
    else:
        review = next((r['Source'] for r in read_rows(db,role,'Sources and Rules')
                       if r['Topic']=='Provider strength review'),None)
        revision = prior_revision(review)
        for r in read_rows(db,role,'Model Validation'):
            if (r['Study']=='B-reviewed historical provider' and r['Week / scope']=='W9,10,11,12'
                    and r['Candidate version']=='sleeper-matchup-classic-presence-strict-v2'):
                vals = row_projection(r,['Matched known outcomes','MAE no adjustment','MAE half','MAE full'],
                                      ['matched','none_mae','half_mae','full_mae'])
                comp.add('reviewed_ablation',side,r,(season,'W9–12 strict-v2',r['Category'],revision),vals,
                         revision=revision,model=r['Candidate version'])
        for r in read_rows(db,role,'Top Picks Evidence'):
            # The linked independent report identifies these first six as the Under lists.
            product = 'First-six Under' if r['Product']=='First-six all-hit weeks' else r['Product']
            rev = prior_revision(r['Source'])
            vals = {'wins':r['Wins'],'decided':r['Wins']+r['Losses']}
            comp.add('selection_controls',side,r,(season,r['Scope'],product,r['Strength'],rev),vals,revision=rev)
