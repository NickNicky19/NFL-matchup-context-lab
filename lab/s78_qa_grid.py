"""Source-side exact-rational replay of frozen Section 78 component arrays."""

import argparse
from collections import Counter
import gzip
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from .s77_qa import ROOT, check, packed, unique
from .s78_qa import ReferenceHistory, midband


def rows(path):
    with gzip.open(path, "rt") as source:
        return [json.loads(s) for s in source]


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def close(actual, expected, message):
    ok = (
        np.isnan(actual)
        if expected is None
        else math.isclose(actual, float(expected), rel_tol=1e-11, abs_tol=1e-11)
    )
    check(ok, message)


def run(source, directory):
    meta = json.loads((directory / "pregrade.json").read_text())
    protocol = ROOT / "reports/section78/grid-registration.json"
    lock = json.loads(protocol.read_text())["source"]
    check(digest(protocol) == meta["registration"], "Modified registration")
    check(
        meta["features_sha256"] == digest(directory / "features.npz"),
        "Unbound forecasts",
    )
    check(
        meta["index_sha256"] == digest(directory / "index.ndjson.gz"),
        "Unbound offer roster",
    )
    for name in ("history", "schedule"):
        check(
            digest(source / (name + ".ndjson.gz")) == lock[name],
            "Unbound input history",
        )
    orig = unique(rows(source / "offers.ndjson.gz"), lambda x: x["offer_id"])
    idx = rows(directory / "index.ndjson.gz")
    check(set(unique(idx, lambda x: x["offer_id"])) == set(orig), "Different subjects")
    check(
        all(
            all(orig[o["offer_id"]][key] == value for key, value in o.items())
            for o in idx
        ),
        "Wrong case source terms",
    )
    history = ReferenceHistory(
        rows(source / "history.ndjson.gz"), rows(source / "schedule.ndjson.gz")
    )
    with np.load(directory / "features.npz", allow_pickle=False) as z:
        data = {k: z[k] for k in z}
    check(
        all(data[k].shape == (2, 18, len(idx), 8) for k in ("P", "D", "C")),
        "Wrong law axes or shape",
    )
    tally = Counter()
    for i, o in enumerate(idx):
        checked_sample = int(o["offer_id"][:8], 16) % 97 == 0
        tally["source_cases"] += 1
        tally["fraction_sample_cases"] += int(checked_sample)
        for axis, clock in enumerate(("calendar", "appearance-game")):
            for width in (0, *range(2 + axis, 18)):
                if clock == "calendar" and width >= o["week"]:
                    check(
                        all(
                            np.isnan(data[k][axis, width, i, 0])
                            for k in ("P", "D", "C")
                        ),
                        "Padded incomplete calendar",
                    )
                    check(
                        data["PB"][axis, width, i] == data["DB"][axis, width, i] == -1,
                        "Out-of-range band",
                    )
                    tally["population_unsupported_calendar"] += 1
                if not checked_sample and width:
                    continue
                if width == 0 or checked_sample:
                    people, teams = history.band_reference(
                        o["season"], o["week"], o["role"], o["category"], clock, width
                    )
                    for measure, pop, key, band in (
                        ("band_player_mean", people, (o["gsis"], o["team"]), "PB"),
                        ("band_defense_mean", teams, o["opponent"], "DB"),
                    ):
                        value = pop.get(key)
                        close(data[measure][axis, width, i], value, "Band means differ")
                        check(
                            data[band][axis, width, i] == midband(value, pop.values()),
                            "Different rational band assignment",
                        )
                        tally["exact_band_checks"] += 1
                if not checked_sample:
                    continue
                for k in ("P", "D", "C"):
                    law = None
                    if o["gsis"]:
                        law = (
                            history.personal(o, clock, width)
                            if k == "P"
                            else history.defense(o, clock, width, k == "C")
                        )
                    actual = data[k][axis, width, i]
                    close(
                        actual[0],
                        law.point if law else None,
                        "Different empirical point",
                    )
                    close(actual[1], law.over if law else None, "Different exact mass")
                    if law and law.point is not None:
                        check(
                            tuple(actual[2:7])
                            == (
                                law.known,
                                law.eligible,
                                law.games,
                                law.blocks,
                                law.games,
                            ),
                            "Changed support",
                        )
                    tally["qualified_empirical"] += int(
                        law is not None and law.point is not None
                    )
                    tally["law_rows"] += 1
    return {
        "source": {k: lock[k] for k in ("history", "schedule")},
        "case_terms": meta["index_sha256"],
        "features": meta["features_sha256"],
        "counts": dict(tally),
        "scope": "All exact case identities, inherited all-history bands in both clock planes and unavailable calendar windows. Independently calculated equal-game and individual distributions and bands across every window on offer SHA-256 prefix modulo 97 equal to zero. This forecast check never opens labels. The separate grade replay opens them only after this check passes.",
    }


