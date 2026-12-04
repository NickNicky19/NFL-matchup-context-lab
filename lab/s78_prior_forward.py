"""New Week 13 statistical carryover issue on the original Section 77 case identities."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import gzip
from hashlib import sha256
import json
from pathlib import Path

from .environment_db import franchise
from .evaluate import instant
from .peer_identity import team
from .s77_forward import CLOSED_EVENT
from .s78_prior import History
from .s78_prior_sources import HISTORY, ROOT, digest as file_sha, read_rows
from .selection_policy import digest, encoded
from .sources import immutable_write

REG = ROOT/"reports/section78/carryover-forward-registration.json"
REG_SHA = "b8b667ea1b28aa012504fd0895f1db3f18e97558a68ccc1d76d04a68984eea80"
REG_COMMIT = "3b11f793b44adba6c02abd64bfb5968aefa188e1"
MODELS = ("shrink4_1","current","neutral")
TERMS = ("season","week","game","gsis","category","period","book","line")
FIELDS = (*TERMS,"offer_id","event","kickoff","team","opponent","role","source_observed")


def sha(body):
    return sha256(body).hexdigest()


def load_reg():
    if file_sha(REG) != REG_SHA:
        raise ValueError("Forward protocol mismatch")
    return json.loads(REG.read_text())


def native_projection(path, scoreboard, receipt_path, reg):
    source = reg["source"]
    if file_sha(path) != source["parent_issued_compressed_sha256"]:
        raise ValueError("Incorrect source issue file")
    body = gzip.decompress(path.read_bytes())
    if sha(body) != source["parent_issued_uncompressed_sha256"]:
        raise ValueError("Incorrect original issue bytes")
    parent = json.loads(body)
    raw = gzip.decompress(scoreboard.read_bytes())
    receipt = json.loads(receipt_path.read_text())
    if sha(raw)!=source["status_snapshot_sha256"] or sha(raw)!=receipt["sha256"] or receipt["status"]!=200:
        raise ValueError("Incorrect schedule status binding")
    board = json.loads(raw)
    events = {e["id"]:e for e in board["events"]}
    if len(events) != len(board["events"]):
        raise ValueError("Duplicated status event")
    records = []
    for c in parent["cases"]:
        if set(c["options"])!={"over","under"} or any(not c["options"][s]["id"] for s in ("over","under")):
            raise ValueError("Required original two-sided options missing")
        status=events[c["event"]]
        participants=status["competitions"][0]["competitors"]
        clubs=sorted(team(p["team"]["abbreviation"]) for p in participants)
        if status["status"]["type"]["state"]!="pre" or instant(status["date"])!=instant(c["kickoff"]):
            raise ValueError("In-game or changed event")
        if clubs!=sorted([team(c["team"]),team(c["opponent"])]):
            raise ValueError("Conflicting source teams")
        row={k:c[k] for k in FIELDS}
        row["option_ids"]={s:c["options"][s]["id"] for s in ("over","under")}
        records.append(row)
    return dict(cases=records,parent_issued_at=parent["issued_at"],status_observed=receipt["observed"],
                status_sha256=sha(raw),parent_source_sha256=source["parent_issued_uncompressed_sha256"])


def ordered_lists(cases):
    result=[]
    for model in MODELS:
        for side in ("over","under","mixed"):
            candidates=[]
            for c in cases:
                m=c["methods"][model]
                if m["side"] in ("over","under") and (m["side"]==side or side=="mixed"):
                    confidence=m["p_over"] if m["side"]=="over" else 1-m["p_over"]
                    candidates.append((-confidence,c["offer_id"],c["gsis"]))
            seen=set()
            sequence=[]
            for _,ident,person in sorted(candidates):
                if person not in seen:
                    seen.add(person)
                    sequence.append(ident)
            for capacity in (1,3,6,10,12,20):
                result.append(dict(arm=model,side=side,capacity=capacity,ordered=sequence[:capacity]))
    return result


def calculate(proj, donorfile, clock, reg):
    src=reg["source"]
    if instant(proj["parent_issued_at"])>instant(clock) or instant(proj["status_observed"])>instant(clock):
        raise ValueError("New issue precedes observed source")
    if proj["parent_source_sha256"]!=src["parent_issued_uncompressed_sha256"] or proj["status_sha256"]!=src["status_snapshot_sha256"]:
        raise ValueError("Incorrect projected source bindings")
    if file_sha(donorfile)!=src["carryover_donors_sha256"]:
        raise ValueError("Incorrect prior source")
    ids=[r["offer_id"] for r in proj["cases"]]
    if len(set(ids))!=486 or len(ids)!=486 or digest(ids)!=src["ordered_case_identity_sha256"]:
        raise ValueError("Original case identities or order changed")
    hist=History(read_rows(donorfile))
    cases=[]
    for c in proj["cases"]:
        if (c["season"],c["week"])!=(2026,13) or c["event"]==CLOSED_EVENT or instant(c["kickoff"])<=instant(clock):
            raise ValueError("Out-of-scope or late case")
        if instant(c["source_observed"])>instant(clock) or c["offer_id"]!=digest([c[x] for x in TERMS]):
            raise ValueError("Ineligible origin or corrupted threshold terms")
        if not c["gsis"] or c["line"] % 1 != .5 or set(c["option_ids"])!={"over","under"}:
            raise ValueError("Invalid target definition")
        x=dict(c,player=c["gsis"],team=franchise(c["team"]))
        vv,support,stratum=hist.estimates(x)
        methods={}
        for m in MODELS:
            point,p,ess=vv.get(m,[None,None,None])
            side=None if p is None or p==.5 else ("over" if p>.5 else "under")
            methods[m]=dict(point=point,p_over=p,p_under=1-p if p is not None else None,
                            p_push=0 if p is not None else None,side=side,effective_n=ess)
        cases.append(dict(c,current_known=support[0],previous_known=support[1],stratum=stratum,methods=methods))
    return dict(id=reg["id"],issued_at=clock,registration_sha256=REG_SHA,registration_commit=REG_COMMIT,
                source_sha256=digest(proj),cases=cases,lists=ordered_lists(cases))


def public_commitment(issued,proj,raw):
    cases=issued["cases"]
    by_arm=[]
    for m in MODELS:
        tally=Counter(c["methods"][m]["side"] or "abstained" for c in cases)
        by_arm.append(dict(arm=m,eligible=len(cases),available=sum(c["methods"][m]["p_over"] is not None for c in cases),
                           **dict(sorted(tally.items()))))
    return dict(schema="s78-carryover-issue/1",id=issued["id"],season=2026,week=13,issued_at=issued["issued_at"],
                registration_commit=REG_COMMIT,registration_sha256=REG_SHA,scope="Statistical outcomes at earlier observed thresholds; new issue has a new clock. Current market availability, action and venue settlement unverified.",
                cases=len(cases),players=len({c["gsis"] for c in cases}),games=len({c["game"] for c in cases}),
                first_kickoff=min(c["kickoff"] for c in cases),case_identity_sha256=digest([c["offer_id"] for c in cases]),
                parent_issued_at=proj["parent_issued_at"],parent_issue_sha256=proj["parent_source_sha256"],
                source_status_observed=proj["status_observed"],source_status_sha256=proj["status_sha256"],
                owner_projection_sha256=digest(proj),private_content_sha256=sha(raw),ordered_membership_sha256=digest(issued["lists"]),
                ordered_lists=len(issued["lists"]),coverage=by_arm,
                capacities=[dict(arm=l["arm"],side=l["side"],capacity=l["capacity"],filled=len(l["ordered"]),
                                 sha256=digest(l["ordered"])) for l in issued["lists"]])


def reopen(private,public):
    receipt=json.loads(public.read_text())
    raw=gzip.decompress(private.read_bytes())
    if sha(raw)!=receipt["private_content_sha256"] or receipt["registration_sha256"]!=REG_SHA:
        raise ValueError("Stored private and public issues do not match")
    issue=json.loads(raw)
    ids=[c["offer_id"] for c in issue["cases"]]
    if len(ids)!=len(set(ids)) or digest(ids)!=load_reg()["source"]["ordered_case_identity_sha256"] or ordered_lists(issue["cases"])!=issue["lists"]:
        raise ValueError("Stored membership or case bindings changed")
    return issue


def grade_adapter(private, public):
    """Authenticate the original private bytes and the independently timed blinded commitment."""
    manifest_path=private/"forward-manifest.json"
    issue=reopen(private/"forward-issued.json.gz",manifest_path)
    manifest=json.loads(manifest_path.read_text())
    commitment_path=public/"carryover-commitment.json"
    witness_path=public/"carryover-witness.json"
    pub=json.loads(commitment_path.read_text())
    witness=json.loads(witness_path.read_text())
    if (file_sha(commitment_path)!="c26db7887a761665c71194a54367159ec93375084e6f0382c8eb653f91f288e7" or
        file_sha(witness_path)!="402d29bdcb0edccbe9af1ffa8066e054c9ebfcd7f0e85f638f864f7e67b1ce7a" or
        file_sha(manifest_path)!=pub["manifest_sha256"] or pub["registration_sha256"]!=REG_SHA or
        not (pub["case_identity_sha256"]==manifest["case_identity_sha256"]==witness["case_identity_sha256"]) or
        not (pub["ordered_membership_sha256"]==manifest["ordered_membership_sha256"]==witness["ordered_membership_sha256"]) or
        not (pub["cohort_first_kickoff"]==manifest["first_kickoff"]==witness["first_kickoff"]) or
        pub["private_packet_sha256"]!=manifest["private_content_sha256"] or
        witness["public_sha256"]!=file_sha(commitment_path) or
        witness["private_packet_sha256"]!=pub["private_packet_sha256"] or
        digest(issue["lists"])!=manifest["ordered_membership_sha256"] or
        pub["issued_at"]!=issue["issued_at"] or
        not instant(issue["issued_at"])<=instant(witness["observed_at"])<instant(manifest["first_kickoff"])):
        raise ValueError("Private and witnessed carryover issue bindings differ")
    return issue["cases"],issue["lists"],pub,witness


def run(private, public, parent_dir=None, status_dir=None, replay=False):
    reg=load_reg()
    projection=private/"forward-input.json.gz"
    issue=private/"forward-issued.json.gz"
    receipt=private/"forward-manifest.json"
    if replay:
        expected=json.loads(receipt.read_text())
        proj=json.loads(gzip.decompress(projection.read_bytes()))
        clock=expected["issued_at"]
        if digest(proj)!=expected["owner_projection_sha256"]:
            raise ValueError("Forward input projection mismatch")
    else:
        if any(p.exists() for p in (projection,issue,receipt)):
            raise ValueError("Origin already exists; use --replay")
        proj=native_projection(parent_dir/"issued.json.gz",status_dir/"espn-scoreboard.json.gz",
                               status_dir/"espn-scoreboard.receipt.json",reg)
        clock=datetime.now(timezone.utc).isoformat()
    issued=calculate(proj,private/HISTORY,clock,reg)
    raw=encoded(issued)
    projected=public_commitment(issued,proj,raw)
    if replay:
        if projected!=expected or raw!=gzip.decompress(issue.read_bytes()):
            raise ValueError("Forward replay diverged from the frozen issue")
    else:
        immutable_write(projection,gzip.compress(encoded(proj),mtime=0))
        immutable_write(issue,gzip.compress(raw,mtime=0))
        immutable_write(receipt,encoded(projected))
    reopen(issue,receipt)
    if replay:
        grade_adapter(private,public)
    return projected


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ("private","public","parent-dir","status-dir"):
        parser.add_argument("--"+arg,type=Path,required=arg in ("private","public"))
    parser.add_argument("--replay",action="store_true")
    args=parser.parse_args()
    print(json.dumps(run(args.private,args.public,args.parent_dir,args.status_dir,args.replay)["coverage"],sort_keys=True))
