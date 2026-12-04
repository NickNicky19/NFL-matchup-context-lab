"""Evaluate each genuinely frozen weekly grid against authenticated case-matched final statistics."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

import numpy as np

from . import s77_grade, s77_windows as history, s78_grid as grid
from . import s78_grid_score as scores
from . import s77_owner_refresh as github
from .evaluate import instant
from .s78_forward import private, verified_issue
from .s78_forward_grade import authenticate_documents, run as update_primary
from .selection_policy import digest, encoded
from .sources import immutable_write, git_blob


def grid_origin(private_dir, public_path, witness_path, parent):
    raw = public_path.read_bytes()
    issue = json.loads(raw)
    w = json.loads(witness_path.read_bytes())
    if (issue["season"], issue["week"]) == (2026, 13):
        s77_grade.pinned(
            public_path,
            "b9f2d8a3e3a7297ec49bef33a71e0329244adff1f8624ee1816bb800c94c6305",
        )
        s77_grade.pinned(
            witness_path,
            "9711a850b49cd3ce74fc35160224e56f42ee3bad03098d64fdcdf800e88b86b1",
        )
    else:
        base = f"releases/section78/forward/{issue['season']}/w{issue['week']:02d}/"
        ref, _ = github.fetch(github.API + "/git/ref/heads/main", maximum=100_000)
        wb, _ = github.get_file(
            base + "grid-witness.json", json.loads(ref)["object"]["sha"], github.fetch
        )
        ib, _ = github.get_file(base + "grid-issue.json", w["commit"], github.fetch)
        if (
            wb != witness_path.read_bytes()
            or ib != raw
            or w["path"] != base + "grid-issue.json"
        ):
            raise ValueError(
                "Weekly exploratory witness or issue no longer matches its canonical commit"
            )
    packet = json.loads(
        gzip.decompress((private(private_dir) / "packet.json.gz").read_bytes())
    )
    if (
        s77_grade.hashed(raw) != w["public_sha256"]
        or git_blob(raw) != w["blob"]
        or digest(packet) != issue["private_packet_sha256"]
        or history.digest(private_dir / "features.npz") != issue["features_sha256"]
        or w["feature_array_sha256"] != issue["features_sha256"]
        or w["private_packet_sha256"] != digest(packet)
        or issue["parent_issue_sha256"] != digest(parent)
        or digest(packet["ordered_offer_ids"]) != parent["case_identity_sha256"]
        or issue["case_identity_sha256"] != parent["case_identity_sha256"]
        or w["ordered_case_sha256"] != issue["case_identity_sha256"]
        or not instant(issue["issued_at"])
        <= instant(w["observed_at"])
        < instant(parent["cohort_first_kickoff"])
    ):
        raise ValueError(
            "Exploratory grid array, issue timing or original subjects changed"
        )
    return issue, w


def evaluations(cases, features, labels):
    if [r["offer_id"] for r in labels] != [r["offer_id"] for r in cases]:
        raise ValueError("Statistical labels are not in original offer order")
    target = np.array(
        [
            float(r["actual"]) if r["state"] in ("over", "under") else np.nan
            for r in labels
        ]
    )
    line = np.array([c["line"] for c in cases])
    cat = np.array([c["category"] for c in cases])
    states = np.array([r["state"] for r in labels])
    raw = np.array(
        [r["methods"]["raw"]["point"] if r["methods"]["raw"] else np.nan for r in cases]
    )
    games = np.array([r["game"] for r in cases])
    results = []
    for axis, clock in enumerate(grid.CLOCKS):
        for pi, di in grid.designs(clock):
            p = features["P"][axis, pi]
            for family in ("C", "D"):
                d = features[family][axis, di]
                point = (p[:, 0] + d[:, 0]) * 0.5
                prob = (p[:, 1] + d[:, 1]) * 0.5
                for cat_name in ("ALL", *history.CATS):
                    m = (
                        np.ones(len(cases), bool)
                        if cat_name == "ALL"
                        else cat == cat_name
                    )
                    row = dict(
                        clock=clock,
                        player_length=pi,
                        defense_length=di,
                        category=cat_name,
                        defense_family=family,
                    )
                    # Preserve empty designs; do not spend CPU scoring empty arrays.
                    n = int(np.sum(m))
                    sel = m & np.isfinite(target) & np.isfinite(prob)
                    stats = scores.numeric_metrics(
                        target[m], point[m], prob[m], line[m]
                    )
                    vs, _ = scores.paired(
                        target[m], line[m], point[m], prob[m], p[m, 0], p[m, 1]
                    )
                    provider, _ = scores.paired(
                        target[m], line[m], point[m], prob[m], raw[m]
                    )
                    delta = (prob[sel] - (target[sel] > line[sel])) ** 2 - (
                        p[sel, 1] - (target[sel] > line[sel])
                    ) ** 2
                    # One week at a time. Cluster intervals are secondary for the predeclared nine equal/all reference cells;
                    # no inferential promotion across this broad exploratory decision grid.
                    ci = (
                        scores.cluster_interval(delta, games[sel], 3)
                        if cat_name == "ALL"
                        and pi == di
                        and pi in (4, 8, 0)
                        and family == "C"
                        else None
                    )
                    results.append(
                        row
                        | stats
                        | dict(
                            eligible=n,
                            statistical_dnps=int(np.sum(m & (states == "dnp"))),
                            unknown=int(np.sum(m & (states == "unresolved"))),
                            support_games=int(len(set(games[sel]))),
                            vs_player=vs,
                            vs_raw=provider,
                            paired_game_interval=ci,
                            week_interval=None,
                        )
                    )
    return results


def run(
    primary_body,
    primary_public,
    primary_witness,
    private_grid,
    public_grid,
    grid_witness,
    ledger,
    output,
    *,
    live,
):
    private(ledger)
    authenticate_documents(primary_public, primary_witness)
    packet, pub, _ = verified_issue(primary_body, primary_public, primary_witness)
    issue, w = grid_origin(private_grid, public_grid, grid_witness, pub)
    if live:
        parent_grade = update_primary(
            primary_body, primary_public, primary_witness, ledger
        )
    else:
        p = ledger / "grades"
        with s77_grade.locked_folder(p):
            _, parent_grade, pending = s77_grade.reopen(
                p, issue_sha=digest(pub), input_sha=pub["private_packet_sha256"]
            )
        if not parent_grade or pending:
            raise ValueError("Incomplete primary grade ledger")
    if parent_grade["known"] and instant(parent_grade["observed_at"]) < instant(
        w["observed_at"]
    ):
        raise ValueError(
            "Postgame source observation precedes the registered forecast witness"
        )
    label_bytes = gzip.decompress(
        (ledger / "labels" / (parent_grade["labels_sha256"] + ".json.gz")).read_bytes()
    )
    if s77_grade.hashed(label_bytes) != parent_grade["labels_sha256"]:
        raise ValueError("Private grading records changed")
    labels = json.loads(label_bytes)
    with np.load(private_grid / "features.npz", allow_pickle=False) as handle:
        allrows = evaluations(packet["cases"], dict(handle), labels)
    raw = gzip.compress(b"".join(encoded(r) for r in allrows), mtime=0)
    s_hash = s77_grade.hashed(raw)
    dest = output / "panels" / (s_hash + ".ndjson.gz")
    immutable_write(dest, raw)
    at = max((parent_grade["observed_at"], w["observed_at"]), key=instant)
    result = dict(
        schema="s78-exploratory-grid-grade/1",
        forecast_issue_sha256=digest(issue),
        grade_input_sha256=issue["features_sha256"],
        source_revision=parent_grade["source_revision"],
        observed_at=at,
        last_actual_outcome_collection=parent_grade["observed_at"],
        original_grid_pregame_witness=w["observed_at"],
        source_assets=parent_grade["source_assets"],
        known_case_commitments=parent_grade["known_case_commitments"],
        qualified_final_games=parent_grade["qualified_final_games"],
        eligible=pub["case_count"],
        known=parent_grade["known"],
        outcome_mask=dict(Counter(r["state"] for r in labels)),
        parent_grade_sha256=digest(parent_grade),
        source_final_games=parent_grade["source_final_games"],
        panels_sha256=s_hash,
        panels=len(allrows),
        designs=issue["designs"],
        venue_settlements_verified=0,
        qualification="Weekly exploratory numerical and statistical threshold evaluation. Zero observed finals or a single week cannot identify a best window.",
    )
    return s77_grade.persist(
        output / "receipts",
        result,
        issue_sha=digest(issue),
        input_sha=issue["features_sha256"],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for v in (
        "primary_private",
        "primary_public",
        "primary_witness",
        "private_grid",
        "public_grid",
        "grid_witness",
        "primary_ledger",
        "output",
    ):
        p.add_argument(v, type=Path)
    p.add_argument("--live", action="store_true")
    a = p.parse_args()
    r = run(
        a.primary_private,
        a.primary_public,
        a.primary_witness,
        a.private_grid,
        a.public_grid,
        a.grid_witness,
        a.primary_ledger,
        a.output,
        live=a.live,
    )
    print(
        json.dumps(
            {
                k: r[k]
                for k in (
                    "eligible",
                    "known",
                    "panels",
                    "panels_sha256",
                    "source_revision",
                )
            }
        )
    )
