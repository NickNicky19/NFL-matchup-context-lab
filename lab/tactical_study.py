"""Preregistered no-fit, week-frozen tactical baselines on the reviewed literal provider panel."""

from collections import Counter, defaultdict
from math import sqrt
from random import Random
from statistics import mean
import json

from . import tactical_inputs as src
from .tactical_credits import num, team

CATEGORIES = ("pass_yd", "rush_yd", "rec_yd")
ARMS = ("none", "half", "full", "global", "tactical", "v0", "pilot", "venue")
INPUTS = {
    "matched-panel.json": "36f985ff6b4457d54d44f31e5198c25d3f508c10176a975e2f426b2ece7fe606",
    "player-game-impacts.json": "0d98286c39f35ead3dbe8d4b9b0756ed05c6de13cf44a53cf633a4130ecc2f2b",
    "later-participation-grading.json": "5831aacd63752769cceed164096fc4a7b49779e639752a71ec36393a21deb7ea",
    "stat-overlay.json": "9c9dd61173bd6e7bb66713e7409634268cd176ef1c1f5d7eb67388d1b6df1431",
}


def locked(cache, name):
    raw = (cache / name).read_bytes()
    if src.digest(raw) != INPUTS[name]:
        raise ValueError("Retained scientific input digest mismatch: " + name)
    return json.loads(raw)


def provider_cases(cache):
    rows = locked(cache, "matched-panel.json")
    extra = locked(cache, "later-participation-grading.json")
    numeric = {tuple(r["key"]): r["value"] for r in extra["numeric"]}
    dnp = {tuple(r["key"]) for r in extra["dnp"]}
    for r in locked(cache, "player-game-impacts.json"):
        if r["arm"] == "components" and r["later_actual"] is not None:
            key = tuple(r["key"])
            if key in numeric and numeric[key] != r["later_actual"]:
                raise ValueError("Contradictory corrected outcome")
            numeric[key] = r["later_actual"]
    seen = set()
    for r in rows:
        key = tuple(r[k] for k in ("week", "event", "player_id", "category"))
        if key in seen:
            raise ValueError("Duplicate historical case")
        seen.add(key)
        if key[:3] in dnp:
            if r["actual"] is not None:
                raise ValueError("DNP conflicts with numeric result")
            r["grade"] = "dnp"
        elif r["actual"] is None and key in numeric:
            r["actual"] = numeric[key]
            r["grade"] = "repaired"
    if (len(rows), sum(r["actual"] is not None for r in rows), sum(r["grade"] == "dnp" for r in rows)) != (
        8664,
        7159,
        20,
    ):
        raise ValueError("Repaired outcome population disagrees with prior audit")
    return rows


class History:
    def __init__(self):
        self.opportunities = Counter()
        self.yards = Counter()
        self.games = defaultdict(set)
        self.bins = defaultdict(set)
        self.latest_week = 0

    def learn_week(self, wk, events, home):
        if wk != self.latest_week + 1:
            raise ValueError("Learn weeks in chronological order")
        for w, g, t, o, p, cat, b, y in sorted(events):
            if w != wk:
                raise ValueError("Future or inconsistent play in source week")
            venue = "home" if home[g] == o else "away"
            for key in [
                ("player", p, t, cat),
                ("opponent", o, cat),
                ("league", cat),
                ("venue", o, venue, cat),
                ("venue-league", venue, cat),
            ]:
                self.games[key].add(g)
                self.bins[key].add(b)
                for group in ("all", b):
                    self.opportunities[key, group] += 1
                    self.yards[key, group] += y
        self.latest_week = wk

    def rate(self, key, b):
        n = self.opportunities[key, b]
        return self.yards[key, b] / n if n else None

    def issue(self, wk, p, t, o, cat, venue):
        if wk != self.latest_week + 1:
            raise ValueError("Forecast attempted at a nonfrozen week")
        player = ("player", p, t, cat)
        defense = ("opponent", o, cat)
        league = ("league", cat)
        games = len(self.games[defense])
        pn = self.opportunities[player, "all"]
        pg = len(self.games[player])
        detail = dict(
            prior_player_games=pg,
            prior_player_opportunities=pn,
            prior_defense_games=games,
            last_feature_week=self.latest_week,
        )
        dr, lr = self.rate(defense, "all"), self.rate(league, "all")
        if pg < 3 or pn < 10 or games < 3 or dr is None or lr is None or lr <= 0:
            return detail
        raw = dr / lr
        weighted = 0
        fallback = 0
        for b in sorted(self.bins[player]):
            by = self.rate(league, b)
            op = self.rate(defense, b)
            n = self.opportunities[player, b]
            if self.opportunities[defense, b] < 10 or by is None or by <= 0 or op is None:
                rr = raw
                fallback += n
            else:
                rr = op / by
            weighted += n * rr / pn

        def shrink(x, n):
            return max(0.75, min(1.25, 1 + (x - 1) * n / (n + 8)))

        detail.update(
            global_factor=shrink(raw, games), tactical_factor=shrink(weighted, games), fallback_opps=fallback
        )
        vkey = ("venue", o, venue, cat)
        vl = self.rate(("venue-league", venue, cat), "all")
        vr = self.rate(vkey, "all")
        vg = len(self.games[vkey])
        if vg >= 3 and vl is not None and vl > 0 and vr is not None:
            detail["venue_factor"] = shrink(vr / vl, vg)
        return detail


