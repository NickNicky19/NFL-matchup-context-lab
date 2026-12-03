"""Measure the exact H1 label exchange bytes against lossless complete-edition representations."""

import argparse
from collections import Counter
from datetime import datetime
from gzip import GzipFile, decompress
from hashlib import sha256
from io import BytesIO
import json
from math import isfinite
from pathlib import Path

from .law_evidence import Evidence
from .probability_audit import LOCK, unpack
from .selection_sensitivity import canonical_hash
from .tactical_inputs import put

PRIOR_SHA = "57eccbd7a4c8bf1b55e5cc1c9ceb900a537b7ca791300c5bb74e110174d139cd"
DELTA_SHA = "65677771a5b187056203d1bacefac5c5056b4e2c2464ad67e4de01c5a0d601ab"
FINAL_SHA = "9c45553c202beb60878e86c68faccfe5dacf76e513906e7f4ed6eeeefd1788ee"
SOURCE_SHA = "9abe199c9cb5c8c59907f9f53d0145c3c5459fe0c7439ceebafb2ece9c6b6f0f"
LABELS = ("UNDER", "OVER", "PUSH", "DNP", "UNKNOWN")
GRADE_VALUES = (0, 1, "push", "dnp", "unknown")
FINAL_FIELDS = ("final_statistical_verdict", "final_statistic")
IDENTITY_FIELDS = ("id", "offer_identity_sha256")
MINIMUM_ROW = frozenset((*IDENTITY_FIELDS, *FINAL_FIELDS))


