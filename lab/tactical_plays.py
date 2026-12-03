"""Play-level classifications and audited offensive, defensive and player aggregates."""

from collections import Counter, defaultdict
from . import tactical_inputs as src
from .reproduce_rates import TEAMS
from .tactical_credits import divide, num, team

LOC = ("left", "middle", "right", "unknown")
GAP = (
    "left end",
    "left tackle",
    "left guard",
    "middle",
    "right guard",
    "right tackle",
    "right end",
    "unknown",
)
DEPTH = ("behind line", "short 0–9", "intermediate 10–19", "deep 20+", "unknown")


def depth(value):
    if value is None:
        return DEPTH[-1]
    return DEPTH[0] if value < 0 else DEPTH[1] if value < 10 else DEPTH[2] if value < 20 else DEPTH[3]


def gapside(loc, gap):
    if loc == "middle" and not gap:
        return "middle"
    return loc + " " + gap if loc in ("left", "right") and gap in ("guard", "tackle", "end") else "unknown"


def flag(r, k):
    return r.get(k) in ("1", "TRUE", 1, True)


def seconds(clock):
    if not clock or ":" not in clock:
        return None
    m, s = clock.split(":")
    return int(m) * 60 + int(s) if m.isdigit() and s.isdigit() and int(s) < 60 else None


def observed(bucket, name, value):
    if value is not None:
        bucket[name + "_n"] += 1
        bucket[name] += value


class Rollup:
    def __init__(self):
        self.c = Counter()
        self.games = set()

    def add(self, game):
        self.games.add(game)
        return self.c


