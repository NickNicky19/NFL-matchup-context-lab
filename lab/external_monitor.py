"""Daily nflverse availability and byte-verified aggregate coverage. No forecast inputs are changed."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import datetime, timedelta, timezone
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import tempfile
import zlib
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from .environment_io import USER_AGENT, encoded, sealed, sha
from .external_store import number, records, verify_file
from .release import ROOT, put, single_writer, validate_pack

API = 'https://api.github.com/repos/nflverse/nflverse-data/releases'
WEB = 'https://github.com/nflverse/nflverse-data/releases'
EVIDENCE = 'https://github.com/NickNicky19/NFL-matchup-context-lab/blob/main/'
ZONE = ZoneInfo('America/Chicago')
# Stable upstream release IDs. Every returned download URL must also bind the expected tag.
FAMILIES = {
    'rosters': (58152863, 'roster', 'Season roster'),
    'weekly_rosters': (73313637, 'roster_weekly', 'Weekly rosters'),
    'snap_counts': (58153010, 'snap_counts', 'PFR weekly player snap counts'),
    'pbp_participation': (71636554, 'pbp_participation', 'Play participation availability'),
}
ASSET_FIELDS = ('id', 'name', 'size', 'digest', 'state', 'updated_at')
COLUMNS = ('season', 'context_type', 'status', 'coverage', 'attempted_at', 'source_updated_at',
           'bytes_verified_at', 'first_week', 'week', 'source_rows', 'regular_rows', 'games',
           'identities', 'missing_identity_rows', 'duplicate_identity_rows', 'positive_offense_snaps',
           'zero_offense_snaps', 'unknown_offense_snaps', 'listed_assets', 'catalog_pages',
           'season_assets', 'source_sha256', 'source_url', 'evidence_url')


class IntakeError(ValueError):
    """Public-safe validation failures for an allowlisted source family."""


def utc(value):
    moment = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if moment.utcoffset() is None:
        raise IntakeError('Timezone required')
    return moment.astimezone(timezone.utc)


def now():
    return datetime.now(timezone.utc).isoformat()


def request(url, limit):
    headers = {'User-Agent': USER_AGENT}
    if url.startswith(API + '/'):
        headers.update({'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'})
        if os.environ.get('GITHUB_TOKEN'):
            headers['Authorization'] = 'Bearer ' + os.environ['GITHUB_TOKEN']
    with urlopen(Request(url, headers=headers), timeout=45) as result:
        body = result.read(limit + 1)
        if len(body) > limit:
            raise IntakeError('Source exceeded the bounded read limit')
        return body, result.headers.get('Link', '')


def inventory(family, season, fetch=request, archive=None):
    release, prefix, _ = FAMILIES[family]
    base = f'{API}/{release}/assets?per_page=100&page='
    lookup = re.compile(re.escape(prefix) + r'_(\d{4})\.(.+)')
    ids, names, years, matched, pages = set(), set(), set(), [], []
    unrecognized = []
    for page in range(1, 13):
        body, link = fetch(base + str(page), 2**21)
        entries = json.loads(body)
        if not isinstance(entries, list) or len(entries) > 100:
            raise IntakeError('Invalid GitHub asset inventory page')
        if not entries and page == 1:
            raise IntakeError('Empty source release cannot establish seasonal absence')
        if archive is not None:
            # Keep inspectable original metadata privately, including terminal pages. Public receipts
            # commit the response body and a stable identity projection that excludes download counts.
            sealed(archive / 'catalog' / (sha(body) + '.json'), body)
        canonical = []
        for asset in entries:
            label, identity = asset['name'], asset['id']
            if not isinstance(identity, int) or identity <= 0 or not isinstance(label, str):
                raise IntakeError('Invalid source asset identity')
            expected_url = WEB + '/download/' + family + '/' + quote(label, safe='')
            if asset['browser_download_url'] != expected_url or identity in ids or label in names:
                raise IntakeError('Asset listing changed across pages or has an unexpected origin')
            ids.add(identity)
            names.add(label)
            # Download counters and uploader metadata change without changing a source release.
            item = {key: asset.get(key) for key in ASSET_FIELDS}
            canonical.append(item)
            match = lookup.fullmatch(label)
            if match:
                year = int(match[1])
                years.add(year)
                if year == season:
                    matched.append(item)
            elif re.search(rf"(?<![0-9]){season}(?![0-9])", label):
                unrecognized.append(item)
        # Consume every advertised next page. Also request a terminal short/empty page if an
        # intermediary strips Link on a full page. Never infer absence from the first 100 rows.
        has_next = bool(re.search(r';\s*rel="next"', link))
        if has_next and len(entries) != 100:
            raise IntakeError('Inconsistent next link on partial GitHub page')
        pages.append({'page': page, 'count': len(entries), 'next_link': has_next,
                      'identity_sha256': sha(encoded(canonical)), 'body_sha256': sha(body)})
        if len(entries) < 100 and not has_next:
            if not years:
                raise IntakeError('No recognizable season in bound release inventory')
            return {'release_id': release, 'tag': family, 'api_url': base[:-1] + '1',
                    'pages': pages, 'asset_count': len(ids), 'available_seasons': sorted(years),
                    'matching_assets': sorted(matched, key=lambda a: a['name']),
                    'unrecognized_season_assets': sorted(unrecognized, key=lambda a: a['name'])}
    raise IntakeError('Source exceeded the release enumeration bound')


def summarize(path, asset, family, season, fields):
    verify_file(path, {'bytes': asset['size'], 'sha256': asset['digest'][7:]})
    counts, weeks, identities, games = Counter(), Counter(), set(), set()
    is_part = family == 'pbp_participation'
    with records(path, {'fields': fields}) as reader:
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise IntakeError('Malformed CSV row')
            counts['source_rows'] += 1
            if counts['source_rows'] > 300_000:
                raise IntakeError('Source exceeds the supported regular-season ingestion size')
            if is_part or family == 'snap_counts':
                event = row['nflverse_game_id' if is_part else 'game_id']
                match = re.fullmatch(r'(\d{4})_(\d{2})_([A-Z0-9]{2,3})_([A-Z0-9]{2,3})', event)
                if not match or int(match[1]) != season:
                    raise IntakeError('Event does not bind the requested season')
                week = int(match[2])
            if not is_part:
                if int(row['season']) != season:
                    raise IntakeError('Mixed-season asset')
                if row['game_type'] != 'REG':
                    counts['outside_regular_season'] += 1
                    continue
                if family == 'snap_counts' and int(row['week']) != week:
                    raise IntakeError('Event and weekly snap source disagree')
                week = int(row['week'])
            elif week > 18:
                counts['outside_regular_season'] += 1
                continue
            if not 1 <= week <= 18:
                raise IntakeError('Invalid regular-season week')
            counts['regular_rows'] += 1
            weeks[week] += 1
            if is_part:
                games.add(event)
                identity = (event, row['play_id'])
            elif family == 'snap_counts':
                games.add(event)
                identity = (event, row['team'], row['pfr_player_id'])
                snaps = number(row['offense_snaps'])
                if snaps is None:
                    counts['unknown_offense_snaps'] += 1
                elif not isinstance(snaps, int) or snaps < 0:
                    raise IntakeError('Invalid offensive snap count')
                else:
                    counts['positive_offense_snaps' if snaps else 'zero_offense_snaps'] += 1
            else:
                identity = (week, row['team'], row['gsis_id'])
            if any(part in ('', 'NA') for part in identity):
                counts['missing_identity_rows'] += 1
            elif identity in identities:
                counts['duplicate_identity_rows'] += 1
            else:
                identities.add(identity)
    if not identities or not weeks:
        raise IntakeError('No identity-qualified regular-season observations')
    result = {k: counts[k] for k in ('source_rows', 'regular_rows', 'outside_regular_season',
                                      'missing_identity_rows', 'duplicate_identity_rows')}
    result.update(identities=len(identities), weeks={str(w): weeks[w] for w in sorted(weeks)},
                  games=len(games) if is_part or family == 'snap_counts' else None)
    if family == 'snap_counts':
        for key in ('positive_offense_snaps', 'zero_offense_snaps', 'unknown_offense_snaps'):
            result[key] = counts[key]
    return result


def process(cache, family, season, found, last, schemas, observed, fetch, clock):
    _, prefix, _ = FAMILIES[family]
    candidates = {a['name']: a for a in found['matching_assets']}
    base = f'{prefix}_{season}'
    if not candidates:
        if found.get('unrecognized_season_assets'):
            return 'Unrecognized season filename', last
        if last and family != 'pbp_participation':
            raise IntakeError('Previously verified roster or snap season asset disappeared')
        return 'Absent from release', last
    asset = next((candidates[name] for name in (base + '.csv.gz', base + '.csv') if name in candidates), None)
    if asset is None:
        return 'Published in other formats', last
    digest = asset['digest'] or ''
    if asset['state'] != 'uploaded' or not re.fullmatch('sha256:[a-f0-9]{64}', digest):
        raise IntakeError('Source lacks a complete upload and SHA-256')
    if not isinstance(asset['size'], int) or asset['size'] <= 0:
        raise IntakeError('Source asset has invalid byte length')
    if utc(asset['updated_at']) > utc(observed):
        raise IntakeError('Source update follows observation')
    if asset['size'] > (64 if family == 'pbp_participation' else 12) * 1024**2:
        return 'Published above intake limit', last
    sig = digest[7:]
    schema = schemas[family]
    schema_hash = sha(encoded(schema))
    if last and (last['sha256'], last['bytes'], last['schema_sha256']) == (sig, asset['size'], schema_hash):
        verified, summary = last['bytes_verified_at'], last['summary']
        status = 'Verified unchanged'
    else:
        path = cache / sig / asset['name']
        if not path.is_file():
            raw, _ = fetch(WEB + '/download/' + family + '/' + asset['name'], asset['size'])
            if len(raw) != asset['size'] or sha(raw) != sig:
                raise IntakeError('Downloaded bytes differ from the GitHub asset digest or length')
            sealed(path, raw)
        summary = summarize(path, asset, family, season, schema)
        if last:
            previous = last['summary']
            if set(previous['weeks']) - set(summary['weeks']) or summary['regular_rows'] < previous['regular_rows'] / 2:
                raise IntakeError('Previously complete week or majority of source rows disappeared')
        verified, status = clock(), 'Verified'
    return status, {'asset_id': asset['id'], 'name': asset['name'], 'sha256': sig, 'bytes': asset['size'],
                    'source_updated_at': asset['updated_at'], 'bytes_verified_at': verified,
                    'schema_sha256': schema_hash, 'summary': summary}


def reference_schemas(root):
    files = json.loads((root / 'registry/external-inputs.json').read_bytes())['files']
    # Reference headers only. The historical release lock is never changed by this collector.
    templates = ('roster_2026.csv.gz', 'roster_weekly_2026.csv.gz', 'snap_counts_2026.csv.gz',
                 'pbp_participation_2025.csv')
    return {files[name]['family']: files[name]['fields'] for name in templates}


def latest(root, season):
    files = sorted((root / 'releases/external-intake' / str(season)).glob('*/*.json'))
    if not files:
        return None, None
    path = files[-1]
    raw = path.read_bytes()
    receipt = json.loads(raw)
    if sha(raw) != path.stem.split('-')[-1] or receipt['season'] != season:
        raise IntakeError('Previous external source receipt failed verification')
    return path, receipt


def verify_catalog(receipt_file, listing_file):
    """Replay a retained release-by-tag inventory against the separate paginated API receipts."""
    raw = receipt_file.read_bytes()
    receipt = json.loads(raw)
    if sha(raw) != receipt_file.stem.split('-')[-1]:
        raise IntakeError('Receipt hash conflict')
    source = listing_file.read_bytes()
    releases = json.loads(source)
    verified = {}
    for family, record in receipt['families'].items():
        observed = record['inventory']
        release, = (item for item in releases if item['id'] == FAMILIES[family][0] and item['tag_name'] == family)
        entries = sorted(release['assets'], key=lambda asset: asset['name'])

        def get_page(url, limit):
            page = int(url.rsplit('=', 1)[-1])
            return encoded(entries[100*(page-1):100*page]), ''

        replay = inventory(family, receipt['season'], get_page)
        keys = ('available_seasons', 'matching_assets', 'asset_count')
        if (any(replay[key] != observed[key] for key in keys) or
                [p['identity_sha256'] for p in replay['pages']] != [p['identity_sha256'] for p in observed['pages']]):
            raise IntakeError('Independent release catalog differs from the observed page identities')
        verified[family] = {'assets':replay['asset_count'], 'pages':len(replay['pages']),
                            'season_assets':len(replay['matching_assets'])}
    return {'receipt_sha256':sha(raw), 'independent_catalog_sha256':sha(source), 'families':verified}


def publish(root, path, receipt):
    stamp = receipt['completed_at']
    url = EVIDENCE + path.relative_to(root).as_posix()
    table = []
    for family, record in receipt['families'].items():
        proof = record.get('inventory') or {}
        previous = record.get('qualified') or {}
        numbers = previous.get('summary') or {}
        weeks = [int(w) for w in numbers.get('weeks', {})]
        message = {'Verified': 'Parsed source bytes with matching SHA-256 and registered header.',
                   'Verified unchanged': 'Same verified bytes and header as the retained receipt.',
                   'Absent from release': 'Complete release inventory contains no asset for this season.',
                   'Unrecognized season filename': 'The inventory contains a season-labeled asset outside the registered filename contract.',
                   'Published in other formats': 'Season assets exist. The registered CSV reader has no matching format.',
                   'Published above intake limit': 'Season CSV exceeds the bounded acquisition limit.',
                   'Degraded': 'Acquisition or validation failed.'}[record['status']]
        if previous and record['status'] not in {'Verified', 'Verified unchanged'}:
            message += ' Counts refer to the last verified asset.'
        row = dict(season=receipt['season'], context_type=FAMILIES[family][2], status=record['status'],
                   coverage=message, attempted_at=record['attempted_at'], first_week=min(weeks, default=None),
                   week=max(weeks, default=None), source_url=WEB + '/tag/' + family, evidence_url=url,
                   source_sha256=previous.get('sha256'), source_updated_at=previous.get('source_updated_at'),
                   bytes_verified_at=previous.get('bytes_verified_at'), listed_assets=proof.get('asset_count'),
                   catalog_pages=len(proof['pages']) if proof else None,
                   season_assets=len(proof['matching_assets']) if proof else None)
        row.update({key: numbers[key] for key in COLUMNS if key in numbers})
        table.append({key: row.get(key) for key in COLUMNS})
    table.sort(key=lambda row: row['context_type'])
    dest = root / 'site/data/external_live'
    dest.mkdir(parents=True, exist_ok=True)
    file = 'coverage.json'
    raw = encoded(table)
    # Publish through a staged, validated pack; the immutable receipt also recovers an interrupted publish.
    with tempfile.TemporaryDirectory(dir=dest.parent) as temporary:
        stage = Path(temporary)
        (stage / file).write_bytes(raw)
        dataset = {'id': 'external_live_coverage', 'title': 'Daily roster, snap and participation coverage',
                   'description': 'Public nflverse release inventory and byte-verified regular-season coverage. '
                                  'A later snapshot cannot establish what was known at a prior forecast origin.',
                   'status': 'Source monitoring', 'as_of': stamp, 'row_count': len(table), 'source_url': url,
                   'columns': [{'key':key, 'label':key.replace('_', ' ').capitalize()} for key in COLUMNS],
                   'partitions':[{'path':file, 'rows':len(table), 'season':receipt['season'],
                                  'sha256':sha(raw), 'bytes':len(raw)}]}
        put(stage/'index.json', {'schema_version':1, 'as_of':stamp, 'datasets':[dataset]})
        validate_pack(stage/'index.json')
        for name in (file, 'index.json'):
            os.replace(stage / name, dest / name)


def refresh(root, cache, fetch=request, clock=now, retry_degraded=False):
    root, cache = root.resolve(), cache.resolve()
    if cache.is_relative_to(root):
        raise IntakeError('Source cache must be outside the public checkout')
    season = json.loads((root/'site/data/research/manifest.json').read_bytes())['season']
    if not isinstance(season, int) or not 2002 <= season <= 2100:
        raise IntakeError('Invalid board season')
    schemas = reference_schemas(root)
    with single_writer(root/'.git/external-monitor.lock'):
        prior_file, prior = latest(root, season)
        started = clock()
        day = utc(started).astimezone(ZONE).date().isoformat()
        if prior and utc(started) < utc(prior['completed_at']):
            raise IntakeError('Clock precedes the previous immutable intake')
        previous = prior['families'] if prior else {}
        current = dict(previous)
        attempted = False
        for family in FAMILIES:
            old = previous.get(family, {})
            same_day = old.get('operating_date') == day
            cooling_down = same_day and utc(started) - utc(old['attempted_at']) < timedelta(hours=4)
            if same_day and (old['status'] != 'Degraded' or old['attempts_today'] >= 2 or
                             (cooling_down and not retry_degraded)):
                continue
            attempted = True
            observed = clock()
            record = {'attempted_at': observed, 'operating_date':day,
                      'attempts_today':(old['attempts_today'] + 1) if same_day else 1,
                      'qualified':old.get('qualified')}
            try:
                record['inventory'] = inventory(family, season, fetch, cache)
                record['catalog_observed_at'] = clock()
                record['status'], record['qualified'] = process(cache, family, season, record['inventory'],
                        old.get('qualified'), schemas, record['catalog_observed_at'], fetch, clock)
            except (OSError, ValueError, KeyError, TypeError, EOFError, HTTPException, csv.Error, zlib.error) as exc:
                record['status'] = 'Degraded'
                # Never serialize response bodies, headers, credentials or local cache paths into a receipt.
                record['error'] = ('HTTP ' + str(exc.code)) if isinstance(exc, HTTPError) else type(exc).__name__
                if isinstance(exc, IntakeError):
                    record['detail'] = str(exc)
                print(family, record['error'], record.get('detail', ''))
            current[family] = record
        degraded = any(r['status'] == 'Degraded' for r in current.values())
        if not attempted:
            # Repair a partially installed pack even when the day does not require an upstream request.
            publish(root, prior_file, prior)
            return not degraded
        completed = clock()
        receipt = {'version':'external-live-intake-v1', 'season':season, 'timezone':'America/Chicago',
                   'operating_date':day, 'started_at':started, 'completed_at':completed, 'families':current}
        raw = encoded(receipt)
        name = utc(completed).strftime('%Y%m%dT%H%M%S.%fZ') + '-' + sha(raw) + '.json'
        path = root/'releases/external-intake'/str(season)/day/name
        sealed(path, raw)
        publish(root, path, receipt)
        print(json.dumps({'season':season,'day':day,'families':{key:r['status'] for key,r in current.items()}}))
        return not degraded


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--cache',type=Path)
    parser.add_argument('--verify-catalog',type=Path,metavar='RELEASES_JSON',
                        help='Recheck a public receipt against a retained release-by-tag listing')
    parser.add_argument('--receipt',type=Path,help='Receipt for --verify-catalog')
    parser.add_argument('--retry-degraded',action='store_true',
                        help='Retry failed families after transport restoration, within the two-attempt daily limit')
    args=parser.parse_args()
    if args.verify_catalog and args.receipt:
        print(json.dumps(verify_catalog(args.receipt, args.verify_catalog), sort_keys=True))
        raise SystemExit(0)
    if not args.cache or args.verify_catalog or args.receipt:
        parser.error('Supply --cache to collect or --verify-catalog with --receipt for offline verification')
    raise SystemExit(0 if refresh(args.root, args.cache, retry_degraded=args.retry_degraded) else 2)
