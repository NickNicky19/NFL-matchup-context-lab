"""Score the two original forecasts on the same eligible keys for every primary comparison."""

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path

from . import expanded_controls as model


def common(path):
    book = model.Book()
    h = sha256()
    for line in gzip.open(path, "rb"):
        h.update(line)
        r = json.loads(line)
        if r["target"] not in model.PRIMARY or r["period"] != "GAME":
            continue
        a, b, _ = model.PRIMARY[r["target"]]
        forecasts = r["forecasts"]
        admitted = {k: forecasts[k] for k in (a, b)} if forecasts.get(a) and forecasts.get(b) else {}
        book.update(dict(r, forecasts=admitted))
    primary = json.loads((model.ROOT / "reports/audit4/expanded-results.json").read_bytes())
    if h.hexdigest() != primary["case_ndjson_sha256"]:
        raise ValueError("Historical forecast/label case digest differs")
    scores = book.export()["scores"]
    by = {(x["season"], x["target"], x["model"]): x for x in scores}
    rows = []
    for p in primary["paired"]:
        if p["family"] != "eight primary":
            continue
        key = (p["season"], p["target"])
        a, b = (by[key + (p[k],)] for k in ("challenger", "baseline"))
        m = p["metric"]
        if (
            a["scored"] != p["matched"]
            or b["scored"] != p["matched"]
            or abs(a[m] - b[m] - p["delta"]) > 1e-10
        ):
            raise ValueError("Paired baseline and candidate scores fail original signed difference")
        rows.append(dict(p, challenger_matched=a, baseline_matched=b))
    return dict(
        schema="expanded-common-sample-scores/1",
        registration=primary["registration"],
        case_ndjson_sha256=h.hexdigest(),
        eligible_definition="Matched-forecast availability requires both arms. An available final label is additionally required to score.",
        comparisons=rows,
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cases", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    result = common(args.cases)
    model.dump(args.out, result)
    print(len(result["comparisons"]))
