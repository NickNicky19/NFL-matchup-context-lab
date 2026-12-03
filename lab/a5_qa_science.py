"""Independently reduce the Audit 5 registered case panels using only Python's standard library."""

import argparse
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from statistics import fmean, median


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def close(x, y, tolerance=2e-12):
    require(
        math.isfinite(x) and math.isfinite(y) and abs(x - y) <= tolerance,
        f"Independent calculation differs: {x} versus {y}",
    )


def read(path):
    if str(path).endswith(".gz"):
        with gzip.open(path, "rt") as stream:
            return json.load(stream)
    return json.loads(path.read_bytes())


def normalized_keys(rows, keys):
    result = {}
    for r in rows:
        k = tuple(r[f] for f in keys)
        require(k not in result, "Duplicate original key in scientific panel")
        result[k] = r
    return result


def readlines(path):
    with gzip.open(path, "rb") as stream:
        h = hashlib.sha256()
        rows = []
        for line in stream:
            rows.append(json.loads(line))
            h.update(line)
    return rows, h.hexdigest()


def brier(probability, y):
    require(
        0 <= probability <= 1 and y in (0, 1), "Invalid binary probability or outcome"
    )
    return (probability - y) ** 2


def point_scores(points, truths):
    e = [x - y for x, y in zip(points, truths, strict=True)]
    return dict(
        mae=fmean(map(abs, e)), rmse=math.sqrt(fmean(x * x for x in e)), bias=fmean(e)
    )


def reference_laws(rows):
    # No labels or target-game covariates are arguments to this calculation.
    refs = {}
    for r in rows:
        origin, game, category, p = r
        if p is None:
            continue
        for cls in (None, category):
            refs.setdefault((origin, cls), defaultdict(list))[game].append(p)
    result = {}
    for origin, game, k, p in rows:
        key = origin, game, k, p
        if p is None:
            result[key] = (None, None, None, 0, 0)
            continue
        center = 0.5
        n = ng = 0
        for cls in (k, None):
            other = [v for g, v in refs[(origin, cls)].items() if g != game]
            scores = [v for group in other for v in group]
            if len(other) >= 3 and len(scores) >= 8:
                center = fmean(scores)
                n = len(scores)
                ng = len(other)
                break
        result[key] = ((p + 0.5) / 2, (1 + p - center) / 2, center, n, ng)
    return result


