"""Fetch immutable public Website artifacts; retain restricted input bytes in a private cache."""
from __future__ import annotations

import argparse
import concurrent.futures
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import urlsplit

REPO = "NickNicky19/nicks-expert-nfl-picks"
PIN = "6894e30222fd6523c31a4bcc726deadd91375fb3"
BOARD_BLOB = "58414b695b8937d78ff6dcf582da21b23889bb3f"
BOARD_PATH = "output/data/week.json"
RAW_ROOT = f"https://raw.githubusercontent.com/{REPO}"
API_ROOT = f"https://api.github.com/repos/{REPO}"


def immutable_revision(value):
    if not re.fullmatch(r"[0-9a-f]{40}", value):
        raise ValueError("An immutable 40-digit commit SHA is required")
    return value


def selected(path):
    return path in {BOARD_PATH, "output/data/teams.json", "output/data/meta.json", "README.md"} or re.fullmatch(
        r"output/data/(weeks|archive)/[0-9]{4}_w[0-9]{2}\.json", path
    )


def read_url(url, maximum=64 * 1024 * 1024):
    request = Request(url, headers={"User-Agent": "NFL-Matchup-Context-Lab/1"})
    if urlsplit(url).netloc == 'api.github.com' and urlsplit(url).scheme == 'https' and os.environ.get('GITHUB_TOKEN'):
        request.add_unredirected_header('Authorization','Bearer '+os.environ['GITHUB_TOKEN'])
    for attempt in range(4):
        try:
            with urlopen(request, timeout=90) as response:
                payload = response.read(maximum + 1)
            break
        except HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 3:
                raise
            retry = exc.headers.get("Retry-After", "")
            if retry.isdecimal() and int(retry) > 120:
                raise
            time.sleep(int(retry) if retry.isdecimal() else 2 ** attempt)
        except URLError:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)
    if len(payload) > maximum:
        raise ValueError(f"Input exceeds byte limit: {url}")
    return payload


def git_blob(payload):
    header = f"blob {len(payload)}\0".encode()
    return hashlib.sha1(header + payload).hexdigest()


def immutable_write(path, data):
    """Publish a complete cache entry only if the name is still free."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        out.write(data)
    try:
        try:
            os.link(tmp, path)
        except FileExistsError:
            if path.read_bytes() != data:
                raise ValueError(f"Conflicting content at immutable path {path}")
    finally:
        tmp.unlink()


def checked_payload(root, path, expected):
    target = root / path
    if not target.is_file():
        raise FileNotFoundError(target)
    data = target.read_bytes()
    if git_blob(data) != expected:
        raise ValueError(f"Git blob mismatch for {path}")
    return data


def collect(cache, revision):
    revision = immutable_revision(revision)
    cache = Path(cache)
    if cache.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("Store raw provider artifacts outside the public repository")
    root = cache / revision
    commit_file = root / "commit.json"
    if not commit_file.exists():
        commit = json.loads(read_url(f"{API_ROOT}/git/commits/{revision}"))
        if commit.get("sha") != revision or not commit.get("tree", {}).get("sha"):
            raise ValueError("Unexpected upstream commit")
        # Keep only revision metadata needed to reproduce this research input.
        identity = {"revision": revision, "tree": commit["tree"]["sha"], "committed_at": commit["committer"]["date"]}
        immutable_write(commit_file, json.dumps(identity, sort_keys=True).encode() + b"\n")
    identity = json.loads(commit_file.read_bytes())
    tree_file = root / f"tree-{identity['tree']}.json"
    if not tree_file.exists():
        data = read_url(f"{API_ROOT}/git/trees/{identity['tree']}?recursive=1")
        tree = json.loads(data)
        if tree.get("truncated") or not tree.get("tree"):
            raise ValueError("Incomplete upstream tree")
        immutable_write(tree_file, data)
    tree = json.loads(tree_file.read_bytes())
    if identity["revision"] != revision or tree.get("sha") != identity["tree"]:
        raise ValueError("Tree does not belong to requested commit")
    entries = {i["path"]: i["sha"] for i in tree["tree"] if i["type"] == "blob" and selected(i["path"])}
    if BOARD_PATH not in entries or tree.get("truncated"):
        raise ValueError("Required board or complete tree unavailable")
    if revision == PIN and entries[BOARD_PATH] != BOARD_BLOB:
        raise ValueError("Pinned board identity mismatch")

    def fetch(path):
        target = root / path
        if not target.exists():
            data = read_url(f"{RAW_ROOT}/{revision}/{path}")
            if git_blob(data) != entries[path]:
                raise ValueError(f"Downloaded Git blob mismatch for {path}")
            observed = datetime.now(timezone.utc).isoformat()
            immutable_write(target, data)
            capture_dir = root / "capture"
            capture_dir.mkdir(exist_ok=True)
            # The first completed acquisition has an observation clock. An older
            # cache without this sidecar retains its unknown collection time.
            receipt = {"path":path,"git_blob":entries[path],"collected_at":observed}
            with tempfile.NamedTemporaryFile(dir=capture_dir, delete=False) as stream:
                stamp = Path(stream.name)
                stream.write(json.dumps(receipt,sort_keys=True).encode())
            try:
                try:
                    os.link(stamp,capture_dir/(hashlib.sha256(path.encode()).hexdigest()+".json"))
                except FileExistsError:
                    pass
            finally:
                stamp.unlink()
        data = checked_payload(root, path, entries[path])
        return {"path": path, "git_blob": entries[path], "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as workers:
        records = list(workers.map(fetch, sorted(entries)))
    manifest = {"source_repository": REPO, "revision": revision, "git_tree": tree["sha"], "files": records}
    immutable_write(root / "sources.json", json.dumps(manifest, indent=2).encode() + b"\n")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--revision", required=True, type=immutable_revision)
    args = parser.parse_args()
    manifest = collect(args.cache, args.revision)
    print(f"Verified {len(manifest['files'])} immutable files at {args.revision}")
