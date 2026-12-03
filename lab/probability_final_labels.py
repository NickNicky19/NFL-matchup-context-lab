"""Apply one retrospective final-event grade revision to the original H1 case and selector frame."""

import argparse
from collections import Counter
from datetime import datetime
from gzip import decompress
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path

from .law_evidence import Evidence
from .probability_audit import LOCK, unpack
from .probability_audit_selectors import (
    bind_outcomes,
    prepare_cases,
    verify_frozen_lists,
)
from .probability_diagnosis import case_key, gzip_rows, status
from .selection_sensitivity import canonical_hash, make_lookup, offer, target
from .tactical_inputs import private as private_directory, put

ROOT = Path(__file__).resolve().parents[1]
REG = "audit4-grade-sensitivity-v1"
REG_COMMIT = "7924ece6fa5d7e1798c756adfcb8d4136d554241"
REG_HASH = "0c4393db77d33ea8692964c1a4858c00ec2075f41f65a92012bf606928a3bf6d"
HASHES = {
    "diagnosis-cases.json.gz": "0a3b89e6fb18cb082885d7dc56d87688b15c519c28875b2dea6ff24d2f3f2e31",
    "selection-private.json": "c8caca272945147dae25a3d0959128ae3bbd16e11073f3c65e7ece556a416888",
    "owner-grade-crosswalk-v1.json.gz": "57eccbd7a4c8bf1b55e5cc1c9ceb900a537b7ca791300c5bb74e110174d139cd",
    "provider-grades.json": "f4469b18544ff4d3a4e5402d4368a5a5f830012eea7dea5c3e37cf7fc5f3df34",
    "provider-residuals.json": "8edc1ca5e7121489d967ecdc5ce26db004f2e13b7fff7cbc9f19a1f37dea7eda",
    "h1-fallback.json": "38c87f22038a670f1181e03daecc9dc8361268c6eb3eff6774e2b4951a0799af",
    "input-receipts.json": "9abe199c9cb5c8c59907f9f53d0145c3c5459fe0c7439ceebafb2ece9c6b6f0f",
}
ORDERS_SHA = "012fa04081a57ac2e6d631d07b0979f6d3aa3a0da2709db00398d86100572daf"
DECODE = {0: "UNDER", 1: "OVER", "push": "PUSH", "dnp": "DNP", "unknown": "UNKNOWN"}
VERSION = "lab-h1-final-statistical-grade-delta/1"
PRIVATE_NAME = "owner-h1-final-label-delta-v1.json.gz"
GRADE_KEYS = ("week", "event", "player_id", "category")
FRAME_KEYS = ("id", "week", "origin", "g", "p", "k", "pos", "team", "opp", "source")


def read(path, label, digest=None):
    content = path.read_bytes()
    if sha256(content).hexdigest() != (digest or HASHES[label]):
        raise ValueError(f"Unbound source edition {label}")
    return json.loads(decompress(content) if label.endswith(".gz") else content)


