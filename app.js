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
    '</div></div>'+(base?.as_of?'<div class="hero-stamp">'+icon('clock')+'Board issued · '+esc(issued(base.board_issued||base.as_of))+'</div>':'')+'</section>'+stagedStatus()+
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
    link(route('leaderboard',{dataset:'grade_editions',week:13,arm:'original'}),'Week 13 corrections','btn small')+'</nav>'+weeklyReplication()+balancedPicks()+receptionControls()+selectionReadback();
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
  if (['pick_confirmation','history_confirmation','grade_editions'].includes(active?.id) && !params.has('week')) params.set('week','*');
  if (specialRank && !params.has('week')) params.set('week','0');
  const profileField=gsisProfile?'gsis_id':'player_id';
  const isProfile=name==='profiles' && !!params.get(profileField);
  const isTeam=name==='team' && !!params.get('team');
  const titleText=isTeam ? params.get('team')+' team profile' : isProfile ? ('Player '+params.get(profileField)) : title;
  const noteBlocks=(['rankings','experiments','players'].includes(name)?rankingStudies():'')+(name==='sources'?sourceNotes():'')+(name==='coverage'||name==='status'?packErrors():'');
  const identity=isProfile?'<div class="identity">'+icon('players')+(gsisProfile?'GSIS':'Sleeper')+' player ID <code>'+esc(params.get(profileField))+'</code></div>':'';
  const header=sectionHeader(name,titleText,description)+identity+(name==='status'?statusHeader():'');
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
