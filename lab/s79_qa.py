"""Independent source, identity, inherited order, score and tail checks for Section 79."""

import argparse
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import datetime
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = "c3471eafaf3ae9ca75129a1a50f61695f2c9aea1acd8a9b5ffc241cf158e622b"
CAPACITIES = (1, 2, 3, 4, 5, 6, 10, 12, 20)
SCALES = {
    "pass_yd": 30, "pass_td": "0.6", "pass_cmp": "2.5", "pass_att": 3,
    "pass_int": "0.5", "rush_yd": 12, "rush_att": 3, "rec": "1.2",
    "rec_yd": 12, "rush_rec_yd": 15,
}


def require(value, detail):
    if not value:
        raise ValueError(detail)


def sha(path):
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def rows(path):
    with gzip.open(path, "rt", encoding="utf8") as src:
        for line in src:
            yield json.loads(line)


def keyed(stream, fn):
    out = {}
    for item in stream:
        key = fn(item)
        require(key not in out, "Duplicate input identity")
        out[key] = item
    return out


def rational(value):
    return Fraction(str(value))


def probability(a, b):
    require(type(a) is int and type(b) is int and b > 0 and 0 <= a <= b, "Invalid probability")
    return Fraction(a, b)


def instant(value):
    t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(t.utcoffset() is not None, "Missing clock timezone")
    return t


def offer_identity(r):
    identity = [r[k] for k in ("edition", "source_revision", "week", "event", "player", "category", "book", "line", "period")]
    data = (json.dumps(identity, separators=(",", ":"), allow_nan=False) + "\n").encode()
    return hashlib.sha256(data).hexdigest()


def actual_side(offer, grade):
    actual = grade["actual"]
    if actual is None:
        return "dnp" if grade["state"] == "statistical DNP" else "unknown"
    require(type(actual) in (float, int) and math.isfinite(actual) and grade["state"] != "statistical DNP", "Invalid actual")
    line = rational(offer["line"])
    return "push" if actual == line else "over" if actual > line else "under"


def ordered(candidates, limit=20):
    """Best exact score, ascending stable offer identity, one selection per athlete."""
    seen = set()
    result = []
    for score, identity, athlete in sorted(candidates, key=lambda x: (-x[0], x[1])):
        if athlete not in seen:
            seen.add(athlete)
            result.append(identity)
            if len(result) == limit:
                break
    return result


def binary_loss(p, over):
    require(p is not None and 0 <= p <= 1 and over in (0, 1), "Invalid binary observation")
    true_mass = p if over else 1 - p
    return float((p - over) ** 2), None if true_mass == 0 else -math.log(true_mass)


def grade_order(ids, direction, actual, k):
    result = Counter({"wins": 0, "losses": 0, "dnp": 0, "unknown": 0, "push": 0, "unfilled": k - len(ids[:k])})
    for oid in ids[:k]:
        state = actual[oid]
        result[("wins" if state == direction else "losses") if state in ("over", "under") else state] += 1
    require(sum(result.values()) == k, "Lost selection capacity")
    return result


