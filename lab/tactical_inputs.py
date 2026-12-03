"""Qualification and offline replay of the audit 3 sources. Source bytes stay private."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import runpy

from . import sources
from .external_store import records, source_file
from .reproduce_inputs import ROOT

EDITION = "4a48d3ad8b126a9095eab7b9a23ab898dc02f4ea"
BOARD = "c218236cc3a5ddeeb449828f11ea382caa35db1e"
SOURCE = f"https://github.com/{sources.REPO}/tree/{BOARD}"
FIRST = ROOT / "releases/2026/w13" / BOARD
LOCK = json.loads((ROOT / "registry/external-inputs.json").read_bytes())["files"]
REVISIONS = json.loads((ROOT / "registry/tactical-revisions-v1.json").read_bytes())["files"]
NATIVE = json.loads((FIRST / "sources.json").read_bytes())
SEASON, WEEK = 2026, 13
ASOF = "2026-12-03T16:28:42.955367+00:00"
PLAY = "play_by_play_2026.csv.gz"
CHART = "ftn_charting_2026.csv"
ROLE = "roster_weekly_2026.csv.gz"
SNAP = "snap_counts_2026.csv.gz"
TEAM = "stats_team_week_2026.csv.gz"
PLAYER = "stats_player_week_2026.csv.gz"
SCHEDULE = "games.csv.gz"
HISTORICAL = "pbp_participation_2025.csv"


def digest(body):
    return hashlib.sha256(body).hexdigest()


def check(body, spec):
    if len(body) != spec["bytes"] or digest(body) != spec["sha256"]:
        raise ValueError("Source content differs from its immutable binding")
    return body


def table(cache, name):
    spec = dict(
        LOCK[name], **{k: v for k, v in REVISIONS.get(name, {}).items() if k in ("sha256", "bytes", "url")}
    )
    with records(source_file(cache, name, spec, False), spec) as reader:
        yield from reader


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n")


def private(path):
    path = Path(path).resolve()
    if path.is_relative_to(ROOT):
        raise ValueError("Private evidence must be outside the public checkout")
    return path


def collect_graph(cache, previous=None):
    """Reuse identical collected objects before fetching any missing blob by immutable commit."""
    cache = private(cache)
    previous = Path(previous) if previous else None
    entries = {x["path"]: x for x in NATIVE["files"]}
    want = [
        k
        for k in entries
        if k == sources.BOARD_PATH
        or "/weeks/2026_" in k
        or any(k == f"output/data/archive/2026_w{w:02}.json" for w in range(6, 13))
    ]

    def fetch(name, spec=None):
        path = cache / name
        if not path.exists():
            old = previous / name if previous else None
            if old and old.exists() and spec and digest(old.read_bytes()) == spec["sha256"]:
                data = old.read_bytes()
            else:
                data = sources.read_url(f"{sources.RAW_ROOT}/{BOARD}/{name}")
            if spec:
                check(data, spec)
            sources.immutable_write(path, data)
        body = path.read_bytes()
        if spec:
            check(body, spec)
        return body

    for name in want:
        fetch(name, entries[name])
    board = json.loads(fetch(sources.BOARD_PATH, entries[sources.BOARD_PATH]))
    desc = board["history_admission"]
    feature = desc["feature_input"]
    if feature["sha256"] != json.loads((FIRST / "factor_input.json").read_bytes())["sha256"]:
        raise ValueError("Frozen factor feature binding differs")
    graph = json.loads(fetch(feature["path"], feature))
    fetch(desc["factor_bundle"]["path"], desc["factor_bundle"])
    for wk in graph["weekly_inputs"]:
        for view in ("native", "derived"):
            s = wk[view]
            check(gzip.decompress(fetch(s["path"], s)), {"sha256": s["raw_sha256"], "bytes": s["raw_bytes"]})
    tree = json.loads(sources.read_url(f"{sources.API_ROOT}/git/trees/{NATIVE['git_tree']}?recursive=1"))
    if tree.get("truncated") or tree.get("sha") != NATIVE["git_tree"]:
        raise ValueError("Incomplete producer tree")
    blobs = {x["path"]: x["sha"] for x in tree["tree"] if x["type"] == "blob"}

    def by_git(name):
        body = fetch(name)
        if sources.git_blob(body) != blobs[name]:
            raise ValueError("Producer source tree mismatch")
        return body

    by_git("pull/scoring.py")
    p = json.loads(by_git("output/data/weekly-selected-rankings.json"))
    check(by_git("output/data/" + p["path"]), p)
    checks = {
        str(p.relative_to(cache)): digest(p.read_bytes())
        for p in sorted(cache.rglob("*"))
        if p.is_file() and p.name != "graph-sha256.json"
    }
    put(cache / "graph-sha256.json", checks)


def classic(cache, checker, out):
    """Run the owner's independently implemented factor checker with pinned contracting code."""
    cache = private(cache)
    out = private(out)
    checker = Path(checker)
    expected = "1a74571115bac14bdd51e49d86a89605a8b590759c5f0572dc5d6c4dc9c13843"
    if digest(checker.read_bytes()) != expected:
        raise ValueError("Unrecognized independent checker")
    refs = json.loads((cache / "graph-sha256.json").read_bytes())
    ns = runpy.run_path(str(checker))

    def read(_, relative):
        blob = (cache / relative).read_bytes()
        if digest(blob) != refs[relative]:
            raise ValueError("Private input graph hash mismatch")
        return blob

    ns["GitReader"].blob = read
    ns["audit"](cache, BOARD, out)
    report = json.loads((out / "factor_audit_summary.json").read_bytes())
    if report["mismatches"] or not report["matched_current_forecasts"]:
        raise ValueError("Independent current factor parity failed")
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cache", required=True, type=Path)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--fetch", action="store_true")
    cli.add_argument("--checker", type=Path)
    cli.add_argument("--private-out", type=Path)
    args = cli.parse_args()
    if args.fetch:
        collect_graph(args.cache, args.previous)
    if args.checker:
        summary = classic(args.cache, args.checker, args.private_out)
        print(
            "Replayed",
            summary["matched_current_forecasts"],
            "factors;",
            summary["mismatches"],
            "disagreements.",
        )
