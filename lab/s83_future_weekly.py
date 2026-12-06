"""Prepare qualified inputs once before the registered Sunday capture, using the existing weekly artifacts."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import gzip
import json

from . import s77_observe as observe, s77_owner_refresh as github
from . import s78_forward as parent, s78_forward_grade, s79_forward as original, s79_residual
from . import s83_future as future
from .evaluate import instant
from .selection_policy import digest,encoded
from .sources import immutable_write


def weekly_inputs(owner,season,week,deadline):
    future.require(season==2026 and 14<=week<=18,"Annual source and donor qualification required")
    def verified(w):
        release=original.public_dir(season,w,78)
        private=owner/"section78/forward/weekly"/str(season)/f"w{w:02d}"
        s78_forward_grade.authenticate_documents(release/"issue.json",release/"witness.json")
        pkt,pub,witness=parent.verified_issue(private/"issued.json.gz",release/"issue.json",release/"witness.json")
        future.require(instant(pub["issued_at"])<=instant(witness["observed_at"])<instant(deadline),"Weekly donor source witnessed after cutoff")
        return private,pkt,pub
    current,pkt,pub=verified(week)
    _,_,history=original.source_snapshot(current,pub,pkt,season,week)
    metas=[p for p in current.glob("sources/*/grid-history/grid-input.json") if digest(future.load(p))==pub["source"]["grid_input_sha256"]]
    future.require(len(metas)==1,"Unbound or repeated grid source for the week")
    meta=future.load(metas[0])
    future.require(instant(meta["observed_at"])<=instant(pub["issued_at"]),"Official source is later than parent")
    published,_=parent.read_w13(owner/"section77/forward/issued.json.gz")
    cases=list(published["cases"])
    for w in range(14,week):
        if (original.public_dir(season,w,78)/"witness.json").is_file():
            old,op,pp=verified(w)
            _,old_cases,_=original.source_snapshot(old,pp,op,season,w)
            cases.extend(old_cases)
    later=original.recent_donors(cases,history)
    src=dict(season=season,week=week,parent_issue_sha256=digest(pub),parent_witness_sha256=future.sha(original.public_dir(season,week,78)/"witness.json"),grid_input_sha256=digest(meta),history_sha256=meta["history"],calendar_sha256=meta["official_assets"]["games.csv.gz"],roster_sha256=meta["official_assets"][f"roster_weekly_{season}.csv.gz"],created=observe.now(),additional_donors=[s79_residual.donor_record(d) for d in later])
    future.require(instant(src["created"])<instant(deadline),"Weekly preparation missed origin")
    return src


def prime(directory,owner,season,week,slot):
    future.window(slot,slot,slot)
    future.require(not directory.resolve().is_relative_to(future.ROOT) and instant(observe.now())<instant(slot),"Private pre-cutoff context required")
    directory.mkdir(parents=True,exist_ok=True)
    if week!=13:
        future.save(directory/"rolling.json.gz",weekly_inputs(owner,season,week,slot))
    def producer():
        _,commits=observe.capture(directory,"website-board-commit","https://api.github.com/repos/NickNicky19/nicks-expert-nfl-picks/commits?path=output%2Fdata%2Fweek.json&sha=main&per_page=1")
        _,board=observe.capture(directory,"website-board",f"https://raw.githubusercontent.com/NickNicky19/nicks-expert-nfl-picks/{commits[0]['sha']}/output/data/week.json")
        future.require((board["season"],board["week"])==(season,week),"Source supplied a different season/week")
    def rules():
        body,receipt=github.fetch("https://support.sleeper.com/en/articles/9047931-sleeper-player-picks-rules",maximum=4_000_000,accept="text/html")
        immutable_write(directory/"rules.html.gz",gzip.compress(body,mtime=0));immutable_write(directory/"rules.receipt.json",encoded(receipt))
    with ThreadPoolExecutor(4) as pool:
        jobs=[pool.submit(producer),pool.submit(rules)]
        for name,url in (("espn-scoreboard",f"https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?seasontype=2&week={week}&dates={season}"),("native-schedule",f"https://api.sleeper.com/schedule/nfl/regular/{season}")):
            jobs.append(pool.submit(observe.capture,directory,name,url))
        for j in jobs:j.result()
    future.require(instant(observe.now())<instant(slot),"Auxiliary intake late")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory",type=Path);p.add_argument("owner",type=Path)
    p.add_argument("season",type=int);p.add_argument("week",type=int);p.add_argument("slot")
    a=p.parse_args();prime(a.directory,a.owner,a.season,a.week,a.slot)
