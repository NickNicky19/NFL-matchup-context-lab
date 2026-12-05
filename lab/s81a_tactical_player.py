"""Propagate a team target-budget difference through fixed earlier player shares and catch rates."""

from collections import Counter, defaultdict
from fractions import Fraction as F

from .peer_identity import team
from .s79_residual import ResidualBank, earlier_hits, frac, grade_eligible
from .s81_information_scores import intervals, probability, selection
from .s81a_tactical_team import point_stats


def shifted_laws(bank, r, delta):
    if bank.donors and (bank.season != r["season"] or bank.last_week >= r["week"]):
        raise ValueError("Wrong outcome donor season or week")
    raw = frac(r["literal_provider"])
    n = len(bank.errors)
    if raw is None or n < 20 or bank.games < 4:
        if r["original_law"] is not None:
            raise ValueError("Original law support unexpectedly lost")
        return {}
    snaps = frac(r["target_expected_snaps"])
    mag = max(abs(raw), 1)
    local = sorted(
        d.error
        for d in bank.by_role.get(r["role"], ())
        if snaps is not None
        and d.snaps is not None
        and abs(snaps - d.snaps) <= 15
        and mag <= 2 * max(abs(d.raw), 1) <= 4 * mag
    )

    def at(extra):
        gap = frac(r["line"]) - raw - extra
        pc = (earlier_hits(bank.errors, gap) + 1) / (n + 2)
        p = (earlier_hits(local, gap) + 16 * pc) / (len(local) + 16)
        return F(1, 4) + p / 2

    base = at(F(0))
    if not r["original_law"] or base != F(*r["original_law"][:2]):
        raise ValueError("Unchanged law differs from saved forecast")
    return dict(base=base, changed=at(delta), earlier=bank.prevalence)


def player_predictions(offers, teams, forecasts, players, donors):
    tid = {(r["event"], r["team"]): r for r in teams}
    contexts = {(r["event"], r["team"]): r for r in forecasts}
    history = defaultdict(list)
    for p in players:
        history[(p["season"], p["team"])].append(p)
    allocations = {}
    budgets = []
    banks = {}
    out = []
    for r in sorted(offers, key=lambda x: (x["week"], x["case_id"])):
        if r["category"] != "rec":
            continue
        t = team(r["team"])
        key = r["game"], t
        ctx = contexts.get(key)
        if (
            ctx is None
            or ctx["opponent"] != team(r["opponent"])
            or (ctx["season"], ctx["week"]) != (r["season"], r["week"])
        ):
            raise ValueError("Unmatched focal game/team/week/opponent")
        by = ctx["forecasts"]["rec_tgt"]
        if key not in allocations:
            prior = set(ctx["prior"])
            rows = [p for p in history[r["season"], t] if p["event"] in prior]
            if any(p["week"] >= r["week"] for p in rows):
                raise ValueError("Nonhistorical player opportunity")
            counts = defaultdict(list)
            for p in rows:
                # The source certifies positive offensive snaps OR an offensive statistical credit.
                counts[p["person"]].append(p)
            expected = {}
            team_counts = [tid[g, t]["rec_tgt"] for g in prior]
            total = (
                sum(team_counts) if all(x is not None for x in team_counts) else None
            )
            if total:
                for person, app in counts.items():
                    if len(app) < 2 or any(
                        p["targets"] is None or p["receptions"] is None for p in app
                    ):
                        continue
                    targets = sum(p["targets"] for p in app)
                    catches = sum(p["receptions"] for p in app)
                    if targets > 0:
                        expected[person] = (
                            F(targets, total),
                            F(catches, targets),
                            len(app),
                        )
            covered = sum(share for share, _, _ in expected.values())
            if covered > 1:
                raise ValueError("Named target shares exceed total team targets")
            budgets.append(
                dict(
                    event=key[0],
                    team=t,
                    week=r["week"],
                    offense_budget=by["offense"],
                    analog_budget=by["analog"],
                    named_share=covered,
                    remaining_share=1 - covered,
                    named=len(expected),
                )
            )
            allocations[key] = expected
        role = allocations[key].get(r["person"])
        shift = F(0)
        raw = frac(r["literal_provider"])
        item = {
            k: r[k]
            for k in (
                "case_id",
                "person",
                "game",
                "team",
                "week",
                "role",
                "strict",
                "statistical",
                "line",
                "full",
                "literal_provider",
                "category",
                "season",
                "source_revision",
                "issued_at",
            )
        }
        if role:
            share, rate, app = role
            a, b = by["offense"] * share, by["analog"] * share
            shift = (b - a) * rate
            item.update(
                targets_base=a,
                targets_changed=b,
                earlier_share=share,
                earlier_rate=rate,
                appearances=app,
            )
        item.update(
            shift=shift,
            provider_adjusted=raw + shift if raw is not None else None,
            analog_supported=by["n_donors"] >= 2,
            player_supported=bool(role),
        )
        wk = r["week"]
        if wk not in banks:
            banks[wk] = ResidualBank(
                [
                    d
                    for d in donors
                    if d.season == r["season"] and d.week < wk and d.category == "rec"
                ]
            )
        item.update(shifted_laws(banks[wk], r, shift))
        out.append(item)
    return out, budgets


