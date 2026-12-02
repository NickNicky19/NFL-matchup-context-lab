"""Exercise the real built Pages tree in Chromium. Requires Playwright and Chromium.

Run: python tests/browser_ui.py
Use --url to repeat the same checks against a deployed project Pages subpath.
"""
import argparse
import json
import mimetypes
import os
from pathlib import Path
import shutil
from urllib.error import HTTPError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SUBPATH = '/NFL-matchup-context-lab/'
LOCAL = 'https://nfl-lab.test' + SUBPATH
SECTIONS = ('players', 'defense', 'offense', 'profiles', 'factors', 'adjustments', 'comparables',
            'workload', 'injuries', 'weather', 'splits', 'offers', 'accuracy', 'picks',
            'experiments', 'sources', 'coverage', 'status')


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
        try:
            response = urlopen(request, timeout=35)
        except HTTPError as error:
            response = error
        with response:
            if not response.url.startswith(url):
                raise RuntimeError('Hosted asset redirected outside the selected Pages project')
            route.fulfill(status=response.status, content_type=response.headers.get('Content-Type', 'application/octet-stream'),
                          body=response.read())
    page.route('**/*', respond)


def selected_records(page, expected):
    expect(page.locator('#result-count')).to_contain_text(f'{expected:,} matching')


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
        print('Checked 19 sections, project subpath, player/team deep links, sorting, filtering, pagination, downloads, evidence dialogs and page errors.')


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', help='Base URL of the published Pages site')
    parser.add_argument('--system-ca', action='store_true', help='Render live HTTPS responses verified via the host system trust store')
    parser.add_argument('--site', type=Path, default=ROOT/'site')
    parser.add_argument('--chromium', default=os.getenv('CHROMIUM_PATH'))
    parser.add_argument('--screenshots', type=Path)
    run(parser.parse_args())
