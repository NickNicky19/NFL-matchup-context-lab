"""Verify the sealed scientific checkpoint and the later operational release with no network."""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from verify_audit1_owner import Replay, check, digest, json_same, members, tree_same


def verify(archive, quick, expected):
    outer = digest(archive)
    if expected:
        check(outer == expected, 'Delivery archive digest mismatch')
    with tempfile.TemporaryDirectory(prefix='nfl-lab-owner-review-') as temp:
        work = Path(temp)
        package = work / 'delivery'
        package.mkdir()
        manifest = members(archive, package)
        delivery = json.loads((package/'DELIVERY.json').read_bytes())
        receipt = json.loads((package/'https-readback.json').read_bytes())
        baseline = package / delivery['research_archive']
        check(digest(baseline) == delivery['research_sha256'], 'Base research archive differs')
        payload = work / 'research'
        payload.mkdir()
        members(baseline, payload)
        paths = work / 'replay'
        paths.mkdir()
        core = Replay(payload, paths)
        core.setup()
        core.quick()
        if not quick:
            core.full()
        # The main object store includes the private package's original public Git history.
        # A distinct checkout and receipt identify the subsequent operating release.
        core.call(['git', 'fetch', '-q', package/'operations.bundle', 'HEAD'])
        operational = work / 'operational'
        head = delivery['operational_commit']
        core.call(['git', 'worktree', 'add', '--detach', '-q', operational, head])
        check(core.call(['git','rev-parse','HEAD'],operational).decode().strip()==head,
              'Operational source checkout changed')
        for item in (package/'additional-source-evidence').rglob('*'):
            if item.is_file():
                target = payload/'website'/item.relative_to(package/'additional-source-evidence')
                if target.exists():
                    check(digest(target)==digest(item), 'Conflicting source evidence in the supplement')
                else:
                    target.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(item,target)
        def module(*args):
            return core.call([core.python,'-B','-m',*args],operational)
        observed = work/'operational-ledger.json'
        module('lab.verify_audit1','--root',operational,'--cache',payload/'website','--receipt',observed)
        json_same(observed, package/'operational-ledger.json')
        historical = work/'probability_audit'
        module('lab.probability_audit','--cache',payload/'probability','--out',historical)
        tree_same(historical,operational/'site/data/probability_audit')
        reconstructed = work/'ticket_sensitivity'
        module('lab.ticket_sensitivity','--cache',payload/'probability','--out',reconstructed)
        tree_same(reconstructed,operational/'site/data/ticket_sensitivity')
        reviewed = work/'review35'
        reviewed_receipt = work/'review35.json'
        module('lab.review35', '--cache', package/'review35', '--website', payload/'website',
               '--probability', payload/'probability', '--out', reviewed, '--receipt', reviewed_receipt)
        tree_same(reviewed, operational/'site/data/review35')
        json_same(reviewed_receipt, operational/'reports/reviewed-deliveries-35.json')
        freeze = operational/'releases/statistical-thresholds/2026/w13/freeze.json'
        study = json.loads(freeze.read_bytes())
        exact = package/'statistical-shadow/statistical-controls.json'
        check(digest(exact)==study['exact_private_case_sha256'], 'Private statistical forecast commitment differs')
        if not quick:
            database, = (payload/'environment').glob('context-history-*.sqlite')
            projected = work/'prospective-site'
            detailed = work/'prospective-case-replay'
            module('lab.statistical_shadow','--database',database,'--private',detailed,'--public',projected,'--replay',freeze)
            tree_same(projected,operational/'site/data/statistical_shadow')
            check(digest(detailed/'statistical-controls.json')==digest(exact), 'Original statistical cases do not reproduce')
        site = json.loads(module('lab.publication','--tracked'))
        check((site['sha256'],site['files'],head)==(receipt['site_sha256'],receipt['verified_files'],receipt['source_commit']),
              'Final public contents disagree with the witnessed HTTPS readback')
        tests = subprocess.run([str(core.python),'-B','-m','unittest','discover','-s','tests','-q'],
                               cwd=operational,env=core.env,capture_output=True)
        check(tests.returncode==0,tests.stderr.decode(errors='replace')[-4000:])
        count = next(s for s in tests.stderr.decode().splitlines() if s.startswith('Ran '))
        return dict(archive_sha256=outer,outer_payload_files=len(manifest),research_commit=core.meta['audited_release'],
                    operational_commit=head,site_sha256=site['sha256'],site_files=site['files'],
                    observed_http_at=receipt['observed_at'],test_result=count,
                    ledger_sha256=hashlib.sha256(observed.read_bytes()).hexdigest(),
                    historical_probability_manifest_sha256=digest(historical/'manifest.json'),
                    ticket_pack_sha256=digest(reconstructed/'index.json'),
                    reviewed_deliveries_sha256=digest(reviewed/'index.json'),
                    statistical_forecast_sha256=digest(exact),
                    reviewed_tables=json.loads(reviewed_receipt.read_bytes())['published_table_rows'],
                    full_research_rebuild=not quick,network_access='disabled during replay',passed=True)


if __name__=='__main__':
    executable = Path(sys.argv[0])
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path, nargs='?' if executable.suffix=='.zip' else None, default=executable)
    parser.add_argument('--sha256',help='Match the separately supplied archive digest before unpacking')
    parser.add_argument('--quick',action='store_true',help='Skip the scientific database rebuilds in the baseline package')
    parser.add_argument('--receipt',type=Path)
    args=parser.parse_args()
    result=verify(args.archive,args.quick,args.sha256)
    body=json.dumps(result,indent=2,sort_keys=True)+'\n'
    if args.receipt:
        with args.receipt.open('x') as output:
            output.write(body)
    print(body)
