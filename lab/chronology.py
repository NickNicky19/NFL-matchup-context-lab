"""As-of filters for future qualified data and independent chronology probes.

The retrospective workload archive has unknown original availability clocks. It
does not pass this authenticated-origin gate on the strength of an event date.
"""
from collections import defaultdict
from dataclasses import dataclass
import re
from .evaluate import available_at_origin, instant


@dataclass(frozen=True)
class VersionedFact:
    key: tuple
    value: object
    revision: str
    kind: str
    season: int
    week: int
    source_event_id: str
    observed_at: str | None
    updated_at: str | None
    available_at: str | None
    collected_at: str | None
    persisted_at: str | None
    final_at: str | None = None


PREGAME_KINDS = frozenset(("forecast_weather", "verified_roof_decision", "pregame_injury_report",
                           "pregame_roster", "pregame_opportunity", "saved_quote", "saved_model_forecast"))
HISTORICAL_KINDS = frozenset(("historical_actual", "observed_weather", "historical_participation",
                              "settled_outcome", "early_exit_annotation", "completed_peer_game"))


def admissible(fact, *, target_season, target_week, target_event, cutoff, issue, kickoff, origin):
    if origin not in ("frozen_week","registered_within_week"):
        raise ValueError("unregistered forecast origin")
    if not fact.revision or not fact.source_event_id or fact.kind not in HISTORICAL_KINDS | PREGAME_KINDS:
        return False
    if not available_at_origin(observed_at=fact.observed_at,source_updated_at=fact.updated_at,
                               available_at=fact.available_at,first_capture=fact.collected_at,
                               cutoff=cutoff,issued=issue,kickoff=kickoff):
        return False
    try:
        if not (instant(fact.collected_at) <= instant(fact.persisted_at) <= instant(cutoff)):
            return False
        if fact.kind in HISTORICAL_KINDS:
            if not (instant(fact.final_at) <= instant(fact.available_at)) or fact.source_event_id==target_event:
                return False
            if (fact.season,fact.week) > (target_season,target_week):
                return False
            if (fact.season,fact.week)==(target_season,target_week) and origin=="frozen_week":
                return False
        elif (fact.season,fact.week,fact.source_event_id)!=(target_season,target_week,target_event):
            return False
    except (TypeError,ValueError):
        return False
    return True


def as_of(facts, **origin):
    versions=defaultdict(list)
    for f in facts:
        if admissible(f, **origin):
            versions[f.key].append(f)
    result={}
    for key, rows in versions.items():
        latest=max(instant(r.updated_at) for r in rows)
        current=[r for r in rows if instant(r.updated_at)==latest]
        if any((r.revision,r.value)!=(current[0].revision,current[0].value) for r in current):
            raise ValueError("conflicting eligible facts at the same revision clock")
        result[key]=current[0].value
    return result


def calibration_history(rows, *, selection_end, calibration_end, target_cutoff):
    """Eligibility before any possible fit. Do not train/score on unresolved or duplicate keys."""
    boundaries=tuple(map(instant,(selection_end,calibration_end,target_cutoff)))
    if not boundaries[0] < boundaries[1] <= boundaries[2]:
        raise ValueError("overlapping development and final evaluation boundaries")
    accepted=[]
    seen=set()
    for r in rows:
        key=r["identity"]
        if key in seen:
            raise ValueError("duplicate calibration identity")
        seen.add(key)
        try:
            cutoff, inputs_known, issued, frozen, kickoff, settled, available, persisted = map(
                instant, (r["origin_cutoff"], r["last_input_available"], r["issued"], r["forecast_persisted"],
                          r["kickoff"], r["settled"], r["available"], r["persisted"]))
        except (KeyError,TypeError,ValueError):
            continue
        # Evidence binding is verified by the source reader before this temporal gate.
        if (r["status"] == "settled" and r["forecast_frozen"] is True and r.get("source_revision")
                and re.fullmatch(r"[0-9a-f]{64}", r.get("forecast_sha256", ""))
                and inputs_known <= cutoff <= issued <= frozen < kickoff
                and boundaries[0] <= issued < kickoff <= settled <= available <= persisted < boundaries[1]):
            accepted.append(key)
    return sorted(accepted)
