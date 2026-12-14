"""Exercise the real built Pages tree in Chromium. Requires Playwright and Chromium.

Run: python tests/browser_ui.py
Use --url to repeat the same checks against a deployed project Pages subpath.
"""
import argparse
import hashlib
import json
import mimetypes
import os
from pathlib import Path
import shutil
from urllib.parse import parse_qs, unquote, urlencode, urlsplit
from urllib.request import Request
from https_readback import complete_response

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SUBPATH = '/NFL-matchup-context-lab/'
LOCAL = 'https://nfl-lab.test' + SUBPATH
SECTIONS = ('players', 'defense', 'offense', 'profiles', 'factors', 'adjustments', 'comparables',
            'workload', 'injuries', 'weather', 'splits', 'offers', 'accuracy', 'picks',
            'experiments', 'sources', 'coverage', 'status','leaderboard','rankings','history-length')


def intercept_local(page, site, transform=None):
    """Serve exact disk bytes in a secure browser origin without exposing a local server."""
    def respond(request):
        parsed = urlsplit(request.request.url)
        if parsed.hostname != 'nfl-lab.test' or not parsed.path.startswith(SUBPATH):
            request.fulfill(status=404, body='Outside the Pages project path')
            return
        suffix = unquote(parsed.path.removeprefix(SUBPATH)) or 'index.html'
        path = (site / suffix).resolve()
        if site not in path.parents or not path.is_file():
            request.fulfill(status=404, body='File missing')
            return
        data = path.read_bytes()
        if transform:
            data = transform(suffix, data)
        request.fulfill(status=200, body=data, content_type=mimetypes.guess_type(path)[0] or 'application/octet-stream')
    page.route('**/*', respond)


def use_system_ca(page, url):
    """Render the named live HTTPS responses using the system CA on proxy-managed machines."""
    origin = urlsplit(url)
    if origin.scheme != 'https' or origin.username or origin.password:
        raise ValueError('Live system-trust checks require a public HTTPS base URL')
    def respond(route):
        target = route.request.url
        if not target.startswith(url):
            route.abort()
            return
        request = Request(target, headers={'User-Agent':'NFL Matchup Context Lab acceptance', 'Cache-Control':'no-cache'})
        status, actual_url, headers, body = complete_response(request)
        if not actual_url.startswith(url):
            raise RuntimeError('Hosted asset redirected outside the selected Pages project')
        route.fulfill(status=status, content_type=headers.get('Content-Type', 'application/octet-stream'), body=body)
    page.route('**/*', respond)


def selected_records(page, expected):
    expect(page.locator('#result-count')).to_contain_text(f'{expected:,} matching')


def released_records(page, manifest, dataset):
    """Use the published partitions independently of the explorer's filter and chart logic."""
    return page.evaluate("""async ([manifest, id]) => {
      const url = new URL(manifest, document.baseURI);
      const index = await (await fetch(url)).json();
      const ds = index.datasets.find(item => item.id === id);
      const chunks = await Promise.all(ds.partitions.map(async p => (await fetch(new URL(p.path,url))).json()));
      return chunks.flat();
    }""",[manifest,dataset])


def check_predictive_audit(page, url):
    page.goto(url+'#/accuracy?dataset=expanded_matched_effects&season=2026&category=longest_reception')
    expect(page.locator('#result-count')).to_contain_text('1 matching')
    expect(page.locator('#table-wrap tbody tr')).to_contain_text('654')
    page.goto(url+'#/offers?dataset=h1_grade_diagnostics&view=final&category=all&model=neutral')
    expect(page.locator('#result-count')).to_contain_text('1 matching')
    expect(page.locator('#table-wrap tbody tr')).to_contain_text('2,242')
    page.goto(url+'#/offers?dataset=h1_confidence_thresholds&view=final&category=all&model=1_cal&side=chosen')
    expect(page.locator('#result-count')).to_contain_text('3 matching')
    expect(page.locator('#table-wrap')).to_contain_text('0.3333')
    page.goto(url+'#/sources?dataset=expanded_target_stages&stage_name=Scientific+admission')
    expect(page.locator('#result-count')).to_contain_text('53 matching')
    page.goto(url+'#/defense?dataset=integrity_game_groups')
    expect(page.locator('#result-count')).to_contain_text('32 matching')
    page.goto(url+'#/status?dataset=weekly_play_issue_status')
    expect(page.locator('#table-wrap')).to_contain_text('2026')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def check_evidence_lanes(page, url, mobile=False):
    required = {'Published points':'players', 'Frozen selection cohorts':'frozen_selection_members',
                'Scientific leaderboard':'leader_points','Prospective point grading':'forward_grading', 'Historical Top Picks':'selection_capacity',
                'Statistical probabilities':'h1_scores', 'Exact-offer qualification':'probability_research',
                'Source freshness':'source_freshness'}
    for label,dataset in required.items():
        page.goto(url+'#/overview')
        lane = page.locator('.lane').filter(has=page.get_by_text(label,exact=True))
        expect(lane).to_be_visible()
        assert parse_qs(lane.get_attribute('href').split('?',1)[1])['dataset']==[dataset]
        lane.click()
        expect(page.locator('#dataset-select')).to_have_value(dataset)
        expect(page.locator('#result-count')).to_be_visible(timeout=25000)
        if mobile:
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), dataset


def set_filter(page, key, value):
    control=page.locator(f'[data-filter="{key}"]')
    if not control.is_visible():
        page.locator('.more-filters summary').click()
    control.select_option(value)


