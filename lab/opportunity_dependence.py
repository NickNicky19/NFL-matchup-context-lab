"""Earlier-week opportunity laws and a fixed covariance residual around literal provider yards."""

import argparse
from collections import Counter
from functools import lru_cache
from hashlib import sha256
import json
from math import isclose, isfinite, sqrt
from pathlib import Path
from statistics import mean

from .opportunity_allocation import credit_book, scenario_law
from .play_distribution import summarize
from .tactical_study import interval

ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "docs/registrations/opportunity-efficiency-dependence-v1.json"
REG_SHA = "9dceaa94f665e1327cad068b26506d946621be1a"
OPPORTUNITY = {"pass_yd": "pass_att", "rush_yd": "rush_att", "rec_yd": "rec_tgt"}
ARMS = ("none", "half", "full", "covariance_residual")


def unique(rows, fields):
    index = {tuple(r[k] for k in fields): r for r in rows}
    if len(index) != len(rows):
        raise ValueError(f"Duplicate identity {fields}")
    return index


def covariance_residual(samples):
    """Each triple is (weight, allocated opportunities, rate conditional on positive work)."""
    if not samples or not isclose(sum(w for w, _, _ in samples), 1, abs_tol=1e-10):
        raise ValueError("Incomplete scenario mass")
    if any(
        not isfinite(w)
        or not isfinite(n)
        or w < 0
        or n < 0
        or (rate is not None and not isfinite(rate))
        or (n > 0 and rate is None)
        for w, n, rate in samples
    ):
        raise ValueError("Invalid probability, opportunity, or conditional rate")
    mass = sum(w for w, n, _ in samples if n > 0)
    if mass == 0:
        return None
    count = sum(w * n for w, n, _ in samples)
    rate = sum(w * r for w, n, r in samples if n > 0) / mass
    joint = sum(w * n * r for w, n, r in samples if n > 0)
    return {
        "positive_mass": mass,
        "expected_opportunities": count,
        "conditional_rate": rate,
        "joint_yards": joint,
        "independent_yards": count * rate,
        "delta": joint - count * rate,
    }


def uniform(values):
    return [(n, freq / len(values)) for n, freq in sorted(Counter(values).items())]


class History:
    def __init__(self, teams, profiles, credits):
        self.sides = unique(teams, ("event", "team"))
        self.teams = sorted(teams, key=lambda r: (r["week"], r["event"], r["team"]))
        self.profiles = unique(profiles, ("event", "team", "gsis_id"))
        self.credits = credit_book(credits, {event for event, _ in self.sides})
        self.profile_rows = list(self.profiles.values())

    @lru_cache(maxsize=None)
    def league(self, wk, position, cat):
        return uniform(
            [
                p["periods"]["FULL"][cat]
                for p in self.profile_rows
                if p["week"] < wk
                and p["position"] == position
                and p["periods"]["FULL"].get(cat) is not None
                and self.sides[p["event"], p["team"]]["qualified"].get(cat)
            ]
        )

    @lru_cache(maxsize=None)
    def scenarios(self, wk, team, opp, cat):
        own = [r for r in self.teams if r["week"] < wk and r["team"] == team][-8:]
        against = [r for r in self.teams if r["week"] < wk and r["opponent"] == opp][
            -8:
        ]
        if min(len(own), len(against)) < 3:
            return None, "fewer than three earlier team games"
        if any(not r["qualified"].get(cat) for r in (*own, *against)):
            return None, "earlier team opportunity fails independent credit check"
        own_games = [
            (
                r["event"],
                r["periods"]["FULL"].get(cat, 0),
                self.credits[r["event"], r["team"], cat],
            )
            for r in own
        ]
        if any(not p.startswith("00-") for _, _, counts in own_games for p in counts):
            return None, "unbound own-team opportunity"
        against_games = [
            (r["event"], r["periods"]["FULL"].get(cat, 0)) for r in against
        ]
        named = sorted({p for _, _, counts in own_games for p in counts})
        return (own_games, scenario_law(own_games, against_games, named)), None

    def issue(self, wk, team, opp, player, pos, yards):
        if not all((team, opp, player, pos)):
            return {"status": "unbound player or team identity"}
        cat = OPPORTUNITY[yards]
        prepared, reason = self.scenarios(wk, team, opp, cat)
        if reason:
            return {"status": reason}
        own, law = prepared
        rates = {}
        counts = []
        details = []
        for event, _, credits in own:
            n = credits.get(player, 0)
            p = self.profiles.get((event, team, player))
            box = p["periods"]["FULL"] if p else {}
            y = box.get(yards)
            counts.append(n)
            if not self.sides[event, team]["qualified"].get(yards):
                return {"status": "incomplete earlier team yardage attribution"}
            if p and (box.get(cat) != n or y is None):
                return {"status": "incomplete earlier player credit or denominator"}
            if n and y is None:
                return {
                    "status": "earlier positive opportunity lacks qualified efficiency"
                }
            if not n and y not in (None, 0):
                return {"status": "earlier yardage without positive opportunity"}
            if n:
                rates[event] = y / n
            details.append([event, n, y])
        if len(rates) < 3:
            return {
                "status": "fewer than three positive earlier player games",
                "prior": details,
            }
        samples = [
            (w, vec.get(player, 0), rates.get(share)) for w, _, share, _, vec in law
        ]
        dep = covariance_residual(samples)
        mixed = [(n, w) for w, n, _ in samples]
        return {
            "status": "issued",
            "positive_games": len(rates),
            "prior": details,
            **dep,
            "laws": {
                "opponent_mixed": mixed,
                "own_eight": uniform(counts),
                "recent_four": uniform(counts[-4:]),
                "league_position_appearance": self.league(wk, pos, cat),
            },
        }

    def grade_opportunity(self, event, team, gsis, cat):
        side = self.sides.get((event, team))
        person = self.profiles.get((event, team, gsis))
        if not person or not side or not side["qualified"].get(cat):
            return None
        n = person["periods"]["FULL"].get(cat)
        if n is not None and n != self.credits[event, team, cat].get(gsis, 0):
            raise ValueError("Player opportunity differs from individual play credits")
        return n