def interval(cases, baseline, arm, unit, alpha=0.05 / 3):
    groups = defaultdict(list)
    for r in cases:
        y = r["actual"]
        groups[r[unit]].append(abs(r[arm] - y) - abs(r[baseline] - y))
    totals = [(sum(groups[k]), len(groups[k])) for k in sorted(groups)]
    if len(totals) < 2:
        return [None, None]
    rng = Random(20261203)
    boot = []
    for _ in range(1000):
        draw = rng.choices(totals, k=len(totals))
        boot.append(sum(s for s, n in draw) / sum(n for s, n in draw))
    boot.sort()
    return [round(boot[int(alpha / 2 * 999)], 5), round(boot[-1 - int(alpha / 2 * 999)], 5)]


def issue_rows(plays, case_rows, archives, ledger):
    byweek = defaultdict(list)
    targets = defaultdict(list)
    for play in plays:
        byweek[play[0]].append(play)
    for r in case_rows:
        targets[r["week"]].append(r)
    histories = History()
    rows = []
    home = {g: team(r["home_team"]) for g, r in ledger.games.items()}
    for wk in range(1, 13):
        for raw in targets[wk]:
            r = dict(raw)
            key = (wk, r["event"], r["player_id"])
            r.update(global_factor=None, tactical_factor=None, global_point=None, tactical=None, venue=None)
            r["global"] = None
            if r["category"] in CATEGORIES and key in archives:
                t, o, pos = archives[key]
                g = ledger.espn.get(r["event"])
                p = ledger.sleeper.get((wk, t, r["player_id"]))
                if g and ledger.side(g, t, o) and p:
                    r.update(team=t, opponent=o, position=pos, gsis=p)
                    detail = histories.issue(wk, p, t, o, r["category"], "home" if home[g] == o else "away")
                    r.update(detail)
                    for arm in ("global", "tactical", "venue"):
                        if detail.get(arm + "_factor") is not None:
                            r[arm] = round(r["none"] * detail[arm + "_factor"], 2)
            if r.get("tactical") is not None and r["last_feature_week"] >= wk:
                raise ValueError("Current-week feature leakage")
            rows.append(r)
        histories.learn_week(wk, byweek[wk], home)
    return rows


def scored(rows):
    out = []
    for cat in sorted({r["category"] for r in rows}):
        source = [r for r in rows if r["category"] == cat]
        for arm in ARMS:
            if arm == "pilot" and cat != "pass_yd":
                continue
            if arm in ("global", "tactical", "venue") and cat not in CATEGORIES:
                continue
            fixed = [r for r in source if r["tactical"] is not None] if cat in CATEGORIES else source
            if arm == "v0":
                fixed = [r for r in fixed if r.get("v0_supported")]
            eligible = [r for r in fixed if r.get(arm) is not None]
            matched = [r for r in eligible if r["actual"] is not None]
            row = dict(
                category=cat,
                model=arm,
                source_eligible=len(source),
                matched_forecast_population=len(fixed),
                case_forecasts=len(eligible),
                missing_forecast=len(source) - len(eligible),
                source_outcomes=sum(r["actual"] is not None for r in source),
                known=len(matched),
                missing_outcome=sum(r["actual"] is None and r["grade"] != "dnp" for r in eligible),
                dnp=sum(r["grade"] == "dnp" for r in eligible),
                games=len({r["event"] for r in matched}),
                weeks=len({r["week"] for r in matched}),
                players=len({r["player_id"] for r in matched}),
                status="Development-exposed",
                season=2026,
            )
            if matched:
                err = [r[arm] - r["actual"] for r in matched]
                base = [r["none"] - r["actual"] for r in matched]
                row.update(
                    mae=round(mean(map(abs, err)), 5),
                    rmse=round(sqrt(mean(e * e for e in err)), 5),
                    bias=round(mean(err), 5),
                    raw_mae=round(mean(map(abs, base)), 5),
                    delta_raw=round(mean(abs(e) - abs(b) for e, b in zip(err, base)), 5),
                )
                if arm == "tactical":
                    for unit in ("event", "week"):
                        row[unit + "_low"], row[unit + "_high"] = interval(matched, "none", arm, unit)
                    row["delta_global"] = round(
                        mean(abs(r[arm] - r["actual"]) - abs(r["global"] - r["actual"]) for r in matched), 5
                    )
                counts = Counter()
                for r in eligible:
                    line = num(r["line"])
                    if line is None:
                        counts["no_line"] += 1
                        continue
                    if r[arm] == line:
                        counts["side_abstained"] += 1
                        continue
                    side = "over" if r[arm] > line else "under"
                    y = r["actual"]
                    state = (
                        "dnp"
                        if r["grade"] == "dnp"
                        else "unknown"
                        if y is None
                        else "push"
                        if y == line
                        else "win"
                        if (y > line) == (side == "over")
                        else "loss"
                    )
                    counts[side + "_" + state] += 1
                row.update(
                    {
                        k: counts[k]
                        for k in ["no_line", "side_abstained"]
                        + [
                            s + "_" + v
                            for s in ("over", "under")
                            for v in ("win", "loss", "unknown", "push", "dnp")
                        ]
                    }
                )
            out.append(row)
    return out