def prepare(ledger, external):
    chart = {}
    counts = Counter()
    bad = []
    seen = set()
    ledger_rows = []
    eff = []
    teamstats = defaultdict(Rollup)
    rush = defaultdict(Rollup)
    passing = defaultdict(Rollup)
    schemes = defaultdict(Rollup)
    drives = defaultdict(dict)
    rz = defaultdict(set)
    rz_td = defaultdict(set)
    game_epa = defaultdict(list)
    clocks = {}
    for r in src.table(external, src.CHART):
        key = r["nflverse_game_id"], int(r["nflverse_play_id"])
        if key in chart:
            raise ValueError("Duplicate FTN game/play")
        chart[key] = r
    denominators = Counter()
    for r in src.table(external, src.PLAY):
        g = r["game_id"]
        pid = int(r["play_id"])
        key = g, pid
        if key in seen:
            raise ValueError("Duplicate PBP game/play")
        seen.add(key)
        if g not in ledger.games or r["season_type"] != "REG":
            raise ValueError("Play outside the qualified completed game universe")
        w = int(r["week"])
        own = team(r["posteam"])
        opp = team(r["defteam"])
        c = chart.get(key, {})
        if w != int(ledger.games[g]["week"]) or {team(r["home_team"]), team(r["away_team"])} != {
            team(ledger.games[g][k]) for k in ("home_team", "away_team")
        }:
            raise ValueError("Play teams/week disagree with schedule")
        typ = r["play_type"]
        no = typ == "no_play" or flag(r, "play_deleted")
        two = flag(r, "two_point_attempt")
        admin = typ == ""
        at_scrimmage = typ in ("pass", "run", "qb_kneel", "qb_spike") and not no and not two
        snap = at_scrimmage and not flag(r, "qb_kneel") and not flag(r, "qb_spike")
        if at_scrimmage and not ledger.side(g, own, opp or "unknown"):
            raise ValueError("Unbound scrimmage side")
        credits = ledger.credit_by_play.get(key, {})
        poscredits = {p: v for (t, p), v in credits.items() if t == own}
        psums = Counter()
        for v in poscredits.values():
            psums.update(v)
        credited = Counter()
        for v in credits.values():
            credited.update(v)
        red = num(r["yardline_100"])
        epa = num(r["epa"])
        direction = r["run_location"] if r["run_location"] in LOC else "unknown"
        location = r["pass_location"] if r["pass_location"] in LOC else "unknown"
        gap = gapside(r["run_location"], r["run_gap"])
        air = num(r["air_yards"])
        d = depth(air)
        sid = r["fixed_drive"] or r["drive"]
        scramble = flag(r, "qb_scramble")
        types = {
            "administrative": admin,
            "no_play": no,
            "penalty_flag": flag(r, "penalty"),
            "two_point": two,
            "aborted": flag(r, "aborted_play"),
            "kneel": flag(r, "qb_kneel"),
            "spike": flag(r, "qb_spike"),
            "sack": flag(r, "sack"),
            "scramble": scramble,
            "dropback": flag(r, "qb_dropback"),
            "official_attempt": bool(credited["pass_att"]),
            "official_carry": bool(credited["rush_att"]),
            "lateral": any(
                flag(r, k)
                for k in ("lateral_rush", "lateral_reception", "lateral_return", "lateral_recovery")
            ),
            "ftn_throwaway": flag(c, "is_throw_away"),
            "scrimmage": at_scrimmage,
            "tactical_snap": snap,
        }
        types["designed_qb_carry_proxy"] = bool(
            snap
            and not scramble
            and any(v["rush_att"] and ledger.position(g, own, p) == "QB" for p, v in poscredits.items())
        )
        counts.update(k for k, v in types.items() if v)
        counts["plays"] += 1
        counts["ftn_matched"] += bool(c)
        counts["official_attempt_credits"] += credited["pass_att"]
        counts["official_rush_credits"] += credited["rush_att"]
        flags = [k for k, v in types.items() if v]
        ledger_rows.append(
            dict(
                season=2026,
                week=w,
                event=g,
                drive=sid,
                play=pid,
                offense=own,
                defense=opp,
                play_type=typ,
                flags=flags,
                ftn_play=c.get("ftn_play_id"),
                official=dict(credited),
                credits=[(t, p, dict(v)) for (t, p), v in credits.items()],
            )
        )
        if not snap:
            continue
        mode = "pass" if flag(r, "qb_dropback") or typ == "pass" else "run"
        if epa is not None:
            game_epa[w, g, own, opp, mode].append(epa)
        stamp = num(r["game_seconds_remaining"])
        clk = (g, own, sid, r["qtr"])
        prev = clocks.get(clk)
        elapsed = prev - stamp if prev is not None and stamp is not None and 0 <= prev - stamp <= 90 else None
        clocks[clk] = stamp
        for side, t in [("offense", own), ("defense", opp)]:
            b = teamstats[side, t].add(g)
            b["plays"] += 1
            b[mode + "_plays"] += 1
            observed(b, "epa", epa)
            observed(b, mode + "_epa", epa)
            observed(b, "success", int(epa > 0) if epa is not None else None)
            if (
                num(r["qtr"]) in (1, 2, 3)
                and num(r["score_differential"]) is not None
                and abs(float(r["score_differential"])) <= 7
            ):
                b["neutral"] += 1
                b["neutral_pass"] += mode == "pass"
                observed(b, "neutral_proe", num(r["pass_oe"]))
            observed(b, "proe", num(r["pass_oe"]))
            b["attempts"] += psums["pass_att"]
            b["carries"] += psums["rush_att"]
            b["sacks"] += flag(r, "sack")
            b["turnovers"] += int(flag(r, "interception")) + int(flag(r, "fumble_lost"))
            observed(b, "seconds_between_snaps", elapsed)
            b["qb_hits"] += flag(r, "qb_hit")
            b["offensive_tds"] += int(flag(r, "rush_touchdown") or flag(r, "pass_touchdown"))
            y = num(r["yards_gained"])
            observed(b, "explosive", int(y >= (20 if mode == "pass" else 10)) if y is not None else None)
            if r["down"] == "1":
                observed(b, "first_down_epa", epa)
            if sid:
                drive = (g, own, sid)
                time = seconds(r["drive_time_of_possession"])
                if time is not None:
                    old = drives[side, t].get(drive)
                    if old is not None and old != time:
                        raise ValueError("Conflicting possession time within drive")
                    drives[side, t][drive] = time
                else:
                    drives[side, t].setdefault(drive, None)
                if red is not None and red <= 20:
                    rz[side, t].add(drive)
                if flag(r, "rush_touchdown") or flag(r, "pass_touchdown"):
                    rz_td[side, t].add(drive)
        if c:
            flags = {
                k: (flag(c, k) if c.get(k) in ("0", "1", "TRUE", "FALSE", True, False) else None)
                for k in ("is_motion", "is_play_action", "is_screen_pass", "is_rpo")
            }
            for k in ("n_blitzers", "n_pass_rushers", "n_defense_box"):
                n = num(c[k])
                flags[k] = n if n is not None and 0 <= n <= 11 else None
                if n is not None and not 0 <= n <= 11:
                    bad.append(dict(event=g, play=pid, field=k, value=n))
            for side, t in [("offense", own), ("defense", opp)]:
                for k, value in flags.items():
                    if k in ("n_blitzers", "n_pass_rushers") and mode != "pass":
                        continue
                    b = schemes[side, t, k].add(g)
                    b["eligible"] += 1
                    if value is None:
                        continue
                    b["known"] += 1
                    b["sum"] += value
                    if value:
                        b["positive"] += 1
                        observed(b, "epa", epa)
        for identity, v in poscredits.items():
            if not v["rush_att"]:
                continue
            if v["rush_att"] != 1:
                raise ValueError("Ambiguous multiple official carries on one play")
            y = v["rush_yd"]
            role = ledger.position(g, own, identity)
            qbtype = "QB scramble" if scramble else "QB non-scramble" if role == "QB" else role
            for side, t, person in [
                ("offense", own, ""),
                ("defense", opp, ""),
                ("rusher", own, identity or "unknown"),
            ]:
                denominators["rush", side, t, person] += 1
                for kind, group in [("location", direction), ("gap", gap), ("rusher role", qbtype)]:
                    b = rush[side, t, person, kind, group].add(g)
                    b["attempts"] += 1
                    b["yards"] += y
                    b["td"] += v["rush_td"]
                    b["first"] += flag(r, "first_down_rush")
                    b["stuff"] += y <= 0
                    b["explosive"] += y >= 10
                    b["red"] += red is not None and red <= 20
                    b["goal"] += red is not None and red <= 5
                    observed(b, "epa", epa)
                    observed(b, "success", int(epa > 0) if epa is not None else None)
            if identity:
                eff.append((w, g, own, opp, identity, "rush_yd", direction, y))
        target_ids = [p for p, v in poscredits.items() if v["rec_tgt"]]
        passers = [p for p, v in poscredits.items() if v["pass_att"]]
        if (
            any(v["rec_tgt"] != 1 for p, v in poscredits.items() if p in target_ids)
            or len(target_ids) > 1
            or len(passers) > 1
        ):
            raise ValueError("Ambiguous targeted player or passer credit")
        for receiver, v in poscredits.items():
            if not (v["rec_tgt"] or "rec_yd" in v or v["rec"] or v["rec_td"]):
                continue
            targets = v["rec_tgt"]
            caught = v["rec"]
            yards = v["rec_yd"]
            rr = ledger.position(g, own, receiver)
            handles = [("offense", own, ""), ("defense", opp, ""), ("receiver", own, receiver or "unknown")]
            if passers:
                handles.append(("quarterback", own, passers[0] or "unknown"))
            for side, t, person in handles:
                denominators["pass", side, t, person] += targets
                for kind, group in [
                    ("position", rr),
                    ("location", location),
                    ("depth", d),
                    ("position/location/depth", f"{rr} / {location} / {d}"),
                ]:
                    # Joint receiver strata are available for team sides; individuals retain separate axes.
                    if person and kind == "position/location/depth":
                        continue
                    b = passing[side, t, person, kind, group].add(g)
                    b["target"] += targets
                    b["receptions"] += caught
                    b["yards"] += yards
                    b["rec_td"] += v["rec_td"]
                    b["other_yards"] += yards if not targets else 0
                    if targets:
                        b["explosive"] += yards >= 20
                        b["red"] += red is not None and red <= 20
                        b["goal"] += red is not None and red <= 5
                        observed(b, "epa", epa)
                        observed(b, "success", int(epa > 0) if epa is not None else None)
                        observed(b, "air", air)
                        observed(b, "yac", num(r["yards_after_catch"]) if caught else None)
                        b["complete"] += flag(r, "complete_pass")
                        if flag(r, "qb_hit"):
                            b["qb_hit"] += 1
            if targets and receiver:
                eff.append((w, g, own, opp, receiver, "rec_yd", d, yards))
        if target_ids and passers and passers[0]:
            eff.append((w, g, own, opp, passers[0], "pass_yd", d, psums["pass_yd"]))
    counts["ftn_rows"] = len(chart)
    counts["ftn_unmatched"] = len(set(chart) - seen)
    counts["pbp_without_ftn"] = len(seen - set(chart))
    counts["official_credit_play_keys"] = len(ledger.full_credit_keys)
    counts["credit_keys_without_pbp"] = len(ledger.full_credit_keys - seen)
    counts["play_games"] = len({g for g, _ in seen})
    counts["ftn_invalid_values_on_tactical_snaps"] = len(bad)
    for side in ("offense", "defense"):
        for t in TEAMS:
            for k, vv in [("location", LOC), ("gap", GAP)]:
                for v in vv:
                    rush[side, t, "", k, v]
            for k, vv in [
                ("position", ("RB", "TE", "WR", "QB", "FB", "Other", "Unknown")),
                ("depth", DEPTH),
                ("location", LOC),
            ]:
                for v in vv:
                    passing[side, t, "", k, v]
    out_r = []
    out_p = []
    out_t = []
    out_s = []
    for (side, t, p, k, v), a in sorted(rush.items()):
        b = a.c
        n = b["attempts"]
        out_r.append(
            dict(
                context_type=k,
                group=v,
                side=side,
                team=t,
                player=ledger.labels.get(p, p) if p else None,
                gsis_id=p or None,
                games=len(a.games),
                attempts=n,
                share=divide(n, denominators["rush", side, t, p]),
                yards=b["yards"],
                per_carry=divide(b["yards"], n),
                epa=divide(b["epa"], b["epa_n"]),
                epa_known=b["epa_n"],
                success=divide(b["success"], b["success_n"]),
                stuff=divide(b["stuff"], n),
                explosive=divide(b["explosive"], n),
                first_down=divide(b["first"], n),
                touchdowns=b["td"],
                red_zone=b["red"],
                goal_line=b["goal"],
            )
        )
    for (side, t, p, k, v), a in sorted(passing.items()):
        b = a.c
        n = b["target"]
        rec = b["receptions"]
        out_p.append(
            dict(
                context_type=k,
                group=v,
                side=side,
                team=t,
                player=ledger.labels.get(p, p) if p else None,
                gsis_id=p or None,
                games=len(a.games),
                targets=n,
                share=divide(n, denominators["pass", side, t, p]),
                receptions=rec,
                yards=b["yards"],
                credit_only_yards=b["other_yards"],
                completion_rate=divide(b["complete"], n),
                catch_rate=divide(rec, n),
                per_target=divide(b["yards"], n),
                per_reception=divide(b["yards"], rec),
                air_yards=b["air"] if b["air_n"] else None,
                air_known=b["air_n"],
                yac=b["yac"] if b["yac_n"] else None,
                yac_known=b["yac_n"],
                touchdowns=b["rec_td"],
                epa=divide(b["epa"], b["epa_n"]),
                epa_known=b["epa_n"],
                success=divide(b["success"], b["success_n"]),
                explosive=divide(b["explosive"], n),
                red_zone=b["red"],
                goal_line=b["goal"],
                qb_hits=b["qb_hit"],
            )
        )
    prior = defaultdict(list)
    adjusted = defaultdict(list)
    for w in range(1, src.WEEK):
        current = [(g, t, o, m, v) for (wk, g, t, o, m), v in game_epa.items() if wk == w]
        for g, t, o, m, vs in current:
            for side, club, history in [
                ("offense", t, prior["defense", o, m]),
                ("defense", o, prior["offense", t, m]),
            ]:
                if len(history) >= 3:
                    expected = sum(s for s, n in history) / sum(n for s, n in history)
                    adjusted[side, club, m].append((sum(vs) - len(vs) * expected, len(vs)))
        for g, t, o, m, vs in current:
            prior["offense", t, m].append((sum(vs), len(vs)))
            prior["defense", o, m].append((sum(vs), len(vs)))
    for (side, t), a in sorted(teamstats.items()):
        b = a.c
        times = [x for x in drives[side, t].values() if x is not None]
        nr = len(rz[side, t])
        out_t.append(
            dict(
                side=side,
                team=t,
                games=len(a.games),
                plays=b["plays"],
                plays_per_game=divide(b["plays"], len(a.games)),
                epa=divide(b["epa"], b["epa_n"]),
                epa_known=b["epa_n"],
                pass_epa=divide(b["pass_epa"], b["pass_epa_n"]),
                rush_epa=divide(b["run_epa"], b["run_epa_n"]),
                success=divide(b["success"], b["success_n"]),
                neutral_plays=b["neutral"],
                neutral_pass=divide(b["neutral_pass"], b["neutral"]),
                neutral_run=divide(b["neutral"] - b["neutral_pass"], b["neutral"]),
                proe_pp=divide(b["proe"], b["proe_n"]),
                proe_known=b["proe_n"],
                neutral_proe_pp=divide(b["neutral_proe"], b["neutral_proe_n"]),
                drives=len(drives[side, t]),
                drives_per_game=divide(len(drives[side, t]), len(a.games)),
                known_drive_clocks=len(times),
                possession_seconds_per_game=divide(sum(times), len(a.games))
                if len(times) == len(drives[side, t])
                else None,
                attempts=b["attempts"],
                carries=b["carries"],
                qb_hits=b["qb_hits"],
                sacks=b["sacks"],
                turnovers=b["turnovers"],
                explosive=divide(b["explosive"], b["explosive_n"]),
                first_down_epa=divide(b["first_down_epa"], b["first_down_epa_n"]),
                red_zone_drives=nr,
                red_zone_td_rate=divide(len(rz[side, t] & rz_td[side, t]), nr),
                scrimmage_tds=b["offensive_tds"],
                mean_game_clock_seconds_between_plays=divide(
                    b["seconds_between_snaps"], b["seconds_between_snaps_n"]
                ),
                pace_intervals=b["seconds_between_snaps_n"],
            )
        )
        box_rows = [
            r
            for (g, club), r in ledger.team_box.items()
            if (club if side == "offense" else ledger.opponent(g, club)) == t
        ]
        for field in ("attempts", "carries"):
            credited = [num(r[field]) for r in box_rows]
            out_t[-1]["official_" + field] = sum(credited) if all(v is not None for v in credited) else None
        for mode_name in ("pass", "run"):
            matched = adjusted[side, t, mode_name]
            out_t[-1][mode_name + "_opponent_adjusted_epa"] = divide(
                sum(v for v, n in matched), sum(n for v, n in matched)
            )
            out_t[-1][mode_name + "_adjustment_games"] = len(matched)
    for (side, t, k), a in sorted(schemes.items()):
        b = a.c
        out_s.append(
            dict(
                season=2026,
                week=13,
                side=side,
                team=t,
                context_type=k,
                games=len(a.games),
                eligible=b["eligible"],
                known=b["known"],
                mean=divide(b["sum"], b["known"]),
                positive=b["positive"],
                rate=divide(b["positive"], b["known"]),
                positive_epa=divide(b["epa"], b["epa_n"]),
                status="Charted earlier plays",
            )
        )
    return dict(rush=out_r, passing=out_p, teams=out_t, scheme=out_s), ledger_rows, eff, dict(counts), bad


