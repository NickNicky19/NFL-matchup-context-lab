import {additionalColumns, additionalFilters, addendumLinks, offerEvidenceNote} from './addendum-market.js';
import {incrementalColumns, incrementalFilters} from './incremental-research.js';
import {balancedColumns, balancedLinks, balancedFilters, sideResults} from './balanced-selection.js';
import {pickColumns, pickLinks, pickPrimary, capacityChart} from './selection-research.js';
import {activeHistoryPack} from './history-grid.js';
import {windowFields, windowLabels, windowColumns, windowLinks, windowSummary, windowDefaults, windowPrimary} from './history-length.js';
import {pilotChart, ticketSummary, reliabilityChart} from './charts.js';
import {groups, sections, extraNotes, icon} from './catalog.js';
import {
  datasets, manifests, sourceFailures, refresh, nf, rowsCount, esc, external, words, format,
  issued, route, readRoute, compare, loadCatalogue, loadRows, unique, datasetPeriods, partitionUrl, originPart,
} from './store.js';

const $ = selector => document.querySelector(selector);
const page = $('#page');
const size = 30;
const fields = [...new Set(['season','week','position','category','team','opponent','player','event','model','context_type','status','side','arm','strength','cohort','period','book','group','capacity','source_dataset','view','stage_name','objective','origin','mask','window','minimum_probability','threshold','scope','support_status','clock','frame','feature_group','policy','target','product','role','source_scope','venue','stage','rule_id','component','variant',...windowFields,...additionalFilters])];
const commonFields = ['position','category','team'];
const labels = {...windowLabels,frame:"Offer population",policy:"Support and fallback",feature_group:"Information group",scope:'Study comparison',support_status:'Forecast support',clock:'History unit',threshold:'Minimum receiving yards',player_id:'Player ID', status:'Qualification', event:'Event', model:'Model version', context_type:'Context type',group:'Tendency group',capacity:'Selection capacity',source_dataset:'Source dataset',stage_name:'Scientific stage',origin:'Forecast origin',mask:'Eligibility and comparison',view:'Grade edition',minimum_probability:'Minimum probability',window:'Evaluation window'};
const plural = {threshold:'thresholds',position:'positions', category:'categories', team:'teams', opponent:'opponents', player:'players', event:'events', model:'models', context_type:'context types', status:'statuses', season:'seasons', week:'weeks', side:'sides',arm:'arms',strength:'strengths',cohort:'cohorts',period:'periods',book:'books',group:'groups',capacity:'capacities',source_dataset:'source datasets',view:'grade editions',stage_name:'scientific stages',objective:'objectives',origin:'forecast origins',mask:'eligibility rules',window:'evaluation windows',minimum_probability:'thresholds'};
const repo = 'https://github.com/NickNicky19/NFL-matchup-context-lab';
let seq = 0;
let view;
let dashboard;
let lastSection;

const categoryNames = {
  pass_yd:'Passing yards', pass_yds:'Passing yards', pass_yards:'Passing yards', passing_yards:'Passing yards',
  pass_td:'Passing touchdowns', pass_cmp:'Completions', pass_comp:'Completions', pass_att:'Passing attempts', pass_int:'Interceptions',
  rush_yd:'Rushing yards', rush_yds:'Rushing yards', rush_att:'Rushing attempts', rec:'Receptions',
  rec_yd:'Receiving yards', rec_yds:'Receiving yards', rush_rec_yd:'Rushing + receiving yards',
  rush_rec_yds:'Rushing + receiving yards', anytime_td:'Anytime touchdown', fpts:'Fantasy points',
};
function display(key,value) {
  if (['book','venue'].includes(key) && /^(?:website[ -])?house$/i.test(String(value))) return 'Website House (internal reference)';
  if (['book','venue'].includes(key) && /^(?:fixed research threshold|research-defined threshold)$/i.test(String(value))) return 'Fixed research threshold (statistical target)';
  if (view?.ds.pack==='section81' && key==='frame') {
    return ({strict:'Both offer sides evidenced',broad:'Broader statistical board',
             'native-strict-both':'Native both-side terms','native-broader-statistical':'Native broader statistical terms',
             'all-original-statistical':'All original statistical terms'})[value] || words(value);
  }
  if (view?.ds.pack==='section79' && key==='mask' && value==='source-multipliers') return 'Common offers with both source-side multipliers';
  if (view?.ds.id==='pick_confidence' && ['gap','game_low','game_high','week_low','week_high'].includes(key) && typeof value==='number') return nf.format(100*value)+' pp';
  if (['section80','section81'].includes(view?.ds.pack) && ['correct_per_slot','accuracy','forecast_coverage','outcome_coverage','qualified_per_requested','possible_correct_per_slot','mean_confidence','observed','observed_over','mean_p_over','challenger_final_coverage','website_final_coverage'].includes(key) && typeof value==='number') return new Intl.NumberFormat('en-US',{style:'percent',maximumFractionDigits:1}).format(value);
  if (view?.ds.pack==='section79' && ['accuracy','mean_confidence','coverage','wins_per_slot','observed_over','mean_p_over'].includes(key) && typeof value==='number') return new Intl.NumberFormat('en-US',{style:'percent',maximumFractionDigits:1}).format(value);
  if (key==='season' && Number.isInteger(value)) return String(value);
  if (activeHistoryPack(view?.ds.pack) && ['coverage','observed_hit'].includes(key) && typeof value==='number') return new Intl.NumberFormat('en-US',{style:'percent',maximumFractionDigits:1}).format(value);
  if (view?.ds.id.startsWith('leader_') && ['observed_hit','coverage','minimum_probability'].includes(key) && value!=null && Number.isFinite(Number(value))) return new Intl.NumberFormat('en-US',{style:'percent',maximumFractionDigits:2}).format(Number(value));
  if (key==='week' && String(value)==='0' && ['sequence_rankings','period_rankings'].includes(view?.ds.pack)) return 'Season to date';
  if (['reception_frequency','appearance_frequency','game_frequency','receiver_frequency','reach_rate'].includes(key) && value!=null && Number.isFinite(Number(value))) return new Intl.NumberFormat('en-US',{style:'percent',maximumFractionDigits:2}).format(Number(value));
  if (key==='week' && value==='~') return 'Pooled / unspecified';
  if (key==='category' && value!=null) return categoryNames[value] || words(value);
  return format(value);
}
const option = (value, title, selected) => '<option value="' + esc(value) + '"' + (String(value)===String(selected)?' selected':'') + '>' + esc(title) + '</option>';
const link = (url, label, cls='') => '<a href="' + esc(url) + '" class="' + esc(cls) + '">' + label + '</a>';
function sourceLink(url, text) {
  const href=external(url);
  return href ? link(href,esc(text),'text-link') : '';
}
function prettyStatus(value) {
  return value == null || value==='' ? 'Unknown' : words(value);
}
function statusPill(value) {
  const s=String(value || 'Unknown');
  const kind = /unknown|missing|unverified|unavailable|unsupported|insufficient|inconclusive|degrad|stale|withheld/i.test(s) ? 'muted' :
    /experimental|research|shadow|retrospective|descriptive|development|diagnostic/i.test(s) ? 'amber' : 'blue';
  return '<span class="pill ' + kind + '">' + esc(prettyStatus(s)) + '</span>';
}
const railLink = (id) => link(route(id), esc(sections[id][0]) + icon('right'), 'rail-link');
function makeMenu() {
  const menuItems = g => g.pages.map(id=>link(route(id),esc(sections[id][0]),'drop-item')).join('');
  $('#topnav').innerHTML = link(route('overview'),'Overview','nav-overview') + groups.map(g=>
    '<details class="nav-group"><summary data-group="' + esc(g.name) + '">' + esc(g.name) + icon('down') + '</summary><div class="nav-pop">' + menuItems(g) + '</div></details>').join('');
  $('#menu-links').innerHTML = link(route('overview'),icon('overview')+' Overview','sheet-home') +
    groups.map(g=>'<div class="sheet-group"><h3>'+icon(g.icon)+esc(g.name)+'</h3>'+menuItems(g)+'</div>').join('');
}
function currentMenus(name) {
  $('.nav-overview')?.classList.toggle('selected',name==='overview');
  document.querySelectorAll('.nav-group').forEach(el=>{
    const group=groups.find(g=>g.name===el.querySelector('summary').dataset.group);
    el.classList.toggle('selected',group.pages.includes(name) || name==='team' && group.name==='Teams');
    el.open=false;
  });
  for (const a of document.querySelectorAll('#topnav a,#menu-links a')) {
    if (a.hash === route(name)) a.setAttribute('aria-current','page');
    else a.removeAttribute('aria-current');
  }
}
function registerStatus() {
  let history = Array.isArray(refresh?.history) ? [...refresh.history] : [];
  if (refresh) {
    const latest=Object.fromEntries(Object.entries(refresh).filter(([k])=>k!=='history'));
    if (!history.some(h=>h.checked_at===latest.checked_at && h.state===latest.state && h.source_revision===latest.source_revision)) history.unshift(latest);
  }
  if (!history.length) return;
  const ds = {
    id:'refreshes', title:'Source checks', description:'One record per retained source check. Issuance, collection and upstream execution are separate clocks.',
    columns:['checked_at','state','lab_trigger','lab_schedule','lab_run_url','issued_at','upstream_run_at','source_revision','detail'].map(key=>({key,label:words(key)})),
    localRows:history, partitions:[{rows:history.length}], source_url:refresh.source_url, as_of:refresh.checked_at, status:refresh.state,
  };
  datasets.set(ds.id,ds);
}
function healthState() {
  if (!refresh) return {text:'Status unknown',kind:'unknown'};
  const state=String(refresh.state || 'unknown');
  if (/stale|failed|degrad|error|reject/i.test(state)) return {text:words(state),kind:'warning'};
  const lastCheck=Date.parse(refresh.checked_at);
  if (Number.isFinite(lastCheck) && Date.now()-lastCheck>10*60*60*1000) return {text:'Refresh overdue',kind:'warning'};
  const issuance=Date.parse(refresh.issued_at);
  if (Number.isFinite(issuance) && Date.now()-issuance>36*60*60*1000) return {text:'Source issuance stale',kind:'warning'};
  if (!Number.isFinite(lastCheck)) return {text:'Status unverified',kind:'unknown'};
  if (/qualified|healthy|success|current|fresh|unchanged|verified/i.test(state)) return {text:words(state),kind:'healthy'};
  return {text:words(state),kind:'unknown'};
}
function sectionHeader(section,title,description) {
  const group=groups.find(g=>g.pages.includes(section))?.name || 'Teams';
  return '<div class="crumb">'+link(route('overview'),'Overview')+icon('right')+esc(group)+'</div>'+
    '<div class="section-heading"><div><h1>'+esc(title)+'</h1><p>'+esc(description)+'</p></div></div>';
}
function researchOrigins() {
  const items=[
    ['Player and team rankings','rankings','rush_five_teams','First five rushes, longest catches, explosive receptions and period yards'],
    ['Published points','players','players','Latest Website forecast issuance'],
    ['Frozen selection cohorts','picks','frozen_selection_members','Original slots, order and pregame cutoffs'],
    ['Prospective point grading','accuracy','forward_grading','Statistical results as each outcome qualifies'],
    ['History length and recency','history-length','window_leaders','Player appearances, defensive games, recency and selection capacity'],
    ['Scientific leaderboard','leaderboard','leader_points','Point errors, probability scores, rankings and tickets'],
    ['Historical Top Picks','picks','selection_capacity','Exposed W9–12 comparisons'],
    ['Statistical probabilities','offers','h1_scores','Case-level replay on historical thresholds'],
    ['Exact-offer qualification','offers','probability_research','Settlement, calibration and missing coverage'],
    ['Expanded target results','accuracy','expanded_matched_effects','Paired errors for 2025 and 2026'],
    ['Probability confidence','offers','h1_confidence_thresholds','Issued probabilities and observed hit rates'],
    ['Weekly research issues','status','weekly_play_issue_status','Pregame commitments and final outcome clocks'],
    ['Source freshness','status','source_freshness','Forecast, injury and weather clocks']
  ];
  return '<section class="directory"><div class="panel-heading"><h2>Forecasts and evaluation</h2></div><div class="lanes">'+items.map(([title,page,id,detail])=>
    link(route(page,{dataset:id}),'<strong>'+esc(title)+'</strong><small>'+esc(detail)+'</small>','lane')).join('')+'</div></section>';
}
function directory() {
  return '<section class="directory"><div class="section-line"><div class="eyebrow">Library</div><h2>Research directory</h2></div><div class="directory-grid">'+
    groups.map(g=>'<div class="directory-card"><div class="dir-head">'+icon(g.icon)+'<h3>'+esc(g.name)+'</h3></div>'+g.pages.map(railLink).join('')+'</div>').join('')+'</div></section>';
}
function metric(label,value,href,symbol,detail) {
  return '<a href="'+esc(route(href))+'" class="metric"><div class="metric-title">'+icon(symbol)+'<span>'+esc(label)+'</span></div><strong>'+esc(value===null||value===undefined?'—':nf.format(value))+'</strong><small>'+esc(detail)+'</small></a>';
}
function stagedStatus() {
  const health=healthState();
  if (health.kind!=='warning') return '';
  return '<aside class="alert">'+icon('info')+'<span><b>'+esc(health.text)+'</b> '+esc(health.text==='Refresh overdue'?'The last verified source check was more than the ten-hour monitoring interval ago.':health.text==='Source issuance stale'?'The latest board was issued more than 36 hours ago.':refresh.detail||'Displaying the most recent retained release.')+'</span>'+link(route('status'),'Refresh history','text-link')+'</aside>';
}
function releaseClocks() {
  const ds=datasets.get('history_confirmation');
  const snapshots=(ds?.partitions||[]).map(p=>p.constant_fields||{})
    .filter(p=>p.status==='Witnessed prospective' && p.objective==='Issued ordinary directions')
    .sort((a,b)=>String(b.issued_at).localeCompare(String(a.issued_at)));
  const latest=snapshots[0], graded=snapshots.find(p=>p.observed_at);
  const rank=manifests.get('sequence_rankings');
  const clock=(title,at)=>'<div><small>'+esc(title)+'</small><b>'+esc(at?issued(at):'Unavailable')+'</b></div>';
  const study=(r,title,obj)=>r?link(route('history-length',{dataset:'history_confirmation',week:r.week,season:r.season,objective:obj}),title+' · W'+esc(r.week),'btn small'):'';
  return '<section class="panel" aria-label="Source and study clocks"><div class="status-grid">'+
    clock('Lab retained board',refresh?.issued_at)+clock('Ranking release check',rank?.as_of)+
    clock('Witnessed issue'+(latest?' · W'+latest.week:''),latest?.issued_at)+
    clock('Grade observation'+(graded?' · W'+graded.week:''),graded?.observed_at)+'</div>'+
    '<p class="state-detail">Section 78 grade observations can include unresolved cases. The separate Website readback on Dec 25, 00:06 UTC found a board issued Dec 24, 19:55 UTC. That snapshot may differ from the retained board.</p>'+
    '<nav class="note-links"><a class="btn small" href="./price-screen.html">When to pass</a><a class="btn small" href="./confidence.html">Confidence &amp; first six</a><a class="btn small" href="./market-review.html">Market comparison &amp; grades</a>'+
    study(latest,'Issued directions','Issued ordinary directions')+study(graded,'Last graded lists','Frozen selection list')+
    link(route('status',{dataset:'ranking_updates'}),'Rank coverage','btn small')+'</nav></section>';
}

