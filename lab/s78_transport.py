"""Issue the historical unsmoothed player/expected-peer law at already witnessed terms."""

from __future__ import annotations

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from . import s77_windows as history
from . import s78_forward as forward
from .evaluate import instant
from .s78_mixtures import CAPACITIES, DIMS, interior, law_values
from .selection_policy import digest, encoded
from .sources import immutable_write

REPORT = forward.REPORT
REG = REPORT / "transport-registration.json"
REG_SHA = "26f13714ad426530950e9d6749588f753dd1c97c302f04b9b8e8df1bc670c7eb"
REG_COMMIT = "f72f8072067e342b0376a3e4c1e904bddeb90faf"
ARMS = ("player", "p75d25")


def forecast(row, timeline):
    s, week, athlete, role, cat, cut = (
        row[k] for k in ("season", "week", "gsis", "role", "category", "line")
    )
    p = timeline.player(s, week, athlete, role, cat, "c", 0)
    expected = timeline.target_work(s, week, athlete, role)
    d = timeline.defense(
        s, week, row["opponent"], role, cat, "c", 0, expected, "expected"
    )
    a, b = p.at(cut), d.at(cut)
    models = {
        arm: dict(
            zip(
                (*DIMS, "side", "score"),
                law_values(interior(a, b, weight)),
                strict=True,
            )
        )
        for arm, weight in zip(ARMS, (100, 75), strict=True)
    }
    return dict(
        offer_id=row["offer_id"],
        gsis=athlete,
        game=row["game"],
        category=cat,
        player_support=history.support(p),
        defense_support=history.support(d),
        methods=models,
    )


def orders(rows):
    output = []
    for arm in ARMS:
        for side in ("over", "under", "mixed"):
            eligible = [
                r
                for r in rows
                if r["methods"][arm]["side"] in ("over", "under")
                and (side == "mixed" or r["methods"][arm]["side"] == side)
            ]
            ranked = sorted(
                eligible, key=lambda r: (-r["methods"][arm]["score"], r["offer_id"])
            )
            first = {}
            for r in ranked:
                first.setdefault(r["gsis"], r["offer_id"])
            for k in CAPACITIES:
                output.append(
                    dict(
                        arm=arm, side=side, capacity=k, ordered=list(first.values())[:k]
                    )
                )
    return output


def issue(intake, source_dir, private_path, public_path):
    if history.digest(REG) != REG_SHA:
        raise ValueError("Changed prospective transport registration")
    parent, parent_pub, witness = forward.verified_issue(
        source_dir / "issued.json.gz",
        REPORT / "forward-issue.json",
        REPORT / "forward-witness.json",
    )
    when = forward.now()
    if private_path.exists():
        when = json.loads(gzip.decompress(forward.private(private_path).read_bytes()))[
            "issued_at"
        ]
    if instant(when) < instant(witness["observed_at"]):
        raise ValueError("Secondary issue predates primary witness")
    rows = parent["cases"]
    forward.qualify(
        rows,
        parent["schedule_projection"],
        parent["schedule_receipt"]["observed"],
        when,
        parent["season"],
        parent["week"],
    )
    sources = json.loads((REPORT / "grid-registration.json").read_bytes())["source"]
    for key in ("history", "schedule"):
        if history.digest(intake / f"{key}.ndjson.gz") != sources[key]:
            raise ValueError("Changed earlier source " + key)
    t = history.Timeline(
        history.history_frame(history.gz_records(intake / "history.ndjson.gz")),
        (
            dict(g, completed=True)
            for g in history.gz_records(intake / "schedule.ndjson.gz")
        ),
    )
    predictions = [forecast(row, t) for row in rows]
    ids = [r["offer_id"] for r in predictions]
    if digest(ids) != parent_pub["case_identity_sha256"] or len(set(ids)) != len(ids):
        raise ValueError("Original forecast cohort differs")
    lists = orders(predictions)
    details = dict(
        id="s78-exact-historical-mixture-transport-v1",
        season=parent["season"],
        week=parent["week"],
        issued_at=when,
        registration_sha256=REG_SHA,
        registration_commit=REG_COMMIT,
        primary_witness_sha256=history.digest(REPORT / "forward-witness.json"),
        source_issue_sha256=parent_pub["private_packet_sha256"],
        case_identity_sha256=digest(ids),
        history_sha256=sources["history"],
        schedule_sha256=sources["schedule"],
        earliest_kickoff=parent_pub["cohort_first_kickoff"],
    )
    packet = dict(**details, cases=predictions, lists=lists)
    public = dict(
        **details,
        eligible=len(rows),
        games=len({r["game"] for r in rows}),
        players=len({r["gsis"] for r in rows}),
        coverage=[],
        private_packet_sha256=digest(packet),
        membership_sha256=digest(lists),
        lists=[
            dict(
                arm=l["arm"],
                side=l["side"],
                capacity=l["capacity"],
                filled=len(l["ordered"]),
                sha256=digest(l["ordered"]),
            )
            for l in lists
        ],
    )
    for arm in ARMS:
        counts = Counter(r["methods"][arm]["side"] for r in predictions)
        public["coverage"].append(
            dict(
                arm=arm,
                supported=sum(
                    r["methods"][arm]["p_over"] is not None for r in predictions
                ),
                **counts,
            )
        )
    immutable_write(
        forward.private(private_path), gzip.compress(encoded(packet), mtime=0)
    )
    immutable_write(public_path, encoded(public))
    return public


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for field in ("intake", "source-dir", "private", "public"):
        cli.add_argument("--" + field, required=True, type=Path)
    a = cli.parse_args()
    p = issue(a.intake, a.source_dir, a.private, a.public)
    print(
        json.dumps(
            {
                k: p[k]
                for k in ("issued_at", "eligible", "coverage", "private_packet_sha256")
            }
        )
    )
