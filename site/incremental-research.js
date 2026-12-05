// Default columns for the incremental-information tables on the scientific leaderboard.
export const incrementalColumns = {
  incremental_numerical: ['frame','policy','category','method','available','graded','games','time_window','mae','rmse','bias'],
  incremental_reliability: ['frame','policy','category','method','bin','graded','games','mean_p_over','observed_over'],
  incremental_variation: ['frame','policy','method','same_point_threshold_position_revision_groups','groups_with_different_probabilities','maximum_probability_difference'],
  incremental_coverage: ['category','side','witnessed_terms','matched_primary','common_before_side','athletes','games','ceiling'],
  incremental_original: ['period','side','capacity','requested','filled','wins','losses','dnp','unknown','all_hit'],
  incremental_probability: ['frame','policy','category','method','eligible','issued','graded','games','weeks','brier','log_loss','auc','bias'],
  incremental_ranking: ['frame','policy','category','method','side','capacity','requested','filled','wins','losses','unknown','dnp','push','unfilled','correct_per_slot','accuracy','all_hit'],
  incremental_policy: ['frame','policy','category','method','side','capacity','requested','filled','wins','losses','unknown','dnp','push','unfilled','correct_per_slot','accuracy','all_hit'],
  incremental_effects: ['frame','policy','objective','category','method','reference','side','eligible','matched','games','weeks','difference','game_low','game_high','week_low','week_high'],
  incremental_information: ['category','feature_group','method','source','horizon','eligible','available','supported','status'],
  incremental_fit_support: ['category','method','period','eligible','supported','graded','athletes','games','weeks','status'],
  incremental_forward: ['method','side','capacity','witnessed_weeks','requested','filled','graded','status'],
};
export const incrementalFilters = ['frame','policy','category','method','reference','scope','side','capacity','period','objective','feature_group','status'];
