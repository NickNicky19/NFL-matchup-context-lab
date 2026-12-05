"""Freeze separate per-platform historical decisions before opening official outcomes."""

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from fractions import Fraction
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import argparse

from .s77_windows import ROOT, digest, encode, gz_records, put
from .s81a_recovered import (
    CATS,
    MODELS,
    corpus,
    direction,
    probabilities,
    weekly_origins,
)
from .s81a_recovered_coherence import interpolate

PROTOCOL = "51275daea438edbd8cbbfa3fdfd0a735a07672d9b7a5833d62f5a3dcf7f0f992"
MARKET = "paired-book-no-vig"
WEEKLY = "weekly-standard"
CLOCK = "game-K30-side"
MILESTONE = "game-K30-milestone"
SPORTSBOOKS = {
    "betmgm",
    "betonlineag",
    "betrivers",
    "betway",
    "bovada",
    "draftkings",
    "fanatics",
    "fanduel",
    "hardrock",
    "lowvig",
    "pinnacle",
}
SUBJECT = (
    "book",
    "week",
    "event",
    "athlete",
    "team",
    "opponent",
    "position",
    "category",
    "period",
    "variant",
)


def stamp(value):
    value = datetime.fromisoformat(value)
    if value.utcoffset() is None:
        raise ValueError("Missing explicit UTC offset")
    return value


def implied(american):
    if (
        isinstance(american, bool)
        or not isinstance(american, int)
        or abs(american) < 100
    ):
        return None
    return (
        Fraction(100, 100 + american)
        if american > 0
        else Fraction(-american, 100 - american)
    )


def paired_probability(book, line, quotes):
    if (
        book not in SPORTSBOOKS
        or line.denominator == 1
        or set(quotes) != {"over", "under"}
    ):
        return None
    a, b = quotes["over"], quotes["under"]
    if stamp(a["quote_at"]) != stamp(b["quote_at"]):
        return None
    more, less = implied(a["price_american"]), implied(b["price_american"])
    if more is None or less is None:
        return None
    return [less / (more + less), Fraction(0), more / (more + less)]


def board(observations, frame, origins, log, categories=CATS):
    latest = defaultdict(dict)
    clock = lru_cache(maxsize=65536)(stamp)
    for r in observations:
        if (
            r.get("season", 2026) != 2026
            or r["category"] not in categories
            or r["period"] != "full-game statistical"
        ):
            continue
        key = tuple(r[k] for k in SUBJECT)
        side = r["side"]
        if (r["variant"] == "milestone") != (side == "at_least"):
            raise ValueError("Contradictory market direction")
        if frame == WEEKLY and (
            r["variant"] != "over-under" or r["book"] not in SPORTSBOOKS
        ):
            continue
        if (frame == MILESTONE) != (r["variant"] == "milestone"):
            continue
        kick = clock(r["scheduled_kickoff"])
        cut = origins[r["week"]] if frame == WEEKLY else kick - timedelta(minutes=30)
        tick = clock(r["quote_at"])
        if tick >= kick:
            raise ValueError("Normalized pregame evidence contains a late row")
        reason = (
            "elapsed_game"
            if kick <= cut
            else "after_origin"
            if tick > cut
            else "older_than_24h"
            if tick < cut - timedelta(days=1)
            else "candidate"
        )
        log[frame, r["book"], r["week"], reason] += 1
        if reason != "candidate":
            continue
        records = latest[key].get(side, [])
        if not records or tick > records[0][0]:
            latest[key][side] = [(tick, r, cut)]
        elif tick == records[0][0]:
            records.append((tick, r, cut))
    rows = []
    for key, sides in sorted(latest.items()):
        pairs = defaultdict(dict)
        book, week = key[:2]
        kickoffs = {v[1]["scheduled_kickoff"] for g in sides.values() for v in g}
        if len(kickoffs) != 1:
            raise ValueError("Conflicting official kickoffs for observed market")
        for side, group in sorted(sides.items()):
            lines = {Fraction(str(r["line"])) for _, r, _ in group}
            if len(lines) != 1:
                log[frame, book, week, "ambiguous_latest_side"] += 1
                continue
            line = lines.pop()
            quotes = {r.get("price_american") for _, r, _ in group}
            tick, _, cut = group[0]
            pairs[line][side] = dict(
                quote_at=tick.isoformat(),
                ids=sorted({rid for _, r, _ in group for rid in r["ids"]}),
                price_american=quotes.pop()
                if len(quotes) == 1 and book in SPORTSBOOKS
                else None,
                origin_kind=sorted({v for _, r, _ in group for v in r["origin_kind"]}),
            )
        if frame == WEEKLY and (
            len(pairs) != 1 or set(next(iter(pairs.values()))) != {"over", "under"}
        ):
            log[frame, book, week, "no_matching_latest_pair"] += 1
            continue
        for line, quotes in sorted(pairs.items()):
            ident = [frame, *key, str(line)]
            case = sha256(encode(ident)).hexdigest()
            row = dict(zip(SUBJECT, key))
            row.update(
                case=case,
                season=2026,
                frame=frame,
                cutoff=cut.isoformat(),
                scheduled_kickoff=next(iter(kickoffs)),
                observations=quotes,
                sides=sorted(quotes),
                line=str(line),
            )
            rows.append(row)
            log[frame, book, week, "selected_term"] += 1
    return rows


def point_law(league, personal, line):
    result = probabilities(league, personal, line)
    if line.denominator == 1:
        lo = probabilities(league, personal, line - Fraction(1, 2))
        hi = probabilities(league, personal, line + Fraction(1, 2))
        result = {
            m: (interpolate(lo[m][0][2], hi[m][0][2]), p)
            for m, (_, p) in result.items()
        }
    return result


