import {esc, nf} from './store.js';

const controls = {none:'No adjustment',half:'Half Classic',full:'Full Classic',pilot:'Opportunity-rate pilot'};

export function pilotChart(rows) {
  const cohort = rows.filter(r=>r.model==='OAR-DIAG-v1' && r.category==='pass_yd' &&
    r.cohort==='W6–12 passing yards · matched pilot' && r.week==null);
  if (cohort.length!==4 || new Set(cohort.map(r=>r.arm)).size!==4 || new Set(cohort.map(r=>r.known)).size!==1) return '';
  if (cohort.some(r=>!Object.hasOwn(controls,r.arm) || !Number.isInteger(r.known) || !Number.isInteger(r.games) || !Number.isFinite(r.mae) || r.mae<0)) return '';
  const max=Math.max(...cohort.map(r=>r.mae));
  return '<figure class="evidence-chart"><figcaption><h3>Passing-yard pilot</h3><p>W6–12 mean absolute error in yards. Lower values indicate smaller errors. All four methods share '+nf.format(cohort[0].known)+' known outcomes across '+nf.format(cohort[0].games)+' games.</p></figcaption>'+
    '<div class="method-bars">'+cohort.map(r=>'<div><span>'+esc(controls[r.arm])+'</span><div class="method-track"><i style="width:'+String(max ? 100*r.mae/max : 0)+'%"></i></div><b>'+r.mae.toFixed(3)+'</b></div>').join('')+'</div><small>Development-exposed retrospective evaluation</small></figure>';
}
export function ticketSummary(rows,selectedSide) {
  const side=selectedSide==='over'?'over':'under';
  const sums=new Map();
  const cases=rows.filter(x=>x.side===side);
  if (new Set(cases.map(r=>JSON.stringify([r.season,r.model]))).size!==1) return '';
  for (const r of cases) {
    const counts=[r.hit,r.miss,r.unresolved,r.push,r.dnp];
    if (!Number.isInteger(r.week) || counts.some(n=>!Number.isInteger(n)||n<0)) return '';
    if (!sums.has(r.strength)) sums.set(r.strength,{weeks:new Set(),hit:0,miss:0,unknown:0,push:0,dnp:0,allHit:0,pending:0});
    const s=sums.get(r.strength);
    const event=[r.season,r.week,r.model].join('/');
    if (s.weeks.has(event)) return '';  // Multiple source variants require a narrower cohort.
    s.weeks.add(event);
    s.hit+=r.hit; s.miss+=r.miss; s.unknown+=r.unresolved; s.push+=r.push; s.dnp+=r.dnp;
    if (r.all_six_hit===true) s.allHit++;
    if (r.all_six_hit==null) s.pending++;
  }
  if (!sums.size) return '';
  return '<figure class="evidence-chart"><figcaption><h3>Top 12 '+(side==='under'?'Under':'Over')+' controls</h3><p>Statistical grades by strength on the selected weeks. Each setting uses its own saved ordered list.</p></figcaption><div class="ticket-cards">'+
    [...sums].sort(([a],[b])=>Number(a)-Number(b)).map(([strength,s])=>'<div><h4>'+esc(({'0':'No adjustment','0.5':'Half Classic','1':'Full Classic'})[strength]||strength)+'</h4><strong>'+s.hit+'–'+s.miss+'</strong><span>hits–misses · '+s.unknown+' unresolved</span><span>'+s.push+' pushes · '+s.dnp+' DNPs</span><p>First six all hit in <b>'+s.allHit+' of '+s.weeks.size+'</b> weeks'+(s.pending?' · '+s.pending+' unresolved tickets':'')+'</p></div>').join('')+'</div></figure>';
}
const probabilityPercent = new Intl.NumberFormat('en-US', {style:'percent', maximumFractionDigits:1});
const bounded = n => Number.isFinite(n) && n >= 0 && n <= 1;
const formattedProbability = n => bounded(n) ? probabilityPercent.format(n) : '—';
const binLabel = b => `${Math.round(100*b.lower)}–${Math.round(100*b.upper)}%`;

