"""Independent comparison of published individual observations, season totals and competition ranks."""

from collections import Counter, defaultdict
import json


def validate_fields(row, expected):
    for col, value in expected.items():
        if isinstance(value, float):
            value = round(value, 8)
        if row.get(col) != value:
            label = tuple(
                row.get(k) for k in ("season", "week", "event", "team", "gsis_id", "threshold", "side")
            )
            raise ValueError(f"Official/public {col} differs for {label}")


def check_players(public, index, season, rushes, catches):
    checked = Counter()
    for ds in (d for d in index["datasets"] if d["id"].endswith("_players")):
        name = ds["id"]
        pooled = defaultdict(list)
        current = [p for p in ds["partitions"] if p["season"] == season]
        for part in sorted(current, key=lambda p: (p["week"] == 0, p["week"], p["path"])):
            for row in json.loads((public / part["path"]).read_bytes()):
                key = (row["gsis_id"], row["position"], row.get("threshold"))
                if row["week"]:
                    if not row["known_games"]:
                        checked[name + "_unqualified"] += 1
                        continue
                    game = (row["event"], row["team"], row["gsis_id"])
                    records = sorted((rushes if name == "rush_five_players" else catches).get(game, []))
                    pooled[key].append([y for _, _, y in records])
                    if name == "rush_five_players":
                        validate_fields(
                            row,
                            dict(
                                ordered_play_ids=", ".join(str(p) for _, p, _ in records[:5]),
                                ordered_yards=", ".join(str(y) for _, _, y in records[:5]),
                            ),
                        )
                    elif name == "reception_long_players":
                        best = max((y for _, _, y in records), default=None)
                        ids = [str(p) for _, p, y in records if y == best]
                        validate_fields(row, dict(tied_longest_play_ids=", ".join(ids) if ids else None))
                    cases = [pooled[key][-1]]
                else:
                    cases = pooled.get(key, [])
                validate_fields(row, {"known_games": len(cases)})
                if not cases:
                    continue
                if name == "rush_five_players":
                    done = [sum(g[:5]) for g in cases if len(g) >= 5]
                    partial = [sum(g) for g in cases if 0 < len(g) < 5]
                    expect = dict(
                        qualified_yards=sum(done) if done else None,
                        partial_yards=sum(partial) if partial else None,
                        carries=sum(map(len, cases)),
                        reached_five=len(done),
                        partial_appearances=len(partial),
                        zero_carry_appearances=sum(not g for g in cases),
                        mean_qualified_yards=sum(done) / len(done) if done else None,
                        reach_rate=len(done) / len(cases),
                    )
                elif name == "reception_long_players":
                    best = [max(g) for g in cases if g]
                    expect = dict(
                        longest=max(best, default=None),
                        mean_player_longest=sum(best) / len(best) if best else None,
                        receptions=sum(map(len, cases)),
                        zero_reception_appearances=sum(not g for g in cases),
                    )
                else:
                    t = row["threshold"]
                    counts = [sum(y >= t for y in game) for game in cases]
                    n = sum(map(len, cases))
                    expect = dict(
                        receptions=n,
                        qualifying_receptions=sum(counts),
                        hit_appearances=sum(bool(v) for v in counts),
                        hit_games=sum(bool(v) for v in counts),
                        reception_frequency=sum(counts) / n if n else None,
                        game_frequency=sum(bool(v) for v in counts) / len(cases),
                    )
                validate_fields(row, expect)
                checked[name + ("_weekly" if row["week"] else "_season")] += 1
    return dict(checked)


def check_ranks(public, index, season):
    counts = Counter()
    fields = {
        "rush": [
            ("mean_qualified_yards", "rank"),
            ("sequence_yards_per_game", "per_game_rank"),
            ("reach_rate", "reach_rank"),
            ("sequence_yards_per_carry", "per_carry_rank"),
        ],
        "long": [
            ("mean_player_longest", "rank"),
            ("mean_game_longest", "team_max_rank"),
            ("longest", "maximum_rank"),
        ],
        "threshold": [
            ("reception_frequency", "rank"),
            ("game_frequency", "game_rate_rank"),
            ("per_game", "per_game_rank"),
            ("qualifying_receptions", "count_rank"),
        ],
    }
    for d in index["datasets"]:
        if d["id"] == "sequence_coverage":
            continue
        family = next(f for f in fields if f in d["id"])
        groups = defaultdict(list)
        for part in d["partitions"]:
            if part["season"] != season:
                continue
            for row in json.loads((public / part["path"]).read_bytes()):
                groups[tuple(row.get(k) for k in ("week", "side", "position", "threshold"))].append(row)
        for group, rows in groups.items():
            counts["comparability_groups"] += 1
            counts["ranked_rows"] += len(rows)
            for value, rank in fields[family]:
                freq = Counter(r[value] for r in rows if r.get(value) is not None)
                better = 0
                reference = {None: None}
                for v in sorted(freq, reverse=group[1] != "defense"):
                    reference[v] = better + 1
                    better += freq[v]
                for r in rows:
                    validate_fields(r, {rank: reference[r.get(value)]})
                    counts["numeric_ranks" if r.get(value) is not None else "unranked_missing"] += 1
    return dict(counts)
