"""Reconcile final game credits before grading frozen team periods, player periods and derived targets."""

from pathlib import Path
from tempfile import TemporaryDirectory
import json
from . import sources, tactical_inputs as src, opportunity_allocation
from .external_store import records
from .period_stats import build, RATING_EXACT_V2, rating_exact_v2
from .play_distribution import game_vectors
from .tactical_credits import Ledger
from .tactical_ranks import position_games
from .statistical_grades import event_status
from .chart_amendment import FLAGS, REL
from .evaluate import instant


def acquire(name, cache, *, template=None):
    template = template or name
    if template == "play_stats_2026.rds":
        repo = "nflverse/nflverse-pbp"
        url = src.REVISIONS[template]["url"]
    else:
        repo = "nflverse/nflverse-data"
        url = src.LOCK[template]["url"]
    if name != template:
        from re import fullmatch, escape

        if not fullmatch(escape(template).replace("2026", r"20[0-9]{2}"), name):
            raise ValueError("Unsupported seasonal asset identity")
        url = url.removesuffix(template) + name
    tag = url.split("/download/")[1].split("/")[0]
    meta = json.loads(sources.read_url(f"https://api.github.com/repos/{repo}/releases/tags/{tag}"))
    (item,) = [r for r in meta["assets"] if r["name"] == name]
    if (
        meta["tag_name"] != tag
        or item["browser_download_url"] != url
        or item["state"] != "uploaded"
        or not item["digest"].startswith("sha256:")
    ):
        raise ValueError("Inconsistent outcome source catalog")
    spec = dict(
        url=url,
        updated_at=item["updated_at"],
        asset_id=item["id"],
        sha256=item["digest"][7:],
        bytes=item["size"],
    )
    from re import fullmatch as matches
    if not matches("[0-9a-f]{64}", spec["sha256"]) or type(item["id"]) is not int or item["id"] <= 0:
        raise ValueError("Invalid catalog identity")
    p = cache / spec["sha256"] / name
    if not p.exists():
        body = sources.read_url(url)
        try:
            src.check(body, spec)
        except ValueError:
            # A mutable release filename can race the asset catalog. Retain the
            # exact catalog selection and the original cache identity or fail.
            from .s77_owner_refresh import fetch
            fixed = f"https://api.github.com/repos/{repo}/releases/assets/{item['id']}"
            if item.get("url") != fixed or not 0 < item["size"] <= 64 * 1024 * 1024:
                raise ValueError(f"Unbound asset endpoint for {name}")
            print(f"Release digest mismatch for {name} at {spec['updated_at']}. "
                  f"Checking only catalog asset {item['id']} against {spec['sha256']}.")
            body, _ = fetch(fixed, maximum=spec["bytes"], accept="application/octet-stream")
            src.check(body, spec)
        sources.immutable_write(p, body)
    src.check(p.read_bytes(), spec)
    return spec, p


def load_amendment(root, original_sha):
    from .selection_git import verified_history

    witness = Path("docs/receipts/play-distribution-2026-w13-ftn-correction.json")
    first = verified_history(root, witness)
    anchor = json.loads((root / witness).read_bytes())
    raw = (root / REL).read_bytes()
    packet = json.loads(raw)
    if (
        not first
        or first["commit"] != "8b0589ee442bb1a5448af6788f2134fa4bc4b6a1"
        or (src.digest(raw), len(raw), packet["issued_utc"], packet["cutoff_utc"], packet["parent_sha256"])
        != (anchor["sha256"], anchor["bytes"], anchor["issued_utc"], anchor["cutoff_utc"], original_sha)
        or instant(first["committed_at"]) >= min(instant(r["kickoff"]) for r in packet["team_forecasts"])
    ):
        raise ValueError("Amendment differs from its pregame Git witness")
    return packet


def exact_grades(packet, amendment, vectors, players):
    games = {(r["event"], r["team"]): r["v"] for r in vectors}
    actual = {(r["event"], r["team"], r["gsis_id"]): r for r in players}
    index = {(r["event"], r["team"]): r["nflverse_game"] for r in packet["team_forecasts"]}
    if len(games) != len(vectors) or len(actual) != len(players):
        raise ValueError("Duplicated detailed team or player actual identity")
    out = []

    def record(r, k, p, y, model, **rest):
        if p is None or y is None:
            return
        out.append(
            dict(
                event=r["event"],
                team=r["team"],
                opponent=r["opponent"],
                category=k,
                point=p,
                actual=y,
                error=p - y,
                model=model,
                **rest,
            )
        )

    for doc in (packet, amendment):
        for r in doc["team_forecasts"]:
            k = r["category"]
            if doc is packet and k in FLAGS:
                continue
            vals = games.get((r["nflverse_game"], r["team"]), {})
            record(r, k, r["point"], vals.get(k), doc["version"])
    for r in packet["player_forecasts"]:
        a = actual.get((index[r["event"], r["team"]], r["team"], r["gsis"]))
        if not a or (a.get("position") is not None and a["position"] != r["position"]):
            continue
        for k, p in r["forecasts"].items():
            cat, _, period = k.partition(".")
            y = None
            rule = {}
            if period:
                y = a["periods"].get(period, {}).get(cat)
            elif k == "halves_100_joint":
                if a["halves_100"] is not None:
                    for i, prob in enumerate(p):
                        record(
                            r,
                            k + "." + str(i),
                            prob,
                            int(a["halves_100"] == i),
                            packet["version"],
                            player_id=r["player_id"],
                            position=r["position"],
                            player=r["player"],
                        )
                continue
            elif k in ("h1_ge100", "h2_ge100", "both_ge100") and a["halves_100"] is not None:
                y = (
                    int(a["halves_100"] == 2)
                    if k == "both_ge100"
                    else int(a["periods"][k[:2].upper()]["pass_yd"] >= 100)
                )
            elif k == "expected_passer_rating":
                full = a["periods"].get("FULL", {})
                values = [full.get(c) for c in ("pass_cmp", "pass_att", "pass_yd", "pass_td", "pass_int")]
                y = rating_exact_v2(*values) if all(v is not None for v in values) else None
                rule = dict(
                    outcome_rule=RATING_EXACT_V2,
                    rating_components=values,
                    retained_rating_v1=a["passer_rating"],
                )
            elif k == "first_five_mean_given_five":
                y = a["first_five_qualified"]
            elif k == "p_five_given_appearance":
                y = int(a["first_five_count"] == 5)
            elif k == "longest_given_qualifying_play":
                y = a[
                    {
                        "QB": "longest_completion",
                        "RB": "longest_rush",
                        "TE": "longest_reception",
                        "WR": "longest_reception",
                    }[a["position"]]
                ]
                p = p["point"] if isinstance(p, dict) else p
            record(
                r,
                k,
                p,
                y,
                packet["version"],
                player_id=r["player_id"],
                position=r["position"],
                player=r["player"],
                **rule,
            )
    return out


