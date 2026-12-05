"""Reconstruct and score EndzoneAPI's explicitly designated real public 2025 samples."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from fractions import Fraction as F
import gzip
import hashlib
import html
import json
import math
from pathlib import Path
import re

import numpy as np

from .reproduce_rates import team_code
from .s77_windows import gz_records
from .s81a_licensed import TZ
from .s81a_recovered import TRAIN, probabilities
from .s82_eval import implied
from .s82_prop import dump_rows
from .s82_sources import MARKETS, norm, roster_names, sha, source_rows
from .selection_policy import encoded

PROTOCOL = "dacc2ad23f7edfa87c9ea739a4a0dd1dad976c2b0d9c4e086bfc88260c43d386"
SAMPLE = "d324d05859dcce0b04c6ad7391894da5244a4722b0489fd159bd01cb02fa4a51"
BOOKS = "38cc4d807c01d6f7a9f37052e7fed65463b262526de0cdadc23e2b01da7e7954"
MARKET, NEUTRAL, LEAGUE, PLAYER = (
    "book-paired-price",
    "neutral",
    "earlier-league",
    "earlier-player-shrink8",
)


def real_table(path):
    data = gzip.decompress(path.read_bytes())
    if hashlib.sha256(data).hexdigest() != BOOKS:
        raise ValueError("Changed documented response")
    for block in re.findall(r"<pre\b[^>]*>(.*?)</pre>", data.decode(), flags=re.S):
        text = html.unescape(re.sub(r"<[^>]*>", "", block)).strip()
        if text.startswith("{"):
            obj = json.loads(text)
            if obj["snapshot_type"] != "closing" or len(obj["props"]) != 2:
                raise ValueError("Unexpected source response shape")
            if any(r["source"] != "archive" for r in obj["props"]):
                raise ValueError("Missing archive provenance")
            return obj["props"]
    raise ValueError("Missing publicly documented real response")


def origins(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[(r["week"], r["book"], r["event"], r["quote_at"])].append(r)
    return groups


def frozen_lists(rows):
    out = []
    for (week, book, event, tick), group in sorted(origins(rows).items()):
        for method in sorted(set().union(*(r["more"] for r in group))):
            for policy in ("fixed-side", "complete-policy"):
                for side in ("more", "less"):
                    candidates = []
                    for r in group:
                        if method not in r["more"]:
                            continue
                        own = F(r["more"][method])
                        base = F(r["more"][MARKET]) if policy == "fixed-side" else own
                        if (
                            side == "more"
                            and base > F(1, 2)
                            or side == "less"
                            and base < F(1, 2)
                        ):
                            score = own if side == "more" else 1 - own
                            candidates.append(
                                (
                                    -score,
                                    r["athlete"],
                                    r["event"],
                                    r["category"],
                                    F(r["line"]),
                                    r["case"],
                                )
                            )
                    picks = []
                    unique = set()
                    for _, player, _, _, _, case in sorted(candidates):
                        if player in unique:
                            continue
                        unique.add(player)
                        picks.append(case)
                        if len(picks) == 6:
                            break
                    out.append(
                        dict(
                            week=week,
                            book=book,
                            game=event,
                            clock=tick,
                            method=method,
                            policy=policy,
                            side=side,
                            members=picks,
                        )
                    )
    return out


def freeze(evidence, folder):
    reg = (
        Path(__file__).resolve().parents[1]
        / "reports/section82/sources-prior-registration.json"
    )
    if sha(reg) != PROTOCOL:
        raise ValueError("Changed 2025 registration")
    ext = evidence / "external"
    census = evidence / "section81a/market/projections/positive-use-census.ndjson.gz"
    if sha(census) != TRAIN:
        raise ValueError("Changed historical census")
    source = [
        (r, SAMPLE, i)
        for i, r in enumerate(source_rows(folder / "endzone-sample.body.gz", SAMPLE), 2)
    ]
    source.extend(
        (r, BOOKS, i)
        for i, r in enumerate(real_table(folder / "endzone-books.body.gz"), 1)
    )
    games = {
        r["game_id"]: r
        for r in source_rows(ext / "games.csv.gz")
        if r["season"] == "2025" and r["game_type"] == "REG"
    }
    roles = defaultdict(list)
    for r in source_rows(ext / "roster_weekly_2025.csv.gz"):
        if r["season"] == "2025" and r["game_type"] == "REG" and r["gsis_id"]:
            roles[int(r["week"]), r["gsis_id"]].append(r)
    master = defaultdict(set)
    for r in source_rows(ext / "players.csv.gz"):
        master[(r["gsis_id"], r["espn_id"])].update(
            norm(x)
            for x in (
                r["display_name"],
                r["football_name"] + " " + r["last_name"],
                r["common_first_name"] + " " + r["last_name"],
            )
        )
    history = defaultdict(list)
    events = defaultdict(set)
    # Only 2025 Weeks 1–11 can contribute to the W12 predictor; W1 uses no historical law.
    for r in gz_records(census):
        if r["season"] != 2025 or r["week"] >= 12 or r["role"] == "Team":
            continue
        for cat in ("pass_yd", "rush_yd", "rec_yd"):
            value = r["full"].get(cat)
            if value is None:
                continue
            for key in ((r["role"], cat), (r["player"], r["role"], cat)):
                history[key].append(int(value))
                events[key].add(r["event"])
    for array in history.values():
        array.sort()
    rows = []
    rejects = []
    for r, edition, i in source:
        g = games[r["game_id"]]
        week = int(g["week"])
        player = r["gsis_id"]
        choices = [
            p
            for p in roles[week, player]
            if p["team"] in (g["home_team"], g["away_team"])
        ]
        reason = None
        if len(choices) != 1:
            reason = "missing unambiguous GSIS/week/team"
        else:
            who = choices[0]
            if (
                norm(r["player_name"])
                not in roster_names(who) | master[player, who["espn_id"]]
            ):
                reason = "unresolved source athlete name"
        if "home" in r and (r["home"], r["away"], r["game_date"]) != (
            g["home_team"],
            g["away_team"],
            g["gameday"],
        ):
            reason = "wrong game identity"
        kick = (
            datetime.fromisoformat(g["gameday"] + "T" + g["gametime"])
            .replace(tzinfo=TZ)
            .astimezone(timezone.utc)
        )
        clock = datetime.fromisoformat(r["captured_at"])
        if (
            clock.utcoffset() is None
            or clock >= kick
            or "scheduled_start" in r
            and datetime.fromisoformat(r["scheduled_start"]) != kick
        ):
            reason = "post-kickoff or conflicting game clock"
        p_over, p_under = (
            implied(int(r[k])) if r.get(k) not in ("", None) else None
            for k in ("over_odds", "under_odds")
        )
        if not p_over or not p_under:
            reason = "missing same-version side prices"
        line = F(str(r["line"]))
        cat = MARKETS[r["market"]]
        if line.denominator != 2:
            reason = "outside registered half-line binary panel"
        if reason:
            rejects.append(dict(edition=edition, row=i, reason=reason))
            continue
        pos = who["position"]
        team = who["team"]
        opp = g["away_team"] if team == g["home_team"] else g["home_team"]
        state = {MARKET: str(p_over / (p_over + p_under)), NEUTRAL: "1/2"}
        point = {}
        fallback = None
        reference = (pos, cat)
        personal = (player, pos, cat)
        if week == 12 and len(history[reference]) >= 20 and len(events[reference]) >= 4:
            fallback = len(events[personal]) < 4
            law = probabilities(
                history[reference], [] if fallback else history[personal], line
            )
            for before, after in (("league-2025", LEAGUE), ("player-shrink8", PLAYER)):
                distribution, mean = law[before]
                state[after] = str(distribution[2])
                point[after] = str(mean)
        case = hashlib.sha256(encoded([edition, i])).hexdigest()
        rows.append(
            dict(
                case=case,
                week=week,
                event=r["game_id"],
                book=r["bookmaker"],
                athlete=player,
                team=team,
                opponent=opp,
                position=pos,
                category=cat,
                period="full game",
                line=str(line),
                quote_at=clock.isoformat(),
                kickoff=kick.isoformat(),
                source=edition,
                source_row=i,
                more=state,
                points=point,
                personal_fallback=fallback,
            )
        )
    if len(
        {
            (
                r["event"],
                r["book"],
                r["athlete"],
                r["category"],
                r["line"],
                r["quote_at"],
            )
            for r in rows
        }
    ) != len(rows):
        raise ValueError("Duplicate book/game/athlete/term snapshot")
    for name, data in (
        ("prior-predictions", rows),
        ("prior-orders", frozen_lists(rows)),
        ("prior-exclusions", rejects),
    ):
        dump_rows(folder / (name + ".ndjson.gz"), data)
    lock = dict(
        registration=PROTOCOL,
        source_2025_W1=BOOKS,
        source_2025_W12=SAMPLE,
        history=TRAIN,
        outputs={
            n: sha(folder / (n + ".ndjson.gz"))
            for n in ("prior-predictions", "prior-orders", "prior-exclusions")
        },
        source_origins=len(origins(rows)),
        accepted=len(rows),
        exclusions=Counter(r["reason"] for r in rejects),
        rosters=sha(ext / "roster_weekly_2025.csv.gz"),
        players=sha(ext / "players.csv.gz"),
        games=sha(ext / "games.csv.gz"),
    )
    (folder / "prior-freeze.json").write_bytes(encoded(lock))


def auc(rows):
    # Average pair wins on both classes with tie half credit.
    y0 = [p for y, p in rows if y == 0]
    y1 = [p for y, p in rows if y == 1]
    return (
        (
            sum(float(a > b) + 0.5 * (a == b) for a in y1 for b in y0)
            / (len(y0) * len(y1))
        )
        if y0 and y1
        else None
    )


def interval(board):
    keys = sorted(board)
    if len(keys) < 2:
        return None
    rng = np.random.default_rng(81051)
    pull = rng.integers(len(keys), size=(10000, len(keys)))
    nums = np.array([sum(board[k]) for k in keys])
    den = np.array([len(board[k]) for k in keys])
    return [
        float(v)
        for v in np.quantile(
            nums[pull].sum(axis=1) / den[pull].sum(axis=1), [0.025, 0.975]
        )
    ]


def summarize(rows, orders):
    labels = {r["case"]: r["actual_side"] for r in rows}
    measures = []
    pairs = []
    lists = []
    groups = defaultdict(list)
    for r in rows:
        for cat in ("all", r["category"]):
            groups[r["week"], r["book"], cat].append(r)
    for (w, book, cat), sample in sorted(groups.items()):
        methods = sorted(set().union(*(r["more"] for r in sample)))
        for method in methods:
            issued = [r for r in sample if method in r["more"]]
            known = [r for r in issued if r["actual_side"] in ("more", "less")]
            pairs_y = [
                (int(r["actual_side"] == "more"), float(F(r["more"][method])))
                for r in known
            ]
            n = len(pairs_y)
            errors = [
                float(F(r["error"][method])) for r in known if method in r["error"]
            ]
            calibration = defaultdict(list)
            ordinary = defaultdict(Counter)
            for r in issued:
                prob = F(r["more"][method])
                side = (
                    "more"
                    if prob > F(1, 2)
                    else "less"
                    if prob < F(1, 2)
                    else "abstain"
                )
                outcome = r["actual_side"]
                state = (
                    outcome
                    if outcome not in ("more", "less")
                    else ("win" if side == outcome else "loss")
                )
                ordinary[side][state if side != "abstain" else "abstain"] += 1
            for y, p in pairs_y:
                calibration[min(9, int(10 * p))].append((y, p))
            measures.append(
                dict(
                    week=w,
                    book=book,
                    category=cat,
                    method=method,
                    eligible=len(sample),
                    issued=len(issued),
                    graded=n,
                    athletes=len({r["athlete"] for r in known}),
                    games=len({r["event"] for r in known}),
                    earlier_player_fallback=sum(
                        r["personal_fallback"] is True for r in issued
                    )
                    if method == PLAYER
                    else None,
                    brier=sum((p - y) ** 2 for y, p in pairs_y) / n if n else None,
                    ln_loss=-sum(math.log(p if y else 1 - p) for y, p in pairs_y) / n
                    if n
                    else None,
                    auc=auc(pairs_y),
                    ordinary=ordinary,
                    reliability=[
                        dict(
                            lower=d / 10,
                            count=len(z),
                            mean_prob=sum(p for _, p in z) / len(z),
                            actual_rate=sum(y for y, _ in z) / len(z),
                        )
                        for d, z in sorted(calibration.items())
                    ],
                    mae=sum(map(abs, errors)) / len(errors)
                    if errors and cat != "all"
                    else None,
                    rmse=math.sqrt(sum(x * x for x in errors) / len(errors))
                    if errors and cat != "all"
                    else None,
                    bias=sum(errors) / len(errors) if errors and cat != "all" else None,
                )
            )
        for a in methods:
            for b in methods:
                if a >= b:
                    continue
                game = defaultdict(list)
                for r in sample:
                    if (
                        r["actual_side"] not in ("more", "less")
                        or a not in r["more"]
                        or b not in r["more"]
                    ):
                        continue
                    y = int(r["actual_side"] == "more")
                    pa, pb = [float(F(r["more"][m])) for m in (a, b)]
                    game[r["event"]].append((pa - y) ** 2 - (pb - y) ** 2)
                n = sum(map(len, game.values()))
                pairs.append(
                    dict(
                        week=w,
                        book=book,
                        category=cat,
                        a=a,
                        b=b,
                        paired=n,
                        games=len(game),
                        difference=sum(map(sum, game.values())) / n if n else None,
                        game_interval=interval(game),
                        week_interval=None,
                    )
                )
    list_results = defaultdict(list)
    for r in orders:
        key = r["week"], r["book"], r["method"], r["policy"], r["side"]
        stat = Counter()
        stat["requested"] = 6
        stat["filled"] = len(r["members"])
        stat["unfilled"] = 6 - len(r["members"])
        for c in r["members"]:
            y = labels[c]
            stat[
                "wins" if y == r["side"] else "losses" if y in ("more", "less") else y
            ] += 1
        stat["fully_graded_lists"] = int(stat["wins"] + stat["losses"] == 6)
        stat["all_hit_lists"] = int(stat["wins"] == 6)
        list_results[key].append((r["game"], stat))
    for key, group in sorted(list_results.items()):
        stat = sum((c for _, c in group), Counter())
        wins = stat["wins"]
        decided = wins + stat["losses"]
        for field in (
            "requested",
            "filled",
            "unfilled",
            "wins",
            "losses",
            "dnp",
            "push",
            "unknown",
            "fully_graded_lists",
            "all_hit_lists",
        ):
            stat.setdefault(field, 0)
        lists.append(
            dict(zip(("week", "book", "method", "policy", "side"), key))
            | dict(stat)
            | dict(
                boards=len(group),
                wins_per_requested=wins / stat["requested"],
                decided_accuracy=wins / decided if decided else None,
            )
        )
    changes = []
    for key, group in sorted(list_results.items()):
        week, book, method, policy, side = key
        if method == MARKET:
            continue
        baseline = dict(list_results[week, book, MARKET, policy, side])
        common = defaultdict(list)
        for event, stats in group:
            if event in baseline:
                common[event].append((stats["wins"] - baseline[event]["wins"]) / 6)
        n = sum(map(len, common.values()))
        changes.append(
            dict(
                week=week,
                book=book,
                method=method,
                reference=MARKET,
                policy=policy,
                side=side,
                boards=n,
                wins_per_requested_difference=sum(map(sum, common.values())) / n
                if n
                else None,
                game_interval=interval(common),
                week_interval=None,
            )
        )
    return {
        "measures": measures,
        "paired_brier": pairs,
        "lists": lists,
        "list_paired_differences": changes,
    }


def score(evidence, folder, public):
    lock = json.loads((folder / "prior-freeze.json").read_bytes())
    for name, expected in lock["outputs"].items():
        if sha(folder / (name + ".ndjson.gz")) != expected:
            raise ValueError("Changed frozen file")
    eq = list(gz_records(folder / "prior-predictions.ndjson.gz"))
    weekly_file = (
        evidence
        / "ranking-supplement/package/cold/final-work-original-capture/owner/assets/2025/stats_player_week_2025.csv.gz"
    )
    if (
        sha(weekly_file)
        != "ad847cdaa9bccb89b70116ab0174bf57c6f75abc1268885009e106ca98955b76"
    ):
        raise ValueError("Unknown 2025 weekly final edition")
    weekly = {}
    for r in source_rows(weekly_file):
        if r["season_type"] == "REG" and r["week"] in {"1", "12"}:
            weekly[r["game_id"], r["player_id"]] = r
    census = {
        (r["event"], r["player"]): r
        for r in gz_records(
            evidence / "section81a/market/projections/positive-use-census.ndjson.gz"
        )
        if r["season"] == 2025 and r["week"] in (1, 12) and r["role"] != "Team"
    }
    share = []
    outcomes = Counter()
    for r in eq:
        box = weekly.get((r["event"], r["athlete"]))
        hist = census.get((r["event"], r["athlete"]))
        v = None
        cat = r["category"]
        if (
            box
            and hist
            and box["position"] == hist["role"] == r["position"]
            and team_code(box["team"])
            == team_code(hist["team"])
            == team_code(r["team"])
            and team_code(box["opponent_team"])
            == team_code(hist["opponent"])
            == team_code(r["opponent"])
        ):
            raw = box[
                {
                    "pass_yd": "passing_yards",
                    "rec_yd": "receiving_yards",
                    "rush_yd": "rushing_yards",
                }[cat]
            ]
            if raw not in ("", "NA") and hist["full"].get(cat) == int(raw):
                v = int(raw)
        side = (
            "unknown"
            if v is None
            else "more"
            if v > F(r["line"])
            else "less"
            if v < F(r["line"])
            else "push"
        )
        outcomes[side] += 1
        # Offline sufficient statistics. No raw market threshold, player name, actual yardage, or quote ladder.
        # Price-derived probabilities are required for reproducibility but do not identify component prices.
        share.append(
            {
                k: r[k]
                for k in (
                    "case",
                    "week",
                    "book",
                    "event",
                    "category",
                    "more",
                    "personal_fallback",
                )
            }
            | dict(
                athlete=hashlib.sha256(r["athlete"].encode()).hexdigest(),
                actual_side=side,
                error={m: str(F(n) - v) for m, n in r["points"].items()}
                if v is not None
                else {},
            )
        )
    orders = list(gz_records(folder / "prior-orders.ndjson.gz"))
    for r in orders:
        r.pop("clock")
    dump_rows(folder / "prior-case-metrics.ndjson.gz", share)
    dump_rows(folder / "prior-selected-identities.ndjson.gz", orders)
    edition = {
        "registration": PROTOCOL,
        "source_W1": BOOKS,
        "source_W12": SAMPLE,
        "funnel": lock,
        "available_outcomes": outcomes,
        "labels_weekly_sha256": sha(weekly_file),
        "uncertainty": "Single evaluation week per source; game blocks preserve all shared cases and ages. All comparisons exploratory. Sample drawn from publisher's documented examples. Total market coverage unknown.",
        "source_credit": "EndzoneAPI https://endzoneapi.com/data/player-props",
    }
    (folder / "prior-summary-input.json").write_bytes(encoded(edition))
    replay(folder, public)


def replay(folder, public):
    obj = json.loads((folder / "prior-summary-input.json").read_bytes())
    obj.update(
        summarize(
            list(gz_records(folder / "prior-case-metrics.ndjson.gz")),
            list(gz_records(folder / "prior-selected-identities.ndjson.gz")),
        )
    )
    public.write_bytes(encoded(obj))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["freeze", "score", "replay"])
    p.add_argument("folder", type=Path)
    p.add_argument("public", type=Path)
    p.add_argument("--evidence", type=Path)
    a = p.parse_args()
    if a.stage == "freeze":
        freeze(a.evidence, a.folder)
    elif a.stage == "score":
        score(a.evidence, a.folder, a.public)
    else:
        replay(a.folder, a.public)
