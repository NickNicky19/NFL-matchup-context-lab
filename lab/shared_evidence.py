"""Verify and project one immutable Lab edition for independent forecasting owners."""

import argparse
from collections import Counter, defaultdict
import csv
import gzip
from contextlib import contextmanager
from datetime import datetime
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "registry/shared-evidence-v1.json"
REPORT = ROOT / "reports/audit3/shared-evidence.json"


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                       allow_nan=False) + "\n").encode()


def read_locked(root, path, expected):
    file = (root / path).resolve()
    if not file.is_relative_to(root.resolve()):
        raise ValueError("Path outside bound source")
    raw = file.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError("Source SHA-256 mismatch: " + path)
    return json.loads(raw)


def validate_values(row, schema):
    if set(row) != set(schema["required"]):
        raise ValueError("Projection contains omitted or additional fields")
    types = {str: "string", int: "integer", float: "number", bool: "boolean",
             list: "array", type(None): "null"}
    for k, value in row.items():
        allowed = schema["properties"][k]["type"]
        allowed = [allowed] if isinstance(allowed, str) else allowed
        kind = types.get(type(value))
        if kind not in allowed and not (kind == "integer" and "number" in allowed):
            raise ValueError(f"Invalid {k} type {kind}")
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f"Non-finite value for {k}")
        if kind == "array" and not all(isinstance(x, str) for x in value):
            raise ValueError("Malformed withholding reason")


def projection(source, spec):
    missing = set(spec["schema"]["required"]) - set(source) - set(spec.get("source_optional", ()))
    if missing:
        raise ValueError("Missing source fields: " + ", ".join(sorted(missing)))
    return {k: source.get(k) for k in spec["schema"]["required"]}


def identity(row, fields):
    key = tuple(row[k] for k in fields)
    if any(v is None or v == "" for v in key):
        raise ValueError("Unbound required identity")
    return key


def index(rows, keys):
    result = {}
    for r in rows:
        key = identity(r, keys)
        if key in result:
            raise ValueError("Duplicate exact identity")
        result[key] = r
    return result


