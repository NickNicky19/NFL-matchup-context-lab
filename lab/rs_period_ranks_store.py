"""Hash-verified storage for the all-team period rankings and multi-season catalog."""

from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from .rs_period_ranks import COLUMNS, SERIES, VERSION
from .rs_period_ranks_roles import packed
from . import rs_period_ranks_players as players

METHOD = (
    "Choose one side, period, season and week. Week 0 uses the season through the latest recorded final. "
    "Positive weeks show only that week's games. Rank 1 is the highest offensive value or the lowest defensive allowance; equal values share rank. "
    "Complete totals require every eligible game-period. Per-game means and pooled rates identify their own matched coverage. "
    "An unplayed overtime has no observation. Game-level positive role appearances do not establish participation during a particular quarter."
)
OPP = (
    "Opponent adjustment is the average observed-minus-expected yardage against that opponent's opposite unit, based on at least three earlier same-season games in that period. "
    "Adjusted efficiency pools yardage residuals relative to prior opponent yards per official attempt. Both are retrospective descriptive estimates."
)


def write(path, body):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and path.read_bytes() == body:
        return
    with NamedTemporaryFile(dir=path.parent, delete=False) as fp:
        tmp = Path(fp.name)
        fp.write(body)
    tmp.replace(path)


def catalog(parts, seasons):
    if not parts or not seasons:
        raise ValueError("No qualified period rank partitions")
    latest = max(seasons.values(), key=lambda r: (r["as_of"] or "", r["season"]))
    datasets = []
    for ds, (pos, cat, opp, title) in (SERIES | players.TARGETS).items():
        partitions = sorted(
            parts[ds], key=lambda p: (-p["season"], p["week"], p["path"])
        )
        if not partitions:
            raise ValueError("Missing target in period rank release")
        desc = (
            "All offensive positions, including official unassigned and lateral credits. "
            if pos == "ALL"
            else f"Restricted to independently qualified {pos} credited production. "
        )
        if cat == "pass_yd":
            desc += "Gross passing yards before sack losses. "
        denominator = f"{'Pass attempts' if opp == 'pass_att' else 'Official carries'} for the identical period and qualified population. Positive offensive role appearances are player-games. "
        player_table = ds in players.TARGETS
        datasets.append(
            dict(
                id=ds,
                title=title + " by period",
                description=players.DESCRIPTION if player_table else desc + METHOD,
                denominator=players.DENOM if player_table else denominator + OPP,
                columns=[
                    dict(key=k, label=v)
                    for k, v in (players.COLUMNS if player_table else COLUMNS).items()
                ],
                rows=sum(p["rows"] for p in partitions),
                partitions=partitions,
                as_of=latest["as_of"],
                source_url=latest["source_url"],
                status="Corrected retrospective official statistics",
            )
        )
    edition = sha256(
        packed([seasons, [(d["id"], d["partitions"]) for d in datasets]])
    ).hexdigest()
    return dict(
        schema_version=1,
        model=VERSION,
        as_of=latest["as_of"],
        revision=edition,
        seasons=seasons,
        datasets=datasets,
    )


def publish_season(data, destination, season, source):
    destination = Path(destination)
    parts = defaultdict(list)
    existing = destination / "index.json"
    if existing.is_file() and set(json.loads(existing.read_bytes())["seasons"]) != {
        str(season)
    }:
        raise ValueError(
            "Build into a single-season staging directory before merging seasons"
        )
    for ds, rows in data.items():
        by = defaultdict(list)
        for r in rows:
            by[r["week"]].append(r)
        for w, group in sorted(by.items()):
            path = f"{ds}/{season}-w{w:02}.json"
            body = packed(group)
            write(destination / path, body)
            parts[ds].append(
                dict(
                    path=path,
                    season=season,
                    week=w,
                    rows=len(group),
                    sha256=sha256(body).hexdigest(),
                )
            )
    index = catalog(parts, {str(season): source})
    write(existing, packed(index))
    return index


def merge_seasons(packs, destination):
    """Replace each supplied season as a unit and keep the other verified season partitions."""
    dst = Path(destination)
    inputs = [Path(p) for p in packs]
    catalogs = {}
    sources = {}
    for folder in inputs:
        index = json.loads((folder / "index.json").read_bytes())
        if index["model"] != VERSION:
            raise ValueError("Incompatible period rank model version")
        for year, edition in index["seasons"].items():
            if year in catalogs:
                raise ValueError("Overlapping season in replacement catalogs")
            catalogs[year] = folder, index
            sources[year] = edition
    if (dst / "index.json").is_file():
        old = json.loads((dst / "index.json").read_bytes())
        if old["model"] != VERSION:
            raise ValueError("Incompatible prior period ranking index")
        for year, edition in old["seasons"].items():
            if year not in catalogs:
                catalogs[year] = dst, old
                sources[year] = edition
    parts = defaultdict(list)
    pending = []
    keys = set()
    for year, (folder, index) in sorted(catalogs.items()):
        for ds in index["datasets"]:
            if ds["id"] not in SERIES and ds["id"] not in players.TARGETS:
                raise ValueError("Unknown period-rank dataset")
            for part in ds["partitions"]:
                if str(part["season"]) != year:
                    continue
                file = part["path"]
                p = Path(file)
                if (
                    p.parent != Path(ds["id"])
                    or p.name != f"{year}-w{part['week']:02}.json"
                    or file in keys
                ):
                    raise ValueError("Invalid period rank partition binding")
                keys.add(file)
                content = (folder / file).read_bytes()
                if sha256(content).hexdigest() != part["sha256"]:
                    raise ValueError(
                        "Period rank partition differs from its source manifest"
                    )
                values = json.loads(content)
                if len(values) != part["rows"] or any(
                    (r["week"], r["season"], r["source_revision"])
                    != (part["week"], part["season"], sources[year]["revision"])
                    for r in values
                ):
                    raise ValueError(
                        "Period partition calendar or row-count binding changed"
                    )
                parts[ds["id"]].append(part)
                pending.append((file, content))
    final = catalog(parts, sources)
    for file, content in pending:
        write(dst / file, content)
    write(dst / "index.json", packed(final))
    return final
