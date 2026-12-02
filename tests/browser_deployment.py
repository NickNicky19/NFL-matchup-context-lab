"""Read every hosted Pages asset over verified HTTPS and compare its bytes to a Git tree."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
PAGES = 'https://nicknicky19.github.io/NFL-matchup-context-lab/'


def git(*args):
    return subprocess.check_output(['git', '-C', str(ROOT), *args])


def expected_tree(revision):
    result = {}
    for entry in git('ls-tree', '-rz', revision + ':site').split(b'\0'):
        if not entry:
            continue
        metadata, path = entry.split(b'\t', 1)
        mode, kind, oid = metadata.decode().split()
        if kind != 'blob' or mode not in ('100644', '100755'):
            raise ValueError(f'Unexpected deployment object: {path!r}')
        result[path.decode()] = oid
    if not {'index.html', 'data/research/manifest.json', 'data/status.json'} <= result.keys():
        raise ValueError('Selected revision has no complete Pages release')
    return result


def verify(url, revision):
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError('Specify the public HTTPS project URL')
    url = url.rstrip('/') + '/'
    wanted = expected_tree(revision)

    def fetch(path):
        uri = url + quote(path) + '?release=' + revision
        req = Request(uri, headers={'User-Agent': 'NFL Matchup Context Lab independent deployment audit',
                                    'Cache-Control': 'no-cache'})
        try:
            with urlopen(req, timeout=35) as response:
                if response.url != uri or response.status != 200:
                    raise RuntimeError(f'Unexpected response or redirect for {path}')
                body = response.read()
        except HTTPError as err:
            retry = err.headers.get('Retry-After')
            reason = f' · Retry-After {retry}' if retry else ''
            raise RuntimeError(f'{path} returned HTTP {err.code}{reason}') from err
        git_id = hashlib.sha1(b'blob ' + str(len(body)).encode() + b'\0' + body).hexdigest()
        if git_id != wanted[path]:
            raise ValueError(f'Deployed {path} differs: expected Git blob {wanted[path]}, received {git_id}')
        return path, len(body), hashlib.sha256(body).digest()

    digest = hashlib.sha256()
    total = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        for path, length, content_hash in pool.map(fetch, sorted(wanted)):
            total += length
            digest.update(path.encode() + b'\0' + content_hash)
    return {
        'observed_at': datetime.now(timezone.utc).isoformat(),
        'website': url,
        'source_commit': revision,
        'verified_files': len(wanted),
        'verified_bytes': total,
        'site_sha256': digest.hexdigest(),
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default=PAGES)
    parser.add_argument('--ref', default='HEAD', help='Git commit that produced the deployment')
    args = parser.parse_args()
    sha = git('rev-parse', '--verify', '--end-of-options', args.ref + '^{commit}').decode().strip()
    print(json.dumps(verify(args.url, sha), indent=2))
