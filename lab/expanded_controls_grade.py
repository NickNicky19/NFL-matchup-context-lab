"""Grade the exact private Week 13 expanded issue with official final-game checks and immutable revisions."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import fcntl
from hashlib import sha256
import json
from pathlib import Path

from . import expanded_controls as model, expanded_controls_issue as issue
from . import outcome_feed, play_grade, play_grade_extended, play_grade_integrity, sources
from .evaluate import instant
from .period_stats import RATING_EXACT_V2, rating_exact_v2
from .selection_git import verified_history

HOST = "1b8420dd866bfae31c7074750bcac47586604273"
ORIGIN = "90837597545974a8273f07f9f5275122a3df7e9914156ffb0a67785d81fbcdec"
WITNESS = Path("reports/audit4/expanded-w13-github.json")


def validated_issue(root, private_file=None):
    blob = (root / issue.REL).read_bytes()
    if sha256(blob).hexdigest() != ORIGIN:
        raise ValueError("Expanded original differs from first pregame host commitment")
    w = json.loads((root / WITNESS).read_bytes())
    public = json.loads(blob)
    if not (
        w["issue_sha256"] == ORIGIN
        and w["host_commit"] == HOST
        and instant(public["issued_utc"])
        <= instant(w["host_commit_time"])
        <= instant(w["readback_utc"])
        < min(instant(g["kickoff"]) for g in public["games"])
    ):
        raise ValueError("Invalid expanded pregame witness")
    if (root / ".git").exists():
        bound = verified_history(root, issue.REL)
        if not bound or bound["commit"] != HOST or bound["blob"] != w["host_blob"]:
            raise ValueError("Expanded history differs from first pregame host")
    issue.check_protocol()
    if private_file is None:
        from .expanded_controls_hosted import rebuild

        return public, rebuild(root, public)
    return public, issue.validate_file(private_file, public)


def labels(frozen, finals, players, teams):
    """Called only inside the authenticated, reconciled official-finals source reader."""
    pi = model.src.unique_index(players, lambda r: (r["event"], r["team"], r["gsis_id"]))
    ti = model.src.unique_index(teams, lambda r: (r["event"], r["team"]))
    if set(finals) != {r["event"] for r in teams} or len(ti) != 2 * len(finals):
        raise ValueError("Expected two qualified opponent boxes for each final event")
    out = {}
    for r in frozen:
        key = issue.canonical(issue.case_key(r)).decode().rstrip()
        event, t, p, cat, period = (r[k] for k in ("event", "team", "player", "target", "period"))
        if event not in finals:
            continue
        if key in out:
            raise ValueError("Duplicate expanded forecast key")
        official = ti.get((event, t))
        if not official or official["opponent"] != r["opponent"]:
            raise ValueError("Forecast team or opponent differs from reconciled final")
        a = pi.get((event, t, p))
        details = {}
        if p is None:
            if cat != "punts" or period != "GAME":
                raise ValueError("Unknown registered team target")
            y = model.team_punt(official)
            state = "Qualified official team statistic" if y is not None else "Team statistic unqualified"
        elif a is None or a["position"] != r["role"]:
            y, state = None, "Positive offensive appearance/role unresolved"
        elif period != "GAME":
            y = a["periods"].get(period, {}).get(cat)
            state = "Reconciled player-period credit" if y is not None else "Period absent or unqualified"
        elif cat == "passer_rating":
            box = a["periods"]["FULL"]
            components = [box[k] for k in model.RATING_FIELDS]
            y = rating_exact_v2(*components)
            state = "Defined full-game passer rating" if y is not None else "Rate undefined"
            details = dict(
                passing_components=components,
                retained_profile_rating=a["passer_rating"],
                label_rule=RATING_EXACT_V2,
            )
        else:
            y, state = model.player_actual(a, cat)
        out[key] = dict(actual=y, state=state, **details)
    return out


def reopen(folder):
    chain = []
    for path in folder.glob("*.json"):
        body = path.read_bytes()
        digest = sha256(body).hexdigest()
        obj = json.loads(body)
        if (
            path.stem != digest
            or obj["origin"] != ORIGIN
            or obj["revision"] != sha256(issue.canonical(obj["source"])).hexdigest()
            or obj["rating_rule"] != RATING_EXACT_V2
        ):
            raise ValueError("Unexpected expanded grade revision or digest")
        chain.append((digest, obj))
    ordered = []
    pointer = None
    while chain:
        children = [v for v in chain if v[1]["parent"] == pointer]
        if len(children) != 1:
            raise ValueError("Broken expanded grade history")
        item = children[0]
        if ordered and instant(item[1]["observed_at"]) < instant(ordered[-1][1]["observed_at"]):
            raise ValueError("Expanded outcome capture time regressed")
        ordered.append(item)
        chain.remove(item)
        pointer = item[0]
    return ordered


def state_after(prior, added):
    result = dict(prior)
    for k, v in added.items():
        if v["actual"] is not None or k not in result or result[k]["actual"] is None:
            result[k] = v
    return result


def summarize(frozen, observed):
    b = model.Book()
    qualified = Counter()
    for r in frozen:
        key = issue.canonical(issue.case_key(r)).decode().rstrip()
        v = observed.get(key, dict(actual=None, state="Awaiting authenticated qualified final"))
        b.update(dict(r, actual=v["actual"], outcome_state=v["state"]))
        qualified[v["state"]] += 1
    return dict(
        case_records=len(frozen),
        known=sum(v["actual"] is not None for v in observed.values()),
        qualification=dict(sorted(qualified.items())),
        **b.export(),
    )


def official_results(root, cache, frozen):
    """Collect reconciled independent final statistics, with their own source revisions."""
    packet, _ = play_grade.load_packet(root)
    batches = [
        outcome_feed.materialize(v, cache, sources.read_url)
        for v in outcome_feed.history(root / "releases/outcomes/2026/w13")
    ]
    latest = {}

    def accept(qualified, players, teams, refs):
        latest.update(labels(frozen, qualified, players, teams))

    if not any(
        g.get("state") == "post" and g.get("completed") is True for b in batches for g in b.games.values()
    ):
        return {}, None, None
    _, refs = play_grade_extended.collect(root, packet, batches, cache, on_qualified=accept)
    if not latest:
        return {}, None, None
    source = play_grade_integrity.source_bundle(root, batches, refs)
    observed = datetime.now(timezone.utc).isoformat()
    play_grade_integrity.validate_source(source, source["packets"], batches, observed)
    return latest, source, observed


def run(root, private_file, cache, out):
    public, frozen = validated_issue(root, private_file)
    if out.resolve().is_relative_to(root.resolve()):
        raise ValueError("Store private expanded grade revisions outside the public repository")
    out.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    with (out / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        history = reopen(out)
        merged = {}
        for _, entry in history:
            merged = state_after(merged, entry["rows"])
        now = datetime.now(timezone.utc)
        if now < instant(public["first_kickoff"]):
            if history:
                raise ValueError("Final grades predate first kickoff")
            return summarize(frozen, {})
        latest, source, observed = official_results(root, cache, frozen)
        if not latest:
            return summarize(frozen, merged)
        refs = source["assets"]
        if history:
            play_grade_integrity.check_asset_clocks(history[-1][1]["source"]["assets"], refs)
        revision = sha256(issue.canonical(source)).hexdigest()
        old = next((r for _, r in history if r["revision"] == revision), None)
        if old and old["rows"] != latest:
            raise ValueError("Same qualified official edition generated different labels")
        if not old:
            receipt = dict(
                schema="expanded-statistical-labels/1",
                origin=ORIGIN,
                revision=revision,
                source=source,
                parent=history[-1][0] if history else None,
                observed_at=observed,
                rating_rule=RATING_EXACT_V2,
                rows=latest,
            )
            body = issue.canonical(receipt)
            sources.immutable_write(out / (sha256(body).hexdigest() + ".json"), body)
        return summarize(frozen, state_after(merged, latest))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--private-file", type=Path, required=True)
    ap.add_argument("--cache", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--summary", type=Path)
    args = ap.parse_args()
    result = run(model.ROOT, args.private_file, args.cache, args.out)
    if args.summary:
        model.dump(args.summary, result)
    print(json.dumps({k: result[k] for k in ("case_records", "known", "qualification")}))
