"""Freeze and reopen the support-aware Week 13 shadow at its own genuine issue time."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path

from . import factor_support, selection_git, sources, tactical_inputs as src
from .evaluate import instant
from .support_adjustment import MODEL, ORIGIN, REG, REG_SHA, WITNESS, gate, predictions, side

REG_COMMIT = "b1373d42a825bf26a9ca481caced4f8585501fac"
PARENT = "820ea95885c53cb35ffe8e3cce0bc2a408a37976"
PARENT_REPORT = "7b780a8697d31f9c37e86af9730f03934d5112e9beda2153b521fdf6cf026259"


def encode(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def checked_json(path, digest):
    return json.loads(factor_support.locked(path, digest))


def source(root, website, classic, previous):
    old = checked_json(root / "reports/audit3/factor-support.json", PARENT_REPORT)
    target_rows = checked_json(previous / "target-cases.json", old["receipt"]["target-cases.json"])
    peer_rows = checked_json(
        previous / "original-peer-identities.json", old["receipt"]["original-peer-identities.json"]
    )
    paired = checked_json(classic / "current_target_factor_audit.json", old["independent_target_replay"])
    board = checked_json(website / src.sources.BOARD_PATH, old["board"])
    origin = json.loads((root / "releases/2026/w13" / src.BOARD / "origin.json").read_bytes())
    if (
        origin["revision"] != src.BOARD
        or origin["issued_at"] != board["generated_at"]
        or origin["model"] != old["current_model"]
    ):
        raise ValueError("Historical origin disagrees with source")
    schedule = {str(g["id"]): g["kickoff"] for g in board["games"]}
    if len(schedule) != len(board["games"]):
        raise ValueError("Duplicate Week 13 event")
    bindings = {r["factor_binding_sha256"]: r for r in target_rows}
    targets = {(e, p, c): (f, k) for e, p, c, f, k, _ in origin["points"]}
    if len(targets) != len(origin["points"]) or len(bindings) != len(target_rows):
        raise ValueError("Duplicate original prediction")
    cases = []
    for r in paired:
        reference = bindings.pop(r["factor_binding_sha256"])
        cat, pid = r["category"], r["player_id"]
        trace = r["factor_trace_sha256"]
        key = reference["event"], pid, cat
        if (
            reference["player_id"] != pid
            or reference["category"] != cat
            or reference["factor_trace_sha256"] != trace
        ):
            raise ValueError("Mismatched target and original trace")
        f = r["factor"]
        evidence = gate(f, peer_rows[trace])
        if (
            evidence["peer_rows"] != r["peer_player_games"]
            or evidence["games"] != reference["reconciled_event_ids"]
        ):
            raise ValueError("Independently bound peer observations or games differ")
        if evidence["state"] in ("stable_signed_evidence", "sign_not_stable_after_one_game") and (
            evidence["loo_min"] != reference["omit_one_game_min"]
            or evidence["loo_max"] != reference["omit_one_game_max"]
        ):
            raise ValueError("Leave-one-game arithmetic differs from the frozen support audit")
        scores = predictions(cat, r["base"], f, evidence)
        old_point, kickoff = targets.pop(key)
        if (
            scores["full"] != old_point
            or r["forecast"] != old_point
            or instant(kickoff) != instant(schedule[key[0]])
        ):
            raise ValueError("Source point or kickoff has changed")
        cases.append(
            dict(
                season=2026,
                week=13,
                event=key[0],
                player_id=pid,
                category=cat,
                team=r["team"],
                opponent=r["opponent"],
                position=r["position"],
                kickoff=kickoff,
                base_source=r["forecast_base_source"],
                factor=f,
                direction=side(f),
                source_binding=r["factor_binding_sha256"],
                source_trace=trace,
                **evidence,
                **scores,
            )
        )
    if targets or bindings or len(cases) != len(origin["points"]):
        raise ValueError("Incomplete original prediction frame")
    return sorted(cases, key=lambda r: (r["event"], r["player_id"], r["category"])), old, origin


def check_registration(root):
    history = selection_git.verified_history(root, REG)
    if not history or history["commit"] != REG_COMMIT or src.digest((root / REG).read_bytes()) != REG_SHA:
        raise ValueError("Unverified prospective registration")
    return history


def summarize(cases):
    out = []
    for (cat, base), rows in sorted(group(cases, lambda r: (r["category"], r["base_source"])).items()):
        out.append(
            dict(
                category=cat,
                base_source=base,
                eligible=len(rows),
                candidate_available=sum(r["candidate"] is not None for r in rows),
                adjusted_half=sum(r["candidate_alpha"] == 0.5 for r in rows),
                points_changed=sum(r["candidate"] is not None and r["candidate"] != r["none"] for r in rows),
                players=len({r["player_id"] for r in rows}),
                games=len({r["event"] for r in rows}),
                support_states=dict(Counter(r["state"] for r in rows)),
                decisions=dict(Counter(r["reason"] for r in rows)),
            )
        )
    return out


def group(rows, key):
    groups = defaultdict(list)
    for r in rows:
        groups[key(r)].append(r)
    return groups


def document(cases, old, origin, record, registration_observation, now):
    if instant(now) <= instant(registration_observation["available_at"]) or instant(now) <= instant(
        record["committed_at"]
    ):
        raise ValueError("Issue must follow actual registration persistence")
    if instant(now) <= instant(origin["issued_at"]):
        raise ValueError("Shadow cannot predate the source issue")
    date_fields = dict(original_cutoff=old["cutoff"], original_issuance=origin["issued_at"], issued_at=now)
    events = {}
    for e, sub in sorted(group(cases, lambda r: r["event"]).items()):
        stamps = {r["kickoff"] for r in sub}
        if len(stamps) != 1:
            raise ValueError("Event has multiple kickoff identities")
        kick = stamps.pop()
        events[e] = dict(
            kickoff=kick,
            eligible=len(sub),
            case_sha256=src.digest(encode(sub)),
            observed_before_kickoff=instant(now) < instant(kick),
        )
    columns = ["event", "player_id", "category", "candidate_alpha", "reason", "case_sha256"]
    public_rows = [
        [r["event"], r["player_id"], r["category"], r["candidate_alpha"], r["reason"], src.digest(encode(r))]
        for r in cases
    ]
    return dict(
        schema="support-aware-original-shadow-v1",
        model=MODEL,
        season=2026,
        week=13,
        **date_fields,
        source_board_revision=src.BOARD,
        source_board_sha256=old["board"],
        source_model=origin["model"],
        feature_bundle_sha256=old["bundle"],
        support_audit_sha256=PARENT_REPORT,
        registration_commit=REG_COMMIT,
        registration_sha256=REG_SHA,
        registration_observed=registration_observation,
        grade_scope="Prospective eligibility requires independent first Git persistence before each original kickoff.",
        scoring="Statistical numerical target. Prices, action and venue settlement are outside this product.",
        candidate_case_sha256=src.digest(encode(cases)),
        columns=columns,
        case_commitments=public_rows,
        by_event=events,
        by_category_and_base=summarize(cases),
        eligible=len(cases),
    )


def run(root, website, classic, previous, private_out, *, create=False, replay=None):
    dest = src.private(private_out)
    if create == (replay is not None):
        raise ValueError("Select either actual creation or a read-only replay")
    reg = check_registration(root)
    cases, old, origin = source(root, website, classic, previous)
    if create:
        if (
            (dest / "issue.json").exists()
            or (root / ORIGIN).exists()
            or selection_git.verified_history(root, ORIGIN)
        ):
            raise ValueError("A case commitment already exists")
        fetched = datetime.now(timezone.utc).isoformat()
        observed = selection_git.observe_remote(root, REG_COMMIT, fetched)
        if not observed:
            raise ValueError("No independent GitHub registration observation")
        now = datetime.now(timezone.utc).isoformat()
        source_seal = None
    else:
        source_seal = Path(replay).read_bytes()
        saved = json.loads(source_seal)
        observed, now = saved["registration_observed"], saved["issued_at"]
        if (root / ORIGIN).exists() and source_seal != (root / ORIGIN).read_bytes():
            raise ValueError("Replay differs from the original public commitment")
    original = document(cases, old, origin, reg, observed, now)
    data = encode(original)
    if source_seal is not None and data != source_seal:
        raise ValueError("Replayed forecast differs from the first issue")
    sources.immutable_write(dest / "cases.json", encode(cases))
    sources.immutable_write(dest / "issue.json", data)
    return original


def obtain_witness(root, now=None):
    file = root / ORIGIN
    first = selection_git.verified_history(root, ORIGIN)
    if not first:
        raise ValueError("First Git persistence of issue is unavailable")
    raw = file.read_bytes()
    seal = json.loads(raw)
    if (root / WITNESS).exists():
        return verify_witness(root, json.loads((root / WITNESS).read_bytes()), seal, first)
    obs = selection_git.observe_remote(root, first["commit"], now or datetime.now(timezone.utc).isoformat())
    if not obs:
        raise ValueError("No independently observable GitHub persistence")
    witness = dict(
        schema="support-aware-github-first-persistence-v1",
        **first,
        issue_sha256=src.digest(raw),
        case_sha256=seal["candidate_case_sha256"],
        observed=obs,
    )
    return verify_witness(root, witness, seal, first)


def verify_witness(root, witness, seal, first):
    if (
        not first
        or witness["commit"] != first["commit"]
        or witness["blob"] != first["blob"]
        or witness["committed_at"] != first["committed_at"]
        or witness["issue_sha256"] != src.digest(encode(seal))
        or witness["case_sha256"] != seal["candidate_case_sha256"]
    ):
        raise ValueError("First Git persistence is not bound to this exact issue")
    obs = witness["observed"]
    if obs["kind"] == "First Lab readback of commit reachable from GitHub main":
        if obs["evidence_url"] != f"https://github.com/{selection_git.REPO}/commit/{first['commit']}" or (
            selection_git.git(root, "merge-base", first["commit"], obs["observed_main"]).decode().strip()
            != first["commit"]
        ):
            raise ValueError("Invalid GitHub main observation")
    elif obs["kind"] == "GitHub push event observed on main":
        if (
            obs["evidence_url"]
            != f"https://github.com/{selection_git.REPO}/actions/runs/{int(obs['run_id'])}"
        ):
            raise ValueError("Invalid GitHub run observation")
    else:
        raise ValueError("Unsupported first Git verification source")
    if not instant(seal["issued_at"]) <= instant(first["committed_at"]) <= instant(obs["available_at"]):
        raise ValueError("First persisted chronology disagrees with issue")
    return witness


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=src.ROOT)
    cli.add_argument("--private-out", type=Path, required=True)
    for item in ("website", "classic", "previous", "replay"):
        cli.add_argument("--" + item, type=Path)
    cli.add_argument("--create", action="store_true")
    cli.add_argument("--witness", action="store_true")
    a = cli.parse_args()
    if a.witness:
        receipt = obtain_witness(a.root)
        sources.immutable_write(src.private(a.private_out) / "witness.json", encode(receipt))
        print(receipt["commit"], receipt["observed"]["available_at"])
    else:
        s = run(a.root, a.website, a.classic, a.previous, a.private_out, create=a.create, replay=a.replay)
        print(s["eligible"], s["candidate_case_sha256"], s["issued_at"])
