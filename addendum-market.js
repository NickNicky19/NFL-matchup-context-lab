// Public aggregates only. Exact quotes and case-level capsules are owner evidence.
export const additionalColumns = {
  grade_editions: ['week','arm','selector','side','selected','wins','losses','dnp','pending','unknown','prior_wins','prior_losses','prior_unknown','venue_unknown'],
  frozen_outcomes: ['edition','study','mode','method','arm','selector','comparator','side','requested','filled','selected','wins','losses','push','dnp','pending','unknown','unfilled','all_hit'],
  frozen_metrics: ['edition','study','method','arm','category','mask','eligible','known','paired','mae','rmse','bias','binary_brier','log_loss','dnp','pending','unknown'],
  historical_sides: ['mask','offers','side','requested','raw_filled','raw_wins','raw_losses','raw_dnp','raw_unknown','website_filled','website_wins','website_losses','website_dnp','website_unknown'],
  frozen_windows: ['category','clock','player_length','defense_family','defense_length','supported','scored','support_games','over_wins','over_losses','under_wins','under_losses','binary_brier','log_loss','zero_mass'],
  issued_arms: ['method','stage','side','eligible','requested','filled','wins','losses','push','dnp','unknown','wins_per_slot'],
  website_closeout: ['edition','method','stage','side','category','requested','filled','wins','losses','push','dnp','unknown','mae'],
  sleeper_closeout: ['edition','study','method','stage','side','category','requested','filled','wins','losses','push','dnp','unknown','unfilled'],
  game_closeout: ['scope','week','stage','filled','wins','losses','tie','push','decided','hit_rate','brier','market_favorite_wins','issue_provenance','line_provenance'],
  punts_closeout: ['stage','method','games','cases','mean_expected','mean_actual','mae','above','below','equal','dnp','unknown'],
  issue_closeout: ['week','method','status','origin','eligible','issued','witness','next_action'],
  fit_points: ['period','mask','method','eligible','available','cases','fallback','games','weeks','mae','rmse','bias'],
  fit_probabilities: ['period','mask','weighting','method','eligible','issued','graded','athlete_game_units','games','weeks','binary_brier','log_loss','auc','bias'],
  fit_effects: ['period','mask','weighting','metric','method','reference','cases','delta','game_low','game_high','week_low','week_high'],
  fit_selections: ['period','frame','category','comparison','method','side','requested','filled','wins','losses','dnp','unknown','unfilled','correct_per_slot','all_hit'],
  fit_reliability: ['period','mask','weighting','method','bin','cases','mean_probability','observed_over'],
  current_punts: ['rank','team','opponent','kickoff_america_chicago','expected','offense_mean','offense_known','offense_games','forced_mean','defense_known','defense_games','history_first_week','history_last_week','observed_utc'],
  current_grades: ['study','stage','category','method','side','eligible','supported','requested','filled','decided','wins','losses','dnp','push','unknown','unfilled','games','weeks'],

  future_board: ['study','venue','status','season','week','issued_at','method','challenger','side','eligible','requested','filled','graded','wins','losses','unknown','games','evidence'],
  maximum_probability: ['category','mask','method','eligible','matched','events','games','weeks','athletes','binary_brier','log_loss','binary_auc'],
  maximum_ranking: ['category','book','mask','stage','method','side','requested','filled','wins','losses','push','dnp','unknown','unfilled','wins_per_slot','all_six'],
  maximum_effects: ['category','mask','endpoint','method','challenger','reference','matched','delta','game_low','game_high','week_low','week_high'],
  punt_errors: ['season','method','known','games','weeks','mae','rmse','bias'],
  punt_effects: ['season','metric','method','reference','cases','games','weeks','estimate','game_low','game_high','week_low','week_high'],
  punt_matchups: ['season','offensive_group','defensive_group','cases','games','weeks','mean_actual','offense_defense_mixture','residual','game_low','game_high','week_low','week_high'],
  archive_coverage: ['archive','season','week','venue','category','period','stage','raw_rows','observations','distinct_terms','athletes','games','supported_sides'],
  archive_contracts: ['category','role','period','contract','market_evidence','next_evidence'],
  archive_scores: ['archive','venue','frame','category','role','method','mask','stage','eligible','issued','graded','known','unknown','binary_brier','log_loss','binary_auc','mae','rmse','bias','games','athletes','history_weeks'],
  archive_selections: ['archive','venue','frame','category','comparison','method','side','requested','filled','wins','losses','push','dnp','unknown','unfilled','correct_per_slot','decided_accuracy','all_hit','completely_graded','games','history_weeks'],
  archive_effects: ['archive','venue','frame','stage','category','side','challenger','reference','mask','matched','games','athletes','delta','game_low','game_high','week_low','week_high','history_weeks'],
  archive_forward: ['season','week','method','stage','status','eligible','targets','issued','requested','graded','athletes','games','witnessed_weeks'],
  archive_sports: ['sport','period','market_evidence','next_evidence'],
  additional_products: ['season','week','target','position','eligible','known','undefined','incomplete','missing','games','opportunities','value_sum','partial_signed_sum','zeros','negatives'],
  additional_personal_history: ['source_scope','cohort','target','period','status','grade_state','source_records','eligible','exact_terms','game_bound','supported_sides_verified','venue_settled','known','unknown','observed_at','prospective_issues_created'],
  additional_personal_scores: ['evidence_class','target','method','cohort','objective','n','over','under','push','unknown','brier','log_loss','log_loss_state','accuracy','distinct_players','games'],
  additional_licensed: ['category','source_records','observations','standard','same_instant_pairs','player_game_categories','distinct_player_games','athletes','games','venue_settled','observed_at'],
  additional_recovered_support: ['frame','week','category','variant','side','reason','n','eligible','over','under','push','dnp','unknown','games','athletes'],
  additional_recovered_probability: ['frame','category','variant','side','method','eligible','issued','graded','binary_graded','brier_binary','brier_multiclass','log_loss','auc','mean_more','actual_more','games','weeks'],
  additional_recovered_selection: ['frame','comparison','category','variant','method','side','requested','filled','wins','losses','push','dnp','unknown','unfilled','correct_per_slot','decided_accuracy','all_hit'],
  additional_recovered_effects: ['frame','objective','category','method','reference','side','matched','requested','games','weeks','delta','game_low','game_high','week_low','week_high'],
  additional_amendment: ['edition','stage','frame','category','variant','method','comparison','side','graded','brier_binary','brier_multiclass','log_loss','wins','requested','correct_per_slot','membership_changed','changed_integer_laws','unchanged_nonintegers'],
  additional_coherence: ['edition','frame','category','method','distinct_adjacent_thresholds','reversals','subjects','status'],
  additional_recovered_reliability: ['frame','category','variant','method','bin','graded','predicted_more','actual_more'],
  additional_lines: ['source_scope','season','week','target','venue','period','source_records','exact_terms','witnessed_terms','recovered_terms','partial_terms','matched_points','matched_laws','statistical_more','statistical_less','statistical_tie','statistical_dnp','statistical_unknown','venue_settled'],
  additional_capture: ['season','week','venue','source_records','eligible','qualified_venue_terms','generated_at','observed_at','status'],
  additional_registry: ['target','position','role','eligible','witnessed_terms','source_scope','contract','line_status','forecast_status','action_status','status'],
  additional_rules: ['topic','status','finding','source'],
  additional_scoring: ['season','product','player_games','players','games','complete','partial','known_zero_scores','partially_bounded','rule_id','settled'],
  additional_components: ['season','product','component','eligible','missing_components_count'],
  additional_style: ['season','team','target','team_games','offense_expected','analog_expected','observed','observed_departure','forecast_departure','mean_donors'],
  additional_efficiency: ['season','down','distance','clock','field','score_group','play_type','plays','epa_count','epa_per_play'],
  additional_frozen: ['season','week','issued_at','target','position','method','eligible','supported','status'],
  additional_team_errors: ['season','target','method','n','games','weeks','mae','rmse','bias','supported_analog','mean_donors','difference','week_low','week_high'],
  additional_player_results: ['stage','target','category','mask','policy','method','side','eligible','matched','qualified','games','brier','mae','wins','losses','dnp','push','unknown','unfilled','filled','requested','correct_per_slot','difference'],
};
export const additionalFilters = ['arm','selector','clock','player_length','defense_length','comparator','edition','capacity','period','split','weighting','mode','study','book','endpoint','offensive_group','defensive_group','metric','archive','sport','mask','season','week','target','category','position','product','team','role','source_scope',
  'venue','period','frame','variant','comparison','stage','method','model','reference','side','rule_id','component','status'];