def utc(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Unqualified clock")
    return parsed


def record_invariants(name, r):
    if name.startswith("expected-"):
        # Cutoffs apply to these Lab issues. The Website historical study uses a
        # different convention (latest published board before its decision time).
        if not utc(r["cutoff"]) <= utc(r["issuance"]) < utc(r["kickoff"]):
            raise ValueError("Unqualified pregame origin")
    if name == "prior-workload" and r["last_feature_week"] >= r["week"]:
        raise ValueError("Target-week exposure in earlier-only workload")
    if name == "position-group-credits":
        if (r["actual_total"] is None) != bool(r["withheld_reasons"]):
            raise ValueError("Inconsistent position-game withholding")
    if name == "corrected-grade-bindings":
        if r["grade_state"] in ("dnp", "unknown") and r["revised_grade"] is not None:
            raise ValueError("DNP or unknown assigned a numeric result")
        if r["is_verified_statistical_zero"] and (r["revised_grade"] != 0 or r["source_conflict"]):
            raise ValueError("Unsupported verified-zero claim")
        if not utc(r["origin_generated_utc"]) <= utc(r["study_cutoff_utc"]) < utc(r["kickoff_utc"]):
            raise ValueError("Original provider case chronology mismatch")


def source_manifests(spec, roots):
    for binding in spec["bindings"].values():
        read_locked(roots[binding.get("revision", spec["data_revision"])], binding["path"], binding["sha256"])
    return {k: read_locked(roots[b.get("revision", spec["data_revision"])], b["path"], b["sha256"])
            for k, b in spec["source_manifests"].items()}


def public_rows(spec, registry, manifests, roots):
    binding = registry["source_manifests"][spec["pack"]]
    manifest = manifests[spec["pack"]]
    matches = [s for s in manifest["datasets"] if s["id"] == spec["dataset"]]
    if len(matches) != 1:
        raise ValueError("Missing or duplicate dataset")
    item = matches[0]
    root = (roots[binding.get("revision", registry["data_revision"])] / binding["path"]).parent
    seen = set()
    count = 0
    for part in item["partitions"]:
        if part["path"] in seen:
            raise ValueError("Repeated source partition")
        seen.add(part["path"])
        rows = read_locked(root, part["path"], part["sha256"])
        if len(rows) != part["rows"]:
            raise ValueError("Partition row count mismatch")
        for raw in rows:
            yield projection(raw, spec)
        count += len(rows)
    if count != item.get("row_count", item.get("rows")):
        raise ValueError("Dataset row count mismatch")


def bridge_rows(native):
    out = {}
    for row in native:
        item = dict(season=2026, week=row["week"], espn_event=row["event"],
                    sleeper_player=row["player_id"], nflverse_game=row["nflverse_game"],
                    gsis_id=row["gsis"], team=row["team"], opponent=row["opponent"],
                    position=row["position"], participation_state=row["participation_state"],
                    role_source="Native historical player-game")
        key = identity(item, ("week", "espn_event", "sleeper_player"))
        if key in out and out[key] != item:
            raise ValueError("Disagreement among categories about player-game identity")
        out[key] = item
    return out


NATIVE_KEY = ("week", "event", "player_id", "category")


def archive_roles(data):
    result = {}
    for wk in range(6, 13):
        archive = data[f"website/output/data/archive/2026_w{wk:02}.json"]
        if (archive["season"], archive["week"]) != (2026, wk):
            raise ValueError("Incorrect archive week")
        for p in archive["players"]:
            key = (wk, str(p["game_id"]), str(p["id"]))
            if key in result:
                raise ValueError("Duplicate player in source archive")
            result[key] = p
    return result


def team_code(value):
    return {"LA": "LAR", "WSH": "WAS", "JAC": "JAX"}.get(value, value)


def historical_bridge(data, registry, owner_root):
    """Bind one weekly Sleeper ID and roster team to an exact schedule event; reject ambiguity."""
    native = data["result/native_cases.json"]
    bridge = bridge_rows(native)
    games = {}
    for r in native:
        key = r["week"], r["event"]
        value = r["nflverse_game"], frozenset((r["team"], r["opponent"]))
        if games.setdefault(key, value) != value:
            raise ValueError("Inconsistent event crosswalk")
    spec = registry["weekly_roster_binding"]
    path = owner_root / spec["path"]
    if sha256(path.read_bytes()).hexdigest() != spec["sha256"]:
        raise ValueError("Week-specific roster revision mismatch")
    rosters = defaultdict(set)
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for r in csv.DictReader(handle):
            if r["season"] == "2026" and r["week"] and r["sleeper_id"] and r["gsis_id"]:
                rosters[int(r["week"]), r["sleeper_id"]].add(
                    (r["gsis_id"], team_code(r["team"]), r["position"]))
    arc = archive_roles(data)
    for rec in data["result/provider_cases.json"]:
        wk, ev, player = identity(rec, NATIVE_KEY[:3])
        if (wk, ev, player) in bridge:
            continue
        a = arc.get((wk, ev, player), {})
        bridge[wk, ev, player] = dict(
            season=2026, week=wk, espn_event=ev, sleeper_player=player,
            nflverse_game=games[wk, ev][0], gsis_id=None, position=a.get("pos"),
            team=team_code(a.get("team")), opponent=team_code(a.get("opp")),
            participation_state="Unbound participation", role_source="Later archive" if a else "Unbound")
    for (wk, ev, player), person in bridge.items():
        _, sides = games[wk, ev]
        choices = [(gsis, t, pos) for gsis, t, pos in rosters[wk, player]
                   if t in sides and (person["team"] is None or t == person["team"])]
        if len(choices) != 1:
            person["roster_disposition"] = "No unique weekly roster match"
            person["roster_position"] = None
            continue
        gsis, t, pos = choices[0]
        if person["gsis_id"] and person["gsis_id"] != gsis:
            person["roster_disposition"] = "Conflicting identity; original retained"
            person["roster_position"] = pos
            continue
        changed = person["gsis_id"] is None
        person["gsis_id"] = gsis
        person["roster_position"] = pos
        if person["position"] is None:
            person["position"] = pos
            person["role_source"] = "Week-specific roster on exact event team"
        person["team"] = t
        person["opponent"] = next(s for s in sides if s != t)
        person["roster_disposition"] = "GSIS recovered" if changed else "GSIS corroborated"
    return bridge


def grade_rows(data, registry, bridge):
    locks = registry["owner_inputs"]
    native = index(data["result/native_cases.json"], NATIVE_KEY)
    original = index(data["science/matched-panel.json"], NATIVE_KEY)
    overlay = index(data["science/stat-overlay.json"], ("week", "event", "player"))
    participation = data["science/later-participation-grading.json"]
    dnp = {tuple(x["key"]): x for x in participation["dnp"]}
    nonoff = {tuple(x["key"]): x for x in participation["numeric"]}
    archive = archive_roles(data)
    corrected = index(data["result/provider_cases.json"], NATIVE_KEY)
    if original.keys() != corrected.keys():
        raise ValueError("Original and corrected cohort keys differ")
    for key, record in corrected.items():
        wk, event, player, cat = key
        initial = original[key]
        if initial["native"] != record["native"]:
            raise ValueError("Original literal changed")
        person = bridge.get(key[:3], {})
        alt = overlay.get(key[:3], {})
        ng = native.get(key, {})
        later_dnp = dnp.get(key[:3], {})
        archive_role = archive.get(key[:3], {})
        src = registry["literal_provider_origin"]["weeks"][str(wk)]
        state = record["grade"]
        registered = initial["grade"]
        value = record["actual"]
        if registered != "unknown" and initial["actual"] != value:
            raise ValueError("Previously graded observation changed")
        source = src["native_grade_sha256"]
        derivation = locks["science/matched-panel.json"]
        source_clock = collected = additional = None
        reason = "Literal original grade"
        participation_state = person.get("participation_state", "Unbound participation")
        source_conflict = ng.get("source_conflict")
        if later_dnp:
            source = later_dnp["official_revision"]
            source_clock = later_dnp["official_source_time"]
            collected = later_dnp["source_capture_utc"]
            derivation = locks["science/later-participation-grading.json"]
            participation_state = "Statistical DNP"
            reason = "Official inactive or no-appearance evidence"
        elif state in ("verified", "dnp"):
            source = registry["literal_provider_origin"]["adjudicated_bindings"]["sha256"]
            reason = "Source-registered adjudication"
            if state == "dnp":
                participation_state = "Statistical DNP"
        elif state == "repaired":
            if key in nonoff:
                source = locks["science/later-participation-grading.json"]
                participation_state = nonoff[key]["appearance"]
                reason = "Qualified participation and statistic, later-retained"
            else:
                source = locks["science/player-game-impacts.json"]
                reason = "Qualified component revision, later-retained"
                if alt:
                    additional = locks["science/stat-overlay.json"]
            derivation = source
        elif state == "unknown":
            reason = "Outcome unresolved in this revision"
        zero = value is not None and value == 0
        corroborated = state == "verified" or key in nonoff or ng.get("independent_value") == 0
        # A missing predicate is not affirmative evidence. Independently verified
        # original positives need no zero marking; keep the statistical grade.
        verified_zero = zero and bool(corroborated) and source_conflict is not True
        position = person.get("position") or archive_role.get("pos")
        team = person.get("team") or archive_role.get("team")
        opponent = person.get("opponent") or archive_role.get("opp")
        yield dict(
            season=2026, week=wk, espn_event=event, sleeper_player=player, category=cat,
            forecast_revision=src["revision"], board_git_blob=src["board_git_blob"],
            origin_generated_utc=src["generated_utc"], study_cutoff_utc=src["study_cutoff_utc"],
            kickoff_utc=src["game_kickoffs"][event], original_point_keys_sha256=src["original_point_keys_sha256"],
            original_native_grade_sha256=src["native_grade_sha256"], original_literal=initial["native"],
            original_native_state="known" if initial["native"] is not None else "unknown",
            original_grade_state=registered,
            registered_grade=initial["actual"], revised_grade=value, grade_state=state,
            source_panel_sha256=locks["science/matched-panel.json"], grade_revision_sha256=derivation,
            verdict_source_sha256=source, adjudication_source_sha256=additional,
            verdict_source_time_utc=source_clock, collected_utc=collected,
            verdict_qualification=reason, gsis_id=person.get("gsis_id") or alt.get("gsis_id") or later_dnp.get("gsis"),
            nflverse_game=person.get("nflverse_game") or alt.get("game_id") or nonoff.get(key, {}).get("event"),
            team=team, opponent=opponent, position=position, registered_model=src["published_model"],
            role_source=person.get("role_source", "Unbound"),
            roster_disposition=person.get("roster_disposition", "No unique weekly roster match"),
            roster_position=person.get("roster_position"),
            participation_state=participation_state, participation_evidence=reason if state == "dnp" or key in nonoff
            else person.get("participation_state", "Unbound participation"),
            positive_offensive_snaps=ng.get("independent_off_snaps", alt.get("positive_offensive_snaps")),
            is_verified_statistical_zero=verified_zero, numeric_zero=zero, source_conflict=source_conflict,
            venue_action="unknown", venue_settlement="unknown")


def owner_products(spec, root):
    data = {p: read_locked(root, p, sha) for p, sha in spec["owner_inputs"].items()}
    bridge = historical_bridge(data, spec, root)
    products = {
        "identity-bridge": bridge.values(),
        "corrected-grade-bindings": grade_rows(data, spec, bridge),
        "prior-workload": (
            dict(season=2026, week=r["week"], espn_event=r["event"], sleeper_player=r["player_id"],
                 category=r["category"], team=r["team"], opponent=r["opponent"], gsis_id=r["gsis"],
                 prior_player_games=r["prior_player_games"], prior_player_opportunities=r["prior_player_opportunities"],
                 prior_defense_games=r["prior_defense_games"], last_feature_week=r["last_feature_week"])
            for r in data["result/provider_cases.json"] if "last_feature_week" in r),
        "position-group-credits": (
            dict(season=2026, week=r["week"], nflverse_game=r["event"], offense=r["team"], defense=r["opponent"],
                 position=r["position"], category=r["category"], actual_total=r["group_total"],
                 recorded_appearances=r["appearances"], paired_appearances=r["paired_n"],
                 paired_opportunities=r["opportunities"], unmapped_snap_rows=r["unmapped_snap_rows"],
                 withheld_reasons=r["withheld"])
            for r in data["result/position_games.json"])}
    return products


def verify_allocations(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[identity(r, ("season", "event", "team", "model", "category"))].append(r)
    for legs in groups.values():
        budgets = {r["team_budget"] for r in legs}
        if len(budgets) != 1 or sum(r["player_id"] == "other" for r in legs) != 1:
            raise ValueError("Ambiguous team budget or remaining-player allocation")
        if abs(sum(r["point"] for r in legs) - legs[0]["team_budget"]) > 1e-9:
            raise ValueError("Player allocations fail to conserve team opportunities")
        if abs(sum(r["share"] for r in legs) - 1) > 1e-9:
            raise ValueError("Player team-opportunity shares fail to normalize")


def summarize(rows, spec, name, destination):
    """Sort once on the contractual identity; hash plain UTF-8 NDJSON independently of compression."""
    data = index(rows, spec["identity"])
    if name == "expected-coherent-player-opportunities":
        verify_allocations(data.values())
    digest = sha256()
    grades, evidence = Counter(), Counter()
    output = (destination / (name + ".ndjson")).open("xb") if destination else None
    try:
        for k in sorted(data):
            r = data[k]
            validate_values(r, spec["schema"])
            record_invariants(name, r)
            b = encoded(r)
            digest.update(b)
            if output:
                output.write(b)
            if name == "corrected-grade-bindings":
                grades[r["grade_state"]] += 1
                evidence["numeric_zeros"] += r["numeric_zero"]
                evidence["verified_statistical_zeros"] += r["is_verified_statistical_zero"]
                evidence["unbound_gsis"] += r["gsis_id"] is None
                evidence["unbound_role"] += r["position"] is None
                evidence["gsis_from_weekly_roster"] += r["roster_disposition"] == "GSIS recovered"
                evidence["weekly_roster_identity_conflicts"] += r["roster_disposition"].startswith("Conflicting")
                evidence["source_conflicts"] += r["source_conflict"] is True
            elif name == "position-group-credits":
                evidence["withheld"] += r["actual_total"] is None
            elif name == "identity-bridge":
                evidence["unbound_gsis"] += r["gsis_id"] is None
                evidence["gsis_from_weekly_roster"] += r["roster_disposition"] == "GSIS recovered"
    finally:
        if output:
            output.close()
    return {"rows": len(data), "sha256": digest.hexdigest(), "bytes_encoding": "canonical UTF-8 NDJSON, LF",
            "grade_states": dict(sorted(grades.items())), "coverage": dict(sorted(evidence.items()))}


def verify(spec, public_root, *, owner_root=None, out=None, expected=None, selected=None):
    manifests = source_manifests(spec, public_root)
    available = {row["id"] for row in spec["products"]}
    if owner_root is not None:
        available.update(spec["products_private"])
    chosen = available if selected is None else set(selected)
    if not chosen or chosen - available:
        raise ValueError("Unknown or unauthorized product in requested projection")
    result = {}
    partitions = set()
    for s in spec["products"]:
        if s["id"] not in chosen:
            continue
        rows = public_rows(s, spec, manifests, public_root)
        result[s["id"]] = summarize(rows, s, s["id"], out)
        ds = next(x for x in manifests[s["pack"]]["datasets"] if x["id"] == s["dataset"])
        partitions.update((s["pack"], p["path"]) for p in ds["partitions"])
        result[s["id"]].update(pack=s["pack"], dataset=ds["id"], partitions=len(ds["partitions"]),
                               access=s["access"], scope=s["scope"],
                               revision=spec["source_manifests"][s["pack"]].get("revision", spec["data_revision"]))
    if chosen.intersection(spec["products_private"]):
        for name, rows in owner_products(spec, owner_root).items():
            if name not in chosen:
                continue
            s = spec["products_private"][name]
            result[name] = summarize(rows, s, name, out)
            result[name].update(access=s["access"], scope=s["scope"])
    if expected is not None:
        if (expected["data_revision"], expected["supplement_revision"]) != (spec["data_revision"], spec["supplement_revision"]):
            raise ValueError("Incorrect receipt data revision")
        for key, value in result.items():
            if expected["products"].get(key) != value:
                raise ValueError("Published projection receipt mismatch: " + key)
    return dict(contract=spec["contract"], data_revision=spec["data_revision"],
                supplement_revision=spec["supplement_revision"], public_partitions=len(partitions), products=result)


@contextmanager
def pinned_data(spec, requested_root=None, supplement_root=None):
    revisions = (spec["data_revision"], spec["supplement_revision"])
    explicit = {revisions[0]: requested_root, revisions[1]: supplement_root}
    sources = list(spec["source_manifests"].values())
    files = list(spec["bindings"].values())
    with TemporaryDirectory() as temp:
        roots = {}
        for ref in revisions:
            if explicit[ref]:
                roots[ref] = explicit[ref]
                continue
            selected = [b for b in sources + files if b.get("revision", revisions[0]) == ref]
            if all((ROOT / b["path"]).is_file() and sha256((ROOT / b["path"]).read_bytes()).hexdigest() == b["sha256"]
                   for b in selected):
                roots[ref] = ROOT
                continue
            paths = {str(Path(b["path"]).parent) for b in sources if b in selected}
            paths.update(b["path"] for b in files if b in selected)
            dest = Path(temp) / ref
            dest.mkdir()
            with subprocess.Popen(["git", "-C", str(ROOT), "archive", ref, *sorted(paths)],
                                  stdout=subprocess.PIPE) as proc:
                with tarfile.open(fileobj=proc.stdout, mode="r|") as archive:
                    archive.extractall(dest, filter="data")
                if proc.wait() != 0:
                    raise ValueError("Immutable data revision unavailable; supply its checkout explicitly")
            roots[ref] = dest
        yield roots


def readback(path, name, consumer, spec, receipt):
    """Local byte and identity verification. Recipient transport and authorship require an independent receipt."""
    if consumer not in spec["consumers"]:
        raise ValueError("Unknown recipient")
    products = {r["id"]: r for r in spec["products"]} | spec["products_private"]
    if name not in products or name not in receipt["products"]:
        raise ValueError("Unknown receipt product")
    contract = products[name]
    h = sha256()
    count, previous = 0, None
    allocations = []
    with path.open("rb") as f:
        for line in f:
            row = json.loads(line)
            validate_values(row, contract["schema"])
            record_invariants(name, row)
            if name == "expected-coherent-player-opportunities":
                allocations.append(row)
            key = identity(row, contract["identity"])
            if (previous is not None and key <= previous) or encoded(row) != line:
                raise ValueError("Row order, identity or canonical encoding mismatch")
            previous = key
            h.update(line)
            count += 1
    if allocations:
        verify_allocations(allocations)
    expected = receipt["products"][name]
    if (count, h.hexdigest()) != (expected["rows"], expected["sha256"]):
        raise ValueError("Delivered product differs from published commitment")
    return dict(contract=spec["contract"], data_revision=expected.get("revision", spec["data_revision"]), product=name,
                rows=count, sha256=h.hexdigest(), declared_consumer=consumer,
                verification="Local bytes, typed schema, sorted distinct identity and scope checks passed",
                recipient_authorship="Requires independent return on the established owner communication channel",
                model_compatibility="Requires independent consumer disposition", production_admission=None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-root", type=Path,
                        help="Checkout of the immutable data revision or equivalent verified public inputs")
    parser.add_argument("--supplement-root", type=Path, help="Optional checkout of the pinned supplement revision")
    parser.add_argument("--owner-root", type=Path,
                        help="Directory containing the input paths and hashes in the registry")
    parser.add_argument("--out", type=Path,
                        help="Optional new directory for the 16 public or 20 authorized source-bound NDJSON files")
    parser.add_argument("--product", action="append", help="Repeat to scope a minimum-necessary delivery")
    parser.add_argument("--readback", type=Path, help="Check a received uncompressed NDJSON file")
    parser.add_argument("--consumer", choices=("Website", "A", "B", "C"), help="Declared readback recipient")
    parser.add_argument("--receipt", type=Path, default=REPORT)
    args = parser.parse_args()
    spec = json.loads(REGISTRY.read_bytes())
    expected = json.loads(args.receipt.read_bytes())
    if args.readback:
        if len(args.product or ()) != 1 or not args.consumer or args.out:
            parser.error("A received file requires one product and a consumer")
        print(json.dumps(readback(args.readback, args.product[0], args.consumer, spec, expected), indent=2))
        return
    with pinned_data(spec, args.public_root, args.supplement_root) as public_root:
        receipt = write_exchange(spec, public_root, args, parser, expected)
    print(json.dumps(receipt, indent=2, sort_keys=True))


def write_exchange(spec, public_root, args, parser, expected):
    if args.out:
        out = args.out.resolve()
        if args.owner_root and out.is_relative_to(ROOT):
            parser.error("Owner exchange must be written outside the public repository")
        if out.exists():
            parser.error("Choose a new output directory")
        out.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=out.parent) as temp:
            staging = Path(temp) / "exchange"
            staging.mkdir()
            receipt = verify(spec, public_root, owner_root=args.owner_root, out=staging, expected=expected, selected=args.product)
            (staging / "receipt.json").write_bytes(encoded(receipt))
            os.rename(staging, out)
    else:
        receipt = verify(spec, public_root, owner_root=args.owner_root, expected=expected, selected=args.product)
    return receipt


if __name__ == "__main__":
    main()
