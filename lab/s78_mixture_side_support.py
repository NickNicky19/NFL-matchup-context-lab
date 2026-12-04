"""Secondary statistical comparison restricted to two source-reported side multipliers."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from .s77_windows import ROOT, digest, encode, gz_records, put
from .s78_mixtures import (
    CAPACITIES,
    CATEGORY,
    NEUTRAL,
    POINT_ARMS,
    WEIGHTS,
    Cube,
    law_id,
    offer_rows,
    unique_order,
)
from .s78_mixture_exact import AMEND_REV, LEDGER, apply_scores
from .s78_mixture_scores import Outcomes, metrics, selection_counts, ratio


REG = ROOT / "reports/section78/mixtures-side-support-registration.json"
REG_SHA = "895bca478b5a51bf2a6801f0b09ec90db822ac14cf860341eb7b608af50ef910"
METHODS = tuple([law_id("all", w) for w in WEIGHTS] + [NEUTRAL, *POINT_ARMS])


def side_support(rows, expected):
    ids = sorted(r["case_id"] for r in rows if r["price_type"] == "Source multiplier")
    if len(ids) != len(set(ids)) or hashlib.sha256(encode(ids)).hexdigest() != expected:
        raise ValueError(
            "source side population differs from independently checked original option fields"
        )
    allowed = set(ids)
    return np.array([r["case_id"] in allowed for r in rows])


def freeze_subset(c, mask, out):
    def records():
        valid = c.masks()
        for name, source_mask, week, side, pool in c.pools():
            if name not in METHODS or source_mask != "own":
                continue
            for scope in ("source-multipliers", "source-common"):
                eligible = (
                    mask
                    if scope == "source-multipliers"
                    else mask & valid["common-all"]
                )
                ids = unique_order((i for i in pool if eligible[i]), c.offers, 20)
                yield dict(
                    method=name,
                    mask=scope,
                    week=week,
                    side=side,
                    members=[c.offers[i].cid for i in ids],
                )

    put(out, records(), immutable=True)


def run(archive, private, public):
    protocol = json.loads(REG.read_bytes())
    reg_sha = digest(REG)
    if reg_sha != REG_SHA:
        raise ValueError("source-side sensitivity registration changed")
    receipt = json.loads((private / "freeze.json").read_bytes())
    if receipt.get("amendment_revision") != AMEND_REV:
        raise ValueError("source-side filtering requires amended rational ranking")
    path = private / "forecasts.ndjson.gz"
    if (
        digest(path) != receipt["files"][path.name]
        or digest(private / LEDGER) != receipt["exact_score_ledger"]
    ):
        raise ValueError("invalid original forecast or rational mass binding")
    c = Cube(*offer_rows(archive))
    eligible = side_support(c.rows, protocol["qualified_sorted_id_sha256"])
    c.read_frozen(path)
    apply_scores(c, private / LEDGER)
    rank_path = private / "source-side-ranks.ndjson.gz"
    freeze_subset(c, eligible, rank_path)
    # This is the first outcome read; every membership in the source-side subset now has fixed bytes.
    y = Outcomes(c, archive)
    masks = {
        "source-multipliers": eligible,
        "source-common": eligible & c.masks()["common-all"],
    }
    panels = []
    for name in METHODS:
        for scope, mask in masks.items():
            for cat in CATEGORY:
                ids = np.flatnonzero(mask if cat == "all" else mask & (c.cat == cat))
                for side in ("mixed", "under", "over"):
                    panels.append(
                        dict(
                            mask=scope,
                            method=name,
                            category=cat,
                            side=side,
                            **metrics(c, y, c.model_index[name], ids, side, cat),
                        )
                    )
    ranks = []
    for row in gz_records(rank_path):
        name = row["method"]
        j = c.model_index[name]
        for k in CAPACITIES:
            ids = [c.by_id[s] for s in row["members"][:k]]
            s = selection_counts(ids, c, y, j)
            ranks.append(
                dict(
                    method=name,
                    mask=row["mask"],
                    week=row["week"],
                    side=row["side"],
                    capacity=k,
                    **s,
                    unfilled=k - s["selected"],
                    full=int(s["selected"] == k),
                    all_hit=int(s["wins"] == k),
                    games=len(set(c.game[ids])),
                    players=len(set(c.person[ids])),
                    accuracy=ratio(s["wins"], s["wins"] + s["losses"]),
                )
            )
    result = dict(
        registration=reg_sha,
        raw_source=protocol["original_sha256"],
        portable_source=protocol["portable_sha256"],
        sorted_eligible_ids=protocol["qualified_sorted_id_sha256"],
        forecast_ledger=receipt["files"][path.name],
        owner_rank_ledger=digest(rank_path),
        scope="Source-reported both-side multipliers. Original price timestamps, native option IDs, standing venue action and payouts are unverified. The full original-Website selection orders in the parent release are unchanged.",
        offers=len(c.rows),
        supported={k: int(mask.sum()) for k, mask in masks.items()},
        by_week={
            k: [
                dict(week=int(w), eligible=int(np.sum(mask & (c.week == w))))
                for w in np.unique(c.week)
            ]
            for k, mask in masks.items()
        },
        ordinary=panels,
        weekly_ranks=ranks,
    )
    (public / "mixtures-side-support.json").write_bytes(encode(result))
    return {k: v for k, v in result.items() if k not in ("ordinary", "weekly_ranks")}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("archive", "private", "public"):
        cli.add_argument("--" + key, type=Path, required=True)
    a = cli.parse_args()
    print(json.dumps(run(a.archive, a.private, a.public), sort_keys=True))


if __name__ == "__main__":
    main()
