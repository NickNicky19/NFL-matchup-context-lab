"""Offline extraction of existing public panels. Pass the repository root as argument."""
from pathlib import Path
from collections import defaultdict,Counter
import json,csv,gzip,hashlib,sys,math

assert __debug__
root=Path(sys.argv[1])/'reports'
out=Path.cwd()
locks={}
def source(name):
    f=root/name
    locks[str(name)]=hashlib.sha256(f.read_bytes()).hexdigest()
    return f
def read(name):
    return json.loads(source(name).read_bytes())
def unpack(d):
    return (dict(zip(d['columns'],r,strict=True)) for r in d['rows'])
def pack(rows):
    cols=list(rows[0])
    assert all(list(x)==cols for x in rows)
    return dict(columns=cols,rows=[list(x.values()) for x in rows])
def six(r):
    return int(r['capacity'])==6 and r['side'] in ('over','under')
def check(r):
    assert r['requested']==r['filled']+r['unfilled']
    assert r['filled']==sum(r.get(k,0) for k in ('wins','losses','dnp','push','unknown','unconfirmed'))
    assert r['wins']>=r['all_hit']*6
for k in ('section78/mixtures-registration','section78/mixtures-rational-registration','section78/mixtures-side-support-registration','section80/policy-registration','section80/policy-statistical-sensitivity-registration','section81/saved-registration'):
    read(k+'.json')
groups=defaultdict(dict)
for line in gzip.open(source('section78/mixtures-ranked.ndjson.gz')):
    if b'"mask":"common-all"' not in line:continue
    r=json.loads(line)
    if six(r):
        g=groups[r['category'],r['side'],r['method']]
        assert r['week'] not in g
        g[r['week']]=r
a=[]
for (c,s,m),g in sorted(groups.items()):
    r=g.pop(0)
    assert set(g)==set(range(5,13)) and not g[5]['eligible']
    for k in 'requested_lists full_weeks fully_graded_weeks selected unfilled wins losses unknown dnp pushes eligible all_hit_weeks issued_side represented_weeks'.split():
        assert r[k]==sum(w[k]for w in g.values()),(c,m,k)
    entry=dict(category=c,side=s,method=m,eligible=r['eligible'],side_pool=r['issued_side'],requested=48,filled=r['selected'],wins=r['wins'],losses=r['losses'],unknown=r['unknown'],dnp=r['dnp'],push=r['pushes'],unfilled=r['unfilled'],athletes=r['players'],games=r['games'],weeks=[w for w in sorted(g)if g[w]['selected']],all_hit=r['all_hit_weeks'],complete_decided=r['fully_graded_weeks'],accuracy=r['accuracy'],correct_per_slot=r['wins_per_slot'],weekly_wins=[g[w]['wins'] for w in sorted(g)],weekly_filled=[g[w]['selected'] for w in sorted(g)])
    check(entry)
    a.append(entry)
assert len(a)==13*2*21
idx={(r['category'],r['side'],r['method']):r for r in a}
def row(c,s,m):return idx[c,s,m]
for c,s,m in idx:
    x=row(c,s,m)
    assert x['eligible']==row(c,s,'saved-website')['eligible']
assert row('all','under','saved-website')['wins']==29
assert row('all','under','all-p050')['wins']==25
assert row('all','over','saved-website')['eligible']==6401
ordinary=[]
for line in gzip.open(source('section78/mixtures-panels.ndjson.gz')):
    if b'"mask":"common-all"' not in line:continue
    x=json.loads(line)
    if x['week']!=0:continue
    if x['side'] in ('over','under'):
        ref=idx[x['category'],x['side'],x['method']]
        assert x['eligible']==ref['eligible'] and x['issued']==ref['side_pool']
    ordinary.append(x)
b=read('section78/mixtures-side-support.json')
assert b['supported']['source-common']==3212
by=defaultdict(list)
for r in b['weekly_ranks']:
    if six(r) and r['mask']=='source-common':
        by[r['method'],r['side']].append(r)
strict=[]
for (m,s),v in sorted(by.items()):
    assert sorted(r['week'] for r in v)==list(range(5,13))
    sums=Counter()
    for r in v:sums.update({k:r[k] for k in ('wins','losses','dnp','pushes','unknown','unfilled','all_hit','selected')})
    z=dict(method=m,side=s,requested=48,filled=sums['selected'],wins=sums['wins'],losses=sums['losses'],unknown=sums['unknown'],dnp=sums['dnp'],push=sums['pushes'],unfilled=sums['unfilled'],all_hit=sums['all_hit'])
    check(z);strict.append(z)