def probability(evidence, repo):
    old = read(evidence / "audit4/probability/diagnosis-cases.json.gz")["evaluation"]
    amendments = read(
        evidence / "audit4/probability/owner-h1-final-label-delta-v1.json.gz"
    )["rows"]
    p = evidence / "audit5/probability/fixed-cases.json.gz"
    rows = read(p)
    public = read(repo / "probability-results.json")
    protocol = read(repo / "probability-registration.json")
    require(
        digest(p.read_bytes()) == public["private_case_sha256"],
        "Wrong probability case seal",
    )
    require(
        len(rows) == len(old) == 2303 and len(amendments) == 83,
        "Wrong cumulative probability universe",
    )
    require(len({r["id"] for r in old}) == len(old), "Repeated probability index")
    lock = read(repo.parents[1] / "registry/probability-audit-inputs.json")[
        "pregrade/probabilities.json.gz"
    ]
    original = evidence / "probability-audit" / lock["revision"] / lock["path"]
    require(
        digest(original.read_bytes())
        == protocol["freeze"]["probabilities_sha256"]
        == lock["sha256"],
        "Original full C offer/law rows unbound",
    )
    rawrows = read(original)

    def fingerprint(key):
        return digest(
            json.dumps(
                key, sort_keys=True, separators=(",", ":"), allow_nan=False
            ).encode()
        )

    deltas = {r["id"]: r for r in amendments}
    require(len(deltas) == len(amendments), "Repeated corrected outcome key")

    def key(r):
        return r["origin"], r["g"], r["k"], r["laws"]["1_cal"]

    expected = reference_laws([key(r) for r in old])
    scope = Counter()
    matched = defaultdict(list)
    for raw, source, r in zip(rawrows, old, rows, strict=True):
        require(
            raw["id"] == r["id"]
            and fingerprint(
                [
                    raw[f]
                    for f in ("week", "g", "p", "k", "book", "line", "period", "origin")
                ]
            )
            == r["offer_sha256"],
            "Original C full offer or origin binding differs",
        )
        for name, triple in raw["probs"].items():
            require(
                (triple is None and r["laws"][name] is None)
                or (
                    triple is not None
                    and len(triple) == 3
                    and triple[1] == 0
                    and triple[2] == r["laws"][name]
                ),
                "C law class order or input changed",
            )
        require(
            all(
                source[f] == r[f]
                for f in (
                    "id",
                    "offer_sha256",
                    "origin",
                    "g",
                    "p",
                    "k",
                    "week",
                    "original",
                    "later",
                    "actual_original",
                    "actual_later",
                )
            ),
            "Frozen H1 identity, source clock or original grade changed",
        )
        for name, v in source["laws"].items():
            require(v == r["laws"][name], "Original H1 forecast silently changed")
        latest = source["later"]
        actual = source["actual_later"]
        if r["id"] in deltas:
            corrected = deltas[r["id"]]
            require(
                corrected["offer_identity_sha256"]
                == fingerprint(
                    [
                        raw[f]
                        for f in (
                            "week",
                            "origin",
                            "g",
                            "p",
                            "k",
                            "book",
                            "line",
                            "period",
                        )
                    ]
                ),
                "Corrected grade belongs to a different offer",
            )
            latest = {"DNP": "dnp", "OVER": 1, "UNDER": 0, "UNKNOWN": "unknown"}[
                corrected["final_statistical_verdict"]
            ]
            actual = corrected["final_statistic"]
        require(
            r["final"] == latest and r["actual_final"] == actual,
            "Final outcome differs from earlier edition plus source amendment",
        )
        q, z, c, n, ng = expected[key(r)]
        if q is None:
            require(
                r["laws"]["fixed_half_deviation"]
                is r["laws"]["same_issue_centered_half"]
                is None,
                "Unavailable source forecast received an invented challenger",
            )
        else:
            close(r["laws"]["fixed_half_deviation"], q)
            close(r["laws"]["same_issue_centered_half"], z)
            close(r["anchor_mean"], c)
            require(
                r["anchor_games"] == ng and r["anchor_rows"] == n,
                "Target game contaminated a leave-game-out probability anchor",
            )
        scope[(r["final"], q is not None)] += 1
        if type(r["final"]) is int and q is not None:
            for comp in public["primary"]:
                a, b = comp["candidate"], comp["baseline"]
                law = r["laws"]
                actual = r["final"]
                ca, cb = law[a], law[b]
                mass_a = ca if actual else 1 - ca
                mass_b = cb if actual else 1 - cb
                require(
                    mass_a > 0 and mass_b > 0,
                    "Zero-mass case requires explicit infinite log scoring",
                )
                matched[(a, b)].append(
                    (
                        brier(ca, actual) - brier(cb, actual),
                        math.log(mass_b / mass_a),
                        r["g"],
                        r["p"],
                        r["week"],
                    )
                )
    score = []
    for comp in public["primary"]:
        pair = comp["candidate"], comp["baseline"]
        v = matched[pair]
        n = len(v)
        delta = fmean(x[0] for x in v)
        log = fmean(x[1] for x in v)
        games = len({x[2] for x in v})
        require(
            (n, games, len({x[3] for x in v}))
            == (comp["cases"], comp["games"], comp["players"]),
            "Probability cohort disagreement",
        )
        close(delta, comp["binary_brier_difference"])
        close(log, comp["natural_log_loss_difference"])
        omit = [fmean(x[0] for x in v if x[4] != week) for week in {x[4] for x in v}]
        close(min(omit), comp["loo_brier_range"][0])
        close(max(omit), comp["loo_brier_range"][1])
        score.append(
            dict(
                candidate=pair[0],
                baseline=pair[1],
                scored=n,
                games=games,
                binary_brier_delta=delta,
                log_delta=log,
            )
        )
    return dict(
        registered=protocol["id"],
        rows=len(rows),
        source_corrected_rows=len(deltas),
        outcomes_and_forecasts={
            f"{status};forecast={present}": n for (status, present), n in scope.items()
        },
        cases_sha256=digest(p.read_bytes()),
        reference="Earlier public H1 study + fixed independent final delta; all target-game forecasts excluded from the leave-game-out mean.",
        primary=score,
    )


