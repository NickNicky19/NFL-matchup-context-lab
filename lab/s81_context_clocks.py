"""Compare pregame personnel flags with contemporaneous literal provider revisions."""
import argparse
from collections import Counter
from datetime import datetime
import gzip
import hashlib
import json
from pathlib import Path

LOCKS = (
    ("6894e30222fd6523c31a4bcc726deadd91375fb3", "37e907a800133ccdb52f3a0794023746aea91eb28bef9dfda257e63f3301c133"),
    ("f6238136ac4ea4c9d5c0e94d8244eba7e4ddbb0f", "d53e6a9ac763bfe3f956aa591222e6daab50abbc529104194d3918bdd1c55527"),
    ("d4b0aa80acc2bf6e18baae929434bf7d23f01707", "cff596b07115998892bf4afd5c562d0223376cdabeb17c13b4d6fefeeeb87ec2"),
)
TARGETS = ("rec", "rec_yd")


def clock(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def encode(value):
    return (json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def minimize(folder):
    boards = []
    locks = json.loads((folder / "board-locks.json").read_bytes())
    if tuple((r["revision"], r["sha256"]) for r in locks) != LOCKS:
        raise ValueError("unexpected source revisions")
    for lock in locks:
        data = gzip.decompress((folder / (lock["revision"] + ".json.gz")).read_bytes())
        if hashlib.sha256(data).hexdigest() != lock["sha256"]:
            raise ValueError("physical board mismatch")
        board = json.loads(data)
        if (board["season"], board["week"]) != (2026, 13) or clock(board["generated_at"]) > clock(lock["git_committed"]):
            raise ValueError("wrong board or inverted availability clock")
        games = {str(g["id"]):g for g in board["games"]}
        rows = []
        for r in board["players"]:
            game = games[str(r["game_id"])]
            if {r["team"], r["opp"]} != {game["home"], game["away"]}:
                raise ValueError("team/opponent identity mismatch")
            proj = (r.get("proj") or {}).get("_presence", {}).get("original_components", {})
            rows.append(dict(identity=[str(r["game_id"]), str(r["id"]), r["team"], r["opp"], r["pos"]],
                             kickoff=game["kickoff"], designation=r["injury"],
                             points={target:proj.get(target) for target in TARGETS}))
        boards.append(dict(source=lock, generated_at=board["generated_at"], players=rows))
    return boards


def compare(before, after):
    cutoff = clock(after["source"]["git_committed"])
    if clock(before["source"]["git_committed"]) >= cutoff:
        raise ValueError("out-of-order revisions")
    def eligible(board):
        result = {}
        for row in board["players"]:
            key = tuple(row["identity"])
            if key in result:
                raise ValueError("duplicate player/game identity")
            if clock(row["kickoff"]) > cutoff:
                result[key] = row
        return result
    a, b = eligible(before), eligible(after)
    common = set(a) & set(b)
    changed = {k for k in common if a[k]["designation"] != b[k]["designation"]}
    teammates = {key[:1]+key[2:3] for key in changed}
    groups = {}
    for key in sorted(common):
        if key[4] not in {"WR", "RB", "TE"}:
            continue
        label = ("own_designation_changed" if key in changed else
                 "teammate_designation_changed" if (key[0],key[2]) in teammates else "no_matched_designation_change")
        for target in TARGETS:
            x,y = a[key]["points"][target], b[key]["points"][target]
            bucket = groups.setdefault(label, {}).setdefault(target, Counter())
            state = ("both_missing" if x is None and y is None else "newly_available" if x is None else
                     "newly_missing" if y is None else "changed" if x != y else "unchanged")
            bucket[state] += 1
    return dict(earlier=before["source"]["revision"], later=after["source"]["revision"],
                still_pregame_games=len({k[0] for k in b}), common=len(common), earlier_only=len(set(a)-set(b)),
                later_only=len(set(b)-set(a)), changed_designations=len(changed),
                unflagged_to_flagged=sum(a[k]["designation"] is None for k in changed),
                flagged_to_unflagged=sum(b[k]["designation"] is None for k in changed),
                changed_flag_to_another=sum(a[k]["designation"] is not None and b[k]["designation"] is not None for k in changed),
                receiving_positions_by_own_or_teammate_change=groups)


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--extract", action="store_true")
    args = parser.parse_args()
    projection = args.folder / "pregame-revisions.json.gz"
    if args.extract:
        projection.write_bytes(gzip.compress(encode(minimize(args.folder)), mtime=0))
    boards = json.loads(gzip.decompress(projection.read_bytes()))
    if tuple((b["source"]["revision"], b["source"]["sha256"]) for b in boards) != LOCKS:
        raise ValueError("unexpected minimized source")
    output = dict(schema="s81-week13-pregame-designation-and-provider-revision/1",
                  projection_sha256=hashlib.sha256(projection.read_bytes()).hexdigest(),
                  sources=[dict(**b["source"], board_generated_at=b["generated_at"], roster_rows=len(b["players"])) for b in boards],
                  transitions=[compare(a,b) for a,b in zip(boards,boards[1:])],
                  scope="Source capture on three retained pregame board editions. Null means unflagged on this board. Counts use immutable player, event, team, opponent and position. Removed or newly listed rows stay separate.",
                  clock_limit="Git and board clocks order the snapshots. They do not date the first availability of a given designation relative to the provider's own row update. No independently timed incremental-news feature or predictive grade qualified.",
                  policy="Continue the canonical Website board capture. Additional fits, issues and production changes: zero.")
    args.output.write_bytes(encode(output))


if __name__ == "__main__":
    main()
