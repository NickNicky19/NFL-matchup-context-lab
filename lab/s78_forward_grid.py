"""Issue the wide weekly exploratory grid separately from the prespecified confirmation family."""

import argparse
from email.utils import parsedate_to_datetime
import gzip
import io
import json
from pathlib import Path

import numpy as np

from . import s77_windows as history, s78_grid as grid
from . import rs_source, s77_owner_refresh as github
from .evaluate import instant
from .s77_grade import hashed
from .s78_forward import REPORT, now, private, qualify, schedule_view, verified_issue
from .s78_forward_grade import authenticate_documents
from .selection_policy import digest, encoded
from .peer_identity import team
from .sources import immutable_write

REG = REPORT / "forward-grid-registration.json"
REG_SHA = "887aee45a48dd5fcb90ca4743e75ad84ceb5f03cf0144d2e5aadd768efb460b8"
REG_COMMIT = "c6b1f523b8fce21a0f6fd157da00a24f055af007"


def register_check(directory):
    bound = directory / "registration-readback.json"
    if bound.exists():
        stored = json.loads(bound.read_bytes())
        if stored["document_sha256"] != REG_SHA or REG_COMMIT not in stored["url"]:
            raise ValueError("Previous external registration readback has changed")
        return
    raw, receipt = github.get_file(
        "reports/section78/forward-grid-registration.json", REG_COMMIT, github.fetch
    )
    if raw != REG.read_bytes() or hashed(raw) != REG_SHA:
        raise ValueError(
            "Live exploratory grid registration differs from the locked release"
        )
    immutable_write(directory / "registration-readback.json", encoded(receipt))


def write_weekly_input(data, assets, season, week, at, source, owner):
    """Store precisely the earlier completed-game frame, including qualified zero and unknown values."""
    private(owner)
    games = []
    history_rows = []
    events = {g for g, r in data["events"].items() if int(r["week"]) < week}
    with rs_source.records(
        assets[rs_source.src.SCHEDULE][1], rs_source.src.LOCK[rs_source.src.SCHEDULE]
    ) as cal:
        for record in cal:
            g = record["game_id"]
            if g not in events:
                continue
            ko = rs_source.start_utc(record)
            if not ko or instant(ko) >= instant(at):
                raise ValueError("Non-final donor clock")
            games.append(
                dict(
                    season=season,
                    week=int(record["week"]),
                    event=g,
                    kickoff=ko,
                    home=record["home_team"],
                    away=record["away_team"],
                    completed=True,
                )
            )
    if len(games) != len(events):
        raise ValueError("Earlier completed-game census mismatch")
    qualified = {
        (g["event"], g["team"]): g["qualified"]
        for g in data["period_team_games"]
        if g["event"] in events
    }
    for r in data["period_player_games"]:
        if r["event"] not in events:
            continue
        eligible = qualified[r["event"], r["team"]]
        stats = {
            k: r["periods"]["FULL"].get(k) if eligible.get(k) is True else None
            for k in history.CATS[:10]
        }
        stats["rush_rec_yd"] = (
            stats["rush_yd"] + stats["rec_yd"]
            if all(isinstance(stats[k], int) for k in ("rush_yd", "rec_yd"))
            else None
        )
        history_rows.append(
            dict(
                season=season,
                week=r["week"],
                event=r["event"],
                gsis=r["gsis_id"],
                role=r["position"],
                team=r["team"],
                opponent=r["opponent"],
                appearance=r["appearance"],
                snaps=r.get("offense_snaps"),
                stats=stats,
            )
        )
    history_rows.sort(key=lambda r: (r["week"], r["event"], r["team"], r["gsis"]))
    games.sort(key=lambda r: (r["week"], r["event"]))
    for name, rows in (("history", history_rows), ("schedule", games)):
        history.put(owner / (name + ".ndjson.gz"), rows, immutable=True)
    meta = dict(
        official_revision=source["revision"],
        official_assets={k: v["sha256"] for k, v in source["assets"].items()},
        observed_at=at,
        known_source_games=len(source["events"]),
        earlier_completed_games=len(games),
        history_rows=len(history_rows),
        **{
            name: history.digest(owner / (name + ".ndjson.gz"))
            for name in ("history", "schedule")
        },
    )
    immutable_write(owner / "grid-input.json", encoded(meta))
    return meta


