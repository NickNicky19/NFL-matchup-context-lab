"""Authenticate weekly research packets and their independent GitHub Actions persistence."""

from datetime import datetime, timezone
from io import BytesIO
import json
from pathlib import Path
import re
import time
from zipfile import ZipFile
from urllib.error import HTTPError

from . import outcome_feed, selection_git, sources, tactical_inputs as src
from .evaluate import instant
from .play_grade_integrity import ASSETS
from .period_stats import RATING_EXACT_V2

ROOT = src.ROOT
FOLDER = Path("releases/weekly-play-issues")
FILES = {"team_player": "team-player.json", "chart": "chart.json", "allocation": "allocation.json"}
REGISTRATIONS = {
    "team_player": "docs/registrations/play-distribution-period-v1.json",
    "allocation": "docs/registrations/coherent-opportunity-allocation-v1.json",
    "chart": "docs/receipts/play-distribution-2026-w13-ftn-correction.json",
}
PINNED_REGISTRATIONS = {
    "team_player": "d6491bb79865d500c84b078f07b68636d5a9e9fd8b6c5f63219121265d318c44",
    "allocation": "41c32eb26491b71507eb752736aba0e1c8374242aed679aabd75358a4a227e94",
    "chart": "891238f643530cf0c0ff3354766fd67911f72b58598621005217c8ecc01e5814",
}
REPO = selection_git.REPO
API = selection_git.API
encode, digest = outcome_feed.encode, outcome_feed.digest
FIRST_WEEK = 14


def utc():
    return datetime.now(timezone.utc).isoformat()


def folder(season, week):
    if type(season) is not int or season != 2026 or type(week) is not int or not FIRST_WEEK <= week <= 18:
        raise ValueError("Outside the authorized 2026 successor cohort")
    return FOLDER / str(season) / f"w{week:02}"


def name(season, week):
    folder(season, week)
    return f"weekly-play-issue-{season}-w{week:02}-v1"


def specs(root):
    hashes = {k: digest((root / v).read_bytes()) for k, v in REGISTRATIONS.items()}
    if hashes != PINNED_REGISTRATIONS:
        raise ValueError("Original registered procedure changed")
    return hashes


def bodies(issue):
    return {
        **{file: encode(issue[part]) for part, file in FILES.items()},
        "manifest.json": encode(issue["meta"]),
    }


# The writer lost its ephemeral source directory after the 2026 W15 upload.
# The canonical issue cannot be regenerated. Bind these original bytes only
# to the exact, separately witnessed Website revision and event/kickoff census.
W15_MANIFEST = "5b5dfc2a542f4a17c835bf3988f477e424d595245f0c07da6dae1f6885f30295"
W15_PROOF = "8336f5ddc34d0b78fafe328b6867e3ec9e8d6b47b471d521136ad84cc2c7ae85"
W15_READBACK = "f79d75b47e84c376b00ba982879fc8b378b7652830eb5ad134a073ffb717824e"
W15_EVENTS = "b47edc5be7b22ee69c68ee6b7e0df91f5774d5ec2c559be5690f171574ed194a"


def check_recovery_proof(meta, proof):
    if digest(encode(meta)) == W15_MANIFEST and digest(encode(proof)) != W15_PROOF:
        raise ValueError("W15 independent archive or witness changed")


def verify_recovery_source(root, meta, team_rows):
    raw = (root / "reports/section87/website-readback.json").read_bytes()
    if digest(raw) != W15_READBACK or digest(encode(meta)) != W15_MANIFEST:
        raise ValueError("W15 original producer readback or packet changed")
    receipt = json.loads(raw)
    src = receipt["source"]
    if (
        src["owner"] != sources.REPO
        or src["head"] != meta["source_board"]
        or src["served_sha256"]["week"] != meta["board_sha256"]
        or src["board_generated_at"] != meta["producer_issued_utc"]
        or not instant(src["completed_at"]) <= instant(receipt["checked_utc"])
        <= instant(meta["producer_first_capture"])
        or digest(encode(sorted({(r["event"], r["kickoff"]) for r in team_rows}))) != W15_EVENTS
    ):
        raise ValueError("W15 source board or event clocks disagree")


