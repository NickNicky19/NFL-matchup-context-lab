"""A separate immutable, observed-threshold issue with explicit price/settlement exclusions."""

from collections import Counter, defaultdict
from datetime import datetime, timezone
from functools import lru_cache
from hashlib import sha256
import argparse
import gzip
import json
import math
from pathlib import Path

from .evaluate import instant
from .rs_period_eval_inputs import ROOT, canonical, digest, load_inputs, write_gzip
from .rs_period_eval_grade import read_frozen
from .rs_period_eval_model import (
    TARGETS,
    ARMS,
    PERIODS,
    arm_cell,
    empirical,
    make_pool,
    mixture,
    scaled,
    thresholds,
)

SOURCE_HASH = "29588d2b9f0aa413d26495195c304bbffe689dda4a0a3602d048311c7cfd3edd"
ADD_SHA = "019f33f16038e7db73bc74264b74ef181818a747c388ff4ce400ad8898eade4b"
PRICED_SHA = "6e20b9d0d68c9e563b16d4dd6c11e83dca36f4f1e2df1b26d961dfec9e499ad1"
REGDIR = ROOT / "reports/ranking-supplement"


def new_query(players, teams, original_rows):
    """Query a different threshold in exactly the prior joint law, with replay comparison to the original."""
    parent = {
        (r["event"], r["team"], r["player"], r["target"], r["period"]): r
        for r in original_rows
        if r["player"]
    }
    pools = {t: make_pool(players, t, {}) for t in ("qb_pass", "rb_rush")}
    team_events = defaultdict(list)
    for r in sorted(teams, key=lambda z: (z["week"], z["event"])):
        team_events[r["team"]].append(r["event"])
    if any(r["season"] != 2026 or r["week"] >= 13 for r in players + teams):
        raise ValueError("Late market feature inputs")
    matched = set()

    @lru_cache(None)
    def pool_law(tar, kind, club, idx, threshold):
        cuts = list(thresholds(tar))
        cuts[idx] = threshold
        pool = pools[tar]
        if kind == "league":
            group = pool.values()
        else:
            dates = set(team_events[club][-8:])
            group = [
                r for r in pool.values() if r.opponent == club and r.event in dates
            ]
        return empirical(group, tar, cutpoints=cuts)

    @lru_cache(None)
    def calculate(game, club, player, tar, per, threshold):
        original = parent.get((game, club, player, tar, per))
        if original is None or "own8" not in original["forecasts"]:
            return None
        idx = PERIODS.index(per)
        # The frozen eligibility rule uses the player's last eight same-role appearances,
        # including any unavailable donor before the complete-case filter.
        recent = sorted(
            [
                r
                for r in players
                if r["team"] == club
                and r["gsis_id"] == player
                and r["position"] == TARGETS[tar][0]
            ],
            key=lambda r: (r["week"], r["event"]),
        )[-8:]
        own = [
            pools[tar][key]
            for r in recent
            if (key := (r["event"], club, player)) in pools[tar]
        ]
        cuts = list(thresholds(tar))
        cuts[idx] = threshold
        history = empirical(own, tar, cutpoints=cuts)
        op = scaled(own, tar, cutpoints=cuts)
        defense = pool_law(tar, "defense8", original["opponent"], idx, threshold)
        league = pool_law(tar, "league", "", idx, threshold)
        if not all((history, op, defense, league)):
            raise ValueError("Existing forecast has lost its donor support")
        laws = dict(
            own8=history,
            defense8=defense,
            opportunity=op,
            league=league,
            mix=mixture(op, defense),
        )
        out = {arm: arm_cell(law, idx) for arm, law in laws.items()}
        out["neutral"] = {"p": 0.5, "point": None}
        for arm, v in out.items():
            base = original["forecasts"][arm]
            p = v["point"]
            if p is not None and abs(p - base["point"]) > 1e-10:
                raise ValueError("Changing threshold changed the earlier point")
            if threshold == thresholds(tar)[idx] and abs(v["p"] - base["p"]) > 1e-12:
                raise ValueError("Reopening original threshold changed the forecast")
        if threshold == thresholds(tar)[idx]:
            matched.add((game, club, player, tar, per))
        return out

    def run(row, tar, cut):
        args = row["game"], row["team"], row["gsis"], tar, row["period"]
        calculate(*args, thresholds(tar)[PERIODS.index(row["period"])])
        return calculate(*args, cut)

    return run, matched


def compatible(row):
    if row["source"] != "ESPN_DraftKings_100" or row["period"] not in ("Q1", "H1"):
        return None
    tar = {("pass_yd", "QB"): "qb_pass", ("rush_yd", "RB"): "rb_rush"}.get(
        (row["category"], row["role"])
    )
    if not tar:
        return None
    return tar


