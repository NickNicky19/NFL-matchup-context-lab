"""Matched exploratory contrasts between two already frozen grid configurations."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from . import s77_windows as w
from .s78_grid import CLOCKS, REGISTRATION, designs
from .s78_grid_score import paired


def contrasts(intake, owner, out):
    receipt = json.loads((owner / "pregrade.json").read_text())
    if (
        w.digest(owner / "features.npz") != receipt["features_sha256"]
        or w.digest(owner / "index.ndjson.gz") != receipt["index_sha256"]
        or w.digest(intake / "labels.ndjson.gz")
        != json.loads(REGISTRATION.read_text())["source"]["labels"]
    ):
        raise ValueError("Changed grid input")
    offers = list(w.gz_records(owner / "index.ndjson.gz"))
    labels = list(w.gz_records(intake / "labels.ndjson.gz"))
    index = {o["offer_id"]: o for o in labels}
    if len(index) != len(labels) or {r["offer_id"] for r in offers} != set(index):
        raise ValueError("Grading identities differ")
    y = np.array(
        [
            index[o["offer_id"]]["actual"]
            if index[o["offer_id"]]["offensive_appearance"]
            and w.number(index[o["offer_id"]]["actual"])
            else np.nan
            for o in offers
        ]
    )
    lines = np.array([r["line"] for r in offers])
    games = np.array([r["game"] for r in offers])
    weeks = np.array([r["week"] for r in offers])
    players = np.array([r["gsis"] or "" for r in offers])
    ed = np.array([r["edition"] for r in offers])
    cats = np.array([r["category"] for r in offers])
    with np.load(owner / "features.npz", allow_pickle=False) as stored:
        personal, comparable = stored["P"][..., :2], stored["C"][..., :2]

    def rows():
        for e in sorted(set(ed)):
            for cat in w.CATS:
                sel = np.flatnonzero((ed == e) & (cats == cat))
                actual, line = y[sel], lines[sel]
                for axis, clock in enumerate(CLOCKS):
                    grid = designs(clock)
                    supported = set(grid)
                    p, c = (
                        np.take(personal[axis], sel, axis=1),
                        np.take(comparable[axis], sel, axis=1),
                    )
                    for pn, dn in grid:
                        ref = {}
                        if pn != dn:
                            ref["exchange_player_and_defense_lengths"] = (dn, pn)
                        if pn > 2 and (pn - 1, dn) in supported:
                            ref["one_fewer_player_unit"] = (pn - 1, dn)
                        if dn > 2 and (pn, dn - 1) in supported:
                            ref["one_fewer_defense_unit"] = (pn, dn - 1)
                        if pn and (0, dn) in supported:
                            ref["all_player_same_defense"] = (0, dn)
                        if dn and (pn, 0) in supported:
                            ref["same_player_all_defense"] = (pn, 0)
                        a = (p[pn] + c[dn]) * 0.5
                        for k, (rp, rd) in ref.items():
                            b = (p[rp] + c[rd]) * 0.5
                            comp, m = paired(
                                actual, line, a[:, 0], a[:, 1], b[:, 0], b[:, 1]
                            )
                            yield dict(
                                edition=e,
                                category=cat,
                                clock=clock,
                                player_window=pn or "all",
                                defense_window=dn or "all",
                                baseline_player_window=rp or "all",
                                baseline_defense_window=rd or "all",
                                comparison=k,
                                games=len(np.unique(games[sel][m])),
                                players=len(np.unique(players[sel][m])),
                                weeks=sorted(np.unique(weeks[sel][m]).tolist()),
                                **comp,
                            )

    count = 0

    def counted():
        nonlocal count
        for r in rows():
            count += 1
            yield r

    w.put(out, counted())
    return {
        "rows": count,
        "sha256": w.digest(out),
        "qualification": "Exploratory matched comparison of registered grid cells. Symmetric and adjacent reporting was added after primary score readback. No new forecast was trained or selected.",
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("intake", "private", "public"):
        cli.add_argument("--" + key, type=Path, required=True)
    args = cli.parse_args()
    r = contrasts(args.intake, args.private, args.public / "grid-pairs.ndjson.gz")
    (args.public / "grid-pairs-source.json").write_bytes(w.encode(r))