def verify_producer(root, meta, team_rows):
    # Every reopen is bound to the exact Website commit, original issue, clocks,
    # board blob and source scope already authenticated by the canonical writer.
    rev = sources.immutable_revision(meta["source_board"])
    release = root / "releases" / str(meta["season"]) / f"w{meta['week']:02}" / rev
    recovered = (meta["season"], meta["week"]) == (2026, 15)
    if recovered:
        verify_recovery_source(root, meta, team_rows)
        if not release.exists():
            return
    if not (release / "origin.json").is_file() or not (release / "sources.json").is_file():
        raise ValueError("No canonical frozen producer and manifest at this revision")
    native = json.loads((release / "origin.json").read_bytes())
    source = json.loads((release / "sources.json").read_bytes())
    matches = [r for r in source["files"] if r["path"] == sources.BOARD_PATH]
    if (
        len(matches) != 1
        or source["source_repository"] != sources.REPO
        or source["revision"] != rev
        or (native["season"], native["week"], native["revision"]) != (meta["season"], meta["week"], rev)
        or (native["issued_at"], native["board_blob"]) != (meta["producer_issued_utc"], meta["board_blob"])
        or (
            native["first_captured_at"] != meta["producer_first_capture"]
            and not (recovered and instant(native["first_captured_at"]) > instant(meta["producer_first_capture"]))
        )
        or (matches[0]["sha256"], matches[0]["git_blob"]) != (meta["board_sha256"], meta["board_blob"])
    ):
        raise ValueError("Original Website board, source identity or origin clocks disagree")
    origins = {(str(r[0]), instant(r[4])) for r in native["points"]}
    frozen = {(r["event"], instant(r["kickoff"])) for r in team_rows}
    if not origins or not origins <= frozen:
        raise ValueError("Frozen game kickoff differs from canonical producer")
    # An official schedule game without a numerical Website player is possible.
    # Its paired club/ESPN/official game ID was independently verified at issue.


