"""Check the separately issued prospective transport of historical component laws."""

import argparse
from collections import Counter, defaultdict
from email.utils import parsedate_to_datetime
import gzip
import json
from pathlib import Path

from .s77_qa import ROOT, check, instant, packed, unique
from .s78_qa import ReferenceHistory
from .s78_qa_forward import token
from .s78_qa_grid import digest, rows
from .s78_qa_mixtures import case_law, mix, side


def verify(intake, source, newfile, public):
    references = json.loads(gzip.decompress(source.read_bytes()))
    packet = json.loads(gzip.decompress(newfile.read_bytes()))
    meta = json.loads((public / "transport-issue.json").read_bytes())
    check(
        token(packet) == meta["private_packet_sha256"]
        and token(packet["lists"]) == meta["membership_sha256"],
        "Unbound transport issue or membership",
    )
    witness = json.loads((public / "transport-witness.json").read_text())
    check(
        witness["public_sha256"] == digest(public / "transport-issue.json")
        and witness["private_packet_sha256"] == meta["private_packet_sha256"]
        and witness["ordered_membership_sha256"] == meta["membership_sha256"],
        "Wrong original witnessed files",
    )
    check(
        all(
            instant(meta["issued_at"])
            <= parsedate_to_datetime(witness[k])
            < instant(meta["earliest_kickoff"])
            for k in ("github_contents_date", "github_raw_date")
        ),
        "Outside pregame interval",
    )
    check(token(references) == meta["source_issue_sha256"], "Wrong originating issue")
    check(
        instant(references["issued_at"])
        < instant(packet["issued_at"])
        < instant(meta["earliest_kickoff"]),
        "Late or backdated issue",
    )
    for k in ("history", "schedule"):
        check(
            digest(intake / (k + ".ndjson.gz")) == meta[k + "_sha256"],
            "Wrong source " + k,
        )
    orig = unique(references["cases"], lambda r: r["offer_id"])
    cases = unique(packet["cases"], lambda r: r["offer_id"])
    check(list(orig) == list(cases), "Altered case order")
    hist = ReferenceHistory(
        rows(intake / "history.ndjson.gz"), rows(intake / "schedule.ndjson.gz")
    )
    tally = Counter()
    ranking = defaultdict(list)
    changed = {}
    for oid, x in orig.items():
        b = cases[oid]
        check(
            all(x[k] == b[k] for k in ("offer_id", "gsis", "game", "category")),
            "Invalid underlying identity",
        )
        p = case_law(hist.personal(x, "calendar", 0))
        d = case_law(hist.defense(x, "calendar", 0, True))
        for arm, w in (("player", 100), ("p75d25", 75)):
            v = mix(p, d, w)
            r = b["methods"][arm]
            q = [r[k] for k in ("point", "p_over", "p_under", "p_push")]
            check(
                (v is None and q == [None] * 4)
                or v
                and all(abs(float(a) - b) < 1e-10 for a, b in zip(v, q)),
                "Different transported empirical probability",
            )
            action = side(v[1] if v else None)
            check(action == r["side"], "Different transported decision")
            if action != "abstain":
                score = max(v[1], v[2])
                check(abs(float(score) - r["score"]) < 1e-12, "Different score")
                ranking[arm, action].append((oid, x["gsis"], r["score"], score))
            tally["forecasts"] += 1
    lists = unique(packet["lists"], lambda r: (r["arm"], r["side"], r["capacity"]))
    for (arm, which, n), r in lists.items():
        pool = sum(
            (
                ranking[arm, s]
                for s in (("over", "under") if which == "mixed" else (which,))
            ),
            [],
        )
        for pos in (2, 3):
            leaders = {}
            for oid, p, _, _ in sorted(pool, key=lambda v: (-v[pos], v[0])):
                leaders.setdefault(p, oid)
            wanted = list(leaders.values())[:n]
            if pos == 2:
                check(wanted == r["ordered"], "Recorded score order differs")
                tally["original_orders"] += 1
            elif wanted != r["ordered"]:
                tally["rational_order_changes"] += 1
                key = f"{arm}/{which}"
                changed.setdefault(key, []).append(
                    dict(
                        capacity=n,
                        permuted_members=sum(
                            x != y for x, y in zip(wanted, r["ordered"])
                        ),
                        replacements=len(set(wanted) - set(r["ordered"])),
                    )
                )
                tally["rational_membership_changes"] += int(
                    set(wanted) != set(r["ordered"])
                )
    return dict(
        scope="Original issued rankings retained. Prospective grades and claims belong to the originally frozen member order. Exact statistical ties are a separate outcome-blind sensitivity check.",
        private_packet_sha256=meta["private_packet_sha256"],
        counts=dict(tally),
        order_sensitivity=changed,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--intake", type=Path, required=True)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--packet", type=Path, required=True)
    p.add_argument("--public", type=Path, default=ROOT / "reports/section78")
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    r = verify(a.intake, a.source, a.packet, a.public)
    a.out.write_bytes(packed(r) + b"\n")
    print(r)
