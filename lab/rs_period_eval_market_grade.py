"""Owner-side statistical grades and ordered ticket outcomes for restricted period thresholds."""

from collections import Counter, defaultdict
from hashlib import sha256
from math import fsum, log
from pathlib import Path
import argparse
import gzip
import json
from .evaluate import instant
from .rs_period_eval_inputs import ROOT, canonical, digest
from .rs_period_eval_model import TARGETS, period_value
from .sources import immutable_write
from .tactical_credits import team

ISSUE = ROOT / "reports/ranking-supplement/period-eval-market-w13-issue.json"
ISSUE_SHA = "8616c5e6e725c2bd4ee3d5dec5796ce79b6fdaf3c7cba9934e0a01f8f4c15d29"


def reopen(owner):
    if digest(ISSUE) != ISSUE_SHA:
        raise ValueError("Original market research receipt changed")
    h = json.loads(ISSUE.read_bytes())
    if digest(owner) != h["private_gzip_sha256"]:
        raise ValueError("Wrong restricted market issue")
    with gzip.open(owner) as src:
        raw = src.read()
    if sha256(raw).hexdigest() != h["private_canonical_sha256"]:
        raise ValueError("Forecast or ordered membership changed")
    return json.loads(raw), h


def labels(rows, data, observed):
    people = {}
    for r in data["period_player_games"]:
        k = (r["event"], r["team"], r["gsis_id"])
        if k in people:
            raise ValueError("Duplicated source player")
        people[k] = r
    current = {}
    states = Counter()
    for r in rows:
        m = r["source"]
        key = m["market_id"]
        g = m["game"]
        ev = data["events"].get(g)
        if ev is None:
            states["awaiting qualified final"] += 1
            continue
        if (
            ev["game_id"] != g
            or str(ev["espn"]) != str(m["event"])
            or int(ev["week"]) != 13
            or {m["team"], m["opponent"]}
            != {team(ev["away_team"]), team(ev["home_team"])}
            or instant(m["kickoff"]) >= instant(observed)
        ):
            raise ValueError("Changed final identity or premature final")
        z = people.get((g, m["team"], m["gsis"]))
        if (
            not z
            or z["position"] != m["role"]
            or z["appearance"] != "Positive offensive participation"
        ):
            states["positive offensive appearance or role unresolved"] += 1
            continue
        if z["opponent"] != m["opponent"] or int(z["week"]) != 13:
            raise ValueError("Wrong opposing identity")
        value = period_value(z, m["period"], TARGETS[r["target"]][1])
        if value is None:
            states["unverified official period"] += 1
            continue
        states["known statistical yardage"] += 1
        current[key] = value
    return current, dict(sorted(states.items()))


def report(body, known, states):
    rows = body["rows"]
    evaluated = {}
    panels = defaultdict(lambda: defaultdict(list))
    for r in rows:
        k = r["source"]["market_id"]
        if k not in known or not r["forecasts"] or r["statistical_event_cut"] is None:
            continue
        hit = known[k] >= r["statistical_event_cut"]
        evaluated[k] = hit
        for a, f in r["forecasts"].items():
            cells = panels[r["target"], r["source"]["period"], r["contract"], a]
            p = f["p"]
            cells["binary_brier"].append((p - hit) ** 2)
            cells["natural_log_loss"].append(-log(p if hit else 1 - p))
            cells["mean_positive_probability"].append(p)
            cells["observed_threshold_frequency"].append(int(hit))
    picks = []
    for a, ss in body["statistical_rankings"]["by_arm"].items():
        for s, cs in ss.items():
            for capacity, sel in sorted(cs.items(), key=lambda kv: int(kv[0])):
                order = sel["order"]
                results = [
                    (evaluated[k] if s == "over" else not evaluated[k])
                    if k in evaluated
                    else None
                    for k in order
                ]
                wins, losses, unknown = (
                    results.count(True),
                    results.count(False),
                    results.count(None),
                )
                if sel["unfilled"]:
                    ticket = "unfilled capacity"
                elif losses:
                    ticket = "at least one statistical loss"
                elif unknown:
                    ticket = "awaiting qualified outcomes"
                else:
                    ticket = "all statistical legs hit"
                picks.append(
                    dict(
                        arm=a,
                        side=s,
                        capacity=int(capacity),
                        selected=len(order),
                        unfilled=sel["unfilled"],
                        wins=wins,
                        losses=losses,
                        unknown=unknown,
                        ticket=ticket,
                    )
                )
    return dict(
        eligible_source_thresholds=len(rows),
        issued_nonconstant=sum(bool(r["forecasts"]) for r in rows),
        known_statistical_outcomes=len(known),
        matched_scoring=len(evaluated),
        unavailable_statistical_outcomes=len(rows) - len(known),
        source_states=states,
        priced_opportunities=0,
        venue_settlements=0,
        qualified_whole_ticket_probabilities=0,
        score_panels=[
            dict(
                target=t,
                period=p,
                contract=k,
                arm=a,
                n=len(c["binary_brier"]),
                **{n: round(fsum(v) / len(v), 9) for n, v in c.items()},
            )
            for (t, p, k, a), c in sorted(panels.items())
        ],
        statistical_ordered_capacities=picks,
    )