def validate_issue(root, raw, *, expected_week=None, allow_fixture=False):
    if set(raw) != {*FILES.values(), "manifest.json"}:
        raise ValueError("Incomplete or unexpected weekly packet")
    issue = {k: json.loads(raw[v]) for k, v in FILES.items()}
    m = json.loads(raw["manifest.json"])
    if any(raw[f] != encode(issue[k]) for k, f in FILES.items()) or raw["manifest.json"] != encode(m):
        raise ValueError("Noncanonical immutable weekly packet")
    season, week = m["season"], m["week"]
    folder(season, week)
    if (expected_week is not None and expected_week != (season, week)) or m[
        "schema"
    ] != "weekly-play-research-v1":
        raise ValueError("Wrong issue horizon or schema")
    if m["authority"] != "OPERATIONAL" and not (allow_fixture and m["authority"] == "TEST_ONLY"):
        raise ValueError("Test fixtures are ineligible for operational admission")
    if m["authority"] == "OPERATIONAL" and m["latest_qualified_prior_week"] != week - 1:
        raise ValueError("No authenticated immediately prior week")
    if m["target_rules"] != {"expected_passer_rating": RATING_EXACT_V2}:
        raise ValueError("Unbound statistical target revision")
    requested = (f"{season}-w{week:02}", m["source_board"], m["issued_utc"])
    if (
        m["origin_id"] != digest(encode(requested))
        or m["registrations"] != specs(root)
        or set(m["asset_revisions"]) != ASSETS
        or not re.fullmatch(r"[0-9a-f]{40}", m["source_board"])
    ):
        raise ValueError("Incorrect issue, experiment or data-source binding")
    hashes = {f: digest(raw[f]) for f in FILES.values()}
    if hashes != m["packet_sha256"]:
        raise ValueError("Frozen payload has changed")
    t, c, a = issue["team_player"], issue["chart"], issue["allocation"]
    cutoff = instant(m["issued_utc"])
    deadline = instant(m["expected_first_kickoff"])
    expected_hash = {k: s["sha256"] for k, s in m["asset_revisions"].items()}
    if (
        (t["version"], c["version"], a["version"])
        != (
            "play-distribution-period-v1",
            "play-distribution-ftn-ordinary-v2",
            "coherent-opportunity-allocation-v1",
        )
        or c["chart_sha256"] != expected_hash[src.CHART]
        or a["feature_source_sha256"] != expected_hash
        or not re.fullmatch(r"[0-9a-f]{64}", m["board_sha256"])
        or not re.fullmatch(r"[0-9a-f]{40}", m["board_blob"])
        or not instant(m["producer_issued_utc"])
        <= instant(m["producer_first_capture"])
        <= instant(m["producer_checked_utc"])
        <= cutoff
        or cutoff >= deadline
        or cutoff != instant(m["cutoff_utc"])
        or instant(m["producer_first_capture"]) > cutoff
        or instant(m["producer_issued_utc"]) > cutoff
        or any(
            instant(v["updated_at"]) > instant(v["observed_at"]) or instant(v["observed_at"]) > cutoff
            for v in m["asset_revisions"].values()
        )
        or t["source_board"] != m["source_board"]
        or t["feature_source_sha256"] != expected_hash
        or t["source_week_end"] != week - 1
        or t["issued_utc"] != m["issued_utc"]
        or c["parent_sha256"] != hashes[FILES["team_player"]]
        or a["parent_sha256"] != hashes[FILES["team_player"]]
        or a["registration_sha256"] != m["registrations"]["allocation"]
    ):
        raise ValueError("Forecast availability, parent issue or statistical clocks conflict")
    for k, s in m["asset_revisions"].items():
        ref = src.REVISIONS[k] if k == "play_stats_2026.rds" else src.LOCK[k]
        if (
            s["url"] != ref["url"]
            or not re.fullmatch("[0-9a-f]{64}", s["sha256"])
            or type(s["asset_id"]) is not int
            or s["asset_id"] < 1
            or type(s["bytes"]) is not int
            or s["bytes"] < 1
        ):
            raise ValueError("Unqualified weekly upstream source")
    for document in (t, c, a):
        if (
            (document["season"], document["week"]) != (season, week)
            or instant(document["issued_utc"]) < cutoff
            or instant(document["issued_utc"]) >= deadline
            or document["issued_utc"] != document["cutoff_utc"]
        ):
            raise ValueError("Mismatched weekly target clocks")
    starts = {r["event"]: r["kickoff"] for r in t["team_forecasts"]}
    if not starts or min(map(instant, starts.values())) != deadline:
        raise ValueError("Wrong first game deadline")
    if any(
        starts.get(r["event"]) != r["kickoff"]
        for r in (*t["team_forecasts"], *c["team_forecasts"], *a["groups"])
    ):
        raise ValueError("Kickoff differs across products")
    team_rows = t["team_forecasts"] + c["team_forecasts"]
    rowids = [(r["event"], r["team"], r["category"]) for r in team_rows]
    if m["authority"] == "OPERATIONAL":
        verify_producer(root, m, team_rows)
    if len(rowids) != len(set(rowids)):
        raise ValueError("Duplicate frozen team target")
    for r in team_rows:
        law = r["empirical_mass"]
        if bool(law) != (r["point"] is not None):
            raise ValueError("Missing or unsupported empirical forecast")
        if law:
            from .play_distribution import summarize

            if any(weight <= 0 for _, weight in law) or abs(sum(w for _, w in law) - 1) > 1e-10:
                raise ValueError("Invalid empirical law")
            summary = summarize(law)
            if abs(summary["point"] - r["point"]) > 1e-8 or (summary["p10"], summary["p90"]) != (
                r["p10"],
                r["p90"],
            ):
                raise ValueError("Original point and frozen law disagree")
    if len(starts) * 2 != len(t["sampling_support"]) or m["team_sides"] != len(t["sampling_support"]):
        raise ValueError("Incomplete team side identities")
    allocation_groups = {(r["event"], r["team"], r["category"]) for r in a["groups"]}
    if (
        len(allocation_groups) != len(a["groups"])
        or len(allocation_groups) != len(t["sampling_support"]) * 3
    ):
        raise ValueError("Duplicate or missing allocation budget")
    for g in a["groups"]:
        members = [r["player_id"] for r in g["members"]]
        if (
            len(members) != len(set(members))
            or members.count("other") != 1
            or abs(sum(r["point"] for r in g["members"]) - g["budget"]["point"]) > 1e-8
        ):
            raise ValueError("Nonconserving weekly allocation")
    ids = [(r["event"], r["player_id"]) for r in t["player_forecasts"]]
    if len(ids) != len(set(ids)) or {r["event"] for r in t["player_forecasts"]} - set(starts):
        raise ValueError("Ambiguous frozen player identity")
    if (
        len(ids) != m["eligible_players"]
        or sum(bool(r["forecasts"]) for r in t["player_forecasts"]) != m["supported_players"]
    ):
        raise ValueError("Frozen eligible/support population changed")
    for r in t["player_forecasts"]:
        if (
            len(r["sample"]) != len(set(r["sample"]))
            or len(r["sample"]) != r["prior_games"]
            or (bool(r["forecasts"]) != (r["prior_games"] >= 3))
        ):
            raise ValueError("Invalid player-game source support")
    for sample in t["sampling_support"].values():
        if abs(sum(w for _, w in sample) - 1) > 1e-9 or any(
            int(g.split("_")[1]) >= week or g.split("_")[0] != str(season) or w <= 0 for g, w in sample
        ):
            raise ValueError("Unqualified historical team sample")
    if any(
        g.split("_")[0] != str(season) or int(g.split("_")[1]) >= week
        for r in t["player_forecasts"]
        for g in r["sample"]
    ):
        raise ValueError("Unqualified historical player sample")
    from .play_grade_integrity import targets

    expected = targets(t, c, a)
    if len(expected) != m["supported_grade_components"]:
        raise ValueError("Frozen weekly target count differs")
    issue["meta"] = m
    issue["hashes"] = hashes
    return issue


