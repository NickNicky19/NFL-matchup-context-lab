const indices = [
  ['section85','./data/section85/index.json'],
  ['section84','./data/section84/index.json'],
  ['section83','./data/section83/index.json'],
  ['section82','./data/section82/index.json'],
  ['section81a','./data/section81a/index.json'],
  ['section81','./data/section81/index.json'],
  ['section80','./data/section80/index.json'],
  ['section77','./data/section77/index.json'],
  ['section79','./data/section79/index.json'],
  ['section78','./data/section78/index.json'],
  ['sequence_rankings','./data/sequence_rankings/index.json'],
  ['period_rankings','./data/period_rankings/index.json'],
  ['ranking_updates','./data/ranking_updates/index.json'],
  ['research', './data/research/manifest.json'],
  ['audit5_leader', './data/audit5_leader/index.json'],
  ['audit4', './data/audit4/index.json'],
  ['weekly_play', './data/weekly_play_research/index.json'],
  ['supplement','./data/supplement/index.json'],
  ['rank_support','./data/rank-support/manifest.json'],
  ['periods','./data/periods/index.json'],
  ['play_grades','./data/play_grades/index.json'],
  ['tactical', './data/tactical/index.json'],
  ['stability', './data/stability/index.json'],
  ['studies', './data/studies/index.json'],
  ['monitoring', './data/monitoring/index.json'],
  ['laws', './data/laws/manifest.json'],
  ['reviewed', './data/reviewed/manifest.json'],
  ['environment', './data/environment/index.json'],
  ['weather_live', './data/weather_live/index.json'],
  ['selections', './data/selections/index.json'],
  ['probability_audit', './data/probability_audit/manifest.json'],
  ['statistical_results', './data/statistical_results/index.json'],
  ['statistical_shadow', './data/statistical_shadow/index.json'],
  ['review35', './data/review35/index.json'],
  ['ticket_sensitivity', './data/ticket_sensitivity/index.json'],
  ['workload_audit', './data/workload_audit/index.json'],
  ['repairs', './data/repairs/index.json'],
  ['external', './data/external/index.json'],
  ['external_live', './data/external_live/index.json'],
  ['operations', './data/operations/index.json'],
];
export const datasets = new Map();
export const manifests = new Map();
export const sourceFailures = [];
export let refresh = null;

export const nf = new Intl.NumberFormat('en-US', {maximumFractionDigits: 4});
const sortText = new Intl.Collator('en-US', {numeric: true, sensitivity: 'base'});
const cache = new Map();
export const originPart = new WeakMap();
const inFlight = new Map();
let cacheBytes = 0;
const cacheLimit = 24 * 1024 * 1024;
export const rowsCount = ds => ds.partitions.reduce((n, p) => n + p.rows, 0);

