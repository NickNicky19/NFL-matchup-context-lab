"""Exact-event, time-qualified Website health/depth facts and NWS area forecasts."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import timedelta
import re

from .chronology import VersionedFact, as_of
from .evaluate import instant
from .export_history import event_map, identify, normalized
from .store import TEAMS


@dataclass(frozen=True)
class Event:
    season: int
    week: int
    event: str
    home: str
    away: str
    kickoff: str

    def __post_init__(self):
        home, away = normalized(self.home),normalized(self.away)
        if (type(self.season) is not int or type(self.week) is not int or not 1<=self.week<=18
                or not isinstance(self.event,str) or not self.event.isdecimal() or
                home not in TEAMS or away not in TEAMS or home==away):
            raise ValueError("Invalid event, season, week or franchise identity")
        object.__setattr__(self,"home",home)
        object.__setattr__(self,"away",away)
        object.__setattr__(self,"kickoff",instant(self.kickoff).isoformat())


@dataclass(frozen=True)
class ContextFact:
    event: Event
    evidence: VersionedFact
    max_age_seconds: int | None = None


def events_for(board):
    games = event_map(board["games"])
    return {event:Event(board["season"],board["week"],event,normalized(g["home"]),
                        normalized(g["away"]),g["kickoff"]) for event,g in games.items()}


def fact(event, kind, subject, value, revision, observed, updated, available, collected, persisted, max_age=None):
    key = (event.event,kind,*subject)
    data = VersionedFact(key,value,revision,kind,event.season,event.week,event.event,observed,updated,
                         available,collected,persisted)
    return ContextFact(event,data,max_age)


def board_context(board, depth, *, revision, available, first_captured, first_persisted):
    """The source facts are the Website's dated report and its nominal depth listing."""
    if any(depth.get(key)!=board[key] for key in ("season","week","generated_at")):
        raise ValueError("Mismatched board/depth source editions")
    games = event_map(board["games"])
    events = events_for(board)
    edition = board["generated_at"]
    result = []
    players = set()
    for p in board["players"]:
        if p["pos"]=="DEF":
            continue
        r = identify(p,games,board["season"],board["week"])
        event, team, pid = events[r["event"]],r["team"],r["player_id"]
        binding = event.event,team,pid
        if binding in players:
            raise ValueError("Ambiguous personnel/event membership")
        players.add(binding)
        report = p.get("inj_report") or {}
        if report.get("status"):
            result.append(fact(event,"pregame_injury_report",(team,pid),report["status"],revision,
                               report.get("date"),edition,available,first_captured,first_persisted))
    for event in events.values():
        for team in (event.home,event.away):
            for group in depth["teams"][team]["depth"]:
                occurrence = Counter()
                for slot in group["rows"]:
                    role = slot["slot"]
                    occurrence[role]+=1
                    for ordinal, member in enumerate(slot["players"],1):
                        pid = str(member["id"]) if member.get("id") else None
                        if (event.event,team,pid) not in players:
                            continue
                        identity = (team,group["kind"],group["formation"],role,occurrence[role],ordinal)
                        # At first persistence the archive proves possession of both bound files.
                        # The provider's earlier underlying depth-report issue remains unknown.
                        result.append(fact(event,"pregame_roster",identity,pid,revision,edition,edition,
                                           available,first_persisted,first_persisted))
    return result


def area_forecasts(packet, *, revision, first_persisted):
    """Accept only replayed, complete area forecasts. Roof and on-field exposure stay separate."""
    receipts = {r["sha256"]:r for r in packet["sources"]}
    result = []
    seen = set()
    for item in packet["events"]:
        if item["event"] in seen:
            raise ValueError("Multiple weather records for one event")
        seen.add(item["event"])
        wx = item.get("weather",{})
        if item["status"]!="ELIGIBLE_CONTEXT" or wx.get("full_window_covered") is not True:
            continue
        f = item["fields"]
        if (f["season"],f["week"],f["game_id"])!=(packet["season"],packet["week"],item["event"]):
            raise ValueError("Weather fact and packet event binding disagree")
        event = Event(f["season"],f["week"],f["game_id"],normalized(f["home_team"]),
                      normalized(f["away_team"]),f["kickoff_utc"])
        bound = item["source_hashes"]
        if wx["hourly_source_sha256"]!=bound["hourly"] or wx["points_source_sha256"]!=bound["points"]:
            raise ValueError("Qualified forecast source receipt mismatch")
        # The composite becomes available after the last required receipt, including the valid kickoff window.
        capture = max((receipts[d]["captured_at"] for d in bound.values()),key=instant)
        if instant(capture)>instant(item["cutoff"]) or instant(item["cutoff"])>instant(packet["completed_at"]):
            raise ValueError("Area forecast dependencies arrived after the composite capture")
        if instant(item["period_spec"]["valid_until_utc"])<instant(event.kickoff)+timedelta(hours=4):
            raise ValueError("Incomplete weather qualification window")
        result.append(fact(event,"forecast_weather",("area_hourly",),wx["periods"],revision,capture,
                           wx["forecast_updated_at"],item["cutoff"],packet["completed_at"],first_persisted,
                           item["period_spec"]["max_forecast_age_seconds"]))
    return result


def context_as_of(facts, target, *, cutoff, issued, origin="frozen_week"):
    """Return the latest eligible version of each exact subject fact as known by this decision."""
    candidates = []
    for candidate in facts:
        if candidate.event!=target:
            continue
        if not re.fullmatch(r"(?:[a-f0-9]{40}|[a-f0-9]{64})",candidate.evidence.revision or ""):
            continue
        if candidate.max_age_seconds is not None:
            if not candidate.evidence.updated_at:
                continue
            age = instant(cutoff)-instant(candidate.evidence.updated_at)
            if age<timedelta(0) or age>timedelta(seconds=candidate.max_age_seconds):
                continue
        candidates.append(candidate.evidence)
    return as_of(candidates,target_season=target.season,target_week=target.week,target_event=target.event,
                 kickoff=target.kickoff,cutoff=cutoff,issue=issued,origin=origin)


def summary_by_kind(facts, events, cutoff, issued):
    groups = defaultdict(list)
    for item in facts:
        groups[item.event.event].append(item)
    qualified = Counter()
    for event in events.values():
        result = context_as_of(groups[event.event],event,cutoff=cutoff,issued=issued)
        qualified.update(key[1] for key in result)
    counts = Counter(item.evidence.kind for item in facts)
    return {kind:{"examined":total,"eligible":qualified[kind]} for kind,total in sorted(counts.items())}
