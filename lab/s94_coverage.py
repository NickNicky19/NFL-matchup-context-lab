"""Coverage only. No backfill, starter designation or change to model inputs."""
import csv
import gzip
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from .s78_forward import verified_issue
from .peer_identity import team
from .s94_context import utc, immutable_write, encoded


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def rows(p):
    with (gzip.open if p.suffix==".gz" else open)(p, "rt", encoding="utf-8-sig") as f:
        yield from csv.DictReader(f)


def audit(root):
    pub=Path("releases/section78/forward/2026/w16/issue.json")
    packet,_,_=verified_issue(root/"section78/forward/weekly/2026/w16/issued.json.gz",pub,pub.with_name("witness.json"))
    cases=packet["cases"]
    players={(team(c["team"]), c["gsis"]) for c in cases}
    cats=defaultdict(set)
    for c in cases:
        cats[c["category"]].add((team(c["team"]),c["gsis"]))
    folder=root/"section94/context"
    rn="roster_weekly_2026.csv.gz"
    lock=json.loads((root/"weekly-20261223/source.json").read_bytes())["assets"][rn]["sha256"]
    roster=root/"section77/forward/grading-assets"/lock/rn
    if sha(roster)!=lock:
        raise ValueError("roster")
    ids=defaultdict(set)
    for r in rows(roster):
        if r["gsis_id"] and r["pfr_id"] and r["game_type"]=="REG" and r["season"]=="2026":
            ids[r["week"],team(r["team"]),r["pfr_id"]].add(r["gsis_id"])
    feeds=[]
    for group in json.loads((folder/"catalog.json").read_bytes()):
        for asset in group["sources"]:
            if asset["status"]!="verified":
                feeds.append(dict(name=asset["name"],status=asset["status"],catalog=group["catalog_count"]))
                continue
            name=asset["name"]
            path=folder/name
            if sha(path)!=asset["sha256"]:
                raise ValueError(name)
            old=root/"external"/name
            wk=Counter()
            who=Counter()
            latest=""
            misses=0
            for r in rows(path):
                if name.startswith("depth"):
                    if not r["dt"].startswith("2026-") or utc(r["dt"])>utc(asset["observed"]):
                        raise ValueError("depth date")
                    if r["dt"]<latest:
                        continue
                    if r["dt"]>latest:
                        wk.clear()
                        who.clear()
                        latest=r["dt"]
                    key=latest
                else:
                    if r["season"]!="2026" or r.get("season_type",r.get("game_type","REG"))!="REG":
                        continue
                    key=int(r["week"])
                    if not 1<=key<= (16 if name.startswith("injuries") else 15):
                        continue
                wk[key]+=1
                if name.startswith("ftn") or (name.startswith("injuries") and key!=16):
                    continue
                t=team(r.get("team") or r.get("team_abbr") or r.get("posteam"))
                gs=r.get("player_gsis_id") or r.get("gsis_id") or r.get("player_id")
                if name.startswith("advstats"):
                    match=ids[r["week"],t,r["pfr_player_id"]]
                    if len(match)!=1:
                        misses+=1
                        continue
                    gs=next(iter(match))
                if gs and (t,gs) in players:
                    who[t,gs]+=1
            feeds.append(dict(asset,status="verified",prior_sha256=sha(old) if old.is_file() else None,
                              counts=dict(wk),rows=sum(wk.values()),pfr_unlinked_rows=misses,
                              matched=len(who) if not name.startswith("ftn") else None,
                              categories={k:len(v & who.keys()) for k,v in cats.items()} if not name.startswith("ftn") else {}))
    return dict(issue_commitment=sha(pub),roster_sha256=lock,players=len(players),terms=len(cases),
                categories={k:len(v) for k,v in cats.items()},feeds=feeds)


if __name__=="__main__":
    immutable_write(Path(sys.argv[2]), encoded(audit(Path(sys.argv[1]))))
