"""Reconcile final game credits before grading frozen team periods, player periods and derived targets."""

from pathlib import Path
from tempfile import TemporaryDirectory
import json
from . import sources, tactical_inputs as src
from .external_store import records
from .period_stats import build
from .play_distribution import game_vectors
from .tactical_credits import Ledger
from .tactical_ranks import position_games
from .statistical_grades import event_status
from .chart_amendment import FLAGS, REL
from .evaluate import instant


def acquire(name, cache):
    if name == "play_stats_2026.rds":
        repo = "nflverse/nflverse-pbp"
        url = src.REVISIONS[name]["url"]
    else:
        repo = "nflverse/nflverse-data"
        url = src.LOCK[name]["url"]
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
    p = cache / spec["sha256"] / name
    if not p.exists():
        sources.immutable_write(p, src.check(sources.read_url(url), spec))
    src.check(p.read_bytes(), spec)
    return spec, p


def exact_grades(packet, amendment, vectors, players):
    games = {(r["event"], r["team"]): r["v"] for r in vectors}
    actual = {(r["event"], r["team"], r["gsis_id"]): r for r in players}
    index = {(r["event"], r["team"]): r["nflverse_game"] for r in packet["team_forecasts"]}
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
        if not a:
            continue
        for k, p in r["forecasts"].items():
            cat, _, period = k.partition(".")
            y = None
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
                y = a["passer_rating"]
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
            )
    return out


def collect(root, packet, batches, cache):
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
    refs = {}
    paths = {}
    for n in names:
        refs[n], paths[n] = acquire(n, cache)
    stat_time = min(
        (
            refs[n]["updated_at"]
            for n in (src.PLAY, src.PLAYER, src.TEAM, src.SNAP, src.SCHEDULE, "play_stats_2026.rds")
        ),
        key=instant,
    )
    finals = {}
    for r in packet["team_forecasts"]:
        g = r["nflverse_game"]
        if g in finals:
            continue
        case = dict(espn=r["event"], game=g, team=r["team"], opponent=r["opponent"], kickoff=r["kickoff"])
        if event_status(case, batches, stat_time) == "Qualified final":
            finals[g] = case
    if not finals:
        return [], refs

    def rows(_path, name):
        with records(paths[name], src.LOCK[name]) as rd:
            yield from rd

    with TemporaryDirectory(dir=cache) as name:
        import os

        folder = Path(name)
        os.link(paths["play_stats_2026.rds"], folder / "play_stats_2026.rds")
        ledger = Ledger(
            folder,
            folder / "play_stats_2026.rds",
            read=rows,
            event_ids=set(finals),
            credit_spec=refs["play_stats_2026.rds"],
        )
        if set(ledger.games) != set(finals) or len(ledger.team_box) != 2 * len(finals):
            return [], refs
        if not all(ledger.valid.values()):
            return [], refs
        groups, _ = position_games(ledger)
        receipt = build(folder, folder, folder, ledger=ledger, read=rows, group_rows=groups)
        if receipt["exceptions"]:
            return [], refs
        get = lambda k: json.loads((folder / (k + ".json")).read_bytes())
        vec = game_vectors(get("period_team_games"), get("period_position_games"), ordinary_chart=True)
        from .selection_git import verified_history

        witness = Path("docs/receipts/play-distribution-2026-w13-ftn-correction.json")
        first = verified_history(root, witness)
        anchor = json.loads((root / witness).read_bytes())
        raw = (root / REL).read_bytes()
        if not first or not first["commit"].startswith("8b0589e") or src.digest(raw) != anchor["sha256"]:
            raise ValueError("Amendment differs from first Git witness")
        amendment = json.loads(raw)
        results = exact_grades(packet, amendment, vec, get("period_player_games"))
        esp = {c["espn"]: c for c in finals.values()}
        return [
            r
            for r in results
            if r["category"] not in FLAGS
            or event_status(esp[r["event"]], batches, refs[src.CHART]["updated_at"]) == "Qualified final"
        ], refs