def original_frame(probability, diagnostic_cases, selection, prior_crosswalk):
    evidence = Evidence(probability, registry=LOCK)
    saved = unpack(evidence, "pregrade/probabilities.json.gz")
    website = unpack(evidence, "H1_WEBSITE_REFERENCE.json.gz")
    original_orders = unpack(evidence, "pregrade/ordered-lists.json.gz")
    verify_frozen_lists(saved, original_orders, website, prepare_cases(saved, website))
    bind_outcomes(saved, unpack(evidence, "outcomes.json.gz"))
    diagnosis = read(diagnostic_cases, "diagnosis-cases.json.gz")["evaluation"]
    selections = read(selection, "selection-private.json")
    prior = read(prior_crosswalk, "owner-grade-crosswalk-v1.json.gz")
    orders = selections["orders"]
    if len(saved) != 2303 or canonical_hash(orders) != ORDERS_SHA:
        raise ValueError("Unexpected probability frame or order commitment")
    order_map = make_lookup(orders, lambda s: (s["week"], s["method"], s["side"]))
    for s in original_orders:
        if order_map[s["week"], s["method"], s["side"]]["ids"] != s["ids"]:
            raise ValueError("Changed original C or Website selection order")
    for i, (s, d, c, w) in enumerate(
        zip(saved, diagnosis, selections["crosswalk"], prior["rows"], strict=True)
    ):
        if (i, i, i) != (s["id"], c["id"], w["id"]) or any(s[k] != d[k] for k in FRAME_KEYS):
            raise ValueError("Changed ordinal, role, population, event or decision origin")
        if tuple(
            c[k] for k in ("week", "event", "player", "category", "book", "line", "period", "origin")
        ) != case_key(s):
            raise ValueError("Changed original full offer identity")
        if d["offer_sha256"] != canonical_hash(case_key(s)) or w["offer_identity_sha256"] != canonical_hash(
            [s["week"], *offer(s), s["period"]]
        ):
            raise ValueError("Changed offer fingerprint")
        if (s["verdict"], s["actual"], c["reviewed"], c["reviewed_actual"]) != (
            w["original_statistical_verdict"],
            w["original_stat"],
            w["reviewed_statistical_verdict"],
            w["reviewed_stat"],
        ) or (d["original"], d["actual_original"], d["later"], d["actual_later"]) != (
            status(s["verdict"]),
            s["actual"],
            status(c["reviewed"]),
            c["reviewed_actual"],
        ):
            raise ValueError("Earlier immutable H1 grade or status changed")
        if d["eligibility"] != s["selector"]["arms"] or d["website_side"] != s["selector"]["webside"]:
            raise ValueError("Changed eligibility or named statistical side")
        for model, law in s["probs"].items():
            if (law is not None and (len(law) != 3 or law[1] != 0)) or d["laws"][model] != (
                law[2] if law else None
            ):
                raise ValueError("Changed half-point law or class order")
    commits = {
        k: evidence.records[k]
        for k in (
            "pregrade/probabilities.json.gz",
            "pregrade/ordered-lists.json.gz",
            "H1_WEBSITE_REFERENCE.json.gz",
            "outcomes.json.gz",
        )
    }
    return saved, diagnosis, orders, prior["rows"], commits


def proposed(state, value, line):
    if state == "numeric":
        if type(value) not in (int, float) or not isfinite(value) or int(value) != value:
            raise ValueError("Final integer statistic missing or noninteger")
        return (int(value > line) if value != line else "push"), value
    if state not in ("unknown", "dnp") or value is not None:
        raise ValueError("Incompatible statistical state and actual")
    return state, None


def retain(previous, actual, candidate, proposed_value):
    if previous == "unknown":
        return candidate, proposed_value, False
    disagreement = candidate != "unknown" and (previous, actual) != (candidate, proposed_value)
    return previous, actual, disagreement


def support(case, source, final_events, receipts):
    if tuple(source[k] for k in GRADE_KEYS) != target(case):
        raise ValueError("Outcome witness has different player-game/category identity")
    if (source.get("team"), source.get("opponent")) != (case["team"], case["opp"]):
        raise ValueError("Outcome witness belongs to a different team or opponent")
    if source["state"] == "unknown":
        return {}
    event = final_events[case["g"]]
    if (
        event.get("status") != "STATUS_FINAL"
        or event["game"] != source["game"]
        or event["source"] != source["source_final_event"]
        or {case["team"], case["opp"]} != set(event["teams"])
    ):
        raise ValueError("Completed final source does not corroborate the matchup")
    roster_key = f"roster-{case['g']}-{event['teams'][case['team']]}"
    if source.get("source_roster") != roster_key or not source.get("gsis") or not source.get("espn_id"):
        raise ValueError("Missing bound final roster or stable player identifiers")
    if source["state"] == "dnp" and (
        source.get("roster_dnp") is not True
        or source.get("positive_offensive_work")
        or any(
            (source.get(k) or 0) > 0 for k in ("offensive_snaps", "defensive_snaps", "special_teams_snaps")
        )
    ):
        raise ValueError("DNP assertion lacks unopposed positive roster evidence")
    for evidence_key in (roster_key, source["source_final_event"]):
        observed = datetime.fromisoformat(receipts[evidence_key]["observed"])
        kickoff = datetime.fromisoformat(event["kickoff"])
        if observed.tzinfo is None or kickoff.tzinfo is None or observed <= kickoff:
            raise ValueError("Retrospective final evidence has an inconsistent observation clock")
    if source["state"] == "numeric":
        positive = (
            source.get("positive_offensive_work")
            or source.get("roster_starter")
            or (source.get("defensive_snaps") or 0) > 0
            or (source.get("special_teams_snaps") or 0) > 0
            or (
                source.get("previous_native_positive")
                and source.get("roster_valid")
                and source.get("roster_dnp") is False
            )
        )
        if not positive:
            raise ValueError("Numeric outcome requires affirmative statistical participation")
        expected_fields = ["rush_yd", "rec_yd"] if case["k"] == "rush_rec_yd" else [case["k"]]
        if [credit["field"] for credit in source.get("credit_witness", [])] != expected_fields:
            raise ValueError("Official credit fields differ from the original category")
        if source.get("roster_dnp") or not source.get("credit_witness"):
            raise ValueError("Numeric assertion lacks a complete final credit census")
        if any(
            w["team_credit"] != w["team_weekly"] or w["anonymous_credit_present"]
            for w in source["credit_witness"]
        ):
            raise ValueError("Open or incomplete team-to-individual credit census")
        if sum(w["individual_credit"] for w in source["credit_witness"]) != source["actual"]:
            raise ValueError("Published statistical value differs from final individual credits")
    return {
        label: {
            "sha256": receipts[k]["sha256"],
            "observed_utc": receipts[k]["observed"],
            "source_updated_utc": receipts[k]["updated_at"],
        }
        for label, k in (
            ("final_roster", source["source_roster"]),
            ("final_event", source["source_final_event"]),
        )
    }