def attach_laws(rows, census, donors=None):
    pools, games = corpus(census) if donors is None else donors

    @lru_cache(maxsize=65536)
    def get(athlete, role, category, line):
        key = role, category
        league = pools.get(key, [])
        player = (athlete, role, category)
        personal = pools.get(player, [])
        fallback = len(games[player]) < 4
        laws = (
            point_law(league, [] if fallback else personal, line)
            if len(league) >= 20 and len(games[key]) >= 4
            else {}
        )
        return dict(
            league_observations=len(league),
            league_games=len(games[key]),
            personal_observations=len(personal),
            personal_games=len(games[player]),
            personal_fallback=bool(laws) and fallback,
            points={m: str(p) for m, (_, p) in laws.items()},
            laws={m: [str(v) for v in law] for m, (law, _) in laws.items()},
        )

    for r in rows:
        line = Fraction(r["line"])
        evaluation = line
        if r["frame"] == MILESTONE:
            if line.denominator != 1:
                raise ValueError("Noninteger milestone")
            evaluation = line - Fraction(1, 2)
        r.update(get(r["athlete"], r["position"], r["category"], evaluation))
        r["laws"] = dict(
            r["laws"]
        )  # a bookmaker's price is specific to this exact term
        market = paired_probability(r["book"], line, r["observations"])
        if market is not None:
            r["laws"][MARKET] = [str(x) for x in market]
        r["law_threshold"] = str(evaluation)


def rank_lists(rows, book, week, mask):
    methods = (*MODELS, MARKET) if mask == "paired-price" else MODELS
    candidates = [r for r in rows if all(m in r["laws"] for m in methods)]
    results = []
    for comparison in ("fixed-side", "complete-policy"):
        for method in methods:
            items = defaultdict(list)
            for r in candidates:
                law = [Fraction(v) for v in r["laws"][method]]
                fixed = [Fraction(v) for v in r["laws"][MODELS[0]]]
                side = direction(fixed if comparison == "fixed-side" else law)
                if side is None:
                    continue
                rank = (
                    -law[2 if side == "over" else 0],
                    r["athlete"],
                    r["event"],
                    r["category"],
                    Fraction(r["line"]),
                    r["case"],
                )
                for cat in ("all", r["category"]):
                    for target in (side, "mixed"):
                        items[cat, target].append((rank, r, side))
            for category in ("all", *CATS):
                for side in ("over", "under", "mixed"):
                    seen = set()
                    members = []
                    for _, r, issued in sorted(
                        items[category, side], key=lambda z: z[0]
                    ):
                        if r["athlete"] in seen:
                            continue
                        members.append((r["case"], issued))
                        seen.add(r["athlete"])
                        if len(members) == 6:
                            break
                    results.append(
                        dict(
                            season=2026,
                            week=week,
                            book=book,
                            mask=mask,
                            comparison=comparison,
                            method=method,
                            side=side,
                            category=category,
                            members=members,
                            eligible=len(items[category, side]),
                        )
                    )
    return results


def freeze(path, census, private):
    if digest(ROOT / "reports/section82/registration.json") != PROTOCOL:
        raise ValueError("Changed Section 82 registration")
    private.mkdir(parents=True, exist_ok=True)
    observations = list(gz_records(path))
    if any(
        {"actual", "actual_value", "grade", "resolved_at", "resolution"} & r.keys()
        for r in observations
    ):
        raise ValueError("Outcome field in blind prediction stream")
    origins = weekly_origins(observations)
    books_weeks = {
        (r["book"], r["week"]) for r in observations if r["book"] in SPORTSBOOKS
    }
    coverage = Counter()
    rows = []
    for f in (WEEKLY, CLOCK, MILESTONE):
        rows.extend(board(observations, f, origins, coverage))
    attach_laws(rows, census)
    if len({r["case"] for r in rows}) != len(rows):
        raise ValueError("Duplicate forecast identity")
    weekly = defaultdict(list)
    for r in rows:
        if r["frame"] == WEEKLY:
            weekly[r["book"], r["week"]].append(r)
    orders = []
    for b, w in sorted(books_weeks):
        for mask in ("full", "paired-price"):
            orders.extend(rank_lists(weekly[b, w], b, w, mask))
    put(private / "predictions.ndjson.gz", rows, immutable=True)
    put(private / "orders.ndjson.gz", orders, immutable=True)
    lock = dict(
        registration=PROTOCOL,
        blinded_source=digest(path),
        training_source=digest(census),
        predictions=digest(private / "predictions.ndjson.gz"),
        orders=digest(private / "orders.ndjson.gz"),
        funnel=[
            dict(frame=f, book=b, week=w, reason=k, n=n)
            for (f, b, w, k), n in sorted(coverage.items())
        ],
    )
    (private / "freeze.json").write_bytes(encode(lock))
    return lock


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for n in ("terms", "census", "private", "public"):
        ap.add_argument("--" + n, type=Path, required=True)
    ap.add_argument("--outcomes", type=Path)
    ap.add_argument("--stage", choices=["freeze", "score", "all"], default="all")
    ap.add_argument("--grade-edition", choices=["v1", "v2"], default="v1")
    ap.add_argument("--participation-witness", type=Path)
    a = ap.parse_args()
    if a.stage in ("freeze", "all"):
        freeze(a.terms, a.census, a.private)
    if a.stage in ("score", "all"):
        from .s82_eval_score import score

        score(
            a.terms,
            a.census,
            a.outcomes,
            a.private,
            a.public,
            a.grade_edition,
            a.participation_witness,
        )


if __name__ == "__main__":
    main()
