"""Seal and independently reconstruct one registered pregame selection origin per slate."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from . import sources
from .evaluate import instant
from .selection_policy import POLICY, build_packet, digest, encoded

REGISTERED_COMMIT = '89f593087592f93b7d79c4a935042b68b5b71900'
REGISTERED_COMMIT_AT = '2026-12-03T00:03:17Z'
REG_PATH = 'reports/selections-registration-v1.json'
REG_SHA = '29f30d0911fcf70cc2ba56229da2c2795e412865d46819ccd01e75bec989e2fe'
LAB = 'https://github.com/NickNicky19/NFL-matchup-context-lab'


def utc():
    return datetime.now(timezone.utc).isoformat()


def load(path):
    return json.loads(path.read_bytes())


def registration(root):
    body = (root/REG_PATH).read_bytes()
    if hashlib.sha256(body).hexdigest()!=REG_SHA:
        raise ValueError('A changed selection registration requires a new version')
    return json.loads(body)


def board_bytes(cache_root, revision, expected_blob, expected_sha=None):
    sources.immutable_revision(revision)
    path=cache_root/revision/sources.BOARD_PATH
    data=path.read_bytes() if path.is_file() else sources.read_url(f'{sources.RAW_ROOT}/{revision}/{sources.BOARD_PATH}')
    if sources.git_blob(data)!=expected_blob or expected_sha and hashlib.sha256(data).hexdigest()!=expected_sha:
        raise ValueError('Selection board differs from its frozen Git object or digest')
    sources.immutable_write(path,data)
    return data


def identity(packet):
    return [{
        'policy':row['policy'],'arm':row['arm'],'selector':row['selector'],'side':row['side'],
        'capacity':row['capacity'],'eligible':row['eligible'],'abstentions':row['abstentions'],
        'selected':len(row['members']),
        'unfilled':max(0,row['capacity']-len(row['members'])) if row['capacity'] is not None else None,
        'ordered_membership_sha256':digest(row['members']),
    } for row in packet['lists']]


def store_private(private_root, raw, packet, seal):
    path=private_root/str(seal['season'])/f"w{seal['week']:02}"/seal['source_revision']
    sources.immutable_write(path/'board.json',raw)
    sources.immutable_write(path/'memberships.json',encoded(packet))
    sources.immutable_write(path/'freeze.json',encoded(seal))
    return path


def realize(root, cache_root, private_root, seal):
    """Public receipts can rehydrate entirely inside an ephemeral runner after kickoff."""
    if seal['state']!='FROZEN_PREGAME':
        return None
    if seal['registration_sha256']!=REG_SHA or instant(seal['persisted_at'])>=instant(seal['slate_deadline']):
        raise ValueError('Selection origin is outside its registered deadline')
    raw=board_bytes(cache_root,seal['source_revision'],seal['board_blob'],seal['board_sha256'])
    packet=build_packet(json.loads(raw),seal['source_revision'],registration(root))
    if digest(packet)!=seal['private_packet_sha256'] or identity(packet)!=seal['memberships']:
        raise ValueError('Private selection reconstruction conflicts with the pregame commitment')
    store_private(private_root,raw,packet,seal)
    return packet


def freeze(root, cache_root, private_root, origin, directory, *, clock=utc):
    """Existing seals take precedence on retries or producer revisions. The caller holds the release writer lock."""
    path=directory/'freeze.json'
    if path.is_file():
        seal=load(path)
        if (origin['season'],origin['week'])!=(seal['season'],seal['week']):
            raise ValueError('Selection seal resides under a different slate')
        return seal,realize(root,cache_root,private_root,seal)
    version=sources.immutable_revision(origin['revision'])
    raw=board_bytes(cache_root,version,origin['board_blob'])
    board=json.loads(raw)
    reg=registration(root)
    committed=load(cache_root/version/'commit.json')
    if committed['revision']!=version or (board['season'],board['week'],board['generated_at'])!=(origin['season'],origin['week'],origin['issued_at']):
        raise ValueError('Board identity or issue clock disagrees with immutable source')
    cutoff=board.get('history_admission',{}).get('forecast_cutoff_utc')
    create=clock()
    if not (instant(cutoff)<=instant(board['generated_at'])<=instant(committed['committed_at'])<=instant(origin['first_captured_at'])<=instant(create)):
        raise ValueError('Selection source availability clock conflict')
    if instant(create)<max(instant(reg['registered_at']),instant(REGISTERED_COMMIT_AT)):
        raise ValueError('Selection creation precedes public registration')
    deadline=min(instant(g['kickoff']) for g in board['games'])
    seal={'schema':'selection-origin-v1','registration':POLICY,'registration_commit':REGISTERED_COMMIT,
          'registration_sha256':REG_SHA,'registered_at':reg['registered_at'],'registration_committed_at':REGISTERED_COMMIT_AT,
          'origin':'LAB_OBSERVED_PRE_SLATE','season':board['season'],'week':board['week'],'model':board['execution_model']['model'],
          'source_revision':version,'source_url':origin['source_url'],'board_blob':origin['board_blob'],
          'board_sha256':hashlib.sha256(raw).hexdigest(),'source_cutoff':cutoff,'source_issued_at':board['generated_at'],
          'source_committed_at':committed['committed_at'],'first_lab_board_observation':origin['first_captured_at'],
          'created_at':create,'slate_deadline':deadline.isoformat(),'event_count':len(board['games'])}
    pre=all(g.get('state')=='pre' and not g.get('completed') for g in board['games'])
    if instant(create)>=deadline or not pre:
        seal.update(state='MISSED_SLATE_DEADLINE',memberships=[],persisted_at=clock(),
                    reason='Complete slate no longer available before first kickoff')
        sources.immutable_write(path,encoded(seal))
        return seal,None
    packet=build_packet(board,version,reg)
    cases=packet['cases']
    counts=Counter(c['book'] for c in cases if c['book'])
    seal.update(private_packet_sha256=digest(packet),memberships=identity(packet),state='FROZEN_PREGAME',
                source_prop_rows=sum(len(p['props']) for p in board['players']),exact_real_offers=sum(counts.values()),
                primary_real_offers=sum(c['primary'] for c in cases),missing_offer_rows=sum(c['book'] is None for c in cases),
                masks_sha256=digest([{'id':c['id'],'gates':c['top_gates'],'arms':c['arms']} for c in cases]))
    # Commit restricted source and exact membership bytes first. A public seal only refers to complete bytes.
    private=private_root/str(seal['season'])/f"w{seal['week']:02}"/version
    sources.immutable_write(private/'board.json',raw)
    sources.immutable_write(private/'memberships.json',encoded(packet))
    seal['persisted_at']=clock()
    if not instant(create)<=instant(seal['persisted_at'])<deadline:
        raise ValueError('Incomplete write before the registered slate deadline')
    sources.immutable_write(path,encoded(seal))
    sources.immutable_write(private/'freeze.json',encoded(seal))
    return seal,packet


def guarded_private(root,private_root):
    root,private_root=Path(root).resolve(),Path(private_root).resolve()
    if private_root.is_relative_to(root) or root.is_relative_to(private_root):
        raise ValueError('Supply a dedicated private evidence directory outside the public checkout')
    private_root.mkdir(parents=True,exist_ok=True,mode=0o700)
    return private_root
