"""Owner-only preflight and grading of unchanged fixed-fit issues, 2026 W15–18."""
import argparse
import json
from pathlib import Path
from . import s86_grades as prior, s86_shadow as fit
from .selection_policy import digest, encoded
from .sources import immutable_write
from .evaluate import instant


def reopen(owner, week):
    prior.require(week in range(15,19), 'Week outside 2026 continuation')
    def folder(n):
        return owner / f'section{n}/forward/weekly/2026/w{week}'
    def public(n):
        return prior.ROOT / f'releases/section{n}/forward/2026/w{week}'
    path = public(78)
    prior.mix.authenticate_documents(path/'issue.json', path/'witness.json')
    a = prior.mix.verified_issue(folder(78)/'issued.json.gz',path/'issue.json',path/'witness.json')
    b = prior.residual.reopen(2026,week,folder(79))
    p = prior.read(folder(84)/'issued.json.gz')
    pub = prior.read(public(84)/'issue.json')
    w = prior.read(public(84)/'witness.json')
    prior.require(fit.issue_week(p,pub)==week, 'Wrong requested week')
    prior.align(a[0],[b[0],p])
    fit.verify(owner,p,pub,w)
    return p,pub,w


def run(owner,week,*,append=False):
    owner=fit.shadow.parent.private(owner)
    packet,pub,w=reopen(owner,week)
    ptr,_,src,remote=prior.intake.resolve(prior.intake.fetch)
    at=prior.intake.utc()
    prior.require(instant(at)>=instant(w['observed_at']), 'Impossible observation time')
    folder=owner/f'section84/forward/weekly/2026/w{week}/ledger'
    prior.rs_refresh.verify_progress(prior.intake.previous_source(folder),src['assets'],src['events'])
    cases=packet['cases']
    result=dict(week=week,observed_at=at,main=remote['main_commit'],issue=digest(pub),witness=digest(w),
                source=src['revision'],receipt=ptr['receipt_sha256'],assets=len(src['assets']),
                events=len(src['events']),terms=len(cases),ordered=digest(packet['lists']),
                solver_calls=0,appended=False)
    units,finals,held,traces=prior.mix.official_labels(cases,src,at,owner/'section77/forward/grading-assets')
    result.update(accepted_games=len(finals),held_games=len(held))
    if not finals:
        return result
    grade,labels=fit.score(packet,pub,units,src,finals,at)
    result.update(known=grade['known'],labels=digest(labels))
    if append:
        value=prior.persist(folder,pub,grade,labels,src)
        export=prior.sanitized(value)
        target=prior.ROOT/f'releases/section84/forward/2026/w{week}/grades'
        path=target/'current.json'
        if path.exists():
            old=prior.read(path)
            prior.require(old==export or (old['private_grade_sha256']==value['previous_grade_sha256']
                          and instant(old['observed_at'])<instant(value['observed_at'])), 'Grade chain discontinuity')
        proof=dict(remote=remote,assets=traces,grade=digest(value),witness=digest(w),at=at)
        immutable_write(folder/'checks'/(digest(proof)+'.json'),encoded(proof))
        immutable_write(target/(digest(export)+'.json'),encoded(export))
        result.update(appended=not path.exists() or prior.read(path)!=export,grade=digest(value))
        prior.intake.write_pointer(path,export)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('owner',type=Path)
    p.add_argument('week',type=int)
    p.add_argument('--append',action='store_true')
    args=p.parse_args()
    print(json.dumps(run(args.owner,args.week,append=args.append),indent=2))