export function addendumLinks(name, active, route, link) {
  if (name !== 'offers' && active.pack !== 'section81a') return '';
  const shortcuts = [
    ['Current offers and grades','offers','future_board'],
    ['Longest-play probabilities','offers','maximum_probability'],
    ['First-six longest plays','offers','maximum_ranking'],
    ['Team punt matchups','offers','punt_matchups'],
    ['Archive coverage','offers','archive_coverage'],
    ['NFL market contracts','offers','archive_contracts'],
    ['More and Less results','offers','archive_selections'],
    ['Matched archive scores','offers','archive_effects'],
    ['Prospective evidence','offers','archive_forward'],
    ['Credited prop history','offers','additional_products'],
    ['Recovered PrizePicks lines','offers','additional_licensed'],
    ['Archived selection results','offers','additional_recovered_selection'],
    ['Integer-line sensitivity','offers','additional_amendment'],
    ['Personal expanded prop lines','offers','additional_personal_history'],
    ['Other sources and editorial quotes','offers','additional_lines'],
    ['Platform rules','offers','additional_rules'],
    ['Latest source coverage','offers','additional_capture'],
    ['Fantasy scoring','offers','additional_scoring'],
    ['Frozen statistical forecasts','offers','additional_frozen'],
    ['Offensive tendencies','offense','additional_style'],
    ['Per-play efficiency','offense','team_play_efficiency'],
    ['Pregame comparisons','leaderboard','additional_player_results'],
  ];
  return '<nav class="note-links" aria-label="Market and playcalling evidence">'+shortcuts.map(
    ([title,page,dataset])=>link(route(page,{dataset}),title,'btn small')).join('')+'</nav>';
}

