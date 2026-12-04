"""Reopen statistical forecasts and grade only independently qualified later final credits."""

from collections import Counter, defaultdict
from hashlib import sha256
import argparse
import gzip
import json
import math
from pathlib import Path
from .evaluate import instant
from .tactical_credits import team
from .rs_period_eval_inputs import ROOT, canonical, digest, first_five, write_gzip
from .rs_period_eval import grade_row
from .rs_period_eval_issue import key

PREVIOUS = ROOT / "reports/ranking-supplement/period-eval-w13-issue.json"
PREVIOUS_SHA = "6ef26a1b8748a183bf5cf932958b868f1f57d1370da881904957a591cb65be0b"
FROZEN = ROOT / "reports/ranking-supplement/period-eval-w13-public.ndjson.gz"


def projection(row):
    out = {
        f: row[f]
        for f in (
            "season",
            "week",
            "event",
            "team",
            "opponent",
            "player",
            "role",
            "target",
            "period",
            "threshold",
            "latest_allowed_week",
        )
    }
    out["forecasts"] = {
        k: {x: v[x] for x in ("point", "p")} for k, v in row["forecasts"].items()
    }
    return out


def publish(owner, output=FROZEN):
    if digest(PREVIOUS) != PREVIOUS_SHA:
        raise ValueError("Changed original public receipt")
    r = json.loads(PREVIOUS.read_bytes())
    if digest(owner) != r["owner_gzip_sha256"]:
        raise ValueError("Wrong original private forecasts")
    with gzip.open(owner, "rb") as stream:
        raw = stream.read()
    if sha256(raw).hexdigest() != r["canonical_rows_sha256"]:
        raise ValueError("Wrong original forecast bodies")
    rows = [projection(json.loads(line)) for line in raw.splitlines()]
    if (
        sha256(b"".join(canonical(key(z)) for z in rows)).hexdigest()
        != r["case_id_sha256"]
    ):
        raise ValueError("Changed membership in reduced research publication")
    write_gzip(output, rows)
    return digest(output)


def read_frozen(path=FROZEN):
    if digest(PREVIOUS) != PREVIOUS_SHA or digest(path) != PUBLIC_SHA:
        raise ValueError("Unbound frozen period predictions")
    source = json.loads(PREVIOUS.read_bytes())
    with gzip.open(path, "rt") as stream:
        rows = [json.loads(v) for v in stream]
    identities = [key(v) for v in rows]
    if (
        len(identities) != source["targets"]
        or len(set(identities)) != len(identities)
        or sha256(b"".join(canonical(k) for k in identities)).hexdigest()
        != source["case_id_sha256"]
    ):
        raise ValueError("Wrong original statistical period subjects")
    return rows, source