const reliabilitySources = {
  reliability: {
    description:'Session B’s frozen Leaf estimates group played outcomes by category and side. Over, Under and push have separate series.',
    preferred:r=>r.category==='pass_td' && r.side==='Over',
  },
  h1_confidence: {
    description:'The 2026 Weeks 9–12 historical replay groups saved exact-offer probabilities by selection cohort. Whiskers show the available 95% game-cluster interval for the observed hit rate.',
    preferred:r=>r.cohort==='All available external offers' && r.category==='rec' && r.model==='1_cal' && r.side==='over',
  },
  workload_reliability: {
    description:'These empirical estimates measure how often players exceeded a fixed statistical threshold in observed offensive appearances. Each series has its own role, threshold and evaluation window.',
    preferred:r=>r.period==='2023–2025' && r.position==='QB' && r.category==='attempts' && r.model==='threshold-player-empirical-v1',
  },
};

function seriesFields(id, row) {
  if (id==='workload_reliability') return [row.period,row.position,row.category,`Over ${row.threshold}`,row.model];
  if (id==='h1_confidence') return [row.period ?? '2026 W9–12',row.cohort,row.category,row.side,row.model];
  return [row.period,row.category,row.side,row.model];
}

function seriesLabel(id, row, fields, categoryLabel) {
  const terms=fields.slice();
  const categoryIndex=id==='reliability' ? 1 : 2;
  terms[categoryIndex]=row.category==='All' ? 'All categories' : categoryLabel(row.category);
  if (id!=='workload_reliability') {
    const sideIndex=id==='reliability' ? 2 : 3;
    terms[sideIndex]=row.side.charAt(0).toUpperCase()+row.side.slice(1);
  }
  if (id==='h1_confidence') {
    const [arm,method]=row.model.split('_');
    const strength={'0':'No adjustment','0.5':'Half Classic','1':'Full Classic'}[arm];
    const procedure=method==='raw' ? 'raw probabilities' : method==='cal' ? 'W8 intercept or raw fallback'
      : method==='rank' ? 'fixed Website sides' : 'probability selector';
    if (strength) terms[terms.length-1]=strength+' · '+procedure+' ('+row.model+')';
  }
  return terms.join(' · ');
}

function probabilityBin(id, row) {
  if (id!=='workload_reliability') return row;
  const range = /^(\d+)–(\d+)%$/.exec(row.probability_bin);
  if (!range) return null;
  return {lower:Number(range[1])/100, upper:Number(range[2])/100, n:row.cases,
    mean_probability:row.mean_probability, observed_rate:row.observed_fraction};
}

function reliabilityBinsTable(bins, clusterIntervals) {
  const columns=['Forecast bin','Known cases','Mean forecast','Observed frequency'];
  if (clusterIntervals) columns.push('95% game-cluster interval','Outcome unknown','DNP');
  const body=bins.map(b=>{
    const cells=[binLabel(b),nf.format(b.n),formattedProbability(b.mean_probability),formattedProbability(b.observed_rate)];
    if (clusterIntervals) cells.push(bounded(b.ci_low) && bounded(b.ci_high) ? `${formattedProbability(b.ci_low)}–${formattedProbability(b.ci_high)}` : 'Unavailable',nf.format(b.unknown),nf.format(b.dnp));
    return '<tr>'+cells.map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>';
  }).join('');
  return '<details class="chart-bins"><summary>Inspect '+bins.length+' probability bins</summary><div class="scroll-table" tabindex="0" role="region" aria-label="Bins for the selected comparison"><table><thead><tr>'+
    columns.map(c=>'<th scope="col">'+esc(c)+'</th>').join('')+'</tr></thead><tbody>'+body+'</tbody></table></div></details>';
}

