"""Independent official statistical labels for the October Over-only source."""

import argparse
from collections import Counter, defaultdict
from decimal import Decimal
import gzip
import json
from pathlib import Path

from .reproduce_rates import team_code
from .s82_prop import dump_rows
from .s82_sources import MARKETS, TRENDS, sha, source_rows
from .selection_policy import encoded

WEEKLY = {
    "pass_yd": "passing_yards",
    "pass_td": "passing_tds",
    "pass_att": "attempts",
    "pass_int": "passing_interceptions",
    "pass_cmp": "completions",
    "rush_yd": "rushing_yards",
    "rush_att": "carries",
    "rec": "receptions",
    "rec_yd": "receiving_yards",
}
LONG = {"longest_rush", "longest_reception", "longest_completion"}


def run(evidence, folder, public):
    paths = {
        "weekly": evidence / "external/stats_player_week_2026.csv.gz",
        "period": evidence / "ranking-supplement/2026/inputs.json.gz",
        "expanded": evidence / "section81a/expanded/credited-games.json.gz",
    }
    prior = json.loads(
        (
            Path(__file__).resolve().parents[1]
            / "reports/section81a/licensed-archive.json"
        ).read_bytes()
    )["canonical_source_sha256"]
    for k in ("period", "weekly"):
        if sha(paths[k]) != prior[paths[k].name]:
            raise ValueError("Unrecognized official stat edition")
    terms = [json.loads(x) for x in gzip.open(folder / "odds-gap-terms.ndjson.gz")]
    active = {(r["event"], r["athlete"]) for r in terms}
    weekly = {}
    for r in source_rows(paths["weekly"]):
        key = r["game_id"], r["player_id"]
        if key in active and r["season_type"] == "REG":
            if key in weekly:
                raise ValueError("Duplicate weekly stat identity")
            weekly[key] = r
    period = {}
    for r in json.loads(gzip.decompress(paths["period"].read_bytes()))[
        "period_player_games"
    ]:
        key = r["event"], r["gsis_id"]
        if key in active:
            if key in period:
                raise ValueError("Duplicate credited identity")
            period[key] = r
    longest = {}
    for r in json.loads(gzip.decompress(paths["expanded"].read_bytes()))["cases"]:
        key = r["event"], r["person"]
        if key in active and r["target"] in LONG:
            fullkey = (*key, r["target"])
            if fullkey in longest:
                raise ValueError("Duplicate expanded target")
            longest[fullkey] = r
    # Supplier final assertions are secondary cross-checks. They cannot establish truth.
    supplied = defaultdict(set)
    for r in source_rows(folder / "gap-identities.body.gz", TRENDS):
        if r["market"] in MARKETS and r["stat"] != "":
            supplied[r["espn_game_id"], r["player_id"], MARKETS[r["market"]]].add(
                Decimal(r["stat"])
            )
    seen = set()
    labels = []
    metrics = Counter()
    for r in terms:
        g, p, cat = r["event"], r["athlete"], r["category"]
        key = (g, p, cat)
        if key in seen:
            continue
        seen.add(key)
        box, credit = weekly.get((g, p)), period.get((g, p))
        reason = "missing official positive-use player-game"
        value = None
        count = None
        official_ids = (team_code(r["team"]), team_code(r["opponent"]), r["position"])
        if (
            box
            and team_code(box["team"]) != official_ids[0]
            or credit
            and (
                team_code(credit["team"]),
                team_code(credit["opponent"]),
                credit["position"],
            )
            != official_ids
        ):
            reason = "official identity/position conflict"
        elif (
            credit
            and (credit["offense_snaps"] or 0) > 0
            and credit["appearance"] == "Positive offensive participation"
        ):
            stat = credit["periods"]["FULL"]
            if cat in LONG:
                seq = longest.get(key)
                if (
                    not seq
                    or (
                        team_code(seq["team"]),
                        team_code(seq["opponent"]),
                        seq["position"],
                    )
                    != official_ids
                ):
                    reason = "missing or conflicting expanded credit"
                elif seq["opportunities"] == 0:
                    reason = "undefined maximum: zero qualifying credited plays"
                    count = 0
                elif (
                    seq["state"] == "known"
                    and seq["value"] == credit[cat]
                    and seq["plays"]
                    and all(y == seq["value"] for _, y in seq["plays"])
                ):
                    reason = "positive use and matching official maximizing plays"
                    count = seq["opportunities"]
                    value = seq["value"]
                else:
                    reason = "conflicting credited maximum"
            elif cat in WEEKLY or cat == "rush_rec_yd":
                keys = ("rush_yd", "rec_yd") if cat == "rush_rec_yd" else (cat,)
                if (
                    not box
                    or (
                        team_code(box["team"]),
                        team_code(box["opponent_team"]),
                        box["position"],
                    )
                    != official_ids
                ):
                    reason = "missing or conflicting weekly box"
                elif any(
                    box[WEEKLY[k]] in ("", "NA") or stat.get(k) is None for k in keys
                ):
                    reason = "missing statistical component"
                elif all(Decimal(box[WEEKLY[k]]) == stat[k] for k in keys):
                    reason = (
                        "positive use and matching weekly box plus period play credit"
                    )
                    value = sum(stat[k] for k in keys)
                else:
                    reason = "conflicting official box and credits"
            else:
                reason = "unqualified target or venue action definition"
        vendor = sorted(supplied[r["espn_game"], r["publisher_player"], cat])
        state = (
            "known" if value is not None else ("undefined" if count == 0 else "unknown")
        )
        comparison = (
            "no comparable statistical claim"
            if value is None or not vendor
            else "agreement"
            if vendor == [Decimal(value)]
            else "disagreement"
        )
        metrics[comparison] += 1
        labels.append(
            dict(
                event=g,
                athlete=p,
                category=cat,
                position=r["position"],
                opponent=r["opponent"],
                team=r["team"],
                actual=value,
                state=state,
                reason=reason,
                opportunities=count,
                supplier_asserted=[str(x) for x in vendor],
                supplier_check=comparison,
                venue_settlement=None,
            )
        )
    labels.sort(key=lambda r: (r["event"], r["athlete"], r["category"]))
    out = folder / "odds-gap-labels.ndjson.gz"
    dump_rows(out, labels)
    public.write_bytes(
        encoded(
            dict(
                schema="s82-October-official-reference/1",
                case_file_sha256=sha(out),
                grade_edition=2,
                original_grade_sha256="5ca390eec85a558e313e26c78ad8b9f42684ce766df027e3280c7bb176e3c965",
                amendment="Resolve the LA/LAR code for the same franchise on the official join. Original source quote and prediction bytes stay locked.",
                sources={k: sha(p) for k, p in paths.items()},
                unique_athlete_game_targets=len(labels),
                dispositions=Counter(r["reason"] for r in labels),
                supplier_crosscheck=metrics,
                contract="Positive offense and exact roster role, athlete and teams. All statistical quantities separately checked on their qualified data. Official zero for counts differs from undefined maximum. No native settlement evidence.",
            )
        )
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("evidence", type=Path)
    p.add_argument("private", type=Path)
    p.add_argument("public", type=Path)
    a = p.parse_args()
    run(a.evidence, a.private, a.public)
