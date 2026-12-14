import {additionalColumns} from './addendum-market.js';
import {incrementalColumns} from './incremental-research.js';
import {balancedColumns} from './balanced-selection.js';
import {pickColumns} from './selection-research.js';
import {extendedTables} from './history-grid.js';
// The section IDs are stable hash routes. One section can compare several source products.
export const groups = [
  {name: 'Players', icon: 'players', pages: ['players', 'profiles', 'factors', 'comparables', 'workload']},
  {name: 'Teams', icon: 'shield', pages: ['rankings', 'defense', 'offense', 'splits']},
  {name: 'Game context', icon: 'stadium', pages: ['injuries', 'weather', 'offers']},
  {name: 'Evaluation', icon: 'chart', pages: ['history-length', 'leaderboard', 'adjustments', 'accuracy', 'picks', 'experiments']},
  {name: 'Operations', icon: 'database', pages: ['sources', 'coverage', 'status']},
];

export const sections = {
  rankings: ['Rush, reception & period rankings', ['rush_five_teams','rush_five_players','reception_long_teams','reception_long_players','reception_threshold_teams','reception_threshold_players','period_qb_pass_yards','period_rb_rush_yards','period_team_pass_yards','period_team_rush_yards','period_qb_player_yards','period_rb_player_yards','sequence_coverage','ranking_updates'], 'Compare observed player and team production in completed regular-season games. Switch between offense and defense, individual player sequences, and whole-team game records.'],
  'history-length': ['History length, recency & matchup selection', ['window_leaders',...extendedTables,'window_bands','window_points','window_scores','window_confidence','window_paired','window_support','window_forecasts','window_ranked','window_portfolios','window_portfolio_pairs','window_expanded','window_expanded_scores','window_qualification'], 'Compare historical windows within one target, forecast origin, eligibility rule and selection capacity. Follow each result to its source, graded cases and uncertainty.'],
  leaderboard: ['Scientific leaderboard', ['leader_points','leader_distributions','leader_ordinary','leader_selections','leader_confidence','leader_tickets','leader_qualifications',...Object.keys(incrementalColumns),...Object.keys(balancedColumns),...Object.keys(pickColumns),'additional_player_results','additional_team_errors','archive_scores','archive_selections','archive_effects','archive_forward','fit_points','fit_probabilities','fit_effects','fit_selections','fit_reliability','grade_editions','frozen_outcomes','frozen_metrics','historical_sides','frozen_windows','website_closeout','issued_arms','sleeper_closeout','game_closeout','punts_closeout','issue_closeout','current_punts','current_grades','future_board','maximum_probability','maximum_ranking','maximum_effects','punt_errors','punt_effects','punt_matchups'], 'Compare methods on one forecast objective, source, evaluation window and grade edition. Ranks apply within the selected eligibility rules and capacity.'],
  players: ['Player matchups', ['players', 'live_factors', 'td_events'], 'Explore numerical forecasts by player, opponent, position and statistical category.'],
  profiles: ['Player profiles', ['history','period_qb_player_yards','period_rb_player_yards','rush_five_players','reception_long_players','reception_threshold_players', 'expanded_player_stats', 'period_players', 'prospective_player_periods', 'coherent_player_opportunities', 'players', 'live_factors', 'td_events', 'factors', 'rate_factors', 'factor_support', 'workload', 'comparables', 'oar_comparables', 'frozen_selection_members', 'outcome_repairs'], 'Trace a player’s retained appearances, forecasts, workload and matchup evidence.'],
  factors: ['Historical factors', ['factors', 'classic_bounds', 'factor_size_errors', 'live_factors', 'rate_factors', 'factor_support', 'player_factor_audit'], 'Inspect saved factors and later experimental calculations with their original attribution.'],
  comparables: ['Comparable players', ['comparables', 'role_peer_results', 'oar_comparables', 'player_factor_audit', 'individual_rushing', 'individual_passing'], 'Inspect peer games, player rushing and receiving tendencies, workload denominators and support.'],
  workload: ['Workload & opportunity', ['workload', 'opportunity_laws', 'dependence_yards', 'integrity_provider_scores', 'coherent_player_opportunities', 'workload_history', 'workload_experiments', 'workload_role_sensitivity', 'workload_provider_comparison', 'workload_snap_study', 'workload_snap_weekly', 'workload_snap_provider', 'external_workload', 'external_charting', 'prospective_statistical_controls', 'prospective_threshold_grades'], 'Inspect observed opportunity, participation and role-specific rates. An injury-shortened appearance retains its actual outcome.'],
  defense: ['Defensive rankings', ['defense_rank_comparison','period_qb_pass_yards','period_rb_rush_yards','period_team_pass_yards','period_team_rush_yards','rush_five_teams','reception_long_teams','reception_threshold_teams', 'defensive_rank_support', 'integrity_game_groups', 'period_defense', 'defense', 'adjusted_defense', 'current_peer_reference', 'run_directions', 'pass_directions', 'team_play_efficiency', 'team_scheme', 'past_coverage', 'workload_experiments', 'workload_weekly'], 'Rank 1 means less production allowed within the selected week, position and category. Interceptions reverse direction: more interceptions mean greater pressure on the passer.'],
  offense: ['Offensive rankings', ['offense','period_qb_pass_yards','period_rb_rush_yards','period_team_pass_yards','period_team_rush_yards','rush_five_teams','reception_long_teams','reception_threshold_teams', 'prospective_play_distributions', 'coherent_player_opportunities', 'special_team_games', 'period_defense', 'team_play_efficiency', 'run_directions', 'pass_directions', 'team_scheme','additional_style','additional_efficiency','additional_team_errors'], 'Inspect team offensive production and the scoring context of each ranking.'],
  splits: ['Team context splits', ['splits', 'context_splits'], 'Explore home, away and environmental splits with the games and denominators behind them.'],
  injuries: ['Injuries & personnel', ['injuries', 'injury_revisions', 'prior_line_stability', 'personnel', 'personnel_reports', 'external_depth', 'external_injury_clocks', 'website_capture_personnel'], 'Inspect reported availability and personnel evidence with its source and observation time.'],
  weather: ['Weather & stadiums', ['weather_live', 'games', 'environment', 'weather_review', 'weather_hourly', 'weather_grid', 'weather_forecasts', 'station_observations', 'environment_results', 'event_identity', 'external_weather', 'external_venue_audit', 'external_weather_summary', 'external_weather_archive', 'website_context_origins', 'website_capture_venues', 'website_capture_sources'], 'Review venue exposure, roof evidence and the timing of forecasts and observed weather.'],
  offers: ['Offers & probabilities', ['offers', 'corrected_probability_scores', 'corrected_confidence', 'halves_probability_results', 'tactical_laws', 'tactical_reliability', 'probability_research', 'td_events', 'law_eligibility', 'probability_baselines', 'reliability', 'calibration_comparison', 'h1_scores', 'h1_grade_diagnostics', 'h1_confidence_thresholds', 'h1_calibration', 'h1_strata', 'h1_confidence', 'native_horizons', 'workload_thresholds', 'workload_reliability', 'reviewed_h1_panels', 'reviewed_h1_reliability', 'reviewed_h2_scales', 'prospective_statistical_controls', 'prospective_threshold_grades',...Object.keys(additionalColumns)], 'Inspect exact-offer coverage and qualification for Over, Under, push and action probabilities.'],
  adjustments: ['Adjustment comparison', ['adjustment_comparison', 'support_decision_bounds', 'support_issue'], 'Compare no, half and full Classic adjustments within the same source and forecast origin.'],
  accuracy: ['Historical accuracy', ['accuracy', 'corrected_probability_scores', 'factor_size_errors', 'joint_play_grades', 'play_distribution_results', 'volume_player_results', 'halves_probability_results', 'rank_magnitude_results', 'role_peer_results', 'tactical_points', 'tactical_laws', 'weekly_stability', 'ordinary_sides', 'forward_grading', 'weekly_play_evaluation', 'expanded_fixed_results', 'integrity_provider_scores', 'expanded_matched_effects', 'law_validation', 'probability_baselines', 'reliability', 'calibration_comparison', 'h1_paired', 'h1_scores', 'workload_weekly', 'origin_verification', 'reviewed_h1_panels', 'reviewed_h1_reliability', 'reviewed_h2_scales', 'prospective_statistical_controls', 'prospective_threshold_grades'], 'Inspect error and coverage on matched, graded cohorts. Development-exposed results remain retrospective.'],
  picks: ['Top Picks performance', ['top_picks', 'corrected_statistical_selections', 'tactical_capacity', 'ordinary_sides', 'frozen_selection_members', 'selection_grades', 'grade_editions', 'frozen_outcomes', 'selection_coverage', 'selection_capacity', 'h1_preserved_under_orders', 'h1_capacity_editions', 'selection_members', 'selection_mechanisms', 'selection_differences', 'fixed_mask_ablation', 'ticket_results', 'first_six_benchmark_scores', 'first_six_benchmarks', 'repair_tickets', 'reviewed_selected_reliability'], 'Review ranked selections, unresolved outcomes and whole-ticket results by side, week and adjustment.'],
  experiments: ['Model experiments', ['experiments', 'weekly_play_targets', 'expanded_frozen_controls','weekly_stability', 'probability_research', 'law_eligibility', 'law_validation', 'calibration_comparison', 'forward_grading', 'workload_provider_comparison', 'workload_thresholds', 'h1_paired', 'selection_mechanisms', 'reviewed_h1_panels', 'reviewed_h2_scales', 'prospective_statistical_controls', 'prospective_threshold_grades'], 'Inspect registered models, evaluation cohorts, admission status and unresolved scientific questions.'],
  sources: ['Sources & methodology', ['sources', 'external_sources', 'context_field_qualification', 'origin_verification', 'outcome_revisions', 'reviewed_delivery_inputs', 'website_capture_members', 'website_capture_sources', 'field_matrix', 'target_contracts', 'expanded_target_stages'], 'Follow versioned source evidence, contract definitions and publication boundaries.'],
  coverage: ['Coverage & quality', ['coverage','sequence_coverage','ranking_updates', 'defensive_rank_support', 'event_identity', 'weather_status', 'external_coverage', 'external_live_coverage', 'repair_impact', 'workload_coverage', 'outcome_repairs', 'source_freshness', 'website_capture_venues', 'website_capture_personnel', 'reviewed_h1_panels'], 'Inspect matched, missing and unsupported evidence in each published research release.'],
  status: ['Refresh history', ['refreshes','ranking_updates', 'source_freshness', 'weekly_play_issue_status', 'origin_verification', 'outcome_revisions', 'selection_coverage', 'weather_status'], 'Inspect source issuance, collection and publication checks for the retained release.'],
  team: ['Team profile', ['defense', 'offense','rush_five_teams','reception_long_teams','reception_threshold_teams','period_qb_pass_yards','period_rb_rush_yards','period_team_pass_yards','period_team_rush_yards', 'players', 'splits', 'context_splits', 'injuries', 'history'], 'Inspect player and team evidence tied to an exact team identifier.'],
};