const fixedThresholdViews = new Set([
  'window_expanded', 'window_expanded_scores', 'history_football_grid', 'workload_thresholds',
  'prospective_statistical_controls', 'prospective_threshold_grades', 'reception_threshold_players',
  'reception_threshold_teams', 'expanded_fixed_results', 'expanded_matched_effects', 'expanded_frozen_controls',
]);

export function offerEvidenceNote(dataset, route, link) {
  if (['selection_grades','website_closeout','grade_editions','issue_closeout','current_grades','frozen_outcomes','frozen_metrics','historical_sides','frozen_windows','balanced_policy','pick_confirmation'].includes(dataset.id)) {
    return '<nav class="note-links" aria-label="December 14 audit">'+[
      ['Compare grade editions','grade_editions'],['Frozen Week 14 lists','frozen_outcomes'],
      ['Forecast scores','frozen_metrics'],['Over and Under records','historical_sides'],['History windows','frozen_windows']
    ].map(([label,id])=>link(route('leaderboard',{dataset:id}),label,'btn small')).join('')+'</nav>';
  }
  if (dataset.pack === 'section82') {
    return '<p class="scope-note" data-offer-evidence>Historical sportsbook, fantasy-platform and independent publisher records retain their original source. Prices, statistical grades and native settlement have separate evidence. <a href="https://prizepicksapi.com/?ref=attribution">Data by PrizePicks API</a> · <a href="https://theoddsgap.com/data">The Odds Gap</a> · <a href="https://huggingface.co/datasets/propline/graded-player-props-sample">PropLine archive</a> · <a href="https://endzoneapi.com/data/player-props">EndzoneAPI</a></p>';
  }
  let text = '';
  if (fixedThresholdViews.has(dataset.id)) {
    text = 'These are statistical targets. Where a fixed threshold is used, an Over or Under counts production relative to that research threshold. A PrizePicks selection needs a separately observed offer for the same player, game and market.';
  } else if (['offers','probability_research'].includes(dataset.id)) {
    text = 'Read each source label separately. DraftKings and Sleeper terms belong to their respective venues. Website House is an internal reference. Fixed research thresholds have no corresponding external line by definition. A PrizePicks board observation requires its own venue evidence.';
  } else if (['probability_audit','review35'].includes(dataset.pack) && /h1_/.test(dataset.id)) {
    text = 'Historical H1 grades use the saved statistical terms at their registered horizon. A graded side here does not establish a PrizePicks offer, game-time price or venue settlement.';
  }
  return text ? '<p class="scope-note" data-offer-evidence>'+text+' '+
    link(route('offers',{dataset:'additional_licensed'}),'Inspect historical offer evidence','text-link')+'</p>' : '';
}