def discrete_law(pairs):
    out = {}
    for x, p in pairs:
        require(
            type(x) in (float, int)
            and math.isfinite(x)
            and math.isfinite(p)
            and 0 <= p <= 1
            and x not in out,
            "Invalid or duplicate discrete support",
        )
        out[x] = p
    close(math.fsum(out.values()), 1)
    return out


def crps(arm, y):
    law = discrete_law(arm["law"])
    points = sorted(law.keys() | {y})
    F = 0
    s = 0
    for left, right in zip(points, points[1:]):
        F += law.get(left, 0)
        s += (right - left) * (F - float(left >= y)) ** 2
    return s


def score(arm, y, metric):
    if metric == "crps":
        return crps(arm, y)
    p = arm["p"]
    require(
        len(p) == 3
        and all(math.isfinite(v) and 0 <= v <= 1 for v in p)
        and y in range(3),
        "Invalid regulation-half outcome or class mass",
    )
    close(sum(p), 1)
    return sum((v - (y == i)) ** 2 for i, v in enumerate(p))


def empirical(blocks, goal):
    law = Counter()
    for gamesize, biggest in blocks:
        law[biggest] += 1 / (1 + abs(goal - gamesize))
    s = math.fsum(law.values())
    return {x: v / s for x, v in law.items()}


def compare_law(arm, law):
    mine = discrete_law(arm["law"])
    require(
        mine.keys() == law.keys(), "Credited group maxima do not span original support"
    )
    for x in mine:
        close(mine[x], law[x])
    close(arm["point"], math.fsum(x * p for x, p in law.items()))