def memberships(rows):
    groups = defaultdict(list)
    for r in rows:
        if r["contract"] == "normal half-line statistical":
            m = r["source"]
            groups[m["event"], m["gsis"], r["target"], m["period"]].append(r)
    anchors = []
    for choices in groups.values():
        unique = [r for r in choices if r["source"].get("is_primary") is True]
        chosen = unique if len(unique) == 1 else choices
        if len(chosen) == 1 and chosen[0]["forecasts"]:
            anchors.append(chosen[0])
    frozen = {}
    for arm in ARMS:
        sides = {}
        for side in ("over", "under"):
            candidates = []
            for r in anchors:
                p = r["forecasts"][arm]["p"]
                p = p if side == "over" else 1 - p
                m = r["source"]
                if p > 0.5:
                    candidates.append(
                        (
                            -p,
                            m["event"],
                            m["gsis"],
                            r["target"],
                            m["period"],
                            m["market_id"],
                        )
                    )
            seen = set()
            order = []
            for rank in sorted(candidates):
                if rank[2] not in seen:
                    seen.add(rank[2])
                    order.append(rank[-1])
            sides[side] = {
                str(k): dict(capacity=k, order=order[:k], unfilled=k - len(order[:k]))
                for k in (1, 3, 6, 12)
            }
        frozen[arm] = sides
    return dict(
        unique_normal_anchor_groups=len(groups),
        ambiguous_groups=sum(
            len(v) > 1 and sum(r["source"].get("is_primary") is True for r in v) != 1
            for v in groups.values()
        ),
        available_anchors=len(anchors),
        by_arm=frozen,
    )


def candidates(qualified, query, source_witness):
    out = []
    seen = set()
    for row in qualified:
        tar = compatible(row)
        if not tar:
            continue
        mid = row["market_id"]
        if mid in seen:
            raise ValueError("Duplicate ordered market identity")
        seen.add(mid)
        if (
            row["season"] != 2026
            or row["week"] != 13
            or not row["source_body_sha256"]
            or not row["source_rows"]
        ):
            raise ValueError("Unbound market source")
        for name, _, _ in row["source_rows"]:
            if name not in source_witness:
                raise ValueError("Unknown retained page")
        capture_times = [
            instant(source_witness[name]["observed"])
            for name, _, _ in row["source_rows"]
        ]
        versions = [instant(x) for x in row["source_update_utc"]]
        if (
            min(capture_times) != instant(row["observed_utc"])
            or max(capture_times) >= instant(row["kickoff"])
            or not versions
            or max(versions) > max(capture_times)
        ):
            raise ValueError("Invalid observed pregame source clocks")
        threshold = row["threshold"]
        if (
            row["kind"] == "normal"
            and row["comparator"] == "over/under/equal"
            and threshold % 1 == 0.5
        ):
            contract = "normal half-line statistical"
            cut = math.ceil(threshold)
        elif (
            row["kind"] == "milestone"
            and row["comparator"] == ">="
            and threshold >= 1
            and float(threshold).is_integer()
            and "at_least" in row["offered_sides"]
        ):
            contract = "inclusive milestone statistical"
            cut = int(threshold)
        else:
            contract = "unsupported operator or threshold"
            cut = None
        arms = query(row, tar, cut) if cut is not None else None
        ordinary = {}
        if contract == "normal half-line statistical" and arms:
            ordinary = {
                arm: (
                    "over"
                    if v["p"] > 0.5
                    else "under"
                    if v["p"] < 0.5
                    else "tie_abstain"
                )
                for arm, v in arms.items()
            }
        if row["source_payout_multipliers"] or {"over", "under"}.issubset(
            row["offered_sides"]
        ):
            raise ValueError("Source edition differs from unpriced registration")
        out.append(
            dict(
                source=row,
                target=tar,
                contract=contract,
                statistical_event_cut=cut,
                forecasts=arms,
                ordinary_statistical_direction=ordinary,
                qualified_priced_market=False,
                probability_condition="positive offensive appearance",
                venue_settlement="unknown",
            )
        )
    return out


def serialize_private(path, content, create):
    b = canonical(content)
    if create:
        write_gzip(path, [content], "xb")
    else:
        with gzip.open(path) as stream:
            if b != stream.read():
                raise ValueError("Frozen exact-threshold issue differs")
    return digest(path)


def empty_priced():
    return {
        a: {
            side: {
                str(c): dict(capacity=c, order=[], unfilled=c) for c in (1, 3, 6, 12)
            }
            for side in ("over", "under")
        }
        for a in ARMS
    }