def summarize(cases, features):
    decisions = []
    cat = np.array([r["category"] for r in cases])
    for axis, clock in enumerate(grid.CLOCKS):
        for pi, di in grid.designs(clock):
            personal = features["P"][axis, pi, :, 1]
            generic = features["D"][axis, di, :, 1]
            comparable = features["C"][axis, di, :, 1]
            for name in ("ALL", *history.CATS):
                m = np.ones(len(cases), bool) if name == "ALL" else cat == name
                ok = m & np.isfinite(personal)
                decisions.append(
                    dict(
                        clock=clock,
                        player_length=pi,
                        defense_length=di,
                        category=name,
                        eligible=int(m.sum()),
                        player=int(ok.sum()),
                        defense=int(np.sum(m & np.isfinite(generic))),
                        comparable_defense=int(np.sum(m & np.isfinite(comparable))),
                        common_same_role=int(np.sum(ok & np.isfinite(generic))),
                        common_expected_workload=int(
                            np.sum(ok & np.isfinite(comparable))
                        ),
                    )
                )
    return decisions


def weekly_club_identities(rows, games):
    """Align official schedule and play-credit abbreviations with the native offer club IDs."""
    return (
        [dict(r, team=team(r["team"]), opponent=team(r["opponent"])) for r in rows],
        [dict(g, home=team(g["home"]), away=team(g["away"])) for g in games],
    )


def forecast(source, packet, pub, witness, store):
    cases = packet["cases"]
    season, week = packet["season"], packet["week"]
    if (season, week) == (2026, 13):
        bound = json.loads((REPORT / "grid-registration.json").read_bytes())["source"]
        version = {
            "history": bound["history"],
            "schedule": bound["schedule"],
            "observed_at": witness["observed_at"],
            "lineage": "Section 77 locked earlier history and completed schedule; identities retained in Section 78 grid registration",
        }
    else:
        version = json.loads((source / "grid-input.json").read_bytes())
        if (
            pub["source"]["grid_input_sha256"] != digest(version)
            or version["official_revision"] != pub["source"]["canonical_outcome_source"]
        ):
            raise ValueError(
                "Weekly earlier-knowledge projection differs from primary source commitments"
            )
    for key in ("history", "schedule"):
        if history.digest(source / (key + ".ndjson.gz")) != version[key]:
            raise ValueError("Prior-only retained source differs from projection hash")
    rows = list(history.gz_records(source / "history.ndjson.gz"))
    games = list(history.gz_records(source / "schedule.ndjson.gz"))
    rows = [r for r in rows if r["season"] >= season]
    games = [r for r in games if r["season"] >= season]
    if any(r["season"] != season or r["week"] >= week for r in rows + games):
        raise ValueError(
            "Target-week, future or wrong-season inputs entered prospective weekly grid"
        )
    if (season, week) != (2026, 13):
        # The current official calendar says LA while credited participant tables
        # say LAR. Use the same franchise vocabulary as the bound Sleeper cases.
        rows, games = weekly_club_identities(rows, games)
    timeline = history.Timeline(
        history.history_frame(rows), (r | {"completed": True} for r in games)
    )
    features = grid.factors(cases, timeline)
    buf = io.BytesIO()
    np.savez_compressed(buf, **features)
    support = summarize(cases, features)
    file = store / "features.npz"
    immutable_write(file, buf.getvalue())
    return version, support, file