def local_issue(root, rel):
    raw = {f: (root / rel / f).read_bytes() for f in (*FILES.values(), "manifest.json")}
    return validate_issue(root, raw, expected_week=(int(rel.parent.name), int(rel.name[1:])))


def fetch_json(path):
    return json.loads(sources.read_url(API + path))


def uploaded_metadata(artifact_id):
    """Retry visibility of the exact just-uploaded ID only, never the issue itself."""
    target = int(artifact_id)
    for wait in (1, 2, 4, 8, None):
        try:
            ref = fetch_json(f"/actions/artifacts/{target}")
        except HTTPError as exc:
            if exc.code != 404 or wait is None:
                raise
            time.sleep(wait)
            continue
        if ref["id"] != target:
            raise ValueError("Unexpected weekly upload ID")
        return ref


def artifacts(season, week, fetch=None):
    fetch = fetch or fetch_json
    result = []
    for page in range(1, 101):
        data = fetch(f"/actions/artifacts?name={name(season, week)}&per_page=100&page={page}")
        result.extend(data["artifacts"])
        if len(result) >= data["total_count"]:
            break
    else:
        raise ValueError("Incomplete weekly receipt history")
    return sorted(result, key=lambda a: (instant(a["created_at"]), a["id"]))


def witness_archive(root, ref, season, week, *, fetch=None, read=None):
    fetch = fetch or fetch_json
    read = read or sources.read_url
    if ref["expired"]:
        raise ValueError("First weekly artifact expired before its contents could be bound")
    if ref["name"] != name(season, week) or not re.fullmatch("sha256:[0-9a-f]{64}", ref["digest"]):
        raise ValueError("Unexpected external weekly artifact")
    rid = ref["workflow_run"]["id"]
    run = fetch(f"/actions/runs/{rid}")
    if (
        run["repository"]["full_name"] != REPO
        or run["head_branch"] != "main"
        or run["path"] != ".github/workflows/research.yml"
        or run["event"] not in ("workflow_dispatch", "schedule")
        or run["id"] != rid
    ):
        raise ValueError("Weekly receipt comes from an unauthorized producer")
    url = f"{API}/actions/artifacts/{int(ref['id'])}/zip"
    archive = read(url)
    if "sha256:" + digest(archive) != ref["digest"] or len(archive) != ref["size_in_bytes"]:
        raise ValueError("Independent weekly artifact archive differs")
    with ZipFile(BytesIO(archive)) as z:
        files = z.infolist()
        if (
            len(files) != 4
            or {m.filename for m in files} != {*FILES.values(), "manifest.json"}
            or sum(m.file_size for m in files) > 30_000_000
        ):
            raise ValueError("Unexpected research packet archive members")
        raw = {f.filename: z.read(f) for f in files}
    issue = validate_issue(root, raw, expected_week=(season, week))
    m = issue["meta"]
    finished = instant(ref["updated_at"])
    if not (
        instant(run["created_at"]) <= instant(m["issued_utc"]) <= instant(ref["created_at"]) <= finished
    ):
        raise ValueError("Issue and GitHub artifact chronology disagree")
    clocks = [instant(issue[k]["issued_utc"]) for k in FILES]
    if any(v > instant(ref["created_at"]) for v in clocks):
        raise ValueError("Artifact predates a forecast contained in it")
    proof = dict(
        schema="weekly-github-artifact-witness-v1",
        manifest_sha256=digest(raw["manifest.json"]),
        archive_sha256=digest(archive),
        archive_bytes=len(archive),
        artifact_id=ref["id"],
        artifact_name=ref["name"],
        artifact_created_at=ref["created_at"],
        artifact_updated_at=ref["updated_at"],
        run_id=rid,
        run_url=run["html_url"],
        event=run["event"],
        branch=run["head_branch"],
        head_sha=run["head_sha"],
        archive_url=url,
        state="PREGAME" if finished < instant(m["expected_first_kickoff"]) else "LATE",
    )
    check_recovery_proof(m, proof)
    return raw, proof


