"""Retain private, reproducible PrizePicks-labeled producer rows under the existing writer."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

from .s81a_capture import ROOT, canonical, encode, storage, timestamp, venue_name
from .sources import BOARD_PATH, git_blob, immutable_write


def capture(body, coverage, path, owner=None):
    if (
        sha256(body).hexdigest() != coverage["board_sha256"]
        or git_blob(body) != coverage["board_blob"]
    ):
        raise ValueError("Source bytes changed")
    board = json.loads(body)
    if (board["season"], board["week"], board["generated_at"]) != (
        coverage["season"],
        coverage["week"],
        coverage["board_generated_at"],
    ):
        raise ValueError("Changed board week or generation clock")
    now = timestamp(coverage["inspected_at"])
    if now < timestamp(board["generated_at"]):
        raise ValueError("Source from the future")
    games = {str(row["id"]): row for row in board["games"]}
    if len(games) != len(board["games"]):
        raise ValueError("Duplicate game identities")
    rows = []
    for player in board["players"]:
        for prop in player["props"]:
            if (
                prop.get("line") is None
                or venue_name(prop.get("line_from"), prop.get("source")) != "PrizePicks"
            ):
                continue
            game = games[str(player["game_id"])]
            if (
                {player["team"], player["opp"]} != {game["away"], game["home"]}
                or not player.get("id")
                or not prop.get("key")
            ):
                raise ValueError("Unbound player, team, game or target")
            rows.append(
                dict(
                    player=player["id"],
                    espn_id=player.get("espn_id"),
                    position=player.get("pos"),
                    team=player["team"],
                    opponent=player["opp"],
                    event=game["id"],
                    kickoff=game["kickoff"],
                    target=prop["key"],
                    native_offer=prop.get("prizepicks_id"),
                    source_line=prop["line"],
                    source_reported_period=prop.get("prizepicks_period"),
                    source_reported_sides=prop.get("prizepicks_sides"),
                    source_reported_variant=prop.get("prizepicks_tier"),
                    source_quote_at=prop.get("prizepicks_observed_at"),
                    source_row_sha256=sha256(encode(prop)).hexdigest(),
                    pregame=now < timestamp(game["kickoff"]),
                )
            )
    rows.sort(key=encode)
    if len(rows) != sum(coverage["explicit_prizepicks_candidates"].values()):
        raise ValueError("Independent coverage census mismatch")
    states = Counter("pregame" if r["pregame"] else "elapsed" for r in rows)
    summary = dict(
        schema="s82-persistent-board-source/1",
        season=board["season"],
        week=board["week"],
        source_revision=coverage["origin"],
        source_path=BOARD_PATH,
        board_blob=coverage["board_blob"],
        board_sha256=coverage["board_sha256"],
        generated_at=board["generated_at"],
        source_labeled_rows=len(rows),
        pregame=states["pregame"],
        elapsed=states["elapsed"],
        private_projection_sha256=sha256(encode(rows)).hexdigest(),
        venue_qualified=0,
        status="Requires source-specific side, period, action and clock qualification"
        if rows
        else "No explicitly labeled PrizePicks row",
    )
    signature = sha256(encode(summary)).hexdigest()
    dest = path / coverage["origin"] / (signature + ".json")
    if dest.is_file():
        first = json.loads(dest.read_bytes())
        if {k: v for k, v in first.items() if k != "first_readback"} != summary:
            raise ValueError("Conflicting prior board observation")
        if timestamp(first["first_readback"]) > now:
            raise ValueError("Backdated or out-of-order source observation")
    else:
        first = dict(summary, first_readback=coverage["inspected_at"])
        immutable_write(dest, encode(first))
    if owner:
        folder = storage(owner) / coverage["origin"] / signature
        immutable_write(folder / "original-board.json", body)
        immutable_write(folder / "private-rows.json", encode(rows))
        immutable_write(folder / "observation.json", encode(first))
    return first


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--owner", type=Path)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument(
        "--observed-at", help="Replay an existing first-observation receipt"
    )
    opts = parser.parse_args()
    when = opts.observed_at or datetime.now(timezone.utc).isoformat()
    coverage = canonical(opts.cache, opts.root, when)
    # Replays must use the actual persisted observation, never a caller-selected earlier issue clock.
    if opts.observed_at:
        released = opts.root / "releases/section81a/venue-coverage" / coverage["origin"]
        if not any(
            json.loads(p.read_bytes()) == coverage for p in released.glob("*.json")
        ):
            raise ValueError(
                "First-observation replay lacks an immutable source receipt"
            )
    source = opts.cache / coverage["origin"] / BOARD_PATH
    out = capture(
        source.read_bytes(),
        coverage,
        opts.root / "releases/section82/coverage",
        opts.owner,
    )
    print(out["source_revision"], out["source_labeled_rows"], out["status"])


if __name__ == "__main__":
    main()
