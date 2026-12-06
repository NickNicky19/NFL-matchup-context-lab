"""Grade the private W13 capsule against the Lab's latest qualified public final-source revision."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import os
from pathlib import Path
import re
import sys
import subprocess
from tempfile import NamedTemporaryFile, TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from . import rs_refresh, rs_source, s77_grade as grade
from .external_store import verify_file
from .selection_policy import encoded
from .sources import git_blob, immutable_revision, immutable_write

API="https://api.github.com/repos/NickNicky19/NFL-matchup-context-lab"
BASE="releases/sequence-rankings/2026"
TAG="s77-local-canonical-outcome-intake/1"
CONTRACT_SHA="b563647acf6a7be9a6c222f7ce0733d3a9a2b421ce8650b566da6fa40cf99b44"


def utc():
    return datetime.now(timezone.utc).isoformat()


def fetch(url,*,maximum,accept="application/vnd.github+json"):
    """Only public GETs. The owner's capsule and its path are never incorporated in a request."""
    request=Request(url,headers={"Accept":accept,"User-Agent":"NFL-Matchup-Context-Lab-owner-grade","Cache-Control":"no-cache"})
    start=utc()
    with urlopen(request,timeout=45) as response:
        if response.status!=200:raise ValueError("Unsuccessful public intake")
        body=response.read(maximum+1)
        http_date=response.headers.get("Date")
        if not http_date or parsedate_to_datetime(http_date).tzinfo is None:
            raise ValueError("Public intake missing its HTTP observation date")
    if len(body)>maximum:raise ValueError("Public response exceeds its authorized source size")
    return body,dict(url=url,http_status=200,http_date=http_date,read_started=start,read_completed=utc(),
                     response_bytes=len(body),response_sha256=grade.hashed(body))


def get_file(path,commit,receive):
    url=f"{API}/contents/{path}?ref={commit}"
    raw,tr=receive(url,maximum=2_000_000)
    meta=json.loads(raw)
    if meta["path"]!=path or meta["type"]!="file" or meta["encoding"]!="base64":
        raise ValueError("GitHub content path or type mismatch")
    body=base64.b64decode("".join(meta["content"].split()),validate=True)
    if len(body)!=meta["size"] or git_blob(body)!=meta["sha"]:
        raise ValueError("GitHub returned a mismatched document blob")
    return body,tr|{"git_blob":meta["sha"],"document_sha256":grade.hashed(body)}


def validate_source(pointer,body):
    if not re.fullmatch("[0-9a-f]{64}",pointer["revision"]) or grade.hashed(body)!=pointer["receipt_sha256"]:
        raise ValueError("Source bytes differ from the canonical public pointer")
    source=json.loads(body);revision=source["revision"];assets=source["assets"]
    if (revision!=pointer["revision"] or source["model"]!=rs_refresh.VERSION or source["season"]!=2026 or
        set(assets)!=set(rs_source.NAMES) or rs_source.digest([source["model"],2026,assets])!=revision):
        raise ValueError("Canonical statistical source binding changed")
    events=source["events"]
    if len(events)!=len(set(events)) or not all(re.fullmatch(r"2026_[0-9]{2}_[A-Z0-9]+_[A-Z0-9]+",g) for g in events):
        raise ValueError("Invalid or duplicate canonical event")
    for name,s in assets.items():
        expected=(rs_source.src.REVISIONS if name==rs_source.CREDIT else rs_source.src.LOCK)[name]["url"]
        if (s["url"]!=expected or type(s["asset_id"])is not int or s["asset_id"]<=0 or
            type(s["bytes"])is not int or s["bytes"]<=0 or not re.fullmatch("[a-f0-9]{64}",s["sha256"])):
            raise ValueError("Canonical asset ID, publisher path, size or SHA-256 changed")
        grade.instant(s["updated_at"])
    return source


def resolve(receive):
    ref,head_receipt=receive(API+"/git/ref/heads/main",maximum=100_000);d=json.loads(ref)
    if d["ref"]!="refs/heads/main" or d["object"]["type"]!="commit":raise ValueError("Not the public main commit")
    commit=immutable_revision(d["object"]["sha"])
    raw,pointer_receipt=get_file(BASE+"/current.json",commit,receive);pointer=json.loads(raw)
    revision=pointer["revision"]
    if not re.fullmatch("[0-9a-f]{64}",revision):raise ValueError("Invalid public source revision")
    body,source_receipt=get_file(BASE+f"/{revision}/source.json",commit,receive)
    return pointer,body,validate_source(pointer,body),dict(main_commit=commit,requests=[head_receipt,pointer_receipt,source_receipt])