def grade(data, *, source_revision, observed_at, frozen_path=FROZEN):
    """Public statistical grade with no new predictions. Caller qualifies finals and preserves revisions."""
    if not source_revision:
        raise ValueError("Missing independent outcome revision")
    rows, source = read_frozen(frozen_path)
    games = {r["event"]: r for r in source["games"]}
    completed = {e for e in data["events"] if e in games}
    for e in completed:
        event = data["events"][e]
        if (
            event["game_id"] != e
            or str(event["espn"]) != str(games[e]["espn"])
            or int(event["week"]) != 13
            or sorted([team(event["home_team"]), team(event["away_team"])])
            != games[e]["teams"]
        ):
            raise ValueError("Changed original event, participant or period identity")
        if instant(games[e]["kickoff"]) >= instant(observed_at):
            raise ValueError("Future or premature claimed final")
    people = {}
    for r in data["period_player_games"]:
        if r["event"] not in completed:
            continue
        k = r["event"], r["team"], r["gsis_id"]
        if k in people:
            raise ValueError("Duplicate final player")
        people[k] = r
    teams = {}
    for r in data["period_team_games"]:
        if r["event"] not in completed:
            continue
        k = r["event"], r["team"]
        if k in teams:
            raise ValueError("Duplicate final team")
        if sorted((r["team"], r["opponent"])) != games[r["event"]]["teams"]:
            raise ValueError("Mismatched final side")
        teams[k] = dict(r, season=2026)
    if any(
        {t for ev, t in teams if ev == e} != set(games[e]["teams"]) for e in completed
    ):
        raise ValueError("Missing one side of a completed final")
    sequences = first_five(
        list(teams.values()),
        [r for r in data["period_credit_plays"] if r[0] in completed],
    )
    graded = []
    stats = defaultdict(lambda: defaultdict(list))
    for f in rows:
        if f["event"] in completed:
            y, state = grade_row(f, people, teams, sequences)
        else:
            y, state = None, "awaiting qualified final"
        if y is not None:
            b = int(y >= f["threshold"])
            for a, v in f["forecasts"].items():
                p = v["p"]
                point = v["point"]
                stats[f["target"], f["period"], a]["brier"].append((p - b) ** 2)
                stats[f["target"], f["period"], a]["log_loss"].append(
                    -math.log(p if b else 1 - p)
                )
                if point is not None:
                    stats[f["target"], f["period"], a]["absolute_error"].append(
                        abs(y - point)
                    )
        graded.append(
            dict(
                identity=key(f),
                actual=y,
                outcome_state=state,
                statistical_threshold_hit=None if y is None else y >= f["threshold"],
            )
        )
    return dict(
        model="period-opportunity-defense-prospective-w13-v1",
        origin_sha256=PREVIOUS_SHA,
        public_forecast_gzip_sha256=PUBLIC_SHA,
        source_revision=source_revision,
        observed_at=observed_at,
        known=sum(r["actual"] is not None for r in graded),
        total=len(graded),
        qualified_final_games=sorted(completed),
        outcome_states=dict(
            sorted(Counter(r["outcome_state"] for r in graded).items())
        ),
        statistical_grades=graded,
        venue_state="No venue settlement on these statistical research targets",
        score_panels=[
            dict(
                target=t,
                period=p,
                arm=a,
                n=len(v["brier"]),
                **{k: round(math.fsum(x) / len(x), 9) for k, x in v.items()},
            )
            for (t, p, a), v in sorted(stats.items())
        ],
    )


PUBLIC_SHA = "ecf614f2a0a3a4523a85c818fede5426cd956768441f9646dbf023c26a4f158a"

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("owner", type=Path)
    parser.add_argument("--out", type=Path, default=FROZEN)
    args = parser.parse_args()
    print(publish(args.owner, args.out))


def ledger_summary(frozen, known):
    metrics = defaultdict(lambda: defaultdict(list))
    for idx, y in sorted(known.items()):
        r = frozen[idx]
        b = int(y >= r["threshold"])
        for arm, v in r["forecasts"].items():
            cell = metrics[r["target"], r["period"], arm]
            prob = v["p"]
            pt = v["point"]
            cell["brier"].append((prob - b) ** 2)
            cell["natural_log_loss"].append(-math.log(prob if b else 1 - prob))
            if pt is not None:
                e = pt - y
                cell["mae"].append(abs(e))
                cell["mse"].append(e * e)
                cell["signed_bias"].append(e)
    panels = []
    for (t, p, a), cells in sorted(metrics.items()):
        avg = {k: round(math.fsum(v) / len(v), 9) for k, v in cells.items()}
        if "mse" in avg:
            avg["rmse"] = round(math.sqrt(avg.pop("mse")), 9)
        panels.append(dict(target=t, period=p, arm=a, n=len(cells["brier"]), **avg))
    return dict(
        eligible=len(frozen),
        known=len(known),
        unknown=len(frozen) - len(known),
        zero_outcomes=sum(y == 0 for y in known.values()),
        distinct_graded_games=len({frozen[i]["event"] for i in known}),
        venue_graded=0,
        score_panels=panels,
    )


