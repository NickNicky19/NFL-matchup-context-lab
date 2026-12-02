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
export function reliabilityChart(rows, selected='') {
  const series=new Map();
  for (const row of rows) {
    const key=JSON.stringify([row.category,row.model,row.side,row.period]);
    if (!series.has(key)) series.set(key,[]);
    series.get(key).push(row);
  }
  if (!series.size) return '';
  if (!series.has(selected)) selected=[...series.keys()].find(k=>series.get(k)[0].side==='Over' && series.get(k)[0].category==='pass_td') || series.keys().next().value;
  const bins=series.get(selected).slice().sort((a,b)=>a.lower-b.lower);
  const valid=bins.filter(r=>r.n>0 && Number.isFinite(r.mean_probability) && Number.isFinite(r.observed_rate) && r.mean_probability>=0 && r.mean_probability<=1 && r.observed_rate>=0 && r.observed_rate<=1);
  const x=v=>50+v*320, y=v=>183-v*154;
  const ticks=[0,.25,.5,.75,1];
  const lines=ticks.map(n=>'<path d="M50 '+y(n)+'H370 M'+x(n)+' 29V183" stroke="#e3e8e8"/><text x="44" y="'+(y(n)+4)+'" text-anchor="end">'+n*100+'%</text><text x="'+x(n)+'" y="200" text-anchor="middle">'+n*100+'%</text>').join('');
  const points=valid.map(r=>'<circle cx="'+x(r.mean_probability)+'" cy="'+y(r.observed_rate)+'" r="4.5" stroke="#fff" fill="#246448"><title>'+esc(r.lower*100+'–'+r.upper*100+'% · n = '+r.n+' · mean '+(r.mean_probability*100).toFixed(1)+'% · observed '+(r.observed_rate*100).toFixed(1)+'%')+'</title></circle>').join('');
  const title='Observed frequency versus mean predicted probability';
  return '<figure class="evidence-chart reliability-chart"><figcaption><h3>Reliability diagram</h3><p>Each point represents a populated forecast bin. The diagonal marks equal predicted and observed frequencies. Empty bins remain in the results table.</p></figcaption>'+
    '<label class="plot-choice">Comparison<select id="plot-series">'+[...series.entries()].map(([k,rs])=>'<option value="'+esc(k)+'"'+(selected===k?' selected':'')+'>'+esc([rs[0].category,rs[0].model,rs[0].side,rs[0].period].filter(Boolean).join(' · '))+'</option>').join('')+'</select></label>'+
    '<svg viewBox="0 0 399 225" role="img" aria-label="'+title+'"><title>'+title+'</title><text x="50" y="16">Observed frequency</text>'+lines+'<path d="M50 183 370 29" stroke="#85958e" stroke-dasharray="4 4"/>'+points+'<text x="210" y="221" text-anchor="middle">Mean predicted probability</text></svg>'+
    '<small>'+nf.format(valid.reduce((n,r)=>n+r.n,0))+' observations across '+valid.length+' populated bins · '+esc(bins[0].status||'Retrospective')+'</small></figure>';
}