def revise(saved, cases, prior, provider, witnesses, final_events, receipts):
    corrected, changes, conflicts = [], [], []
    for s, d, w in zip(saved, cases, prior, strict=True):
        key = target(s)
        src = witnesses.get(key)
        grade = provider.get(key)
        if grade is not None:
            if s["source"] != "literal_saved_provider_projection" or (s["book"], s["line"], s["period"]) != (
                grade["book"],
                grade["line"],
                "player_game",
            ):
                raise ValueError("Different offer, source or full-game contract")
            if tuple(s["points"][k] for k in ("0", "0.5", "1")) != tuple(
                grade[k] for k in ("none", "half", "full")
            ):
                raise ValueError("Provider forecast or issue changed")
            new_state, value = grade["after"], grade["new_actual"]
        else:
            if s["source"] == "literal_saved_provider_projection" or not src:
                raise ValueError("H1 case lacks its appropriate literal or fallback outcome search")
            new_state, value = src["state"], src["actual"]
        if src is not None and (new_state, value) != (src["state"], src["actual"]):
            raise ValueError("Final-statistic and qualification witness disagree")
        if not src and d["later"] == "unknown":
            raise ValueError("Missing source witness for earlier unresolved case")
        evidence = support(s, src, final_events, receipts) if src else {}
        candidate, val = proposed(new_state, value, s["line"])
        final, final_value, conflict = retain(d["later"], d["actual_later"], candidate, val)
        if conflict:
            conflicts.append(
                {"id": s["id"], "earlier": d["actual_later"], "candidate": val, "proposed_state": new_state}
            )
        if (final, final_value) != (d["later"], d["actual_later"]):
            changes.append(
                dict(
                    id=s["id"],
                    offer_identity_sha256=w["offer_identity_sha256"],
                    previous_statistical_verdict=DECODE[d["later"]],
                    previous_statistic=d["actual_later"],
                    final_statistical_verdict=DECODE[final],
                    final_statistic=final_value,
                    source_class=s["source"],
                    participation_evidence=src["reason"],
                    nonoffensive_only=src["reason"] == "Positive nonoffensive-only snaps",
                    final_offensive_participation=src.get("positive_offensive_work"),
                    statistical_dnp=final == "dnp",
                    evidence_row_sha256=canonical_hash(src),
                    final_source_observations=evidence,
                )
            )
        corrected.append(
            dict(
                d,
                final=final,
                actual_final=final_value,
                final_evidence=src["reason"] if src else "Previously known",
            )
        )
    return corrected, changes, conflicts