async function overview(token) {
  const primary=manifests.get('research');
  const base=primary || manifests.get('reviewed');
  const season=base?.season, week=base?.week;
  const summary=primary?.summary || {};
  const board=datasets.get('players') || datasets.get('factor_support');
  const numForecasts=summary.numerical_forecasts ?? (datasets.has('players') ? rowsCount(datasets.get('players')) : null);
  const numGames=summary.retained_player_games;
  const numOffers=summary.current_offers;
  const numTeams=summary.num_teams;
  const line=season && week ? season+' season · Week '+week : 'Retained research release';
  page.innerHTML='<section class="hero"><div class="hero-inner"><div class="hero-meta"><span class="live-line"></span>'+esc(line)+'</div>'+
    '<h1>Research dashboard</h1><p>Explore NFL player matchups, team rankings and the evidence behind each adjustment.</p><div class="hero-buttons">'+
    link(route('players'),icon('grid')+'Explore player matchups','btn accent')+link(route('sources'),icon('source')+'Methodology','btn ghost')+
    '</div></div>'+(base?.as_of?'<div class="hero-stamp">'+icon('clock')+'Board issued · '+esc(issued(base.board_issued||base.as_of))+'</div>':'')+'</section>'+stagedStatus()+releaseClocks()+
    '<section class="metrics" aria-label="Research coverage">'+metric('Numerical forecasts',numForecasts,'players','grid','Current player board')+
    metric('Team coverage',numTeams,'defense','shield','Teams on the ranking board')+metric('Player-game history',numGames,'profiles','database','Retained player appearances')+
    metric('Source offers',numOffers,'offers','layers','Current offer records')+'</section>'+
    '<div class="overview-grid"><section class="panel board-panel"><div class="panel-heading"><div><div class="eyebrow">Player research</div><h2>Matchup board</h2></div>'+
    link(route('players'),'Full board','btn small')+'</div><div id="board-summary" class="board-summary"><p class="loading">Loading board records…</p></div></section>'+
    '<section class="panel mix-panel"><div class="panel-heading"><div><div class="eyebrow">Board composition</div><h2>Category coverage</h2></div>'+icon('chart')+
    '</div><div id="mix-summary"><p class="loading">Loading category counts…</p></div></section></div>'+researchOrigins()+directory();
  if (!board) {
    $('#board-summary').innerHTML='<p class="empty">The public board index is unavailable.</p>';
    $('#mix-summary').innerHTML='<p class="empty">Category counts are unavailable.</p>';
    return;
  }
  const periods=datasetPeriods(board,new URLSearchParams());
  try {
    const records=await loadRows(board,periods.parts);
    if (token!==seq) return;
    dashboard={records,ds:board,position:'*',query:'',sort:'',dir:'asc'};
    renderMiniBoard();
    const counts=new Map();
    for (const r of records) counts.set(r.category,(counts.get(r.category)||0)+1);
    const sorted=[...counts].sort((a,b)=>b[1]-a[1] || compare(a[0],b[0]));
    const max=sorted[0]?.[1] || 1;
    $('#mix-summary').innerHTML='<p class="panel-sub">Largest categories by board records</p><div class="bars">'+sorted.slice(0,5).map(([k,n])=>
      link(route('players',{category:k}),'<div class="bar-label"><span>'+esc(display('category',k))+'</span><b>'+nf.format(n)+'</b></div><span class="bar-track"><i style="width:'+String(100*n/max)+'%"></i></span>','bar')).join('')+'</div>'+
      '<div class="mix-foot">'+icon('layers')+nf.format(sorted.length)+' categories on this board</div>';
  } catch (err) {
    if (token!==seq) return;
    $('#board-summary').innerHTML=issue(err.message);
    $('#mix-summary').innerHTML='<p class="empty">Category counts are unavailable for this release.</p>';
  }
}
function renderMiniBoard() {
  const {ds,records,position,query,sort,dir} = dashboard;
  const valueKeys=['factor','classic_factor','published_factor','multiplier','forecast','adjusted','full_adjusted','published_forecast','projection'];
  const key=valueKeys.find(k=>records.some(r=>r[k]!=null));
  const cols=['player','team','position','category',...(key?[key]:[])];
  if (!$('#mini-results')) {
    const positions=unique(records.map(r=>r.position));
    const tabs=['*',...positions].map(p=>'<button type="button" data-position="'+esc(p)+'">'+esc(p==='*'?'All positions':p)+'</button>').join('');
    $('#board-summary').innerHTML='<div class="board-controls"><div class="pos-tabs" role="group" aria-label="Board position">'+tabs+'</div>'+
      '<label class="mini-search">'+icon('search')+'<input type="search" id="mini-query" aria-label="Search matchup preview" placeholder="Search board"></label></div><div id="mini-results"></div>';
  }
  $('#board-summary').querySelectorAll('[data-position]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.position===position)));
  const needle=query.trim().toLocaleLowerCase();
  const picked=records.filter(r=>(position==='*'||r.position===position) && (!needle || cols.some(k=>display(k,r[k]).toLocaleLowerCase().includes(needle))));
  if (sort) picked.sort((a,b)=>compare(a[sort],b[sort],dir));
  const headings=cols.map(k=>{
    const label=ds.columns.find(c=>c.key===k)?.label || words(k);
    const order=k===sort?' aria-sort="'+(dir==='asc'?'ascending':'descending')+'"':'';
    return '<th scope="col"'+order+'><button type="button" data-mini-sort="'+esc(k)+'">'+esc(label)+icon('sort')+'</button></th>';
  }).join('');
  const body=picked.slice(0,6).map(r=>'<tr>'+cols.map(k=>'<td>'+cell(r,k)+'</td>').join('')+'</tr>').join('');
  const caption=sort?words(sort)+' · '+(dir==='asc'?'ascending':'descending'):'Source order';
  $('#mini-results').innerHTML='<div class="scroll-table"><table class="mini"><thead><tr>'+headings+'</tr></thead><tbody>'+body+'</tbody></table></div>'+
    (picked.length?'':'<p class="empty">No matching board records</p>')+
    '<div class="card-foot">'+icon('clock')+'<span>'+esc(caption)+' · '+nf.format(picked.length)+' records</span></div>';
}

function playerHref(row) {
  if (row.player_id==null || row.player_id==='') {
    if (!row.gsis_id) return '';
    const ds=view?.ds;
    return route('profiles',{gsis_id:row.gsis_id,season:row.season,
      dataset:['sequence_rankings','period_rankings'].includes(ds?.pack)?ds.id:'expanded_player_stats',
      week:['sequence_rankings','period_rankings'].includes(ds?.pack)?row.week:undefined});
  }
  return route('profiles',{player_id:row.player_id,season:row.season});
}
function teamHref(row,key='team') {
  return row[key] && row[key]!=='Multiple teams' ? route('team',{team:row[key],season:row.season}) : '';
}
function cell(row,key) {
  const val=row[key];
  if (val===null || val===undefined || val==='') return '<span class="null" title="Unknown or unavailable">—</span>';
  if (key==='receiver_games' && view?.ds.id.startsWith('reception_long_') && row.week===0 && val>0 && val<5) {
    return esc(val)+' <span class="pill amber" title="Fewer than five player-games with a catch">Small sample</span>';
  }
  if (activeHistoryPack(view?.ds.pack) && typeof val==='number') {
    if (['over_rate','under_rate','observed_hit','coverage','mean_probability','minimum_probability','upper_probability'].includes(key) || row.metric==='Decided side accuracy' && ['value','reference_value'].includes(key)) {
      return esc(new Intl.NumberFormat('en-US',{style:'percent',maximumFractionDigits:2}).format(val));
    }
    if (row.metric==='Decided side accuracy' && ['difference','family_game_low','family_game_high','family_week_low','family_week_high'].includes(key)) {
      return esc(nf.format(100*val)+' pp');
    }
  }
  if (key==='peer' && row.peer_id!=null && row.peer_id!=='') {
    const url=route('profiles',{player_id:row.peer_id,season:row.season,week:row.prior_week,event:row.prior_event});
    return link(url,esc(val),'player-link');
  }
  if (key==='peer_team') return link(teamHref(row,key),esc(val),'team-code');
  if (key==='player' && playerHref(row)) return link(playerHref(row),esc(val),'player-link');
  if ((key==='team'||key==='opponent') && teamHref(row,key)) return link(teamHref(row,key),esc(val),'team-code');
  if (key==='status' || key==='qualification' || key==='state') return statusPill(val);
  if (typeof val==='string' && external(val)) return sourceLink(val,'Open source');
  return esc(display(key,val));
}
function issue(message) {
  return '<div class="load-error" role="alert">'+icon('info')+'<div><strong>Data unavailable</strong><p>'+esc(message)+'</p></div><button class="btn small" type="button" data-retry>Retry</button></div>';
}
function statusHeader() {
  if (!refresh) return '<div class="empty">A verified refresh receipt is unavailable.</div>';
  const r=refresh;
  const overdue=['Refresh overdue','Source issuance stale'].includes(healthState().text) ? stagedStatus() : '';
  return overdue+'<div class="status-grid"><div><small>Release status</small>'+statusPill(r.state)+'</div><div><small>Source check</small><b>'+esc(issued(r.checked_at))+'</b></div><div><small>Board issuance</small><b>'+esc(issued(r.issued_at))+'</b></div><div><small>Source revision</small><code title="'+esc(r.source_revision)+'">'+esc(r.source_revision?.slice(0,12)||'Unknown')+'</code></div></div>'+
    '<p class="state-detail">'+esc(r.detail||'')+' '+(r.lab_run_url ? sourceLink(r.lab_run_url,'Lab refresh')+' · ' : '')+sourceLink(r.upstream_run_url,'Upstream run')+'</p>'+
    '<nav class="note-links" aria-label="December 14 statistical readback">'+
    link(route('leaderboard',{dataset:'grade_editions',week:14,arm:'original'}),'Week 14 Website grades','btn small')+
    link(route('leaderboard',{dataset:'frozen_outcomes'}),'Week 14 Lab lists','btn small')+
    link(route('leaderboard',{dataset:'grade_editions',week:13,arm:'original'}),'Week 13 corrections','btn small')+'</nav>'+orderReview()+weeklyReplication()+balancedPicks()+receptionControls()+selectionReadback();
}
const orderAudit = {"website/full":[["Passing yards","Over",34,59,60,31.6,33.68,0.32],["Passing yards","Under",32,60,60,27.95,29.24,2.76],["Passing TDs","Over",25,60,60,26.19,28.46,-3.46],["Passing TDs","Under",34,56,60,33.36,33.17,0.83],["Completions","Over",30,57,60,30.45,27.53,2.47],["Completions","Under",28,56,60,29.1,26.48,1.52],["Pass attempts","Over",22,57,60,27.23,27.18,-5.18],["Pass attempts","Under",33,56,60,32.31,29.55,3.45],["INT thrown","Over",35,59,60,35.46,36.03,-1.03],["INT thrown","Under",22,45,60,24.31,21.56,0.44],["Rush yards","Over",23,60,60,26.65,26.42,-3.42],["Rush yards","Under",30,60,60,30.74,29.15,0.85],["Rush attempts","Over",22,58,60,24.52,23.98,-1.98],["Rush attempts","Under",29,54,60,29.87,28.73,0.27],["Receptions","Over",37,60,60,27.51,30.13,6.87],["Receptions","Under",37,60,60,30.55,32.92,4.08],["Receiving yards","Over",27,60,60,29.31,30.32,-3.32],["Receiving yards","Under",34,60,60,28.76,31.28,2.72],["Rush + receiving","Over",20,57,60,27.38,26.01,-6.01],["Rush + receiving","Under",32,58,60,29.58,28.98,3.02]],"website/raw":[["Passing yards","Over",34,60,60,31.6,34.49,-0.49],["Passing yards","Under",26,58,60,27.95,27.94,-1.94],["Passing TDs","Over",27,59,60,26.19,27.28,-0.28],["Passing TDs","Under",36,58,60,33.36,33.58,2.42],["Completions","Over",27,55,60,30.45,27.07,-0.07],["Completions","Under",28,59,60,29.1,28.16,-0.16],["Pass attempts","Over",25,56,60,27.23,26.02,-1.02],["Pass attempts","Under",27,55,60,32.31,29.32,-2.32],["INT thrown","Over",37,60,60,35.46,36.15,0.85],["INT thrown","Under",20,45,60,24.31,19.06,0.94],["Rush yards","Over",24,60,60,26.65,27.73,-3.73],["Rush yards","Under",35,59,60,30.74,33.88,1.12],["Rush attempts","Over",22,58,60,24.52,26.97,-4.97],["Rush attempts","Under",27,54,60,29.87,30.71,-3.71],["Receptions","Over",34,60,60,27.51,30.03,3.97],["Receptions","Under",35,60,60,30.55,33.71,1.29],["Receiving yards","Over",30,60,60,29.31,29.96,0.04],["Receiving yards","Under",34,60,60,28.76,30.53,3.47],["Rush + receiving","Over",20,58,60,27.38,26.39,-6.39],["Rush + receiving","Under",26,54,60,29.58,26.54,-0.54]],"website/half":[["Passing yards","Over",33,60,60,31.6,33.15,-0.15],["Passing yards","Under",25,60,60,27.95,27.89,-2.89],["Passing TDs","Over",27,59,60,26.19,28.29,-1.29],["Passing TDs","Under",36,57,60,33.36,33.84,2.16],["Completions","Over",33,57,60,30.45,29.18,3.82],["Completions","Under",27,57,60,29.1,27.83,-0.83],["Pass attempts","Over",22,54,60,27.23,23.49,-1.49],["Pass attempts","Under",33,56,60,32.31,28.3,4.7],["INT thrown","Over",34,59,60,35.46,35.67,-1.67],["INT thrown","Under",20,45,60,24.31,20.06,-0.06],["Rush yards","Over",26,60,60,26.65,26.88,-0.88],["Rush yards","Under",31,60,60,30.74,30.38,0.62],["Rush attempts","Over",24,58,60,24.52,25.72,-1.72],["Rush attempts","Under",29,54,60,29.87,29.72,-0.72],["Receptions","Over",36,60,60,27.51,30.02,5.98],["Receptions","Under",35,60,60,30.55,33.41,1.59],["Receiving yards","Over",26,60,60,29.31,29.94,-3.94],["Receiving yards","Under",30,60,60,28.76,30.61,-0.61],["Rush + receiving","Over",19,58,60,27.38,26.39,-7.39],["Rush + receiving","Under",31,55,60,29.58,27.08,3.92]],"website/fixed_raw":[["Passing yards","Over",36,59,60,31.6,33.68,2.32],["Passing yards","Under",27,60,60,27.95,29.24,-2.24],["Passing TDs","Over",28,60,60,26.19,28.46,-0.46],["Passing TDs","Under",36,56,60,33.36,33.17,2.83],["Completions","Over",33,57,60,30.45,27.53,5.47],["Completions","Under",29,56,60,29.1,26.48,2.52],["Pass attempts","Over",27,57,60,27.23,27.18,-0.18],["Pass attempts","Under",27,56,60,32.31,29.55,-2.55],["INT thrown","Over",36,59,60,35.46,36.03,-0.03],["INT thrown","Under",21,45,60,24.31,21.56,-0.56],["Rush yards","Over",24,60,60,26.65,26.42,-2.42],["Rush yards","Under",35,60,60,30.74,29.15,5.85],["Rush attempts","Over",20,58,60,24.52,23.98,-3.98],["Rush attempts","Under",28,54,60,29.87,28.73,-0.73],["Receptions","Over",33,60,60,27.51,30.13,2.87],["Receptions","Under",35,60,60,30.55,32.92,2.08],["Receiving yards","Over",31,60,60,29.31,30.32,0.68],["Receiving yards","Under",34,60,60,28.76,31.28,2.72],["Rush + receiving","Over",20,57,60,27.38,26.01,-6.01],["Rush + receiving","Under",32,58,60,29.58,28.98,3.02]],"website/fixed_half":[["Passing yards","Over",34,59,60,31.6,33.68,0.32],["Passing yards","Under",25,60,60,27.95,29.24,-4.24],["Passing TDs","Over",27,60,60,26.19,28.46,-1.46],["Passing TDs","Under",35,56,60,33.36,33.17,1.83],["Completions","Over",33,57,60,30.45,27.53,5.47],["Completions","Under",27,56,60,29.1,26.48,0.52],["Pass attempts","Over",21,57,60,27.23,27.18,-6.18],["Pass attempts","Under",33,56,60,32.31,29.55,3.45],["INT thrown","Over",34,59,60,35.46,36.03,-2.03],["INT thrown","Under",21,45,60,24.31,21.56,-0.56],["Rush yards","Over",26,60,60,26.65,26.42,-0.42],["Rush yards","Under",31,60,60,30.74,29.15,1.85],["Rush attempts","Over",23,58,60,24.52,23.98,-0.98],["Rush attempts","Under",29,54,60,29.87,28.73,0.27],["Receptions","Over",36,60,60,27.51,30.13,5.87],["Receptions","Under",35,60,60,30.55,32.92,2.08],["Receiving yards","Over",26,60,60,29.31,30.32,-4.32],["Receiving yards","Under",30,60,60,28.76,31.28,-1.28],["Rush + receiving","Over",19,57,60,27.38,26.01,-7.01],["Rush + receiving","Under",33,58,60,29.58,28.98,4.02]],"history/saved-website":[["Passing yards","Over",20,42,48,21.66,22.63,-2.63],["Passing yards","Under",20,42,48,20.09,20.54,-0.54],["Passing TDs","Over",18,41,48,18.08,19.55,-1.55],["Passing TDs","Under",29,42,48,23.67,25.33,3.67],["Completions","Over",23,41,48,20.75,20.79,2.21],["Completions","Under",22,42,48,20.98,21.12,0.88],["Pass attempts","Over",22,40,48,19.04,22.57,-0.57],["Pass attempts","Under",27,42,48,22.7,24.65,2.35],["INT thrown","Over",28,42,48,24.74,27.71,0.29],["INT thrown","Under",21,38,48,17.26,21.08,-0.08],["Rush yards","Over",22,42,48,18.6,18.98,3.02],["Rush yards","Under",21,42,48,22.46,22.04,-1.04],["Rush attempts","Over",20,42,48,19.06,19.31,0.69],["Rush attempts","Under",22,42,48,21.86,23.2,-1.2],["Receptions","Over",23,42,48,18.75,21.33,1.67],["Receptions","Under",30,42,48,22.09,24.21,5.79],["Receiving yards","Over",19,42,48,19.76,20.81,-1.81],["Receiving yards","Under",29,42,48,21.11,22.47,6.53],["Rush + receiving","Over",20,42,48,21.62,22.65,-2.65],["Rush + receiving","Under",21,42,48,19.64,20.11,0.89]],"history/saved-raw":[["Passing yards","Over",24,42,48,21.66,24.27,-0.27],["Passing yards","Under",17,41,48,20.09,20.28,-3.28],["Passing TDs","Over",17,42,48,18.08,20.05,-3.05],["Passing TDs","Under",29,42,48,23.67,24.88,4.12],["Completions","Over",21,42,48,20.75,20.85,0.15],["Completions","Under",24,42,48,20.98,21.63,2.37],["Pass attempts","Over",20,42,48,19.04,20.03,-0.03],["Pass attempts","Under",23,42,48,22.7,22.5,0.5],["INT thrown","Over",29,42,48,24.74,26.77,2.23],["INT thrown","Under",18,37,48,17.26,18.26,-0.26],["Rush yards","Over",19,42,48,18.6,19.98,-0.98],["Rush yards","Under",26,42,48,22.46,24.71,1.29],["Rush attempts","Over",20,42,48,19.06,21.75,-1.75],["Rush attempts","Under",21,42,48,21.86,24.78,-3.78],["Receptions","Over",21,42,48,18.75,20.97,0.03],["Receptions","Under",26,42,48,22.09,24.38,1.62],["Receiving yards","Over",20,42,48,19.76,20.66,-0.66],["Receiving yards","Under",26,42,48,21.11,23.74,2.26],["Rush + receiving","Over",20,42,48,21.62,22.25,-2.25],["Rush + receiving","Under",20,42,48,19.64,19.41,0.59]],"history/saved-half":[["Passing yards","Over",22,42,48,21.66,23.18,-1.18],["Passing yards","Under",16,42,48,20.09,19.4,-3.4],["Passing TDs","Over",20,42,48,18.08,20.31,-0.31],["Passing TDs","Under",31,42,48,23.67,24.98,6.02],["Completions","Over",23,42,48,20.75,20.99,2.01],["Completions","Under",24,42,48,20.98,20.7,3.3],["Pass attempts","Over",21,42,48,19.04,20.14,0.86],["Pass attempts","Under",26,42,48,22.7,22.99,3.01],["INT thrown","Over",29,42,48,24.74,27.62,1.38],["INT thrown","Under",21,38,48,17.26,19.8,1.2],["Rush yards","Over",20,42,48,18.6,19.39,0.61],["Rush yards","Under",24,42,48,22.46,22.4,1.6],["Rush attempts","Over",20,42,48,19.06,19.99,0.01],["Rush attempts","Under",23,42,48,21.86,23.66,-0.66],["Receptions","Over",22,42,48,18.75,21.38,0.62],["Receptions","Under",27,42,48,22.09,24.48,2.52],["Receiving yards","Over",19,42,48,19.76,20.85,-1.85],["Receiving yards","Under",26,42,48,21.11,23.65,2.35],["Rush + receiving","Over",18,42,48,21.62,23.01,-5.01],["Rush + receiving","Under",22,42,48,19.64,19.77,2.23]],"history/all-p100":[["Passing yards","Over",18,42,48,21.66,19.64,-1.64],["Passing yards","Under",17,40,48,20.09,16.85,0.15],["Passing TDs","Over",18,42,48,18.08,21.46,-3.46],["Passing TDs","Under",24,42,48,23.67,26.42,-2.42],["Completions","Over",19,42,48,20.75,18.8,0.2],["Completions","Under",18,42,48,20.98,18.02,-0.02],["Pass attempts","Over",15,39,48,19.04,15.43,-0.43],["Pass attempts","Under",19,42,48,22.7,22.18,-3.18],["INT thrown","Over",31,42,48,24.74,29.24,1.76],["INT thrown","Under",20,40,48,17.26,21.43,-1.43],["Rush yards","Over",15,42,48,18.6,17.28,-2.28],["Rush yards","Under",22,42,48,22.46,23.29,-1.29],["Rush attempts","Over",16,42,48,19.06,16.66,-0.66],["Rush attempts","Under",19,41,48,21.86,20.61,-1.61],["Receptions","Over",21,42,48,18.75,20.3,0.7],["Receptions","Under",24,42,48,22.09,22.59,1.41],["Receiving yards","Over",20,42,48,19.76,20.29,-0.29],["Receiving yards","Under",20,42,48,21.11,21.6,-1.6],["Rush + receiving","Over",24,42,48,21.62,22.77,1.23],["Rush + receiving","Under",18,42,48,19.64,19.62,-1.62]],"history/all-p000":[["Passing yards","Over",22,42,48,21.66,21.59,0.41],["Passing yards","Under",18,42,48,20.09,20.37,-2.37],["Passing TDs","Over",21,40,48,18.08,18.91,2.09],["Passing TDs","Under",22,42,48,23.67,25.32,-3.32],["Completions","Over",23,41,48,20.75,21.59,1.41],["Completions","Under",21,42,48,20.98,23.28,-2.28],["Pass attempts","Over",22,42,48,19.04,21.78,0.22],["Pass attempts","Under",26,42,48,22.7,24.1,1.9],["INT thrown","Over",25,42,48,24.74,25.28,-0.28],["INT thrown","Under",21,40,48,17.26,17.43,3.57],["Rush yards","Over",18,42,48,18.6,20.78,-2.78],["Rush yards","Under",30,42,48,22.46,25.21,4.79],["Rush attempts","Over",18,42,48,19.06,17.07,0.93],["Rush attempts","Under",19,42,48,21.86,20.12,-1.12],["Receptions","Over",22,42,48,18.75,20.79,1.21],["Receptions","Under",24,42,48,22.09,23.48,0.52],["Receiving yards","Over",20,42,48,19.76,19.97,0.03],["Receiving yards","Under",20,42,48,21.11,20.77,-0.77],["Rush + receiving","Over",18,42,48,21.62,19.9,-1.9],["Rush + receiving","Under",21,42,48,19.64,19.52,1.48]],"history/all-p050":[["Passing yards","Over",18,42,48,21.66,21.4,-3.4],["Passing yards","Under",20,42,48,20.09,18.68,1.32],["Passing TDs","Over",21,42,48,18.08,20.09,0.91],["Passing TDs","Under",27,42,48,23.67,24.83,2.17],["Completions","Over",20,40,48,20.75,20.88,-0.88],["Completions","Under",18,42,48,20.98,21.6,-3.6],["Pass attempts","Over",17,39,48,19.04,17.48,-0.48],["Pass attempts","Under",26,42,48,22.7,23.09,2.91],["INT thrown","Over",30,42,48,24.74,28.45,1.55],["INT thrown","Under",18,42,48,17.26,18.15,-0.15],["Rush yards","Over",15,42,48,18.6,20.33,-5.33],["Rush yards","Under",32,42,48,22.46,24.28,7.72],["Rush attempts","Over",17,42,48,19.06,17.21,-0.21],["Rush attempts","Under",22,42,48,21.86,20.49,1.51],["Receptions","Over",25,42,48,18.75,21.33,3.67],["Receptions","Under",29,42,48,22.09,23.36,5.64],["Receiving yards","Over",22,42,48,19.76,20.82,1.18],["Receiving yards","Under",17,42,48,21.11,21.7,-4.7],["Rush + receiving","Over",18,42,48,21.62,19.91,-1.91],["Rush + receiving","Under",19,42,48,19.64,19.47,-0.47]],"sleeper/player":[["Passing yards","Over",8,12,12,7.55,7.5,0.5],["Passing yards","Under",4,11,12,4.45,4.64,-0.64],["Passing TDs","Over",7,12,12,6.15,6.67,0.33],["Passing TDs","Under",6,12,12,5.85,5.5,0.5],["Completions","Over",7,12,12,5.57,5.92,1.08],["Completions","Under",6,12,12,6.43,6.23,-0.23],["Pass attempts","Over",5,10,12,5.73,4.18,0.82],["Pass attempts","Under",3,12,12,6.27,6.1,-3.1],["INT thrown","Over",8,12,12,6.57,6.69,1.31],["INT thrown","Under",8,12,12,5.43,5.67,2.33],["Rush yards","Over",5,12,12,5.4,5.48,-0.48],["Rush yards","Under",6,12,12,6.12,6.51,-0.51],["Rush attempts","Over",2,12,12,4.3,3.68,-1.68],["Rush attempts","Under",9,12,12,6.98,7.24,1.76],["Receptions","Over",5,12,12,5.82,6.78,-1.78],["Receptions","Under",9,12,12,5.69,6.92,2.08],["Receiving yards","Over",10,12,12,6.8,6.82,3.18],["Receiving yards","Under",7,12,12,4.7,5.03,1.97],["Rush + receiving","Over",6,12,12,5.14,4.57,1.43],["Rush + receiving","Under",7,12,12,5.98,6.0,1.0]],"sleeper/defense":[["Passing yards","Over",10,12,12,7.55,7.46,2.54],["Passing yards","Under",4,12,12,4.45,4.5,-0.5],["Passing TDs","Over",7,12,12,6.15,8.29,-1.29],["Passing TDs","Under",7,12,12,5.85,6.27,0.73],["Completions","Over",5,12,12,5.57,6.07,-1.07],["Completions","Under",7,12,12,6.43,7.0,0.0],["Pass attempts","Over",6,12,12,5.73,6.98,-0.98],["Pass attempts","Under",8,12,12,6.27,8.32,-0.32],["INT thrown","Over",6,12,12,6.57,6.69,-0.69],["INT thrown","Under",5,10,12,5.43,5.0,0.0],["Rush yards","Over",8,12,12,5.4,5.3,2.7],["Rush yards","Under",7,12,12,6.12,6.0,1.0],["Rush attempts","Over",3,12,12,4.3,4.0,-1.0],["Rush attempts","Under",7,12,12,6.98,6.9,0.1],["Receptions","Over",6,12,12,5.82,5.86,0.14],["Receptions","Under",7,12,12,5.69,5.98,1.02],["Receiving yards","Over",8,12,12,6.8,6.72,1.28],["Receiving yards","Under",5,12,12,4.7,4.83,0.17],["Rush + receiving","Over",4,12,12,5.14,4.2,-0.2],["Rush + receiving","Under",6,12,12,5.98,5.62,0.38]],"sleeper/p50d50":[["Passing yards","Over",9,12,12,7.55,7.65,1.35],["Passing yards","Under",5,12,12,4.45,5.57,-0.57],["Passing TDs","Over",7,12,12,6.15,7.63,-0.63],["Passing TDs","Under",7,12,12,5.85,6.57,0.43],["Completions","Over",4,12,12,5.57,6.33,-2.33],["Completions","Under",8,12,12,6.43,8.1,-0.1],["Pass attempts","Over",4,12,12,5.73,4.73,-0.73],["Pass attempts","Under",7,12,12,6.27,6.27,0.73],["INT thrown","Over",9,12,12,6.57,6.05,2.95],["INT thrown","Under",5,12,12,5.43,4.11,0.89],["Rush yards","Over",9,12,12,5.4,6.57,2.43],["Rush yards","Under",5,12,12,6.12,6.58,-1.58],["Rush attempts","Over",4,12,12,4.3,4.03,-0.03],["Rush attempts","Under",6,12,12,6.98,7.2,-1.2],["Receptions","Over",8,12,12,5.82,6.72,1.28],["Receptions","Under",8,12,12,5.69,6.33,1.67],["Receiving yards","Over",8,12,12,6.8,6.93,1.07],["Receiving yards","Under",5,12,12,4.7,4.98,0.02],["Rush + receiving","Over",5,12,12,5.14,5.23,-0.23],["Rush + receiving","Under",3,12,12,5.98,6.0,-3.0]],"sleeper/p75d25":[["Passing yards","Over",9,12,12,7.55,8.4,0.6],["Passing yards","Under",4,12,12,4.45,5.77,-1.77],["Passing TDs","Over",7,12,12,6.15,7.27,-0.27],["Passing TDs","Under",6,12,12,5.85,6.16,-0.16],["Completions","Over",6,12,12,5.57,6.18,-0.18],["Completions","Under",6,12,12,6.43,7.2,-1.2],["Pass attempts","Over",5,10,12,5.73,4.67,0.33],["Pass attempts","Under",7,12,12,6.27,6.5,0.5],["INT thrown","Over",8,12,12,6.57,7.75,0.25],["INT thrown","Under",5,12,12,5.43,5.9,-0.9],["Rush yards","Over",6,12,12,5.4,6.49,-0.49],["Rush yards","Under",4,12,12,6.12,6.97,-2.98],["Rush attempts","Over",3,12,12,4.3,3.85,-0.85],["Rush attempts","Under",8,12,12,6.98,7.04,0.96],["Receptions","Over",7,12,12,5.82,6.65,0.35],["Receptions","Under",9,12,12,5.69,6.75,2.25],["Receiving yards","Over",9,12,12,6.8,7.07,1.93],["Receiving yards","Under",5,12,12,4.7,5.13,-0.13],["Rush + receiving","Over",5,12,12,5.14,4.73,0.27],["Rush + receiving","Under",5,12,12,5.98,5.8,-0.8]],"sleeper/raw":[["Passing yards","Over",6,12,12,7.55,7.41,-1.41],["Passing yards","Under",3,11,12,4.45,4.0,-1.0],["Passing TDs","Over",6,12,12,6.15,6.13,-0.13],["Passing TDs","Under",5,12,12,5.85,5.77,-0.77],["Completions","Over",6,12,12,5.57,5.57,0.43],["Completions","Under",6,12,12,6.43,6.48,-0.48],["Pass attempts","Over",7,12,12,5.73,7.75,-0.75],["Pass attempts","Under",6,12,12,6.27,7.12,-1.12],["INT thrown","Over",7,12,12,6.57,6.61,0.39],["INT thrown","Under",3,6,12,5.43,3.0,0.0],["Rush yards","Over",5,12,12,5.4,5.4,-0.4],["Rush yards","Under",8,12,12,6.12,6.68,1.32],["Rush attempts","Over",4,12,12,4.3,4.42,-0.42],["Rush attempts","Under",9,12,12,6.98,7.22,1.78],["Receptions","Over",7,12,12,5.82,6.54,0.46],["Receptions","Under",7,12,12,5.69,6.64,0.36],["Receiving yards","Over",4,12,12,6.8,6.95,-2.95],["Receiving yards","Under",7,12,12,4.7,5.91,1.09],["Rush + receiving","Over",6,12,12,5.14,6.0,0.0],["Rush + receiving","Under",8,12,12,5.98,7.8,0.2]],"sleeper/fixed":[["Passing yards","Over",7,12,12,7.55,7.41,-0.41],["Passing yards","Under",5,11,12,4.45,4.0,1.0],["Passing TDs","Over",7,12,12,6.15,6.13,0.87],["Passing TDs","Under",6,12,12,5.85,5.77,0.23],["Completions","Over",5,12,12,5.57,5.57,-0.57],["Completions","Under",8,12,12,6.43,6.48,1.52],["Pass attempts","Over",8,12,12,5.73,7.75,0.25],["Pass attempts","Under",6,12,12,6.27,7.12,-1.12],["INT thrown","Over",9,12,12,6.57,6.61,2.39],["INT thrown","Under",3,6,12,5.43,3.0,0.0],["Rush yards","Over",8,12,12,5.4,5.4,2.6],["Rush yards","Under",7,12,12,6.12,6.68,0.32],["Rush attempts","Over",4,12,12,4.3,4.42,-0.42],["Rush attempts","Under",7,12,12,6.98,7.22,-0.22],["Receptions","Over",8,12,12,5.82,6.54,1.46],["Receptions","Under",8,12,12,5.69,6.64,1.36],["Receiving yards","Over",8,12,12,6.8,6.95,1.05],["Receiving yards","Under",6,12,12,4.7,5.91,0.09],["Rush + receiving","Over",4,12,12,5.14,6.0,-2.0],["Rush + receiving","Under",8,12,12,5.98,7.8,0.2]]};
const orderLabels = ["Full", "Raw", "Half", "Raw on full side", "Half on full side", "Full", "Raw", "Half", "Player", "Defense", "Equal mix", "Player", "Defense", "Equal mix", "75% player", "Raw", "Equal mix on raw side"];
const orderBoards = ["Website W5\u201314", "Earlier books W5\u201312", "Sleeper W13\u201314"];

function orderRows(key) {
  return orderAudit[key].map(([name,side,wins,filled,requested,board,pool,gain]) =>
    '<tr><td>'+name+'</td><td>'+side+'</td><td>'+wins+' / '+requested+'</td><td>'+filled+'</td><td>'+board.toFixed(2)+'</td><td>'+pool.toFixed(2)+'</td><td>'+(gain>0?'+':'')+gain.toFixed(2)+'</td></tr>').join('');
}
function orderReview() {
  const dir=repo+'/blob/main/reports/section91/';
  const options=Object.keys(orderAudit).map((key,i)=>'<option value="'+key+'">'+orderBoards[i<5?0:i<11?1:2]+' · '+orderLabels[i]+'</option>').join('');
  return '<aside class="notes"><h3>Did ranking the first six help?</h3>'+
    '<p>Over ten weeks, the full Website adjustment picked 37 reception winners on each side. Randomly ordering the same weekly candidates would average 30.13 Over wins and 32.92 Under wins. Raw points picked 34 Overs and 35 Unders on their own lists.</p>'+
    '<details><summary>Compare both sides across ten categories</summary>'+
    '<label>Board and method <select style="max-width:100%" id="order-method">'+options+'</select></label>'+
    '<p>Board shows expected wins from sampling players on that side across the entire category. Pool samples from the method’s own candidates, keeping its chosen line per player and actual fill. Ranking is confirmed wins minus Pool. Six slots per week, including empty slots.</p>'+
    '<div style="overflow-x:auto"><table><thead><tr><th>Category</th><th>Side</th><th>Wins / slots</th><th>Filled</th><th>Board</th><th>Pool</th><th>Ranking</th></tr></thead><tbody id="order-rows">'+orderRows('website/full')+'</tbody></table></div>'+
    '<p>Earlier books had no common support in W5. Sleeper has only two weeks. These overlapping historical reconstructions cannot establish future accuracy. Anytime TD and chart-PPR lack qualified contracts.</p></details>'+
    '<p>'+link(dir+'README.md','Methods and comparisons')+' · '+link(dir+'attribution.json','All weekly counts')+'</p></aside>';
}
function weeklyReplication() {
  const dir=repo+'/blob/main/reports/section90/';
  return '<aside class="notes"><h3>Weekly comparison · Weeks 13 and 14</h3>'+
    '<p><strong>Rushing yards Under</strong> · The equal mix earned 2 then 3 wins against 4 then 4 for raw. Reordering the raw Under pool by the mix earned 4 then 3. Interception Overs earned 8 of 12 with player history versus 7 with raw.</p>'+
    '<p>Each pair shows confirmed wins in Week 13 and Week 14, with six requested per week. These category lists were reconstructed from pregame Sleeper forecasts on 447 and 478 common lines. They were never issued as tickets.</p>'+
    '<details><summary>Over · Week 13 / Week 14</summary><div style="overflow-x:auto"><table><thead><tr><th>Category</th><th>Raw</th><th>Player</th><th>Defense</th><th>Equal mix</th></tr></thead><tbody>'+
    '<tr><td>Passing yards</td><td>3 / 3</td><td>4 / 4</td><td>4 / 6</td><td>4 / 5</td></tr>'+
    '<tr><td>Passing TDs</td><td>4 / 2</td><td>3 / 4</td><td>4 / 3</td><td>4 / 3</td></tr>'+
    '<tr><td>Completions</td><td>2 / 4</td><td>3 / 4</td><td>2 / 3</td><td>1 / 3</td></tr>'+
    '<tr><td>Pass attempts</td><td>2 / 5</td><td>3 / 2</td><td>3 / 3</td><td>2 / 2</td></tr>'+
    '<tr><td>INT thrown</td><td>2 / 5</td><td>3 / 5</td><td>2 / 4</td><td>4 / 5</td></tr>'+
    '<tr><td>Rush yards</td><td>5 / 0</td><td>2 / 3</td><td>4 / 4</td><td>4 / 5</td></tr>'+
    '<tr><td>Rush attempts</td><td>3 / 1</td><td>2 / 0</td><td>2 / 1</td><td>4 / 0</td></tr>'+
    '<tr><td>Receptions</td><td>2 / 5</td><td>4 / 1</td><td>3 / 3</td><td>6 / 2</td></tr>'+
    '<tr><td>Receiving yards</td><td>2 / 2</td><td>6 / 4</td><td>4 / 4</td><td>5 / 3</td></tr>'+
    '<tr><td>Rush + receiving</td><td>4 / 2</td><td>4 / 2</td><td>3 / 1</td><td>4 / 1</td></tr>'+
    '</tbody></table></div></details>'+
    '<details><summary>Under · Week 13 / Week 14</summary><div style="overflow-x:auto"><table><thead><tr><th>Category</th><th>Raw</th><th>Player</th><th>Defense</th><th>Equal mix</th></tr></thead><tbody>'+
    '<tr><td>Passing yards</td><td>2 / 1</td><td>3 / 1</td><td>1 / 3</td><td>2 / 3</td></tr>'+
    '<tr><td>Passing TDs</td><td>2 / 3</td><td>4 / 2</td><td>4 / 3</td><td>4 / 3</td></tr>'+
    '<tr><td>Completions</td><td>3 / 3</td><td>3 / 3</td><td>4 / 3</td><td>5 / 3</td></tr>'+
    '<tr><td>Pass attempts</td><td>3 / 3</td><td>2 / 1</td><td>4 / 4</td><td>4 / 3</td></tr>'+
    '<tr><td>INT thrown</td><td>2 / 1</td><td>4 / 4</td><td>2 / 3</td><td>2 / 3</td></tr>'+
    '<tr><td>Rush yards</td><td>4 / 4</td><td>1 / 5</td><td>5 / 2</td><td>2 / 3</td></tr>'+
    '<tr><td>Rush attempts</td><td>4 / 5</td><td>4 / 5</td><td>3 / 4</td><td>2 / 4</td></tr>'+
    '<tr><td>Receptions</td><td>3 / 4</td><td>5 / 4</td><td>4 / 3</td><td>4 / 4</td></tr>'+
    '<tr><td>Receiving yards</td><td>2 / 5</td><td>2 / 5</td><td>2 / 3</td><td>2 / 3</td></tr>'+
    '<tr><td>Rush + receiving</td><td>5 / 3</td><td>3 / 4</td><td>3 / 3</td><td>1 / 2</td></tr>'+
    '</tbody></table></div></details>'+
    '<p>'+link(dir+'README.md','Results and limitations')+' · '+link(dir+'historical.md','Earlier weeks')+' · '+link(dir+'status.md','Week 15 source check')+'</p></aside>';
}
function balancedPicks() {
  const dir=repo+'/blob/main/reports/section89/';
  return '<aside class="notes"><h3>First six by category · Weeks 5–14</h3>'+
    '<p>Ten ordinary categories, both sides and 4,648 comparable lines. Each policy could fill six slots per week on each side. Counts are confirmed wins in 60 requested slots. Missing outcomes and empty slots earn no win. Each method chooses its own side and order.</p>'+
    '<p><strong>Receptions</strong> · Full adjustment earned 37 wins on each side. Raw also earned 37 on interception Overs. No method cleared the adjusted comparison across categories.</p>'+
    '<details><summary>Over · confirmed wins out of 60</summary><div style="overflow-x:auto"><table><thead><tr><th>Category</th><th>Raw</th><th>Half</th><th>Full</th></tr></thead><tbody>'+
    '<tr><td>Passing yards</td><td>34</td><td>33</td><td>34</td></tr>'+
    '<tr><td>Passing TDs</td><td>27</td><td>27</td><td>25</td></tr>'+
    '<tr><td>Completions</td><td>27</td><td>33</td><td>30</td></tr>'+
    '<tr><td>Pass attempts</td><td>25</td><td>22</td><td>22</td></tr>'+
    '<tr><td>Interceptions thrown</td><td>37</td><td>34</td><td>35</td></tr>'+
    '<tr><td>Rushing yards</td><td>24</td><td>26</td><td>23</td></tr>'+
    '<tr><td>Rush attempts</td><td>22</td><td>24</td><td>22</td></tr>'+
    '<tr><td>Receptions</td><td>34</td><td>36</td><td>37</td></tr>'+
    '<tr><td>Receiving yards</td><td>30</td><td>26</td><td>27</td></tr>'+
    '<tr><td>Rush + receiving</td><td>20</td><td>19</td><td>20</td></tr>'+
    '</tbody></table></div></details>'+
    '<details><summary>Under · confirmed wins out of 60</summary><div style="overflow-x:auto"><table><thead><tr><th>Category</th><th>Raw</th><th>Half</th><th>Full</th></tr></thead><tbody>'+
    '<tr><td>Passing yards</td><td>26</td><td>25</td><td>32</td></tr>'+
    '<tr><td>Passing TDs</td><td>36</td><td>36</td><td>34</td></tr>'+
    '<tr><td>Completions</td><td>28</td><td>27</td><td>28</td></tr>'+
    '<tr><td>Pass attempts</td><td>27</td><td>33</td><td>33</td></tr>'+
    '<tr><td>Interceptions thrown</td><td>20</td><td>20</td><td>22</td></tr>'+
    '<tr><td>Rushing yards</td><td>35</td><td>31</td><td>30</td></tr>'+
    '<tr><td>Rush attempts</td><td>27</td><td>29</td><td>29</td></tr>'+
    '<tr><td>Receptions</td><td>35</td><td>35</td><td>37</td></tr>'+
    '<tr><td>Receiving yards</td><td>34</td><td>30</td><td>34</td></tr>'+
    '<tr><td>Rush + receiving</td><td>26</td><td>31</td><td>32</td></tr>'+
    '</tbody></table></div></details>'+
    '<p>These are historical category reconstructions at Website lines. Raw uses the provider. Half and Full use the existing matchup adjustment. Original mixed selections remain separate. Anytime TD and chart-PPR still lack comparable contracts.</p>'+
    '<p>'+link(dir+'README.md','Hit rates and coverage')+' · '+link(dir+'probability.md','Probability methods')+' · '+link(dir+'forward.md','Issued results')+'</p></aside>';
}
function receptionControls() {
  const dir=repo+'/blob/main/reports/section88/';
  return '<aside class="notes"><h3>Reception comparisons · Weeks 5–14</h3>'+
    '<p><strong>First six</strong> · Ten of 12 original reception Unders had comparable lines in other games. Seven won, two lost and one remains unknown. That is 70.0% confirmed, against 69.5% for comparable Unders.</p>'+
    '<p><strong>Top 12</strong> · On 21 of 26 matched Unders the Website recorded 16 wins, four losses and one unknown. The 12.35 percentage point lead over peers has a 95% week interval from −6.45 to +32.48 points. Four of five Overs matched, with two wins against 52.2% for peers.</p>'+
    '<details><summary>What did we hold constant?</summary><p>Each pick has equal weight. Comparison lines came from other games in the same week with the same book, threshold and forecast direction. One unknown earns no confirmed win. The first six are part of the Top 12. These exposed historical results do not establish a future advantage.</p>'+
    '<p>Of the 19 Unders with verified history, requiring a projected decline in targets kept 13 wins and three losses. It removed three winners and zero losses. The two-venue check found no simultaneous reception snapshots in the September sample.</p>'+
    '<p>Week 15 · All three original reception Unders have pregame comparisons. No original reception Over was selected. Results await verified final credit.</p></details>'+
    '<p>'+link(dir+'README.md','Evidence and limitations')+' · '+link(dir+'w15-readback.json','Week 15 witness')+'</p></aside>';
}
function selectionReadback() {
  const dir=repo+'/blob/main/reports/section87/';
  return '<aside class="notes"><h3>Selection audit · December 17, 2026</h3>'+
    '<p><strong>Week 14 final statistics</strong> · 490 of 513 Sleeper lines had numerical outcomes. Of these, 260 finished above and 230 below. The supplemental review confirmed 23 inactive cases. The original feed alone leaves 31 unresolved.</p>'+
    '<p><strong>Week 15 pregame</strong> · 631 two-sided Sleeper offers across 16 games. Six met the strict Website comparison rules. The Website used DraftKings for 622 of 636 primary external lines. The independent pregame records below have a different clock from the main release.</p>'+
    '<details><summary>Do reception Unders hold up?</summary>'+
    '<p>In Weeks 5–14 the Website’s original mixed Top 12 contained 26 reception Unders (20 wins, 5 losses, 1 unknown) and 5 reception Overs (2 wins, 3 losses). These were selected positions across ten weeks. No extra picks were added.</p>'+
    '<p>Across 1,101 reception lines with both directions known, the raw provider was right 607 times and the adjusted Website 604 times. The difference is inconclusive. Requiring provider agreement across all first-six categories dropped three winning Unders and no losses. The Over lists were unchanged.</p>'+
    '<p>Week 15 is a separate pregame observation. The three reception Unders in its original Top 12 include two in the first six. These counts establish neither venue settlement nor future accuracy.</p></details>'+
    '<div class="note-links">'+sourceLink(dir+'README.md','Full decision table')+
    sourceLink(dir+'grades/supplemental.json','Week 14 supplemental grades')+
    sourceLink(dir+'2026-w15-witness.json','Week 15 pregame evidence')+'</div></aside>';
}
function rankingStudies() {
  const dir=repo+'/blob/main/reports/ranking-supplement/';
  return '<aside class="notes"><h3>Forecast evidence for these rankings</h3>'+
    '<p>In 2026 Weeks 6–12, the offense–opponent mixture had a 9.088-yard mean absolute error for the first five team carries across 200 team sides. The team’s own recent history scored 9.580 and the league reference scored 9.078. These games were available during development. '+sourceLink(dir+'period-eval.md','Quarter, half and opening-five results')+'</p>'+
    '<p>Matchup corrections reduced the joint 20-yard reception Brier score in zero of four historical season comparisons. The prospective Week 13 extreme-statistics issue covers 419 player targets. '+sourceLink(dir+'extremes-report.md','Individual first-five and longest-catch results')+'</p>'+
    '<div class="note-links">'+sourceLink(dir+'period-eval-w13-issue.json','Week 13 period issuance')+
    sourceLink(dir+'period-eval-market-w13-issue.json','1,569 of 1,647 observed period thresholds issued')+
    sourceLink(dir+'market-w13-source-issue.json','Market and settlement coverage')+
    sourceLink(dir+'rankings.md','Ranking definitions and credit checks')+'</div></aside>';
}
function sourceNotes() {
  return '<aside class="notes"><h3>Publication evidence</h3><p>Research exports expose the fields and qualification in each dataset. Original workbooks and restricted inputs remain in the private migration store.</p>'+
    '<div class="note-links">'+link(repo+'/tree/main/reports','Audit reports','text-link')+
    link(repo+'/tree/main/registry','Experiment & source registries','text-link')+'</div><details><summary>Site credits</summary><p>Dashboard photograph by Mtyson84, showing Lambeau Field in December 2016. Resized and tinted. '+
    sourceLink('https://commons.wikimedia.org/wiki/File:Lambeau_Field_in_December_2016_during_a_game_versus_the_Seattle_Seahawks.jpg','Original photograph (CC0)')+
    '. Barlow Condensed and Inter are licensed under the SIL Open Font License. '+link('./assets/CREDITS.md','Asset credits','text-link')+'</p></details></aside>';
}
function packErrors() {
  return sourceFailures.length?'<div class="alert"><span>'+icon('info')+' Release index checks · '+esc(sourceFailures.join('. '))+'</span></div>':'';
}
function dimensionOptions(key,values,selected) {
  return option('*','All '+(plural[key]||(labels[key]||words(key)).toLowerCase()),selected)+values.map(v=>option(v,display(key,v),selected)).join('');
}
function dimField(key, values, selected, isPeriod=false) {
  const attr=isPeriod?'data-period':'data-filter';
  const label=activeHistoryPack(view?.ds.pack)?({group:'Breakdown',status:'Evidence status',model:'Model',view:'Grade edition'}[key]||labels[key]||words(key)):(labels[key]||words(key));
  return '<label class="control"><span>'+esc(label)+'</span><select '+attr+'="'+esc(key)+'">'+dimensionOptions(key,values,selected)+'</select></label>';
}
function exactMatches(row,params) {
  return fields.every(k=>{
    const v=params.get(k);
    const partValue=(k==='season'||k==='week') ? originPart.get(row)?.[k] : null;
    if (k==='week' && v==='~') return row.week==null && partValue==null;
    return !v || v==='*' || String(row[k]??partValue??'')===v;
  }) && (!params.get('player_id') || String(row.player_id??'')===params.get('player_id'));
}
function syncURL(params) {
  history.replaceState(null,'',route(view.name,Object.fromEntries(params)));
}
function seasonEdition(ds,season) {
  const m=manifests.get(ds.pack);
  return m?.editions?.[season] || m?.seasons?.[season];
}
function rankingEditions(ds,season) {
  if (!['sequence_rankings','period_rankings'].includes(ds.pack)) return;
  const seasons=season==='*' ? unique(ds.partitions.map(p=>p.season)) : [String(season)];
  const editions={};
  for (const year of seasons) {
    const parts=ds.partitions.filter(p=>String(p.season)===year);
    const weeks=unique(parts.map(p=>p.week)).filter(w=>Number(w)>0);
    const source=seasonEdition(ds,year);
    if (!weeks.length || !source) continue;
    editions[year]={
      as_of:source.as_of,revision:source.revision,source_url:source.source_url,
      first_week:Number(weeks[0]),last_week:Number(weeks.at(-1))
    };
  }
  return editions;
}
async function loadLatestCoverage(editions) {
  const coverage=datasets.get('sequence_coverage');
  for (const [year,edition] of Object.entries(editions)) {
    // The coverage row counts completed games even when a player's position is unresolved.
    if (!coverage || seasonEdition(coverage,year)?.revision!==edition.revision) continue;
    const latest=p=>String(p.season)===year && Number(p.week)===edition.last_week;
    const part=coverage.partitions.find(latest);
    if (!part) continue;
    try {
      const [row]=await loadRows(coverage,[part]);
      if (!row || !latest(row) || !Number.isInteger(row.games)) continue;
      edition.last_week_games=row.games;
      edition.coverage_sha256=part.sha256;
      const schedule=datasets.get('games')?.partitions.find(latest);
      if (schedule && schedule.rows>=row.games) {
        edition.scheduled_games=schedule.rows;
        edition.schedule_sha256=schedule.sha256;
      }
    } catch {
      // A missing or unverified coverage partition cannot certify a complete week.
      edition.coverage_status='Game count unavailable';
    }
  }
}
function rankingStamp(year,edition) {
  const {first_week:first,last_week:last,last_week_games:games,scheduled_games:scheduled}=edition;
  const range=first===last ? first : first+'–'+last;
  let coverage=edition.coverage_status;
  if (games!=null) {
    coverage='Week '+last+' · '+games+(scheduled?' of '+scheduled:'')+' games';
    if (games<scheduled) coverage+=' (partial)';
  }
  const revision=edition.revision && 'Rev '+edition.revision.slice(0,8);
  return ['Season '+year,'Week '+range,coverage,issued(edition.as_of),revision].filter(Boolean).join(' · ');
}
function releaseStamp(ds,season,editions=rankingEditions(ds,season)) {
  const m=manifests.get(ds.pack);
  if (!m) return '';
  const name={section85:'Weeks 13 and 14 · statistical grades',section84:'Approved fits and future evidence',section83:'Prospective offers, longest plays and punts',section82:'Recovered market comparisons',section81a:'Historical market terms and playcalling',section81:'Incremental predictive information',section80:'Balanced Over and Under research',section79:'Section 79 selection and forecast-error research',section78:'Extended player and defensive history comparisons',section77:'Registered historical window comparisons',sequence_rankings:'Credited final-game sequences',period_rankings:'Credited quarter and half rankings',ranking_updates:'Official rank-source checks',audit5_leader:'Objective-specific research comparisons',research:'Producer board',studies:'Pinned research study',reviewed:'Pinned reviewed evidence',
    monitoring:'Issued-board monitoring',environment:'Pinned environmental research',laws:'Pinned probability study',
    stability:'Exposed week-block sensitivity',weather_live:'Operational weather',
    tactical:'Fixed defensive and play-by-play research edition',selections:'Prospective Lab-observed selection origin',probability_audit:'Development-exposed probability replay',
    statistical_results:'Prospective statistical grading',
    statistical_shadow:'Pregame statistical thresholds',
    review35:'Reviewed Website and Session C deliveries',
    ticket_sensitivity:'Exposed six-leg probability benchmarks',
    workload_audit:'Registered historical statistical study',repairs:'Later corrected outcome view',
    external:'Versioned external-source study',external_live:'Observed external release availability',
    operations:'Operational source check'}[ds.pack];
  if (editions) {
    const lines=Object.entries(editions).map(([year,edition])=>rankingStamp(year,edition));
    return '<div class="release-stamp">'+icon('layers')+'<span>'+
      (lines.length?lines.map(esc).join('<br>'):'No ranked weeks for this selection')+'</span></div>';
  }
  const seasons=unique(ds.partitions.map(p=>p.season));
  const weeks=unique(ds.partitions.map(p=>p.week));
  const range=(values,unit)=>values.length?unit+' '+values[0]+(values.length>1?'–'+values.at(-1):''):'';
  const edition=seasonEdition(ds,season);
  const asOf=edition?.as_of || ds.as_of, revision=edition?.revision || m.revision;
  const components=[name,edition?'Season '+season:range(seasons,'Season'),range(weeks.filter(w=>!edition || w!=='0'),'Week'),asOf?issued(asOf):'',revision?'Rev '+String(revision).slice(0,8):''].filter(Boolean);
  return '<div class="release-stamp">'+icon('layers')+esc(components.join(' · '))+'</div>';
}
function activeGroup(name) {
  return name==='team'?'Teams':(groups.find(g=>g.pages.includes(name))?.name || 'Research');
}
async function explorer(name,params,token) {
  const [title, ids, description]=sections[name];
  const gsisProfile=name==='profiles' && params.get('gsis_id');
  const candidates=ids.map(id=>datasets.get(id)).filter(ds=>ds && (!gsisProfile || ds.columns.some(c=>c.key==='gsis_id')));
  const active=candidates.find(d=>d.id===params.get('dataset')) || candidates[0];
  // Start each ranking at a comparable cohort. Explicit link filters take precedence.
  if (active && [...params.keys()].every(k=>['dataset','season','week'].includes(k))) {
    const defaults = {
      ...windowDefaults(active),
      ...(['section79','section80','section81','section81a','section82','section83','section84','section85'].includes(active.pack)?{[active.id]:active.default_filters}:{}),
      period_qb_player_yards:{period:'H1',sort:'production_rank'},
      period_rb_player_yards:{period:'H1',sort:'production_rank'},
      rush_five_teams:{position:'RB',side:name==='offense'?'offense':'defense',sort:'rank'},
      rush_five_players:{sort:'rank'},
      reception_long_players:{position:'WR',sort:'rank'},
      reception_long_teams:{position:'WR',side:name==='offense'?'offense':'defense',sort:'rank'},
      reception_threshold_players:{position:'WR',threshold:'20',sort:'rank'},
      reception_threshold_teams:{position:'WR',threshold:'20',side:name==='offense'?'offense':'defense',sort:'rank'},
      ...Object.fromEntries(['period_qb_pass_yards','period_rb_rush_yards','period_team_pass_yards','period_team_rush_yards'].map(id=>[id,{period:'H1',side:name==='offense'?'offense':'defense',sort:'production_rank'}])),
      leader_points:{objective:'MAE',origin:'Website archived literal provider forecasts',view:'revised',category:'pass_yd',sort:'rank'},
      leader_distributions:{objective:'Binary Over Brier',origin:'Audit 5 fixed historical H1 replay',view:'final',category:'all',sort:'rank'},
      leader_ordinary:{origin:'Audit 5 fixed historical H1 replay',view:'final',category:'all',side:'over',sort:'rank'},
      leader_selections:{origin:'Session C frozen H1 retrospective replay',view:'final',category:'all',side:'under',capacity:'12',mask:'Same Website eligibility and side',sort:'rank'},
      leader_confidence:{origin:'Audit 5 fixed historical H1 replay',view:'final',category:'all',side:'chosen',minimum_probability:'0.9',sort:'model'},
      leader_tickets:{origin:'Session C frozen H1 retrospective replay',view:'final',category:'all',side:'under',capacity:'6',mask:'Own procedure at equal weekly capacity',sort:'rank'},
      period_defense:{side:name==='offense'?'offense':'defense',position:'QB',category:'pass_yd',period:'H1',sort:'production_rank'},
      prospective_play_distributions:{category:'plays'},
      h1_grade_diagnostics:{view:'final',category:'all'},
      h1_confidence_thresholds:{view:'final',category:'all',side:'chosen'},
      h1_capacity_editions:{view:'final',side:'under',capacity:'12'},
      integrity_game_groups:{position:'QB',category:'pass_yd',sort:'production_rank'},
      defensive_rank_support:{position:'QB',category:'pass_yd',sort:'reconciled_rank'},
      coherent_player_opportunities:{category:'pass_att',sort:'point',dir:'desc'},
      defense_rank_comparison:{position:'QB',category:'pass_yd',sort:'native_mean_rank'},
      defense:{position:'QB',category:'pass_yd',sort:'rank'},
      current_peer_reference:{position:'QB',category:'pass_yd',model:'OAR-DIAG-v1',sort:'rank'},
      adjusted_defense:{position:'QB',category:'pass_yd',model:'OAR-DIAG-v1',sort:'rank'},
      run_directions:{side:name==='offense'?'offense':'defense',context_type:'location',group:'left',sort:'efficiency_rank'},
      pass_directions:{side:name==='offense'?'offense':'defense',context_type:'position',group:'WR',sort:'efficiency_rank'},
      team_play_efficiency:{side:name==='offense'?'offense':'defense',sort:'epa_rank'},
    };
    for (const [k,v] of Object.entries(defaults[active.id] || {})) params.set(k,v);
  }
  const specialRank=active && ['sequence_rankings','period_rankings'].includes(active.pack);
  if (active?.id==='history_confirmation' && params.has('week') && params.get('week')!=='*' && !new URLSearchParams(location.hash.split('?')[1]).has('objective')) params.delete('objective');
  if (['pick_confirmation','history_confirmation','grade_editions'].includes(active?.id) && !params.has('week')) params.set('week','*');
  if (specialRank && !params.has('week')) params.set('week','0');
  const profileField=gsisProfile?'gsis_id':'player_id';
  const isProfile=name==='profiles' && !!params.get(profileField);
  const isTeam=name==='team' && !!params.get('team');
  const titleText=isTeam ? params.get('team')+' team profile' : isProfile ? ('Player '+params.get(profileField)) : title;
  const noteBlocks=(['rankings','experiments','players'].includes(name)?rankingStudies():'')+(name==='sources'?sourceNotes():'')+(name==='coverage'||name==='status'?packErrors():'');
  const identity=isProfile?'<div class="identity">'+icon('players')+(gsisProfile?'GSIS':'Sleeper')+' player ID <code>'+esc(params.get(profileField))+'</code></div>':'';
  const review=['status','coverage','leaderboard'].includes(name)?releaseClocks():'';
  const header=sectionHeader(name,titleText,description)+identity+review+(name==='status'?statusHeader():'');
  if (!active) {
    page.innerHTML=header+'<section class="panel unavailable"><span class="eyebrow">Coverage</span><h2>No public dataset available</h2><p>'+esc(extraNotes[name] || 'Qualified records for this section are awaiting a public release.')+'</p>'+
      link(route('coverage'),'Inspect coverage','btn small')+'</section>'+noteBlocks;
    return;
  }
  const periods=datasetPeriods(active,params,(name==='profiles' && active.id==='history') || active.id==='top_picks');
  const editions=rankingEditions(active,periods.season);
  if (editions) await loadLatestCoverage(editions);
  if (token!==seq) return;
  const activeEdition=seasonEdition(active,periods.season);
  const sourceForSelection=activeEdition?.source_url || active.source_url;
  const asOfSelection=editions && periods.season==='*'
    ? Object.entries(editions).map(([year,e])=>year+' · '+e.as_of).join(' / ')
    : activeEdition?.as_of || active.as_of;
  const notes='<details class="source-details"><summary>'+icon('source')+'Source &amp; denominator</summary><div><p>'+esc(active.denominator || 'See the row fields and linked source for the measurement definition.')+'</p>'+
    '<dl class="metadata"><div><dt>Qualification</dt><dd>'+esc(prettyStatus(active.status))+'</dd></div><div><dt>Source timestamp</dt><dd>'+esc(asOfSelection || 'Unknown')+'</dd></div><div><dt>Release size</dt><dd>'+nf.format(rowsCount(active))+' records</dd></div></dl>'+
    '<div class="note-links">'+(active.pack==='section81' ?
      sourceLink(repo+'/blob/main/reports/section81/saved-findings.md','Historical method comparisons')+
      sourceLink(repo+'/blob/main/reports/section81/information-findings.md','Opportunity and role results')+
      sourceLink(repo+'/blob/main/reports/section81/saved-inventory.json','Model identities and source qualifications') : '')+
    sourceLink(sourceForSelection,'Versioned source')+(active.complete_sources || []).map(s=>sourceLink(s.download_url,'Download '+s.name)).join('')+(active.manifestUrl?link(active.manifestUrl,'Release index (JSON)','text-link'):'')+'</div></div></details>';
  const leaderboardLinks=name==='leaderboard' ? '<nav class="note-links" aria-label="Leaderboard comparisons">'+[
    ['Week 14 results',{dataset:'grade_editions',week:14,arm:'original'}],
    ...([['Saved exact-line probabilities','incremental_probability'],['Saved fixed-side rankings','incremental_ranking'],['Complete selection policies','incremental_policy']]).filter(([,id])=>datasets.has(id)).map(([label,dataset])=>[label,{dataset}]),
    ...balancedLinks.filter(([,id])=>datasets.has(id)).map(([label,dataset])=>[label,{dataset}]),
    ...pickLinks.filter(([,id])=>datasets.has(id)).map(([label,dataset])=>[label,{dataset}]),
    ['Mixed Top 6 by book',{dataset:'leader_selections',origin:'C v9, last-recorded lines by book and event',category:'all',book:'pinnacle',side:'mixed',capacity:6,sort:'rank'}],
    ['Original first-six Unders',{dataset:'leader_tickets',origin:'Session C frozen H1 retrospective replay',side:'under',capacity:6,view:'final',mask:'Same Website eligibility and side',sort:'rank'}],
    ['90% confidence calls',{dataset:'leader_confidence',origin:'Audit 5 fixed historical H1 replay',category:'all',view:'final',side:'chosen',minimum_probability:0.9}],
    ['Venue settlement',{dataset:'leader_qualifications'}],
  ].map(([label,choice])=>link(route('leaderboard',choice),esc(label),'btn small')).join('')+'</nav>' : '';
  const historyLinks=name==='history-length' ? windowLinks(active, candidates) : '';
  const rankingLinks=name==='rankings' ? '<nav class="note-links" aria-label="Ranking examples">'+[
    ['RB first five allowed',{dataset:'rush_five_teams',position:'RB',side:'defense',sort:'rank'}],
    ['Offense’s opening five',{dataset:'rush_five_teams',position:'ALL',side:'offense',sort:'rank'}],
    ['WR longest catches',{dataset:'reception_long_players',position:'WR',sort:'rank'}],
    ['40-yard receptions allowed',{dataset:'reception_threshold_teams',position:'ALL',side:'defense',threshold:40,sort:'rank'}],
    ['QB passing by half',{dataset:'period_qb_pass_yards',period:'H1',side:'defense',sort:'production_rank'}],
    ['Refresh evidence',{dataset:'ranking_updates'}],
  ].map(([label,q])=>link(route('rankings',q),esc(label),'btn small')).join('')+'</nav>':'';
  const rankingStatus=(name==='rankings' || specialRank)?'<div id="ranking-status" role="status"></div>':'';
  const tabs=candidates.length>1?'<label class="dataset-choice"><span>Dataset</span><select id="dataset-select">'+candidates.map(d=>option(d.id,d.title,active.id)).join('')+'</select></label>':'';
  page.innerHTML=header+'<section class="panel workspace"><div class="workspace-head"><div><div class="eyebrow">'+esc(activeGroup(name))+'</div><h2>'+esc(active.title)+'</h2></div>'+tabs+'</div><p class="dataset-desc">'+esc(active.description || description)+'</p>'+releaseStamp(active,periods.season,editions)+offerEvidenceNote(active,route,link)+leaderboardLinks+addendumLinks(name,active,route,link)+historyLinks+rankingLinks+rankingStatus+notes+
    '<div id="explorer-body"><p class="loading">Loading selected research records…</p></div></section>'+
    (extraNotes[name]?'<p class="scope-note">'+icon('info')+esc(extraNotes[name])+'</p>':'')+noteBlocks;
  if (rankingStatus) drawRankingStatus(token,params.get('season') || periods.season);
  // Dataset selection remains available even if a partition fails verification.
  view={name,params,ds:active,periods,editions,rows:[],page:1,all:false,filtered:[]};
  try {
    const rows=active.localRows || await loadRows(active,periods.parts);
    if (token!==seq) return;
    if (isProfile) {
      view.rows=rows.filter(r=>String(r[profileField]??'')===params.get(profileField));
      if (view.rows.some(r=>r.player)) $('.section-heading h1').textContent=view.rows.find(r=>r.player).player;
    } else if (isTeam) {
      view.rows=rows.filter(r=>String(r.team??'')===params.get('team'));
    } else {
      view.rows=rows;
    }
    initializeControls();
    drawResults();
  } catch (err) {
    if (token!==seq) return;
    $('#explorer-body').innerHTML=issue(err.message);
  }
}
async function drawRankingStatus(token,selected) {
  const ds=datasets.get('ranking_updates');
  let notice='';
  try {
    if (!ds) throw Error('No public ranking source check');
    const rows=await loadRows(ds,ds.partitions.filter(p=>p.season==null || String(p.season)===String(selected) || selected==='*'));
    const last=[...rows].filter(r=>!selected || selected==='*' || String(r.season)===String(selected)).sort((a,b)=>Number(b.season)-Number(a.season) || String(b.checked_at).localeCompare(String(a.checked_at)))[0];
    if (!last) throw Error('Source check unavailable for this season');
    if (/stale|unavailable|degrad|failed|withheld|retained/i.test(last.state || '')) {
      notice=esc(last.state)+' · '+esc(last.reason || 'Using the prior qualified source edition')+' · Last qualified week '+esc(last.last_qualified_week??'unknown');
    }
  } catch(err) {notice=esc(err.message);}
  const el=$('#ranking-status');
  if (token===seq && el && notice) el.innerHTML='<div class="alert">'+icon('info')+notice+' '+link(route('status',{dataset:'ranking_updates'}),'Refresh evidence','text-link')+'</div>';
}
function initializeControls() {
  const {ds,rows,params,periods}=view;
  const keys=new Set(fields.filter(k=>rows.some(r=>r[k]!=null)));
  const periodControls=[];
  const dims=new Map();
  for (const key of fields) {
    if (key==='team' && view.name==='team' && params.get('team')) continue;
    if (key==='player' && view.name==='profiles' && params.get('player_id')) continue;
    if (key==='season' && periods.seasons.length) {
      periodControls.push(dimField(key,periods.seasons,periods.season,true));
    } else if (key==='week' && periods.weeks.length) {
      periodControls.push(dimField(key,periods.weeks,periods.week,true));
    } else if (keys.has(key) || periods.dimensionValues?.[key]?.length) {
      const values=periods.dimensionValues?.[key] || unique(rows.map(r=>r[key]));
      if (values.length) dims.set(key,dimField(key,values,params.get(key)||'*'));
    }
  }
  const primaryFields=['section81a','section82','section83','section84','section85'].includes(ds.pack) ? additionalFilters : ds.pack==='section81' ? incrementalFilters : ds.pack==='section80' ? balancedFilters : ds.pack==='section79' ? pickPrimary : activeHistoryPack(ds.pack) ? windowPrimary(ds) : ds.id.startsWith('leader_') ? ['objective','origin','view','category','model','side','capacity','mask'] : ['sequence_rankings','period_rankings'].includes(ds.pack) ? ['side','position','period','threshold','team'] : commonFields;
  const primary=[...periodControls,...primaryFields.filter(k=>dims.has(k)).map(k=>dims.get(k))];
  if (ds.id.startsWith('reception_long_')) {
    const unit=ds.id==='reception_long_players'?'games':'player-games';
    const thresholds=unique(rows.map(row=>row.receiver_games).filter(n=>n>0));
    const minimum=params.get('min_catch_games') || '*';
    if (minimum!=='*' && !thresholds.includes(minimum)) thresholds.push(minimum);
    primary.push('<label class="control"><span>Minimum '+unit+' with a catch</span><select data-filter="min_catch_games">'+
      option('*','All samples',minimum)+thresholds.map(n=>option(n,n+'+',minimum)).join('')+'</select></label>');
  }
  const secondary=[...dims].filter(([k])=>!primaryFields.includes(k)).map(([,v])=>v);
  const expanded=secondary.some(x=>x.includes(' selected')&&!x.includes('value="*" selected'));
  const links=!ds.localRows && periods.parts.length?'<details class="partition-links"><summary>'+icon('download')+'Partition downloads</summary><ul>'+periods.parts.map(p=>'<li>'+link(partitionUrl(ds,p),esc(p.path))+' <small>('+nf.format(p.rows)+' records)</small></li>').join('')+'</ul></details>':'';
  $('#explorer-body').innerHTML='<div class="filters"><div class="search-row"><label class="searchbox">'+icon('search')+'<input id="q" type="search" autocomplete="off" aria-label="Search selected records" placeholder="Search selected records" value="'+esc(params.get('q')||'')+'"></label>'+
    '<button type="button" class="btn small" data-reset>Reset filters</button></div><div class="filter-row">'+primary.join('')+'</div>'+
    (secondary.length?'<details class="more-filters"'+(expanded?' open':'')+'><summary>'+icon('filter')+'More filters</summary><div class="filter-row">'+secondary.join('')+'</div></details>':'')+'</div>'+
    '<div id="study-visual"></div><div class="result-tools"><span id="result-count" role="status"></span><div><label class="show-columns"><input type="checkbox" id="columns"> All columns</label><button class="btn small" type="button" data-export>'+icon('download')+'Export results</button></div></div>'+
    '<div id="table-wrap"></div><div id="pager" class="pager"></div>'+links;
}
function drawResults() {
  if (!view || !$('#table-wrap')) return;
  const {ds,rows,params}=view;
  const query=(params.get('q')||'').trim().toLocaleLowerCase();
  const minimum=ds.id.startsWith('reception_long_') ? Number(params.get('min_catch_games')) : 0;
  const rowsMatched=rows.filter(r=>(!minimum || r.receiver_games>=minimum) && exactMatches(r,params)&&(!query||Object.values(r).some(v=>v!=null && String(v).toLocaleLowerCase().includes(query))));
  const sort=params.get('sort'), dir=params.get('dir')==='desc'?'desc':'asc';
  if (sort && ds.columns.some(c=>c.key===sort)) rowsMatched.sort((a,b)=>compare(a[sort],b[sort],dir));
  view.filtered=rowsMatched;
  drawStudyVisual();
  const last=Math.max(1,Math.ceil(rowsMatched.length/size));
  view.page=Math.min(Math.max(1,view.page),last);
  const start=(view.page-1)*size;
  const visible=rowsMatched.slice(start,start+size);
  const defaults={
    ...pickColumns,
    ...incrementalColumns,
    ...additionalColumns,
    ...balancedColumns,
    ...windowColumns,
    players:['rank','player','position','team','opponent','category','factor','point'],
    integrity_game_groups:['team','position','category','production_rank','prior_production_rank','known','appearances','group_rank','complete','scheduled_games','efficiency_rank','opportunities'],
    h1_grade_diagnostics:['view','category','model','eligible','available','graded','scored_games','binary_brier','natural_log_loss','calibration_bias'],
    ...Object.fromEntries(['period_qb_player_yards','period_rb_player_yards'].map(id=>[id,['production_rank','player','team','period','total_yards','production','efficiency','known_games','opportunities','verified_zeros']])),
    rush_five_teams:['rank','team','position','reached_five','mean_qualified_yards','partial_appearances','reach_rate','known_games'],
    rush_five_players:['rank','player','team','reached_five','mean_qualified_yards','partial_appearances','reach_rate','known_games'],
    reception_long_players:['rank','player','position','team','mean_player_longest','receiver_games','appearances','zero_reception_appearances','longest','maximum_rank','receptions'],
    reception_long_teams:['rank','team','position','mean_player_longest','receiver_games','appearances','mean_game_longest','games_with_catch','longest','maximum_rank','receptions','known_games'],
    reception_threshold_players:['rank','player','team','threshold','qualifying_receptions','receptions','reception_frequency','appearance_frequency','hit_games'],
    reception_threshold_teams:['rank','team','threshold','qualifying_receptions','receptions','reception_frequency','per_game','hit_games','game_frequency'],
    ...Object.fromEntries(['period_qb_pass_yards','period_rb_rush_yards','period_team_pass_yards','period_team_rush_yards'].map(id=>[id,['production_rank','team','period','yards','production','efficiency','efficiency_rank','known_games']])),
    ranking_updates:['season','state','last_qualified_week','completed_games','checked_at','reason'],
    leader_points:['rank','model','value','signed_bias','scored','games','category','objective','mask'],
    leader_distributions:['rank','model','value','value_state','scored','games','objective','mask'],
    leader_ordinary:['rank','model','side','eligible','issued','wins','losses','observed_hit','coverage','scored'],
    leader_selections:['rank','model','side','capacity','wins','losses','unknown','dnp','observed_hit','unfilled','value'],
    leader_tickets:['rank','model','side','capacity','weeks','tickets_won','tickets_lost','tickets_unresolved','tickets_unfilled','value'],
    leader_confidence:['model','minimum_probability','issued','scored','wins','losses','value','coverage','ci_low','ci_high'],
    leader_qualifications:['objective','category','model','eligible','scored','detail'],
    h1_confidence_thresholds:['view','category','model','side','minimum_probability','issued','graded','graded_games','mean_named_probability_graded','observed_hit','ci_low','ci_high'],
    expanded_target_stages:['category','role','stage','stage_name','status','evidence'],
    expanded_matched_effects:['season','category','period','metric','model','baseline','matched','games','delta','ci_low','ci_high'],
    expanded_fixed_results:['season','category','period','model','eligible','available','scored','games','mae','brier','log_loss','infinite_log_loss'],
    expanded_frozen_controls:['season','week','category','period','eligible','supported','abstained','issued_at'],
    h1_capacity_editions:['season','week','view','model','side','capacity','selected','wins','losses','dnp','unknown','tickets_won'],
    dependence_yards:['category','model','eligible','forecast_available','matched','games','mae','rmse','bias'],
    defensive_rank_support:['team','position','category','native_rank','native_known','appearances','reconciled_known','reconciled_rank','reconciled_rate_rank','group_v2_rank','reconciled_game_min_rank','reconciled_game_max_rank'],
    coherent_player_opportunities:['team','opponent','category','player','point','team_budget','share','p10','p90'],
    corrected_probability_scores:['view','category','arm','eligible','available','scored','brier','log_loss','dnp','unknown'],
    corrected_statistical_selections:['view','model','side','capacity','selected','wins','losses','dnp','unknown','tickets_won','tickets_unresolved'],
    classic_bounds:['category','targets','upper','lower','unsupported_neutral','median_player_game_n','median_distinct_games'],
    rate_factors:['player','team','opponent','category','model','factor','peer_games','status'],
    forward_grading:['week','category','eligible','known','unknown','late','mae','status'],
  };
  const pick=defaults[ds.id];
  const cols=view.all?[...ds.columns]:pick?pick.map(k=>ds.columns.find(c=>c.key===k)).filter(Boolean):ds.columns.slice(0,7);
  if (view.editions) {
    for (const key of ['week','season']) {
      const column=ds.columns.find(c=>c.key===key);
      if (view.periods[key]==='*' && column && !cols.includes(column)) cols.unshift(column);
    }
    if (ds.id.startsWith('reception_long_')) {
      const index=cols.findIndex(c=>c.key==='longest');
      if (index>=0) cols[index]={...cols[index],label:view.periods.week==='0'?'Season maximum (yd)':'Maximum (yd)'};
    }
  }
  const statusColumn=ds.columns.find(c=>c.key==='status');
  if (!view.all && statusColumn && !cols.includes(statusColumn)) cols.push(statusColumn);
  $('#result-count').textContent=nf.format(rowsMatched.length)+' matching '+(rowsMatched.length===1?'record':'records')+' · '+nf.format(rows.length)+' loaded';
  if (!visible.length) {
    $('#table-wrap').innerHTML='<div class="empty"><strong>No matching records</strong><p>Try a different selection or inspect the dataset coverage.</p></div>';
    $('#pager').innerHTML='';
    return;
  }
  $('#table-wrap').innerHTML='<div class="scroll-table" role="region" tabindex="0" aria-label="Scrollable research results"><table><thead><tr>'+cols.map(c=>
    '<th scope="col"'+(c.key===sort?' aria-sort="'+(dir==='desc'?'descending':'ascending')+'"':'')+'><button type="button" data-sort="'+esc(c.key)+'">'+esc(c.label||words(c.key))+icon('sort')+'</button></th>').join('')+
    '<th scope="col" class="open-cell">Evidence</th></tr></thead><tbody>'+visible.map((row,i)=>'<tr>'+cols.map(c=>
      '<td class="'+(typeof row[c.key]==='number'?'num':'')+'">'+cell(row,c.key)+'</td>').join('')+'<td class="open-cell"><button type="button" class="detail-open" data-record="'+String(start+i)+'" aria-label="Inspect record '+String(start+i+1)+'">'+icon('source')+'View</button></td></tr>').join('')+'</tbody></table></div>';
  $('#pager').innerHTML='<span>'+nf.format(start+1)+'–'+nf.format(start+visible.length)+' of '+nf.format(rowsMatched.length)+'</span><div><button type="button" class="btn small" data-pg="prev"'+(view.page===1?' disabled':'')+'>'+icon('left')+'Previous</button><span>Page '+nf.format(view.page)+' / '+nf.format(last)+'</span><button type="button" class="btn small" data-pg="next"'+(view.page===last?' disabled':'')+'>Next'+icon('right')+'</button></div>';
}
function drawStudyVisual() {
  const el=$('#study-visual');
  if (!el || !view) return;
  if (activeHistoryPack(view.ds.pack)) el.innerHTML=windowSummary(view.ds,view.filtered,view.matrixMetric);
  if (view.ds.id==='balanced_policy') el.innerHTML=sideResults(view.filtered);
  if (view.ds.id==='pick_capacity') el.innerHTML=capacityChart(view.filtered,view.params.get('method'));
  if (view.ds.id==='accuracy') el.innerHTML=pilotChart(view.filtered);
  if (view.ds.id==='top_picks') el.innerHTML=ticketSummary(view.filtered,view.params.get('side'));
  if (['reliability','h1_confidence','workload_reliability'].includes(view.ds.id)) {
    el.innerHTML=reliabilityChart(view.filtered,view.plotSeries,view.ds,category=>display('category',category));
  }
}
function detail(row) {
  const ds=view.ds;
  const part=originPart.get(row);
  const edition=seasonEdition(ds,row.season??part?.season);
  const evidenceFile=part?'<p>'+link(partitionUrl(ds,part),'Public source partition','text-link')+'</p><p class="digest">SHA-256 · '+esc(part.sha256||'Unknown')+'</p>':'';
  $('#detail-heading').textContent=row.player || ds.title;
  const tableFields=new Map(ds.columns.map(c=>[c.key,c.label||words(c.key)]));
  for (const key of Object.keys(row)) if (!tableFields.has(key)) tableFields.set(key,labels[key]||words(key));
  $('#detail-content').innerHTML='<div class="detail-intro"><span>'+esc(ds.title)+'</span>'+statusPill(row.status||ds.status)+'</div><dl class="record-fields">'+
    [...tableFields].map(([key,label])=>'<div><dt>'+esc(label)+'</dt><dd>'+(row[key]==null?'Unknown':cell(row,key))+'</dd></div>').join('')+'</dl><div class="detail-notes"><h3>Evidence</h3><p>'+
    esc(ds.denominator||ds.description||'No denominator supplied.')+'</p><p>Source timestamp · '+esc(part?.as_of||edition?.as_of||ds.as_of||'Unknown')+'</p>'+sourceLink(part?.source_url || edition?.source_url || ds.source_url,'Versioned source')+evidenceFile+'</div>'+
    '<div class="detail-links">'+(playerHref(row)?link(playerHref(row),'Player profile','btn small'):'')+(teamHref(row)?link(teamHref(row),'Team evidence','btn small'):'')+'</div>';
  $('#detail').showModal();
}
function exportResults() {
  if (!view) return;
  const {ds,params,filtered,editions=rankingEditions(ds,view.periods.season)}=view;
  const edition=editions?.[view.periods.season];
  const exportObject={dataset:ds.id,editions,
    source_url:edition?.source_url || ds.source_url || null,
    as_of:edition?.as_of || ds.as_of || null,
    denominator:ds.denominator || null,
    partitions:ds.localRows ? [] : view.periods.parts.map(p=>{
      const source=editions?.[p.season];
      return {path:p.path,sha256:p.sha256||null,source_url:p.source_url||source?.source_url||ds.source_url||null,
        as_of:p.as_of||source?.as_of||ds.as_of||null,revision:source?.revision};
    }),
    qualification:ds.status || null,selected_period:{season:view.periods.season,week:view.periods.week},filters:Object.fromEntries(params),
    records:filtered};
  const href=URL.createObjectURL(new Blob([JSON.stringify(exportObject)],{type:'application/json'}));
  const a=document.createElement('a');
  a.href=href; a.download='nfl-lab-'+ds.id+'.json'; a.click();
  setTimeout(()=>URL.revokeObjectURL(href),1000);
}
async function render() {
  const {name,params}=readRoute();
  const token=++seq;
  for (const dialog of document.querySelectorAll('dialog[open]')) dialog.close();
  currentMenus(name);
  if (lastSection!==name) {
    window.scrollTo(0,0);
    if (lastSection) $('#content').focus({preventScroll:true});
  }
  lastSection=name;
  view=null; dashboard=null;
  const title=name==='overview'?'Research dashboard':sections[name]?.[0]||'Section unavailable';
  document.title=title+' · NFL Matchup & Context Lab';
  if (name==='overview') return overview(token);
  if (sections[name]) return explorer(name,params,token);
  page.innerHTML=sectionHeader(name,'Section unavailable','This research section could not be found.')+link(route('overview'),'Research dashboard','btn primary');
}
function runRender() {
  render().catch(err=>{page.innerHTML=issue(err.message);});
}
document.addEventListener('click',event=>{
  const el=event.target.closest('button,a,summary');
  if (el?.matches('.skip')) {event.preventDefault(); $('#content').focus(); return;}
  for (const pop of document.querySelectorAll('.nav-group[open]')) {
    if (!pop.contains(event.target)) pop.open=false;
  }
  if (el?.id==='menu-toggle') return $('#menu').showModal();
  if (el?.dataset.close) return document.getElementById(el.dataset.close)?.close();
  if (event.target.tagName==='DIALOG') {
    const rect=event.target.getBoundingClientRect();
    if (event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom) event.target.close();
  }
  if (!el) return;
  if (el.matches('dialog a')) for (const d of document.querySelectorAll('dialog[open]')) d.close();
  if (el.hasAttribute('data-retry')) return location.reload();
  if (el.dataset.miniSort && dashboard) {
    const k=el.dataset.miniSort;
    dashboard.dir=dashboard.sort===k && dashboard.dir==='asc'?'desc':'asc';
    dashboard.sort=k; renderMiniBoard();
    document.querySelector('[data-mini-sort="'+CSS.escape(k)+'"]')?.focus({preventScroll:true});
    return;
  }
  if (el.dataset.position && dashboard) {dashboard.position=el.dataset.position; return renderMiniBoard();}
  if (!view) return;
  if (el.hasAttribute('data-export')) return exportResults();
  if (el.hasAttribute('data-record')) return detail(view.filtered[Number(el.dataset.record)]);
  if (el.dataset.pg) {view.page+=el.dataset.pg==='next'?1:-1; return drawResults();}
  if (el.dataset.sort) {
    const key=el.dataset.sort;
    const descending=view.params.get('sort')===key ? view.params.get('dir')!=='desc' :
      key==='longest' && view.ds.id.startsWith('reception_long_');
    const dir=descending?'desc':'asc';
    view.params.set('sort',key); view.params.set('dir',dir); view.page=1;
    syncURL(view.params); drawResults();
    document.querySelector('[data-sort="'+CSS.escape(key)+'"]')?.focus({preventScroll:true});
  }
  if (el.hasAttribute('data-reset')) {
    const params=new URLSearchParams();
    for (const k of ['dataset',...(view.name==='profiles'?['player_id','gsis_id']:[]),...(view.name==='team'?['team']:[])]) if (view.params.get(k)) params.set(k,view.params.get(k));
    syncURL(params); runRender();
  }
});
document.addEventListener('keydown',e=>{
  if (e.key==='Escape') for (const pop of document.querySelectorAll('.nav-group[open]')) {pop.open=false;pop.querySelector('summary').focus();}
});
document.addEventListener('input',e=>{
  if (dashboard && e.target.id==='mini-query') {
    dashboard.query=e.target.value;
    renderMiniBoard();
    return;
  }
  if (!view || e.target.id!=='q') return;
  const q=e.target.value;
  if (q) view.params.set('q',q); else view.params.delete('q');
  view.page=1; syncURL(view.params); drawResults();
});
document.addEventListener('change',e=>{
  if (e.target.id==='order-method') { $('#order-rows').innerHTML=orderRows(e.target.value); return; }
  if (!view) return;
  const el=e.target;
  if (el.id==='plot-series') {view.plotSeries=el.value; drawStudyVisual(); $('#plot-series')?.focus({preventScroll:true}); return;}
  if (el.id==='columns') {view.all=el.checked;return drawResults();}
  if (el.id==='matrix-measure') {
    view.matrixMetric=el.value;
    drawStudyVisual();
    document.getElementById('matrix-measure')?.focus();
    return;
  }
  if (el.id==='dataset-select') {
    const p=new URLSearchParams();
    p.set('dataset',el.value);
    for (const key of ['player_id','gsis_id',...(view.name==='team'?['team']:[])]) if (view.params.has(key)) p.set(key,view.params.get(key));
    syncURL(p); return runRender();
  }
  if (el.dataset.period) {
    view.params.set(el.dataset.period,el.value);
    if (el.dataset.period==='season') view.params.delete('week');
    syncURL(view.params); return runRender();
  }
  if (el.dataset.filter) {
    if (el.value==='*') view.params.delete(el.dataset.filter); else view.params.set(el.dataset.filter,el.value);
    view.page=1; syncURL(view.params);
    if (view.ds.partition_fields?.includes(el.dataset.filter)) return runRender();
    drawResults();
  }
});
makeMenu();
await loadCatalogue();
registerStatus();
const health=healthState();
$('#health-dot').className='health-dot '+health.kind;
$('#mast-status').textContent=health.kind==='warning'?health.text:'System status';
window.addEventListener('hashchange',runRender);
runRender();