class Cohort:
    def __init__(self, archive, mixtures):
        intake = archive / "materials/section77/intake"
        self.files = {
            "offers": archive / "retained/windows/offer-index.ndjson.gz",
            "labels": intake / "labels.ndjson.gz", "schedule": intake / "schedule.ndjson.gz",
            "history": intake / "history.ndjson.gz",
            "forecasts": mixtures / "forecasts.ndjson.gz", "scores": mixtures / "exact-scores.ndjson.gz",
            "orders": mixtures / "ranks.ndjson.gz", "joins": mixtures / "grade-join.ndjson.gz",
        }
        required = json.loads((ROOT / "reports/section79/residual-registration.json").read_bytes())["inputs"]
        required.update(json.loads((ROOT / "reports/section79/confidence-registration.json").read_bytes())["source_sha256"])
        locks = {Path(name).name: value for name, value in required.items()}
        self.hashes = {k: sha(p) for k, p in self.files.items()}
        for name, path in self.files.items():
            if path.name in locks:
                require(self.hashes[name] == locks[path.name], "Locked Section 77/78 source changed")
        self.offers = keyed((o for o in rows(self.files["offers"]) if o["edition"] == "original_preslate"), lambda o: o["case_id"])
        self.sched = keyed(rows(self.files["schedule"]), lambda o: o["game"])
        self.grades = keyed(rows(self.files["labels"]), lambda o: o["offer_id"])
        self.saved = defaultdict(dict)
        self.exact = {}
        for oid, mid, a, b in rows(self.files["scores"]):
            key = oid, mid
            require(key not in self.exact, "Duplicate rational score")
            self.exact[key] = probability(a, b)
        for oid, mid, pt, over, under, push, side, score in rows(self.files["forecasts"]):
            require(oid in self.offers and oid not in self.saved[mid], "Frozen forecast identity conflict")
            if over is not None:
                require(abs(over + under + push - 1) < 1e-10, "Wrong probability sum")
            self.saved[mid][oid] = (pt, over, under, push, side, score)
        self.common = {oid for oid in self.offers if all(
            (self.saved[mid][oid][0] is not None or self.saved[mid][oid][1] is not None)
            for mid in ("saved-raw", "all-p000", "all-p100"))}
        self.sides = {i: actual_side(o, self.grades[i]) for i, o in self.offers.items()}

    def over(self, oid, method):
        pt, over, under, push, side, _ = self.saved[method][oid]
        if over is None:
            return None
        if side == "abstain":
            require(abs(over - 0.5) < 1e-11 and push == 0, "Invalid abstention")
            return Fraction(1, 2)
        confidence = self.exact[oid, method]
        p = confidence if side == "over" else 1 - confidence
        require(abs(float(p) - over) < 1e-11, "Reversed probability class")
        return p

    def verify_joins(self):
        joins = keyed(rows(self.files["joins"]), lambda r: r["case_id"])
        require(set(joins) == set(self.offers), "Grade join lost case membership")
        groups = set()
        for i, o in self.offers.items():
            g = self.sched[o["game"]]
            require(i == o["offer_id"] == offer_identity(o), "Original offer changed")
            require((g["season"], g["week"], g["event"]) == (o["season"], o["week"], o["event"]), "Event join mismatch")
            require(o["team"] != o["opponent"] and {g["away"], g["home"]} == {o["team"], o["opponent"]}, "Opponent join mismatch")
            require(instant(o["kickoff"]) == instant(g["kickoff"]), "Wrong kickoff")
            require(instant(o["issued_at"]) <= instant(o["source_commit_at"]) <= instant(o["cutoff"]) < instant(o["kickoff"]), "Late board issuance, source commit or cutoff")
            require(o["slate_clock_qualified"] and o["gsis"] and o["role"] and o["period"] == "player_game", "Unqualified or unbound original case")
            require(o["quote_at"] is None, "Historical quote authentication assumption changed")
            grade, ref = self.grades[i], joins[i]
            require(grade["actual"] == ref["actual"] and grade["state"] == ref["source_state"] and
                    grade["offensive_appearance"] == ref["offensive_appearance"] and self.sides[i] == ref["statistical_side"] and
                    grade["revision"] == ref["source_revision"] and ref["venue_disposition"] is None and ref["verified_venue_action"] is None,
                    "Changed grading identity or statistical state")
            require(bool(grade["verified_zero"]) == (grade["actual"] == 0), "Incorrect zero")
            groups.add((o["game"], o["gsis"], o["role"], o["category"], o["line"]))
        return dict(original_terms=len(self.offers), distinct_football_thresholds=len(groups), common=len(self.common),
                    label_states=dict(sorted(Counter(self.sides.values()).items())), quoted_offer_clocks=0,
                    issued_and_committed_by_slate_cutoff_before_game=len(self.offers),
                    distinct_games=len({o["game"] for o in self.offers.values()}),
                    distinct_players=len({o["gsis"] for o in self.offers.values()}))

    def source_orders(self):
        original = defaultdict(list)
        for oid, o in self.offers.items():
            if o["website_side"]:
                original[o["week"], o["website_side"]].append((o["website_rank"], oid))
        require(all(len({rank for rank, _ in values}) == len(values) for values in original.values()), "Duplicate original issued ordinal")
        original = {k: [i for _, i in sorted(v)] for k, v in original.items()}
        source_totals = Counter()
        for (w, s), ids in original.items():
            if w >= 9 and s == "under":
                source_totals += grade_order(ids, s, self.sides, 12)
        broad = defaultdict(list)
        for oid in self.common:
            o = self.offers[oid]
            pt, _, _, _, side, score = self.saved["saved-website"][oid]
            if side in ("over", "under"):
                require(side == ("over" if pt > o["line"] else "under"), "Changed Website direction")
                broad[o["week"], side].append((score, oid, o["gsis"]))
        broad = {k: ordered(v) for k, v in broad.items()}
        inherited = {k: Counter() for k in CAPACITIES}
        source_checks = broad_checks = 0
        for r in rows(self.files["orders"]):
            k = r["week"], r["side"]
            if r["category"] != "all" or r["side"] == "mixed":
                continue
            if r["method"] == "original-website-selection" and r["mask"] == "own":
                require(original.get(k, []) == r["members"], "Changed original issued order")
                source_checks += 1
            if r["method"] == "saved-website" and r["mask"] == "common-all":
                want = broad.get(k, [])
                require(want == r["members"], "Changed historical broad Website order")
                broad_checks += 1
                if r["side"] == "under":
                    for cap in CAPACITIES:
                        inherited[cap].update(grade_order(want, "under", self.sides, cap))
        require(source_checks == 16 and broad_checks == 16, "Missing historical weeks")
        require((source_totals["wins"], source_totals["losses"], source_totals["dnp"]) == (37, 9, 2), "Original W9-12 changed")
        for cap, wl in [(1, (7, 0)), (3, (15, 6)), (6, (29, 12)), (12, (56, 24))]:
            require((inherited[cap]["wins"], inherited[cap]["losses"]) == wl, "Section 78 benchmark changed")
        return dict(original_orders=source_checks, broad_orders=broad_checks, original_under_w9_12=dict(source_totals),
                    common_broad_unders={k: dict(v) for k, v in inherited.items()})

    def high_confidence(self):
        bins = defaultdict(list)
        groups = Counter()
        for i in self.common:
            p = self.over(i, "all-p075")
            conf = max(p, 1-p)
            if conf < Fraction(9, 10):
                continue
            g, o = self.grades[i], self.offers[i]
            state = self.sides[i] if g["offensive_appearance"] else g["state"]
            groups[state] += 1
            if not g["offensive_appearance"] or state not in ("over", "under"):
                continue
            correct = (p > Fraction(1, 2)) == (state == "over")
            for key in ("all", o["category"]):
                bins[key].append((conf, correct, o["gsis"], o["game"], o["week"]))
        def summary(group):
            return dict(graded=len(group), correct=sum(t[1] for t in group), mean_confidence=float(sum(t[0] for t in group) / len(group)),
                        players=len({t[2] for t in group}), games=len({t[3] for t in group}), weeks=len({t[4] for t in group}))
        result = {k: summary(v) for k, v in sorted(bins.items())}
        require((result["all"]["graded"], result["all"]["correct"]) == (84, 50), "Incorrect unchanged high-confidence population")
        return dict(issued=sum(groups.values()), later_states=dict(sorted(groups.items())), graded_by_category=result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--mixtures", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    require(sha(ROOT / "reports/section79/qa-protocol.json") == PROTOCOL, "Changed QA protocol")
    c = Cohort(args.archive, args.mixtures)
    results = dict(identity="s79-independent-verification-v1", source_hashes=c.hashes, source_checks=c.verify_joins(),
                   source_orders=c.source_orders(), confidence=c.high_confidence(),
                   evidence="Independent Codex reconstruction from owner-authorized retained inputs. Historical exposed statistical decisions. Recipient replay is separate.")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, sort_keys=True, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
