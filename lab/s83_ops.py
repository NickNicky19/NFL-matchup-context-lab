"""Validate the Section 83 scheduled receipt and both frozen single-fit gates offline."""

import argparse
import hashlib
import json
from datetime import datetime
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
from zoneinfo import ZoneInfo

from . import s81_fits


LAB = 'NickNicky19/NFL-matchup-context-lab'
WRITER = 47603286654
VERIFIER = 47603687796
ARTIFACT = f'verified-refresh-{WRITER}-audit-attempt-1'
SECTION82 = 'f13a15410d02c79e92b6bfeaa79930c61adcdc6b'
ROOT = Path(__file__).resolve().parents[1]
REQUIRED_STEPS = (
    'Refresh from the verified producer and preserve the first capture',
    'Inspect the retained producer board for exact PrizePicks source coverage',
    'Update official first-five, receiving maxima and period rankings',
    'Publish extended history comparisons and witnessed grade coverage',
    'Publish historical market terms, credited targets and playcalling comparisons',
    'Publish source-qualified market comparisons and prospective evidence',
    'Verify publication and persist only research outputs',
    'Publish the site-only branch and verify GitHub Pages',
)


def digest(body):
    return hashlib.sha256(body).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(path):
    return json.loads(path.read_bytes())


def write(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True, allow_nan=False) + '\n')


def clock(iso):
    dt = datetime.fromisoformat(iso.replace('Z', '+00:00'))
    require(dt.utcoffset() is not None, 'Missing UTC offset')
    return {'UTC': iso, 'America/Chicago': dt.astimezone(ZoneInfo('America/Chicago')).isoformat()}


def workflow(run):
    return {**{k: run[k] for k in ('id', 'path', 'event', 'head_sha', 'head_branch', 'html_url', 'conclusion', 'run_attempt')},
            'created': clock(run['created_at']), 'job_start': clock(run['job']['started_at']),
            'job_end': clock(run['job']['completed_at'])}


def artifact_body(archive, metadata):
    raw = archive.read_bytes()
    require(metadata['name'] == ARTIFACT and metadata['workflow_run']['id'] == VERIFIER,
            'Artifact identity or verifier mismatch')
    require(metadata['size_in_bytes'] == len(raw) and metadata['digest'] == 'sha256:' + digest(raw),
            'Artifact length or SHA-256 mismatch')
    with ZipFile(BytesIO(raw)) as source:
        require(source.namelist() == ['refresh-receipt.json'], 'Unexpected receipt archive contents')
        return source.read('refresh-receipt.json')


def verify_scheduled_binding(receipt, observation):
    writer = observation['writer']
    verifier = observation['verifier']
    require((writer['id'], writer['event'], writer['path'], writer['head_branch'], writer['conclusion'])
            == (WRITER, 'schedule', '.github/workflows/research.yml', 'main', 'success'),
            'Wrong scheduled writer, branch or event')
    require((verifier['id'], verifier['event'], verifier['path'], verifier['head_branch'], verifier['conclusion'])
            == (VERIFIER, 'workflow_run', '.github/workflows/verify-refresh.yml', 'main', 'success')
            and observation['verify_job_original_writer_id'] == WRITER,
            'Verifier did not bind the target writer')
    require(receipt['repository'] == LAB and receipt['schema'] == 'lab-run-attestation-v2' and
            (receipt['event'], receipt['run'], receipt['attempt']) ==
            ('schedule', writer['html_url'], writer['run_attempt']), 'Source receipt names a different run')
    require(receipt['trigger_commit'] == receipt['checkout_parent'] == writer['head_sha'] and
            writer['head_sha'] in observation['source_parents'], 'Checkout does not lead to persisted commit')
    require(receipt['persisted_commit'] == verifier['head_sha'] == observation['artifact']['workflow_run']['head_sha'],
            'Verifier revision does not identify the resulting main commit')
    require(receipt['started_at'] == writer['created_at'] and receipt['finished_at'] == writer['updated_at'] and
            datetime.fromisoformat(verifier['created_at']) >= datetime.fromisoformat(receipt['finished_at']),
            'Writer/verifier chronology mismatch')
    require(observation['section82_ancestry']['status'] == 'ahead' and
            observation['section82_ancestry']['behind_by'] == 0, 'Section 82 ancestry mismatch')
    steps = {s['name']: s['conclusion'] for s in writer['job']['steps']}
    require(all(steps.get(s) == 'success' for s in REQUIRED_STEPS), 'Required writer step did not pass')
    require(all(s['conclusion'] == 'success' for s in verifier['job']['steps']), 'Incomplete verifier job')
    require(observation['artifact_count'] == 1 and observation['artifact']['digest'] ==
            'sha256:' + observation['upload_step_sha256'], 'Upload log and Actions artifact disagree')


