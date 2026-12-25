// The grid is descriptive. Its cells reuse the same aggregate rows as the sortable table.
import {esc, nf, route} from './store.js';

export const extendedTables = [
  'history_interactions', 'history_matchups', 'history_grid_contrasts','history_axes','history_components','history_stability',
  'history_mixtures', 'history_mixture_contrasts', 'history_top_picks',
  'history_confidence', 'history_portfolios', 'history_seasons',
  'history_prior_contrasts', 'history_football_grid', 'history_future_grid', 'history_contracts', 'history_confirmation',
];
export const extendedLinks = [
  ['Player × defense windows', 'history_interactions'], ['Fixed mixture weights','history_mixtures'],
  ['Top Picks by capacity','history_top_picks'], ['Earlier seasons','history_seasons'],
  ['Prospective confirmation','history_confirmation'],
];
export const activeHistoryPack = pack => pack === 'section77' || pack === 'section78';
export const extendedFields = ['archive','clock','history_seasons','weighting','role_group','player_weight','defense_weight','evidence','confidence_bin','policy','basis'];
export const extendedLabels = {
  archive:'Board edition', clock:'History unit', history_seasons:'Historical seasons',
  weighting:'Season weights', player_weight:'Player weight', defense_weight:'Defense weight',
  role_group:'Pregame role group', evidence:'Evidence status', confidence_bin:'Confidence range',
  policy:'Selection rule', basis:'Comparison basis',
};
export const extendedColumns = {
  history_interactions:['category','clock','player_window','defense_window','eligible','supported','scored','binary_brier','mae','wins','losses','games','gate','coverage'],
  history_matchups:['category','player_window','defense_window','player_band','defense_band','decided','actual_over','actual_under','player_wins','defense_wins','mixed_wins','provider_wins'],
  history_grid_contrasts:['category','clock','player_window','defense_window','reference','matched','difference','family_game_low','family_game_high','family_week_low','family_week_high'],
  history_axes:['category','clock','player_window','defense_window','baseline_player_window','baseline_defense_window','comparison','matched','candidate_brier','baseline_brier','delta_brier','games'],
  history_components:['category','clock','method','window','eligible','supported','scored','binary_brier','mean_effective_games'],
  history_stability:['category','clock','player_window','defense_window','role_group','matched','baseline_brier','binary_brier','delta_brier'],
  history_mixtures:['category','method','player_weight','defense_weight','eligible','available','scored','binary_brier','log_loss','mae','rmse','bias','wins','losses'],
  history_mixture_contrasts:['category','method','reference','metric','matched','value','reference_value','difference','ci_low','ci_high','week_ci_low','week_ci_high'],
  history_top_picks:['method','category','side','capacity','selected','unfilled','wins','losses','dnp','unknown','observed_hit','games'],
  history_confidence:['method','category','confidence_bin','available','scored','wins','observed_hit','mean_confidence','games','coverage'],
  history_portfolios:['method','portfolio','schedule','entries','tickets_won','tickets_lost','tickets_unresolved','unfilled_entries','unfilled'],
  history_seasons:['category','period','cohort','method','history_seasons','eligible','available','scored','binary_brier','mae','rmse','wins','losses','games'],
  history_prior_contrasts:['category','method','reference','metric','matched','difference','ci_low','ci_high','week_ci_low','week_ci_high'],
  history_future_grid:['season','week','category','clock','player_window','defense_window','eligible','player_available','defense_available','comparable_available','supported','status'],
  history_football_grid:['season','category','clock','player_window','defense_window','eligible','scored','matched','binary_brier','baseline_brier','delta_brier','mae','games'],
  history_contracts:['category','objective','status','eligible','known','conclusion'],
  history_confirmation:['season','week','cohort','objective','method','side','capacity','eligible','supported','abstentions','issued','selected','wins','losses','dnp','unknown','unfilled','scored','known','issued_at','status'],
};
export const extendedControls = {
  history_interactions:['category','archive','clock','player_window','defense_window','status'],
  history_matchups:['category','archive','clock','player_band','defense_band','player_window','defense_window'],
  history_grid_contrasts:['category','archive','clock','player_window','defense_window','reference','metric'],
  history_axes:['category','archive','clock','comparison','player_window','defense_window'], history_components:['category','clock','method','window'], history_stability:['category','clock','role_group','player_window','defense_window'],
  history_mixtures:['category','method','mask','side','player_weight','defense_weight'],
  history_mixture_contrasts:['category','method','reference','mask','metric'],
  history_top_picks:['category','capacity','side','method','mask','policy'],
  history_confidence:['category','method','confidence_bin','mask'],
  history_portfolios:['portfolio','schedule','method','side'],
  history_seasons:['category','history_seasons','method','role_group','cohort','period'],
  history_prior_contrasts:['category','method','reference','metric','role_group'],
  history_future_grid:['category','clock','player_window','defense_window','status'],
  history_football_grid:['category','clock','player_window','defense_window','period'],
  history_contracts:['category','objective','status'], history_confirmation:['cohort','objective','method','side','capacity','status'],
};
const matrixMetrics = {
  binary_brier:'Binary Brier', mae:'Mean absolute error', rmse:'Root mean square error',
  observed_hit:'Decided accuracy', scored:'Scored cases', supported:'Available forecasts',
};
export function interactionMatrix(rows, requestedMetric) {
  if (!rows.length) return '';
  if (['category','clock','archive','season','week'].some(key=>new Set(rows.map(row=>row[key])).size!==1)) {
    return '<p class="window-reading">Choose one category, board edition, evaluation period and history unit to compare player and defensive windows on the grid.</p>';
  }
  const metric=Object.hasOwn(matrixMetrics,requestedMetric)?requestedMetric:'binary_brier';
  const order=(a,b)=>a==='all'?1:b==='all'?-1:Number(a)-Number(b);
  const axes=key=>[...new Set(rows.map(row=>row[key]))].sort(order);
  const player=axes('player_window'), defense=axes('defense_window');
  const cells=new Map(rows.map(r=>[r.player_window+'|'+r.defense_window,r]));
  const format=v=>metric==='observed_hit' ? (100*v).toFixed(1)+'%' : nf.format(v);
  const caption=rows[0].clock==='calendar'?'Earlier calendar weeks on both axes':'Earlier player appearances and completed defensive games';
  const value=(p,d)=>{
    const r=cells.get(p+'|'+d);
    if (!r) return '<td aria-label="Outside the registered comparison">·</td>';
    const label=Number.isFinite(r[metric])?format(r[metric]):'—';
    const query={dataset:'history_interactions',category:r.category,archive:r.archive,clock:r.clock,player_window:p,defense_window:d,season:r.season,week:r.week};
    const explanation='Player '+p+', defense '+d+', '+matrixMetrics[metric]+' '+label+', '+nf.format(r.scored)+' scored';
    return '<td><a href="'+esc(route('history-length',query))+'" aria-label="'+esc(explanation)+'" title="'+esc(explanation)+'">'+esc(label)+'</a></td>';
  };
  return '<section class="history-matrix"><div class="matrix-heading"><h3>Player history × defensive history</h3><label>Measure <select id="matrix-measure">'+
    Object.entries(matrixMetrics).map(([v,label])=>'<option value="'+v+'"'+(v===metric?' selected':'')+'>'+label+'</option>').join('')+
    '</select></label></div><p>'+esc(caption)+'. Choose a cell to inspect support and errors. A dash indicates an unavailable measure. A dot marks a combination outside the registration.</p>'+
    '<div class="matrix-scroll" tabindex="0" role="region" aria-label="Window comparison matrix"><table><caption>Player history down the rows, defensive history across the columns</caption><thead><tr><th scope="col">Player ↓ / Defense →</th>'+
    defense.map(d=>'<th scope="col">'+esc(d)+'</th>').join('')+'</tr></thead><tbody>'+
    player.map(p=>'<tr><th scope="row">'+esc(p)+'</th>'+defense.map(d=>value(p,d)).join('')+'</tr>').join('')+
    '</tbody></table></div></section>';
}