def score(preds, grades, players):
    grade = {r["case_id"]: r for r in grades}
    if len(grade) != len(grades) or len(preds) != len({r["case_id"] for r in preds}):
        raise ValueError("Duplicate label or case")
    finals = {(p["event"], p["team"], p["person"]): p for p in players}
    if len(players) != len(finals):
        raise ValueError("Duplicate credited player-game")
    joined = []
    for item in preds:
        r = dict(item)
        g = grade[r["case_id"]]
        actual = g["actual"]
        state = g["statistical_side"]
        expected = (
            ("dnp" if g["source_state"] == "statistical DNP" else "unknown")
            if actual is None
            else (
                "over"
                if actual > r["line"]
                else "under"
                if actual < r["line"]
                else "push"
            )
        )
        if expected != state:
            raise ValueError("Changed exact source term or label")
        r.update(
            actual=actual,
            state=state,
            qualifies=grade_eligible(g) and state in ("over", "under"),
        )
        joined.append(r)
    stats, effects, selections, orders, points, cohorts = [], [], [], [], [], []
    for name, rows in (
        ("original-statistical-terms", joined),
        ("s80-broad", [r for r in joined if r["statistical"]]),
        ("s80-strict-both-side", [r for r in joined if r["strict"]]),
    ):
        for pop, subset in (
            ("full-fallback", rows),
            (
                "supported",
                [r for r in rows if r["player_supported"] and r["analog_supported"]],
            ),
        ):
            metrics, effect = probability(subset, name, "rec", pop)
            stats.extend(metrics)
            effect.pop("point_sources")
            effect.pop("point_law_shared")
            effects.append(effect)
            lists, trace = selection(subset, name, "rec", pop)
            selections.extend(lists)
            orders.extend(trace)
            keys = defaultdict(list)
            for r in subset:
                keys[(r["game"], team(r["team"]), r["person"])].append(r)
            counts = Counter()
            errors = defaultdict(list)
            ids = defaultdict(list)
            for k, group in keys.items():
                a = group[0]
                p = finals.get(k)
                if p is None:
                    counts["no_positive_offensive_profile"] += 1
                    continue
                if any(x["role"] != p["role"] for x in group):
                    counts["role_mismatch_with_period_credit"] += 1
                    continue
                if "targets_base" in a and p["targets"] is not None:
                    for met in ("targets_base", "targets_changed"):
                        errors[met].append(float(a[met] - p["targets"]))
                        ids[met].append((k, a["week"]))
                verified = {x["actual"] for x in group if x["qualifies"]}
                if len(verified) != 1 or verified != {p["receptions"]}:
                    counts["unknown_or_disagreeing_reception_label"] += 1
                    continue
                for met in ("literal_provider", "provider_adjusted"):
                    values = {frac(x[met]) for x in group}
                    if len(values) == 1 and None not in values:
                        errors[met].append(float(values.pop() - p["receptions"]))
                        ids[met].append((k, a["week"]))
                    else:
                        counts[met + "_incompatible_multiple_values"] += 1
            for met, vals in errors.items():
                points.append(
                    dict(
                        mask=name,
                        population=pop,
                        method=met,
                        athletes=len({k[-1] for k, w in ids[met]}),
                        games=len({k[0] for k, w in ids[met]}),
                        weeks=sorted({w for k, w in ids[met]}),
                        **point_stats(vals),
                    )
                )
            for base, changed in (
                ("targets_base", "targets_changed"),
                ("literal_provider", "provider_adjusted"),
            ):
                if ids[base] != ids[changed]:
                    raise ValueError("Unmatched numerical comparison units")
                if not ids[base]:
                    continue
                bgame, bweek = (
                    defaultdict(lambda: [0.0, 0]),
                    defaultdict(lambda: [0.0, 0]),
                )
                for (k, w), x, y in zip(ids[base], errors[base], errors[changed]):
                    for bucket, idx in ((bgame, k[0]), (bweek, w)):
                        bucket[idx][0] += abs(y) - abs(x)
                        bucket[idx][1] += 1
                for m in reversed(points):
                    if (
                        m["mask"] == name
                        and m["population"] == pop
                        and m["method"] == changed
                    ):
                        m.update(
                            comparator=base,
                            paired_mae_game_interval=intervals(bgame),
                            paired_mae_week_interval=intervals(bweek),
                        )
                        break
            cohorts.append(
                dict(
                    mask=name,
                    population=pop,
                    offers=len(subset),
                    football_player_games=len(keys),
                    player_gate=sum(r["player_supported"] for r in subset),
                    analog_gate=sum(r["analog_supported"] for r in subset),
                    positive_use_decisive=sum(r["qualifies"] for r in subset),
                    statistical_outcomes=dict(Counter(r["state"] for r in subset)),
                    law_available=sum("base" in r for r in subset),
                    changed_p=sum(
                        "base" in r and r["base"] != r["changed"] for r in subset
                    ),
                    changed_direction=sum(
                        "base" in r
                        and (r["base"] > F(1, 2)) - (r["base"] < F(1, 2))
                        != (r["changed"] > F(1, 2)) - (r["changed"] < F(1, 2))
                        for r in subset
                    ),
                    point_exclusions=counts,
                )
            )
    return dict(
        probability=stats,
        probability_differences=effects,
        selection=selections,
        points=points,
        player_coverage=cohorts,
    ), orders
