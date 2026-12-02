"""Fetch/read immutable public study inputs. Cache raw inputs outside the public repo."""
import argparse
import base64
import hashlib
import http.client
import json
from pathlib import Path
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "registry/factors-inputs.json"
BOARD_REF = "6894e30222fd6523c31a4bcc726deadd91375fb3"
PANEL_REF = "84e165b1ee2ccb422a53f3a0354c12850376ccaa"
REVIEW_REF = "0cca3ab3b330489fba671c765f330d7e541c4738"


def validated(body, record):
    git = hashlib.sha1(b"blob " + str(len(body)).encode() + b"\0" + body).hexdigest()
    if (len(body) != record["bytes"] or git != record["blob"]
            or hashlib.sha256(body).hexdigest() != record["sha256"]):
        raise ValueError(f"source hash/size mismatch: {record['path']}")
    return body


class Inputs:
    def __init__(self, cache):
        self.cache = Path(cache)
        self.records = json.loads(LOCK.read_text())["inputs"]

    def record(self, revision, filename):
        records = [r for r in self.records if r["commit"] == revision and Path(r["path"]).name == filename]
        if len(records) != 1:
            raise ValueError(f"ambiguous input: {filename}")
        return records[0]

    def path(self, r):
        return self.cache / r["commit"] / r["path"]

    def read(self, revision, filename):
        r = self.record(revision, filename)
        return json.loads(validated(self.path(r).read_bytes(), r))

    def fetch(self):
        if self.cache.resolve().is_relative_to(ROOT):
            raise ValueError("store raw source bytes outside the public checkout")
        for r in self.records:
            path = self.path(r)
            if path.exists():
                validated(path.read_bytes(), r)
                continue
            repo = "NickNicky19/" + r["repo"]
            raw = f"https://raw.githubusercontent.com/{repo}/{r['commit']}/{r['path']}"
            api = f"https://api.github.com/repos/{repo}/git/blobs/{r['blob']}"
            for attempt in range(4):
                try:
                    blob_api = attempt % 2 == 1
                    with urlopen(api if blob_api else raw, timeout=60) as response:
                        body = response.read()
                    if blob_api:
                        body = base64.b64decode(json.loads(body)["content"])
                    validated(body, r)
                    break
                except (HTTPError, URLError, TimeoutError, http.client.IncompleteRead, ValueError):
                    if attempt == 3:
                        raise
                    time.sleep(2 ** attempt)
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
                tmp.write(body)
            Path(tmp.name).replace(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    Inputs(parser.parse_args().cache).fetch()