def case_rows(panel, identities, history):
    panel_index = unique(panel, ("week", "event", "player_id", "category"))
    native_ids = unique(identities, ("week", "event", "player_id", "category"))
    games = {}
    for row in identities:
        k = row["week"], row["event"]
        if games.setdefault(k, row["nflverse_game"]) != row["nflverse_game"]:
            raise ValueError("External event binds to two NFL games")
    output = []
    for (wk, event, pid, yards), r in sorted(panel_index.items()):
        if yards not in OPPORTUNITY:
            continue
        team, opp, player, pos = (
            r.get(k) for k in ("team", "opponent", "gsis", "position")
        )
        game = games.get((wk, event))
        side = history.sides.get((game, team))
        if side and (side["opponent"], side["week"]) != (opp, wk):
            raise ValueError("Wrong opponent or week for adjudicated game")
        row = {
            k: r.get(k)
            for k in (
                "week",
                "event",
                "player_id",
                "gsis",
                "team",
                "opponent",
                "position",
                "category",
                "none",
                "half",
                "full",
                "grade",
                "line",
                "actual",
            )
        }
        row.update(
            nflverse_game=game,
            covariance_residual=None,
            opportunity_actual=None,
            count_provider=None,
            count_provider_source_status="no compatible provider count",
            opportunity_scores={},
        )
        feature = (
            history.issue(wk, team, opp, player, pos, yards)
            if side
            else {"status": "unbound event/team"}
        )
        laws = feature.pop("laws", None)
        row.update(feature)
        if laws:
            row["covariance_residual"] = r["none"] + row["delta"]
            cat = OPPORTUNITY[yards]
            n = history.grade_opportunity(game, team, player, cat)
            row["opportunity_actual"] = n
            if n is not None:
                if r["grade"] == "dnp":
                    raise ValueError(
                        "Statistical nonappearance conflicts with offensive appearance"
                    )
                row["opportunity_scores"] = {
                    arm: summarize(law, n) for arm, law in laws.items()
                }
            count = panel_index.get((wk, event, pid, cat))
            native = native_ids.get((wk, event, pid, cat))
            if (
                count
                and native
                and (native["gsis"], native["nflverse_game"], native["team"])
                == (player, game, team)
            ):
                if (
                    count["actual"] is not None
                    and n is not None
                    and count["actual"] != n
                ):
                    row["count_provider_source_status"] = (
                        "conflicting original and play-credit count"
                    )
                else:
                    row["count_provider"] = count["none"]
                    row["count_provider_source_status"] = "matched literal count"
        output.append(row)
    return output


def metrics(predictions, actuals):
    errors = [p - y for p, y in zip(predictions, actuals, strict=True)]
    return {
        "mae": mean(map(abs, errors)),
        "rmse": sqrt(mean(e * e for e in errors)),
        "bias": mean(errors),
    }


def direction_counts(rows, arm):
    states = Counter()
    for r in rows:
        f, y, line = r[arm], r["actual"], r["line"]
        if line is None or f == line:
            states["abstain"] += 1
        elif y == line:
            states["push"] += 1
        else:
            side = "over" if f > line else "under"
            states[f"{side}_{'win' if (f > line) == (y > line) else 'loss'}"] += 1
    return dict(sorted(states.items()))