def check_selection_members(page, url):
    dataset='frozen_selection_members'
    page.goto(url+'#/picks?'+urlencode({'dataset':dataset,'season':2026,'week':13,'arm':'original','side':'under','sort':'rank','dir':'asc'}))
    selected_records(page,12)
    records=released_records(page,'./data/selections/index.json',dataset)
    assert all(not {'line','book','score','over_price','under_price'} & r.keys() for r in records)
    for arm,side in [('original','under'),('half','over')]:
        set_filter(page,'arm',arm)
        set_filter(page,'side',side)
        selected_records(page,12)
        rows=sorted((r for r in records if (r['season'],r['week'],r['arm'],r['side'])==(2026,13,arm,side)),key=lambda r:r['rank'])
        assert [r['rank'] for r in rows]==list(range(1,13))
        assert [r['first_six'] for r in rows]==[True]*6+[False]*6
        assert page.locator('#table-wrap tbody a.player-link').all_inner_texts()==[r['player'] for r in rows]
        page.locator('#columns').check()
        columns=page.locator('#table-wrap th button[data-sort]').evaluate_all("(buttons) => buttons.map(b=>b.dataset.sort)")
        for i,r in enumerate(rows):
            cells=page.locator('#table-wrap tbody tr').nth(i).locator('td')
            expect(cells.nth(columns.index('first_six'))).to_have_text('Yes' if i<6 else 'No')
            expect(cells.nth(columns.index('statistical_grade'))).to_have_text(r['statistical_grade'])
            expect(cells.nth(columns.index('venue_grade'))).to_have_text(r['venue_grade'])
        page.locator('[data-record="0"]').click()
        expect(page.locator('#detail')).to_contain_text(rows[0]['player_id'])
        expect(page.locator('#detail')).to_contain_text(rows[0]['source_revision'])
        expect(page.locator('#detail')).to_contain_text(rows[0]['event'])
        page.get_by_role('button',name='Close record').click()
    member=rows[0]
    page.locator('#table-wrap tbody a.player-link').first.click()
    expect(page.locator('.identity')).to_contain_text(member['player_id'])
    page.locator('#dataset-select').select_option(dataset)
    expected=sum(str(r['player_id'])==str(member['player_id']) and r['season']==2026 and r['week']==13 for r in records)
    # Retain the specific freeze after a new weekly partition becomes the default.
    page.goto(url+'#/profiles?'+urlencode({'dataset':dataset,'season':2026,'week':13,'player_id':member['player_id']}))
    selected_records(page,expected)
    assert set(page.locator('#table-wrap tbody a.player-link').all_inner_texts())=={member['player']}
    page.goto(url+'#/picks?'+urlencode({'dataset':'selection_members','season':2026,'week':9,'model':'website','side':'under','sort':'rank','dir':'asc'}))
    selected_records(page,12)
    page.locator('.source-details summary').click()
    expect(page.locator('.source-details')).to_contain_text('Retrospective',ignore_case=True)
    page.locator('[data-record="0"]').click()
    expect(page.locator('#detail')).to_contain_text('Statistical replay')
    page.get_by_role('button',name='Close record').click()


def check_reliability(page, url, dataset, filters, compare, manifest):
    page.goto(url+'#/offers?'+urlencode({'dataset':dataset,**filters}))
    chart=page.locator(f'.reliability-chart[data-study="{dataset}"]')
    expect(chart).to_be_visible()
    records=released_records(page,manifest,dataset)
    for series in compare:
        expected=[r for r in records if all(r.get(k)==v for k,v in {**filters,**series}.items())]
        assert expected,(dataset,series)
        if dataset=='h1_confidence':
            keys=['2026 W9–12',series['cohort'],series['category'],series['side'],series['model']]
            n, rate='n','observed_rate'
        elif dataset=='workload_reliability':
            keys=[series['period'],series['position'],series['category'],f"Over {series['threshold']}",series['model']]
            n, rate='cases','observed_fraction'
        else:
            keys=[series['period'],series['category'],series['side'],series['model']]
            n, rate='n','observed_rate'
        choice=json.dumps(keys,ensure_ascii=False,separators=(',',':'))
        chart.locator('#plot-series').select_option(choice)
        selected_label=chart.locator('#plot-series option:checked').inner_text()
        assert keys[0] in selected_label and series['model'] in selected_label
        expect(chart.locator('svg')).to_have_attribute('aria-label', 'Observed frequency versus mean predicted probability · '+selected_label)
        ordered=sorted(expected,key=lambda r:r['lower'] if 'lower' in r else int(r['probability_bin'].split('–')[0])/100)
        valid=[r for r in ordered if r[n]>0]
        count=sum(r[n] for r in valid)
        expect(chart.locator('small')).to_contain_text(f"{count:,} known observation{'s' if count!=1 else ''} across {len(valid)} populated bin{'s' if len(valid)!=1 else ''}")
        # Compare the actual data coordinates, including a true zero rate, independently of the row count.
        points=chart.locator('svg circle').evaluate_all("(circles)=>circles.map(c=>[Number(c.getAttribute('cx')),Number(c.getAttribute('cy'))])")
        assert len(points)==len(valid)
        for (x,y),row in zip(points,valid):
            assert abs(x-(50+320*row['mean_probability']))<1e-7 and abs(y-(183-154*row[rate]))<1e-7
        if dataset=='h1_confidence':
            assert chart.locator('.bin-interval').count()==sum(r.get('ci_low') is not None and r.get('ci_high') is not None for r in valid)
        chart.locator('.chart-bins summary').click()
        cells=chart.locator('.chart-bins tbody tr')
        expect(cells).to_have_count(len(ordered))
        assert {'60–70%','70–80%','80–90%','90–100%'}.issubset(set(chart.locator('.chart-bins tbody tr td:first-child').all_inner_texts()))
        for i,row in enumerate(ordered):
            expect(cells.nth(i).locator('td').nth(1)).to_have_text(f'{row[n]:,}')
            if row[n]==0:
                expect(cells.nth(i).locator('td').nth(3)).to_have_text('—')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def check_scientific_leaderboard(page,url):
    page.goto(url+'#/leaderboard')
    expect(page.locator('h1')).to_have_text('Scientific leaderboard')
    selected_records(page,3)
    expect(page.locator('#table-wrap tbody tr').first).to_contain_text('56.3389')
    page.get_by_role('link',name='Mixed Top 6 by book').click()
    selected_records(page,3)
    expect(page.locator('#table-wrap tbody tr').first).to_contain_text('P3_DIRECT')
    set_filter(page,'book','draftkings')
    selected_records(page,3)
    expect(page.locator('#table-wrap tbody tr').first).to_contain_text('P2_LAW')
    page.locator('[data-record="0"]').click()
    expect(page.locator('#detail')).to_contain_text('C v9, last-recorded lines by book and event')
    expect(page.locator('#detail')).to_contain_text('Statistical last-line diagnostic')
    page.get_by_role('button',name='Close record').click()
    page.get_by_role('link',name='Original first-six Unders').click()
    selected_records(page,5)
    page.get_by_role('link',name='90% confidence calls').click()
    expect(page.locator('#dataset-select')).to_have_value('leader_confidence')
    expect(page.locator('[data-sort=minimum_probability]')).to_be_visible()
    selected_records(page,5)
    set_filter(page,'model','1_cal')
    selected_records(page,1)
    expect(page.locator('#table-wrap tbody')).to_contain_text('21')
    page.get_by_role('link',name='Venue settlement').click()
    expect(page.locator('#table-wrap')).to_contain_text('Verified exact venue settlements')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def check_selection_research(page, url, screenshot=None):
    page.goto(url+'#/leaderboard?dataset=pick_capacity')
    chart=page.get_by_role('figure',name='Selection outcomes by requested slot')
    expect(chart).to_be_visible()
    expect(page.locator('[data-filter=mask]')).to_have_value('common-all')
    expect(chart).to_contain_text('29 wins in 41 decided selections')
    if screenshot:
        page.screenshot(path=screenshot)
    set_filter(page,'capacity','12')
    expect(chart).to_contain_text('56 wins in 80 decided selections')
    set_filter(page,'method','saved-website-frozen')
    selected_records(page,1)
    page.locator('#q').fill('saved-website-frozen')
    page.locator('[data-sort=wins]').click()
    expect(page.locator('th[aria-sort=ascending]')).to_contain_text('Wins')
    with page.expect_download() as dl:
        page.get_by_role('button',name='Export results').click()
    data=json.loads(Path(dl.value.path()).read_text())
    assert data['dataset']=='pick_capacity' and len(data['records'])==1
    row=data['records'][0]
    assert (row['wins'],row['losses'],row['side'],row['capacity'])==(56,24,'under',12)
    assert all(len(p['sha256'])==64 for p in data['partitions'])
    page.get_by_role('link',name='Matched prior-season selections').click()
    selected_records(page,2)
    expect(page.locator('#table-wrap tbody')).to_contain_text('1,484')
    for label,table in [('Native Website orders','pick_native'),
                        ('Projection and line gaps','pick_margin'),
                        ('Provider error distributions','pick_bias'),
                        ('Confidence reliability','pick_confidence'),
                        ('Prospective confirmation','pick_confirmation')]:
        page.get_by_role('link',name=label,exact=True).click()
        expect(page.locator('#dataset-select')).to_have_value(table)
        expect(page.locator('#table-wrap tbody tr').first).to_be_visible()
    expect(page.locator('#table-wrap tbody')).to_contain_text('Registered for Week 14')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def check_section85(page, url):
    page.goto(url + "#/leaderboard?dataset=website_closeout&edition=archive-6894e30&category=all&capacity=6&side=under&stage=Ranked+list")
    expect(page.locator("#dataset-select")).to_have_value("website_closeout")
    selected_records(page, 1)
    with page.expect_download() as download:
        page.get_by_role("button", name="Export results").click()
    record, = json.loads(Path(download.value.path()).read_bytes())["records"]
    assert (record["requested"], record["wins"], record["losses"]) == (6, 4, 2)
    for week, expected in ((13,(78,67,36,78,100,3,0)),(14,(0,0,98,51,37,2,8))):
        page.goto(url + f"#/leaderboard?dataset=grade_editions&week={week}&side=over&arm=original&selector=ordinary_margin")
        expect(page.locator("#dataset-select")).to_have_value("grade_editions")
        selected_records(page, 1)
        with page.expect_download() as download:
            page.get_by_role("button", name="Export results").click()
        row, = json.loads(Path(download.value.path()).read_bytes())["records"]
        assert tuple(row[k] for k in ("prior_wins","prior_losses","prior_unknown","wins","losses","dnp","pending")) == expected
    for dataset in ("frozen_outcomes","frozen_metrics","historical_sides","frozen_windows","issued_arms", "sleeper_closeout", "game_closeout", "punts_closeout", "issue_closeout"):
        page.goto(url + "#/leaderboard?dataset=" + dataset)
        expect(page.locator("#dataset-select")).to_have_value(dataset)
        expect(page.locator("#table-wrap tbody tr").first).to_be_visible()