def prior_coverage(external):
    schedule = {
        r["game_id"]: r
        for r in src.table(external, src.SCHEDULE)
        if r["season"] == "2025" and r["game_type"] == "REG"
    }
    counts = defaultdict(Counter)
    games = defaultdict(set)
    seen = set()
    for r in src.table(external, src.HISTORICAL):
        g = r["nflverse_game_id"]
        t = team(r["possession_team"])
        if g not in schedule:
            continue
        identity = g, r["play_id"]
        if identity in seen:
            raise ValueError("Duplicate historical participation play")
        seen.add(identity)
        h, a = (team(schedule[g][k]) for k in ("home_team", "away_team"))
        if t not in (h, a):
            continue
        opp = a if t == h else h
        for f in (
            "defense_man_zone_type",
            "defense_coverage_type",
            "defense_personnel",
            "offense_formation",
            "was_pressure",
            "number_of_pass_rushers",
        ):
            counts[opp, f][r[f] or "Unknown"] += 1
            games[opp, f, r[f] or "Unknown"].add(g)
    return [
        dict(
            season=2025,
            week=None,
            side="defense",
            team=t,
            context_type=f,
            group=v,
            eligible=sum(c.values()),
            known=sum(c.values()) - c["Unknown"],
            observations=n,
            games=len(games[t, f, v]),
            rate=divide(n, sum(c.values()) - c["Unknown"]) if v != "Unknown" else None,
            status="Historical recorded participation",
        )
        for (t, f), c in sorted(counts.items())
        for v, n in sorted(c.items())
    ]