def summarize_results(rows):
    yard_results, count_results = [], []
    for yards, cat in OPPORTUNITY.items():
        pool = [r for r in rows if r["category"] == yards]
        forecasts = [r for r in pool if r["covariance_residual"] is not None]
        matched = [r for r in forecasts if r["actual"] is not None]
        base = {
            "category": yards,
            "eligible": len(pool),
            "forecast_available": len(forecasts),
            "abstentions": len(pool) - len(forecasts),
            "known": sum(r["actual"] is not None for r in pool),
            "dnp": sum(r["grade"] == "dnp" for r in pool),
            "unknown": sum(r["grade"] == "unknown" for r in pool),
            "matched": len(matched),
            "games": len({r["event"] for r in matched}),
            "players": len({r["player_id"] for r in matched}),
            "weeks": len({r["week"] for r in matched}),
            "matched_grade_states": dict(Counter(r["grade"] for r in matched)),
            "forecast_status": dict(Counter(r["status"] for r in pool)),
        }
        for arm in ARMS:
            scores = metrics([r[arm] for r in matched], [r["actual"] for r in matched])
            base_mae = mean(abs(r["none"] - r["actual"]) for r in matched)
            primary = arm == "covariance_residual"
            loo = [
                mean(
                    abs(r[arm] - r["actual"]) - abs(r["none"] - r["actual"])
                    for r in matched
                    if r["week"] != w
                )
                for w in sorted({r["week"] for r in matched})
            ]
            yard_results.append(
                {
                    **base,
                    "model": arm,
                    **scores,
                    "delta_mae_vs_raw": scores["mae"] - base_mae,
                    "paired_game_interval": interval(matched, "none", arm, "event")
                    if primary
                    else None,
                    "week_omission_range": [min(loo), max(loo)],
                    "statistical_sides": direction_counts(matched, arm),
                }
            )
        graded = [r for r in forecasts if r["opportunity_actual"] is not None]
        for cohort, cases in (
            ("qualified offensive appearances", graded),
            (
                "compatible raw count provider",
                [r for r in graded if r["count_provider"] is not None],
            ),
        ):
            for arm in (
                "opponent_mixed",
                "own_eight",
                "recent_four",
                "league_position_appearance",
                "count_provider",
            ):
                if not cases or (
                    arm == "count_provider"
                    and cohort != "compatible raw count provider"
                ):
                    continue
                actuals = [r["opportunity_actual"] for r in cases]
                if arm == "count_provider":
                    estimates = [r["count_provider"] for r in cases]
                    crps = coverage = None
                else:
                    laws = [r["opportunity_scores"][arm] for r in cases]
                    estimates = [z["point"] for z in laws]
                    crps = mean(z["crps"] for z in laws)
                    coverage = mean(
                        z["p10"] <= y <= z["p90"]
                        for z, y in zip(laws, actuals, strict=True)
                    )
                count_results.append(
                    {
                        "category": cat,
                        "model": arm,
                        "cohort": cohort,
                        "eligible": len(pool),
                        "available_yardage_laws": len(forecasts),
                        "matched": len(cases),
                        "games": len({r["event"] for r in cases}),
                        "players": len({r["player_id"] for r in cases}),
                        "weeks": len({r["week"] for r in cases}),
                        **metrics(estimates, actuals),
                        "crps": crps,
                        "interval_coverage": coverage,
                    }
                )
    return yard_results, count_results


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    )
    return sha256(path.read_bytes()).hexdigest()


def replay(inputs, private, report):
    if private.resolve().is_relative_to(ROOT):
        raise ValueError(
            "Case-level offers require an owner-private destination outside the public repository"
        )
    registered = json.loads(REG.read_bytes())
    data = {}
    for name, checksum in registered["inputs_sha256"].items():
        b = (inputs / name).read_bytes()
        if sha256(b).hexdigest() != checksum:
            raise ValueError("Registered opportunity input has changed: " + name)
        data[Path(name).stem] = json.loads(b)
    hist = History(
        data["period_team_games"],
        data["period_player_games"],
        data["period_credit_plays"],
    )
    rows = case_rows(data["provider_cases"], data["native_cases"], hist)
    yard, count = summarize_results(rows)
    body_sha = dump(private / "opportunity_cases.json", rows)
    return dump(
        report,
        {
            "registration": registered["id"],
            "registration_commit": REG_SHA,
            "population": "2026 W6–12 development-exposed. Retrospectively retained play/box credits, no original pregame feature clock.",
            "original_provider_panel": 8664,
            "yardage_case_rows": len(rows),
            "private_case_sha256": body_sha,
            "inputs_sha256": registered["inputs_sha256"],
            "yardage": yard,
            "opportunities": count,
        },
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "private", "report"):
        ap.add_argument("--" + name, type=Path, required=True)
    args = ap.parse_args()
    print(replay(args.inputs, args.private, args.report))
