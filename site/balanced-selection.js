import {esc, nf} from './store.js';

export const balancedColumns = {
  balanced_policy:['scope','mask','comparison','arm','period','category','side','capacity','requested','filled','wins','losses','dnp','push','unknown','unfilled','accuracy','correct_per_slot','games','weeks','all_hit','complete_graded'],
  balanced_primary:['mask','comparison','side','capacity','requested','website_wins','challenger_wins','delta','game_low','game_high','week_low','week_high','delta_lower','delta_upper','distinct_games','target_weeks'],
  balanced_bridge:['method','side','capacity','week','requested','reference_wins','fixed_ranking_wins','complete_policy_wins','ranking_delta','side_policy_delta','total_delta'],
  balanced_errors:['method','stage','category','side','capacity','filled','point_matched','raw_margin','half_increment','full_increment','actual_minus_full','actual_margin','direction_flip_raw_full'],
  balanced_history:['clock','window','mask','target_weeks','qualifying_weeks','category','side','capacity','requested','filled','wins','losses','unknown','unfilled','correct_per_slot','accuracy','games','support_status'],
  balanced_scoring:['method','mask','category','eligible','available','graded','games','brier','log_loss','log_loss_state','auc','mean_p_over','observed_over','mae','rmse','bias'],
  balanced_reliability:['method','mask','category','side','lower','upper','issued','graded','wins','mean_confidence','observed','games','target_weeks'],
  balanced_tickets:['mask','category','side','requested','filled','wins','losses','dnp','push','unknown','unfilled','fully_decided','all_hit','observed_loss_lists','potential_all_hit','with_shared_game'],
  balanced_forward:['method','side','capacity','status','witnessed_weeks','fully_observed_weeks','requested_slots','distinct_games','challenger_final_coverage','website_final_coverage','delta','lower','upper','gate_passed'],
};

export const balancedLinks = [
  ['Over and Under performance','balanced_policy'],
  ['Paired first-six comparisons','balanced_primary'],
  ['Ranking and side choice','balanced_bridge'],
  ['Selected forecast errors','balanced_errors'],
  ['History length by side','balanced_history'],
  ['Probability scores','balanced_scoring'],
  ['Complete first-six lists','balanced_tickets'],
  ['Balanced prospective confirmation','balanced_forward'],
];

export const balancedFilters = ['scope','mask','comparison','method','arm','category','side','capacity','period','support_status','clock','window','status'];

export function sideResults(rows) {
  const metrics = rows.filter(r=>r.side==='over' || r.side==='under');
  if (!metrics.length || metrics.length>4) return '';
  const arms = ['website','challenger'];
  const comparisons = new Set(metrics.map(r=>JSON.stringify([r.comparison,r.category,r.scope,r.capacity,r.period,r.mask])));
  if (comparisons.size!==1) return '';
  const labels = {'website':'Website','challenger':metrics[0].comparison};
  const contents = ['over','under'].map(side=>{
    const subset = metrics.filter(r=>r.side===side);
    if (!subset.length) return '';
    const cells=arms.map(arm=>{
      const r=subset.find(x=>x.arm===arm);
      if (!r) return '';
      return '<li><strong>'+esc(labels[arm])+'</strong><span>'+esc(nf.format(r.wins))+' / '+esc(nf.format(r.requested))+
        ' slots won</span><small>'+esc(nf.format(r.filled))+' filled · '+esc(nf.format(r.losses))+' losses · '+
        esc(nf.format(r.unknown))+' unresolved</small></li>';
    }).join('');
    return '<section><h3>'+ (side==='over'?'Overs':'Unders') +'</h3><ul>'+cells+'</ul></section>';
  }).join('');
  return '<div class="balanced-summary" role="group" aria-label="Over and Under wins per requested slot">'+contents+'</div>';
}
