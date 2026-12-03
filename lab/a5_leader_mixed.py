"""Read immutable public owner artifacts privately. Publish only aggregate scores and combined order commitments."""

import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
from urllib.request import Request, urlopen

from .a5_leader_scores import ratio
from .tactical_inputs import put

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "reports/audit5/leaderboard-external-sources.json"
ORIGIN_C = "C v9, last-recorded lines by book and event"
ORIGIN_LOOKBACK = "C receiving lookback, last-recorded Pinnacle lines"
ORIGIN_B = "B retained source snapshot before 13 later T–90 deadlines"


def read_locked(cache, fetch=False):
    cache = Path(cache).resolve()
    if cache.is_relative_to(ROOT):
        raise ValueError("Use a private source cache outside the repository")
    locks = json.loads(LOCK.read_bytes())
    data = {}
    for key, record in locks.items():
        p = cache / record["owner"] / record["path"]
        if not p.is_file() and fetch:
            req = Request(
                record["url"],
                headers={"User-Agent": "NFL Matchup Context Lab fixed research replay"},
            )
            with urlopen(req, timeout=30) as response:
                body = response.read()
            if hashlib.sha256(body).hexdigest() != record["sha256"]:
                raise ValueError("Remote source digest differs: " + key)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(body)
        body = p.read_bytes()
        blob = hashlib.sha1(
            b"blob " + str(len(body)).encode() + b"\0" + body
        ).hexdigest()
        if (
            len(body) != record["bytes"]
            or blob != record["git_blob"]
            or hashlib.sha256(body).hexdigest() != record["sha256"]
        ):
            raise ValueError("Mismatched immutable external source: " + key)
        if p.suffix == ".gz":
            body = gzip.decompress(body)
        data[key] = (
            list(csv.DictReader(io.StringIO(body.decode())))
            if p.suffix == ".csv"
            else json.loads(body)
        )
    return data


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def v9(data):
    protocol = data["c_protocol"]
    groups = defaultdict(list)
    for row in data["c_members"]:
        groups[row["diagnostic_id"]].append(row)
    order_family = defaultdict(dict)
    weeks = defaultdict(list)
    dims = ("book", "method", "scope", "category", "side_variant", "K")
    seen = set()
    for r in data["c_weekly"]:
        key = tuple(r[t] for t in dims)
        ident = r["diagnostic_id"]
        if (
            ident in seen
            or r["K"] not in protocol["K"]
            or r["week"] not in protocol["weeks"]
        ):
            raise ValueError("Unexpected weekly registered mixed-side identity")
        seen.add(ident)
        slots = sorted(groups.pop(ident, []), key=lambda m: m["rank"])
        if (
            [s["rank"] for s in slots] != list(range(1, len(slots) + 1))
            or len(slots) != r["selected_count"]
            or len({m["player_id"] for m in slots}) != len(slots)
            or len(slots) > r["K"]
            or Counter(s["statistical_status"] for s in slots) != Counter(r["states"])
        ):
            raise ValueError(
                "C weekly ordered membership differs from its saved count or grades"
            )
        for m in slots:
            if (
                m["week"] != r["week"]
                or m["book"] != r["book"]
                or (r["scope"] == "WITHIN_CATEGORY" and m["category"] != r["category"])
                or (
                    r["side_variant"] != "MIXED"
                    and m["side"] != r["side_variant"].split("_")[0]
                )
            ):
                raise ValueError("C member belongs to another scope")
        order = [(m["offer_id"], m["side"]) for m in slots]
        order_family[(*key[:-1], r["week"])][r["K"]] = order
        weeks[key].append((r, order))
    if groups:
        raise ValueError("Unaccounted C selection lists")
    for caps in order_family.values():
        for cap, order in caps.items():
            if order != caps[max(caps)][:cap]:
                raise ValueError("C original weekly prefix changed")
    for i, r in enumerate(data["c_pooled"]):
        key = tuple(r[t] for t in dims)
        pair = sorted(weeks.pop(key), key=lambda e: e[0]["week"])
        states = Counter()
        for w, _ in pair:
            states.update(w["states"])
        if (
            [w["week"] for w, _ in pair] != protocol["weeks"]
            or states != Counter(r["states"])
            or sum(w["selected_count"] for w, _ in pair) != r["selected_count"]
        ):
            raise ValueError("C cumulative list disagrees with weekly membership")
        k = r["K"]
        total = k * len(pair)
        n = r["selected_count"]
        wins = r["wins"]
        scores = r["decided"]
        yield dict(
            origin=ORIGIN_C,
            season=2026,
            window="2026 W2–3",
            period="Game",
            view="Original C v9 research grades",
            category=r["category"].lower() if r["category"] == "ALL" else r["category"],
            book=r["book"],
            side=r["side_variant"].split("_")[0].lower(),
            model=r["method"],
            mask="C v9 common all-method offers, one player per own weekly list",
            capacity=k,
            qualifier="Statistical last-line diagnostic",
            objective="Leg wins per scheduled slot",
            direction="higher",
            value=ratio(wins, total),
            scheduled_slots=total,
            eligible=r["common_eligible"],
            side_eligible=r["side_eligible"],
            issued=n,
            scored=scores,
            wins=wins,
            losses=r["losses"],
            unknown=states.get("UNKNOWN_PARTICIPATION", 0),
            push=r["pushes"],
            dnp=None,
            unfilled=total - n,
            coverage=ratio(n, total),
            observed_hit=ratio(wins, scores),
            games=r["games"],
            weeks=r["weeks"],
            membership_sha256=digest([(e[0]["week"], e[1]) for e in pair]),
            source="c_pooled",
            source_record=f"/{i}",
            detail="Weekly orders verified against source member IDs and ranks. Last-recorded lines have no common playable board or ticket settlement.",
        )
    if weeks:
        raise ValueError("C weekly masks absent from aggregate")


