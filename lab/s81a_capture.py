"""Record public source coverage in the canonical writer. Keep actual venue evidence private."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

from .sources import BOARD_PATH, git_blob, immutable_revision, immutable_write

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {"house":"House", "internal":"House", "ours":"House", "model":"House", "sleeper":"Sleeper", "dk":"DraftKings", "draftkings":"DraftKings", "prizepicks":"PrizePicks"}


def encode(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",",":"),allow_nan=False)+"\n").encode()


def timestamp(x):
    t=datetime.fromisoformat(x.replace("Z","+00:00"))
    if t.utcoffset() is None:
        raise ValueError("timezone is required")
    return t


def venue_name(line_source, kind):
    if line_source is None and kind=="fixed":
        return "Fixed research threshold"
    return SOURCES.get(str(line_source).lower(), "Unresolved source")


def scan(data, origin, observed):
    b=json.loads(data)
    if git_blob(data)!=origin["board_blob"] or (b["season"],b["week"])!=(origin["season"],origin["week"]):
        raise ValueError("board differs from verified origin")
    if timestamp(observed)<timestamp(b["generated_at"]):raise ValueError("future board")
    venue=Counter();candidates=Counter()
    games={str(g["id"]):g for g in b["games"]}
    for athlete in b["players"]:
        g=games[str(athlete["game_id"])]
        if {athlete["team"],athlete["opp"]}!={g["away"],g["home"]}:raise ValueError("player/team identity mismatch")
        for prop in athlete["props"]:
            if prop.get("line") is None:continue
            name=venue_name(prop.get("line_from"),prop.get("source"))
            venue[name]+=1
            if name=="PrizePicks":
                candidates["pregame_partial" if timestamp(observed)<timestamp(g["kickoff"]) else "elapsed_partial"]+=1
    return dict(schema="s81a-canonical-market-coverage/1",season=b["season"],week=b["week"],origin=origin["revision"],
                board_blob=origin["board_blob"],board_sha256=sha256(data).hexdigest(),board_generated_at=b["generated_at"],
                inspected_at=observed,board_terms=dict(venue),explicit_prizepicks_candidates=dict(candidates),
                qualified_prizepicks_offers=0,market_size=None,observed_statistical_offers=sum(venue.values()),
                status="Partial venue labels require original terms, sides and independent clock qualification." if candidates else "No explicitly identified PrizePicks primary line on this producer board.",
                permitted_source="Canonical cached Website board. Published source revision retains term identity. No direct automated access to PrizePicks.")


def canonical(cache,root,observed,expected_week=None):
    status=json.loads((root/"site/data/status.json").read_bytes())
    rev=immutable_revision(status["source_revision"])
    source=root/"releases"/str(status["season"])/f'w{status["week"]:02}'/rev/"origin.json"
    o=json.loads(source.read_bytes())
    if (o["season"],o["week"],o["revision"])!=(status["season"],status["week"],rev):raise ValueError("published origin mismatch")
    if expected_week is not None and o["week"]!=expected_week:raise ValueError("source week differs from requested slate")
    data=(cache/rev/BOARD_PATH).read_bytes()
    return scan(data,o,observed)


def coverage_signature(receipt):
    """Identify the observed state across polls, independently of its first capture time."""
    return sha256(encode({k: v for k, v in receipt.items() if k != "inspected_at"})).hexdigest()


def publish_coverage(root, receipt):
    """Preserve the first observation of each distinct board and availability state."""
    signature = coverage_signature(receipt)
    path = root / "releases" / "section81a" / "venue-coverage" / receipt["origin"] / (signature + ".json")
    if path.exists():
        earlier = json.loads(path.read_bytes())
        if coverage_signature(earlier) != signature:
            raise ValueError("conflicting coverage commitment")
        return earlier
    immutable_write(path, encode(receipt))
    return receipt


def storage(root):
    if root.resolve().is_relative_to(ROOT):raise ValueError("use owner-private storage outside the public checkout")
    return root


def private_edition(root,kind,record,source_body):
    """Archive each observed edition once; never infer a market win from an official stat."""
    storage(root)
    if kind not in {"offer","statistic","settlement"}:raise ValueError("unknown edition")
    digest=sha256(source_body).hexdigest()
    if record["source_sha256"]!=digest or not source_body:raise ValueError("unbound source evidence")
    for field in ("event","entity","team","opponent","target","period","source_revision","observed_at","kickoff"):
        if not record.get(field):raise ValueError("missing "+field)
    timestamp(record["observed_at"]);timestamp(record["kickoff"])
    if kind=="offer":
        if record.get("venue")!="PrizePicks" or record.get("line") is None:raise ValueError("wrong venue or missing exact threshold")
        if not Decimal(str(record["line"])).is_finite(): raise ValueError("undefined line")
        if record.get("sides")is None or set(record["sides"])-{"More","Less"}:raise ValueError("invalid observed sides")
        for attr in ("variant","native_offer","source_published_at","rule_edition"):
            if attr not in record:raise ValueError("missing explicit qualification field "+attr)
    elif kind=="settlement":
        if record.get("venue")!="PrizePicks" or not record.get("rule_edition") or not record.get("native_entry") or record.get("side") not in {"More","Less"} or record.get("state") not in {"win","loss","tie","DNP","Reboot","unresolved"}:
            raise ValueError("a native entry, side, rule and settlement edition are required")
        import re
        binding=record.get("offer_edition_sha256","")
        if not re.fullmatch("[a-f0-9]{64}",binding):
            raise ValueError("missing immutable offer binding")
        offer_bytes=(root/"offer"/(binding+".json")).read_bytes()
        if sha256(offer_bytes).hexdigest()!=binding:raise ValueError("changed offer")
        original=json.loads(offer_bytes)
        if any(original.get(key)!=record.get(key) for key in ("event","entity","team","opponent","target","period","venue","kickoff")) or record["side"] not in original["sides"]:
            raise ValueError("settlement and original offer differ")
    elif record.get("state") not in {"known","undefined","DNP","incomplete","unknown"} or (record["state"]=="known")!=(record.get("actual") is not None):
        raise ValueError("inconsistent statistical observation")
    if kind=="statistic" and record["state"]=="known" and not Decimal(str(record["actual"])).is_finite():
        raise ValueError("undefined reported statistic")
    immutable_write(root/"sources"/digest,source_body)
    body=encode(record);rhash=sha256(body).hexdigest()
    immutable_write(root/kind/(rhash+".json"),body)
    return rhash


def decision_quote(records, identity, side, cutoff):
    """Use reviewed source editions only; absence/ambiguity is an explicit abstention."""
    keys=("entity","team","opponent","event","venue","target","period","variant","rule_edition")
    if any(not identity.get(k) for k in keys) or identity["venue"]!="PrizePicks":return None
    def offer_key(row):
        if row.get("native_offer"):
            return ("native", row["native_offer"])
        if row.get("reviewed_class") == "recovered" and row.get("supplier") and row.get("supplier_offer"):
            return ("archive", row["supplier"], row["supplier_offer"])
        return None

    eligible=[]
    for r in records:
        if any(r.get(k)!=identity[k] for k in keys) or side not in r["sides"] or not offer_key(r):
            continue
        if r.get("reviewed_class") not in {"witnessed","recovered"} or not r.get("qualified_origin"):
            continue
        t=timestamp(r["qualified_origin"])
        if not t<=timestamp(cutoff)<timestamp(r["kickoff"]):continue
        if r["reviewed_class"]=="witnessed" and (not r.get("witness_at") or not t<=timestamp(r["observed_at"])<=timestamp(r["witness_at"])<=timestamp(cutoff)):
            continue
        eligible.append((t,r))
    if not eligible:return None
    recent=max(t for t,_ in eligible)
    winners=[r for t,r in eligible if t==recent]
    if len({(str(Decimal(str(r["line"])).normalize()),offer_key(r)) for r in winners})!=1:return None
    return min(winners,key=encode)


def exact_statistical_result(offer, outcome):
    """Keep original threshold, statistic, period and identities coupled, including fractional ties."""
    identity = ("entity", "event", "team", "opponent", "target", "period")
    if any(not offer.get(key) or offer[key] != outcome.get(key) for key in identity):
        raise ValueError("outcome and offer identity mismatch")
    if outcome["state"] != "known":
        return outcome["state"]
    threshold = Decimal(str(offer["line"]))
    actual = Decimal(str(outcome["actual"]))
    if not threshold.is_finite() or not actual.is_finite():
        raise ValueError("invalid threshold or credit")
    return "More" if actual > threshold else "Less" if actual < threshold else "tie"


def exact_line_law(masses, line):
    """Partition discrete forecast mass once. Keep the equality bin for fantasy and integer lines."""
    from fractions import Fraction
    threshold = Fraction(str(line))
    result = {"More": Fraction(), "Less": Fraction(), "tie": Fraction()}
    for value, weight in masses:
        x, w = Fraction(str(value)), Fraction(str(weight))
        if w < 0:
            raise ValueError("negative forecast mass")
        result["More" if x > threshold else "Less" if x < threshold else "tie"] += w
    if sum(result.values()) != 1:
        raise ValueError("incomplete forecast law")
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__);subs=p.add_subparsers(dest="cmd",required=True)
    c=subs.add_parser("canonical");c.add_argument("--cache",type=Path,required=True);c.add_argument("--root",type=Path,default=ROOT);c.add_argument("--expected-week",type=int)
    c=subs.add_parser("ingest");c.add_argument("private",type=Path);c.add_argument("kind",choices=["offer","statistic","settlement"]);c.add_argument("record",type=Path);c.add_argument("source",type=Path)
    c=subs.add_parser("replay");c.add_argument("projection",type=Path);c.add_argument("out",type=Path)
    args=p.parse_args()
    if args.cmd=="canonical":
        out=canonical(args.cache,args.root,datetime.now(timezone.utc).isoformat(),args.expected_week)
        print(publish_coverage(args.root, out)["status"])
    elif args.cmd=="ingest":
        print(private_edition(args.private,args.kind,json.loads(args.record.read_bytes()),args.source.read_bytes()))
    else:
        # Reopen the archived board-source projection independently of the public result.
        import gzip
        x=json.loads(gzip.decompress(args.projection.read_bytes()))
        counts=Counter(venue_name(source,kind) for source,kind,_ in x["primary_venue_and_kickoff"])
        partial=Counter("pregame_partial" if timestamp(x["inspection"]["inspected_at"])<timestamp(kickoff) else "elapsed_partial"
                        for source,kind,kickoff in x["primary_venue_and_kickoff"] if venue_name(source,kind)=="PrizePicks")
        out=dict(x["inspection"],board_terms=dict(counts),explicit_prizepicks_candidates=dict(partial),observed_statistical_offers=sum(counts.values()))
        args.out.write_bytes(encode(out))

if __name__=="__main__":main()