def retained_head(directory):
    """Bind the retained ref response bytes to the recorded HTTP observation and commit."""
    directory = Path(directory)
    remote = json.loads((directory / "readback.json").read_bytes())
    receipt = remote["requests"][0]
    head = (directory / "head-response.json").read_bytes()
    ref = json.loads(head)
    commit = immutable_revision(remote["main_commit"])
    if (len(head) != receipt["response_bytes"] or grade.hashed(head) != receipt["response_sha256"]
            or receipt["url"] != API + "/git/ref/heads/main" or receipt["http_status"] != 200
            or ref["ref"] != "refs/heads/main" or ref["object"]["type"] != "commit"
            or ref["object"]["sha"] != commit or ref["object"]["url"] != API + "/git/commits/" + commit):
        raise ValueError("Retained original GitHub ref observation differs from its recorded commit")
    return commit


def reopen_observation(directory):
    """Reopen a retained GitHub observation and verify the exact files against its Git commit."""
    from .s82_shadow_grade import intake

    directory = Path(directory)
    source, observed = intake(directory)
    remote = json.loads((directory / "readback.json").read_bytes())
    commit = retained_head(directory)
    for leaf, remote_path in (("pointer.json", "current.json"),
                              ("source.json", source["revision"] + "/source.json")):
        raw = subprocess.check_output(["git", "-C", str(grade.ROOT), "show", f"{commit}:{BASE}/{remote_path}"])
        if raw != (directory / leaf).read_bytes():
            raise ValueError("Retained outcome observation differs from its canonical Git commit")
    return (json.loads((directory / "pointer.json").read_bytes()), (directory / "source.json").read_bytes(),
            source, remote), observed


def qualified_assets(refs,cache,receive):
    """Try the immutable upstream release-asset ID, then the registered filename, verifying actual bytes at both."""
    out={};witnesses=[]
    for name,s in sorted(refs.items()):
        target=cache/s["sha256"]/name
        if target.exists():
            verify_file(target,s);witnesses.append(dict(name=name,state="previously cached, size and SHA-256 reverified"))
        else:
            org="nflverse-pbp" if name==rs_source.CREDIT else "nflverse-data"
            urls=(f"https://api.github.com/repos/nflverse/{org}/releases/assets/{s['asset_id']}",s["url"])
            errors=[]
            for url in urls:
                try:
                    b,r=receive(url,maximum=s["bytes"],accept="application/octet-stream")
                except HTTPError as e:errors.append(f"HTTP {e.code}");continue
                except (URLError,TimeoutError,ValueError) as e:errors.append(type(e).__name__);continue
                if len(b)!=s["bytes"] or grade.hashed(b)!=s["sha256"]:
                    errors.append("bytes differ from registered source");continue
                immutable_write(target,b)
                witnesses.append(dict(name=name,state="downloaded and hash verified",**r))
                break
            else:
                raise ValueError(f"Exact canonical asset unavailable: {name}, SHA-256 {s['sha256']} ({', '.join(errors)})")
        out[name]=(s,target)
    return out,witnesses


def write_pointer(path,data):
    with NamedTemporaryFile(dir=path.parent,delete=False,prefix=".source-") as f:
        tmp=Path(f.name);f.write(encoded(data))
    try:os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)


def previous_source(out):
    p=out/"last-source.json"
    if not p.exists():return None
    link=json.loads(p.read_bytes());key=link["revision"]
    if not re.fullmatch("[0-9a-f]{64}",key):raise ValueError("Bad local accepted-source pointer")
    return validate_source(link,(out/"intakes"/key/"source.json").read_bytes())


