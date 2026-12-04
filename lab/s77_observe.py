"""Capture the sources for a separately issued Week 13 research cohort in owner storage."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen

from .selection_policy import encoded
from .sources import immutable_write, immutable_revision, REPO

NATIVE = "https://api.sleeper.app/lines/available?dynamic=true&include_preseason=true&eg=15.control"
SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?seasontype=2&week=13&dates=2026"
ROOT = Path(__file__).resolve().parents[1]


def now():
    return datetime.now(timezone.utc).isoformat()


def capture(directory, name, url):
    saved = directory / (name + ".receipt.json")
    if saved.exists():
        receipt = json.loads(saved.read_bytes())
        body = gzip.decompress((directory / (name + ".json.gz")).read_bytes())
        if (
            receipt["url"] != url
            or hashlib.sha256(body).hexdigest() != receipt["sha256"]
            or len(body) != receipt["bytes"]
        ):
            raise ValueError("Saved intake does not match its source receipt")
        return receipt, json.loads(body)
    start = now()
    req = Request(url, headers={"User-Agent": "NFL Matchup Context Lab / research"})
    with urlopen(req, timeout=85) as response:
        body = response.read(32 * 1024 * 1024 + 1)
        received = now()
        date = response.headers.get("Date")
        status = response.status
    if len(body) > 32 * 1024 * 1024 or status != 200:
        raise ValueError("Unqualified source response")
    value = json.loads(body)
    record = dict(
        url=url,
        started=start,
        observed=received,
        status=status,
        date=date,
        bytes=len(body),
        sha256=hashlib.sha256(body).hexdigest(),
    )
    immutable_write(directory / (name + ".json.gz"), gzip.compress(body, mtime=0))
    immutable_write(directory / (name + ".receipt.json"), encoded(record))
    return record, value


def collect(directory, *, season=2026, week=13):
    directory = directory.resolve()
    if directory.is_relative_to(ROOT):
        raise ValueError(
            "Use owner-private capture storage outside the public checkout"
        )
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        tasks = {
            key: pool.submit(capture, directory, key, url)
            for key, url in (
                ("native-regular", NATIVE),
                ("espn-scoreboard", f"https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?seasontype=2&week={week}&dates={season}"),
                (
                    "website-board-commit",
                    f"https://api.github.com/repos/{REPO}/commits?path=output%2Fdata%2Fweek.json&sha=main&per_page=1",
                ),
            )
        }
        _, commits = tasks["website-board-commit"].result()
        revision = immutable_revision(commits[0]["sha"])
        board_receipt, board = capture(
            directory,
            "website-board",
            f"https://raw.githubusercontent.com/{REPO}/{revision}/output/data/week.json",
        )
        records = {key: job.result()[0] for key, job in tasks.items()}
        records["website-board"] = board_receipt
    if (board["season"], board["week"]) != (season, week):
        raise ValueError("Production board differs from the requested observation week")
    lock = dict(
        schema="s77-forward-raw-observations/1",
        season=board["season"],
        week=board["week"],
        revision=revision,
        inputs=records,
    )
    immutable_write(directory / "source-lock.json", encoded(lock))
    return lock


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(collect(args.directory), indent=2))