def score_sample(intake, public):
    """Recompute the asymmetric receptions panel and its nine matchup cells from raw credits."""
    from .s78_qa import outcome_side
    from .s78_qa_mixtures import case_law, mix, side

    def pick(path):
        with gzip.open(path, "rt") as f:
            for line in f:
                r = json.loads(line)
                if (
                    r["edition"],
                    r["category"],
                    r["clock"],
                    r["player_window"],
                    r["defense_window"],
                ) == ("original_preslate", "rec", "appearance-game", 4, 8):
                    return r
        raise ValueError("Missing prespecified diagnostic panel")

    source = json.loads((public / "grid-registration.json").read_bytes())["source"]
    check(digest(intake / "labels.ndjson.gz") == source["labels"], "Unbound labels")
    labs = unique(rows(intake / "labels.ndjson.gz"), lambda r: r["offer_id"])
    history = ReferenceHistory(
        rows(intake / "history.ndjson.gz"), rows(intake / "schedule.ndjson.gz")
    )
    panel = pick(public / "grid-panels.ndjson.gz")
    band = pick(public / "grid-bands.ndjson.gz")
    groups = [[0, 0, 0, 0] for _ in range(10)]
    tally = Counter()
    squared = []
    errors = []
    games = set()
    for o in rows(intake / "offers.ndjson.gz"):
        if (o["edition"], o["category"]) != ("original_preslate", "rec"):
            continue
        label = labs[o["offer_id"]]
        result = outcome_side(label, o["line"])
        tally["eligible"] += 1
        tally["known"] += int(result is not None)
        key = (o["season"], o["week"], o["role"], o["category"], "appearance-game")
        people, _ = history.band_reference(*key, 4)
        _, teams = history.band_reference(*key, 8)
        pb = midband(people.get((o["gsis"], o["team"])), people.values())
        db = midband(teams.get(o["opponent"]), teams.values())
        cell = groups[9 if min(pb, db) < 0 else pb * 3 + db]
        cell[0] += 1
        cell[1] += int(result is not None)
        cell[2] += int(result == "over")
        cell[3] += int(result == "under")
        if not o["gsis"]:
            continue
        p = case_law(history.personal(o, "appearance-game", 4))
        d = case_law(history.defense(o, "appearance-game", 8, True))
        v = mix(p, d, 50)
        if v is None:
            continue
        tally["supported"] += 1
        direction = side(v[1])
        tally["directions"] += int(direction != "abstain")
        if result is None:
            continue
        tally["scored"] += 1
        if direction != "abstain":
            tally["wins" if direction == result else "losses"] += 1
        squared.append((float(v[1]) - (result == "over")) ** 2)
        errors.append(float(v[0]) - label["actual"])
        games.add(o["game"])
    check(
        all(panel[k] == v for k, v in tally.items()),
        "Independent asymmetric grid counts disagree",
    )
    check(
        groups == [row[:4] for row in band["cells"]],
        "Asymmetric nine-cell band classifications disagree",
    )
    check(
        abs(sum(squared) / len(squared) - panel["binary_brier"]) < 6e-10
        and abs(sum(abs(e) for e in errors) / len(errors) - panel["mae"]) < 6e-10
        and len(games) == panel["scored_games"],
        "Independent asymmetric grid scoring differs",
    )
    return dict(
        test="Original receptions P4 appearances, defense 8 completed games",
        counts=dict(tally),
        band_cells=10,
        mean_absolute_error=sum(abs(e) for e in errors) / len(errors),
        binary_brier=sum(squared) / len(squared),
        distinct_games=len(games),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--intake", type=Path, required=True)
    parser.add_argument("--private", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--graded-public", type=Path)
    args = parser.parse_args()
    result = run(args.intake, args.private)
    if args.graded_public:
        result["separate_grade_replay"] = score_sample(args.intake, args.graded_public)
    args.out.write_bytes(packed(result) + b"\n")
    print(result["counts"])