def local_run(capsule_path,out,*,cache=None,receive=fetch,clock=utc,observation=None):
    capsule_path=Path(capsule_path);out=Path(out);cache=Path(cache) if cache else out/"assets"
    if any(p.resolve().is_relative_to(grade.ROOT) for p in (capsule_path,out,cache)):
        raise ValueError("Keep private grading inputs, cache and output directory outside the public checkout")
    # Fail locally on a foreign capsule before issuing any network request.
    grade.pinned(grade.ROOT/grade.REPORT/"forward-grading-contract.json",CONTRACT_SHA)
    value=capsule_path.read_text();cases,packet=grade.unpack(value)
    with grade.locked_folder(out):
        if observation is None:
            pointer,body,source,remote=resolve(receive);obs=clock()
        else:
            (pointer,body,source,remote),obs=reopen_observation(observation)
        issue=grade.binding();witness=grade.pinned(grade.ROOT/grade.REPORT/"forward-witness.json",grade.WITNESS_SHA)
        if grade.instant(obs)<grade.instant(witness["observed_utc"]):
            raise ValueError("Owner collection precedes the source issue's actual durable witness")
        refs,revision=source["assets"],source["revision"]
        if any(grade.instant(r["updated_at"])>grade.instant(obs) for r in refs.values()):
            raise ValueError("A canonical source was published after the owner collection")
        rs_refresh.verify_progress(previous_source(out),refs,source["events"])
        intake=out/"intakes"/revision
        immutable_write(intake/"source.json",body);immutable_write(intake/"pointer.json",encoded(pointer))
        witnessed=sorted(set(source["events"])&set(issue["games"]))
        raw_receipts=[]
        if witnessed:
            assets,raw_receipts=qualified_assets(refs,cache,receive)
            obs=clock()
            with TemporaryDirectory(dir=out) as tmp:
                data=rs_source.prepare(assets,2026,obs,Path(tmp)/"periods")
            if set(data["events"])!=set(source["events"]):
                raise ValueError("Independently reopened finals disagree with the canonical event population")
            from .rs_period_ranks_roles import correct_roles
            data=correct_roles(data,season=2026)
            result=grade.hosted(grade.ROOT,data,assets,source_revision=revision,observed_at=obs,
                                capsule_b64=value,output=out/"grades")
            mode="Eight canonical statistical assets re-opened and verified under the full official final qualifier"
        else:
            units=[("unresolved",None)]*len(cases)
            result=grade.score(cases,packet,units,[],{},revision=revision,clock=obs,sources=refs)
            result.update(official_credits_revision=revision,authenticated_native_outcome_receipt_sha256=None)
            result=grade.persist(out/"grades",result)
            mode="No original game appears in the authenticated canonical final set; underlying asset hashes read from that receipt"
        ledger=json.loads((out/"grades/current.json").read_bytes())
        report=dict(schema=TAG,observed_utc=obs,canonical_commit=remote["main_commit"],
                    canonical_receipt_sha256=pointer["receipt_sha256"],canonical_source_revision=revision,
                    canonical_final_games=len(source["events"]),source_final_games_in_original_scope=witnessed,
                    first_included_kickoff=issue["cohort_first_kickoff"],original_case_count=issue["case_count"],
                    grade_sha256=ledger["grade"],graded_known=result["known"],grade_observed_at=result["observed_at"],
                    original_issue_sha256=grade.ISSUE_SHA,verified_inputs=mode,http_evidence=remote["requests"],
                    statistic_asset_intake=raw_receipts,source_hashes={n:r["sha256"] for n,r in refs.items()})
        file=out/"checks"/(grade.hashed(encoded(report))+".json")
        immutable_write(file,encoded(report));write_pointer(out/"last-source.json",pointer)
        return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--capsule",required=True,type=Path,help="Original private grade-capsule.b64")
    p.add_argument("--out",required=True,type=Path,help="Persistent owner-only directory")
    p.add_argument("--cache",type=Path,help="Optional existing hash-addressed canonical source cache")
    a=p.parse_args()
    try:r=local_run(a.capsule,a.out,cache=a.cache)
    except (ValueError,FileNotFoundError,HTTPError,URLError,TimeoutError,RuntimeError) as e:
        print("Owner verification could not accept the release.",str(e),file=sys.stderr)
        return 2
    print(json.dumps({k:r[k] for k in ("canonical_commit","canonical_source_revision","canonical_final_games",
                                      "source_final_games_in_original_scope","graded_known","original_case_count","grade_sha256","observed_utc")}))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