def lookback(data):
    groups = defaultdict(list)
    for i, r in enumerate(data["c_lookback"]):
        k = r["K"]
        ids = r["member_ids"]
        total = r["COMBINED"]
        if len(ids) != len(set(ids)) or len(ids) != total["selected"] or len(ids) > k:
            raise ValueError("C lookback saved order mismatch")
        groups[r["scope"], r["method"], r["side"], k].append((i, r))
    for (scope, method, side, k), parts in groups.items():
        parts.sort(key=lambda x: x[1]["week"])
        if [r["week"] for _, r in parts] != [2, 3]:
            raise ValueError("Missing C lookback week")

        def count(key):
            return sum((r["COMBINED"][key] or 0) for _, r in parts)

        n = count("selected")
        scores = count("decided")
        wins = count("wins")
        nominal = 2 * k
        yield dict(
            origin=ORIGIN_LOOKBACK,
            window="2026 W2–3",
            season=2026,
            period="Game",
            view="Original C lookback research grades",
            category="rec",
            book="pinnacle",
            side=side.split("_")[0].lower(),
            position=scope,
            model=method,
            mask="C lookback " + scope + " own selected sides",
            capacity=k,
            qualifier="Statistical last-line diagnostic",
            objective="Leg wins per scheduled slot",
            direction="higher",
            value=ratio(wins, nominal),
            scheduled_slots=nominal,
            eligible=sum(r["candidate_eligible"] for _, r in parts),
            side_eligible=sum(r["side_board"] for _, r in parts),
            issued=n,
            scored=scores,
            wins=wins,
            losses=count("losses"),
            unknown=sum(r["states"].get("UNKNOWN_PARTICIPATION", 0) for _, r in parts),
            unfilled=nominal - n,
            coverage=ratio(n, nominal),
            observed_hit=ratio(wins, scores),
            weeks=2,
            membership_sha256=digest([(r["week"], r["member_ids"]) for _, r in parts]),
            source="c_lookback",
            source_record=", ".join("/" + str(i) for i, _ in parts),
            detail="Each weekly order is preserved. Source supplies no case-level game IDs for pooling the distinct selected games or simultaneous ticket time.",
        )


def b_panels(data):
    freeze = data["b_freeze"]
    if (
        not freeze["before_new_threshold_grades"]
        or len(freeze["sha256"]) != 64
        or not data["b_protocol"]["horizon"]
    ):
        raise ValueError("Missing B registered membership scope")
    records = [
        (i, r) for i, r in enumerate(data["b_scores"]) if r["side"] == "Combined"
    ]
    if len(records) != freeze["lists"]:
        raise ValueError(
            "B inclusive side projections do not account for all frozen tables"
        )
    for i, r in records:
        cap = int(r["K"])
        n = int(r["selected"])
        wins = int(r["wins"])
        decided = int(r["decided"])
        if (
            decided != wins + int(r["losses"])
            or r["evidence"] != "RETROSPECTIVE_RULE_REPLAY"
            or n > cap
        ):
            raise ValueError("B subset grade or membership contract differs")
        direction = r["rank_scope"].lower()
        unknown = sum(
            int(r[k]) for k in ["pending", "missing_actual", "unknown_participation"]
        )
        yield dict(
            origin=ORIGIN_B,
            window="2026 W7",
            season=2026,
            period="Game",
            view="Retrospective B source-snapshot grades",
            category=r["target"],
            side="mixed" if direction == "combined" else direction,
            model=r["strategy"],
            mask="B own per-category retained source procedure",
            capacity=cap,
            objective="Leg wins per scheduled slot",
            direction="higher",
            value=ratio(wins, cap),
            scheduled_slots=cap,
            eligible=int(r["original_source_pool"]),
            side_eligible=int(r["eligible"]),
            issued=n,
            scored=decided,
            wins=wins,
            losses=int(r["losses"]),
            unknown=unknown,
            push=int(r["pushes"]),
            unfilled=cap - n,
            abstentions=int(r["abstentions"]),
            coverage=ratio(n, cap),
            observed_hit=ratio(wins, decided),
            games=int(r["games"]),
            players=int(r["unique_players"]),
            weeks=1,
            source="b_scores",
            source_record=f"CSV data row {i + 1}",
            detail="B froze 450 subset orders before its new threshold grades. Public results and whole-file membership seal were verified. The original quote clock and exact per-leg venue action remain unknown.",
        )


def build(cache, destination, fetch=False):
    data = read_locked(cache, fetch)
    rows = [*v9(data), *lookback(data), *b_panels(data)]
    result = {
        "schema": "leaderboard-mixed-source-readback-v1",
        "sources_sha256": hashlib.sha256(LOCK.read_bytes()).hexdigest(),
        "c_v9_registration": data["c_protocol"]["id"],
        "c_weekly_lists": len(data["c_weekly"]),
        "c_ordered_slots": len(data["c_members"]),
        "b_order_commitment": data["b_freeze"]["sha256"],
        "b_week7_grade_scope": data["b_protocol"]["horizon"],
        "b_separate_witness_scope": data["b_separate_witness"]["limits"],
        "rows": rows,
    }
    put(destination, result)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--fetch", action="store_true")
    p.add_argument(
        "--out",
        type=Path,
        default=ROOT / "reports/audit5/leaderboard-mixed-sources.json",
    )
    a = p.parse_args()
    data = build(a.cache, a.out, a.fetch)
    print(len(data["rows"]), "public source panels")
