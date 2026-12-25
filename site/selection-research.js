// Column order follows the denominator used for each comparison.
export const pickColumns = {
  pick_capacity: ['method','mask','category','side','capacity','selected','wins','losses','statistical_dnp','unknown','unfilled','accuracy','wins_per_slot','all_hit','games'],
  pick_carryover: ['method','category','side','capacity','eligible','players','games','weeks','selected','wins','losses','statistical_dnp','unfilled','all_hit','advantage_shrink_wins_per_scheduled_slot','game_low','game_high','week_low','week_high'],
  pick_native: ['method','window','side','capacity','selected','wins','losses','statistical_dnp','push','unknown','out_of_frame','unfilled','fully_graded','all_hit'],
  pick_margin: ['method','category','side','capacity','margin_n','threshold_minus_raw','provider_minus_actual','line_minus_actual','wins','losses','same_week_category_expected_wins'],
  pick_random: ['method','mask','side','capacity','seeds','observed','mean_wins','mean_losses','mean_dnp','mean_unknown','upper_tail_monte_carlo'],
  pick_selection_effects: ['method','side','capacity','n_games','n_weeks','advantage_website_wins_per_scheduled_slot','game_low','game_high','week_low','week_high','p_sign_flip','holm_p'],
  pick_workload: ['method','mask','side','capacity','stratum','selected','wins','losses','dnp','unknown'],
  pick_bias: ['week','category','player_games','games','error_mean','error_median','error_sd','error_q10','error_q90'],
  pick_residuals: ['method','mask','category','eligible','available','graded','games','brier','log_loss','log_loss_state','mae','rmse','bias','auc'],
  pick_paired: ['category','method','baseline','eligible','matched','players','games','weeks','brier','baseline_brier','delta','family_game_low','family_game_high','family_week_low','family_week_high'],
  pick_residual_ranks: ['method','category','mask','side','capacity','filled','wins','losses','dnp','unknown','unfilled','accuracy','wins_per_slot','all_hit_lists'],
  pick_confidence: ['method','category','group','issued','graded','games','wins','accuracy','mean_confidence','gap','game_low','game_high','week_low','week_high'],
  pick_scoring: ['method','category','side','eligible','available','graded','wins','accuracy','binary_brier','log_loss','log_loss_state','auc','calibration_intercept','calibration_slope'],
  pick_confirmation: ['origin','objective','candidate','reference','status','eligible','known','method','list_id','filled','win','loss','dnp','unresolved','unfilled','wins_per_slot','mask','differential'],
};
export const pickLinks = [
  ['Top Picks by capacity','pick_capacity'],
  ['Native Website orders','pick_native'],
  ['Matched prior-season selections','pick_carryover'],
  ['Projection and line gaps','pick_margin'],
  ['Provider error distributions','pick_bias'],
  ['Residual law comparisons','pick_residuals'],
  ['Confidence reliability','pick_confidence'],
  ['Prospective confirmation','pick_confirmation'],
];
export const pickPrimary = ['category','side','capacity','mask','method','group','objective','status'];

import {esc, nf} from './store.js';

export function capacityChart(rows, method) {
  const source = method && method!=='*' ? method : 'saved-website-frozen';
  const candidates = rows.filter(row => row.method===source);
  if (candidates.length!==1) return '';
  const r = candidates[0];
  const counts = [['Wins',r.wins],['Losses',r.losses],['Statistical DNPs',r.statistical_dnp],
    ['Pushes',r.push],['Unknown outcomes',r.unknown],['Unfilled slots',r.unfilled]];
  if (counts.some(([,n])=>!Number.isSafeInteger(n)||n<0)) return '';
  const slots = counts.reduce((sum,[,n])=>sum+n,0);
  if (!slots) return '';
  const label=source==='saved-website-frozen'?'Frozen Website ranking':source;
  return '<figure class="evidence-chart" aria-label="Selection outcomes by requested slot"><figcaption><h3>'+
    esc(label)+' · '+esc(r.side)+' · Top '+esc(r.capacity)+'</h3><p>'+
    esc(nf.format(r.wins))+' wins in '+esc(nf.format(r.wins+r.losses))+' decided selections across '+
    esc(nf.format(slots))+' requested slots.</p></figcaption><div class="method-bars">'+
    counts.map(([name,count])=>'<div><span>'+name+'</span><div class="method-track"><i style="width:'+
      (100*count/slots)+'%"></i></div><b>'+esc(nf.format(count))+'</b></div>').join('')+'</div></figure>';
}
