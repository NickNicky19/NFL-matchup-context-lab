"""Verify source-free deployment contents and every partition's digest before Pages publication."""
import argparse
import hashlib
import gzip
import json
from pathlib import Path
import re
import subprocess

from .release import ROOT, validate_pack

PRIVATE_FILE = {'.xlsx','.xls','.sqlite','.sqlite3','.db','.zip','.gz','.parquet','.pkl','.pem','.key','.env','.csv'}
PRIVATE_TEXT = (
    re.compile(rb'docs\.google\.com/(?:spreadsheets|document)/d/[\w-]{20,}'),
    re.compile(rb'(?i)\b(?:github_pat_[\w]{30,}|gh[pousr]_[A-Za-z0-9]{28,}|sk-proj-[A-Za-z0-9_-]{24,})\b'),
    re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
    re.compile(rb'/tmp/codex-remote-attachments/[^\s/]+/[^\s/]+/\d-'),
)
SITE_TYPES = {'.json','.js','.css','.html','.webp','.woff','.woff2','.txt','.md','.svg','.ico','.png'}


# Only the exact, individually reviewed projections of native statistical forecasts.
# The two original offer cohorts and source law payloads are kept outside Git.
STATISTICAL_PROJECTIONS = {
    ROOT/'reports/ranking-supplement/extremes-w13-public.ndjson.gz':
        '0db4618c973f07cd9d43ba429e8068d8584087d85db40eacbe74567d19c47a27',
    ROOT/'reports/ranking-supplement/period-eval-w13-public.ndjson.gz':
        'ecf614f2a0a3a4523a85c818fede5426cd956768441f9646dbf023c26a4f158a',
}


def inspect(path, public_site):
    projection_hash = None if public_site else STATISTICAL_PROJECTIONS.get(path)
    if path.is_symlink() or (path.suffix.lower() in PRIVATE_FILE and not projection_hash) or path.name.startswith('.env'):
        raise ValueError(f'Nonpublishable file type: {path}')
    if public_site and path.name != '.nojekyll' and path.suffix not in SITE_TYPES:
        raise ValueError(f'Unregistered Pages asset type: {path}')
    data = path.read_bytes()
    if projection_hash:
        if hashlib.sha256(data).hexdigest() != projection_hash:
            raise ValueError(f'Changed public statistical forecast projection: {path}')
        data = gzip.decompress(data)
    if any(p.search(data) for p in PRIVATE_TEXT) or data.startswith((b'SQLite format 3',b'PK\x03\x04')):
        raise ValueError(f'Restricted source payload in {path}')
    return data



# The event, side, ordered rank and research disposition may be published.
# An exact quote, individual price or per-leg gap would expose private market terms.
PRIVATE_SELECTION_FIELDS = {'line','offered_line','threshold','price','odds','over_price','under_price',
                            'book','quote_time','gap','scaled_gap','ranking_score','score','raw_quote',
                            'source_locator','private_terms','exact_offers'}


def inspect_selection(value):
    if isinstance(value,list):
        for item in value:
            inspect_selection(item)
    elif isinstance(value,dict):
        if PRIVATE_SELECTION_FIELDS.intersection(value):
            raise ValueError('Private offer field in public selection export')
        for child in value.values():
            inspect_selection(child)

def check_site(site):
    if not (site/'index.html').is_file():
        raise ValueError('Missing website entry point')
    manifests = [p for p in (site/'data').glob('*/*.json') if p.name in ('index.json','manifest.json')]
    core = validate_pack(site/'data/research/manifest.json')
    if not core['summary']['numerical_forecasts']:
        raise ValueError('Empty board')
    allowed = {site/'data/status.json'}
    for p in manifests:
        m = validate_pack(p)
        allowed.add(p)
        for dataset in m['datasets']:
            for part in dataset['partitions']:
                partfile=p.parent/part['path']
                allowed.add(partfile)
                if dataset['id'] in ('frozen_selection_members','selection_grades','selection_coverage','selection_members'):
                    inspect_selection(json.loads(partfile.read_bytes()))
    paths = sorted(p for p in site.rglob('*') if p.is_file())
    for p in paths:
        inspect(p,True)
        if site/'data' in p.parents and p not in allowed:
            raise ValueError(f'Orphaned unreviewed data file: {p}')
    return {'files':len(paths),'packs':len(manifests),'board_revision':core['revision'],
            'sha256':site_sha(site)}


def site_sha(site):
    digest = hashlib.sha256()
    for p in sorted(site.rglob('*')):
        if p.is_file():
            digest.update(p.relative_to(site).as_posix().encode()+b'\0')
            digest.update(hashlib.sha256(p.read_bytes()).digest())
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site',type=Path,default=ROOT/'site')
    parser.add_argument('--tracked',action='store_true')
    a = parser.parse_args()
    if a.tracked:
        paths = subprocess.check_output(['git','-C',str(ROOT),'ls-files','-z']).split(b'\0')
        for name in paths:
            if name:
                path = ROOT/name.decode()
                inspect(path, False)
    print(json.dumps(check_site(a.site),indent=2))


if __name__ == '__main__':
    main()
