"""Replay the hash-pinned context study privately from a read-only Website object store."""
from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from zipfile import ZipFile

from .audit_archives import inspect_file
from .reviewed import BOARD, SUCCESSOR, checked_repo_file, digest, encode

EVIDENCE = 'reports/context-opportunity-shadow-v1/evidence/'
PACKAGE = '2420941d16284c0879674a739d71fc98308de86468e9ca454cc6f1ba4a8ecf74'
PROBE = '4b833d1d70d6f6866df3a0952a4ca4478a9a92e06f6218190b76e8894ae16b8c'
V2_AUDIT = '4f55834c4be393ec723b7abaa1a2368d11b6b08b8945922118093fdc78a1e4d9'


def run_python(cwd, *args):
    proc = subprocess.run([sys.executable, '-B', *map(str,args)], cwd=cwd,
                          check=True, capture_output=True, timeout=240)
    return proc.stdout, proc.stderr


def stable_summary(summary):
    return {k: v for k,v in summary.items() if k not in ('cost', 'audited_at_utc')}


def replay(repo):
    """Only the named public scripts at the supplied SHA-256 digests are executed."""
    repo = repo.resolve()
    raw = checked_repo_file(repo, SUCCESSOR, EVIDENCE+'nfl_matchup_context_package_20261202.zip', PACKAGE)
    role, summary = inspect_file(raw)
    if role != 'context_package':
        raise ValueError('Unexpected original package')
    result = dict(schema_version=1, board_commit=BOARD, successor_commit=SUCCESSOR,
                  context_package_sha256=PACKAGE, workbook_sha256=summary['nested_workbook_sha256'])
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp)
        with ZipFile(io.BytesIO(raw)) as archive:
            archive.extractall(base)
        package = base/'nfl_matchup_context_20261202'
        _, stderr = run_python(package, '-m', 'unittest','test_context_evidence','test_context_adversarial')
        result['original_software_tests'] = int(re.search(rb'Ran (\d+) tests',stderr).group(1))
        objects = {}
        for name in ('metlife_context','dart_appearance'):
            stdout, _ = run_python(package,'context_evidence.py',f'samples/{name}_request.json','--root','.')
            if stdout != (package/f'samples/{name}_output.json').read_bytes():
                raise ValueError('Sample replay mismatch')
            objects[name] = digest(stdout)
        result['sample_output_sha256'] = objects
        script = base/'probe.py'
        script.write_bytes(checked_repo_file(repo, SUCCESSOR, EVIDENCE+'probe_context_admission.py', PROBE))
        stdout, _ = run_python(base, script, '--package', package)
        expected = checked_repo_file(repo, SUCCESSOR, EVIDENCE+'probe_context_admission_results.json',
                                     'd9f1048ab7cb3116486562b3dcf58325c2b6e96c073a2cad9d41aba7b85a2233')
        if stdout != expected:
            raise ValueError('Original admission probes diverged')
        result['original_probes'] = [dict(case=r['case'], reproduced=r['admission_gap_reproduced'])
                                     for r in json.loads(stdout)['observations']]
        v2 = base/'factor_audit_v2.py'
        v2.write_bytes(checked_repo_file(repo, SUCCESSOR, 'tools/context_shadow/factor_audit_v2.py', V2_AUDIT))
        original = package/'raw_results'
        expected_summary = stable_summary(json.loads((original/'factor_audit_summary.json').read_bytes()))
        results = {}
        for version, audit in (('original', package/'factor_audit.py'),('linked',v2)):
            output = base/version
            run_python(base,audit,'--repo',repo,'--ref',BOARD,'--out',output)
            stable = {}
            for target in sorted(output.iterdir()):
                if target.name == 'factor_audit_summary.json':
                    continue
                if target.read_bytes() != (original/target.name).read_bytes():
                    raise ValueError('Reconstructed table mismatch: '+target.name)
                stable[target.name] = digest(target.read_bytes())
            report = stable_summary(json.loads((output/'factor_audit_summary.json').read_bytes()))
            if version == 'original' and report != expected_summary:
                raise ValueError('Original factor audit summary diverged')
            if report['mismatches'] or report['status'] != 'PASS_WITH_SCOPE_LIMITATIONS':
                raise ValueError('Factor reconstruction mismatch')
            results[version] = {k:report[k] for k in ('current_numeric_targets','unique_factor_traces',
                                  'input_graph_files_hash_checked','forecast_base_sources','mismatches',
                                  'membership_exclusions','forecast_cutoff_utc','board_generated_at')}
            results[version]['stable_summary_sha256'] = digest(encode(report))
            results[version]['stable_table_sha256'] = stable
            if version == 'linked':
                for k in ('target_trace_identities_checked','distinct_peer_observations_missing_event_id'):
                    results[version][k] = report[k]
        result['factor_audits'] = results
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, required=True, help='Read-only Git source with both pinned commits')
    print(json.dumps(replay(parser.parse_args().repo), sort_keys=True, indent=2))