def verify_live(receipt, observation):
    publisher = receipt['pages_readback']
    require(receipt['pages_commit'] == observation['latest_build']['commit'] == publisher['latest_commit']
            and observation['stable_during_check'] and observation['latest_build']['status'] == 'built',
            'Published release changed during this readback')
    require(receipt['site_tree'] == observation['source_site_tree'] == observation['api_pages_tree'],
            'Source site and published tree mismatch')
    rows = observation['served']
    required = publisher['verified_live_paths']
    served = {r['path']: r for r in rows}
    require(len(rows) == len(served) and set(required).issubset(served), 'Incomplete or repeated hosted paths')
    for path, item in served.items():
        require(item['status'] == 200 and item['body_bytes'] > 0 and
                item['git_sha256'] == item['live_sha256'] == required.get(path, item['git_sha256']),
                'Hosted file mismatch for ' + path)
    for f in observation['frozen_commitments']:
        require(f['before_sha256'] == f['after_sha256'] and f['bytes'] > 0, 'Changed frozen commitment')
    status = observation['published_status']
    ledger = receipt['release_ledgers']
    require((status['lab_trigger'], status['lab_run_url'], status['source_revision'], status['outcome_checked_head'],
             status['selection_manifest_sha256'], status['lab_checkout_sha']) ==
            ('schedule', receipt['run'], receipt['producer_revision'], ledger['outcome_checked_head'],
             ledger['selection_manifest_sha256'], receipt['trigger_commit']), 'Published status and signed history disagree')
    points = {o['revision']: o['first_lab_persistence']['origin_sha256'] for o in ledger['origins']}
    require(status['point_origin_receipts'] == points and points[receipt['producer_revision']] ==
            receipt['origin_sha256'], 'Frozen point issues disagree')
    current = [r for r in ledger['origins'] if r['revision'] == receipt['producer_revision']]
    require(len(points) == len(ledger['origins']) and len(current) == 1
            and current[0]['point_count'] == receipt['original_points'], 'Original point count or identity mismatch')
    return {'checked_at': observation['checked_utc'], 'deployment': receipt['pages_commit'],
            'verified_receipt_paths': len(required), 'independent_HTTP_files': len(rows),
            'total_HTTP_bytes': sum(r['body_bytes'] for r in rows), 'source_and_pages_tree': receipt['site_tree'],
            'full_site_rehashed_at_this_step': False, 'files': rows}


