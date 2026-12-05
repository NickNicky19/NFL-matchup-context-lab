"""Verify the recipient's immutable Section 80 replay against the producer's output ledger."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

RECEIPT = 'NFL_LAB_SECTION80_RECIPIENT_REPLAY.json'
ARCHIVE = 'NFL_LAB_SECTION80_RECIPIENT_REPLAY_EVIDENCE.zip'
LOCKS = {RECEIPT:'31b7946cbd0638f657b6bbe02a1bb39327cce68803d5b0eb433b7e100585203e',
         ARCHIVE:'492592e27a7bdd8100b115c9ac7d1efd4a9168ce1434ea6efc69f6d4c8df0977'}
PRODUCER = '601b177212245421edcc8e3228fbe3d053e3d4738b0a5914df1ddde807756e12'


def checked(data, expected):
    if sha256(data).hexdigest() != expected:
        raise ValueError('source digest mismatch')
    return data


def reconcile(folder, physical):
    receipt = checked((folder/RECEIPT).read_bytes(), LOCKS[RECEIPT])
    checked((folder/ARCHIVE).read_bytes(), LOCKS[ARCHIVE])
    recipient = json.loads(receipt)
    producer = json.loads(checked(physical.read_bytes(), PRODUCER))
    with ZipFile(folder/ARCHIVE) as archive:
        names = archive.namelist()
        if len(set(names)) != len(names) or archive.read(RECEIPT) != receipt:
            raise ValueError('duplicate or unbound evidence member')
        ledger = {}
        for line in archive.read('SHA256SUMS.txt').decode().splitlines():
            h, name = line.split('  ', 1)
            if name in ledger:
                raise ValueError('duplicate evidence ledger member')
            ledger[name] = h
            checked(archive.read(name),h)
        if set(ledger) != set(names)-{'SHA256SUMS.txt'}:
            raise ValueError('incomplete recipient evidence manifest')
        for name, h in recipient['evidence_sha256'].items():
            checked(archive.read(name),h)
        verification = json.loads(archive.read('verified.json'))
        independent = json.loads(archive.read('recipient-independent-checks.json'))
        for name, h in verification['logs'].items():
            checked(archive.read('logs/'+name),h)
        ours = producer['verification']
        for key in ('pages','source','verification_commit','members','science','git_files','tests','full_publication'):
            if ours[key] != verification[key]:
                raise ValueError('independent output disagreement '+key)
        if producer['archive_sha256'] != recipient['archive']['sha256']:
            raise ValueError('different owner archive')
    return dict(schema='section81-prior-recipient-replay/1',source=verification['source'],
        pages=verification['pages'],release_receipt=verification['verification_commit'],
        earlier_intake='27b799687938560173c8af6a37e193f162c6c9b1',files_sha256=LOCKS,
        evidence_manifest_members=len(ledger),rerun_logs_verified=len(verification['logs']),
        original_archive_sha256=producer['archive_sha256'],original_payloads=verification['members'],
        matching_scientific_site_outputs=len(verification['science']['reproduced_outputs']),
        tests=verification['tests'],git_files=verification['git_files'],
        separate_recipient_checks={k:independent[k] for k in ('statistical_classifications_checked',
            'primary_comparisons_checked','ranking_only_comparisons_checked','grade_classes','status')},
        qualification='The recipient executed the supplied offline code and wrote separate classification and capacity checks. Original upstream data and clocks, a comprehensive adversarial review and prospective validation remain outside that scope.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('folder','physical','output'):
        parser.add_argument(arg,type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(reconcile(args.folder,args.physical), indent=2)+'\n')
