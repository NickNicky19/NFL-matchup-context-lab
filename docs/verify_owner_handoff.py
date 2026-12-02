"""Verify an owner handoff in private temporary storage using the bundled, pinned research code."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def extract(archive, destination):
    with ZipFile(archive) as package:
        seen = set()
        for member in package.infolist():
            path = PurePosixPath(member.filename)
            if path.is_absolute() or '..' in path.parts or member.filename in seen:
                raise ValueError('Unexpected or duplicate archive member')
            seen.add(member.filename)
        package.extractall(destination)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def json_equal(result, expected):
    actual = json.loads(result)
    if actual != json.loads(expected.read_bytes()):
        raise ValueError(f'Reproduced contents differ from {expected.name}')


def compare_tree(actual, original):
    def files(directory):
        return {p.relative_to(directory): digest(p) for p in directory.rglob('*') if p.is_file()}
    if files(actual) != files(original):
        raise ValueError(f'Reproduced files differ from {original.name}')


def verify(archive, scratch, full):
    root = Path(scratch)
    extract(archive, root)
    inventory = json.loads((root/'CHECKSUMS.json').read_bytes())
    for name, expected in inventory.items():
        item = root/name
        if item.stat().st_size != expected['bytes'] or digest(item) != expected['sha256']:
            raise ValueError(f'Checksum or size mismatch in {name}')
    print(f'{len(inventory)} owner package entries verified', flush=True)
    source_zip, = root.glob('nfl-lab-research-*.zip')
    extract(source_zip, root)
    source = root/'research-lab'
    reports = source/'reports'
    website = root/'website-cache'
    board, = (p for p in website.iterdir() if p.is_dir())
    modules = sys.executable, '-B', '-m'

    def run(*args, cwd=source):
        return subprocess.check_output([*map(str, args)], cwd=cwd)
    run(*modules, 'unittest', 'discover', '-s', 'tests', '-q')
    run(*modules, 'lab.publication')
    for module, arguments, report in [
        ('lab.audit_archives', [root/'original-intake'], 'handoff-integrity.json'),
        ('lab.handoff_replay', ['--repo', root/'website-objects.git'], 'handoff-replay.json'),
        ('lab.peer_identity', ['--repo', root/'website-objects.git', '--cache', root/'peer-cache'], 'peer-event-crosswalk.json'),
    ]:
        json_equal(run(*modules, module, *arguments), reports/report)
    run(*modules, 'lab.law_evidence', '--cache', root/'law-cache', '--board-cache', website, '--out', root/'laws')
    compare_tree(root/'laws', source/'site/data/laws')
    stability = root/'stability-replay'
    result = run(sys.executable, '-B', stability/'lab/stability.py', stability/'native_diagnostic_cases.csv',
                 '--site', root/'weekly-stability')
    json_equal(result, stability/'reports/weekly-stability.json')
    compare_tree(root/'weekly-stability', stability/'site/data/stability')
    print('Source replays, original defect probes, player identity, laws and weekly stability matched', flush=True)
    if not full:
        return

    extract(root/'workbooks.zip', root/'migration')
    extract(root/'opportunity-and-strength.zip', root/'strength')
    extract(root/'environment.zip', root/'environment')
    workbook = root/'migration/private/workbooks.sqlite3'
    expected_db = json.loads((reports/'migration-receipt.json').read_bytes())['migration_database_sha256']
    supplied = {digest(p): p for p in (root/'original-intake').glob('*.xlsx')}
    parameters = []
    for book in json.loads((reports/'migration.json').read_bytes())['workbooks']:
        parameters.extend(('--'+book['role'], supplied[book['sha256']]))
    rebuilt = root/'rebuilt-workbooks.sqlite3'
    run(*modules, 'lab.migrate', *parameters, '--database', rebuilt, '--report', root/'inventory.json')
    if digest(workbook) != expected_db or digest(rebuilt) != expected_db:
        raise ValueError('Workbook database failed deterministic rebuild')
    json_equal((root/'inventory.json').read_bytes(), reports/'migration.json')
    run(*modules, 'lab.migrate_audit', '--database', rebuilt, '--report', root/'cells.json')
    json_equal((root/'cells.json').read_bytes(), reports/'migration-cell-audit.json')
    tree, = board.glob('tree-*.json')
    run(*modules, 'lab.migrate_verify', '--database', rebuilt, '--source-dir', board, '--tree', tree,
        '--report', root/'parity.json')
    json_equal((root/'parity.json').read_bytes(), reports/'migration-verification.json')
    print('Rebuilt workbook bytes, independent cell reader and pinned source comparisons matched', flush=True)

    strength = root/'strength'
    run(*modules, 'lab.reproduce', '--cache', strength/'inputs', '--artifact', strength/'original-strength-run.zip',
        '--handoff-script', strength/'reference/rate_candidate_v0.py', '--workbook-db', rebuilt,
        '--private-out', root/'study-evidence', '--site', root/'studies')
    compare_tree(root/'studies', source/'site/data/studies')
    print('Both opportunity methods and all strength and Top Picks partitions matched', flush=True)
    env = root/'environment'
    previous, = (env/'cache').glob('context-history-*.sqlite')
    retained = root/'original-environment.sqlite'
    previous.rename(retained)
    run(*modules, 'lab.environment', '--cache', env/'cache', '--website-cache', env/'website',
        '--receipt', root/'environment-result.json', '--out', root/'environment-site')
    if digest(previous) != digest(retained):
        raise ValueError('Cold environmental database generation differs')
    json_equal((root/'environment-result.json').read_bytes(), reports/'environment-results.json')
    compare_tree(root/'environment-site', source/'site/data/environment')
    warehouse = root/'private-store/website.sqlite3'
    for db_path in (warehouse, rebuilt, previous):
        with sqlite3.connect(db_path.as_uri()+'?mode=ro', uri=True) as conn:
            if conn.execute('PRAGMA integrity_check').fetchone() != ('ok',) or conn.execute('PRAGMA foreign_key_check').fetchone():
                raise ValueError('Private database integrity check failed')
    json_equal(run(*modules, 'lab.catalog', '--website', warehouse, '--workbooks', rebuilt,
                   '--nflverse', previous), reports/'catalog.json')
    print('Cold multiseason database, environment study, three database integrity checks and joined catalog matched', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('owner_zip', type=Path)
    parser.add_argument('--quick', action='store_true', help='Skip the cold rebuild of private databases and study partitions')
    args = parser.parse_args()
    with TemporaryDirectory(prefix='nfl-lab-owner-replay-') as temp:
        verify(args.owner_zip.resolve(), temp, not args.quick)