def scheduled(archive, observation):
    raw = artifact_body(archive, observation['artifact'])
    require(digest(raw) == observation['verified_log_json_sha256'], 'Uploaded JSON differs from verifier stdout')
    receipt = json.loads(raw)
    verify_scheduled_binding(receipt, observation)
    live = verify_live(receipt, observation)
    previous = observation['previous_verifier']
    failed = [s for s in previous['job']['steps'] if s['conclusion'] == 'failure']
    require(previous['id'] == 47574884168 and previous['conclusion'] == 'failure'
            and observation['previous_writer']['id'] == 47574247662
            and observation['previous_writer']['conclusion'] == 'success'
            and observation['previous_verify_original_writer_bound'] and observation['previous_verifier_artifacts'] == 0
            and len(failed) == 1 and failed[0]['number'] == 3
            and 'HTTP Error 502' in observation['previous_failed_step_error'], 'Previous failure provenance changed')
    ledger = receipt['release_ledgers']
    return {'schema': 's83-canonical-schedule/1', 'status': 'PASS', 'section82_implementation': SECTION82,
            'writer': workflow(observation['writer']), 'verifier': workflow(observation['verifier']),
            'checked_at': observation['checked_utc'], 'source_checked_at': receipt['source_checked_at'],
            'registered_schedule': receipt['schedule'], 'hosted_verified_at': clock(receipt['verified_at']),
            'persisted_commit': receipt['persisted_commit'], 'pages_commit': receipt['pages_commit'],
            'source_site_tree': receipt['site_tree'], 'native_build_url': receipt['native_build_url'],
            'section82_ancestry': observation['section82_ancestry'],
            'artifact': dict(observation['artifact'], json_bytes=len(raw), json_sha256=digest(raw),
                             hashed_from_download=True, exact_verifier_stdout_match=True),
            'writer_steps': observation['writer']['job']['steps'], 'hosted_test_result': observation['writer_test_log_line'],
            'season': receipt['season'], 'week': receipt['week'], 'producer_revision': receipt['producer_revision'],
            'producer_run': receipt['producer_run'], 'independent_outcome_checked_revision': ledger['outcome_checked_head'],
            'outcome_receipts': ledger['outcome_receipts'], 'latest_original_points': receipt['original_points'],
            'latest_original_sha256': receipt['origin_sha256'],
            'point_origins': [{k: o[k] for k in ('revision','issued_at','forecast_cutoff','point_count','event_count',
                              'canonical_points_sha256','grading_points_sha256','first_lab_persistence')} for o in ledger['origins']],
            'statistical_threshold_origin': ledger['statistical_threshold_origin'],
            'selection_freezes': [{k: f[k] for k in ('season','week','first_git','freeze_sha256','masks_sha256',
                                                        'private_packet_sha256','ordered_lists')} for f in ledger['selection_freezes']],
            'selection_manifest_sha256': ledger['selection_manifest_sha256'],
            'immutable_release_files': ledger['immutable_release_files'],
            'immutable_release_manifest_sha256': ledger['immutable_release_manifest_sha256'],
            'original_study_commitments': observation['frozen_commitments'], 'release_readback': live,
            'previous_failed_verifier': {'writer': workflow(observation['previous_writer']), 'verifier': workflow(previous),
                'failed_step': failed[0], 'error': observation['previous_failed_step_error'],
                'artifact_count': observation['previous_verifier_artifacts'], 'stack': observation['previous_failure_stack']},
            'scope': 'The repaired single writer and its independent scheduled verifier passed on the named revision. Subsequent deployments have their own event. Weekly issue and witness steps 15 and 16 skipped. The receipt supplies operational evidence and preserves earlier study clocks.'}