export const extraNotes = {
  comparables: 'Qualified comparable records require traceable peer games, player identities and opportunity denominators.',
  workload: 'Pregame estimates require opportunity inputs available at the cutoff. Historical observed workload supports descriptive analysis.',
  offers: 'A numerical forecast or line alone cannot supply a calibrated Over/Under probability. Probability publication requires an exact offer, settlement contract and validated model.',
  adjustments: 'Classic strength comparisons exclude anytime touchdown. Chart-PPR requires the inherited scoring and participation contract.',
  defense: 'Interceptions allowed indicate interception pressure. Rank direction and denominator depend on the selected metric.',
  weather: 'Roof design alone cannot establish the game-time roof state. Observed weather and archived pregame forecasts have different uses.',
  accuracy: 'Unknown outcomes and abstentions require separate coverage accounting. Correlated player-category observations can share the same game.',
  experiments: 'Research candidates retain their registered status until independent evaluation and admission.',
};

export const glyphs = {
  overview: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  players: '<circle cx="9" cy="8" r="3"/><path d="M3 20v-2a6 6 0 0 1 12 0v2m2-15a3 3 0 0 1 0 6m1 3a5 5 0 0 1 3 4v2"/>',
  shield: '<path d="m12 3 8 3v6c0 4-3 7-8 10-5-3-8-6-8-10V6z"/><path d="m8 12 3 3 5-6"/>',
  stadium: '<ellipse cx="12" cy="10" rx="9" ry="4"/><path d="m3 10 2 7c2 3 12 3 14 0l2-7M7 14l1 4m8-4-1 4M8 8V4m8 4V4"/>',
  chart: '<path d="M3 3v17h18M7 15l4-5 4 2 6-7"/>',
  database: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 4 16 4 16 0V5m-16 7c0 4 16 4 16 0"/>',
  grid: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18m-11 0v10"/>',
  source: '<path d="M3 5c4-2 7-1 9 1 2-2 5-3 9-1v14c-4-2-7-1-9 1-2-2-5-3-9-1zM12 6v14"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  down: '<path d="m6 9 6 6 6-6"/>', right: '<path d="m9 5 7 7-7 7"/>', left: '<path d="m15 5-7 7 7 7"/>',
  search: '<circle cx="10" cy="10" r="6"/><path d="m15 15 5 5"/>',
  filter: '<path d="M3 6h18M6 12h12m-9 6h6"/>',
  download: '<path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/>',
  sort: '<path d="m7 10 4-4 4 4m-8 4 4 4 4-4"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v5m10-5v5M3 11h18"/>',
  layers: '<path d="m12 3 9 5-9 5-9-5zm-9 9 9 5 9-5m-18 5 9 5 9-5"/>',
  pulse: '<path d="M2 13h5l3-9 4 16 3-7h5"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10v.5"/>',
  link: '<path d="m10 14 4-4m-5 7-1 1a4 4 0 0 1-6-6l4-4a4 4 0 0 1 6 0m0 8a4 4 0 0 0 6 0l4-4a4 4 0 0 0-6-6l-1 1"/>',
};
export function icon(name) {
  return '<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + (glyphs[name] || glyphs.grid) + '</svg>';
}