def check_section84(page, url, screenshot=None):
    page.goto(url + "#/offers?dataset=current_punts&team=ARI")
    expect(page.locator("#dataset-select")).to_have_value("current_punts")
    selected_records(page, 1)
    with page.expect_download() as download:
        page.get_by_role("button", name="Export results").click()
    record, = json.loads(Path(download.value.path()).read_bytes())["records"]
    assert abs(record["expected"] - 146/33) < 1e-10
    assert record["opponent"] == "PHI" and record["offense_known"] == 12
    page.goto(url + "#/offers?dataset=current_grades")
    expect(page.locator("#table-wrap tbody tr").first).to_be_visible()
    page.goto(url + "#/offers?dataset=fit_probabilities&period=historical_replication&method=authorized-fit&mask=supported&weighting=one+original+offer")
    expect(page.locator("#table-wrap tbody tr").first).to_be_visible()
    if screenshot:
        page.screenshot(path=screenshot)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def check_section83(page, url, screenshot=None):
    page.goto(url + "#/offers?dataset=maximum_probability&category=WR%2FTE+longest+reception&method=count-mixture-max&mask=matched+maximum+support")
    expect(page.locator("#dataset-select")).to_have_value("maximum_probability")
    selected_records(page, 1)
    with page.expect_download() as download:
        page.get_by_role("button", name="Export results").click()
    record, = json.loads(Path(download.value.path()).read_bytes())["records"]
    assert record["events"] == 72 and record["matched"] == 151 and record["log_loss"] == "Infinity"
    assert abs(record["binary_brier"] - 0.2961551985282133) < 1e-12
    page.goto(url + "#/offers?dataset=punt_matchups&season=2026&offensive_group=bottom&defensive_group=top")
    expect(page.locator("#dataset-select")).to_have_value("punt_matchups")
    selected_records(page, 1)
    with page.expect_download() as download:
        page.get_by_role("button", name="Export results").click()
    cell, = json.loads(Path(download.value.path()).read_bytes())["records"]
    assert cell["games"] == 9 and abs(cell["mean_actual"] - 41/9) < 1e-10
    page.goto(url + "#/offers?dataset=future_board")
    expect(page.locator("#table-wrap tbody tr").first).to_be_visible()
    if screenshot:
        page.screenshot(path=screenshot)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def check_market_archive(page, url, screenshot=None):
    page.goto(url + "#/offers?dataset=archive_selections")
    expect(page.locator("#dataset-select")).to_have_value("archive_selections")
    expect(page.locator("#table-wrap tbody tr").first).to_be_visible()
    set_filter(page, "method", "player-shrink8")
    set_filter(page, "side", "under")
    selected_records(page, 1)
    with page.expect_download() as download:
        page.get_by_role("button", name="Export results").click()
    record, = json.loads(Path(download.value.path()).read_bytes())["records"]
    assert record["category"] == "all" and record["venue"] == "draftkings"
    assert record["requested"] == 12 and record["side"] == "under"
    assert sum(record.get(key, 0) for key in ("wins","losses","dnp","push","unknown","unfilled")) == 12
    expect(page.get_by_role("link",name="Data by PrizePicks API")).to_have_attribute("href","https://prizepicksapi.com/?ref=attribution")
    if screenshot:
        page.screenshot(path=screenshot)
    page.get_by_role("link",name="NFL market contracts",exact=True).click()
    expect(page.locator("#table-wrap tbody")).to_contain_text("Named punter")
    page.get_by_role("link",name="Prospective evidence",exact=True).click()
    expect(page.locator("#table-wrap tbody")).to_contain_text("Week 14")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def check_addendum_market(page, url, screenshot=None):
    page.goto(url + "#/offers?dataset=additional_lines")
    selected_records(page, 2)
    expect(page.locator("#table-wrap tbody")).to_contain_text("Longest Reception")
    page.locator("[data-sort=statistical_more]").click()
    expect(page.locator("th[aria-sort=ascending]")).to_contain_text("Above line")
    set_filter(page, "target", "Longest Reception")
    selected_records(page, 1)
    with page.expect_download() as download:
        page.get_by_role("button", name="Export results").click()
    export = json.loads(Path(download.value.path()).read_bytes())
    row, = export["records"]
    assert (row["source_records"], row["statistical_more"], row["statistical_less"],
            row["statistical_tie"], row["witnessed_terms"], row["venue_settled"]) == (4, 3, 1, 0, 0, 0)
    assert all(len(part["sha256"]) == 64 for part in export["partitions"])
    if screenshot:
        page.screenshot(path=screenshot)
    for title, dataset in [
        ("Fantasy scoring", "additional_scoring"), ("Credited prop history", "additional_products"),
        ("Frozen statistical forecasts", "additional_frozen"), ("Offensive tendencies", "additional_style"),
        ("Per-play efficiency", "team_play_efficiency"),
    ]:
        page.get_by_role("link", name=title, exact=True).click()
        expect(page.locator("#dataset-select")).to_have_value(dataset)
        expect(page.locator("#table-wrap tbody tr").first).to_be_visible()
    page.goto(url + "#/history-length?dataset=history_football_grid")
    expect(page.locator("[data-offer-evidence]")).to_contain_text("fixed threshold")
    page.goto(url + "#/offers?dataset=offers")
    expect(page.locator("[data-offer-evidence]")).to_contain_text("Website House is an internal reference")
    page.get_by_role("link", name="Inspect historical offer evidence", exact=True).click()
    expect(page.locator("#dataset-select")).to_have_value("additional_licensed")
    expect(page.locator("#table-wrap tbody")).to_contain_text("20,202")
    page.get_by_role("link", name="Archived selection results", exact=True).click()
    expect(page.locator("#table-wrap tbody tr").first).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def check_incremental_research(page, url, screenshot=None):
    common = dict(frame="broad", category="all", policy="common-supported", method="C-0_cal")
    page.goto(url + "#/leaderboard?" + urlencode(dict(common, dataset="incremental_probability")))
    selected_records(page, 1)
    expect(page.locator('#table-wrap tbody')).to_contain_text('1,414')
    page.locator('[data-sort="brier"]').click()
    expect(page.locator('th[aria-sort="ascending"]')).to_contain_text('Brier')
    if screenshot:
        page.screenshot(path=screenshot)
    for dataset, link, side, expected in [
        ("incremental_ranking", "Saved fixed-side rankings", "over", 14),
        ("incremental_policy", "Complete selection policies", "under", 17),
    ]:
        page.get_by_role("link", name=link, exact=True).click()
        expect(page.locator("#dataset-select")).to_have_value(dataset)
        expect(page.locator("#table-wrap tbody tr").first).to_be_visible()
        set_filter(page, "method", "C-0_cal")
        set_filter(page, "side", side)
        selected_records(page, 1)
        with page.expect_download() as download:
            page.get_by_role("button", name="Export results").click()
        export = json.loads(Path(download.value.path()).read_bytes())
        row, = export["records"]
        assert (row["wins"], row["requested"], row["side"]) == (expected, 24, side)
        assert all(len(part["sha256"]) == 64 for part in export["partitions"])
    page.goto(url + "#/leaderboard?dataset=incremental_original&side=under&capacity=12")
    expect(page.locator("#table-wrap tbody")).to_contain_text("37")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def check_balanced_selection(page, url, screenshot=None):
    page.goto(url+'#/leaderboard?dataset=balanced_policy')
    frame = page.get_by_role('group', name='Over and Under wins per requested slot')
    expect(frame).to_be_visible()
    over = frame.locator('section').filter(has=page.get_by_role('heading', name='Overs', exact=True))
    under = frame.locator('section').filter(has=page.get_by_role('heading', name='Unders', exact=True))
    expect(over).to_contain_text('9 / 48 slots won')
    expect(over).to_contain_text('12 / 48 slots won')
    expect(under).to_contain_text('7 / 48 slots won')
    expect(under).to_contain_text('6 / 48 slots won')
    if screenshot:
        page.screenshot(path=screenshot)
    set_filter(page,'scope','ranking-only')
    expect(over).to_contain_text('9 / 48 slots won')
    expect(over).not_to_contain_text('12 / 48 slots won')
    set_filter(page,'side','under')
    set_filter(page,'arm','challenger')
    selected_records(page,1)
    with page.expect_download() as dl:
        page.get_by_role('button',name='Export results').click()
    export=json.loads(Path(dl.value.path()).read_text())
    row,=export['records']
    assert (row['side'],row['scope'],row['mask'],row['wins'],row['requested']) == (
        'under','ranking-only','Qualified side terms',7,48)
    assert all(len(p['sha256'])==64 for p in export['partitions'])
    page.locator('[data-period=week]').select_option('10')
    expect(page.locator('#table-wrap tbody')).to_contain_text('W10')
    page.get_by_role('link',name='Paired first-six comparisons',exact=True).click()
    expect(page.locator('#table-wrap tbody')).to_contain_text('Statistical sensitivity')
    page.get_by_role('link',name='Balanced prospective confirmation',exact=True).click()
    expect(page.locator('#table-wrap tbody tr').first).to_be_visible()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def check_extended_windows(page, url, screenshot=None):
    page.goto(url+'#/history-length?dataset=history_interactions')
    matrix=page.get_by_role('region',name='Window comparison matrix')
    expect(matrix).to_be_visible()
    expect(page.locator('[data-filter="archive"]')).to_have_value('original_preslate')
    expect(page.locator('[data-filter="category"]')).to_have_value('rec')
    set_filter(page,'clock','appearance-game')
    page.locator('#matrix-measure').select_option('mae')
    cell=matrix.get_by_role('link',name='Player 4, defense 8, Mean absolute error 1.6259, 898 scored',exact=True)
    expect(cell).to_be_visible()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    if screenshot:
        page.screenshot(path=screenshot)
    cell.click()
    selected_records(page,1)
    for key,value in [('player_window','4'),('defense_window','8')]:
        expect(page.locator('[data-filter="'+key+'"]')).to_have_value(value)
    expect(page.locator('#table-wrap tbody')).to_contain_text('898')
    page.locator('[data-sort="mae"]').click()
    expect(page.locator('th[aria-sort="ascending"]')).to_contain_text('MAE')
    with page.expect_download() as dl:
        page.get_by_role('button',name='Export results').click()
    data=json.loads(Path(dl.value.path()).read_text())
    record=data["records"][0]
    assert record['eligible']==1951 and record['scored']==898 and record['player_window']==4 and record['defense_window']==8
    page.goto(url+'#/history-length?dataset=history_top_picks&category=all&week=~&side=under&capacity=6&method=all-p075&mask=own')
    selected_records(page,1)
    expect(page.locator('#table-wrap')).to_contain_text('all-p075')
    page.goto(url+'#/history-length?dataset=history_interactions&category=rec&archive=original_preslate&clock=calendar&player_window=17&defense_window=17')
    selected_records(page,1)
    expect(page.locator('#table-wrap')).to_contain_text('—')
    page.goto(url+'#/history-length?dataset=history_contracts')
    selected_records(page,2)
    page.goto(url+'#/history-length?dataset=history_confirmation&objective=Statistical+grades&category=all')
    expect(page.locator('#table-wrap tbody')).to_contain_text('p75d25')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def check_history_length(page,url,screenshot=None):
    page.goto(url+'#/history-length')
    expect(page.locator('h1')).to_have_text('History length, recency & matchup selection')
    expect(page.locator('#table-wrap tbody tr').first).to_be_visible()
    expect(page.locator('.window-reading')).to_contain_text('No admitted window preference')
    page.get_by_role('link',name='High and low matchup bands').click()
    selected_records(page,2)
    expect(page.locator('#table-wrap tbody')).to_contain_text('276')
    expect(page.locator('#table-wrap tbody')).to_contain_text('344')
    expect(page.locator('#table-wrap tbody')).to_contain_text('623')
    page.get_by_role('link',name='Point-error leaders').click()
    expect(page.locator('#table-wrap tbody')).to_contain_text('Lowest observed score')
    page.get_by_role('link',name='Reception probability comparison').click()
    selected_records(page,1)
    expect(page.locator('#table-wrap tbody')).to_contain_text('975')
    page.get_by_role('link',name='Mixed Top 12').click()
    expect(page.locator('#table-wrap tbody tr').first).to_be_visible()
    expect(page.locator('[data-filter="side"]')).to_have_value('mixed')
    set_filter(page,'capacity','6')
    expect(page.locator('[data-filter="capacity"]')).to_have_value('6')
    expect(page.locator('#table-wrap tbody tr').first).to_be_visible()
    page.get_by_role('link',name='38-slot portfolios').click()
    expect(page.locator('#table-wrap tbody tr').first).to_be_visible()
    expect(page.locator('[data-filter="schedule"]')).to_have_value('3x6+10x2')
    expect(page.locator('[data-sort="tickets_won"]')).to_be_visible()
    page.get_by_role('link',name='Repeat the same ticket').click()
    selected_records(page,1)
    page.locator('[data-record="0"]').click()
    expect(page.locator('#detail')).to_contain_text('Duplicate completed tickets')
    page.get_by_role('button',name='Close record').click()
    page.get_by_role('link',name='Longest reception',exact=True).click()
    selected_records(page,2)
    expect(page.locator('#table-wrap tbody')).to_contain_text('Higher loss')
    page.get_by_role('link',name='Same-case 3–12 weeks').click()
    selected_records(page,10)
    expect(page.locator('.window-comparison meter')).to_have_count(10)
    set_filter(page,'calendar_window','4')
    selected_records(page,1)
    expect(page.locator('#table-wrap tbody')).to_contain_text('cal4')
    page.locator('[data-record="0"]').click()
    expect(page.locator('#detail')).to_contain_text('Weekly available-window common intersection',ignore_case=True)
    expect(page.locator('#detail')).to_contain_text('Interval low')
    page.get_by_role('button',name='Close record').click()
    page.get_by_role('link',name='Original Top 12 Unders').click()
    selected_records(page,1)
    row=page.locator('#table-wrap tbody tr').first
    expect(row).to_contain_text('original_preslate')
    assert row.locator('td').all_text_contents()[4:6]==['37','9']
    page.get_by_role('link',name='Pregame coverage').click()
    expect(page.locator('#table-wrap tbody tr').first).to_be_visible()
    expect(page.locator('#table-wrap')).to_contain_text('486')
    if screenshot:
        page.get_by_role('link',name='Same-case 3–12 weeks').click()
        expect(page.locator('.window-comparison meter')).to_have_count(10)
        page.screenshot(path=screenshot)
        page.locator('.window-comparison').screenshot(path=screenshot.with_stem(screenshot.stem+'-chart'))
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def check_audit_diagrams(page,url):
    h1=[{'cohort':'Frozen Top 12 selections','side':'under','model':'1','category':'All'},
        {'cohort':'All available external offers','side':'under','model':'1_cal','category':'rec'}]
    check_reliability(page,url,'h1_confidence',{'side':'under'},h1,'./data/probability_audit/manifest.json')
    workload=[{'category':'receptions','position':p,'threshold':v,'period':period,'model':model} for p,v,period,model in (
        ('WR',3.5,'2023–2025','threshold-player-empirical-v1'),('TE',2.5,'2026 W1–12','threshold-role-empirical-v1'))]
    check_reliability(page,url,'workload_reliability',{'category':'receptions'},workload,'./data/workload_audit/index.json')
    leaf=[{'category':'pass_td','model':'C02 Leaf · H-MULTI','side':s,'period':'2026 W5–7'} for s in ('Over','Push')]
    check_reliability(page,url,'reliability',{'category':'pass_td'},leaf,'./data/laws/manifest.json')


