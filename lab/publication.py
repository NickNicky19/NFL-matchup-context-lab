"""Verify source-free deployment contents and every partition's digest before Pages publication."""
import argparse
import hashlib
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


def inspect(path, public_site):
    if path.is_symlink() or path.suffix.lower() in PRIVATE_FILE or path.name.startswith('.env'):
        raise ValueError(f'Nonpublishable file type: {path}')
    if public_site and path.name != '.nojekyll' and path.suffix not in SITE_TYPES:
        raise ValueError(f'Unregistered Pages asset type: {path}')
    data = path.read_bytes()
    if any(p.search(data) for p in PRIVATE_TEXT) or data.startswith((b'SQLite format 3',b'PK\x03\x04')):
        raise ValueError(f'Restricted source payload in {path}')
    return data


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
                allowed.add(p.parent/part['path'])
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