export function reliabilityChart(rows, selected, dataset, categoryLabel) {
  const id=dataset.id;
  const source=reliabilitySources[id];
  if (!rows.length || !source) return '';
  const series=new Map();
  let preferred;
  for (const row of rows) {
    const fields=seriesFields(id,row);
    const key=JSON.stringify(fields);
    if (!series.has(key)) series.set(key,{label:seriesLabel(id,row,fields,categoryLabel),bins:[]});
    series.get(key).bins.push(probabilityBin(id,row));
    if (source.preferred(row)) preferred=key;
  }
  const selection=series.has(selected) ? selected : preferred ?? series.keys().next().value;
  const {label,bins}=series.get(selection);
  if (bins.some(b=>!b || !bounded(b.lower) || !bounded(b.upper) || b.lower>=b.upper || !Number.isInteger(b.n) || b.n<0 ||
    (b.n>0 && (!bounded(b.mean_probability) || !bounded(b.observed_rate))))) return '';
  bins.sort((a,b)=>a.lower-b.lower);
  if (bins.some((b,i)=>i>0 && b.lower<bins[i-1].upper)) return '';
  const populated=bins.filter(b=>b.n>0);
  const x=n=>50+n*320, y=n=>183-n*154;
  const ticks=[0,.25,.5,.75,1];
  const lines=ticks.map(n=>'<path d="M50 '+y(n)+'H370 M'+x(n)+' 29V183" stroke="#e3e8e8"/><text x="44" y="'+(y(n)+4)+'" text-anchor="end">'+n*100+'%</text><text x="'+x(n)+'" y="200" text-anchor="middle">'+n*100+'%</text>').join('');
  const clusterIntervals=id==='h1_confidence';
  const points=populated.map(b=>{
    const px=x(b.mean_probability);
    const tip=binLabel(b)+' · '+nf.format(b.n)+' known · mean '+formattedProbability(b.mean_probability)+' · observed '+formattedProbability(b.observed_rate);
    let interval='';
    if (clusterIntervals && bounded(b.ci_low) && bounded(b.ci_high) && b.ci_low<=b.ci_high) {
      const top=y(b.ci_high), bottom=y(b.ci_low);
      interval='<path class="bin-interval" stroke="#668779" fill="none" d="M'+px+' '+top+'V'+bottom+' M'+(px-3)+' '+top+'h6 M'+(px-3)+' '+bottom+'h6"/>';
    }
    return '<g>'+interval+'<circle cx="'+px+'" cy="'+y(b.observed_rate)+'" r="4.5" stroke="#fff" fill="#246448"><title>'+esc(tip)+'</title></circle></g>';
  }).join('');
  const title='Observed frequency versus mean predicted probability';
  const options=[...series].map(([k,s])=>'<option value="'+esc(k)+'"'+(selection===k?' selected':'')+'>'+esc(s.label)+'</option>').join('');
  const size=populated.reduce((n,b)=>n+b.n,0);
  const qualification=id==='reliability' ? bins[0].status : dataset.status;
  return '<figure class="evidence-chart reliability-chart" data-study="'+esc(id)+'"><figcaption><h3>Reliability diagram</h3><p>'+esc(source.description)+' The diagonal marks equal predicted and observed frequencies.</p></figcaption>'+
    '<label class="plot-choice">Comparison<select id="plot-series">'+options+'</select></label>'+
    '<svg viewBox="0 0 399 225" role="img" aria-label="'+esc(title+' · '+label)+'"><title>'+esc(title+' · '+label)+'</title><text x="50" y="16">Observed frequency</text>'+lines+'<path d="M50 183 370 29" stroke="#85958e" stroke-dasharray="4 4"/>'+points+'<text x="210" y="221" text-anchor="middle">Mean predicted probability</text></svg>'+
    '<small><b>'+esc(label)+'</b><br>'+nf.format(size)+' known '+(size===1?'observation':'observations')+' across '+populated.length+' populated '+(populated.length===1?'bin':'bins')+' · '+esc(qualification||'Retrospective')+'</small>'+reliabilityBinsTable(bins,clusterIntervals)+'</figure>';
}