paired={}
for frame,label in (('','strict'),('policy-statistical/','broad')):
    prefix='section80/'+frame+'policy-'
    f=read(prefix+'panels.json')
    weeks=defaultdict(list)
    def key(r):return tuple(r[k]for k in ('scope','comparison','arm','category','side'))
    with gzip.open(source(prefix+'weekly.csv.gz'),'rt') as fp:
        for r in csv.DictReader(fp):
            if six(r):weeks[key(r)].append(r)
    data={}
    for x in unpack(f):
        if not six(x):continue
        check(x)
        w=weeks[key(x)]
        assert sorted(q['period']for q in w)==sorted('W'+str(i)for i in range(5,13))
        for name in ('wins','losses','dnp','unknown','filled','requested','all_hit','unfilled','eligible','supported'):
            assert x[name]==sum(int(z[name])for z in w)
        x['selected_weeks']=sorted(int(z['period'][1:])for z in w if int(z['filled']))
        assert x['weeks']==len(x['selected_weeks'])
        data[key(x)]=x
    for (k,m,arm,c,s),r in data.items():
        if arm!='challenger':continue
        base=data[k,m,'website',c,s]
        assert r['supported']==base['supported']
        if r['delta'] is not None:assert abs(r['delta']-(r['wins']-base['wins'])/48)<1e-7
        if m=='contracted-residual':
            other=data[k,'local-residual',arm,c,s]
            assert all(r[j]==other[j]for j in ('wins','losses','dnp','unknown','filled','selected_weeks'))
    paired[label]=pack(list(data.values()))
f=read('section81/saved-results.json')
saved=[x for x in unpack(f['selection'])if six(x)and x['policy']in ('common-supported','full-fallback')]
for x in saved:
    check(x)
    if x['policy']=='common-supported'and x['method'] not in ('player50','player-only'):
        assert x['eligible']==x['available']
summary=dict(scope='Development-only first six for each side separately. Fixed Section 78, 80 and 81 panels, distinct overlapping universes. See probability.md.',inputs_sha256=locks,s78_common_all=pack(a),s78_ordinary=pack(ordinary),s78_both_multipliers_mixed_categories=pack(strict),s80_pairwise=paired,s81_saved=pack(saved),s81_probability=pack([r for r in unpack(f['probability']) if r['policy']=='common-supported']),s81_all_categories_paired=pack([r for r in unpack(f['paired']) if r['type']=='first-six'and r['policy']=='common-supported']))
(out/'probability.json').write_text(json.dumps(summary,separators=(',',':'),allow_nan=False)+'\n')
for c in ['pass_yd','pass_td','pass_cmp','pass_att','pass_int','rush_yd','rush_att','rec','rec_yd','rush_rec_yd','all']:
 for s in ('over','under'):
    print(c,s,*[str(x['wins'])+'–'+str(x['losses'])+' ('+str(x['filled'])+')' for x in [row(c,s,m) for m in ['saved-website','saved-raw','saved-half','all-p100','all-p050','all-p000']]])
for x in strict:
 if x['method']in ('saved-website','all-p050','saved-raw'):print(x)
cats=['pass_yd','pass_td','pass_cmp','pass_att','pass_int','rush_yd','rush_att','rec','rec_yd','rush_rec_yd','anytime_td','fpts','all']
names=['Passing yards','Passing TDs','Completions','Pass attempts','INT thrown','Rushing yards','Rush attempts','Receptions','Receiving yards','Rush + receiving','Anytime TD','Chart-PPR','All categories']
def pair(x):
    return str(x['wins'])+'/'+str(x['filled'])if x['filled']else '—'
