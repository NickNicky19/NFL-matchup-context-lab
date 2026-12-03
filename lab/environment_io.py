"""Byte-verified inputs for the retained environmental and workload studies."""
from __future__ import annotations

import base64
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from .sources import read_url

REGISTRY = Path(__file__).resolve().parents[1] / "registry/environment-sources.json"
USER_AGENT = "NFL Matchup Context Lab (https://github.com/NickNicky19/NFL-matchup-context-lab)"
SITE_REV = "6894e30222fd6523c31a4bcc726deadd91375fb3"
SUCCESSOR = "bef89b8c8ebab5c6d059b23de681014af7921160"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def get(url):
    parsed = urlsplit(url)
    if (parsed.scheme, parsed.netloc) == ("https", "api.github.com"):
        return read_url(url, maximum=32 * 1024 * 1024)
    with urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=35) as response:
        data = response.read(32 * 1024 * 1024 + 1)
        if len(data) > 32 * 1024 * 1024:
            raise ValueError("Source exceeded size limit")
        return data


def sealed(path, data):
    """Atomically install bytes once. Concurrent equal writes are harmless."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
            try:
                os.link(temp, path)
            except FileExistsError:
                if sha(path.read_bytes()) != sha(data):
                    raise ValueError(f"Immutable source collision at {path.name}")
        finally:
            temp.unlink(missing_ok=True)


def verify(data, spec):
    if len(data) != spec["bytes"] or sha(data) != spec["sha256"]:
        raise ValueError("Source length or SHA-256 differs from the lock")
    blob = spec.get("git_blob")
    if blob:
        header = f"blob {len(data)}".encode() + b"\0"
        if hashlib.sha1(header + data).hexdigest() != blob:
            raise ValueError("Git blob mismatch")
    return data


def obtain(path, spec, fetch=False):
    """A changed release is rejected even if the public download URL is unchanged."""
    if path.is_file():
        return verify(path.read_bytes(), spec)
    if not fetch:
        raise FileNotFoundError(f"Missing {path.name}. Supply the locked bytes or request --fetch.")
    raw = get(spec.get("source_url") or spec["url"])
    if "/git/blobs/" in (spec.get("source_url") or spec["url"]):
        envelope = json.loads(raw)
        if envelope["encoding"] != "base64":
            raise ValueError("Expected base64 Git blob")
        raw = base64.b64decode(envelope["content"])
    verify(raw, spec)
    sealed(path, raw)
    sealed(path.with_name(path.name + ".receipt.json"), encoded({
        "collected_at": timestamp(), "sha256": sha(raw), "bytes": len(raw)
    }))
    return raw


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def rows(raw, compressed=False):
    if compressed:
        raw = gzip.decompress(raw)
    return csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))


def num(value):
    if value in (None, "", "NA"):
        return None
    value = float(value)
    if not value.is_integer():
        raise ValueError(f"Integer expected, found {value}")
    return int(value)