def collect(
    root, packet, batches, cache, *, acquired=None, amended=None, allocated=None, on_qualified=None
):
    # Source tables come from independent release assets. A partial publishing cycle cannot certify missing plays.
    names = (
        src.PLAY,
        src.PLAYER,
        src.TEAM,
        src.SNAP,
        src.ROLE,
        src.CHART,
        src.SCHEDULE,
        "players.csv.gz",
        "play_stats_2026.rds",
    )
    cached = dict(acquired or {})
    refs = {}
    paths = {}
    for n in names:
        refs[n], paths[n] = cached[n] if n in cached else acquire(n, cache)
    stat_time = min(
        (
            refs[n]["updated_at"]
            for n in (src.PLAY, src.PLAYER, src.TEAM, src.SNAP, src.SCHEDULE, "play_stats_2026.rds")
        ),
        key=instant,
    )
    finals = {}
    season, week = packet.get("season", 2026), packet.get("week", 13)

    def final(case, stamp):
        if (season, week) == (2026, 13):
            return event_status(case, batches, stamp)
        return event_status(case, batches, stamp, season=season, week=week)

    for r in packet["team_forecasts"]:
        g = r["nflverse_game"]
        if g in finals:
            continue
        case = dict(espn=r["event"], game=g, team=r["team"], opponent=r["opponent"], kickoff=r["kickoff"])
        if final(case, stat_time) == "Qualified final":
            finals[g] = case
    if not finals:
        return [], refs

    def rows(_path, name):
        with records(paths[name], src.LOCK[name]) as rd:
            yield from rd

    # The latest weekly release can contain only part of a newly finished game.
    # Wait for all regulation quarters and a terminal marker, then reconcile every
    # credited source play ID and both official team boxes before admitting details.
    coverage = {}
    for r in rows(None, src.PLAY):
        g = r["game_id"]
        if g not in finals:
            continue
        c = coverage.setdefault(g, dict(plays=set(), quarters=set(), end=False))
        pid = int(r["play_id"])
        if pid in c["plays"]:
            raise ValueError("Duplicate final play identity")
        c["plays"].add(pid)
        c["quarters"].add(int(r["qtr"]))
        c["end"] |= r.get("game_end") == "1" or r.get("desc", "").strip().upper() == "END GAME"
    ready = {g for g, c in coverage.items() if c["end"] and {1, 2, 3, 4} <= c["quarters"]}
    if not ready:
        return [], refs
    with TemporaryDirectory(dir=cache) as name:
        import os

        folder = Path(name)
        os.link(paths["play_stats_2026.rds"], folder / "play_stats_2026.rds")

        def make_ledger(events):
            return Ledger(
                folder,
                folder / "play_stats_2026.rds",
                read=rows,
                event_ids=events,
                credit_spec=refs["play_stats_2026.rds"],
            )

        ledger = make_ledger(ready)
        missing = {g for g, pid in ledger.full_credit_keys if pid not in coverage[g]["plays"]}
        invalid = {g for (g, _t, _cat), ok in ledger.valid.items() if not ok}
        qualified = {
            g
            for g in ledger.games
            if g not in missing | invalid and sum(event == g for event, _ in ledger.team_box) == 2
        }
        if not qualified:
            return [], refs
        if qualified != set(ledger.games):
            ledger = make_ledger(qualified)
        groups, _ = position_games(ledger)
        receipt = build(folder, folder, folder, ledger=ledger, read=rows, group_rows=groups)
        if receipt["exceptions"]:
            return [], refs

        def get(name):
            return json.loads((folder / (name + ".json")).read_bytes())

        if on_qualified is not None:
            on_qualified(qualified, get("period_player_games"), get("period_team_games"), refs)
        vectors = game_vectors(get("period_team_games"), get("period_position_games"), ordinary_chart=True)
        if amended is None:
            from .play_grade import ORIGIN

            amended = load_amendment(root, src.digest((root / ORIGIN).read_bytes()))
        if allocated is None:
            allocated = opportunity_allocation.load(root)
        results = exact_grades(packet, amended, vectors, get("period_player_games"))
        results.extend(
            opportunity_allocation.grade(allocated, get("period_team_games"), get("period_credit_plays"))
        )
        esp = {c["espn"]: c for c in finals.values()}
        return [
            r
            for r in results
            if r["category"] not in FLAGS
            or final(esp[r["event"]], refs[src.CHART]["updated_at"]) == "Qualified final"
        ], refs