doc="""# First-six performance of saved methods · 2026

The most interesting historical contrast here is rushing-yard Under. On the shared Section 78 board the equal player/defense law went **32–10**, against **21–21** for the Website point order. It beat the Website order in all seven active weeks. The margin shrinks to two wins against defense alone (30–12), and the same mixture's Overs went **15–26 with one unknown**. On all 687 graded rushing-yard forecasts its binary Over Brier was 0.25994, worse than neutral 0.25000. This is a lead for independent review. No method is admitted.

The following numbers are **wins / filled selections**. Each cell has 48 requested slots, six per scheduled week. Unfilled slots, unknowns and DNPs earn no confirmed win. The [data](probability.json) give each method's full denominators, actual contributing weeks, unfilled counts, games, athletes, all-hit lists and source hashes. All historical frames overlap, with many exposed comparisons, repeated player outcomes and no untouched confirmation. Keep each board separate.

## Player versus defense on the same earlier-history support

[Section 78](../section78/mixtures-registration.json) · [Exact order correction](../section78/mixtures-rational-registration.json). Common prior history and provider availability left 6,401 exact half-point terms including secondary books. W5 had zero eligible terms. W6–12 were active. Each method chooses its side, then orders the strongest calls with one athlete per list. Point methods use scaled distance and empirical methods use the exact greater side mass. Ties in order use stable case IDs. Website denotes a reconstructed point order. The original mixed published lists remain separate. Player and defense use all earlier eligible weeks. The 50/50 law combines those distributions.

| Category | Side | Website | Raw | Half Classic | Player | 50/50 | Defense |
|---|---|---:|---:|---:|---:|---:|---:|
"""
for c,name in zip(cats,names):
    for s in ('over','under'):
        doc+='| '+' | '.join([name,s.title()]+[pair(row(c,s,m))for m in ('saved-website','saved-raw','saved-half','all-p100','all-p050','all-p000')])+' |\n'
doc+="""
The rushing Under mixture filled 42 of 48, with 26 athletes in 36 games and one all-hit list. It confirmed 66.7% of scheduled slots. Across all 384 of its own Under calls, the record was 214–164, four DNPs and two unknown. Selective performance differs from ordinary coverage. On the separate all-category [both-multiplier subset](../section78/mixtures-side-support-registration.json), raw beat the Website order 24 to 17 confirmed Over wins but trailed 29 to 30 Under, each with 42 fills. Recorded multipliers do not establish executable timestamps or settlement.

## Contracted provider-error probabilities

[Section 80](../section80/policy-registration.json) · [Statistical sensitivity](../section80/policy-statistical-sensitivity-registration.json). This comparison uses the broader 2,639 primary terms after the original structural gates. The contracted residual comparison has 2,338 jointly supported terms. Every row compares complete policies on the same supported terms before direction. Different fills can change the winner count. The affine contraction preserves the local residual law's order and direction. The underlying selection rules and support differ from Section 78.

| Category | Website Over | Contracted Over | Website Under | Contracted Under |
|---|---:|---:|---:|---:|
"""
for c,name in zip(cats,names):
    doc+='| '+' | '.join([name]+[pair(data['complete-policy','contracted-residual',a,c,s])for s in ('over','under')for a in ('website','challenger')])+' |\n'
doc+="""
On the narrower 75-term board with evidence of both multipliers, just 55 terms supported the contracted comparison. Across categories it got eight Over wins in 23 fills versus eight in 23 for Website, and nine Under wins in 20 versus five in 12. Fixing Website direction eliminated the Under win difference. The [original adjusted intervals](../section80/policy-findings.md) all included zero for the four primary comparisons on either board.

## Additional common controls

[Section 81](../section81/saved-findings.md) covered W9–12 only. Among 1,463 common broad terms, the saved C provider-centered calibrated law delivered 14/24 Over and 17/24 Under wins on the all-category lists, against Website 11/24 and 19/24, contracted 12/24 and 16/24, and earlier prevalence 18/24 and 16/24. Contracted Brier on 1,414 decisive terms was 0.246799 versus 0.269916 for that C law. Original historical C issuance is unverified. In the separate structural fallback analysis, seven of 123 rushing terms needed fallback for the equal mixture. Its Under list scored 16/24 against Website 11/20. Those weeks overlap Section 78 and cannot confirm it.

The JSON retains unsupported rows for anytime TD and chart-PPR. They still need exact qualified contracts. Section 78 records weekly wins from W5 through W12 in chronological order. Section 80 uses pair-specific masks with each reference retained. Section 81 player and mixture methods can have less support than the common C and residual forecasts. Consult native coverage and fallback before comparing. These are statistical outcomes only. No six-leg probability, payouts or profitability follow.
"""
(out/'probability.md').write_text(doc)