def persist(owner, folder, data, source_revision, observed):
    import os
    import fcntl

    if folder.resolve().is_relative_to(ROOT):
        raise ValueError("Use owner-only restricted grading folder")
    body, origin = reopen(owner)
    known, states = labels(body["rows"], data, observed)
    if instant(observed) < instant(origin["first_independent_local_persistence_utc"]):
        raise ValueError("Grade precedes issue")
    original_ids = {r["source"]["market_id"] for r in body["rows"]}
    candidate_sha = sha256(canonical([known, states])).hexdigest()
    folder.mkdir(parents=True, exist_ok=True)
    fd = os.open(folder, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        history = {}
        for p in folder.glob("*.json"):
            if digest(p) != p.stem:
                raise ValueError("Changed restricted grade revision")
            h = json.loads(p.read_bytes())
            if h["origin_sha256"] != ISSUE_SHA:
                raise ValueError("Wrong restricted origin")
            history[p.stem] = h
        head = None
        retained = {}
        seen = {}
        t0 = None
        for _ in history:
            nxt = [(x, h) for x, h in history.items() if h["previous"] == head]
            if len(nxt) != 1:
                raise ValueError("Forked or incomplete restricted grade history")
            head, cur = nxt[0]
            if cur["source_revision"] in seen or (
                t0 and instant(cur["observed_at"]) < instant(t0)
            ):
                raise ValueError("Regressing restricted ledger")
            seen[cur["source_revision"]] = cur["candidate_sha256"]
            t0 = cur["observed_at"]
            if set(cur["changed"]) - original_ids:
                raise ValueError("Unknown settled statistical identity")
            retained.update(cur["changed"])
        if source_revision in seen:
            if seen[source_revision] != candidate_sha:
                raise ValueError("Conflicting same-source market grade")
            return history[head]["public_aggregate"]
        if t0 and instant(observed) < instant(t0):
            raise ValueError("Regressing restricted observation")
        changed = {
            k: v for k, v in known.items() if k not in retained or retained[k] != v
        }
        corrected = sum(k in retained for k in changed)
        held = len(set(retained) - set(known))
        retained.update(changed)
        summary = dict(
            report(body, retained, states),
            origin_sha256=ISSUE_SHA,
            source_revision=source_revision,
            observed_at=observed,
            corrected_known=corrected,
            prior_known_retained_after_gap=held,
        )
        record = dict(
            origin_sha256=ISSUE_SHA,
            source_revision=source_revision,
            observed_at=observed,
            previous=head,
            candidate_sha256=candidate_sha,
            changed=changed,
            public_aggregate=summary,
        )
        blob = canonical(record)
        immutable_write(folder / (sha256(blob).hexdigest() + ".json"), blob)
        return summary
    finally:
        os.close(fd)


def main():
    a = argparse.ArgumentParser()
    for flag in ("owner", "state", "final-inputs", "edition", "summary"):
        a.add_argument("--" + flag, type=Path, required=True)
    a.add_argument("--observed-utc", required=True)
    p = a.parse_args()
    ed = json.loads(p.edition.read_bytes())
    with gzip.open(p.final_inputs) as f:
        data = json.load(f)
    if data["events"] != ed["events"]:
        raise ValueError("Edition differs from independently captured finals")
    out = persist(p.owner, p.state, data, ed["revision"], p.observed_utc)
    p.summary.write_bytes(canonical(out))
    print(out["issued_nonconstant"], out["matched_scoring"], out["venue_settlements"])


if __name__ == "__main__":
    main()