def fit_check(observation):
    preflight_path = ROOT / 'reports/section81/fit-preflight.json'
    preflight = load(preflight_path)
    require(digest(preflight_path.read_bytes()) == observation['original_preflight_sha256']
            and preflight['input_sha256'] == observation['preflight_input_sha256'], 'Zero-fit replay differs')
    coverage = observation['private_source_coverage']
    files = coverage['C_private_files_opened']
    c_listing = [f for f in coverage['direct_folder_enumerations'] if f['holder'] == 'C owner-private evidence']
    require(len(c_listing) == 1 and c_listing[0]['pagination_complete']
            and c_listing[0]['direct_children'] == len(files) and files,
            'Incomplete C-folder inspection')
    require(not any(f['proposal_ids_present'] for f in files)
            and coverage['additional_exact_proposal_fulltext_matches'] == 0
            and coverage['targeted_exact_proposal_filename_matches'] == 0
            and observation['issue_comments'][-1]['body_sha256'] ==
            '33f58f612f190c65ea94487ba41c9fab3b6cd7a96909d62644eebf26559d1964',
            'Possible C correspondence needs proposal-specific inspection')
    output = []
    for proposal, sha, rows, spec in zip((s81_fits.RIDGE, s81_fits.CALIBRATION), s81_fits.PROPOSAL_SHA,
                                        ('joint_known','positive_use_decisive'), observation['checked_proposals'], strict=True):
        require(digest(proposal.read_bytes()) == sha == spec['pinned_protocol_sha256'], 'Pinned protocol differs')
        authority = spec['authority']
        require(authority['owner_authorized'] and authority['proposal_sha256'] == sha and authority['fit_budget'] == 1,
                'Owner authorization or budget mismatch')
        require(spec['id'] == load(proposal)['id'], 'Proposal and solver contract disagree')
        require(not spec['artifacts'] and not authority['charged_fits'] and
                authority['equivalent_saved_artifact'] is None and authority['c_clearance'] is None,
                'Possible new fit or clearance requires integration-writer review')
        ridge = proposal == s81_fits.RIDGE
        profile = preflight['ridge' if ridge else 'reception_calibration']
        counts = [profile[edition][rows] for edition in s81_fits.PERIODS]
        require(counts == ([413,168,544] if ridge else [708,271,823]), 'Original populations differ')
        controls = 'supported_controls' if ridge else 'matched_saved_controls'
        output.append({'proposal_id':spec['id'], 'proposal_revision':spec['revision'], 'sha256':sha,
            'owner_authorized_at':observation['owner_approved_at'], 'train_diagnostic_exposed_replication': counts,
            'original_comparator_readback': profile['historical_replication'][controls],
            'status':'BLOCKED', 'required_artifact':'C-owned private review and nonduplication receipt on this proposal hash, or an authenticated equivalent with permitted reuse, common mask, target, action rule and horizon.',
            'new_solver_calls':0, 'prior_charged_calls':0, 'authorized_calls':1, 'reused_model':None,
            'new_fit_CPU_seconds':0, 'new_fit_outputs_bytes':0, 'original_resource_limits':authority['resources'],
            'evaluation':'Pending the C receipt. Compared saved controls and verified source identities without entering either solver.'})
    return {'schema':'s83-independent-fit-gates/1', 'checked_at':observation['checked_utc'], 'fits': output,
            'source_readiness':{'data_hashes':preflight['input_sha256'],'preflight_output_sha256':observation['original_preflight_sha256'],
                               'readback':observation['method']},
            'coordination':{'prior_request':observation['issue_comments'][-1],
                            'total_comments':len(observation['issue_comments']), 'C_public_refs':observation['auxiliary_public_refs'],
                            'private_folder_scope':observation['private_source_coverage']['direct_folder_enumerations'],
                            'actual_C_bodies_opened':len(observation['private_source_coverage']['C_private_files_opened']),
                            'C_bodies_scope':observation['private_source_coverage']['C_actual_document_scope'],
                            'attestation_received':False},
            'owner_relay':'Please ask C through the existing private exchange to reply separately for each named, hash-bound proposal. For a compatible artifact, identify its immutable revision, permission, feature and output law, participation contract, decision horizon and matched case mask. Otherwise supply a C-authored clearance after reviewing its private inventory, or state the specific inventory it could not inspect. The existing owner authorization applies.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence', type=Path)
    parser.add_argument('operations', type=Path)
    parser.add_argument('fits', type=Path)
    args = parser.parse_args()
    data = load(args.evidence / 'safe-observations.json')
    ops = scheduled(args.evidence / (ARTIFACT + '.zip'), data['scheduled'])
    fits = fit_check(data['fits'])
    write(args.operations, {'schema':'section83-operations/1','scheduled':ops,'fits':fits})
    write(args.fits, fits)


if __name__ == '__main__':
    main()
