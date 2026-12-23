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


# Only the exact, individually reviewed forecast projections and aggregate scoring tables.
# The two original offer cohorts and source law payloads are kept outside Git.
STATISTICAL_PROJECTIONS = {
    ROOT/'reports/section87/grades/grid-panels.ndjson.gz':
        '7cc3e0c2007cf4051d236d9956575d67759d4a78b0010c3d65fd5c241bcd1869',
    ROOT/'reports/section86/grid-panels.ndjson.gz':
        '76dad8cb9e9fc3617519c23b02edef6246de87ae866a95844cf79e00de5b3bd7',
    ROOT/'reports/ranking-supplement/extremes-w13-public.ndjson.gz':
        '0db4618c973f07cd9d43ba429e8068d8584087d85db40eacbe74567d19c47a27',
    ROOT/'reports/ranking-supplement/period-eval-w13-public.ndjson.gz':
        'ecf614f2a0a3a4523a85c818fede5426cd956768441f9646dbf023c26a4f158a',
    ROOT/'reports/section77/expanded-pairs.ndjson.gz':
        '7563bf5793fd920bd5a8914b07b54866968f9aeb6e7ef16c319f3cee22a5e185',
    ROOT/'reports/section77/expanded-scores.ndjson.gz':
        '339def49e51206ba2dc963db8bf5a667141659c376a366e799809baf4bcb02c5',
    ROOT/'reports/section77/portfolio-weekly.ndjson.gz':
        '43c0b1b9a72dcbf6ba345cfc20ff9aca4c7ec59fd6979849d4008d3316701bec',
    ROOT/'reports/section77/rank-weekly.ndjson.gz':
        '20bb242fd738dec4147cdc087c13a8c8937300b93208c52b74aade3967d3ee08',
    ROOT/'reports/section77/windows-matched.ndjson.gz':
        '1826ae490bb4698fd81fedc2fa27d47ab568379f31eb1c7e99c1679fd24a0117',
    ROOT/'reports/section77/windows-panels.ndjson.gz':
        'a9d38ee0e90ee4f07423daba067f686366ab34f3441524ade3e48177e20eb0c3',
    ROOT/'reports/section77/windows-reliability.ndjson.gz':
        '3baee2f98845db1171da03aaf336a67a88d42b2d66bab94f8fbe5fcbb21de0af',
    ROOT/'releases/section78/forward/2026/w16/grid-support.ndjson.gz':
        '1351f11c91273fc78ec98ad00dd0351337b12877b3f61c051ac3aa6f31bf1941',
    ROOT/'releases/section78/forward/2026/w15/grid-support.ndjson.gz':
        '9e4d69e90cd8b27747d147cae7a2eaf8472337e1345c49a24157d57b9cd34a40',
    ROOT/'releases/section78/forward/2026/w14/grid-support.ndjson.gz':
        '82e4cc626ffcfb424c8ebce88b6cac5840672a26a4772b56b0624726f55e097f',
    ROOT/'reports/section78/expanded-grid.ndjson.gz':
        '41c94fff9ddcffc4e9540b538d6ecd6fd265485222db8031313fb8e9156e08c7',
    ROOT/'reports/section78/forward-grid-support.ndjson.gz':
        'fecbf66b8822134ad120df59ad1a55e6614ce5be9e954101c26395d0986f2f41',
    ROOT/'reports/section78/grid-bands.ndjson.gz':
        'df220a8b0a8d2d642d91a83a68ae3f41a0abec9ea7daddd698ac2861cc695a31',
    ROOT/'reports/section78/grid-components.ndjson.gz':
        '59dc211f15af3aa105fb24cf17791cb00bf236582a1eb789978bb81b88b1b30c',
    ROOT/'reports/section78/grid-pairs.ndjson.gz':
        '4c0e720b6d318fb9567de7dee70e8a1b02720431c6f7b24fb4af1e82e4f7ea9c',
    ROOT/'reports/section78/grid-panels.ndjson.gz':
        '1385b4a6d401aeb180063136c90dc815b13f4dd1951cb318d9c037a26d37426a',
    ROOT/'reports/section78/grid-stability.ndjson.gz':
        'cdbe07b2daea15a91a8dcba6d186f34eefe6025c9ee3b9cf41e91dc791c86b10',
    ROOT/'reports/section78/grid-weekly.ndjson.gz':
        '385c22b0588831f53a0d9f4cfa3af128c170f2e8866ead21402af162415415f8',
    ROOT/'reports/section78/mixtures-panels.ndjson.gz':
        '2fc3bf34df0d8c9c5d46c51c47db58cde5974deaf5747bc4481af6ff64554ecc',
    ROOT/'reports/section78/mixtures-ranked.ndjson.gz':
        '7c0ad7665d3bb5dd525b5f457b371d2cd367162d36a7817dd4caa5dc09409f3a',
    ROOT/'reports/section80/history-matched.ndjson.gz':
        'd920c7dab3275a4ccf3f750a6cbb7f49c530b9a361ec5ef6ecf9a19d9306b8fd',
    ROOT/'reports/section80/history-panels.ndjson.gz':
        '47ecb8ee2a39e614bf4af229279fb66465356440c403aed5dcd8c5f73829186e',
    ROOT/'reports/section80/history-weekly.ndjson.gz':
        'e16ac4a9524d92aad67d83e9624e49f1656141ba610872cebcb1dd9d7417d282',
    ROOT/'reports/section80/policy-statistical/policy-weekly.csv.gz':
        '1a69693954f968caf95a1fcca323d8379904cda9c0cc09ba74da87b3c9e90127',
    ROOT/'reports/section80/policy-weekly.csv.gz':
        '089a2631af41a2a9dd5354d3622a92fa323f19ab03d1e091287306519c0248d4',
    ROOT/'reports/section79/selection-capacity.ndjson.gz':
        '25eed65264961110610f0f717c746113f9799a48a70db3a5fb144a7f631ccc90',
    ROOT/'reports/section78/mixtures-reliability.ndjson.gz':
        'e57b871c1e440bddd0249a338674db4ec7ed60ac7d4ee10ebf3732e7a13368cb',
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


def check_projection_index(names):
    """A developer checkout may include ignored local files absent from CI."""
    missing = {p.relative_to(ROOT).as_posix() for p in STATISTICAL_PROJECTIONS} - set(names)
    if missing:
        raise ValueError(f"Missing tracked research projection(s): {sorted(missing)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site',type=Path,default=ROOT/'site')
    parser.add_argument('--tracked',action='store_true')
    a = parser.parse_args()
    if a.tracked:
        paths = subprocess.check_output(['git','-C',str(ROOT),'ls-files','-z']).split(b'\0')
        check_projection_index(name.decode() for name in paths if name)
        for name in paths:
            if name:
                path = ROOT/name.decode()
                inspect(path, False)
    print(json.dumps(check_site(a.site),indent=2))


if __name__ == '__main__':
    main()