def collect(probability, diagnostic_cases, selection, prior_crosswalk, integrity):
    read(ROOT / "docs/registrations" / (REG + ".json"), REG, REG_HASH)
    saved, diag, orders, prior, sources = original_frame(
        probability, diagnostic_cases, selection, prior_crosswalk
    )
    provider = make_lookup(
        read(integrity / "result/provider-grades.json", "provider-grades.json"), lambda r: tuple(r["key"])
    )
    residuals = read(integrity / "result/provider-residuals.json", "provider-residuals.json")
    extra = read(integrity / "result/h1-fallback.json", "h1-fallback.json")
    witnesses = make_lookup(residuals + extra, lambda r: tuple(r[k] for k in GRADE_KEYS))
    receipts = read(integrity / "sources/input-receipts.json", "input-receipts.json")
    final_events = read(
        integrity / "sources/final-events.json",
        "final-events.json",
        receipts["projection_sha256"]["final-events.json"],
    )
    corrected, changes, conflicts = revise(
        saved, diag, prior, provider, witnesses, final_events, receipts["sources"]
    )
    frozen_fields = (
        "id",
        "offer_sha256",
        "laws",
        "eligibility",
        "under_margin",
        "website_side",
        "prior_support",
    )
    fingerprints = {k: canonical_hash([d[k] for d in diag]) for k in frozen_fields}
    if fingerprints != {k: canonical_hash([d[k] for d in corrected]) for k in frozen_fields}:
        raise ValueError("Frozen law, origin or selection mask changed while applying outcomes")
    packet = dict(
        version=VERSION,
        registration=REG_COMMIT,
        previous_complete_crosswalk_sha256=HASHES["owner-grade-crosswalk-v1.json.gz"],
        frame_rows=len(diag),
        unchanged_orders_sha256=ORDERS_SHA,
        unchanged_forecasts_and_masks=fingerprints,
        original_c_pregrade_revision=sources["pregrade/probabilities.json.gz"]["revision"],
        original_c_pregrade_sha256=sources["pregrade/probabilities.json.gz"]["sha256"],
        original_c_grades_sha256=sources["outcomes.json.gz"]["sha256"],
        source_edition="statistical-completion-v3",
        source_manifest_sha256=HASHES["input-receipts.json"],
        provider_grade_sha256=HASHES["provider-grades.json"],
        provider_witness_sha256=HASHES["provider-residuals.json"],
        fallback_witness_sha256=HASHES["h1-fallback.json"],
        complete_edition_sha256=canonical_hash(
            [[c["id"], c["offer_sha256"], c["final"], c["actual_final"]] for c in corrected]
        ),
        clock="Source collection clocks describe later final outcome evidence. Original row-level availability may be unknown.",
        use="Private grade-delta projection for C's original H1 v1. Reopen the earlier complete crosswalk; apply changed ordinals only after checking offer fingerprints. Statistical DNP does not establish venue void; settlement is unknown for every case.",
        conflict_quarantine=conflicts,
        rows=changes,
    )
    return corrected, orders, packet, sources


def run(
    probability, diagnostic_cases, selection, prior_crosswalk, integrity, out, private, packet_only=False
):
    private_directory(private)
    rows, orders, packet, sources = collect(
        probability, diagnostic_cases, selection, prior_crosswalk, integrity
    )
    file_sha = gzip_rows(private / PRIVATE_NAME, packet)
    summary = dict(
        cases=len(rows),
        changes=len(packet["rows"]),
        states=dict(Counter(DECODE[r["final"]] for r in rows)),
        delta_sha256=file_sha,
    )
    if packet_only:
        return summary
    from .probability_final_labels_scores import build, markdown

    reports = build(rows, orders, packet, file_sha, sources)
    out.mkdir(parents=True, exist_ok=True)
    put(out / "probability-final-labels.json", reports)
    (out / "probability-final-labels.md").write_text(markdown(reports))
    return summary


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in (
        "probability",
        "diagnostic-cases",
        "selection",
        "prior-crosswalk",
        "integrity",
        "out",
        "private",
    ):
        cli.add_argument("--" + key, type=Path, required=True)
    cli.add_argument("--packet-only", action="store_true")
    print(json.dumps(run(**vars(cli.parse_args())), sort_keys=True))