def run_issue(expanded, source_path, private, receipt, create):
    if (
        digest(source_path) != SOURCE_HASH
        or digest(REGDIR / "period-eval-observed-threshold-registration.json")
        != ADD_SHA
        or digest(REGDIR / "period-eval-market-registration.json") != PRICED_SHA
    ):
        raise ValueError("Changed original registration or qualified market projection")
    if private.resolve().is_relative_to(ROOT):
        raise ValueError("Exact source/lists require owner-only directory")
    if create and (private.exists() or receipt.exists()):
        raise FileExistsError("Existing price/threshold issue")
    src = json.loads((REGDIR / "market-w13-source-issue.json").read_bytes())
    if src["qualified_ordered_threshold_sha256"] != SOURCE_HASH:
        raise ValueError("Missing exact source commitment")
    witness = {r["name"]: r for r in src["raw_private_sources"]}
    players, teams, _ = load_inputs(expanded)
    players = [r for r in players if r["season"] == 2026]
    teams = [r for r in teams if r["season"] == 2026]
    old, previous = read_frozen()
    query, comparisons = new_query(players, teams, old)
    rows = candidates(json.loads(source_path.read_bytes()), query, witness)
    positions = memberships(rows)
    keys = [r["source"]["market_id"] for r in rows]
    ordering = positions["by_arm"]
    lookup = {r["source"]["market_id"]: r for r in rows}
    for arms in ordering.values():
        for side, capacities in arms.items():
            for n, payload in capacities.items():
                if any(k not in lookup for k in payload["order"]) or len(
                    payload["order"]
                ) + payload["unfilled"] != int(n):
                    raise ValueError("Ranked membership drift")
    first = min(instant(r["source"]["kickoff"]) for r in rows)
    if create and datetime.now(timezone.utc) >= first:
        raise ValueError("First relevant kickoff passed")
    body = dict(
        rows=rows, statistical_rankings=positions, price_qualified_orders=empty_priced()
    )
    private.parent.mkdir(parents=True, exist_ok=True)
    commitment = serialize_private(private, body, create)
    issued = (
        datetime.now(timezone.utc).isoformat()
        if create
        else json.loads(receipt.read_bytes())["first_independent_local_persistence_utc"]
    )
    if instant(issued) >= first or any(
        instant(r["source"]["observed_utc"]) >= instant(issued) for r in rows
    ):
        raise ValueError("Invalid capture/issue/kickoff chronology")
    counts = Counter(
        (r["target"], r["source"]["period"], r["contract"], bool(r["forecasts"]))
        for r in rows
    )
    summary = dict(
        id="period-observed-unpriced-statistical-thresholds-w13-v1",
        registration_sha256=ADD_SHA,
        registration_commit="d6c0444a8d934e99499b22ee1b098b158ee806eb",
        original_price_qualified_registration_sha256=PRICED_SHA,
        prior_source_commits=[
            "0e4053df345bcc7178765ee359f6846e31bcdd9b",
            "85df9ffe2f280b4791b04174919a4b7adb33c761",
        ],
        first_independent_local_persistence_utc=issued,
        earliest_applicable_kickoff_utc=first.isoformat(),
        source_mask_sha256=SOURCE_HASH,
        original_period_cohort_sha256=previous["canonical_rows_sha256"],
        private_gzip_sha256=commitment,
        private_canonical_sha256=sha256(canonical(body)).hexdigest(),
        ordered_source_case_ids_sha256=sha256(canonical(keys)).hexdigest(),
        ordered_statistical_ticket_membership_sha256=sha256(
            canonical(ordering)
        ).hexdigest(),
        source_thresholds=len(rows),
        available_model_thresholds=sum(bool(r["forecasts"]) for r in rows),
        unavailable_model_thresholds=sum(not r["forecasts"] for r in rows),
        checked_original_subject_periods=len(comparisons),
        distinct_players=len({r["source"]["gsis"] for r in rows}),
        distinct_games=len({r["source"]["event"] for r in rows}),
        by_target=[
            dict(target=t, period=p, contract=k, forecasts_available=a, n=n)
            for (t, p, k, a), n in sorted(counts.items())
        ],
        statistical_anchor_counts={k: v for k, v in positions.items() if k != "by_arm"},
        statistical_capacities=[
            dict(
                arm=a,
                side=s,
                capacity=int(c),
                selected=len(x["order"]),
                unfilled=x["unfilled"],
            )
            for a in ARMS
            for s, cs in ordering[a].items()
            for c, x in cs.items()
        ],
        ordinary_statistical_directions={
            a: dict(
                sorted(
                    Counter(
                        r["ordinary_statistical_direction"][a]
                        for r in rows
                        if a in r["ordinary_statistical_direction"]
                    ).items()
                )
            )
            for a in ARMS
        },
        priced_two_sided_eligible=0,
        qualified_venue_settlements=0,
        qualified_market_probability_benchmarks=0,
        current_results=dict(
            statistically_graded=0,
            known_venue_settlements=0,
            scope="before first kickoff",
        ),
        disposition="Statistics at authentically observed thresholds conditional on positive offense; explicit milestones scored for affirmative event only; no price-qualified picks or venue probabilities. Private order preserves correlation and unfilled places.",
    )
    if create:
        with receipt.open("xb") as dest:
            dest.write(canonical(summary))
    elif canonical(summary) != receipt.read_bytes():
        raise ValueError("External threshold receipt differs")
    return summary


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--expanded", type=Path, required=True)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--private", type=Path, required=True)
    p.add_argument("--receipt", type=Path, required=True)
    p.add_argument("--create", action="store_true")
    args = p.parse_args()
    r = run_issue(args.expanded, args.source, args.private, args.receipt, args.create)
    print(
        r["source_thresholds"],
        r["available_model_thresholds"],
        r["first_independent_local_persistence_utc"],
        r["private_gzip_sha256"],
    )


if __name__ == "__main__":
    main()