def _history(folder, n):
    records = {}
    for path in folder.glob("*.json"):
        if path.name == "current.json":
            continue
        if digest(path) != path.stem:
            raise ValueError("Changed immutable period-grade receipt")
        r = json.loads(path.read_bytes())
        if (
            r["origin_sha256"] != PREVIOUS_SHA
            or r["frozen_public_sha256"] != PUBLIC_SHA
        ):
            raise ValueError("Foreign prediction origin")
        records[path.stem] = r
    head = None
    values = {}
    sources = {}
    clock = None
    for _ in range(len(records)):
        nxt = [(h, r) for h, r in records.items() if r["previous"] == head]
        if len(nxt) != 1:
            raise ValueError("Forked or incomplete period-grade ledger")
        head, r = nxt[0]
        if r["source_revision"] in sources or (
            clock and instant(r["observed_at"]) < instant(clock)
        ):
            raise ValueError("Nonmonotone or repeated period-grading edition")
        clock = r["observed_at"]
        sources[r["source_revision"]] = r["candidate_sha256"]
        seen = set()
        for i, value in r["changed_statistical_grades"]:
            if (
                i in seen
                or not 0 <= i < n
                or not isinstance(value, (float, int))
                or isinstance(value, bool)
                or not math.isfinite(value)
            ):
                raise ValueError("Invalid retained statistical grade")
            seen.add(i)
            values[i] = value
        if len(values) != r["summary"]["known"]:
            raise ValueError("Retained period-grading coverage mismatch")
    return head, records, values, sources, clock


def persist(root, data, *, source_revision, observed_at):
    """Append a source-bound, public statistical-grade revision under the existing canonical writer."""
    import fcntl
    import os
    import tempfile
    from .sources import immutable_write

    frozen, orig = read_frozen()
    candidate = grade(data, source_revision=source_revision, observed_at=observed_at)
    folder = Path(root) / "releases/period-prediction-grades/2026-w13"
    folder.mkdir(parents=True, exist_ok=True)
    fd = os.open(folder, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        head, records, known, seen, clock = _history(folder, len(frozen))
        rows = candidate["statistical_grades"]
        ids = [key(r) for r in frozen]
        if [tuple(r["identity"]) for r in rows] != ids:
            raise ValueError("Source grade changed frozen order")
        candidate_sha = sha256(
            canonical([[r["actual"], r["outcome_state"]] for r in rows])
        ).hexdigest()
        if source_revision in seen:
            if seen[source_revision] != candidate_sha:
                raise ValueError("Different outcomes under one source revision")
            # Reopening an older observed source must not supersede a later correction.
            record = records[head]
        else:
            if clock and instant(observed_at) < instant(clock):
                raise ValueError("Regressing period grade clock")
            changed = []
            held = []
            corrected = 0
            for idx, r in enumerate(rows):
                y = r["actual"]
                if y is None:
                    if idx in known:
                        held.append(idx)
                    continue
                if idx in known and known[idx] == y:
                    continue
                corrected += idx in known
                known[idx] = y
                changed.append([idx, y])
            status = ledger_summary(frozen, known)
            record = dict(
                schema="ordered-statistical-period-outcome-revisions/1",
                origin_sha256=PREVIOUS_SHA,
                frozen_public_sha256=PUBLIC_SHA,
                original_persistence_utc=orig["first_local_persistence_utc"],
                previous=head,
                observed_at=observed_at,
                source_revision=source_revision,
                source_observation_precedes_original_issue=instant(observed_at)
                < instant(orig["first_local_persistence_utc"]),
                clock_contract="observed_at is the supplied qualified final-source observation; the forecast has its own independent original persistence clock",
                candidate_sha256=candidate_sha,
                source_final_games=candidate["qualified_final_games"],
                current_source_states=candidate["outcome_states"],
                changed_statistical_grades=changed,
                corrected_previously_known=corrected,
                previous_known_retained_after_source_gap=held,
                summary=status,
            )
            body = canonical(record)
            head = sha256(body).hexdigest()
            immutable_write(folder / (head + ".json"), body)
        pointer = dict(
            schema="period-grade-pointer/1",
            revision=head,
            source_revision=record["source_revision"],
            observed_at=record["observed_at"],
            original_issue_sha256=PREVIOUS_SHA,
            **record["summary"],
        )
        target = folder / "current.json"
        b = canonical(pointer)
        if not target.exists() or target.read_bytes() != b:
            with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
                tmp.write(b)
                name = tmp.name
            os.replace(name, target)
        return pointer
    finally:
        os.close(fd)
