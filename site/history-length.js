import {activeHistoryPack, extendedFields, extendedLabels, extendedColumns, extendedControls, extendedLinks, interactionMatrix} from './history-grid.js';
import {esc, nf, route, words} from './store.js';

export const windowFields = [...extendedFields,'player_window','defense_window','calendar_window','recency','method','selection','portfolio','family','comparison','metric','window_unit','team_window','reference','schedule','eligibility','ticket_size','player_band','defense_band','line_signal'];
export const windowLabels = {...extendedLabels,
  player_window:'Prior player appearances', defense_window:'Prior defensive games', calendar_window:'Prior calendar weeks',
  recency:'History weights', method:'Matchup method', selection:'Selection policy', portfolio:'Portfolio policy',
  schedule:'Portfolio composition', eligibility:'Player history gate', ticket_size:'Legs per ticket', team_window:'Prior team games', reference:'Reference method', family:'Model family', comparison:'Comparison frame', metric:'Scoring objective', window_unit:'History unit',
};

export const windowColumns = {...extendedColumns,
  window_leaders:['category','metric','side','within_mask_rank','model','value','reference','reference_value','matched','games','conclusion'],
  window_bands:['player_band','defense_band','side','wins','reference_wins','matched','games','difference','overs','unders','scored'],
  window_points:['model','player_window','defense_window','calendar_window','recency','mae','rmse','bias','eligible','scored','games','coverage'],
  window_scores:['model','category','side','brier_binary_halfpoint','brier_multiclass_sum','natural_log_loss','loss_state','scored','coverage','wins','losses','push','dnp','unknown'],
  window_confidence:['model','minimum_probability','upper_probability','eligible','selected','scored','wins','other_known','observed_hit','coverage','games','ci_low','ci_high'],
  window_paired:['model','reference','metric','difference','ci_low','ci_high','matched','games','conclusion'],
  window_support:['model','position','category','player_window','defense_window','calendar_window','eligible','available','coverage','effective_sample_size'],
  window_ranked:['model','selection','side','capacity','wins','losses','push','dnp','unknown','unfilled','observed_hit','games'],
  window_portfolios:['portfolio','model','schedule','ticket_size','entries','tickets_won','tickets_lost','tickets_unresolved','unfilled','wins','losses','push','dnp','unknown'],
  window_portfolio_pairs:['model','reference','portfolio','side','schedule','candidate_all_hit','baseline_all_hit','difference','ci_low','ci_high','represented_weeks'],
  window_expanded:['category','position','period','model','metric','value','reference_value','difference','ci_low','ci_high','matched','games'],
  window_expanded_scores:['category','period','model','mae','rmse','bias','binary_brier','log_loss','log_loss_state','available','scored','games'],
  window_forecasts:['model','category','position','eligible','available','scored','coverage','source_revision'],
  window_qualification:['category','objective','eligible','scored','conclusion'],
};
const controlGroups = {...extendedControls,
  window_bands:['origin','group','player_band','defense_band','category','line_signal','comparison','reference','side'],
  window_leaders:['category','metric','selection','portfolio','side','period','status'],
  window_ranked:['selection','side','capacity','category','window','model','comparison','eligibility','status'],
  window_portfolios:['portfolio','schedule','ticket_size','side','model','window','comparison','eligibility','status'],
  window_expanded:['category','period','metric','calendar_window','recency','method','status'],
};
export function windowPrimary(ds) {
  return controlGroups[ds.id] || ['position','category','metric','player_window','defense_window','calendar_window','recency','method','side'];
}
export function windowDefaults(active) {
  return activeHistoryPack(active.pack) && active.default_filters ? {[active.id]:active.default_filters} : {};
}
export function windowLinks(active, candidates) {
  const links=[...extendedLinks.map(([label,dataset])=>({label,query:{dataset}})),...(active.shortcuts || [])];
  return '<nav class="note-links" aria-label="History length comparisons">'+links.filter(item=>candidates.some(d=>d.id===item.query.dataset)).map(item=>
    '<a class="btn small" href="'+esc(route('history-length',item.query))+'">'+esc(item.label)+'</a>').join('')+'<a class="btn small" href="./private-matchups.html">Open owner matchup packet</a></nav>';
}
export function windowSummary(ds, rows, matrixMetric) {
  if (ds.id==='history_interactions') return interactionMatrix(rows, matrixMetric);
  if (!rows.length) return '';
  if (ds.id==='window_qualification') return '';
  if (ds.id==='window_leaders') {
    const eligible=rows.filter(r=>r.admitted===true).length;
    return '<aside class="window-reading"><strong>'+esc(eligible ? nf.format(eligible)+' qualified preferences' : 'No admitted window preference')+'</strong><p>'+
      esc(eligible ? 'Open the result to inspect its exact comparison and review status.' : 'Inspect the matched error or policy result, its comparison interval and the number of distinct games before interpreting an apparent lead.')+'</p></aside>';
  }
  const field={window_points:'mae',window_scores:'value',window_expanded:'value'}[ds.id];
  if (!field) return '';
  const plotted=rows.filter(r=>typeof r[field]==='number' && Number.isFinite(r[field]));
  const groups=new Set(plotted.map(r=>r.matched_panel));
  // Every plotted arm must carry an explicit identical-case comparison witness.
  if (plotted.length<2 || plotted.length>20 || groups.size!==1 || !plotted.every(r=>r.matched_panel)) return '';
  const ordered=[...plotted].sort((a,b)=>Number(a.window_length ?? a.calendar_window ?? Infinity)-Number(b.window_length ?? b.calendar_window ?? Infinity) || String(a.model).localeCompare(String(b.model)));
  const lo=Math.min(0,...ordered.map(r=>r[field])), hi=Math.max(0,...ordered.map(r=>r[field]));
  const metric=ordered[0].metric || words(field);
  return '<figure class="window-reading window-comparison"><figcaption><strong>'+esc(metric)+' on matched cases</strong></figcaption><div>'+
    ordered.map(r=>'<div class="window-value"><span>'+esc(r.model)+'</span><meter aria-label="'+esc(r.model+' '+metric)+'" min="'+lo+'" max="'+(hi>lo?hi:lo+1)+'" value="'+r[field]+'"></meter><b>'+esc(nf.format(r[field]))+'</b></div>').join('')+'</div></figure>';
}
