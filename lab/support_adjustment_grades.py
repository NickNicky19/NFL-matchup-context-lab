"""Recover the original public case commitments and grade only qualified later final revisions."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from . import outcome_feed, selection_git, sources, tactical_inputs as src
from .evaluate import instant
from .reproduce_rates import team_code
from .support_adjustment import ARMS, MODEL, ORIGIN, WITNESS, gate, metrics, predictions, side
from .support_adjustment_issue import PARENT, check_registration, encode, group, verify_witness

SEAL_SHA = "d7549a36e0fa533f36c247c9b2747e97971aeb7b70d5332f9e7b8587744996ac"
FIRST = "8ca7917d6c61c3bc417a682538b6d42e8011fb1a"
PROOF_SHA = "cf350c6d241bca4c24b6222daa954d3e33d312ce378a323277a5ed85a03fd9df"
GRADES = Path("releases/support-aware/2026/w13/grades")


def read_blob(cache, spec, fetch):
    candidates = (
        cache / src.BOARD / spec["path"],
        cache / spec["path"],
        cache / "support-inputs" / spec["sha256"],
    )
    existing = next((p for p in candidates if p.is_file()), None)
    data = existing.read_bytes() if existing else fetch(f"{sources.RAW_ROOT}/{src.BOARD}/{spec['path']}")
    src.check(data, spec)
    if existing is None:
        sources.immutable_write(candidates[-1], data)
    if "raw_sha256" in spec:
        data = src.check(gzip.decompress(data), dict(sha256=spec["raw_sha256"], bytes=spec["raw_bytes"]))
    return json.loads(data)


def frozen(root):
    check_registration(root)
    first = selection_git.verified_history(root, ORIGIN)
    origin = (root / ORIGIN).read_bytes()
    proof = (root / WITNESS).read_bytes()
    if (
        not first
        or first["commit"] != FIRST
        or src.digest(origin) != SEAL_SHA
        or src.digest(proof) != PROOF_SHA
    ):
        raise ValueError("Support shadow differs from the independently persisted origin")
    sealed = json.loads(origin)
    w = verify_witness(root, json.loads(proof), sealed, first)
    first_proof = selection_git.verified_history(root, WITNESS)
    if not first_proof:
        raise ValueError("Public first-persistence evidence has not been committed")
    # An observed-main readback also needs a durable record of the observation itself.
    cutoff = max(instant(w["observed"]["available_at"]), instant(first_proof["committed_at"]))
    return sealed, cutoff


def reconstruct(root, cache, sealed, fetch=sources.read_url):
    """Independent of private intermediate histories; every regenerated case must match its digest."""
    board_spec = next(s for s in src.NATIVE["files"] if s["path"] == sources.BOARD_PATH)
    if board_spec["sha256"] != sealed["source_board_sha256"]:
        raise ValueError("Wrong original source board")
    board = read_blob(cache, board_spec, fetch)
    desc = board["history_admission"]["factor_bundle"]
    if desc["sha256"] != sealed["feature_bundle_sha256"]:
        raise ValueError("Wrong original factor graph")
    bundle = read_blob(cache, desc, fetch)
    old_games = {}
    for w in range(1, 13):
        blob = selection_git.git(root, "show", f"{PARENT}:site/data/research/games/2026-w{w:02d}.json")
        for row in json.loads(blob):
            if (
                row["week"] != w
                or row["status"] != "Final"
                or instant(row["kickoff"]) >= instant(sealed["original_cutoff"])
            ):
                raise ValueError("Earlier schedule identity or cutoff mismatch")
            for t, o in ((row["team"], row["opponent"]), (row["opponent"], row["team"])):
                key = w, team_code(t), team_code(o)
                if key in old_games:
                    raise ValueError("Ambiguous prior game identity")
                old_games[key] = str(row["event"])
    status = {}
    for h, trace in zip(bundle["record_sha256"], bundle["records"], strict=True):
        peers = []
        for p in trace["included"]:
            pid, i = p["observation_ref"]
            obs = bundle["observations"][pid][i]
            if obs["week"] != p["week"] or obs["player_id"] != p["player_id"] or p["season"] != 2026:
                raise ValueError("Mismatched original peer reference")
            g = old_games.get((p["week"], team_code(obs["team"]), team_code(obs["opponent"])))
            if p["event_id"] is not None and str(p["event_id"]) != g:
                raise ValueError("Original peer and schedule identity conflict")
            peers.append(
                dict(
                    week=p["week"],
                    player_id=pid,
                    nflverse_game=g,
                    actual=p["actual"],
                    other_average=p["other_average"],
                )
            )
        status[h] = gate(trace["factor"], peers)
    original = json.loads(
        selection_git.git(root, "show", f"{PARENT}:releases/2026/w13/{src.BOARD}/origin.json")
    )
    original_points = {(e, p, c): (y, k) for e, p, c, y, k, _ in original["points"]}
    rows = []
    for player in board["players"]:
        pid, e = str(player["id"]), str(player["game_id"])
        for q in player.get("props", []):
            if q.get("mf") is None:
                continue
            cat = q["key"]
            old, ko = original_points.pop((e, pid, cat))
            binding = q["factor_binding_sha256"]
            trace = bundle["target_bindings"][binding]["factor_trace_sha256"]
            selected = status[trace]
            values = predictions(cat, q["forecast_base"], q["mf"], selected)
            if old != values["full"] or q["adj"] != old or selected["peer_rows"] != q["mf_n"]:
                raise ValueError("Original published point disagrees with gate")
            rows.append(
                dict(
                    season=2026,
                    week=13,
                    event=e,
                    player_id=pid,
                    category=cat,
                    team=player["team"],
                    opponent=player["opp"],
                    position=player["pos"],
                    kickoff=ko,
                    base_source=q["forecast_base_source"],
                    factor=q["mf"],
                    direction=side(q["mf"]),
                    source_binding=binding,
                    source_trace=trace,
                    **selected,
                    **values,
                )
            )
    rows.sort(key=lambda r: (r["event"], r["player_id"], r["category"]))
    commitments = [
        [r["event"], r["player_id"], r["category"], r["candidate_alpha"], r["reason"], src.digest(encode(r))]
        for r in rows
    ]
    if (
        original_points
        or commitments != sealed["case_commitments"]
        or src.digest(encode(rows)) != sealed["candidate_case_sha256"]
    ):
        raise ValueError("Reconstructed points or support differ from authenticated commitments")
    return rows


def grade(cases, seal, persisted_at, batches):
    book = outcome_feed.OutcomeBook({(2026, 13): batches})
    eligible = []
    all_rows = []
    for r in cases:
        final = book.lookup(2026, 13, r["event"], r["player_id"], r["category"], r["kickoff"])
        scope = (
            "prospective" if max(instant(seal["issued_at"]), persisted_at) < instant(r["kickoff"]) else "late"
        )
        is_final = final["final"] and instant(final["kickoff"]) == instant(r["kickoff"])
        state = final["state"]
        actual = (
            final["actual"] if is_final and state == "KNOWN" and final["appearance"] == "PLAYED" else None
        )
        if actual is not None or state == "DNP":
            if (
                not is_final
                or not final["source_revision"]
                or not final["source_sha256"]
                or (state == "DNP" and final["appearance"] != "DNP")
            ):
                raise ValueError("Outcome lacks a final, immutable statistical participation binding")
        g = dict(
            r,
            scope=scope,
            actual=actual,
            grade="known" if actual is not None else "dnp" if is_final and state == "DNP" else "unknown",
            outcome_state=state,
            final=is_final,
            appearance=final["appearance"],
            value_source_revision=final["source_revision"],
            value_source_sha256=final["source_sha256"],
            retained=final["retained"],
        )
        all_rows.append(g)
        if scope == "prospective":
            eligible.append(g)
    summary = [
        dict(category=cat, base_source=base, **metrics(values, ARMS))
        for (cat, base), values in sorted(
            group(eligible, lambda r: (r["category"], r["base_source"])).items()
        )
    ]
    outcome_chain = [
        dict(
            receipt_sha256=outcome_feed.digest(outcome_feed.encode(b.receipt)),
            state=b.receipt["state"],
            file_revision=b.receipt["file_revision"],
            file_sha256=b.receipt["sha256"],
        )
        for b in batches
    ]
    return dict(
        schema="support-aware-statistical-grade-v1",
        model=MODEL,
        original_sha256=SEAL_SHA,
        first_public_evidence_sha256=PROOF_SHA,
        case_sha256=seal["candidate_case_sha256"],
        issued_at=seal["issued_at"],
        effective_first_persistence=persisted_at.isoformat(),
        outcome_chain=outcome_chain,
        frozen_cases=len(cases),
        prospective=len(eligible),
        late=len(cases) - len(eligible),
        unique_prospective_games=len({r["event"] for r in eligible}),
        observed_finals=len({r["event"] for r in eligible if r["final"]}),
        known=sum(r["actual"] is not None for r in eligible),
        known_fallback=sum(
            r["actual"] is not None and r["base_source"] != "provider_projection" for r in eligible
        ),
        outcome_states=dict(Counter(r["outcome_state"] for r in eligible)),
        by_category_and_base=summary,
        private_grade_case_sha256=src.digest(encode(all_rows)),
    ), all_rows


def run(root, cache, *, private_out=None, report=None, persist=False, fetch=sources.read_url):
    src.private(cache)
    sealed, persisted_at = frozen(root)
    cases = reconstruct(root, cache, sealed, fetch)
    chain = outcome_feed.history(root / "releases/outcomes/2026/w13")
    batches = [outcome_feed.materialize(d, cache, fetch) for d in chain]
    result, rows = grade(cases, sealed, persisted_at, batches)
    directory = root / GRADES
    committed = set(
        selection_git.git(root, "ls-tree", "-r", "--name-only", "HEAD", "--", str(GRADES))
        .decode()
        .splitlines()
    )
    mentioned = set(
        selection_git.git(root, "log", "--format=", "--name-only", "--", str(GRADES)).decode().splitlines()
    ) - {""}
    if mentioned - committed:
        raise ValueError("A previously committed support grade disappeared")
    for path in sorted(directory.glob("*.json")):
        raw = path.read_bytes()
        stored = json.loads(raw)
        n = len(stored["outcome_chain"])
        if not n or n > len(batches) or src.digest(raw) != path.stem:
            raise ValueError("Invalid archived support grade seal")
        if path.relative_to(root).as_posix() in committed:
            selection_git.verified_history(root, path.relative_to(root))
        previous, _ = grade(cases, sealed, persisted_at, batches[:n])
        if raw != encode(previous):
            raise ValueError("Previous support grade differs from the original source revision")
    for filename in committed:
        if not (root / filename).is_file():
            raise ValueError("Missing previously committed support grade")
    if private_out is not None:
        dest = src.private(private_out)
        sources.immutable_write(dest / "grades" / (src.digest(encode(result)) + ".json"), encode(rows))
    if report is not None:
        src.put(report, result)
    if persist and result["observed_finals"] > 0:
        raw = encode(result)
        sources.immutable_write(directory / (src.digest(raw) + ".json"), raw)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=src.ROOT)
    p.add_argument("--cache", required=True, type=Path)
    p.add_argument("--private-out", type=Path)
    p.add_argument("--report", type=Path)
    p.add_argument("--persist", action="store_true")
    p.add_argument("--offline", action="store_true")
    a = p.parse_args()

    def unavailable(url):
        raise FileNotFoundError("Offline support grading input is missing: " + url)

    r = run(
        a.root,
        a.cache,
        private_out=a.private_out,
        report=a.report,
        persist=a.persist,
        fetch=unavailable if a.offline else sources.read_url,
    )
    print(
        {
            k: r[k]
            for k in (
                "frozen_cases",
                "prospective",
                "late",
                "observed_finals",
                "known",
                "private_grade_case_sha256",
            )
        }
    )