def issue(source, primary, public, witness, outdir, public_path, *, replay=False):
    private(outdir)
    authenticate_documents(public, witness)
    canonical, pp, w = verified_issue(primary, public, witness)
    check = json.loads((outdir / "registration-readback.json").read_bytes())
    if (
        hashed(REG.read_bytes()) != REG_SHA
        or check["document_sha256"] != REG_SHA
        or REG_COMMIT not in check["url"]
    ):
        raise ValueError("Unverified weekly exploratory method registration")
    schedule = json.loads((outdir / "espn-scoreboard.receipt.json").read_bytes())
    if (outdir / "espn-scoreboard.json.gz").exists():
        raw = gzip.decompress((outdir / "espn-scoreboard.json.gz").read_bytes())
        if hashed(raw) != schedule["sha256"] or len(raw) != schedule["bytes"]:
            raise ValueError(
                "Current schedule response body disagrees with the service receipt"
            )
        events = schedule_view(
            json.loads(raw), {str(c["event"]) for c in canonical["cases"]}
        )
        immutable_write(outdir / "schedule-projection.json", encoded(events))
    else:
        if not replay:
            raise ValueError("First issue requires an authenticated live schedule body")
        events = json.loads((outdir / "schedule-projection.json").read_bytes())
    locked = outdir / "packet.json.gz"
    version, support, file = forecast(source, canonical, pp, w, outdir)
    at = (
        json.loads(gzip.decompress(locked.read_bytes()))["issued_at"]
        if locked.exists()
        else now()
    )
    if (
        not instant(w["observed_at"]) <= instant(at)
        or instant(version["observed_at"]) > instant(at)
        or instant(check["read_completed"]) > instant(at)
        or schedule["status"] != 200
        or not instant(schedule["started"])
        <= instant(schedule["observed"])
        <= instant(at)
        or parsedate_to_datetime(schedule["date"]) > instant(at)
        or schedule["url"] != pp["schedule_receipt"]["url"]
    ):
        raise ValueError("Post-cutoff source or wrong independently witnessed issue")
    qualify(
        canonical["cases"], events, schedule["observed"], at, pp["season"], pp["week"]
    )
    # Public support census has categories and count measurements only. All case-level feature arrays stay private.
    support_bytes = gzip.compress(b"".join(encoded(r) for r in support), mtime=0)
    pub_support = public_path.with_name(
        public_path.stem.replace("issue", "support") + ".ndjson.gz"
    )
    ids = [c["offer_id"] for c in canonical["cases"]]
    if digest(ids) != pp["case_identity_sha256"]:
        raise ValueError("Case ordering differs")
    designs = sum(len(grid.designs(clock)) for clock in grid.CLOCKS)
    present = [r for r in support if r["category"] == "ALL"]
    details = dict(
        id="s78-weekly-exploratory-factor-grid-v1",
        season=pp["season"],
        week=pp["week"],
        issued_at=at,
        cohort_first_kickoff=pp["cohort_first_kickoff"],
        registration_commit=REG_COMMIT,
        registration_sha256=REG_SHA,
        underlying_grid_registration_sha256=history.digest(grid.REGISTRATION),
        parent_issue_sha256=digest(pp),
        parent_witness_sha256=history.digest(witness),
        case_identity_sha256=digest(ids),
        earliest_source_cutoffs=version,
        schedule_receipt=schedule,
        schedule_projection_sha256=digest(events),
        features_sha256=history.digest(file),
        support_sha256=hashed(support_bytes),
        clocks=grid.CLOCKS,
        law_fields=grid.LAW_FIELDS,
        window_zero="all earlier",
        clock_widths=list(range(18)),
        designs=designs,
        game_count=pp["games_with_cases"],
        case_count=len(ids),
        athletes=pp["distinct_players"],
    )
    private_body = details | {
        "ordered_offer_ids": ids,
        "recipe": "P and equal-game D (or expected-peer C) point/Over components from factors() combined as their arithmetic mean when both exist. All 459 pairs and category bands retained.",
    }
    public_body = details | dict(
        schema="s78-exploratory-grid-issue/1",
        private_packet_sha256=digest(private_body),
        category_support_rows=len(support),
        common_expected_workload_designs=sum(
            r["common_expected_workload"] > 0 for r in present
        ),
        common_expected_workload_offer_designs=sum(
            r["common_expected_workload"] for r in present
        ),
        unsupported_expected_workload_designs=sum(
            r["common_expected_workload"] == 0 for r in present
        ),
        supported_same_role_designs=sum(r["common_same_role"] > 0 for r in present),
        scope="Exploratory fixed grid. No selection ranking, calibrated confidence, admission or venue outcome.",
    )
    immutable_write(locked, gzip.compress(encoded(private_body), mtime=0))
    immutable_write(pub_support, support_bytes)
    immutable_write(public_path, encoded(public_body))
    return public_body


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("earlier_history", type=Path)
    p.add_argument("primary_private", type=Path)
    p.add_argument("primary_public", type=Path)
    p.add_argument("primary_witness", type=Path)
    p.add_argument("private_grid", type=Path)
    p.add_argument("public_grid", type=Path)
    p.add_argument("--capture", action="store_true")
    p.add_argument("--replay", action="store_true")
    a = p.parse_args()
    if a.capture:
        from .s77_observe import capture

        prior = json.loads(a.primary_public.read_bytes())
        register_check(a.private_grid)
        capture(a.private_grid, "espn-scoreboard", prior["schedule_receipt"]["url"])
    result = issue(
        a.earlier_history,
        a.primary_private,
        a.primary_public,
        a.primary_witness,
        a.private_grid,
        a.public_grid,
        replay=a.replay,
    )
    print(
        json.dumps(
            {
                k: result[k]
                for k in (
                    "issued_at",
                    "designs",
                    "case_count",
                    "common_expected_workload_designs",
                    "common_expected_workload_offer_designs",
                    "features_sha256",
                )
            }
        )
    )