def check_tactical_periods(page,url):
    page.goto(url+'#/defense')
    expect(page.locator('#dataset-select')).to_have_value('defense_rank_comparison')
    selected_records(page,32)
    expect(page.locator('[data-filter="category"]')).to_have_value('pass_yd')
    expect(page.locator('[data-sort="native_mean_rank"]')).to_contain_text('per known player-game')
    page.goto(url+'#/defense?dataset=defense_rank_comparison&team=MIN&position=QB&category=pass_yd')
    selected_records(page,1)
    keys=page.locator('#table-wrap th button[data-sort]').evaluate_all('(buttons)=>buttons.map(b=>b.dataset.sort)')
    cells=page.locator('#table-wrap tbody tr').first.locator('td')
    assert cells.nth(keys.index('native_mean_rank')).inner_text()=='1'
    assert cells.nth(keys.index('group_mean_rank')).inner_text()=='2'
    assert cells.nth(keys.index('efficiency_rank')).inner_text()=='14'
    page.goto(url+'#/defense?dataset=run_directions')
    selected_records(page,32)
    expect(page.locator('[data-filter="group"]')).to_have_value('left')
    page.goto(url+'#/defense?dataset=period_defense')
    selected_records(page,32)
    expect(page.locator('[data-filter="period"]')).to_have_value('H1')
    page.goto(url+'#/offense?dataset=prospective_play_distributions')
    selected_records(page,28)
    page.goto(url+'#/defense?dataset=defensive_rank_support&team=CLE&position=RB&category=rec')
    selected_records(page,1)
    keys=page.locator('#table-wrap th button[data-sort]').evaluate_all('(buttons)=>buttons.map(b=>b.dataset.sort)')
    cells=page.locator('#table-wrap tbody tr').first.locator('td')
    for key,value in [('native_known','21'),('appearances','35'),('reconciled_known','34'),('reconciled_rank','3')]:
        assert cells.nth(keys.index(key)).inner_text()==value
    page.goto(url+'#/offense?dataset=coherent_player_opportunities&team=PHI&category=pass_att')
    expect(page.locator('#table-wrap tbody tr').first).to_contain_text('PHI')
    expect(page.locator('[data-sort="team_budget"]')).to_be_visible()
    page.goto(url+'#/offers?dataset=corrected_probability_scores&category=rec&arm=1_cal&q=Lab+repaired')
    selected_records(page,1)
    keys=page.locator('#table-wrap th button[data-sort]').evaluate_all('(buttons)=>buttons.map(b=>b.dataset.sort)')
    assert page.locator('#table-wrap tbody tr').first.locator('td').nth(keys.index('scored')).inner_text()=='543'
    page.goto(url+'#/sources?dataset=field_matrix&q=run_gap')
    expect(page.locator('#table-wrap tbody tr').first).to_contain_text('run_gap')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def check_sequence_rankings(page, url, screenshot=None):
    page.goto(url+'#/rankings')
    expect(page.locator('h1')).to_have_text('Rush, reception & period rankings')
    selected_records(page,32)
    expect(page.locator('[data-period="week"]')).to_have_value('0')
    expect(page.locator('[data-filter="position"]')).to_have_value('RB')
    if screenshot:
        page.screenshot(path=screenshot)
    page.get_by_role('link',name='Offense’s opening five').click()
    expect(page.locator('[data-filter="position"]')).to_have_value('ALL')
    expect(page.locator('[data-filter="side"]')).to_have_value('offense')
    page.locator('[data-period="week"]').select_option('1')
    page.locator('[data-filter="team"]').select_option('ARI')
    selected_records(page,1)
    page.locator('#table-wrap [data-record]').click()
    expect(page.locator('#detail')).to_contain_text('2, 11, 4, 2, 0')
    page.locator('#detail [data-close]').click()
    page.goto(url+'#/rankings?dataset=reception_threshold_teams&season=2026&week=1&side=offense&team=BUF&position=WR&threshold=40')
    expect(page.locator('#dataset-select')).to_have_value('reception_threshold_teams')
    selected_records(page,1)
    headings=page.locator('#table-wrap th [data-sort]').evaluate_all('(b)=>b.map(t=>t.dataset.sort)')
    cells=page.locator('#table-wrap tbody tr').first.locator('td')
    assert cells.nth(headings.index('reception_frequency')).inner_text()=='9.09%'
    page.locator('[data-filter="threshold"]').select_option('50')
    expect(cells.nth(headings.index('qualifying_receptions'))).to_have_text('0')
    page.goto(url+'#/rankings?dataset=reception_long_players&season=2026&week=1&team=BUF&position=WR')
    expect(page.locator('#dataset-select')).to_have_value('reception_long_players')
    selected_records(page,4)
    page.locator('#table-wrap').get_by_role('link', name='DJ Moore').click()
    expect(page.locator('.identity')).to_contain_text('GSIS player ID')
    expect(page.locator('h1')).to_have_text('DJ Moore')
    selected_records(page,1)
    page.reload()
    expect(page.locator('#table-wrap tbody tr').first).to_contain_text('43')
    page.goto(url+'#/rankings?dataset=reception_long_players&season=2026')
    expect(page.locator('[data-filter="position"]')).to_have_value('WR')
    expect(page.locator('.dataset-desc')).to_contain_text('games with at least one catch')
    expect(page.locator('[data-sort="appearances"]')).to_be_visible()
    expect(page.locator('[data-sort="receiver_games"]')).to_contain_text('Games with a catch')
    page.locator('[data-filter="min_catch_games"]').select_option('5')
    page.locator('[data-sort="longest"]').click()
    expect(page.locator('[data-sort="longest"]')).to_contain_text('Season maximum')
    with page.expect_download() as download:
        page.locator('[data-export]').click()
    payload = json.loads(Path(download.value.path()).read_bytes())
    rows = payload['records']
    assert rows and all(r['receiver_games'] >= 5 for r in rows)
    assert all(r['receiver_games']+r['zero_reception_appearances']==r['appearances'] for r in rows)
    assert rows == sorted(rows, key=lambda r: r['longest'], reverse=True)
    edition = payload['editions']['2026']
    expect(page.locator('.release-stamp')).to_contain_text(f"Season 2026 · Week 1–{edition['last_week']}")
    if edition.get('scheduled_games',0)>edition['last_week_games']:
        expect(page.locator('.release-stamp')).to_contain_text('(partial)')
    page.goto(url+'#/rankings?dataset=period_qb_pass_yards&season=2025&week=1&side=defense&period=Q1')
    expect(page.locator('#dataset-select')).to_have_value('period_qb_pass_yards')
    selected_records(page,32)
    assert '/2025/' in page.locator('.source-details a').first.get_attribute('href')
    with page.expect_download() as download:
        page.locator('[data-export]').click()
    payload = json.loads(Path(download.value.path()).read_bytes())
    assert '/2025/' in payload['source_url']
    assert all(p['as_of']==payload['as_of']==payload['editions']['2025']['as_of'] for p in payload['partitions'])
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.goto(url+'#/rankings?dataset=period_rb_player_yards&season=2026&week=1&period=H2')
    expect(page.locator('#dataset-select')).to_have_value('period_rb_player_yards')
    expect(page.locator('#table-wrap tbody tr').first).to_be_visible()
    link=page.locator('#table-wrap a.player-link').first
    expect(link).to_be_visible()
    assert 'gsis_id=' in link.get_attribute('href')
    page.goto(url+'#/rankings?dataset=ranking_updates')
    expect(page.locator('#dataset-select')).to_have_value('ranking_updates')
    expect(page.locator('#table-wrap tbody tr').first).to_be_visible()


