"""Owner projection verification without source quotes, prices, line IDs or publisher bodies."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from . import rs_extremes as m, rs_extremes_issue as origin, rs_extremes_offers as offers

OFFER_ISSUE_DIGEST = "0f27f45d012f13c6de6ea1151b34259bc3ae09976808b56d4ed930bfeb6af676"


def digest(x):
    return sha256(m.canonical(x)).hexdigest()


def project(laws, source):
    index={(r["event"],r["team"],r["role"],r["player"]):digest(r) for r in laws if r["target"]==m.LONG}
    result=[]
    for r in source:
        key=(r["event"],r["team"],r["role"],r["player"])
        result.append(dict(event=r["event"],kickoff=r["kickoff"],state=r["state"],source_update=r["source_updated_utc"],
                           source_case_commitment=digest(r),statistical_case=index.get(key),
                           six_arm_vector_commitment=digest(r["forecasts"])))
    return result


def verify(rows, laws, packet):
    index={digest(r):r for r in laws if r["target"]==m.LONG}
    observed=set()
    for r in rows:
        if r["source_case_commitment"] in observed:
            raise ValueError("Duplicate original cohort opening")
        observed.add(r["source_case_commitment"])
        if not origin.utc(r["source_update"])<=origin.utc(packet["source_observed_utc"])<origin.utc(packet["issued_utc"])<origin.utc(r["kickoff"]):
            raise ValueError("Invalid market collection and issue chronology")
        if r["statistical_case"] is None:
            if r["state"]=="matched original" or r["six_arm_vector_commitment"]!=digest({}):
                raise ValueError("Unbound statistical case acquired a forecast")
            continue
        case=index.get(r["statistical_case"])
        if case is None or case["event"]!=r["event"] or r["state"]!="matched original":
            raise ValueError("Incorrect historical case")
        # Search distinct partitions of the union of all arms' signed support. This
        # proves the arm projections agree on one common threshold equivalence class
        # while withholding which actual source quote selected that partition.
        support=sorted({v for law in case["forecasts"].values() for v,p in law["yards"] if p>0})
        candidates=[support[0]-1] if support else [0]
        for value in support:
            candidates.extend((value,value+.5))
        if not any(digest({k:offers.probabilities(v,cut) for k,v in case["forecasts"].items()})
                   ==r["six_arm_vector_commitment"] for cut in candidates):
            raise ValueError("No shared original-law threshold partition reproduces all six arms")
    if len(observed)!=packet["groups"] or sum(r["state"]=="matched original" for r in rows)!=packet["match_status"]["matched original"]:
        raise ValueError("Original market scope changed")
    return len(rows)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--laws",type=Path,required=True);ap.add_argument("--projection",type=Path,required=True)
    ap.add_argument("--owner-offers",type=Path,help="Create a minimal projection in the private audit directory")
    args=ap.parse_args()
    law_packet=m.pinned(m.ROOT/origin.ISSUE,offers.LAW_ISSUE)
    packet=m.pinned(m.ROOT/offers.ISSUE,OFFER_ISSUE_DIGEST)
    law=offers.original_rows(args.laws,law_packet)
    if args.owner_offers:
        if args.projection.resolve().is_relative_to(m.ROOT):
            raise ValueError("Owner projection is private")
        raw=offers.original_rows(args.owner_offers,packet)
        rows=project(law,raw)
        value=dict(schema="original-offer-law-owner-projection/1",source_offer_hash=packet["case_sha256"],
                   scope="Statistical case/clock and common threshold partition commitments; publisher threshold, price and original offer re-extraction require separate lawful access to exact source bytes.",
                   rows=rows)
        data=m.canonical(value)
        if args.projection.exists():
            if args.projection.read_bytes()!=data:raise ValueError("Private projection changed")
        else:
            args.projection.write_bytes(data)
    projection=json.loads(args.projection.read_bytes())
    if projection["source_offer_hash"]!=packet["case_sha256"]:raise ValueError("Wrong audited offer issue")
    print(verify(projection["rows"],law,packet),sha256(args.projection.read_bytes()).hexdigest())


if __name__=="__main__":
    main()
