"""Retrospective W1–12 identity, participation, position-group and opportunity adjudication."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
import unicodedata

from . import tactical_inputs as src
from .tactical_credits import FIELDS, Ledger, num, team
from .tactical_run import verified_archives

BASE = "820ea95885c53cb35ffe8e3cce0bc2a408a37976"
HORIZON = 13
SOURCES = ("sleeper-bios", "final-events", "rosters", "position-types", "target-boxes")


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def norm(value):
    s = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().lower()
    return "".join(re.findall(r"[a-z0-9]+", re.sub(r"\b(?:jr|sr|ii|iii|iv)\.?$", "", s)))


def ident(value):
    return str(value) if value not in (None, "", "NA", "0", 0) else None


class Identity:
    def __init__(self, external, bio):
        self.bio = bio
        self.week = defaultdict(list)
        self.by_gsis = defaultdict(list)
        self.by_birthday = defaultdict(set)
        self.by_id = defaultdict(set)
        self.pfr_lookup = defaultdict(set)
        self.espn_lookup = defaultdict(set)
        for r in src.table(external, src.ROLE):
            gs = ident(r["gsis_id"])
            if not gs:
                continue
            self.week[int(r["week"]), team(r["team"]), gs].append(r)
            self.by_gsis[gs].append(r)
            for k in ("sleeper_id", "espn_id", "rotowire_id", "sportradar_id", "fantasy_data_id", "yahoo_id"):
                if ident(r[k]):
                    self.by_id[k, ident(r[k])].add(gs)
        for r in src.table(external, "players.csv.gz"):
            gs = ident(r["gsis_id"])
            if not gs:
                continue
            self.by_gsis[gs].append(r)
            if ident(r["espn_id"]):
                self.by_id["espn_id", ident(r["espn_id"])].add(gs)
        for gs, rows in self.by_gsis.items():
            for r in rows:
                if r.get("birth_date"):
                    self.by_birthday[r["birth_date"]].add(gs)
                if ident(r.get("pfr_id")):
                    self.pfr_lookup[r["pfr_id"]].add(gs)
                if ident(r.get("espn_id")):
                    self.espn_lookup[r["espn_id"]].add(gs)
        self.results = {}

    def bind(self, sid):
        if sid not in self.results:
            self.results[sid] = self._bind(sid)
        return self.results[sid]

    def _bind(self, sid):
        b = self.bio.get(sid, {})
        birthday = b.get("birth_date")
        claims = defaultdict(set)
        if b.get("gsis_id") in self.by_gsis:
            claims[b["gsis_id"]].add("explicit GSIS")
        for col, val in [("sleeper_id", sid)] + [
            (k, b.get(k)) for k in ("espn_id", "rotowire_id", "sportradar_id", "fantasy_data_id", "yahoo_id")
        ]:
            for gs in self.by_id.get((col, ident(val)), set()):
                if col != "sleeper_id" and (not birthday or gs not in self.by_birthday[birthday]):
                    continue
                if birthday and gs not in self.by_birthday[birthday]:
                    continue
                claims[gs].add(col)
        # An erroneous birth date must not veto three compatible identifier namespaces.
        # Require the exact native Sleeper key, a matching unambiguous named namespace
        # and the recorded full name. A dissenting namespace remains disqualifying here.
        direct = self.by_id.get(("sleeper_id", sid), set())
        if len(direct) == 1:
            gs = next(iter(direct))
            rows = self.by_gsis[gs]
            fullnames = {norm(q.get("full_name") or q.get("display_name")) for q in rows}
            aligned = {"sleeper_id"}
            dissent = set()
            for k in ("rotowire_id", "sportradar_id", "fantasy_data_id", "yahoo_id", "espn_id"):
                hits = self.by_id.get((k, ident(b.get(k))), set())
                if hits == {gs}:
                    aligned.add(k)
                elif hits and gs not in hits:
                    dissent.add(k)
            alias_ids = (set(claims) - {gs}) | {
                i for i in self.by_id.get(("espn_id", ident(b.get("espn_id"))), set()) if i != gs
            }
            wrong_people = bool(alias_ids) and all(
                all(
                    norm(q.get("full_name") or q.get("display_name")) != norm(b.get("full_name"))
                    and q.get("birth_date")
                    and q["birth_date"] != birthday
                    for q in self.by_gsis.get(i, ())
                )
                for i in alias_ids
                if i in self.by_gsis
            )
            if (
                len(aligned) >= 3
                and dissent <= {"espn_id"}
                and wrong_people
                and norm(b.get("full_name")) in fullnames
                and gs in self.by_birthday.get(birthday, set())
            ):
                return (
                    gs,
                    "Native roster ID, full name, DOB and multiple namespaces agree; alternate IDs describe a different person",
                )
            if len(aligned) >= 3 and not dissent and norm(b.get("full_name")) in fullnames:
                if len(claims) <= 1 and (not claims or set(claims) == {gs}):
                    return gs, (
                        "Multiple bound IDs agreement"
                        if gs in self.by_birthday.get(birthday, set())
                        else "Multiple bound IDs and full name agree; DOB conflicts"
                    )
        if len(claims) > 1:
            return None, "Conflicting source identifiers"
        if len(claims) == 1:
            gs = next(iter(claims))
            return gs, " + ".join(sorted(claims[gs]))
        if not birthday or not norm(b.get("full_name")):
            return None, "Missing verified identifiers"
        candidates = []
        for gs in self.by_birthday.get(birthday, ()):
            rows = self.by_gsis[gs]
            fullnames = {
                norm(x)
                for r in rows
                for x in (
                    r.get("full_name"),
                    r.get("display_name"),
                    " ".join([r.get("first_name") or "", r.get("last_name") or ""]),
                )
            }
            if norm(b["full_name"]) not in fullnames:
                continue
            education = {
                norm(v)
                for r in rows
                for v in re.split(r";", r.get("college") or r.get("college_name") or "")
                if norm(v)
            }
            same_size = (
                any(
                    ident(r.get("height")) == ident(b.get("height"))
                    and ident(r.get("weight")) == ident(b.get("weight"))
                    for r in rows
                )
                and b.get("height")
                and b.get("weight")
            )
            if norm(b.get("college")) in education and same_size:
                candidates.append(gs)
        return (
            (candidates[0], "Unique DOB, full name, college, exact height and weight")
            if len(candidates) == 1
            else (None, "Missing verified identifiers")
        )

    def external(self, gs, kind):
        ids = {ident(r.get(kind)) for r in self.by_gsis.get(gs, ()) if ident(r.get(kind))}
        lookup = self.espn_lookup if kind == "espn_id" else self.pfr_lookup
        return next(iter(ids)) if len(ids) == 1 and lookup[next(iter(ids))] == {gs} else None


class Adjudicator:
    def __init__(self, previous, external, sources):
        self.ledger = Ledger(external, external / "play_stats_2026.rds")
        self.ids = Identity(external, sources["sleeper-bios"])
        self.rosters = {(r["event"], r["team"]): r for r in sources["rosters"]}
        self.final = sources["final-events"]
        self.positions = sources["position-types"]
        self.arch = verified_archives(previous / "website")
        self.snaps = {}
        for r in src.table(external, src.SNAP):
            if r["game_type"] == "REG" and int(r["week"]) < HORIZON:
                k = r["game_id"], team(r["team"]), r["pfr_player_id"]
                if k in self.snaps:
                    raise ValueError("Duplicate PFR player and game")
                self.snaps[k] = r
        self.natives = {}
        for r in read(previous / "result/native_cases.json"):
            k = r["week"], r["event"], r["player_id"]
            if k not in self.natives:
                self.natives[k] = r
            elif (self.natives[k]["appearance"], self.natives[k]["team"]) != (r["appearance"], r["team"]):
                raise ValueError("Inconsistent native appearance")

    def roster(self, e, t, gs):
        key = self.ids.external(gs, "espn_id")
        if not key:
            return None
        return self.rosters.get((e, t), {}).get("members", {}).get(key)

    def check(self, week, event, sid, cat, archive_binding=None):
        L = self.ledger
        if not 1 <= week < HORIZON or event not in self.final or event not in L.espn:
            raise ValueError("Nonfinal or out-of-scope target")
        game = L.espn[event]
        if self.final[event]["game"] != game or int(L.games[game]["week"]) != week:
            raise ValueError("Event-week pairing differs")
        gs, basis = self.ids.bind(sid)
        sides = list(self.final[event]["teams"])
        native = self.natives.get((week, event, sid))
        if archive_binding:
            own, opp = archive_binding[:2]
            if not L.side(game, own, opp):
                raise ValueError("Unbound archive side")
        elif native:
            own, opp = native["team"], native["opponent"]
        else:
            # The original provider panel binds event and player; use one independently
            # matched event roster or one exact in-week team in that authenticated event.
            cand = [t for t in sides if gs and self.roster(event, t, gs)]
            if len(cand) != 1:
                cand = [t for t in sides if gs and self.ids.week[week, t, gs]]
            own = cand[0] if len(cand) == 1 else None
            opp = L.opponent(game, own) if own else None
        row = dict(
            week=week,
            event=event,
            game=game,
            team=own,
            opponent=opp,
            player_id=sid,
            category=cat,
            gsis=gs,
            binding=basis,
            previous_native_positive=bool(native and native["appearance"]),
            state="unknown",
            actual=None,
        )
        if not (gs and own):
            row["reason"] = "Unresolved player" if not gs else "Unresolved event side"
            return row
        if native and native["gsis"] and gs != native["gsis"]:
            row["reason"] = "Prior and current GSIS bindings conflict"
            return row
        if not L.side(game, own, opp):
            raise ValueError("Revised person-game outside event")
        roster = self.roster(event, own, gs)
        pfr = self.ids.external(gs, "pfr_id")
        snap = self.snaps.get((game, own, pfr), {}) if pfr else {}
        if snap and (int(snap["week"]) != week or team(snap["opponent"]) != opp):
            raise ValueError("Invalid snap identity")
        off = num(snap.get("offense_snaps"))
        defn = num(snap.get("defense_snaps"))
        st = num(snap.get("st_snaps"))
        pos_snap = any(v and v > 0 for v in (off, defn, st))
        cred = L.credit_by_game.get((game, own, gs), {})
        any_credit = bool(cred)
        dn = bool(roster and roster["did_not_play"])
        start = bool(roster and roster["starter"])
        opp_snap = self.snaps.get((game, opp, pfr), {}) if pfr else {}
        opposite_roster = self.roster(event, opp, gs)
        opposite_positive = (
            bool(L.credit_by_game.get((game, opp, gs)))
            or bool(opposite_roster and opposite_roster["starter"] and opposite_roster["valid"])
            or any((num(opp_snap.get(k)) or 0) > 0 for k in ("offense_snaps", "defense_snaps", "st_snaps"))
        )
        roster_source = self.rosters.get((event, own), {}).get("source")
        scope = self.final[event]
        row.update(
            outcome_model="statistical-completion-v3",
            season=2026,
            source_final_event=scope["source"],
            source_roster=roster_source,
            second_measurement_status="Potential shared official-scorer lineage",
            roster_valid=roster.get("valid") if roster else None,
            original_source_claimed_gsis=self.ids.bio.get(sid, {}).get("gsis_id"),
            original_source_claimed_espn=self.ids.bio.get(sid, {}).get("espn_id"),
        )
        row.update(
            espn_id=self.ids.external(gs, "espn_id"),
            pfr_id=pfr,
            offensive_snaps=off,
            defensive_snaps=defn,
            special_teams_snaps=st,
            roster_dnp=(dn if roster else None),
            roster_starter=(start if roster else None),
            official_credited_components=sorted(cred),
            positive_offensive_work=bool((off or 0) > 0 or any_credit),
        )
        if opposite_positive:
            row["reason"] = "Opposite-team participation contradicts the source team"
            return row
        if dn and (start or pos_snap or any_credit or row["previous_native_positive"]):
            row["reason"] = "Final DNP disagrees with positive participation"
            return row
        if dn:
            row.update(state="dnp", reason="Explicit event-roster DNP and no contradictory participation")
            return row
        if pos_snap:
            why = "Positive offensive snaps" if (off or 0) > 0 else "Positive nonoffensive-only snaps"
        elif any_credit:
            why = "Bound official credit"
        elif start and roster["valid"]:
            why = "Explicit final starter"
        elif (
            row["previous_native_positive"] and roster and roster["valid"] and roster["did_not_play"] is False
        ):
            why = "Positive native appearance corroborated by valid final event entry"
        else:
            row["reason"] = "No qualified positive participation or explicit DNP"
            return row
        value, reason = credit_value(L, game, own, gs, cat)
        if value is None:
            row["reason"] = reason
            return row
        components = ("rush_yd", "rec_yd") if cat == "rush_rec_yd" else (cat,)
        row["credit_witness"] = [
            dict(
                field=f,
                individual_credit=cred.get(f, 0),
                individual_weekly=num(L.box.get((game, own, gs), {}).get(FIELDS[f])),
                team_credit=L.credit_totals[game, own][f],
                team_weekly=num(L.team_box[game, own].get(FIELDS[f])),
                anonymous_credit_present=f in L.credit_by_game.get((game, own, None), {}),
            )
            for f in components
        ]
        row.update(actual=value, state="numeric", reason=why)
        return row


def credit_value(ledger, g, t, gs, cat):
    components = ("rush_yd", "rec_yd") if cat == "rush_rec_yd" else (cat,)
    credit = ledger.credit_by_game.get((g, t, gs), {})
    box = ledger.box.get((g, t, gs), {})
    values = []
    for field in components:
        if (
            field not in FIELDS
            or not ledger.valid.get((g, t, field))
            or field in ledger.credit_by_game.get((g, t, None), {})
        ):
            return None, "Incomplete component credit census"
        v = credit.get(field, 0)
        b = num(box.get(FIELDS[field]))
        if b is not None and v != b:
            return None, "Individual credit and weekly statistic disagree"
        values.append(v)
    return sum(values), None


def classify_panels(adj, previous):
    defensive = []
    provider = []
    controls = Counter()
    for r in read(previous / "supplement-ranks/rank-support-cases.json"):
        if r["qualified"] is None:
            new = adj.check(
                r["week"], str(r["event"]), r["player_id"], r["category"], (r["team"], r["opponent"])
            )
            defensive.append(dict(new, position=r["position"], previous_source_state=r["evidence"]))
    applied = {}
    original = read(previous / "result/provider_cases.json")
    for r in original:
        e, s, w, c = str(r["event"]), r["player_id"], r["week"], r["category"]
        if r["grade"] not in ("unknown", "dnp"):
            continue
        new = adj.check(w, e, s, c, adj.arch.get((w, e, s)))
        if r["grade"] == "dnp":
            controls["prior_dnp_" + new["state"]] += 1
            continue
        key = w, e, s, c
        if key in applied:
            raise ValueError("Duplicate provider key")
        applied[key] = new
        provider.append(new)
    grades = []
    for r in original:
        key = (r["week"], str(r["event"]), r["player_id"], r["category"])
        update = applied.get(key, {})
        new = update.get("state", "unknown")
        original_dnp = r["grade"] == "dnp"
        result = r["actual"] if r["actual"] is not None else update.get("actual")
        grade = "numeric" if result is not None else "dnp" if original_dnp or new == "dnp" else "unknown"
        grades.append(
            dict(
                key=list(key),
                before=r["grade"],
                old_actual=r["actual"],
                after=grade,
                new_actual=result,
                none=r["none"],
                half=r["half"],
                full=r["full"],
                line=r["line"],
                book=r["book"],
            )
        )
    return defensive, provider, grades, dict(controls)


def targets(adj, prior, boxes):
    mismatches = [
        r for r in read(prior / "result/period_independent_assertions.json") if r["state"] == "Disagreement"
    ]
    targets = {}
    L = adj.ledger
    for r in mismatches:
        key = (r["event"], r["team"], r["player"])
        if key in targets:
            raise ValueError("Duplicate reviewed target")
        g, t, p = key
        wk = int(L.games[g]["week"])
        roles = adj.ids.week[wk, t, p]
        if not roles:
            raise ValueError("Official target lacks a weekly roster")
        tokens = {
            q.get(c, "").split("/")[-1]
            for q in adj.ids.by_gsis[p]
            for c in ("headshot", "headshot_url")
            if q.get(c)
        }
        labels = {norm(n) for q in adj.ids.by_gsis[p] for n in [q.get("last_name", "")] if n}
        hits = [
            q
            for q in boxes[g]["teams"][t]
            if q["image_token"] in tokens and norm(q["label"].partition(".")[2]) in labels
        ]
        if len(hits) != 1:
            raise ValueError("Unbound or ambiguous NFL target assertion")
        h = hits[0]
        # Guard against an image or name shared by two historical teammates.
        for other in L.people_by_side[g, t]:
            if other == p:
                continue
            if any(
                (
                    q.get("headshot", "").split("/")[-1] == h["image_token"]
                    or q.get("headshot_url", "").split("/")[-1] == h["image_token"]
                )
                for q in adj.ids.by_gsis.get(other, [])
            ):
                raise ValueError("Ambiguous NFL image binding")
        actual = L.credit_by_game.get(key, {})
        if h["rec"] != actual.get("rec", 0) or h["rec_yd"] != actual.get("rec_yd", 0):
            raise ValueError("Stable target identity disagrees on receiving companions")
        accepted = h["rec_tgt"] if h["rec_tgt"] == r["espn"] else None
        targets[key] = dict(
            event=g,
            week=wk,
            team=t,
            player=p,
            old=r["computed"],
            espn=r["espn"],
            nfl=h["rec_tgt"],
            accepted=accepted,
            source=boxes[g]["source"],
            earlier_espn_hash=r["source"],
            binding="Unique week/team, official image token, surname, receptions and yards",
            play_attribution="Unadjudicated; numeric targets only",
        )
        if r["computed"] != actual.get("rec_tgt", 0):
            raise ValueError("Prior target credit disagreement no longer matches the preserved release")
    return targets


def play_candidates(L, external, disputes):
    pool = defaultdict(list)
    for r in src.table(external, src.PLAY):
        g, p, t = r["game_id"], ident(r["receiver_player_id"]), team(r["posteam"])
        key = g, t, p
        if key not in disputes:
            continue
        play = int(float(r["play_id"]))
        if (g, play) not in L.full_credit_keys or not L.credit_by_play.get((g, play), {}).get((t, p), {}).get(
            "rec_tgt", 0
        ):
            pool[key].append(
                dict(
                    play=play,
                    qtr=r["qtr"],
                    kind=r["play_type"],
                    penalty=num(r["penalty"]),
                    no_play=r["play_type"] == "no_play",
                    conversion=num(r["two_point_attempt"]),
                    official_pass_attempt=num(r["pass_attempt"]),
                )
            )
    for key, rec in disputes.items():
        g, t, p = key
        rec["pbp_receiver_without_stat115"] = sorted(pool[key], key=lambda r: r["play"])
        rec["stat115_plays"] = [
            pid
            for (game, pid), credits in sorted(L.credit_by_play.items())
            if game == g and credits.get((t, p), {}).get("rec_tgt")
        ]
    return disputes


def role_completions(adj, prior):
    records = read(prior / "supplement-ranks/rank-support-role-claims.json")
    enriched = []
    by = defaultdict(list)
    for r in records:
        q = dict(r)
        g, t, p = q["event"], q["team"], q["player"]
        e = next(e for e, x in adj.final.items() if x["game"] == g)
        ESPN = adj.roster(e, t, p)
        snap = adj.ledger.snaps.get((g, t, p), {})
        reported = adj.positions.get(ESPN["position"]) if ESPN and ESPN["valid"] else None
        q.update(
            espn_final_position=reported,
            off_snap=num(snap.get("offense_snaps")),
            def_snap=num(snap.get("defense_snaps")),
            strict_v3=q["confirmed"],
            crediting_role=q["confirmed"],
        )
        if q["confirmed"]:
            q["reason"] = "Earlier RB/HB confirmation"
        elif (
            (q["snap"], q["box"], reported) == ("FB", "RB", "FB")
            and q["roster"] == ["RB"]
            and (q["off_snap"] or 0) > 0
        ):
            q.update(
                strict_v3="FB",
                crediting_role="FB",
                reason="PFR snap role and final event roster agree on specific fullback designation",
            )
        elif (
            (q["snap"], q["box"], reported) == ("WR", "CB", "WR")
            and q["roster"] == ["WR"]
            and (q["off_snap"] or 0) > 0
        ):
            q.update(
                crediting_role="WR",
                reason="Two-way player. Nominal offensive WR supported; tactical role on credited play withheld",
            )
        else:
            q["reason"] = "Specific role on offensive play remains unresolved"
        by[g, t].append(q)
        enriched.append(q)
    original = read(prior / "result/position_games.json")
    old3 = read(prior / "supplement-ranks/rank-support-group-games.json")
    saved = {(r["event"], r["team"], r["position"], r["category"]): r["strict"] for r in old3}
    out = []
    for r in original:
        key = r["event"], r["team"], r["position"], r["category"]
        g, t, pos, c = key
        fields = ("rush_yd", "rec_yd") if c == "rush_rec_yd" else (c,)
        if set(r["withheld"]) - {"unallocated player role"}:
            a = b = s = None
        else:
            from .rank_support import role_bounds

            def totals(mode):
                claims = [
                    (v[mode], v["candidate_roles"], sum(v["official_credits"].get(f, 0) for f in fields))
                    for v in by[g, t]
                ]
                return role_bounds(pos, r["provisional_sum"], claims)

            a = totals("confirmed")[0]
            b = totals("strict_v3")[0]
            s = totals("crediting_role")[0]
        if a != saved.pop(key) or (a is not None and b != a):
            raise ValueError("Earlier certified group changed")
        out.append(
            dict(
                event=g,
                team=t,
                opponent=r["opponent"],
                position=pos,
                category=c,
                old=a,
                strict=b,
                offensive_nominal_sensitivity=s,
            )
        )
    if saved:
        raise ValueError("Missing position-group game")
    return out, enriched


def ranks(adj, prior, defense, group, disputes):
    from .rank_support import rank
    from .tactical_credits import DEN, divide

    updates = {(r["week"], r["event"], r["player_id"], r["category"]): r for r in defense}
    frames = defaultdict(Counter)
    details = []
    covered = Counter()
    for r in read(prior / "supplement-ranks/rank-support-cases.json"):
        g, t, p, c = r["nflverse_game"], r["team"], r["gsis"], r["category"]
        u = updates.get((r["week"], r["event"], r["player_id"], c))
        v = r["qualified"]
        den = r["qualified_den"]
        if u and u["state"] == "numeric":
            if v is not None:
                raise ValueError("Unexpected extant outcome in residual frame")
            v = u["actual"]
            p = u["gsis"]
            if DEN[c] == "off_snp":
                den = u["offensive_snaps"]
            else:
                pieces = [credit_value(adj.ledger, g, t, p, f)[0] for f in DEN[c].split("+")]
                den = sum(pieces) if all(v is not None for v in pieces) else None
            if den is not None and den <= 0:
                den = None
        out = (r["opponent"], r["position"], c)
        stats = frames[out]
        stats["appearances"] += 1
        stats["new_known"] += v is not None
        stats["old_known"] += r["qualified"] is not None
        stats["old_num"] += r["qualified"] or 0
        stats["new_num"] += v or 0
        if r["qualified"] is not None and (r["qualified_den"] or 0) > 0:
            stats["old_matched_num"] += r["qualified"]
            stats["old_denom"] += r["qualified_den"]
        target = disputes.get((g, t, p))
        delta = 0
        if target and target["accepted"] is not None and "rec_tgt" in DEN[c]:
            old_t = target["old"]
            new_t = target["accepted"]
            delta = new_t - old_t
            if DEN[c] == "rec_tgt":
                den = new_t
            else:
                credit = adj.ledger.credit_by_game[g, t, p]
                den = credit.get("rush_att", 0) + new_t
            if den <= 0:
                den = None
            covered["eligible_source_target_rows"] += 1
        if r["exposure_conflict"]:
            covered["previous_exposure_conflicts"] += 1
            covered["linked_exposure_conflicts"] += bool(
                target and target["accepted"] is not None and "rec_tgt" in DEN[c]
            )
        if v is not None and den:
            stats["new_matched_num"] += v
            stats["new_denom"] += den
        if u or delta:
            details.append(
                dict(
                    event=g,
                    team=t,
                    player_id=r["player_id"],
                    gsis=p,
                    position=r["position"],
                    category=c,
                    opponent=r["opponent"],
                    previous_value=r["qualified"],
                    new_value=v,
                    previous_den=r["qualified_den"],
                    new_den=den,
                    official_target_change=delta,
                    previous_exposure_dispute=r["exposure_conflict"],
                )
            )
    for r in group:
        s = frames[r["opponent"], r["position"], r["category"]]
        s["games"] += 1
        for field in ("old", "strict", "offensive_nominal_sensitivity"):
            s[field + "_games"] += r[field] is not None
            s[field + "_sum"] += r[field] or 0
    res = []
    from .reproduce_rates import TEAMS

    for pos, cat in sorted({(p, c) for t, p, c in frames}):
        part = {}
        for t in TEAMS:
            c = frames[t, pos, cat]
            d = dict(
                team=t,
                position=pos,
                category=cat,
                season=2026,
                week=13,
                model="statistical-completion-v3",
                appearances=c["appearances"],
                prior_known=c["old_known"],
                known=c["new_known"],
                prior_complete=c["old_games"],
                complete=c["strict_games"],
                nominal_complete=c["offensive_nominal_sensitivity_games"],
                scheduled_games=c["games"],
                prior_opportunities=c["old_denom"],
                opportunities=c["new_denom"],
                support="Retrospective credited statistics",
                prior_production=divide(c["old_num"], c["old_known"]),
                production=divide(c["new_num"], c["new_known"]),
                prior_efficiency=divide(c["old_matched_num"], c["old_denom"]),
                efficiency=divide(c["new_matched_num"], c["new_denom"]),
            )
            for m, field in (
                ("prior_group", "old"),
                ("group", "strict"),
                ("nominal", "offensive_nominal_sensitivity"),
            ):
                d[m] = divide(c[field + "_sum"], c[field + "_games"])
            part[t] = d
        for fld in (
            "prior_production",
            "production",
            "prior_efficiency",
            "efficiency",
            "prior_group",
            "group",
            "nominal",
        ):
            for t, n in rank({t: v[fld] for t, v in part.items()}, cat == "pass_int").items():
                part[t][fld + "_rank"] = n
        res.extend(part.values())
    # Compare all six frozen input measures/ranks before describing changes.
    prior_pack = src.ROOT / "site/data/rank-support"
    index = read(prior_pack / "manifest.json")["datasets"][0]
    verified = {
        (r["team"], r["position"], r["category"]): r
        for f in index["partitions"]
        for r in read(prior_pack / f["path"])
    }
    for r in res:
        b = verified.pop((r["team"], r["position"], r["category"]))
        for new, old in (
            ("prior_group", "group_v2"),
            ("prior_group_rank", "group_v2_rank"),
            ("prior_known", "reconciled_known"),
            ("prior_efficiency", "reconciled_rate"),
            ("prior_efficiency_rank", "reconciled_rate_rank"),
            ("prior_production", "reconciled"),
            ("prior_production_rank", "reconciled_rank"),
            ("prior_complete", "strict_complete_games"),
        ):
            if r[new] != b[old]:
                raise ValueError("Earlier denominator or rank has drifted")
    if verified:
        raise ValueError("Missing earlier rank")
    return res, details, dict(covered)


def score_panel(rows):
    out = []
    for cat in sorted({r["key"][3] for r in rows}):
        pop = [r for r in rows if r["key"][3] == cat]
        for edition, field in (("previous", "old_actual"), ("revised", "new_actual")):
            for arm in ("none", "half", "full"):
                scored = [r for r in pop if r[field] is not None and r[arm] is not None]
                errs = [r[arm] - r[field] for r in scored]
                sides = Counter()
                for r in pop:
                    if r[arm] is None or r["line"] is None:
                        sides["abstain"] += 1
                        continue
                    side = "over" if r[arm] > r["line"] else "under" if r[arm] < r["line"] else "abstain"
                    if side == "abstain":
                        sides["abstain"] += 1
                        continue
                    y = r[field]
                    dnp = r["after"] == "dnp" if edition == "revised" else r["before"] == "dnp"
                    result = (
                        "dnp"
                        if dnp
                        else "unknown"
                        if y is None
                        else "push"
                        if y == r["line"]
                        else "win"
                        if (y > r["line"]) == (side == "over")
                        else "loss"
                    )
                    sides[side + "_" + result] += 1
                out.append(
                    dict(
                        category=cat,
                        edition=edition,
                        model=arm,
                        population=len(pop),
                        available=len([r for r in pop if r[arm] is not None]),
                        scored=len(scored),
                        games=len({r["key"][1] for r in scored}),
                        weeks=len({r["key"][0] for r in scored}),
                        mae=round(statistics.mean(map(abs, errs)), 6),
                        rmse=round(math.sqrt(statistics.mean(v * v for v in errs)), 6),
                        bias=round(statistics.mean(errs), 6),
                        states=dict(sides),
                    )
                )
    return out


def summarise_cases(data):
    return dict(
        rows=len(data),
        distinct_player_games=len({(r["event"], r["player_id"]) for r in data}),
        distinct_players=len({r["player_id"] for r in data}),
        distinct_games=len({r["event"] for r in data}),
        states=dict(Counter(r["state"] for r in data)),
        reasons=dict(Counter(r["reason"] for r in data)),
        known_zeros=sum(r["actual"] == 0 for r in data),
        known_nonzeros=sum(r["actual"] not in (None, 0) for r in data),
        qualified_dnp_player_games=len({(r["event"], r["player_id"]) for r in data if r["state"] == "dnp"}),
        still_unknown_player_games=len(
            {(r["event"], r["player_id"]) for r in data if r["state"] == "unknown"}
        ),
    )


def old_label_check(adj, previous):
    result = Counter()
    for r in read(previous / "result/provider_cases.json"):
        if r["actual"] is None:
            continue
        w, e, s = r["week"], r["event"], r["player_id"]
        t = adj.arch.get((w, e, s))
        if not t:
            continue
        gs = adj.ids.bind(s)[0]
        if not gs:
            continue
        m = adj.roster(e, t[0], gs)
        if m:
            result["known_labels_bound_to_event_roster"] += 1
            result["known_labels_contradicted_by_explicit_DNP"] += m["did_not_play"]
    return dict(result)


def run(previous, external, sources, report_dir, private):
    bindings = read(src.ROOT / "reports/audit4/integrity-inputs.json")
    for folder, expected in ((previous, bindings["previous_root"]), (external, bindings["external_root"])):
        for filename, sha in expected.items():
            if digest(folder / filename) != sha:
                raise ValueError("Changed previously qualified input: " + filename)
    if digest(sources / "input-receipts.json") != bindings["new_projection_manifest"]:
        raise ValueError("Unregistered external evidence revision")
    receipts = read(sources / "input-receipts.json")
    provenance = {k: digest(sources / (k + ".json")) for k in SOURCES}
    if any(receipts["projection_sha256"].get(k + ".json") != v for k, v in provenance.items()):
        raise ValueError("Source projection digest mismatch")
    source_data = {k: read(sources / (k + ".json")) for k in SOURCES}
    adj = Adjudicator(previous, external, source_data)
    defense, provider, grades, ctl = classify_panels(adj, previous)
    dis = play_candidates(adj.ledger, external, targets(adj, previous, source_data["target-boxes"]))
    groups, roles = role_completions(adj, previous)
    table, changes, exposure = ranks(adj, previous, defense, groups, dis)
    from .statistical_completion_scores import verify_case, comparisons, fixed_lists

    # Independently named Website fallback outside the 8,664 literal provider pairs.
    # Save it separately so the original matched denominator cannot silently expand.
    h1_fallback = [
        adj.check(9, "401873045", "4351", category, ("NYJ", "KC")) for category in ("rec", "rec_yd")
    ]
    for r in defense + provider + h1_fallback:
        verify_case(r)
    from .statistical_completion_propagation import period_effects, factor_grade_sensitivity

    period_summary, period_cases, player_periods = period_effects(adj, previous, roles, dis, groups)
    factor_sensitivity = factor_grade_sensitivity(previous, grades)
    from .statistical_completion_touchdowns import touchdown_components

    td_summary, td_cases = touchdown_components(adj.ledger, external)
    scores = score_panel(grades)
    paired = comparisons(grades)
    selection, order = fixed_lists(previous, grades)
    private.mkdir(parents=True, exist_ok=True)
    outputs = {
        "defense-residuals": defense,
        "provider-residuals": provider,
        "provider-grades": grades,
        "position-game-v3": groups,
        "historical-role-decisions": roles,
        "opportunity-corrections": list(dis.values()),
        "affected-native-cases": changes,
        "alpha-original-grade-joins": order,
        "h1-fallback": h1_fallback,
        "observed-touchdown-components": td_cases,
        "changed-position-periods": period_cases,
        "player-period-targets": player_periods,
    }
    for name, rows in outputs.items():
        src.put(private / (name + ".json"), rows)
    states = Counter(r["after"] for r in grades)
    earlier_states = Counter("numeric" if r["old_actual"] is not None else r["before"] for r in grades)
    result = dict(
        baseline=BASE,
        model="statistical-completion-v3",
        source_observation_scope="Retrospective revised facts, W1–12 of 2026",
        old_defense_known=sum(r["prior_known"] for r in table),
        defense=summarise_cases(defense),
        provider=summarise_cases(provider),
        old_provider=dict(earlier_states),
        revised_provider=dict(states),
        prior_dnp_controls=ctl,
        common_numeric_prior_and_revised=sum(
            r["old_actual"] is not None and r["new_actual"] is not None for r in grades
        ),
        changed_previously_numeric=sum(
            r["old_actual"] is not None and r["old_actual"] != r["new_actual"] for r in grades
        ),
        final_roster_controls=old_label_check(adj, previous),
        original_role_group_complete=sum(r["old"] is not None for r in groups),
        strict_role_group_complete=sum(r["strict"] is not None for r in groups),
        nominal_sensitivity_group_complete=sum(
            r["offensive_nominal_sensitivity"] is not None for r in groups
        ),
        total_group_games=len(groups),
        remaining_groups=sorted(
            [
                [p, c, n]
                for (p, c), n in Counter(
                    (r["position"], r["category"]) for r in groups if r["strict"] is None
                ).items()
            ]
        ),
        role_states=dict(Counter(r["reason"] for r in roles)),
        target_disagreements=len(dis),
        reviewed_target_games=len({g for g, t, p in dis}),
        target_readbacks_agree=sum(r["accepted"] is not None for r in dis.values()),
        target_counts_up=sum(r["nfl"] > r["old"] for r in dis.values()),
        target_counts_down=sum(r["nfl"] < r["old"] for r in dis.values()),
        native_opportunity_conflicts=exposure,
        different_reconciled_ranks={
            m: sum(r[m + "_rank"] != r["prior_" + m + "_rank"] for r in table)
            for m in ("production", "efficiency", "group")
        },
        native_appearance_mass=sum(r["appearances"] for r in table),
        reconciled_known_appearances=sum(r["known"] for r in table),
        provider_point_scores_and_directions=scores,
        paired_game_uncertainty=paired,
        fixed_scaled_gap_results=selection,
        retained_issues="Original points, memberships and lines remain bound to their original revision.",
        source_vintages=provenance,
        source_manifest_hash=digest(sources / "input-receipts.json"),
        private_output_sha256={n: digest(private / (n + ".json")) for n in outputs},
    )
    for name, data in (
        ("integrity-summary", result),
        ("integrity-ranks", table),
        ("integrity-propagation", period_summary),
        ("integrity-factor-sensitivity", factor_sensitivity),
        ("integrity-sources", receipts),
        ("integrity-touchdown-fantasy", td_summary),
    ):
        src.put(report_dir / (name + ".json"), data)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("previous", "external", "sources", "report-dir", "private"):
        cli.add_argument("--" + key, type=Path, required=True)
    print(
        json.dumps(
            {
                k: v
                for k, v in run(**vars(cli.parse_args())).items()
                if k
                not in (
                    "provider_point_scores_and_directions",
                    "private_output_sha256",
                    "source_vintages",
                    "paired_game_uncertainty",
                    "fixed_scaled_gap_results",
                )
            },
            sort_keys=True,
        )
    )