def encoded(document):
    return (json.dumps(document, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n").encode()


def compressed(raw):
    dest = BytesIO()
    with GzipFile(filename="", mode="wb", fileobj=dest, compresslevel=9, mtime=0) as gz:
        gz.write(raw)
    return dest.getvalue()


def describe(raw, zip_bytes):
    return dict(
        json_bytes=len(raw),
        gzip_bytes=len(zip_bytes),
        json_sha256=sha256(raw).hexdigest(),
        gzip_sha256=sha256(zip_bytes).hexdigest(),
    )


def identity(o):
    return canonical_hash([o[k] for k in ("week", "origin", "g", "p", "k", "book", "line", "period")])


def field_digest(value):
    return isinstance(value, str) and len(value) == 64 and all(x in "0123456789abcdef" for x in value)


def time(value):
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("Timezone required for verified exchange clocks")
    return stamp


def check_stat(verdict, actual, line):
    if verdict in ("UNKNOWN", "DNP"):
        if actual is not None:
            raise ValueError("A DNP or unknown must retain a null statistic")
    elif verdict in ("OVER", "UNDER", "PUSH"):
        if type(actual) not in (int, float) or not isfinite(actual) or int(actual) != actual:
            raise ValueError("Numeric statistical verdict lacks an integer outcome")
        wanted = "OVER" if actual > line else "UNDER" if actual < line else "PUSH"
        if verdict != wanted:
            raise ValueError("Side does not match the original exact half-point threshold")
    else:
        raise ValueError("Unqualified final statistical state")


def change_witness(change, offer, previous, manifest, events, persisted):
    if offer["id"] != change["id"] or identity(offer) != change["offer_identity_sha256"]:
        raise ValueError("Source ordinal and immutable offer fingerprint must both agree")
    if any(previous[k] != change[k] for k in ("id", "offer_identity_sha256", "source_class")):
        raise ValueError("Patch changes an original case binding")
    if (previous["reviewed_statistical_verdict"], previous["reviewed_stat"]) != ("UNKNOWN", None) or (
        change["previous_statistical_verdict"],
        change["previous_statistic"],
    ) != ("UNKNOWN", None):
        raise ValueError("Amendment only qualifies previously unknown outcomes")
    verdict, actual = (change[k] for k in FINAL_FIELDS)
    check_stat(verdict, actual, offer["line"])
    if verdict not in ("UNDER", "OVER", "DNP") or (verdict == "DNP") != change["statistical_dnp"]:
        raise ValueError("Changed annotation is unsupported for this exact half-point packet")
    if not field_digest(change["evidence_row_sha256"]):
        raise ValueError("Missing bound case witness")
    event = events[offer["g"]]
    if event["status"] != "STATUS_FINAL" or set(event["teams"]) != {offer["team"], offer["opp"]}:
        raise ValueError("Changed case is not bound to a final source game")
    expected = {
        "final_event": event["source"],
        "final_roster": "roster-" + offer["g"] + "-" + event["teams"][offer["team"]],
    }
    if set(change["final_source_observations"]) != set(expected):
        raise ValueError("Incomplete final roster and event evidence")
    for kind, key in expected.items():
        observed = change["final_source_observations"][kind]
        source = manifest[key]
        for source_field, patch_field in (
            ("sha256", "sha256"),
            ("observed", "observed_utc"),
            ("updated_at", "source_updated_utc"),
        ):
            if source[source_field] != observed[patch_field]:
                raise ValueError("Source hash or evidence clock changed")
        if not field_digest(observed["sha256"]):
            raise ValueError("Missing source digest")
        clock = time(observed["observed_utc"])
        if clock <= time(event["kickoff"]) or clock <= persisted:
            raise ValueError("Clock is outside the recorded later final-source edition")
        if observed["source_updated_utc"] is not None and time(observed["source_updated_utc"]) > clock:
            raise ValueError("Source update is later than its observed response")
    return verdict, actual


def validate(offers, old, delta, manifest, events):
    if (
        delta["original_c_pregrade_sha256"] != old["original_forecast_sha256"]
        or delta["original_c_pregrade_revision"] != old["original_forecast_revision"]
        or delta["original_c_grades_sha256"] != old["original_outcome_sha256"]
    ):
        raise ValueError("Original grade or forecast revision mismatch")
    if (
        delta["conflict_quarantine"]
        or len(old["rows"]) != delta["frame_rows"]
        or len(offers) != delta["frame_rows"]
    ):
        raise ValueError("The frame changed or a grade conflict needs adjudication")
    sets = {}
    for change in delta["rows"]:
        i = change["id"]
        if type(i) != int or not 0 <= i < len(offers) or i in sets:
            raise ValueError("Duplicate or out-of-frame delta identity")
        sets[i] = change
    fp = set()
    values = []
    persisted = time(old["later_grade_registry_persistence_utc"])
    for i, (o, r) in enumerate(zip(offers, old["rows"], strict=True)):
        ident = identity(o)
        if (
            o["id"] != i
            or type(r["id"]) is not int
            or type(o["id"]) is not int
            or r["id"] != i
            or r["source_class"] != o["source"]
            or r["offer_identity_sha256"] != ident
            or ident in fp
            or o["period"] != "player_game"
            or o["line"] % 1 != 0.5
        ):
            raise ValueError("Missing or repeated frozen ordinal and exact offer identity")
        fp.add(ident)
        before = r["reviewed_statistical_verdict"], r["reviewed_stat"]
        check_stat(*before, o["line"])
        values.append(change_witness(sets[i], o, r, manifest, events, persisted) if i in sets else before)
    fingerprints = [
        canonical_hash([o[k] for k in ("week", "g", "p", "k", "book", "line", "period", "origin")])
        for o in offers
    ]
    final_digest = canonical_hash(
        [[i, fingerprints[i], GRADE_VALUES[LABELS.index(v)], a] for i, (v, a) in enumerate(values)]
    )
    if final_digest != delta["complete_edition_sha256"]:
        raise ValueError("Actual final edition does not match prior independent commitment")
    return values, sets, final_digest


def representation(old, delta, values, sets):
    """Each resident-prior transfer communicates every final grade and every new witness."""
    base_head = {k: v for k, v in old.items() if k != "rows"}
    revision_head = {k: v for k, v in delta.items() if k != "rows"}
    current_rows = []
    dense = []
    changed_witness = []
    all_history = []
    for i, (base, (verdict, stat)) in enumerate(zip(old["rows"], values, strict=True)):
        extra = sets.get(i)
        if extra:
            current_rows.append(extra)
        else:
            current_rows.append(
                dict(
                    id=i,
                    offer_identity_sha256=base["offer_identity_sha256"],
                    final_statistical_verdict=verdict,
                    final_statistic=stat,
                )
            )
        dense.append([LABELS.index(verdict), stat])
        if extra:
            changed_witness.append({k: v for k, v in extra.items() if k not in FINAL_FIELDS})
        all_history.append([base, extra] if extra else [base])
    return {
        "full_addressed_update": dict(
            schema="complete-h1-current-grade-addressed/1", edition=revision_head, rows=current_rows
        ),
        "full_dense_update": dict(
            schema="complete-h1-current-grade-indexed/1",
            edition=revision_head,
            label_order=LABELS,
            final_by_ordinal=dense,
            evidence_changes=changed_witness,
        ),
        "cold_self_contained_history": dict(
            schema="complete-h1-grade-history/1", prior=base_head, edition=revision_head, rows=all_history
        ),
    }


def reopen(document, prior):
    header = document["edition"]
    updates = []
    if document["schema"] == "complete-h1-current-grade-addressed/1":
        for i, (r, old) in enumerate(zip(document["rows"], prior["rows"], strict=True)):
            if any(r[k] != old[k] for k in IDENTITY_FIELDS) or r["id"] != i:
                raise ValueError("Changed addressed full-frame identity")
            if set(r) != MINIMUM_ROW:
                updates.append(r)
            elif (r["final_statistical_verdict"], r["final_statistic"]) != (
                old["reviewed_statistical_verdict"],
                old["reviewed_stat"],
            ):
                raise ValueError("Unwitnessed novel result in complete edition")
    elif document["schema"] == "complete-h1-current-grade-indexed/1":
        if tuple(document["label_order"]) != LABELS:
            raise ValueError("Changed dense-encoding class order")
        lookup = {r["id"]: r for r in document["evidence_changes"]}
        if len(lookup) != len(document["evidence_changes"]):
            raise ValueError("Duplicate full-update witnesses")
        for i, (old, entry) in enumerate(zip(prior["rows"], document["final_by_ordinal"], strict=True)):
            code, value = entry
            if type(code) != int or not 0 <= code < len(LABELS):
                raise ValueError("Unknown full-frame class code")
            verdict = LABELS[code]
            item = lookup.pop(i, None)
            if item is not None:
                updates.append(dict(item, final_statistical_verdict=verdict, final_statistic=value))
            elif (verdict, value) != (old["reviewed_statistical_verdict"], old["reviewed_stat"]):
                raise ValueError("Unknown dense revision witness")
        if lookup:
            raise ValueError("Extra full-frame witness")
    elif document["schema"] == "complete-h1-grade-history/1":
        priors = []
        for fields in document["rows"]:
            if len(fields) not in (1, 2):
                raise ValueError("Missing or duplicate historical rows")
            priors.append(fields[0])
            if len(fields) == 2:
                updates.append(fields[1])
        prior = dict(document["prior"], rows=priors)
    else:
        raise ValueError("Unknown full representation")
    return prior, dict(header, rows=updates)


def run(prior, delta, probability, source_receipts, out):
    previous_bytes = prior.read_bytes()
    delta_bytes = delta.read_bytes()
    source = source_receipts.read_bytes()
    for body, digest in ((previous_bytes, PRIOR_SHA), (delta_bytes, DELTA_SHA), (source, SOURCE_SHA)):
        if sha256(body).hexdigest() != digest:
            raise ValueError("Different immutable engineering-study input")
    raw_old = decompress(previous_bytes)
    raw_delta = decompress(delta_bytes)
    old = json.loads(raw_old)
    revision = json.loads(raw_delta)
    if (
        revision["previous_complete_crosswalk_sha256"],
        revision["source_manifest_sha256"],
        revision["complete_edition_sha256"],
    ) != (PRIOR_SHA, SOURCE_SHA, FINAL_SHA):
        raise ValueError("Incomplete grade-edition chain")
    sources = json.loads(source)
    event_bytes = (source_receipts.parent / "final-events.json").read_bytes()
    if sha256(event_bytes).hexdigest() != sources["projection_sha256"]["final-events.json"]:
        raise ValueError("Changed final event mapping")
    events = json.loads(event_bytes)
    e = Evidence(probability, registry=LOCK)
    if e.records["pregrade/probabilities.json.gz"]["sha256"] != old["original_forecast_sha256"]:
        raise ValueError("Mismatch with actual C-local original")
    offers = unpack(e, "pregrade/probabilities.json.gz")
    if compressed(encoded(old)) != previous_bytes or compressed(encoded(revision)) != delta_bytes:
        raise ValueError("Comparator codec differs from the two actual retained transfers")
    values, sets, digest = validate(offers, old, revision, sources["sources"], events)
    sizes = {
        "actual_earlier_crosswalk": describe(raw_old, previous_bytes),
        "actual_delta": describe(raw_delta, delta_bytes),
    }
    for name, doc in representation(old, revision, values, sets).items():
        raw = encoded(doc)
        z = compressed(raw)
        recovered_old, recovered_delta = reopen(
            json.loads(decompress(z)), None if name == "cold_self_contained_history" else old
        )
        if encoded(recovered_old) != raw_old or encoded(recovered_delta) != raw_delta:
            raise ValueError("Lossless clock/provenance roundtrip failed")
        replay, _, rd = validate(offers, recovered_old, recovered_delta, sources["sources"], events)
        if replay != values or rd != digest:
            raise ValueError("Representations disagree on final outcome identity or value")
        sizes[name] = dict(
            **describe(raw, z), old_and_delta_canonical_bytes_identical=True, canonical_final_grade_sha256=rd
        )
    old_n = len(previous_bytes)
    delta_n = len(delta_bytes)
    resident = []
    cold = sizes["cold_self_contained_history"]["gzip_bytes"]
    for name in ("full_addressed_update", "full_dense_update"):
        n = sizes[name]["gzip_bytes"]
        resident.append(
            dict(
                comparator=name,
                complete_update_gzip_bytes=n,
                actual_delta_bytes=delta_n,
                bytes_avoided=n - delta_n,
                update_percent_avoided=100 * (n - delta_n) / n,
                retained_prior_plus_full=old_n + n,
                retained_prior_plus_delta=old_n + delta_n,
                retention_percent_avoided=100 * (n - delta_n) / (old_n + n),
            )
        )
    source_kinds = Counter()
    for c in revision["rows"]:
        for kind, src in c["final_source_observations"].items():
            source_kinds[kind, "retrieval_known"] += bool(src["observed_utc"])
            source_kinds[kind, "publisher_update_known"] += src["source_updated_utc"] is not None
    measured = dict(
        schema="lab-owner-grade-exchange-byte-measure/1",
        parent_lab="634199d63bff19cbb1c42af1994e87ff4d4f6567",
        engineering_scope="Deterministic Lab-side serialization on two actual owner exchange packets. No source collection, owner account execution, recipient timing, forecasts or model fits.",
        source_forecast=dict(
            revision=e.records["pregrade/probabilities.json.gz"]["revision"],
            sha256=old["original_forecast_sha256"],
        ),
        source_manifest_sha256=SOURCE_SHA,
        final_event_mapping_sha256=sources["projection_sha256"]["final-events.json"],
        prior_grade_revision=old["later_grade_revision"],
        prior_grade_registry_persisted=old["later_grade_registry_persistence_utc"],
        issued_frame=len(offers),
        original_distinct_offer_fingerprints=len({identity(r) for r in offers}),
        changed=len(sets),
        unchanged=len(offers) - len(sets),
        status=dict(Counter(v for v, _ in values)),
        canonical_final_grade_sha256=digest,
        clocks={
            kind: {
                state: source_kinds[kind, state] for state in ("retrieval_known", "publisher_update_known")
            }
            for kind in ("final_event", "final_roster")
        },
        digest_definition="Existing final commitment over original H1 ordinal, original full-offer SHA, statistical result, and numeric/null outcome. Patch identities use a separately recomputed canonical offer SHA and must also match the ordinal.",
        codec="UTF-8, compact sorted-key JSON, trailing newline and deterministic level-9 gzip with no file name, UTC mtime=0. The reference codec reproduced both original gzip bytes.",
        bytes=sizes,
        resident_prior_comparisons=resident,
        first_use=dict(
            two_existing_packets_gzip_bytes=old_n + delta_n,
            self_contained_full_history_gzip_bytes=cold,
            extra_bytes_of_two_packets_vs_full_history=old_n + delta_n - cold,
            canonical_prior_and_amendment_recoverable=True,
        ),
        representations=dict(
            actual_delta="The actual 83 changes plus original outcome-chain, individual observation times and hashes. A usable resident base is required.",
            full_addressed_update="2,303 explicit final verdicts and numbers with ordinal and exact-offer fingerprint per row. Changed rows include exactly the actual new evidence. The previous edition remains referenced.",
            full_dense_update="A complete ordered array of 2,303 class codes and numbers plus all changed source records. Existing immutable case index is referenced and all exact offer fingerprints are revalidated against the original C issue.",
            cold_self_contained_history="Complete earlier crosswalk and all later changes with both their original headers, combined in a single compressed artifact. A fresh receiver needs only its original H1 frame and source receipts to verify.",
        ),
        interpretation="Storage arithmetic counts separate gzip objects with no storage-layer deduplication. HTTP/TLS overhead, native account runtime, full provider retention, storage billing, copy/download counts, recipient access and predictive value were not measured.",
    )
    put(out / "exchange-measure.json", measured)
    (out / "exchange-measure.md").write_text(markdown(measured))
    return measured


def markdown(r):
    s = r["bytes"]
    a, b = r["resident_prior_comparisons"]
    f = r["first_use"]
    lines = [
        "# H1 grade exchange transfer and retention",
        "",
        f"The observed grade amendment weighs **{s['actual_delta']['gzip_bytes']:,} bytes**. It updates {r['changed']} of {r['issued_frame']:,} cases for a recipient already holding the {s['actual_earlier_crosswalk']['gzip_bytes']:,}-byte original crosswalk. Against a complete update that reuses the same ordered case index, the amendment avoids {b['bytes_avoided']:,} bytes ({b['update_percent_avoided']:.2f}%). Against a full update that repeats every case fingerprint, the measured difference is {a['bytes_avoided']:,} bytes ({a['update_percent_avoided']:.2f}%). These percentages depend on the encoding and the prior copy at the receiver.",
        "",
        "| Recipient or storage scenario | Update transfer | Prior plus update, retained separately |",
        "|---|---:|---:|",
        f"| Resident crosswalk, actual amendment | {a['actual_delta_bytes']:,} B | {a['retained_prior_plus_delta']:,} B |",
        f"| Resident crosswalk, full ordered grade array | {b['complete_update_gzip_bytes']:,} B | {b['retained_prior_plus_full']:,} B |",
        f"| Resident crosswalk, full individually addressed update | {a['complete_update_gzip_bytes']:,} B | {a['retained_prior_plus_full']:,} B |",
        f"| First acquisition, both actual packets | {f['two_existing_packets_gzip_bytes']:,} B | {f['two_existing_packets_gzip_bytes']:,} B |",
        f"| First acquisition, self-contained equivalent history | {f['self_contained_full_history_gzip_bytes']:,} B | {f['self_contained_full_history_gzip_bytes']:,} B |",
        "",
        "The three complete representations are local comparison artifacts. Each preserves every prior assertion and changed source clock either in its own bytes or via the identified resident crosswalk. The dense alternative sends an explicit current grade for every original ordinal and references the known case index. The individually addressed alternative also repeats every original full-offer fingerprint. Each generated representation recreated the exact original two JSON streams, including earlier unknown outcomes. The original stored compressed files also reproduced byte for byte.",
        "",
        f"All {r['original_distinct_offer_fingerprints']:,} original identities were reopened against Session C's frozen case file. Ordinal and full-offer fingerprint had to agree. The 44 numerical additions and 39 statistical DNPs produced 1,204 Under, 1,038 Over, 55 DNP and six unresolved. All three full encodings returned the established complete grade SHA-256 `{r['canonical_final_grade_sha256']}`. The checker compared each of the 83 final-event and 83 final-roster response hashes and collection times with the source manifest. Publisher update times were absent on these records. No bookmaker settlement is inferred.",
        "",
        "These are measurements of encoded bytes on the Lab side. The historical vendor bodies, models, private forecasts and price records were excluded from the exchange. Recipient network usage, data retention policy, execution time, paid resources and predictive performance require evidence from the consuming owner. A fresh receiver must account for the original crosswalk as well as the amendment. [Measured byte counts and artifact SHA-256 values](exchange-measure.json) · [Original data-transfer receipt](../audit4/consumer-readbacks.json) · [Verified grading study](../audit4/probability-final-labels.md)",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for n in ("prior", "delta", "probability", "source-receipts", "out"):
        cli.add_argument("--" + n, required=True, type=Path)
    r = run(**vars(cli.parse_args()))
    print(
        json.dumps(
            dict(
                cases=r["issued_frame"],
                changed=r["changed"],
                sizes={k: v["gzip_bytes"] for k, v in r["bytes"].items()},
                digest=r["canonical_final_grade_sha256"],
            ),
            sort_keys=True,
        )
    )