def expanded(evidence, repo):
    rows, sh = readlines(evidence / "audit5/expanded/study/case-forecasts.ndjson.gz")
    pre, ph = readlines(evidence / "audit5/expanded/w13-case-forecasts.ndjson.gz")
    p = read(repo / "expanded-results.json")
    f = read(repo / "expanded-w13-issue.json")
    reg = read(repo / "expanded-registration.json")
    host = read(repo / "expanded-w13-first-git.json")
    require(
        sh == p["case_ndjson_sha256"]
        and ph == f["case_ndjson_sha256"] == host["source_case_sha256"],
        "Unbound statistical distribution input",
    )
    fields = ("season", "week", "event", "team", "player", "role", "target", "period")
    hist = normalized_keys(rows, fields)
    frozen = normalized_keys(pre, fields)
    old, oldhash = readlines(
        evidence / "audit4/expanded/results/case-forecasts.ndjson.gz"
    )
    previous, origsh = readlines(
        evidence / "audit4/expanded/w13-case-forecasts.ndjson.gz"
    )
    require(
        oldhash == reg["prior_case_sha256"] and origsh == reg["prior_w13_sha256"],
        "Unbound original case records",
    )
    old = {
        k: r
        for k, r in normalized_keys(old, fields).items()
        if r["target"] in ("longest_reception", "halves_100") and r["period"] == "GAME"
    }
    previous = {
        k: r
        for k, r in normalized_keys(previous, fields).items()
        if r["target"] == "longest_reception" and r["period"] == "GAME"
    }
    require(
        old.keys() == hist.keys()
        and previous.keys() == frozen.keys()
        and not (hist.keys() & frozen.keys()),
        "Eligible original cohort differs in the successor",
    )
    for obs, new in ((old, hist), (previous, frozen)):
        for k in obs:
            original = obs[k]
            later = new[k]
            require(
                all(
                    later["forecasts"][arm] == v
                    for arm, v in original["forecasts"].items()
                )
                and original["prior_player_events"] == later["prior_player_events"],
                "Saved reference distribution or earlier player membership changed",
            )
            if "actual" in original:
                require(
                    original["actual"] == later["actual"]
                    and original["outcome_state"] == later["outcome_state"],
                    "Historical labels changed",
                )
            else:
                require(
                    "actual" not in later and "outcome_state" not in later,
                    "Outcome leaked into prospective forecast",
                )
    players = read(evidence / "audit4/expanded/derived_players.json")
    source = normalized_keys(players, ("season", "event", "team", "gsis_id"))
    require(
        all(r["appearance"] == "Positive offensive participation" for r in players),
        "Unknown participation in exposure population",
    )

    @lru_cache(None)
    def volume(s, w, role, defense):
        group = [
            r
            for r in players
            if r["season"] == s
            and r["position"] == role
            and r["week"] < w
            and (defense is None or r["opponent"] == defense)
            and r["periods"]["FULL"]["rec"] is not None
            and r["periods"]["FULL"]["rec"] > 0
        ]
        return (
            sum(r["periods"]["FULL"]["rec"] for r in group),
            len(group),
            {r["event"] for r in group},
        )

    verified = Counter()
    for r in rows + pre:
        own = {r["team"], r["opponent"]}
        yr, wk, away, home = r["event"].split("_")
        require(
            own == {("LAR" if code == "LA" else code) for code in (away, home)}
            and (int(yr), int(wk)) == (r["season"], r["week"])
            and r["latest_feature_week"] == r["week"] - 1,
            "Wrong target event or feature cutoff",
        )
        if r["target"] == "halves_100":
            continue
        earlier = r["prior_player_events"]
        require(
            len(earlier) == len(set(earlier)) <= 8,
            "Duplicate or out-of-range game block history",
        )
        blocks = []
        seen = []
        past = []
        for g in earlier:
            src = source[(r["season"], g, r["team"], r["player"])]
            past.append(src["week"])
            require(
                src["week"] < r["week"] and src["position"] == r["role"],
                "Future or incompatible role in game block history",
            )
            catches = src["plays"]["longest_reception"]
            count = src["periods"]["FULL"]["rec"]
            require(
                count == len(catches),
                "Credited catch sequence disagrees with box denominator",
            )
            if catches:
                require(
                    src["longest_reception"] == max(catches),
                    "Source maximum differs from signed credited plays",
                )
                blocks.append((count, max(catches)))
                seen.append(g)
        require(
            past == sorted(past) and len(past) == len(set(past)),
            "Earlier official player appearances are out of order",
        )
        info = r["feature_evidence"]
        require(
            seen == info["positive_prior_events"], "Earlier positive-catch mask differs"
        )
        available = len(blocks) >= 3 and sum(x[0] for x in blocks) >= 10
        fore = r["forecasts"]
        require(
            available == bool(fore.get("own_volume_game_blocks")),
            "Team case eligibility depends on a target-game outcome",
        )
        if available:
            own = fmean(n for n, _ in blocks[-3:])
            compare_law(fore["own_volume_game_blocks"], empirical(blocks, own))
            verified["own_volume"] += 1
            sn, pn, _ = volume(r["season"], r["week"], r["role"], None)
            on, dn, events = volume(r["season"], r["week"], r["role"], r["opponent"])
            require(
                events == set(info["opponent_events"]),
                "Opponent exposure includes a wrong game",
            )
            require(
                (len(events) >= 3) == bool(fore.get("opponent_volume_game_blocks")),
                "Opponent exposure support mask differs",
            )
            if len(events) >= 3:
                rate = sn / pn
                ratio = min(1.25, max(0.75, (on + 10 * rate) / (dn + 10) / rate))
                opp = empirical(blocks, own * ratio)
                compare_law(fore["opponent_volume_game_blocks"], opp)
                iid = discrete_law(fore["count_mixture_max"]["law"])
                blend = {
                    x: (iid.get(x, 0) + opp.get(x, 0)) / 2
                    for x in iid.keys() | opp.keys()
                }
                compare_law(fore["iid_opponent_block_half_blend"], blend)
                verified["matchup_and_blend"] += 1
    results = []
    for comp in p["primary"]:
        a, b, t, s, metric = [
            comp[f] for f in ("candidate", "baseline", "target", "season", "metric")
        ]
        frame = [r for r in rows if (r["target"], r["season"]) == (t, s)]
        available = [r for r in frame if a in r["forecasts"] and b in r["forecasts"]]
        both = [r for r in available if r["actual"] is not None]
        require(
            (len(frame), len(available), len(both))
            == (comp["frame"], comp["both_forecasts"], comp["both_scored"]),
            "Expanded evaluation population changed",
        )
        changes = [
            score(r["forecasts"][a], r["actual"], metric)
            - score(r["forecasts"][b], r["actual"], metric)
            for r in both
        ]
        diff = fmean(changes)
        close(diff, comp["delta"])
        results.append(
            dict(
                season=s,
                contrast=comp["contrast"],
                metric=metric,
                eligible=len(frame),
                available=len(available),
                known=len(both),
                games=len({r["event"] for r in both}),
                delta=diff,
            )
        )
    return dict(
        registration=reg["id"],
        matched_original_historical_keys=len(hist),
        matched_original_prospective_keys=len(frozen),
        historical_case_sha256=sh,
        prospective_case_sha256=ph,
        forecast_only_role_and_volume_checks=dict(verified),
        historical_source_player_games=len(source),
        primary=results,
    )