def persist(root, season, week, raw, proof):
    rel = folder(season, week)
    packet = validate_issue(root, raw, expected_week=(season, week))
    check_recovery_proof(packet["meta"], proof)
    for f, data in raw.items():
        sources.immutable_write(root / rel / f, data)
    sources.immutable_write(root / rel / "witness.json", encode(proof))


def admitted(root, rel, issue):
    if selection_git.git(root, "rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ValueError("Complete Git history is required to authenticate first weekly availability")
    w = root / rel / "witness.json"
    if not w.is_file():
        raise ValueError("Weekly issue lacks its independent GitHub artifact receipt")
    p = json.loads(w.read_bytes())
    m = issue["meta"]
    check_recovery_proof(m, p)
    if (
        p["schema"] != "weekly-github-artifact-witness-v1"
        or type(p["artifact_id"]) is not int
        or type(p["run_id"]) is not int
        or not re.fullmatch("[0-9a-f]{40}", p["head_sha"])
        or p["archive_bytes"] < 1
        or instant(p["artifact_created_at"]) > instant(p["artifact_updated_at"])
        or min(
            instant(p["artifact_created_at"]) - instant(issue[k]["issued_utc"]) for k in FILES
        ).total_seconds()
        < 0
        or p["state"]
        != (
            "PREGAME"
            if instant(p["artifact_updated_at"]) < instant(m["expected_first_kickoff"])
            else "LATE"
        )
        or p["manifest_sha256"] != digest(encode(m))
        or p["artifact_name"] != name(m["season"], m["week"])
        or p["run_url"] != f"https://github.com/{REPO}/actions/runs/{p['run_id']}"
        or p["archive_url"] != f"{API}/actions/artifacts/{p['artifact_id']}/zip"
        or p["branch"] != "main"
        or p["event"] not in ("workflow_dispatch", "schedule")
        or not re.fullmatch(r"[0-9a-f]{64}", p["archive_sha256"])
    ):
        raise ValueError("Incorrect stored independent availability evidence")
    first = [
        selection_git.verified_history(root, rel / f)
        for f in (*FILES.values(), "manifest.json", "witness.json")
    ]
    if not all(first):
        return "PENDING_FIRST_GIT"
    if len({r["commit"] for r in first}) != 1:
        raise ValueError("Weekly packet and witness were not persisted together")
    archived = instant(p["artifact_updated_at"])
    committed = instant(first[0]["committed_at"])
    if p["state"] != "PREGAME" or archived >= instant(m["expected_first_kickoff"]):
        return "LATE_PERSISTENCE"
    if committed < archived.replace(microsecond=0):
        raise ValueError("Canonical Git recovery predates independent archive persistence")
    # A later recovery commit can retain an independently frozen pregame issue.
    # Full archive bytes must pass a separate remote readback before grading.
    return "VERIFIED_PREGAME"


def remote_grade_gate(root, rel, issue, now, *, fetch=None, read=None):
    """A later GitHub readback authenticates the first independent archive before grading."""
    first = selection_git.verified_history(root, rel / "manifest.json")
    if not first or admitted(root, rel, issue) != "VERIFIED_PREGAME":
        return "PENDING_OR_LATE_GIT"
    proof = json.loads((root / rel / "witness.json").read_bytes())
    receipt = (
        Path("releases/weekly-play-attestations") / str(issue["meta"]["season"]) / rel.name / "github.json"
    )
    committed = selection_git.verified_history(root, receipt)
    local = json.loads((root / receipt).read_bytes()) if (root / receipt).is_file() else None
    payload = dict(
        schema="weekly-first-independent-readback-v1",
        first_git_commit=first["commit"],
        archive_sha256=proof["archive_sha256"],
        artifact_id=proof["artifact_id"],
        artifact_updated_at=proof["artifact_updated_at"],
        manifest_sha256=proof["manifest_sha256"],
        run_url=proof["run_url"],
    )
    if local and (
        local != {**payload, "readback_utc": local.get("readback_utc")}
        or not instant(first["committed_at"]) <= instant(local["readback_utc"]) <= instant(now)
        or committed
        and (
            committed["commit"] == first["commit"]
            or instant(local["readback_utc"]).replace(microsecond=0) > instant(committed["committed_at"])
        )
    ):
        raise ValueError(
            "First independent weekly archive readback changed, predates the first issue or is from the future"
        )
    fetch = fetch or fetch_json
    try:
        ref = fetch(f"/actions/artifacts/{proof['artifact_id']}")
    except HTTPError as error:
        if error.code not in (404, 410):
            raise
        ref = None
    if ref is None or ref["expired"]:
        return "VERIFIED_PREGAME" if committed and local else "EXTERNAL_ARCHIVE_UNAVAILABLE"
    if (
        ref["id"] != proof["artifact_id"]
        or ref["name"] != proof["artifact_name"]
        or ref["digest"] != "sha256:" + proof["archive_sha256"]
        or ref["size_in_bytes"] != proof["archive_bytes"]
        or ref["updated_at"] != proof["artifact_updated_at"]
        or ref["created_at"] != proof["artifact_created_at"]
        or ref["workflow_run"]["id"] != proof["run_id"]
    ):
        raise ValueError("Independent server artifact metadata conflicts with the frozen weekly receipt")
    if not committed:
        origin = issue["meta"]
        raw, remote = witness_archive(
            root, ref, origin["season"], origin["week"], fetch=fetch, read=read or sources.read_url
        )
        if raw != bodies(issue) or remote != proof:
            raise ValueError("Remote weekly archive differs from the complete immutable origin")
        if instant(now) < max(instant(first["committed_at"]), instant(proof["artifact_updated_at"])):
            raise ValueError("Weekly readback predates external persistence")
        sources.immutable_write(root / receipt, encode(local or dict(payload, readback_utc=now)))
    return "VERIFIED_PREGAME"


def all_issues(root):
    changed = selection_git.git(
        root,
        "log",
        "--full-history",
        "--no-renames",
        "--diff-filter=DMT",
        "--format=",
        "--name-only",
        "--",
        str(FOLDER),
    )
    if changed.strip():
        raise ValueError("A previously committed weekly issue was changed or removed")
    tracked = selection_git.git(root, "ls-tree", "-r", "HEAD", "--", str(FOLDER)).decode().splitlines()
    for entry in tracked:
        obj, rel = entry.split("\t")
        path = root / rel
        if not path.is_file() or sources.git_blob(path.read_bytes()) != obj.split()[2]:
            raise ValueError("Working copy conflicts with an immutable weekly issue")
    return [p.parent.relative_to(root) for p in sorted((root / FOLDER).glob("*/*/manifest.json"))]
