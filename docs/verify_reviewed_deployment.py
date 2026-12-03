"""Verify the hosted review tables against immutable Git, original Session C scores and source masks."""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
from pathlib import Path
import subprocess
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
PAGES = 'https://nicknicky19.github.io/NFL-matchup-context-lab/'
COUNT_FIELDS = ('eligible', 'available', 'technically_unavailable', 'graded', 'selected',
                'intentional_ties', 'eligible_unknown', 'available_unknown', 'statistical_dnp_available')
BIN_FIELDS = {'available':'total', 'graded':'decided', 'unknown':'unknown',
              'statistical_dnp':'void', 'distinct_games':'games', 'mean_on_graded':'mean_p',
              'observed_hit_rate':'observed', 'mean_on_available':'all_available_mean_p'}


def check(test, message):
    if not test:
        raise ValueError(message)


def equal(a, b):
    if a is None or b is None:
        return a is b
    return math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-12)


def panel_key(r):
    return r['model'], r['category'], str(r['week'])


def unique(rows, key):
    result = {}
    for row in rows:
        identity = key(row)
        check(identity not in result, f'Duplicate identity {identity}')
        result[identity] = row
    return result


def get(url):
    with urlopen(Request(url, headers={'User-Agent':'NFL Lab published research readback',
                                       'Cache-Control':'no-cache'}), timeout=35) as response:
        check(response.status == 200 and response.url == url, 'Unexpected hosted response')
        return response.read()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def readback(ref, cache=None):
    def git_file(path):
        return subprocess.check_output(['git','-C',str(ROOT),'show',ref+':'+path])

    manifest_path = 'data/review35/index.json'
    def hosted(path):
        data = get(PAGES+path+'?review='+ref)
        check(data == git_file('site/'+path), 'Hosted bytes differ from Git: '+path)
        return data

    raw = hosted(manifest_path)
    manifest = json.loads(raw)
    lock = json.loads(git_file('registry/reviewed-deliveries-35.json'))
    receipt = json.loads(git_file('reports/reviewed-deliveries-35.json'))
    check(sha(raw) == receipt['derived_manifest_sha256'], 'Unexpected reviewed manifest')
    pack = defaultdict(list)
    parts = 0
    for table in manifest['datasets']:
        for part in table['partitions']:
            data = hosted('data/review35/'+part['path'])
            rows = json.loads(data)
            check((len(data),len(rows),sha(data)) == (part['bytes'],part['rows'],part['sha256']),
                  'Partition content commitment differs')
            pack[table['id']].extend(rows)
            parts += 1
    sizes = {name:len(rows) for name,rows in pack.items()}
    check(sizes == receipt['published_table_rows'], 'Changed publication counts')
    def source(name):
        record = lock['files'][name]
        raw = (cache/name).read_bytes() if cache else get(record['url'])
        check((sha(raw), len(raw)) == (record['sha256'],record['bytes']), 'Changed source '+name)
        return json.loads(gzip.decompress(raw) if name.endswith('.gz') else raw)

    orig = unique(source('LAB_H1_PANELS.json.gz'),panel_key)
    shown = unique(pack['reviewed_h1_panels'], panel_key)
    check(orig.keys() == shown.keys(), 'H1 source frame differs')
    bins = unique(pack['reviewed_h1_reliability'], lambda r:(panel_key(r), round(r['lower']*10)))
    for key, row in shown.items():
        src = orig[key]
        check(all(src[k] == row[k] for k in COUNT_FIELDS), 'Coverage mask mismatch')
        check(row['venue_void'] == src['verified_market_void'] and row['base_model'] == src['model_family_at_test']
              and row['source_method'] == src['source_method'] and row['season'] == src['season'], 'Attribution mismatch')
        for field, native in [('native_binary_brier','brier_binary_over'),('natural_log_loss','log_loss'),
                              ('native_bias','mean_forecast_minus_observed')]:
            check(equal(row[field], src[native]), 'H1 score mismatch')
        for n, native in enumerate(src['reliability_bins']):
            displayed = bins[key,n]
            check(all(equal(displayed[k], native[v]) for k,v in BIN_FIELDS.items()), 'H1 bin mismatch')
    check(len(bins) == len(orig)*10, 'Unmatched reliability rows')
    selected = unique(pack['reviewed_selected_reliability'],lambda r:(r['model'],r['side'],round(r['lower']*10)))
    verified_selected = set()
    for group in source('SELECTED_RELIABILITY.json'):
        for n,native in enumerate(group['bins']):
            key = group['method'],group['side'],n
            displayed = selected[key]
            for field, source_field in BIN_FIELDS.items():
                if field != 'mean_on_available':
                    check(equal(displayed[field],native['distinct_games' if field=='distinct_games' else source_field]),
                          'Selected reliability mismatch')
            verified_selected.add(key)
    check(verified_selected == selected.keys(), 'Unmatched selection reliability rows')
    native_b = {r['model']:(r['horizon'], r['h1_nominal_overlap_all_weeks'], r['h1_qualified'])
                for r in pack['reviewed_h2_scales'] if r['model'].startswith('B::')}
    check(len(native_b) == 2 and set(native_b.values()) == {('Native kickoff-left-limit',69,0)}, 'Changed B horizon')
    linked = {row['file']:{k:v for k,v in row.items() if k!='file'} for row in pack['reviewed_delivery_inputs']}
    check(linked == lock['files'], 'Hosted source index differs from the original locks')
    current, = json.loads(hosted('data/monitoring/probability_research.json'))
    origins = [{'captured':r['as_of'], 'source':r['source'], 'events':r['events'], 'windows':r['windows']}
               for r in pack['website_context_origins']]
    scientific = receipt['session_c']
    return {'source_commit': ref, 'observed_at':datetime.now(timezone.utc).isoformat(),
            'site':PAGES, 'manifest_sha256':sha(raw), 'verified_tables':len(pack), 'verified_partitions':parts,
            'verified_rows':sum(sizes.values()), 'table_rows':sizes, 'h1_keys_matched':len(shown),
            'h1_native_reliability_bins_matched':len(bins), 'selected_native_bins_matched':len(verified_selected),
            'verified_original_score_file':lock['files']['LAB_H1_PANELS.json.gz']['sha256'],
            'duplicate_or_conflicting_panels':0,'native_b_completion_scopes':native_b,
            'outcome_mask':{k:scientific[k] for k in ('external_half_point_cases','decided','unknown','dnp_category_views','dnp_unique_player_games','verified_bookmaker_void_count')},
            'distinct_area_weather_captures':origins,'current_exact_offer_coverage':current,'passed':True}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ref', required=True)
    parser.add_argument('--source-cache', type=Path, help='Optional directory of the immutable source files.')
    args = parser.parse_args()
    revision = subprocess.check_output(['git','-C',str(ROOT),'rev-parse','--verify','--end-of-options',
                                        args.ref+'^{commit}']).decode().strip()
    print(json.dumps(readback(revision,args.source_cache),indent=2,sort_keys=True))