def run(args):
    site = args.site.resolve()
    url = args.url.rstrip('/') + '/' if args.url else LOCAL
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    browser_path = args.chromium or shutil.which('chromium') or shutil.which('google-chrome')
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=browser_path, headless=True)
        page = browser.new_page(viewport={'width': 1440, 'height': 1050}, device_scale_factor=1)
        errors = []
        page.on('pageerror', lambda err: errors.append(str(err)))
        if not args.url:
            intercept_local(page, site)
        elif args.system_ca:
            use_system_ca(page, url)
            print('Rendering live HTTPS responses verified with the system CA', flush=True)
        page.goto(url)
        expect(page.locator('h1')).to_have_text('Research dashboard')
        expect(page.locator('.mini tr').nth(1)).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        # For the remote check read the actual published release; newer boards remain valid.
        board, season, week = page.evaluate("""async () => {
          const m=await (await fetch('./data/research/manifest.json')).json();
          const ds=m.datasets.find(d=>d.id==='players');
          const parts=ds.partitions.filter(p=>p.season===m.season && p.week===m.week);
          const rows=await Promise.all(parts.map(async p=>(await fetch('./data/research/'+p.path)).json()));
          return [rows.flat(),m.season,m.week]
        }""")
        assert board
        expect(page.locator('.metric').first).to_contain_text(f'{len(board):,}')
        expect(page.locator('.bar').first).to_be_visible()
        if args.screenshots:
            page.screenshot(path=args.screenshots/'dashboard-desktop.png')
        preview_search=page.get_by_role('searchbox', name='Search matchup preview')
        preview_search.fill(board[0]['player'])
        expect(page.locator('.mini tbody tr').first).to_contain_text(board[0]['player'])
        preview_search.fill('')
        page.locator('[data-mini-sort="factor"]').click()
        page.locator('[data-mini-sort="factor"]').click()
        expect(page.locator('.mini th[aria-sort]')).to_have_attribute('aria-sort','descending')
        page.get_by_role('link', name='Explore player matchups').click()
        selected_records(page, len(board))
        expect(page.locator('#table-wrap tbody tr')).to_have_count(min(len(board), 30))
        if len(board) > 30:
            page.locator('[data-pg="next"]').click()
            expect(page.locator('#pager')).to_contain_text('Page 2')
            page.locator('[data-pg="prev"]').click()
        value = board[0]['category']
        page.locator('[data-filter="category"]').select_option(value)
        category_rows = [r for r in board if r['category'] == value]
        selected_records(page, len(category_rows))
        name = category_rows[0]['player']
        page.get_by_role('searchbox').fill(name)
        matched = [r for r in category_rows if any(name.casefold() in str(v).casefold() for v in r.values())]
        selected_records(page, len(matched))
        page.get_by_role('searchbox').fill('unmatched-xyz-no-record')
        expect(page.locator('#table-wrap')).to_contain_text('No matching records')
        page.get_by_role('button', name='Reset filters').first.click()
        selected_records(page, len(board))
        page.locator('[data-sort="rank"]').click()
        expect(page.locator('th[aria-sort]')).to_have_attribute('aria-sort', 'ascending')
        assert int(page.locator('#table-wrap tbody td').first.inner_text()) == min(r['rank'] for r in board)
        page.locator('[data-sort="rank"]').click()
        assert int(page.locator('#table-wrap tbody td').first.inner_text()) == max(r['rank'] for r in board)
        page.locator('#columns').check()
        expect(page.locator('[data-sort="player_id"]')).to_be_visible()
        page.locator('[data-record="0"]').click()
        expect(page.locator('#detail')).to_be_visible()
        expect(page.locator('#detail-content')).to_contain_text('Sleeper ID')
        page.get_by_role('button', name='Close record').click()
        page.locator('[data-filter="team"]').select_option(board[0]['team'])
        expected_team = [r for r in board if r['team'] == board[0]['team']]
        selected_records(page, len(expected_team))
        with page.expect_download() as result:
            page.get_by_role('button', name='Export results').click()
        payload = json.loads(Path(result.value.path()).read_text())
        assert len(payload['records']) == len(expected_team) and payload['dataset'] == 'players'
        assert all(r['team'] == board[0]['team'] for r in payload['records'])
        # Real player IDs survive deep-link reload; matching a rendered name is insufficient.
        link = page.locator('#table-wrap a.player-link').first
        player_url = link.get_attribute('href')
        assert 'player_id=' in player_url
        link.click()
        expect(page.locator('.identity')).to_contain_text('Sleeper player ID')
        page.reload()
        expect(page.locator('.identity')).to_be_visible()
        page.locator('#dataset-select').select_option('players')
        expect(page.locator('#table-wrap tbody tr').first).to_be_visible()
        target_id = page.evaluate("new URLSearchParams(location.hash.split('?')[1]).get('player_id')")
        selected_records(page, sum(str(r['player_id']) == target_id for r in board))
        team_link=page.locator('#table-wrap a.team-code').first
        team_name=team_link.inner_text()
        team_link.click()
        expect(page.locator('h1')).to_have_text(team_name + ' team profile')
        expect(page.locator('#result-count')).to_be_visible()
        for section in SECTIONS:
            page.goto(url + '#/' + section)
            expect(page.locator('.section-heading h1')).to_be_visible()
            expect(page.locator('#result-count')).to_be_visible(timeout=25000)
            assert page.locator('.load-error').count() == 0, section
        # Follow every dataset registered in the published manifests through a real section.
        routes=page.evaluate("""async () => {
          const {sections}=await import('./catalog.js');
          const {datasets,sourceFailures}=await import('./store.js');
          if (sourceFailures.length) throw Error(sourceFailures.join('. '));
          return [...datasets.keys()].map(id=>{
            const found=Object.entries(sections).find(([,entry])=>entry[1].includes(id));
            return [id,(found && found[0]) || (id==='refreshes'?'status':'')];
          })
        }""")
        for dataset, section in routes:
            assert section, f'Published dataset has no route: {dataset}'
            # These controls belong to the frozen 2026 study, including after a rollover.
            frozen = '&season=2026' if dataset in ('accuracy','top_picks') else ''
            page.goto(url+'#/'+section+'?dataset='+dataset+frozen)
            expect(page.locator('#result-count')).to_be_visible(timeout=25000)
            assert not page.locator('.load-error').count(), dataset
            if page.locator('#dataset-select').count():
                assert page.locator('#dataset-select').input_value()==dataset
            if dataset=='comparables':
                peer_link=page.locator('#table-wrap tbody tr').first.locator('td').nth(2).locator('a')
                expect(peer_link).to_be_visible()
                assert 'player_id=' in peer_link.get_attribute('href')
            if dataset=='reliability':
                expect(page.locator('.reliability-chart svg circle').first).to_be_visible()
                options=page.locator('#plot-series option').count()
                assert options>1
                page.locator('#plot-series').select_option(index=options-1)
                expect(page.locator('.reliability-chart small')).to_contain_text('observations')
            if dataset=='accuracy':
                expect(page.locator('.method-bars')).to_contain_text('54.870')
            if dataset=='top_picks':
                expect(page.locator('.ticket-cards')).to_contain_text('36–9')
        print(f'Exercised {len(routes)} registered tables, including the matched pilot, reliability diagram and frozen ticket controls.')
        check_predictive_audit(page,url)
        check_tactical_periods(page,url)
        check_evidence_lanes(page,url)
        check_selection_members(page,url)
        check_audit_diagrams(page,url)
        check_scientific_leaderboard(page,url)
        check_selection_research(page,url,args.screenshots/'selection-desktop.png' if args.screenshots else None)
        check_balanced_selection(page,url,args.screenshots/'balanced-desktop.png' if args.screenshots else None)
        check_incremental_research(page,url,args.screenshots/'incremental-desktop.png' if args.screenshots else None)
        check_market_archive(page,url,args.screenshots/'archive-desktop.png' if args.screenshots else None)
        check_section85(page,url)
        check_section84(page,url,args.screenshots/'section84-desktop.png' if args.screenshots else None)
        check_section83(page,url,args.screenshots/'section83-desktop.png' if args.screenshots else None)
        check_addendum_market(page,url,args.screenshots/'market-desktop.png' if args.screenshots else None)
        check_history_length(page,url,args.screenshots/'windows-desktop.png' if args.screenshots else None)
        check_extended_windows(page,url,args.screenshots/'extended-history-desktop.png' if args.screenshots else None)
        check_sequence_rankings(page,url,args.screenshots/'rankings-desktop.png' if args.screenshots else None)
        if args.screenshots:
            page.goto(url + '#/players')
            expect(page.locator('#result-count')).to_be_visible()
            page.screenshot(path=args.screenshots/'players-desktop.png')
        for width in (320, 390, 768):
            page.set_viewport_size({'width':width,'height':844})
            page.goto(url + '#/overview')
            expect(page.locator('.mini tbody tr').first).to_be_visible()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
            page.get_by_role('button',name='Browse all research sections').click()
            expect(page.locator('#menu')).to_be_visible()
            page.locator('#menu a[href="#/defense"]').click()
            expect(page.locator('#result-count')).to_be_visible()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
            if width == 390 and args.screenshots:
                page.screenshot(path=args.screenshots/'defense-mobile.png')
                page.goto(url + '#/overview')
                expect(page.locator('.mini tbody tr').first).to_be_visible()
                page.screenshot(path=args.screenshots/'dashboard-mobile.png', full_page=True)
            if width == 390:
                check_predictive_audit(page,url)
                check_tactical_periods(page,url)
                check_evidence_lanes(page,url,mobile=True)
                check_selection_members(page,url)
                check_audit_diagrams(page,url)
                check_scientific_leaderboard(page,url)
                check_selection_research(page,url,args.screenshots/'selection-mobile.png' if args.screenshots else None)
                check_balanced_selection(page,url,args.screenshots/'balanced-mobile.png' if args.screenshots else None)
                check_incremental_research(page,url,args.screenshots/'incremental-mobile.png' if args.screenshots else None)
                check_addendum_market(page,url,args.screenshots/'market-mobile.png' if args.screenshots else None)
                check_history_length(page,url,args.screenshots/'windows-mobile.png' if args.screenshots else None)
                check_extended_windows(page,url,args.screenshots/'extended-history-mobile.png' if args.screenshots else None)
                check_sequence_rankings(page,url,args.screenshots/'rankings-mobile.png' if args.screenshots else None)
                if args.screenshots:
                    page.goto(url+'#/offers?'+urlencode({'dataset':'h1_confidence','cohort':'Frozen Top 12 selections','side':'under','model':'1'}))
                    chart=page.locator('.reliability-chart')
                    expect(chart.locator('circle').first).to_be_visible()
                    chart.locator('.chart-bins summary').click()
                    chart.screenshot(path=args.screenshots/'reliability-mobile.png')
        if not args.url:
            damaged = browser.new_page()
            def corrupt(suffix, data):
                if suffix.startswith('data/research/players/') and suffix.endswith('.json'):
                    return data + b' '
                return data
            intercept_local(damaged, site, transform=corrupt)
            damaged.goto(url+'#/players')
            expect(damaged.get_by_role('alert')).to_contain_text('checksum differs')
            assert not damaged.locator('#table-wrap tbody tr').count()
            damaged.close()
            rank_alert=browser.new_page()
            prefix='data/ranking_updates/'
            altered={}
            index=json.loads((site/prefix/'index.json').read_bytes())
            for ds in index['datasets']:
                for part in ds['partitions']:
                    path=prefix+part['path']
                    data=json.loads((site/path).read_bytes())
                    for r in data:
                        if int(r['season'])==2026: r.update(state='Degraded',reason='Incomplete official credits')
                    body=json.dumps(data,separators=(',',':')).encode()
                    altered[path]=body
                    part['sha256']=hashlib.sha256(body).hexdigest()
            altered[prefix+'index.json']=json.dumps(index).encode()
            intercept_local(rank_alert,site,lambda suffix,data:altered.get(suffix,data))
            rank_alert.goto(url+'#/rankings')
            expect(rank_alert.locator('#ranking-status')).to_contain_text('Incomplete official credits')
            selected_records(rank_alert,32)
            rank_alert.close()
            stale=browser.new_page()
            def old_status(suffix,data):
                if suffix!='data/status.json':
                    return data
                receipt=json.loads(data)
                receipt.update({'checked_at':'2000-01-01T00:00:00Z','state':'Current'})
                return json.dumps(receipt).encode()
            intercept_local(stale,site,transform=old_status)
            stale.goto(url)
            expect(stale.locator('.alert')).to_contain_text('Refresh overdue')
            expect(stale.locator('.mini tbody tr').first).to_be_visible()
            stale.close()

        assert not errors, errors
        browser.close()
        print(f'Passed Chromium desktop and 320/390/768px checks on {season} W{week} ({len(board):,} real forecasts).')
        print('Checked 22 sections, history windows and statistical selections, evidence lanes, matched leaderboard panels, ordered membership, first-six flags, player/team deep links, sorting, filtering, pagination, downloads and evidence dialogs.')
        print('Verified Leaf, H1 and workload reliability coordinates, sample sizes, uncertainty intervals and empty confidence bins on desktop and mobile.')
        print('Verified current season and period ranks, signed first-five sequences, player GSIS drill-down and per-catch threshold rates.\nVerified corrected H1 scores, confidence-group outcomes, 53 target admission rows, matched longest-reception results, defensive support and weekly issuance on desktop and mobile.')


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', help='Base URL of the published Pages site')
    parser.add_argument('--system-ca', action='store_true', help='Render live HTTPS responses verified via the host system trust store')
    parser.add_argument('--site', type=Path, default=ROOT/'site')
    parser.add_argument('--chromium', default=os.getenv('CHROMIUM_PATH'))
    parser.add_argument('--screenshots', type=Path)
    run(parser.parse_args())
