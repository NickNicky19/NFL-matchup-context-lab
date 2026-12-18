"""One supplemental commitment per eligible owner-local S78 origin."""
from .s90 import base, check, digest, encoded, immutable_write, build, summarize, instant, REG, ROOT
from .sources import git_blob
from . import s77_owner_refresh as intake
from hashlib import sha256
from email.utils import parsedate_to_datetime
from pathlib import Path
import gzip
import json

ISSUE='s90-issue.json'
PROOF='s90-witness.json'
SCHEMA='s90-category-orders/1'


def eligible(packet):
    return packet['season']==2026 and 16<=packet['week']<=18


def make(packet,parent,plan,at):
    check(eligible(packet) and base.public_issue(packet)==parent and
          instant(packet['issued_at'])<=instant(at)<instant(parent['cohort_first_kickoff']),'Invalid origin')
    return dict(schema=SCHEMA,protocol=REG,season=packet['season'],week=packet['week'],issued_at=at,
                parent=digest(parent),cohort_first_kickoff=parent['cohort_first_kickoff'],
                case_identity_sha256=parent['case_identity_sha256'],case_count=parent['case_count'],
                ordered_membership_sha256=digest(plan['order']),private_packet_sha256=digest(plan),
                common=sum(len(r['common']) for r in plan['order'].values()),
                sizes={cat:{key:min(6,len(ls)) for key,ls in r['lists'].items()}for cat,r in plan['order'].items()})


def attach(target,packet,parent,path,clock=base.now):
    if not eligible(packet):return
    folder=base.private(target)
    check(path.name=='issue.json' and path.read_bytes()==encoded(parent),'Different parent document')
    public=path.with_name(ISSUE)
    private=folder/'s90-orders.json.gz'
    plan=build(packet)
    if public.exists():
        original=json.loads(public.read_bytes())
        check(public.read_bytes()==encoded(make(packet,parent,plan,original['issued_at']))
              and gzip.decompress(private.read_bytes())==encoded(plan),'Changed supplement')
        return
    if path.with_name('witness.json').exists() or instant(clock())>=instant(parent['cohort_first_kickoff']):
        return
    immutable_write(private,gzip.compress(encoded(plan),mtime=0))
    at=clock()
    if instant(at)>=instant(parent['cohort_first_kickoff']):return
    immutable_write(public,encoded(make(packet,parent,plan,at)))


def verify(doc,proof,path,parent_witness):
    data=encoded(doc)
    check(doc['schema']==SCHEMA and proof['path']==path and proof['commit']==parent_witness['commit']
          and proof['blob']==git_blob(data) and proof['public_sha256']==sha256(data).hexdigest()
          and proof['first_kickoff']==doc['cohort_first_kickoff']
          and all(proof[k]==doc[k]for k in ('issued_at','case_count','private_packet_sha256',
                                            'case_identity_sha256','ordered_membership_sha256')),
          'Incorrect issue readback')
    for t in [instant(proof['observed_at'])]+[parsedate_to_datetime(proof[k]) for k in ('github_raw_date','github_contents_date')]:
        check(instant(doc['issued_at'])<=t<instant(doc['cohort_first_kickoff']),'Late service confirmation')


def grade(private_path,public_path,packet,parent,witness,ledger,labels,receipt):
    if not eligible(packet):return
    path=public_path.with_name(ISSUE)
    proof_path=public_path.with_name(PROOF)
    if not path.is_file() or not proof_path.is_file():return
    plan=build(packet)
    check(gzip.decompress(base.private(private_path).with_name('s90-orders.json.gz').read_bytes())==encoded(plan),
          'Different private packet')
    doc=json.loads(path.read_bytes())
    proof=json.loads(proof_path.read_bytes())
    rel=path.resolve().relative_to(ROOT).as_posix()
    verify(doc,proof,rel,witness)
    check(doc==make(packet,parent,plan,doc['issued_at']) and path.read_bytes()==encoded(doc),'Different public packet')
    for p,rev in ((path,witness['commit']),(proof_path,receipt['checked_main'])):
        content,_=intake.get_file(p.resolve().relative_to(ROOT).as_posix(),rev,intake.fetch)
        check(p.read_bytes()==content,'Unconfirmed archived receipt')
    values={i['offer_id']:(i['state'],i['actual']) for i in labels}
    check(len(values)==len(labels) and instant(receipt['observed_at'])>=instant(proof['observed_at']),'Bad credits')
    record=dict(protocol=REG,issue=digest(doc),witness=digest(proof),parent_grade=receipt['grade_sha256'],
                source=receipt['source_revision'],label_hash=digest(labels),result=summarize(packet,plan,values))
    dest=base.private(ledger)/'s90'/f"{receipt['grade_sha256']}.json"
    immutable_write(dest,encoded(record))