export function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
}
export function external(value) {
  try {
    const u = new URL(value);
    return u.protocol === 'https:' && !u.username && !u.password ? u.href : '';
  } catch {return '';}
}
function internal(path, base) {
  const u = new URL(path, base);
  if (u.origin !== location.origin || !u.href.startsWith(new URL('.', base).href)) throw Error('Invalid research partition path');
  return u.href;
}
export function partitionUrl(ds, part) {
  return internal(part.path, ds.manifestUrl);
}
export function words(value) {
  return String(value ?? '').replace(/_/g,' ').replace(/^./, c => c.toUpperCase());
}
export function format(value) {
  if (value === null || value === undefined || value === '') return 'Unknown';
  if (typeof value === 'object') return JSON.stringify(value);
  if (typeof value === 'number') {
    if (value!==0 && Math.abs(value)<0.0001) return value.toPrecision(4);
    return nf.format(value);
  }
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  return String(value);
}
export function issued(value) {
  if (!value) return 'Unknown';
  const date = new Date(value);
  return Number.isNaN(+date) ? String(value) : date.toLocaleString('en-US', {timeZone:'America/Chicago',month:'short',day:'numeric',year:'numeric',hour:'numeric',minute:'2-digit',timeZoneName:'short'});
}
export function route(name, params = {}) {
  const query = new URLSearchParams(Object.entries(params).filter(([, v])=>v !== undefined && v !== null && v !== ''));
  return '#/' + name + (query.size ? '?' + query.toString() : '');
}
export function readRoute() {
  const hash = location.hash.replace(/^#\/?/, '');
  const split = hash.indexOf('?');
  const name = split < 0 ? hash : hash.slice(0,split);
  return {name:name || 'overview', params:new URLSearchParams(split < 0 ? '' : hash.slice(split+1))};
}
export function compare(a, b, dir = 'asc') {
  if (a == null || a === '') return b == null || b === '' ? 0 : 1;
  if (b == null || b === '') return -1;
  const decimal = /^[-+]?(?:\d+(?:\.\d*)?|\.\d+)$/;
  const bothNumeric = [a,b].every(x => typeof x === 'number' || decimal.test(String(x)));
  const sign = bothNumeric ? Number(a) - Number(b) : sortText.compare(String(a),String(b));
  return dir === 'asc' ? sign : -sign;
}
const presentation = {
  reception_long_players: {rank:'Average rank',mean_player_longest:'Average longest catch (yd)',receiver_games:'Games with a catch',maximum_rank:'Maximum rank'},
  reception_long_teams: {rank:'Average rank',mean_player_longest:'Average longest catch per receiver (yd)',receiver_games:'Player-games with a catch',games_with_catch:'Team games with a catch',maximum_rank:'Maximum rank'},
  players: {rank:'Matchup difficulty rank (1 toughest)'},
  rate_factors: {rank:'Experimental matchup difficulty rank (1 toughest)'},
  defense: {rank:'Production allowed rank (per known player-game)',rate_rank:'Efficiency rank (per opportunity)'},
  adjusted_defense: {rank:'Opponent-adjusted efficiency rank'},
};
const definitions = {
  reception_long_players:'The primary rank uses the player’s average longest reception in games with at least one catch. Catchless appearances are counted separately. Sort by maximum to compare single longest catches. Filtering keeps the original ranks.',
  reception_long_teams:'The primary rank averages the longest catch for each player in each game with a catch. The team-game average counts one maximum per game with a catch. Filtering keeps the original ranks.',
  players:'Compare players within one position and category. A factor of 1.10 increases the numerical base by 10%. A higher interception factor indicates greater interception pressure. Original points and factors are shown at their source issuance.',
  defense:'Native Website history. Production allowed is a mean per known opposing player-game. Efficiency pools production across matched positive opportunities. More interceptions represent greater pressure. The original Week 13 file has no explicit zero among its 9,370 known outcomes. The rank support table compares original observations with later reconciled credits.',
  adjusted_defense:'Observed production divided by expected production at prior player rates and observed workload, shrunk by distinct peer games. Compare one model, position and category at a time. For interceptions higher pressure ranks first.',
};
async function loadManifest(kind, path) {
  const url = new URL(path, document.baseURI);
  const response = await fetch(url, {cache:'no-cache'});
  if (!response.ok) throw Error(kind + ' index returned HTTP ' + response.status);
  const index = await response.json();
  if (index.schema_version!==1) throw Error(kind + ' index schema is unsupported');
  if (!Array.isArray(index.datasets)) throw Error(kind + ' index has no dataset list');
  const checked = [];
  for (const ds of index.datasets) {
    if (!ds.id || !Array.isArray(ds.partitions) || !Array.isArray(ds.columns)) throw Error('Incomplete dataset in ' + kind);
    if (checked.some(entry=>entry.id===ds.id) || datasets.has(ds.id)) throw Error('Duplicate public dataset ID ' + ds.id);
    for (const part of ds.partitions) {
      if (!Number.isSafeInteger(part.rows) || part.rows < 0) throw Error('Invalid partition count in ' + ds.id);
      internal(part.path, url);
    }
    const columns = ds.columns.map(c=> typeof c === 'string' ? {key:c,label:words(c)} : c);
    if (columns.some(c=>typeof c.key !== 'string' || !c.key)) throw Error('Invalid column definition in ' + ds.id);
    for (const c of columns) c.label=presentation[ds.id]?.[c.key] || c.label;
    checked.push({...ds, description:definitions[ds.id] || ds.description, columns, manifestUrl:url.href, pack:kind, as_of:ds.as_of || index.as_of});
  }
  for (const ds of checked) datasets.set(ds.id, ds);
  manifests.set(kind, {...index, url:url.href});
}
export async function loadCatalogue() {
  const outcomes = await Promise.allSettled(indices.map(([name,path]) => loadManifest(name,path)));
  outcomes.forEach((result,i) => {
    if (result.status === 'rejected') sourceFailures.push(indices[i][0] + ': ' + result.reason.message);
  });
  try {
    const r=await fetch('./data/status.json',{cache:'no-cache'});
    if (r.ok) refresh=await r.json();
  } catch { /* Missing update evidence is shown explicitly in the status view. */ }
}

async function readPartition(ds, part, key) {
  const response = await fetch(key);
  if (!response.ok) throw Error('The ' + ds.title + ' partition returned HTTP ' + response.status);
  const bytes = await response.arrayBuffer();
  if (part.sha256) {
    if (!globalThis.crypto?.subtle) throw Error('A secure connection is required to verify this research partition');
    const hash = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('');
    if (hash !== part.sha256) throw Error('The partition checksum differs from the release index');
  }
  const payload = JSON.parse(new TextDecoder().decode(bytes));
  let records=payload;
  if (ds.encoding==='field-arrays-v1') {
    const keys=part.value_fields, constants=part.constant_fields;
    if (!Array.isArray(keys) || !constants || typeof constants!=='object' || Array.isArray(constants) ||
        new Set(keys).size!==keys.length || keys.some(k=>Object.hasOwn(constants,k)) ||
        ![...keys,...Object.keys(constants)].every(k=>ds.columns.some(c=>c.key===k)) ||
        !Array.isArray(payload) || payload.some(r=>!Array.isArray(r) || r.length!==keys.length)) {
      throw Error('The compact score partition differs from its declared columns');
    }
    records=payload.map(row=>({...constants,...Object.fromEntries(keys.map((k,i)=>[k,row[i]]))}));
  }
  if (!Array.isArray(records) || records.length !== part.rows || records.some(r=>r == null || typeof r !== 'object' || Array.isArray(r))) {
    throw Error('The partition schema or count differs from the release index');
  }
  for (const row of records) originPart.set(row,part);
  if (bytes.byteLength <= cacheLimit) {
    while (cacheBytes + bytes.byteLength > cacheLimit && cache.size) {
      const oldest = cache.keys().next().value;
      cacheBytes -= cache.get(oldest).size;
      cache.delete(oldest);
    }
    cache.set(key, {records,size:bytes.byteLength});
    cacheBytes += bytes.byteLength;
  }
  return records;
}
async function onePartition(ds, part) {
  const key = partitionUrl(ds,part);
  if (cache.has(key)) {
    const hit = cache.get(key);
    cache.delete(key); cache.set(key,hit);
    return hit.records;
  }
  if (!inFlight.has(key)) inFlight.set(key,readPartition(ds,part,key).finally(()=>inFlight.delete(key)));
  return inFlight.get(key);
}
export async function loadRows(ds, parts) {
  const chunks = new Array(parts.length);
  let next = 0;
  const worker = async () => {
    while (next < parts.length) {
      const i = next++;
      chunks[i] = await onePartition(ds,parts[i]);
    }
  };
  await Promise.all(Array.from({length:Math.min(4,parts.length)}, worker));
  return chunks.flat();
}
export function unique(values) {
  return [...new Set(values.filter(x=>x!==null && x!==undefined && x!=='').map(String))].sort(compare);
}
export function datasetPeriods(ds, params, history=false) {
  const seasons = unique(ds.partitions.map(p=>p.season));
  const season = params.get('season') || seasons.at(-1) || '*';
  const forSeason = ds.partitions.filter(p => season==='*' || p.season==null || String(p.season)===season);
  const weeks = unique(forSeason.map(p=>p.week));
  const hasPooled = weeks.length && forSeason.some(p=>p.week===null);
  const week = params.get('week') || (history ? '*' : hasPooled ? '~' : weeks.at(-1)) || '*';
  const inPeriod = forSeason.filter(p=>week==='*' || p.week===undefined || (week==='~' ? p.week===null : String(p.week)===week));
  if (hasPooled) weeks.unshift('~');
  const dimensionValues={};
  for (const field of ds.partition_fields || []) dimensionValues[field]=unique(inPeriod.map(p=>p.facet?.[field]));
  const parts=inPeriod.filter(p=>(ds.partition_fields || []).every(k=>!params.has(k)||params.get(k)==='*'||p.facet?.[k]===params.get(k)));
  return {seasons,season,weeks,week,parts,dimensionValues};
}
