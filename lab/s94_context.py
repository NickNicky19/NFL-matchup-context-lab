"""Owner-local read-only release collection. No model input is promoted here."""
import argparse
import csv
import gzip
import hashlib
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from .sources import read_url, immutable_write
from .external_monitor import now, utc
from .selection_policy import encoded

NFL = "nflverse/nflverse-data"
FF = "ffverse/ffopportunity"
LOCK = {
    "nextgen_stats": (NFL, 58152931, ["ngs_" + k + ".csv.gz" for k in ("rushing", "passing", "receiving")]),
    "pfr_advstats": (NFL, 58152981, ["advstats_week_" + k + "_2026.csv.gz" for k in ("pass", "rush", "rec", "def")]),
    "ftn_charting": (NFL, 119740650, ["ftn_charting_2026.csv"]),
    "depth_charts": (NFL, 58152948, ["depth_charts_2026.csv.gz"]),
    "injuries": (NFL, 58152949, ["injuries_2026.csv.gz"]),
    "pbp_participation": (NFL, 71636554, ["pbp_participation_2026.csv.gz"]),
    "v1.0.0-data": (FF, 56738948, ["ep_weekly_2026.csv"]),
}


def validate(asset, data, at):
    if not data or len(data) != asset["size"] or utc(asset["updated_at"]) > utc(at):
        raise ValueError("Size or source clock")
    sha = hashlib.sha256(data).hexdigest()
    if asset.get("digest") != "sha256:" + sha:
        raise ValueError("Missing or inconsistent release digest")
    f = io.BytesIO(data)
    if asset["name"].endswith(".gz"):
        f = gzip.GzipFile(fileobj=f)
    with io.TextIOWrapper(f, encoding="utf-8-sig") as handle:
        fields = next(csv.reader(handle))
        if not fields or len(set(fields)) != len(fields):
            raise ValueError("Header")
    return sha


def inspect(tag, dest, get=read_url):
    repo, release, names = LOCK[tag]
    result = dict(start=now(), tag=tag, repo=repo, release=release, sources=[], pages=[])
    try:
        records = {}
        for page in range(1, 11):
            url = f"https://api.github.com/repos/{repo}/releases/{release}/assets?per_page=100&page={page}"
            raw = get(url, 2**21)
            items = json.loads(raw)
            if not isinstance(items, list) or (not items and page == 1):
                raise ValueError("Empty catalog")
            immutable_write(dest / f"{tag}-{page}.json.gz", gzip.compress(raw, mtime=0))
            result["pages"].append(hashlib.sha256(raw).hexdigest())
            for a in items:
                if a["name"] in records:
                    raise ValueError("Repeated asset")
                records[a["name"]] = a
            if len(items) < 100:
                break
        else:
            raise ValueError("Incomplete catalog")
        result["catalog_count"] = len(records)
        result["seasonal_assets"] = sorted(n for n in records if "2026" in n)
        for name in names:
            r = dict(name=name, start=now())
            result["sources"].append(r)
            if name not in records:
                r["status"] = "absent"
                continue
            a = records[name]
            url = f"https://github.com/{repo}/releases/download/{tag}/{name}"
            if a["browser_download_url"] != url or a["size"] > 32 * 2**20:
                raise ValueError("Asset identity or size")
            r.update(asset=a["id"], source=url, updated=a["updated_at"], size=a["size"])
            try:
                body = get(url, a["size"])
                r["observed"] = now()
                sha = validate(a, body, r["observed"])
                immutable_write(dest / name, body)
                r.update(status="verified", sha256=sha)
            except Exception as e:
                r.update(status=type(e).__name__, code=getattr(e, "code", None))
    except Exception as e:
        result.update(failure=type(e).__name__, code=getattr(e, "code", None))
    result["end"] = now()
    immutable_write(dest / (tag + ".json"), encoded(result))
    return result


def collect(dest):
    dest = dest.resolve()
    if dest.is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("Private destination required")
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    with ThreadPoolExecutor(3) as workers:
        rows = list(workers.map(lambda tag: inspect(tag, dest), LOCK))
    immutable_write(dest / "catalog.json", encoded(rows))
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("new_private_directory", type=Path)
    for z in collect(ap.parse_args().new_private_directory):
        print(z["tag"], z.get("failure"), [(s["name"], s["status"], s.get("code")) for s in z["sources"]])
