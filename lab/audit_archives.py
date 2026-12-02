"""Verify the December 2026 intake without distributing or executing its contents."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
from stat import S_ISLNK
import xml.etree.ElementTree as ET
from zipfile import ZipFile

CONTEXT_MANIFEST = "nfl_matchup_context_20261202/DELIVERY_MANIFEST.json"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verified_members(archive: ZipFile):
    """Reject ambiguous paths, links and unsafe expansion before reading members."""
    names = set()
    infos = archive.infolist()
    require(len(infos) <= 1000, "Unexpected number of archive members")
    require(sum(i.file_size for i in infos) <= 150_000_000, "Archive exceeds intake size limit")
    for info in infos:
        name = info.filename
        path = PurePosixPath(name)
        require(name not in names, "Duplicate member")
        require(not path.is_absolute() and '..' not in path.parts and
                '\\' not in name and path.as_posix() == name.rstrip('/'), "Invalid member path")
        require(not S_ISLNK(info.external_attr >> 16) and not info.flag_bits & 1, "Unsupported member type")
        names.add(name)
    require(archive.testzip() is None, "Invalid archive CRC")
    return {i.filename for i in infos if not i.is_dir()}


def verify_manifest(archive, manifest_name, members):
    prefix = manifest_name.rpartition('/')[0]
    prefix = prefix + '/' if prefix else ''
    manifest = json.loads(archive.read(manifest_name))
    seen = {manifest_name}
    for row in manifest['files']:
        name = prefix + row['path']
        require(name not in seen and name in members, "Manifest membership mismatch")
        body = archive.read(name)
        require(len(body) == row['bytes'] and sha256(body) == row['sha256'], "Manifest content mismatch")
        seen.add(name)
    require(seen == members, "Manifest does not cover all members")
    return manifest


def source_receipts(archive, root, excluded):
    counts = dict(receipts=0, included_bodies=0, excluded_bodies=0)
    listed_exclusions = {d['path']: d for d in excluded}
    missing = set()
    for kind in ('injury', 'weather'):
        manifest = json.loads(archive.read(root + f'evidence/{kind}/source_manifest.json'))
        for row in manifest['artifacts']:
            receipt = archive.read(root + row['receipt_path'])
            require(sha256(receipt) == row['receipt_sha256'], "Receipt hash mismatch")
            facts = json.loads(receipt)
            require(all(facts[k] == row[k] for k in
                        ('bytes', 'sha256', 'path', 'captured_at', 'status', 'url')), "Receipt field mismatch")
            counts['receipts'] += 1
            name = row['path']
            if name in listed_exclusions:
                require(root + name not in archive.namelist(), "Excluded body distributed")
                require(all(row[k] == listed_exclusions[name][k] for k in ('sha256', 'bytes')), "Exclusion mismatch")
                counts['excluded_bodies'] += 1
                missing.add(name)
            else:
                body = archive.read(root + name)
                require(len(body) == row['bytes'] and sha256(body) == row['sha256'], "Retained body mismatch")
                counts['included_bodies'] += 1
    require(missing == set(listed_exclusions), "Unexplained exclusion")
    return counts


def inspect_file(body):
    with ZipFile(io.BytesIO(body)) as archive:
        members = verified_members(archive)
        identity = dict(bytes=len(body), sha256=sha256(body), zip_members=len(members))
        if 'xl/workbook.xml' in members:
            xml = ET.fromstring(archive.read('xl/workbook.xml'))
            tabs = [s.attrib['name'] for s in xml.findall('.//{*}sheet')]
            if 'Player factors' in tabs:
                role = 'audit_workbook'
            elif 'Project context' in tabs:
                role = 'operational_workbook'
            elif 'Project Charter' in tabs:
                role = 'historical_workbook'
            else:
                raise ValueError('Unrecognized workbook')
            return role, dict(identity, tab_count=len(tabs))
        if 'HANDOFF_MANIFEST.json' in members:
            verify_manifest(archive, 'HANDOFF_MANIFEST.json', members)
            name, = [p for p in members if p.endswith('.zip')]
            role, result = inspect_file(archive.read(name))
            require(role == 'context_package', 'Unexpected nested archive')
            return 'reviewed_handoff', dict(identity, manifest_entries=len(members)-1,
                                            nested_context_sha256=result['sha256'])
        if CONTEXT_MANIFEST in members:
            manifest = verify_manifest(archive, CONTEXT_MANIFEST, members)
            root = CONTEXT_MANIFEST.rpartition('/')[0] + '/'
            audit, = [p for p in members if p.endswith('.xlsx')]
            role, workbook = inspect_file(archive.read(audit))
            require(role == 'audit_workbook', 'Unexpected nested workbook')
            receipt = json.loads(archive.read(root + 'workbook/FINAL_WORKBOOK_VALIDATION.json'))
            require(all(receipt[k] == workbook[k] for k in ('bytes','sha256')), 'Workbook receipt mismatch')
            tables = {}
            for name in sorted(members):
                if name.endswith('.csv') and '/raw_results/' in name:
                    reader = csv.DictReader(io.StringIO(archive.read(name).decode('utf-8')))
                    tables[PurePosixPath(name).stem] = sum(1 for _ in reader)
            return 'context_package', dict(identity, manifest_entries=len(manifest['files']),
                nested_workbook_sha256=workbook['sha256'], audit_table_counts=tables,
                source_receipts=source_receipts(archive, root, manifest['original_source_bodies_excluded']))
        if {'PROJECT_CONTEXT.md','DASHBOARD_RECEIPT.json','rate_candidate_v0.py'} <= members:
            rows = [{'name': n, 'sha256': sha256(archive.read(n)), 'bytes': archive.getinfo(n).file_size}
                    for n in sorted(members)]
            return 'lab_handoff', dict(identity, independent_manifest=False, files=rows)
        raise ValueError("Unrecognized handoff")


def audit(directory: Path):
    artifacts = {}
    for path in sorted(directory.iterdir()):
        if path.suffix.lower() not in ('.zip', '.xlsx'):
            continue
        role, row = inspect_file(path.read_bytes())
        require(role not in artifacts, "Multiple attachments in the same role")
        artifacts[role] = row
    expected = {'audit_workbook', 'operational_workbook', 'historical_workbook',
                'context_package', 'reviewed_handoff', 'lab_handoff'}
    require(set(artifacts) == expected, "Incomplete intake")
    require(artifacts['context_package']['sha256'] == artifacts['reviewed_handoff']['nested_context_sha256'],
            'Nested context package differs from standalone')
    require(artifacts['audit_workbook']['sha256'] == artifacts['context_package']['nested_workbook_sha256'],
            'Nested workbook differs from standalone')
    return dict(schema_version=1, checkpoint='2026-12-02', artifacts=artifacts)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, help='Private directory containing the six original inputs')
    print(json.dumps(audit(parser.parse_args().directory), indent=2, sort_keys=True))