def consensus(evidence, repo):
    protocol = read(repo / "advanced-registration.json")
    pub = read(repo / "advanced-results.json")
    paths = {
        "provider_cases.json": evidence / "audit3/result/provider_cases.json",
        "role_peer_cases.json": evidence / "audit3/result/role_peer_cases.json",
        "provider-grades.json": evidence
        / "audit4/integrity/result/provider-grades.json",
    }
    require(
        all(digest(f.read_bytes()) == protocol["sources"][k] for k, f in paths.items()),
        "Unbound point or grade source",
    )
    fields = ("week", "event", "player_id", "category")
    t = normalized_keys(read(paths["provider_cases.json"]), fields)
    p = normalized_keys(read(paths["role_peer_cases.json"]), fields)
    grades = read(paths["provider-grades.json"])
    y = {tuple(r["key"]): r for r in grades}
    new, sealed = readlines(evidence / "audit5/advanced/strong-provider-cases.jsonl.gz")
    s = normalized_keys(new, fields)
    require(
        len(grades) == len(y)
        and s.keys() == y.keys() == t.keys() == p.keys()
        and sealed == pub["case_sha256"],
        "Unequal numerical cohort or repeated key",
    )
    out = []
    for comp in pub["comparison"]:
        cat = comp["category"]
        frame = [k for k in y if k[-1] == cat]
        issued = []
        known = []
        for k in frame:
            x, b, g = t[k], p[k], y[k]
            row = s[k]
            a = x.get("tactical")
            c = b.get("equal_game")
            available = a is not None and c is not None
            if available:
                require(
                    b["distinct_peer_games"] >= 3
                    and x["prior_defense_games"] >= 3
                    and x["last_feature_week"] == b["last_feature_week"] == k[0] - 1,
                    "Insufficient or future opponent evidence",
                )
                require(
                    all(
                        x[f] == b[f]
                        for f in (
                            "team",
                            "opponent",
                            "gsis",
                            "position",
                            "none",
                            "half",
                            "full",
                            "book",
                            "line",
                        )
                    )
                    and bool(x["gsis"]),
                    "Invalid joined forecast identities",
                )
                point = median((x["none"], a, c))
                close(point, row["median"])
                issued.append(k)
                if g["after"] == "numeric":
                    require(
                        row["actual"] == g["new_actual"]
                        and all(
                            x[f] == g[f]
                            for f in ("none", "half", "full", "line", "book")
                        ),
                        "Unbound scored actual or forecast",
                    )
                    known.append(
                        (
                            k,
                            g["new_actual"],
                            {
                                "none": x["none"],
                                "half": x["half"],
                                "full": x["full"],
                                "median": point,
                                "tactical": a,
                                "equal_game": c,
                            },
                        )
                    )
            else:
                require(
                    row["median"] is None,
                    "An unsupported component generated a median estimate",
                )
        require(
            (len(frame), len(issued), len(known))
            == (
                comp["eligible"]["cases"],
                comp["available"]["cases"],
                comp["scoring"]["cases"],
            ),
            "Matched strong baseline mask differs",
        )
        scores = {
            m: point_scores([v[2][m] for v in known], [v[1] for v in known])
            for m in comp["scores"]
        }
        for m, stats in scores.items():
            for k, val in stats.items():
                close(val, comp["scores"][m][k], 0.00000051)
        delta = scores["median"]["mae"] - scores["none"]["mae"]
        close(delta, comp["median_minus_comparator"]["none"]["delta_mae"], 0.00000051)
        out.append(
            dict(
                category=cat,
                eligible=len(frame),
                issued=len(issued),
                matched=len(known),
                games=len({r[0][1] for r in known}),
                median_minus_raw_mae=delta,
                metrics=scores,
            )
        )
    return dict(
        registration=protocol["id"],
        all_provider_keys=len(y),
        source_sha256=protocol["sources"],
        case_sha256=sealed,
        comparisons=out,
    )


