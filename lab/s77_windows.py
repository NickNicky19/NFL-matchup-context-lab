"""Registered earlier-only player and defense history controls at original statistical thresholds."""

from __future__ import annotations

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
from statistics import median
from tempfile import NamedTemporaryFile

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
REG = ROOT / "reports/section77/windows-registration.json"
REG_SHA = "e748721666c53709aa2d075672800338b93376f7244531bad77990b943716420"
SCIENTIFIC_COMMIT = "6b3a8b91a71e2b20bcf36b0877d92db770c54d11"
POSITIONS = ("QB", "RB", "WR", "TE")
CALENDAR = (*range(2, 13), 0)
PRIMARY = ("window-c08-combined", "window-c08-player", "saved-raw")
CATS = (
    "pass_yd",
    "pass_td",
    "pass_cmp",
    "pass_att",
    "pass_int",
    "rush_yd",
    "rush_att",
    "rec",
    "rec_yd",
    "rush_rec_yd",
    "anytime_td",
    "fpts",
)


def number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def encode(x):
    return (
        json.dumps(
            x,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
        + b"\n"
    )


def gz_records(path):
    with gzip.open(path, "rt") as f:
        for line in f:
            yield json.loads(line)


def put(path, records, immutable=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        dir=path.parent, delete=False, prefix=".pending-"
    ) as binary:
        tmp = Path(binary.name)
        try:
            with gzip.GzipFile(
                filename="", mode="wb", fileobj=binary, mtime=0, compresslevel=3
            ) as f:
                for record in records:
                    f.write(encode(record))
            binary.flush()
            os.fsync(binary.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    if immutable:
        try:
            os.link(tmp, path)
        except FileExistsError:
            if digest(path) != digest(tmp):
                raise ValueError("Existing frozen research output differs")
        finally:
            tmp.unlink(missing_ok=True)
    else:
        os.replace(tmp, path)


@dataclass(frozen=True)
class Sample:
    week: int
    event: str
    club: str
    opponent: str
    player: str
    role: str
    snaps: float | None
    expected: float | None
    values: dict


@dataclass(frozen=True)
class Law:
    values: tuple
    cdf: tuple
    mean: float | None
    known: int
    eligible: int
    games: int
    blocks: int
    ess: float
    workload_missing: int
    reason: str | None = None

    def at(self, threshold):
        if self.mean is None:
            return None
        left = bisect_left(self.values, threshold)
        right = bisect_right(self.values, threshold)
        lower = self.cdf[left - 1] if left else 0.0
        thru = self.cdf[right - 1] if right else 0.0
        return (self.mean, max(0.0, 1.0 - thru), lower, max(0.0, thru - lower))

    @staticmethod
    def missing(reason, eligible=0, known=0, games=0, blocks=0, nmissing=0):
        return Law((), (), None, known, eligible, games, blocks, 0.0, nmissing, reason)


def empirical(
    blocks, cat, by_game, minimum, half_life=None, workload=None, workload_kind=None
):
    """Each input block is a real earlier game, including an empty or partially unknown game."""
    values = Counter()
    weights = []
    eligible = known = games = nmissing = 0
    for distance, (_, group) in enumerate(reversed(blocks)):
        donor = []
        for row in group:
            if workload_kind:
                z = row.snaps if workload_kind == "realized" else row.expected
                if not number(z):
                    nmissing += 1
                    continue
                if not 0.5 * workload <= z <= 2 * workload:
                    continue
            eligible += 1
            observed = row.values.get(cat)
            if number(observed):
                donor.append(observed)
        if donor:
            games += 1
            known += len(donor)
            decay = 2.0 ** (-distance / half_life) if half_life else 1.0
            unit = decay / len(donor) if by_game else decay
            weights.append(unit * len(donor))
            for y in donor:
                values[y] += unit
    if games < minimum or known * 5 < eligible * 4:
        reason = (
            "insufficient_game_support"
            if games < minimum
            else "insufficient_known_outcomes"
        )
        return Law.missing(reason, eligible, known, games, len(blocks), nmissing)
    total = math.fsum(weights)
    x = tuple(sorted(values))
    amass = [values[y] / total for y in x]
    cdf = np.cumsum(amass).tolist()
    cdf[-1] = 1.0
    return Law(
        x,
        tuple(min(1.0, t) for t in cdf),
        math.fsum(t * m for t, m in zip(x, amass)),
        known,
        eligible,
        games,
        len(blocks),
        total**2 / math.fsum(w**2 for w in weights),
        nmissing,
    )


class Timeline:
    """Only previously completed event blocks participate in each target's history."""

    def __init__(self, frame, schedule, rank_edition="exact-rational"):
        if rank_edition not in ("exact-rational", "forensic-float"):
            raise ValueError("Unknown defense ranking edition")
        self.rank_edition = rank_edition
        self.own = defaultdict(list)
        self.peers = defaultdict(lambda: defaultdict(list))
        self.league = defaultdict(lambda: defaultdict(list))
        self.season_weeks = defaultdict(set)
        self.schedule = defaultdict(list)
        self.clubs = defaultdict(set)
        self.event_order = {}
        self.completed_matchups = {}
        for game in sorted(
            schedule, key=lambda x: (x["season"], x["week"], x["kickoff"], x["event"])
        ):
            s, w, e = game["season"], game["week"], game["event"]
            if (s, e) in self.event_order:
                raise ValueError("Duplicate scheduled game identity")
            self.event_order[s, e] = w, game["kickoff"]
            if not game["completed"]:
                continue
            if game["home"] == game["away"]:
                raise ValueError("A completed game must have two distinct clubs")
            self.completed_matchups[s, e] = {game["home"], game["away"]}
            self.season_weeks[s].add(w)
            for club in (game["home"], game["away"]):
                self.clubs[s].add(club)
                self.schedule[s, club].append((w, e))
        prior = defaultdict(list)
        seen = set()
        for r in sorted(
            frame,
            key=lambda x: (
                x["season"],
                x["week"],
                self.event_order.get((x["season"], x["event"]), (0, ""))[1],
                x["event"],
                x["player"],
            ),
        ):
            s, w, e, p, role = (
                r["season"],
                r["week"],
                r["event"],
                r["player"],
                r["role"],
            )
            if not r["positive"] or role not in POSITIONS:
                continue
            if (s, e, p) in seen:
                raise ValueError("Duplicate positive player/game identity")
            seen.add((s, e, p))
            if (
                self.completed_matchups.get((s, e)) != {r["team"], r["opponent"]}
                or self.event_order[s, e][0] != w
            ):
                raise ValueError(
                    "Player-game historical club, opponent or event mismatch"
                )
            seq = prior[s, p, role]
            previous = [v for dw, v in seq if dw < w][-3:]
            positive = [v for v in previous if number(v)]
            estimate = median(positive) if len(positive) >= 2 else None
            sample = Sample(
                w,
                e,
                r["team"],
                r["opponent"],
                p,
                role,
                r["snaps"],
                estimate,
                r["values"],
            )
            self.own[s, p, role].append(sample)
            self.peers[s, r["opponent"], role][e].append(sample)
            self.league[s, role][e].append(sample)
            seq.append((w, r["snaps"]))

    @lru_cache(maxsize=32000)
    def prior(self, s, w, p, role):
        return tuple(r for r in self.own[s, p, role] if r.week < w)

    @lru_cache(maxsize=32000)
    def target_work(self, s, w, p, role):
        rows = self.prior(s, w, p, role)
        history = [r.snaps for r in rows[-3:] if number(r.snaps)]
        return median(history) if len(history) >= 2 else None

    def calendar_ok(self, s, w, n):
        return n == 0 or (
            w > n and all(k in self.season_weeks[s] for k in range(w - n, w))
        )

    @lru_cache(maxsize=65000)
    def player(self, s, w, p, role, cat, unit, n, decay=0, workload=False):
        prior = self.prior(s, w, p, role)
        if unit == "c":
            if not self.calendar_ok(s, w, n):
                return Law.missing("incomplete_calendar")
            rows = tuple(r for r in prior if not n or r.week >= w - n)
        else:
            if len(prior) < n:
                return Law.missing("incomplete_player_appearances", blocks=len(prior))
            rows = prior[-n:] if n else prior
        target = self.target_work(s, w, p, role)
        if workload and (not number(target) or target < 15):
            return Law.missing("unknown_or_low_target_workload")
        return empirical(
            [(r.event, [r]) for r in rows],
            cat,
            True,
            2 if (unit, n) == ("c", 2) else 3,
            decay,
            target,
            "expected" if workload else None,
        )

    @lru_cache(maxsize=25000)
    def defense_blocks(self, s, w, team, unit, n):
        earlier = tuple(b for b in self.schedule[s, team] if b[0] < w)
        if unit == "c":
            return tuple(b for b in earlier if not n or b[0] >= w - n)
        return earlier[-n:] if n else earlier

    @lru_cache(maxsize=95000)
    def defense(
        self,
        s,
        w,
        team,
        role,
        cat,
        unit,
        n,
        workload=None,
        work_kind=None,
        decay=0,
        equal_game=True,
    ):
        blocks = self.defense_blocks(s, w, team, unit, n)
        if unit == "c" and not self.calendar_ok(s, w, n):
            return Law.missing("incomplete_calendar")
        if unit != "c" and len(blocks) < n:
            return Law.missing("incomplete_defense_games", blocks=len(blocks))
        if work_kind and (not number(workload) or workload < 15):
            return Law.missing("unknown_or_low_target_workload")
        rows = self.peers[s, team, role]
        return empirical(
            [(e, rows.get(e, ())) for _, e in blocks],
            cat,
            equal_game,
            3,
            decay,
            workload,
            work_kind,
        )

    @lru_cache(maxsize=3000)
    def league_law(self, s, w, role, cat):
        g = self.league[s, role]
        blocks = sorted(
            ((e, rs) for e, rs in g.items() if rs[0].week < w),
            key=lambda pair: (
                pair[1][0].week,
                self.event_order[s, pair[0]][1],
                pair[0],
            ),
        )
        return empirical(blocks, cat, False, 3)

    @lru_cache(maxsize=12000)
    def rank(self, s, w, role, cat, unit, n):
        values = {}
        for team in self.clubs[s]:
            law = self.defense(s, w, team, role, cat, unit, n)
            if law.mean is None:
                continue
            if self.rank_edition == "forensic-float":
                values[team] = law.mean
                continue
            # Ranking discrete credits by the exact equal-game mean preserves
            # ties between teams with different within-game denominators.
            rows = self.peers[s, team, role]
            means = []
            for _, event in self.defense_blocks(s, w, team, unit, n):
                known = [
                    r.values[cat]
                    for r in rows.get(event, ())
                    if number(r.values.get(cat))
                ]
                if known:
                    if any(int(v) != v for v in known):
                        raise ValueError(
                            "Expected integer official statistical credits"
                        )
                    means.append(Fraction(sum(int(v) for v in known), len(known)))
            value = sum(means, Fraction()) / len(means)
            if len(means) != law.games or not math.isclose(
                float(value), law.mean, abs_tol=1e-10, rel_tol=1e-12
            ):
                raise ValueError(
                    "Defense ranking donors differ from the registered equal-game distribution"
                )
            values[team] = value
        good = sorted(values.values())
        if len(good) < 16:
            return {}
        return {
            team: (bisect_left(good, y) + bisect_right(good, y)) / (2 * len(good))
            for team, y in values.items()
        }


@dataclass(frozen=True)
class Arm:
    name: str
    component: str
    punit: str = "c"
    plen: int = 0
    dunit: str = "c"
    dlen: int = 0
    decay: int = 0


def arm_registry():
    out = []
    for n in CALENDAR:
        suffix = f"c{n:02}" if n else "all"
        for k in (
            "player",
            "defense",
            "comparable",
            "player-defense",
            "combined",
            "combined-rank",
        ):
            out.append(Arm(f"window-{suffix}-{k}", k, "c", n, "c", n))
    for n in range(3, 13):
        out.extend(
            [
                Arm(f"window-p{n:02}-player", "player", "a", n),
                Arm(f"window-p{n:02}-d08-combined", "combined", "a", n, "g", 8),
            ]
        )
    for n in range(4, 13):
        out.extend(
            [
                Arm(f"window-d{n:02}-defense", "defense", "c", 0, "g", n),
                Arm(f"window-d{n:02}-comparable", "comparable", "c", 0, "g", n),
            ]
        )
        if n != 8:
            out.append(Arm(f"window-p08-d{n:02}-combined", "combined", "a", 8, "g", n))
    for n in (4, 8, 12):
        for m in (4, 8, 12):
            name = f"window-p{n:02}-d{m:02}-combined"
            if not any(a.name == name for a in out):
                out.append(Arm(name, "combined", "a", n, "g", m))
    for n in (8, 0):
        suffix = "c08" if n else "all"
        for k in (
            "defense-equal-player",
            "comparable-equal-player",
            "comparable-realized",
            "combined-realized",
            "workload",
            "combined-workload",
            "combined-agreement",
            "combined-rank-agreement",
        ):
            out.append(Arm(f"window-{suffix}-{k}", k, "c", n, "c", n))
    for h in (3, 6):
        for k in ("player", "defense", "comparable", "combined"):
            out.append(Arm(f"window-decay{h}-{k}", k, "a", 0, "g", 0, h))
    for k in ("league", "player-shrink", "defense-shrink", "combined-shrink"):
        out.append(Arm("window-all-" + k, k))
    names = [a.name for a in out]
    if len(set(names)) != len(names):
        raise ValueError("Duplicate registration arm key")
    return tuple(out)


def mix(a, b, weight=0.5):
    if a is None or b is None:
        return None
    return tuple(weight * x + (1 - weight) * y for x, y in zip(a, b))


def point_side(point, line):
    if not number(point) or point == line:
        return "abstain"
    return "over" if point > line else "under"


def prob_side(o, u):
    if not number(o) or not number(u) or abs(o - u) < 1e-12:
        return "abstain"
    return "over" if o > u else "under"


def decision(name, vec, line, reason=None, support=None, gap=None):
    pt, over, under, push = vec if vec is not None else (None,) * 4
    if over is not None and (
        not all(number(v) and -1e-12 <= v <= 1 + 1e-12 for v in (over, under, push))
        or abs(over + under + push - 1) > 1e-10
    ):
        raise ValueError("Probability mass is not qualified")
    ps = point_side(pt, line)
    side = ps if over is None else prob_side(over, under)
    score = (
        max(over, under)
        if over is not None and side != "abstain"
        else abs(gap)
        if number(gap) and side != "abstain"
        else None
    )
    return dict(
        arm_id=name,
        point=pt,
        p_over=over,
        p_under=under,
        p_push=push,
        direction=side,
        point_direction=ps,
        rank_score=score,
        score_kind="statistical_tail_probability"
        if over is not None
        else "absolute_source_category_scaled_gap"
        if number(gap)
        else None,
        reason=reason
        or ("directional_tie" if side == "abstain" and vec is not None else None),
        **(support or {}),
    )


def support(law):
    if law is None:
        return None
    return (
        law.known,
        law.eligible,
        law.games,
        law.blocks,
        round(law.ess, 9),
        law.workload_missing,
    )


def case_predictions(t, off, arms):
    """Construct forecasts using only the offer terms and observations in earlier weeks."""
    s, w, p, role, cat, opp, line = (
        off[k]
        for k in ("season", "week", "gsis", "role", "category", "opponent", "line")
    )
    if not p or role not in POSITIONS or cat not in CATS[:10]:
        for a in arms:
            yield decision(a.name, None, line, "unsupported_target_or_identity")
        return
    target = t.target_work(s, w, p, role)
    cache = {}

    def collect(arm, kind, work_kind=None, by_game=True):
        n = (
            kind,
            arm.punit,
            arm.plen,
            arm.dunit,
            arm.dlen,
            arm.decay,
            work_kind,
            by_game,
        )
        if n not in cache:
            if kind == "L":
                law = t.league_law(s, w, role, cat)
            elif kind == "P":
                law = t.player(
                    s, w, p, role, cat, arm.punit, arm.plen, arm.decay, bool(work_kind)
                )
            else:
                law = t.defense(
                    s,
                    w,
                    opp,
                    role,
                    cat,
                    arm.dunit,
                    arm.dlen,
                    target if work_kind else None,
                    work_kind,
                    arm.decay,
                    by_game,
                )
            cache[n] = law, law.at(line)
        return cache[n]

    for a in arms:
        k = a.component
        personal = defensive = reference = None
        if k in ("league", "player-shrink", "defense-shrink", "combined-shrink"):
            reference, lvec = collect(a, "L")
        if k not in (
            "league",
            "defense",
            "defense-shrink",
            "defense-equal-player",
            "comparable",
            "comparable-equal-player",
            "comparable-realized",
        ):
            personal, pvec = collect(
                a, "P", "expected" if k in ("workload", "combined-workload") else None
            )
        if k not in ("league", "player", "player-shrink", "workload"):
            work_kind = (
                None
                if k
                in (
                    "defense",
                    "player-defense",
                    "defense-shrink",
                    "defense-equal-player",
                )
                else (
                    "realized"
                    if k in ("comparable-realized", "combined-realized")
                    else "expected"
                )
            )
            defensive, dvec = collect(
                a,
                "D",
                work_kind,
                k not in ("defense-equal-player", "comparable-equal-player"),
            )
        if k == "league":
            vec = lvec
        elif k.endswith("-shrink"):
            if personal and pvec is not None:
                pvec = mix(pvec, lvec, personal.ess / (personal.ess + 8))
            if defensive and dvec is not None:
                dvec = mix(dvec, lvec, defensive.ess / (defensive.ess + 8))
            vec = (
                mix(pvec, dvec)
                if personal and defensive
                else (pvec if personal else dvec)
            )
        elif personal and defensive:
            vec = mix(pvec, dvec)
        elif personal:
            vec = pvec
        else:
            vec = dvec
        reason = next(
            (
                law.reason
                for law in (personal, defensive, reference)
                if law and law.reason
            ),
            None,
        )
        rank = None
        if ("rank" in k or "agreement" in k) and vec is not None:
            side = prob_side(vec[1], vec[2])
            if "rank" in k:
                rank = t.rank(s, w, role, cat, a.dunit, a.dlen).get(opp)
                if not number(rank) or not (
                    (side == "over" and rank >= 0.75)
                    or (side == "under" and rank <= 0.25)
                ):
                    vec = None
                    reason = "unsupported_or_neutral_rank_or_direction"
            if "agreement" in k and vec is not None:
                if side == "abstain" or any(
                    point_side(off.get(z), line) != side
                    for z in ("literal_provider", "full")
                ):
                    vec = None
                    reason = "raw_full_disagree_or_missing"
        yield decision(
            a.name,
            vec,
            line,
            reason,
            {"P": support(personal), "D": support(defensive), "rank_percentile": rank},
        )


def stable_key(row, native=False):
    if native:
        return (
            row["origin"].split("/")[2],
            row["week"],
            row["g"],
            row["p"],
            row["k"],
            row["book"],
            row["line"],
            row["period"],
        )
    return tuple(
        row[k]
        for k in (
            "source_revision",
            "week",
            "event",
            "player",
            "category",
            "book",
            "line",
            "period",
        )
    )


H1_SHA = "bd595dcec4d68284dee91725e08b92c877f0cecc0d9e3109c7af3c589d11bc52"
C_ARMS = ("0_raw", "0.5_raw", "1_raw", "0_cal", "0.5_cal", "1_cal")
POINT_ARMS = ("saved-website", "saved-raw", "saved-half", "saved-full")


def original_models(off, c, qual_counts):
    from .evaluate import c_action_law
    from .peer_identity import team
    from .selection_policy import PICK_LIMITS

    line = off["line"]
    for arm, field in zip(
        POINT_ARMS, ("full", "literal_provider", "half", "full"), strict=True
    ):
        v = off.get(field)
        if field == "half" and not number(off.get("literal_provider")):
            v = None
        if arm == "saved-full" and not number(off.get("literal_provider")):
            v = None
        if off["category"] not in PICK_LIMITS:
            v = None
        gap = (
            off.get("scaled_gap")
            if arm == "saved-website"
            else ((v - line) / PICK_LIMITS[off["category"]][0] if number(v) else None)
        )
        yield decision(
            arm,
            (v, None, None, None) if number(v) else None,
            line,
            None if number(v) else "saved_point_unavailable",
            gap=gap,
        )
    ok = bool(
        c
        and off.get("gsis")
        and c["pos"] == off["role"]
        and (team(c["team"]), team(c["opp"])) == (off["team"], off["opponent"])
        and (not c.get("gsis") or c.get("gsis") == off["gsis"])
    )
    if c is not None:
        qual_counts["matched_source_key"] += 1
        if ok:
            qual_counts[
                "explicit_GSIS"
                if c.get("gsis")
                else "exact_native_ID_confirmed_by_offer_bridge"
            ] += 1
        else:
            qual_counts["incompatible_or_unresolved_identity"] += 1
    for native in C_ARMS:
        distribution = c_action_law(c["probs"].get(native)) if ok else None
        pt = c["points"].get(native.split("_")[0]) if distribution else None
        vec = (
            (pt, distribution.over, distribution.under, distribution.push)
            if distribution
            else None
        )
        yield decision(
            "saved-c-" + native, vec, line, None if vec else "no_matching_saved_law"
        )


def history_frame(rows):
    for r in rows:
        yield dict(
            season=r["season"],
            week=r["week"],
            event=r["event"],
            team=r["team"],
            opponent=r["opponent"],
            player=r["gsis"],
            role=r["role"],
            positive=r["appearance"] == "Positive offensive participation",
            snaps=r["snaps"],
            values=r["stats"],
        )


def prepare(intake, out, h1_path, rank_edition="exact-rational"):
    if digest(REG) != REG_SHA:
        raise ValueError("Registration bytes differ")
    if out.resolve().is_relative_to(ROOT):
        raise ValueError("Private case ledgers require an owner-private directory")
    out.mkdir(parents=True, exist_ok=True)
    sources = json.loads((intake / "intake.json").read_bytes())
    for name, m in sources["private_projections"].items():
        if digest(intake / (name + ".ndjson.gz")) != m["gzip_sha256"]:
            raise ValueError("Private projection binding changed")
    if digest(h1_path) != H1_SHA:
        raise ValueError("Saved C H1 input changed")
    h1 = json.loads(h1_path.read_bytes())
    named = {stable_key(r, True): r for r in h1}
    if len(named) != len(h1):
        raise ValueError("Ambiguous saved law identity")
    timeline = Timeline(
        history_frame(gz_records(intake / "history.ndjson.gz")),
        (dict(g, completed=True) for g in gz_records(intake / "schedule.ndjson.gz")),
        rank_edition,
    )
    offers = sorted(
        gz_records(intake / "offers.ndjson.gz"),
        key=lambda r: (r["edition"], r["week"], r["offer_id"]),
    )
    arms = arm_registry()
    h1stats = Counter()

    def indices():
        for o in offers:
            prior = timeline.prior(o["season"], o["week"], o["gsis"], o["role"])
            known = sum(
                r.club == o["team"] and number(r.values.get(o["category"]))
                for r in prior
            )
            yield dict(
                o,
                case_id=o["offer_id"],
                prior_appearances=len(prior),
                same_team_group_known=known,
                gate_4=known >= 4,
                gate_5=known >= 5,
                target_expected_snaps=timeline.target_work(
                    o["season"], o["week"], o["gsis"], o["role"]
                ),
            )

    put(out / "offer-index.ndjson.gz", indices(), immutable=True)

    def predictions():
        for o in offers:
            choices = original_models(o, named.get(stable_key(o)), h1stats)
            for r in choices:
                yield dict(case_id=o["offer_id"], **r)
            for r in case_predictions(timeline, o, arms):
                yield dict(case_id=o["offer_id"], **r)

    put(out / "window-predictions.ndjson.gz", predictions(), immutable=True)
    return {
        **(
            {"defense_rank_edition": "exact-rational"}
            if rank_edition == "exact-rational"
            else {}
        ),
        "offer_groups": len(offers),
        "window_arms": len(arms),
        "saved_arms": len(POINT_ARMS) + len(C_ARMS),
        "H1_native_cases": len(h1),
        "H1_bindings": dict(h1stats),
        "source_sha256": H1_SHA,
        "intake_sha256": digest(intake / "intake.json"),
        "predictor_sha256": digest(out / "window-predictions.ndjson.gz"),
        "offer_index_sha256": digest(out / "offer-index.ndjson.gz"),
    }


SIGN = {"abstain": 0, "over": 1, "under": -1}
BINS = ((0, 0.5), (0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.000000001))


class Panel:
    def __init__(self, intake, out):
        self.offers = list(gz_records(out / "offer-index.ndjson.gz"))
        self.ids = [r["case_id"] for r in self.offers]
        if len(set(self.ids)) != len(self.ids):
            raise ValueError("Repeated external offer key")
        labels = {r["offer_id"]: r for r in gz_records(intake / "labels.ndjson.gz")}
        if set(labels) != set(self.ids):
            raise ValueError("Grade population differs from frozen offers")
        self.labels = [labels[k] for k in self.ids]
        self.models = [
            *POINT_ARMS,
            *("saved-c-" + x for x in C_ARMS),
            *(arm.name for arm in arm_registry()),
        ]
        self.models_n = {k: i for i, k in enumerate(self.models)}
        nr, nc = len(self.ids), len(self.models)
        shape = (nr, nc)
        self.names = ("point", "p_over", "p_under", "p_push")
        self.arrays = {k: np.full(shape, np.nan) for k in self.names}
        self.side = np.zeros(shape, dtype=np.int8)
        self.active = np.zeros(shape, dtype=bool)
        self.explain = defaultdict(Counter)
        supports = defaultdict(lambda: np.zeros(8))
        nread = 0
        for row in gz_records(out / "window-predictions.ndjson.gz"):
            i, j = divmod(nread, nc)
            if row["case_id"] != self.ids[i] or row["arm_id"] != self.models[j]:
                raise ValueError(
                    "Forecast rows not bound to indexed case and fixed arm order"
                )
            vals = [row[n] for n in self.names]
            self.active[i, j] = any(v is not None for v in vals)
            for k, v in zip(self.names, vals):
                if v is not None:
                    self.arrays[k][i, j] = v
            self.side[i, j] = SIGN[row["direction"]]
            key = (self.offers[i]["edition"], row["arm_id"])
            self.explain[key][row["reason"] or "available"] += 1
            for component in ("P", "D"):
                s = row.get(component)
                if s is not None:
                    v = supports[(*key, component)]
                    v[:6] += s
                    v[6] += 1
                    v[7] += bool(s[4])
            nread += 1
        if nread != nr * nc:
            raise ValueError("Incomplete frozen case × model cube")
        self.supports = supports
        self.x = {
            field: np.array([r[field] for r in self.offers])
            for field in (
                "week",
                "edition",
                "category",
                "role",
                "line",
                "gate_4",
                "gate_5",
            )
        }
        self.games = np.unique([r["game"] for r in self.offers], return_inverse=True)[1]
        self.people = np.unique(
            [r["gsis"] or "source-" + r["player"] for r in self.offers],
            return_inverse=True,
        )[1]
        self.y = np.array(
            [r["actual"] if number(r.get("actual")) else np.nan for r in self.labels]
        )
        self.known = np.isfinite(self.y)
        self.positive = np.array(
            [
                r["offensive_appearance"]
                and r["state"] == "qualified offensive appearance"
                for r in self.labels
            ]
        )
        self.dnp = np.array([r["state"] == "statistical DNP" for r in self.labels])
        self.venue = np.array([r["venue_disposition"] is not None for r in self.labels])
        self.verifiable_grade = self.known & self.positive
        self.y_side = np.zeros(nr, dtype=np.int8)
        self.y_side[self.y > self.x["line"]] = 1
        self.y_side[self.y < self.x["line"]] = -1
        self.half_point = np.isclose(
            np.abs(self.x["line"] - np.floor(self.x["line"])), 0.5, rtol=0, atol=1e-12
        )
        p, o, u, h = [self.arrays[k] for k in self.names]
        actual = self.y[:, None]
        self.err = p - actual
        self.loss = (
            (o - (self.y_side == 1)[:, None]) ** 2
            + (u - (self.y_side == -1)[:, None]) ** 2
            + (h - (self.y_side == 0)[:, None]) ** 2
        )
        self.loss[~self.verifiable_grade] = np.nan
        self.abs_error = np.abs(self.err)
        self.abs_error[~self.verifiable_grade] = np.nan

    def cohorts(self):
        week = self.x["week"]
        for edition in sorted(set(self.x["edition"])):
            for first in (5, 6):
                ids = np.flatnonzero(
                    (self.x["edition"] == edition) & (week >= first) & (week <= 12)
                )
                gated = ids[self.x["gate_" + str(first - 1)][ids]]
                yield edition, first, ids, gated

    def population(self, ids):
        return dict(
            eligible=int(len(ids)),
            statistical_outcomes_known=int(self.known[ids].sum()),
            offensive_action_qualified=int(self.positive[ids].sum()),
            statistical_DNP=int(self.dnp[ids].sum()),
            unresolved=int((~self.known[ids] & ~self.dnp[ids]).sum()),
            venue_settlements=int(self.venue[ids].sum()),
            statistical_equalities=int(
                ((self.y_side[ids] == 0) & self.known[ids]).sum()
            ),
            distinct_games=len(np.unique(self.games[ids])),
            distinct_players=len(np.unique(self.people[ids])),
            distinct_weeks=len(np.unique(self.x["week"][ids])),
        )

    def scores(self, ids, j, one_category):
        available = self.active[ids, j]
        yside = self.y_side[ids]
        yes = self.verifiable_grade[ids]
        sign = self.side[ids, j]
        pt = self.arrays["point"][ids, j]
        o = self.arrays["p_over"][ids, j]
        u = self.arrays["p_under"][ids, j]
        h = self.arrays["p_push"][ids, j]
        issued = np.isfinite(pt)
        prob = np.isfinite(o)
        im = issued & yes
        pm = prob & yes
        scored = available & yes
        ix = ids[scored]
        stat_dec = available & self.known[ids] & (sign != 0)
        sel = (sign != 0) & yes
        psel = sel & (yside != 0)
        e = self.err[ids, j][im]
        outcomes = yside[pm]
        over = o[pm]
        under = u[pm]
        push = h[pm]
        chosen_mass = np.select(
            [outcomes == 1, outcomes == -1], [over, under], default=push
        )
        nonzero = chosen_mass > 0
        impossible = int((~nonzero).sum())
        decid = (outcomes != 0) & ((over + under) > 0)
        decisive = over[decid] / (over[decid] + under[decid])
        bhalf = self.half_point[ids][pm] & (outcomes != 0)

        def mean(v):
            return round(float(v.mean()), 9) if len(v) else None

        matches = int((available & self.known[ids]).sum())
        return dict(
            eligible=len(ids),
            available=int(available.sum()),
            abstentions=int((~available).sum()),
            known=int(self.known[ids].sum()),
            known_with_forecasts=matches,
            known_outcome_without_forecast=int((self.known[ids] & ~available).sum()),
            statistical_dnp=int(self.dnp[ids].sum()),
            unresolved=int((~self.known[ids] & ~self.dnp[ids]).sum()),
            venue_settlements=int(self.venue[ids].sum()),
            book_voids_verified=0,
            matched=int(scored.sum()),
            distinct_games=len(np.unique(self.games[ix])),
            distinct_players=len(np.unique(self.people[ix])),
            weeks=len(np.unique(self.x["week"][ix])),
            point_forecasts=int(issued.sum()),
            graded_points=len(e),
            probability_forecasts=int(prob.sum()),
            graded_probability=len(outcomes),
            mae=mean(np.abs(e)) if one_category else None,
            rmse=round(float(np.sqrt(np.square(e).mean())), 9)
            if one_category and len(e)
            else None,
            signed_bias=mean(e) if one_category else None,
            brier_multiclass_sum=mean(self.loss[ids, j][pm]),
            brier_binary_halfpoint=mean((over[bhalf] - (outcomes[bhalf] == 1)) ** 2),
            binary_halfpoint_n=int(bhalf.sum()),
            brier_binary_decisive=mean((decisive - (outcomes[decid] == 1)) ** 2),
            binary_decisive_n=int(decid.sum()),
            zero_probability_observations=impossible,
            natural_log_loss=mean(-np.log(chosen_mass[nonzero]))
            if not impossible
            else None,
            loss_state="infinite"
            if impossible
            else "finite"
            if len(outcomes)
            else "unavailable",
            decisions=int((sign != 0).sum()),
            directional_abstentions=int((sign == 0).sum()),
            over_decisions=int((sign == 1).sum()),
            under_decisions=int((sign == -1).sum()),
            wins=int(((sign == yside) & psel).sum()),
            losses=int(((sign != yside) & psel).sum()),
            statistical_pushes=int((sel & (yside == 0)).sum()),
            all_known_strict_wins=int((stat_dec & (sign == yside)).sum()),
            all_known_strict_losses=int(
                (stat_dec & (yside != 0) & (sign != yside)).sum()
            ),
        )


def rounded(v):
    return float(round(float(v), 9))


def paired(panel, ids, candidate, base, metric, seed, bootstrap=True):
    a, b = panel.models_n[candidate], panel.models_n[base]
    matrix = panel.loss if metric == "multiclass_sum_brier" else panel.abs_error
    available = panel.active[ids, a] & panel.active[ids, b]
    m = np.isfinite(matrix[ids, a]) & np.isfinite(matrix[ids, b])
    ix = ids[m]
    diff = matrix[ix, a] - matrix[ix, b]
    games, inv = np.unique(panel.games[ix], return_inverse=True)
    ws = panel.x["week"][ix]
    weeks = np.unique(ws)
    row = dict(
        candidate=candidate,
        baseline=base,
        metric=metric,
        eligible=len(ids),
        common_pregrade=int(available.sum()),
        matched=len(ix),
        distinct_games=len(games),
        weeks=len(weeks),
        distinct_players=len(np.unique(panel.people[ix])),
        baseline_score=rounded(matrix[ix, b].mean()) if len(ix) else None,
        candidate_score=rounded(matrix[ix, a].mean()) if len(ix) else None,
        difference=rounded(diff.mean()) if len(ix) else None,
        ci95=None,
        familywise_48=None,
        leave_one_week_out=None,
    )
    row["exploratory_game_cluster_normal_95"] = None
    if len(games) >= 4 and len(weeks) >= 2:
        sums = np.bincount(inv, weights=diff)
        counts = np.bincount(inv)
        avg = diff.mean()
        se = math.sqrt(
            len(games) / (len(games) - 1) * float(np.square(sums - counts * avg).sum())
        ) / len(diff)
        row["exploratory_game_cluster_normal_95"] = [
            rounded(avg - 1.96 * se),
            rounded(avg + 1.96 * se),
        ]
    if bootstrap and len(games) >= 4 and len(weeks) >= 2:
        rng = np.random.default_rng(seed)
        sampled = rng.integers(0, len(games), size=(2000, len(games)))
        pairs = sums[sampled].sum(axis=1) / counts[sampled].sum(axis=1)
        row["ci95"] = [rounded(v) for v in np.quantile(pairs, [0.025, 0.975])]
        row["familywise_48"] = [
            rounded(v) for v in np.quantile(pairs, [0.025 / 48, 1 - 0.025 / 48])
        ]
        dropped = [diff[ws != w].mean() for w in weeks]
        row["leave_one_week_out"] = [rounded(min(dropped)), rounded(max(dropped))]
    return row


def confidence(panel, ids, j, arm):
    o = panel.arrays["p_over"][ids, j]
    u = panel.arrays["p_under"][ids, j]
    d = panel.side[ids, j]
    scores = np.where(d > 0, o, u)
    for low, hi in BINS:
        chosen = (scores >= low) & (scores < hi) & (d != 0)
        mask = chosen & panel.verifiable_grade[ids]
        ix = ids[mask]
        y = d[mask] == panel.y_side[ix]
        games, inv = np.unique(panel.games[ix], return_inverse=True)
        hit = y.mean() if len(ix) else None
        mean = scores[mask].mean() if len(ix) else None
        ci = None
        if len(games) >= 4 and len(np.unique(panel.x["week"][ix])) >= 2:
            n = np.bincount(inv)
            win = np.bincount(inv, weights=y)
            se = math.sqrt(
                len(games)
                / (len(games) - 1)
                * np.square(win - n * hit).sum()
                / len(ix) ** 2
            )
            ci = [rounded(max(0, hit - 1.96 * se)), rounded(min(1, hit + 1.96 * se))]
        yield dict(
            arm_id=arm,
            low=low,
            high=min(hi, 1),
            selected=int(chosen.sum()),
            known=len(ix),
            wins=int(y.sum()),
            observed_hit=rounded(hit) if hit is not None else None,
            forecast_mean=rounded(mean) if mean is not None else None,
            observed_minus_forecast=rounded(hit - mean) if hit is not None else None,
            game_cluster_normal_95=ci,
            games=len(games),
            weeks=sorted(map(int, np.unique(panel.x["week"][ix]))),
            eligible=len(ids),
            selection_coverage=rounded(chosen.sum() / len(ids)) if len(ids) else None,
        )


def dimensions(ids, p):
    yield "overall", "all", ids, False
    for f in ("category", "role", "week"):
        arr = p.x[f][ids]
        for value in np.unique(arr):
            yield f, str(value), ids[arr == value], f == "category"


def mask_summary(p, ids, models):
    j = [p.models_n[n] for n in models]
    active = p.active[np.ix_(ids, j)].all(axis=1)
    return ids[active]


SUPPORT_SHA = "6d719907926cc0851f715841551ae31db7addf074bc013e7fc8e7a5abd3e54f3"


def saved_support(panel, input_path, output):
    """Rebind the historical support study without upgrading a reconstruction to an original forecast."""
    from .reproduce_evaluation import alpha_point

    if digest(input_path) != SUPPORT_SHA:
        raise ValueError("Historical support candidate bytes changed")
    history = json.loads(input_path.read_bytes())
    evidence = json.loads(
        (ROOT / "reports/audit4/support-historical.json").read_bytes()
    )
    sources = json.loads((ROOT / "registry/shared-evidence-v1.json").read_bytes())[
        "literal_provider_origin"
    ]["weeks"]
    for k, s in evidence["original_schemas_by_week"].items():
        if s["point_sha256"] != sources[k]["original_point_keys_sha256"]:
            raise ValueError("Support study points have an incompatible source hash")
    index = {
        (r["week"], r["event"], r["player_id"], r["category"], r["book"], r["line"]): r
        for r in history
    }
    if len(index) != len(history):
        raise ValueError("Duplicate inherited support key")
    bindings = []
    for i, o in enumerate(panel.offers):
        if o["edition"] != "original_preslate" or str(o["week"]) not in sources:
            continue
        raw = index.get(
            (o["week"], o["event"], o["player"], o["category"], o["book"], o["line"])
        )
        if raw is None:
            continue
        if (
            sources[str(o["week"])]["revision"] != o["source_revision"]
            or raw["factor"] != o["factor"]
            or any(
                raw[key]
                != alpha_point(o["category"], o["literal_provider"], o["factor"], alpha)
                for key, alpha in (("none", 0), ("half", 0.5), ("full", 1))
            )
        ):
            raise ValueError(
                "Reopened support-aware control differs from original common provider issue"
            )
        v = raw["candidate"]
        record = dict(
            case_id=o["case_id"],
            reason=raw["reason"],
            original_gate=raw["original_support"],
            arm_id="saved-support-aware-partially-identified",
            point=v,
            raw_source_rounded=raw["none"],
            half=raw["half"],
            full=raw["full"],
            direction=point_side(v, o["line"]),
            case_index=i,
            category=o["category"],
            week=o["week"],
        )
        bindings.append(record)
    put(output / "saved-support-aware.ndjson.gz", bindings, immutable=True)
    results = []
    for _, first, _, gated in [
        j for j in panel.cohorts() if j[0] == "original_preslate"
    ]:
        mask = set(gated)
        for k in CATS:
            cand = [
                r for r in bindings if r["case_index"] in mask and r["category"] == k
            ]
            have = [r for r in cand if number(r["point"])]
            matched = [r for r in have if panel.verifiable_grade[r["case_index"]]]
            scores = {
                key: rounded(
                    np.mean([abs(r[key] - panel.y[r["case_index"]]) for r in matched])
                )
                if matched
                else None
                for key in ("point", "raw_source_rounded", "half", "full")
            }
            results.append(
                dict(
                    evaluation=f"W{first}–12",
                    category=k,
                    original_bound_lines=len(cand),
                    identified=len(have),
                    point_abstentions=len(cand) - len(have),
                    known_positive_and_issued=len(matched),
                    distinct_games=len(
                        {panel.offers[r["case_index"]]["game"] for r in matched}
                    ),
                    mae=scores,
                )
            )
    return dict(
        input_sha256=SUPPORT_SHA,
        external_canonical_matched=len(bindings),
        original_provider_panel=len(history),
        known_candidate=sum(number(r["point"]) for r in bindings),
        equals_original_raw=sum(
            number(r["point"]) and r["point"] == r["raw_source_rounded"]
            for r in bindings
        ),
        scope="Retrospectively partially identified support-aware rule on independently hash-bound original pre-slate point, source book and exact line. An unavailable original peer-support field remains an abstention. No probability comes from a support flag. The W13 forward issue remains separate.",
        pregrade_private_sha256=digest(output / "saved-support-aware.ndjson.gz"),
        panels=results,
    )


def build_scores(intake, out, public, support_path):
    if out.resolve().is_relative_to(ROOT):
        raise ValueError("Private cases require an owner-private directory")
    if digest(REG) != REG_SHA:
        raise ValueError("Registration mismatch")
    pre = json.loads((out / "pregrade.json").read_bytes())
    if (
        pre["predictor_sha256"] != digest(out / "window-predictions.ndjson.gz")
        or pre["offer_index_sha256"] != digest(out / "offer-index.ndjson.gz")
        or pre["intake_sha256"] != digest(intake / "intake.json")
    ):
        raise ValueError("Pregrade ledger changed")
    src = json.loads((intake / "intake.json").read_bytes())
    label_sha = digest(intake / "labels.ndjson.gz")
    if label_sha != src["private_projections"]["labels"]["gzip_sha256"]:
        raise ValueError("Unchecked outcome-revision digest")
    p = Panel(intake, out)
    public.mkdir(parents=True, exist_ok=True)
    support_aware = saved_support(p, support_path, out)
    main_cards = []
    primary = []
    cohorts = []
    fixed = []
    bins = []
    general = (
        "saved-website",
        "saved-raw",
        "saved-half",
        "saved-full",
        "window-c08-player",
        "window-c08-defense",
        "window-c08-comparable",
        "window-c08-combined",
        "window-c08-combined-rank",
        "window-c08-combined-workload",
        "window-all-combined",
        "window-decay3-combined",
        "window-decay6-combined",
        "saved-c-1_cal",
    )
    core = set(general)
    cases = tuple(p.cohorts())
    for ed, first, ids, gate in cases:
        hdr = {
            "edition": ed,
            "evaluation": f"W{first}–12",
            "cohort_minimum_prior_known": first - 1,
        }
        origin = []
        for earlier in range(4, 13):
            ix = gate[p.x["week"][gate] >= earlier + 1]
            origin.append(
                dict(minimum_earlier_calendar_weeks=earlier, **p.population(ix))
            )
        cohorts.append(
            dict(
                **hdr,
                all_external=p.population(ids),
                pilot_history_gate=p.population(gate),
                expanding_origins=origin,
                category_population={
                    k: dict(
                        all_external_eligible=int(
                            np.count_nonzero(p.x["category"][ids] == k)
                        ),
                        **p.population(gate[p.x["category"][gate] == k]),
                    )
                    for k in CATS
                },
            )
        )
        for number_mask, mask, models in (
            (
                "core raw, player, opponent and combination",
                gate,
                (
                    "saved-raw",
                    "window-c08-player",
                    "window-c08-defense",
                    "window-c08-comparable",
                    "window-c08-combined",
                ),
            ),
            (
                "4/8/12 calendar same-mask",
                gate,
                ("window-c04-combined", "window-c08-combined", "window-c12-combined"),
            ),
            (
                "4/8 available calendar control same-mask",
                gate,
                ("window-c04-combined", "window-c08-combined"),
            ),
            (
                "C raw/calibrated with 8-week reconstructions",
                gate,
                ("saved-c-1_raw", "saved-c-1_cal", "window-c08-combined"),
            ),
            (
                "all registered window treatments",
                gate,
                tuple(a.name for a in arm_registry()),
            ),
        ):
            common = mask_summary(p, mask, models)
            record = dict(
                **hdr,
                mask=number_mask,
                arms=list(models),
                all_history_eligible=len(mask),
                **p.population(common),
            )
            if len(common):
                record["method_scores"] = [
                    dict(
                        arm_id=name,
                        category=cat,
                        **p.scores(
                            common[p.x["category"][common] == cat],
                            p.models_n[name],
                            True,
                        ),
                    )
                    for name in models
                    for cat in np.unique(p.x["category"][common])
                ]
            fixed.append(record)
        for ci, cat in enumerate(CATS):
            ix = gate[p.x["category"][gate] == cat]
            for mi, (bas, metric) in enumerate(
                (
                    ("window-c08-player", "multiclass_sum_brier"),
                    ("saved-raw", "absolute_error"),
                )
            ):
                primary.append(
                    dict(
                        **hdr,
                        category=cat,
                        **paired(
                            p,
                            ix,
                            "window-c08-combined",
                            bas,
                            metric,
                            77000 + 100 * first + 2 * ci + mi,
                        ),
                    )
                )
        for j, name in enumerate(p.models):
            if ed == "original_preslate" and name in core:
                bins.extend(dict(**hdr, **b) for b in confidence(p, gate, j, name))
            if name in core:
                for cat in CATS[:10]:
                    ix = gate[p.x["category"][gate] == cat]
                    main_cards.append(
                        dict(
                            **hdr,
                            mask="own, history eligible",
                            category=cat,
                            arm_id=name,
                            **p.scores(ix, j, True),
                        )
                    )

    def all_scores():
        for ed, first, allids, gate in cases:
            hdr = dict(edition=ed, evaluation=f"W{first}–12")
            for mask, ids in (
                ("all original external opportunities", allids),
                ("history eligibility, own model", gate),
            ):
                dim = list(dimensions(ids, p))
                for j, arm in enumerate(p.models):
                    for domain, name, ix, unit in dim:
                        yield dict(
                            **hdr,
                            mask=mask,
                            dimension=domain,
                            value=name,
                            arm_id=arm,
                            **p.scores(ix, j, unit),
                        )
                    if mask == "history eligibility, own model":
                        for cat in CATS[:10]:
                            xc = ids[p.x["category"][ids] == cat]
                            for role in np.unique(p.x["role"][xc]):
                                ix = xc[p.x["role"][xc] == role]
                                yield dict(
                                    **hdr,
                                    mask=mask,
                                    dimension="category and position",
                                    value=cat + "/" + role,
                                    arm_id=arm,
                                    **p.scores(ix, j, True),
                                )
                            for wk in np.unique(p.x["week"][xc]):
                                ix = xc[p.x["week"][xc] == wk]
                                yield dict(
                                    **hdr,
                                    mask=mask,
                                    dimension="category and target week",
                                    value=cat + "/" + str(wk),
                                    arm_id=arm,
                                    **p.scores(ix, j, True),
                                )
                            for sign in (1, -1):
                                ix = xc[p.side[xc, j] == sign]
                                yield dict(
                                    **hdr,
                                    mask=mask,
                                    dimension="category and issued direction",
                                    value=cat + ("/over" if sign == 1 else "/under"),
                                    arm_id=arm,
                                    **p.scores(ix, j, True),
                                )
                        for sign in (1, -1):
                            ix = ids[p.side[ids, j] == sign]
                            yield dict(
                                **hdr,
                                mask=mask,
                                dimension="issued direction",
                                value="over" if sign == 1 else "under",
                                arm_id=arm,
                                **p.scores(ix, j, False),
                            )

    panels_path = public / "windows-panels.ndjson.gz"
    put(panels_path, all_scores())

    def all_pairs():
        for ed, first, _, gate in cases:
            for ci, cat in enumerate(CATS[:10]):
                ix = gate[p.x["category"][gate] == cat]
                for arm in p.models:
                    for bas, metric in (
                        ("saved-raw", "absolute_error"),
                        ("saved-half", "absolute_error"),
                        ("saved-full", "absolute_error"),
                        ("window-c08-player", "multiclass_sum_brier"),
                        ("saved-c-1_cal", "multiclass_sum_brier"),
                    ):
                        if arm == bas:
                            continue
                        outrow = paired(
                            p,
                            ix,
                            arm,
                            bas,
                            metric,
                            77077 + ci,
                            arm in core and bas in ("saved-raw", "saved-c-1_cal"),
                        )
                        outrow["familywise_48"] = None
                        yield dict(
                            edition=ed,
                            evaluation=f"W{first}–12",
                            category=cat,
                            **outrow,
                        )

    pairs_path = public / "windows-matched.ndjson.gz"
    put(pairs_path, all_pairs())

    def reliability():
        for ed, first, _, gate in cases:
            for category in CATS[:10]:
                indices = gate[p.x["category"][gate] == category]
                for j, name in enumerate(p.models):
                    if name not in POINT_ARMS:
                        for row in confidence(p, indices, j, name):
                            yield dict(
                                edition=ed,
                                evaluation=f"W{first}–12",
                                category=category,
                                **row,
                            )

    rel_path = public / "windows-reliability.ndjson.gz"
    put(rel_path, reliability())
    sup = []
    for (edition, arm, component), v in sorted(p.supports.items()):
        sup.append(
            dict(
                edition=edition,
                arm_id=arm,
                component=component,
                subjects=int(v[6]),
                nonzero_ess=int(v[7]),
                pooled_known_donor_rows_repeated=int(v[0]),
                pooled_eligible_donor_rows_repeated=int(v[1]),
                mean_contributing_games=rounded(v[2] / v[6]),
                mean_schedule_blocks=rounded(v[3] / v[6]),
                mean_kish_ess_over_supported=rounded(v[4] / v[7]) if v[7] else None,
                missing_workload_donor_occurrences_repeated=int(v[5]),
            )
        )
    meta = dict(
        schema="section77-history-windows/1",
        season=2026,
        period="full player game",
        registration=REG_SHA,
        registration_git=SCIENTIFIC_COMMIT,
        source_checkpoint="167256f8b78b7af4e736a30f0e949db4900cc760",
        scope="2026 retrospective development. Original pre-slate observed external thresholds and later archive exact statistical-line reconstructions form separate editions. No model fit, line/settlement probability assertion, future outcome or production recommendation.",
        estimator="History laws are conditional on qualified statistical offensive appearance. The neutral no-push binary law assigns 0.5 to each direction, for sum Brier 0.5, binary Brier 0.25 and log loss ln(2) on decisive outcomes; this is a statistical reference. Source C retains its separately saved half-point law and vector class order. Point-only legal comparisons omit proper scores. No category-pooling for numerical errors; donor occurrence totals repeat across offers.",
        producer_readback=pre,
        scored_label_sha256=label_sha,
        source_revisions=src["sources"],
        cases=len(p.ids),
        case_model_rows=len(p.ids) * len(p.models),
        eligibility="Own populations reflect original external lines, restricted four/five earlier same-team positive/known category gate in their primary views. Matched contrasts intersect both forecasts before opening labels; statistical grading requires a known positive offensive result. The forensic edition has no original pregame issue guarantee. Venue action, voids and prices where unknown are not inferred.",
        unsupported={
            "anytime_td": "No matching settled event or offered supported statistical law; binary event requires its own credit contract.",
            "fpts": "Incomplete exact inherited scoring components; a provider fantasy score is not substituted.",
            "A": "No compatible saved forecast matrix at the historical offer origin in the qualified intake. Protected fits were not run.",
            "B": "Completion-law shadow cases with distinct forecast horizon do not qualify for this original matched-origin panel.",
            "support_aware": "W13 is the first genuine support-aware forward numeric issue. The separately reported support-aware historical replay is only partially identified on independently bound W6–12 original source points and external thresholds.",
            "later_current_slate": "Week 13 original issues and later reconstructions are separate. No efficacy from this analysis has been prospectively demonstrated.",
        },
        sources={
            "saved_historical_C": "lab/evaluate.py::c_action_law validates the provider's Under, push, Over ordering and returns named masses; prior frozen H1 comparisons remain exposed.",
            "native_compatibility": "reports/audit5/advanced-programme.json",
            "original_venue_terms": "No fully verified original book action/void or two-sided actionable prices across this cohort; these products are statistical.",
        },
        registry=[
            dict(
                arm_id=a.name,
                family=a.component,
                player_window=(a.punit, a.plen),
                defense_window=(a.dunit, a.dlen),
                half_life=a.decay,
            )
            for a in arm_registry()
        ]
        + [
            dict(
                arm_id=m,
                family="saved strong point"
                if m in POINT_ARMS
                else "saved C historical law",
            )
            for m in [*POINT_ARMS, *("saved-c-" + k for k in C_ARMS)]
        ],
        cohorts=cohorts,
        scores=main_cards,
        paired=primary,
        fixed_masks=fixed,
        confidence_bins=bins,
        support=sup,
        support_aware=support_aware,
        abstention_reasons=[
            dict(edition=e, arm_id=a, reasons=dict(v))
            for (e, a), v in sorted(p.explain.items())
        ],
        partitions=[
            dict(file=path.name, sha256=digest(path), bytes=path.stat().st_size)
            for path in (panels_path, pairs_path, rel_path)
        ],
        inference="Candidate minus baseline. Negative MAE or Brier change favors the candidate on that matched population. 2,000 deterministic NFL-game resamples, game-marginal 95% and prespecified 48-comparison familywise intervals plus leave-one-week-out extremes. Other model/window screens are exploratory. No independent model admission, no fit.",
    )
    (public / "windows-results.json").write_bytes(encode(meta))
    return meta


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=("prepare", "score", "all"))
    ap.add_argument("--intake", required=True, type=Path)
    ap.add_argument("--private", required=True, type=Path)
    ap.add_argument("--public", type=Path, default=ROOT / "reports/section77")
    ap.add_argument("--h1", type=Path)
    ap.add_argument("--support-aware", type=Path)
    ap.add_argument(
        "--rank-edition",
        choices=("exact-rational", "forensic-float"),
        default="exact-rational",
        help="Use forensic-float only to reproduce the superseded diagnostic.",
    )
    a = ap.parse_args()
    if a.mode in ("prepare", "all"):
        if not a.h1:
            ap.error("--h1 is required for the pregrade pass")
        d = prepare(a.intake, a.private, a.h1, a.rank_edition)
        from .sources import immutable_write

        immutable_write(a.private / "pregrade.json", encode(d))
        print(json.dumps(d), flush=True)
    if a.mode in ("score", "all"):
        if not a.support_aware:
            ap.error("--support-aware is required for historical scoring")
        d = build_scores(a.intake, a.private, a.public, a.support_aware)
        print(
            json.dumps(
                dict(
                    cases=d["cases"],
                    case_model_rows=d["case_model_rows"],
                    paired=len(d["paired"]),
                    scores=len(d["scores"]),
                    public_sha256=digest(a.public / "windows-results.json"),
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    main()