def ratio_bound(known, optional, smallest):
    """Root of sum(loss - mean)=0. An ungraded row contributes only when it improves that endpoint."""
    require(known, "Missing all common decisive cases")
    a = fmean(known)
    if not optional:
        return a
    low = min(a, *optional)
    high = max(a, *optional)
    select = min if smallest else max
    for _ in range(70):
        candidate = (low + high) / 2
        sign = len(known) * (a - candidate) + math.fsum(
            select(0, value - candidate) for value in optional
        )
        if sign > 0:
            low = candidate
        else:
            high = candidate
    return (low + high) / 2


def loss_bounds(evidence, repo):
    public = read(repo / "unresolved-bounds.json")
    pts = read(evidence / "audit4/integrity/result/provider-grades.json")
    h = read(evidence / "audit5/probability/fixed-cases.json.gz")
    summary = {}
    inputs = Counter()
    for family, records in [("point", pts), ("probability", h)]:
        for panel in public[family]:
            eligible = available = dnp = 0
            known = []
            lo = []
            hi = []
            games = set()
            players = set()
            weeks = set()
            cat, arm, metric = [panel[f] for f in ("category", "challenger", "metric")]
            for r in records:
                if family == "point":
                    w, g, p, k = r["key"]
                    observed = r["new_actual"]
                    state = r["after"]
                    candidate, control = r[arm], r["none"]
                else:
                    w, g, p, k = r["week"], r["g"], r["p"], r["k"]
                    state = r["final"]
                    observed = state if type(state) is int else None
                    candidate, control = r["laws"][arm], 0.5
                if cat not in ("all", k):
                    continue
                eligible += 1
                if candidate is None:
                    continue
                available += 1
                if state == "dnp":
                    dnp += 1
                    continue
                if family == "point":
                    # Absolute-loss difference is monotone between the two forecasts; outside it is constant.
                    # Check each integer on this finite representative grid, enabling signed yards.
                    def delta(y):
                        return abs(candidate - y) - abs(control - y)

                    possible = (
                        math.floor(min(candidate, control)) - 1,
                        math.ceil(max(candidate, control)) + 1,
                    )
                    if k not in ("pass_yd", "rush_yd", "rec_yd", "rush_rec_yd"):
                        possible = (max(0, possible[0]), max(0, possible[1]))
                    x0, x1 = possible
                    extremal = (
                        [delta(z) for z in range(x0, x1 + 1)]
                        if observed is None
                        else None
                    )
                else:

                    def delta(y):
                        if metric == "binary_brier":
                            return brier(candidate, y) - brier(control, y)
                        p_candidate = candidate if y else 1 - candidate
                        require(
                            0 < p_candidate <= 1, "Strict log probability has zero mass"
                        )
                        return math.log(0.5 / p_candidate)

                    extremal = [delta(0), delta(1)] if observed is None else None
                if observed is None:
                    require(
                        state == "unknown",
                        "Unqualified disposition in uncertainty bound",
                    )
                    lo.append(min(extremal))
                    hi.append(max(extremal))
                else:
                    known.append(delta(observed))
                    games.add(g)
                    players.add(p)
                    weeks.add(w)
            require(
                (
                    eligible,
                    available,
                    dnp,
                    len(known),
                    len(lo),
                    len(games),
                    len(players),
                    len(weeks),
                )
                == tuple(
                    panel[f]
                    for f in (
                        "eligible",
                        "available",
                        "statistical_dnp",
                        "scored",
                        "unknown",
                        "scored_games",
                        "scored_players",
                        "scored_weeks",
                    )
                ),
                "Unknown versus absent forecast uncertainty population differs",
            )
            obs = fmean(known)
            lower = ratio_bound(known, lo, True)
            upper = ratio_bound(known, hi, False)
            for value, field in (
                (obs, "observed_delta"),
                (lower, "lower"),
                (upper, "upper"),
            ):
                close(value, panel[field])
            inputs[family] += 1
            if cat == "all" and arm == "1_cal" and metric == "binary_brier":
                summary = dict(
                    eligible=eligible,
                    available=available,
                    decided=len(known),
                    unknown=len(lo),
                    statistical_dnp=dnp,
                    games=len(games),
                    known_brier_delta=obs,
                    all_completion_range=[lower, upper],
                )
    return dict(
        point_panels=inputs["point"],
        probability_panels=inputs["probability"],
        pooled_full_calibrated_minus_neutral=summary,
        scope="All integer point-loss and binary probability-loss bounds were checked using an independent optional-DNP fractional optimization. These are finite-population missing-label bounds, separate from sampling uncertainty.",
    )


def all_results(evidence, root):
    repo = root / "reports/audit5"
    return dict(
        schema="independent-fixed-method-reference/1",
        scope="Three preregistered, development-exposed scientific comparisons. Binary Over Brier, three-class sum Brier and discrete-yardage CRPS keep their original units. No training or venue qualification.",
        numerical=consensus(evidence, repo),
        probability=probability(evidence, repo),
        expanded=expanded(evidence, repo),
        missing_outcomes=loss_bounds(evidence, repo),
        limitations="The score and mask reducers are independent code. The shared source cases and previously recovered statistical labels are common evidence. Statistical credits, sampling interval estimates and original historical availability are not independently certified at every upstream step.",
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--evidence", required=True, type=Path)
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--report", type=Path, required=True)
    opt = ap.parse_args()
    result = all_results(opt.evidence, opt.root)
    opt.report.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(
        json.dumps(
            {
                k: len(result[k][field])
                for k, field in [
                    ("numerical", "comparisons"),
                    ("probability", "primary"),
                    ("expanded", "primary"),
                ]
            }
        )
    )
