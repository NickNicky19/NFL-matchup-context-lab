"""Audit the final official team target census that the earlier player-only ESPN export omitted."""

import argparse
from collections import Counter
from pathlib import Path

from .statistical_completion import Identity, read, digest, norm
from . import tactical_inputs as src
from .tactical_credits import Ledger, team


def collect(previous, official, raw_dirs, destination):
    refs = {}
    for spec in ("repair-inputs.json", "repair-ticket-inputs.json"):
        refs.update(read(src.ROOT / "registry" / spec)["inputs"])
    schedule = {r["game_id"]: r for r in src.table(previous / "revised", src.SCHEDULE)}
    out = {}
    for game in sorted(official):
        event = schedule[game]["espn"]
        name = f"espn-box-{event}.json"
        meta = refs[name]
        path = next((x / name for x in raw_dirs if (x / name).exists()), None)
        if path is None or digest(path) != meta["sha256"]:
            raise ValueError("Full source box missing or changed")
        box = read(path)
        if (
            str(box["header"]["id"]) != event
            or box["header"]["competitions"][0]["status"]["type"]["state"] != "post"
        ):
            raise ValueError("Wrong event or nonfinal ESPN total")
        sides = {}
        for side in box["boxscore"]["players"]:
            club = team(side["team"]["abbreviation"])
            stat = next(s for s in side["statistics"] if s["name"] == "receiving")
            fields = ("receptions", "receivingYards", "receivingTargets")
            col = [stat["keys"].index(k) for k in fields]
            total = [int(stat["totals"][c]) for c in col]
            rows = {a["athlete"]["id"]: [int(a["stats"][c]) for c in col] for a in stat["athletes"]}
            if len(rows) != len(stat["athletes"]):
                raise ValueError("Duplicate ESPN player")
            sides[club] = {"team_totals": total, "members": rows}
        if set(sides) != set(official[game]["teams"]):
            raise ValueError("Different clubs in official box")
        out[game] = dict(
            event=event,
            source=name,
            original_sha256=meta["sha256"],
            collected=meta["collected_at"],
            url=meta["url"],
            sides=sides,
        )
    src.put(destination, out)


def reconcile(previous, official, team_boxes, earlier_private):
    ledger = Ledger(previous / "revised", previous / "revised/play_stats_2026.rds")
    ids = Identity(previous / "revised", {})
    roles = {
        (r["event"], r["team"], r["player"]): r["strict_v3"]
        for r in read(earlier_private / "historical-role-decisions.json")
    }
    prior = {
        (r["event"], r["team"], r["player"]): r
        for r in read(earlier_private / "opportunity-corrections.json")
    }
    sides = []
    members = []
    groups = []
    for g in sorted(official):
        external = team_boxes[g]
        for t, orows in official[g]["teams"].items():
            asserted = external["sides"][t]
            ets = asserted["team_totals"]
            if any(v is None for v in ets) or len(ets) != 3:
                raise ValueError("Unknown reported official side total")
            official_totals = [sum(r[k] for r in orows) for k in ("rec", "rec_yd", "rec_tgt")]
            espn_totals = list(map(sum, zip(*asserted["members"].values(), strict=True)))
            matched = ets == official_totals == espn_totals
            old = ledger.credit_totals[g, t]
            if [old["rec"], old["rec_yd"]] != official_totals[:2]:
                raise ValueError("Team catches or yards disagree")
            espn = {}
            nfl = {}
            unbound = Counter()
            for e, stats in asserted["members"].items():
                candidates = ids.espn_lookup.get(e, set())
                matches = [
                    p
                    for p in candidates
                    if p in ledger.people_by_side[g, t] or ids.week[int(ledger.games[g]["week"]), t, p]
                ]
                if len(matches) == 1 and matches[0] not in espn:
                    espn[matches[0]] = stats
                else:
                    unbound["espn_positive_target"] += stats[2] > 0
            people = set(ledger.people_by_side[g, t]) | {
                p for w, club, p in ids.week if club == t and w == int(ledger.games[g]["week"])
            }
            for original in orows:
                tok = original["image_token"]
                surname = norm(original["label"].partition(".")[2])
                candidates = set()
                for p in people:
                    names = {norm(z.get("last_name")) for z in ids.by_gsis[p]}
                    tokens = {
                        z.get(f, "").split("/")[-1]
                        for z in ids.by_gsis[p]
                        for f in ("headshot", "headshot_url")
                        if z.get(f)
                    }
                    if tok and tok in tokens and surname in names:
                        candidates.add(p)
                if len(candidates) == 1 and next(iter(candidates)) not in nfl:
                    nfl[next(iter(candidates))] = [original["rec"], original["rec_yd"], original["rec_tgt"]]
                else:
                    unbound["nfl_positive_target"] += original["rec_tgt"] > 0
            prior_credited = {
                p
                for (game, club, p), vals in ledger.credit_by_game.items()
                if (g, t) == (game, club) and vals.get("rec_tgt", 0) > 0
            }
            positive = set(p for p, st in nfl.items() if st[2]) | {p for p, st in espn.items() if st[2]}
            verified_members = (
                matched
                and not any(unbound.values())
                and all(p in nfl and p in espn and nfl[p] == espn[p] for p in positive)
                and not (prior_credited - positive)
            )
            phase = read_phase(ledger, g)
            by_role = Counter()
            open_roles = []
            for p in sorted(positive | prior_credited):
                st = nfl.get(p)
                peer = espn.get(p)
                accepted = bool(st and st == peer)
                role = roles.get((g, t, p)) or ledger.position(g, t, p)
                corrected = st[2] if accepted else None
                rds = ledger.credit_by_game.get((g, t, p), {}).get("rec_tgt", 0)
                if corrected and role == "Unknown":
                    open_roles.append(p)
                if corrected is not None and role != "Unknown":
                    by_role[role] += corrected
                prior_e = prior.get((g, t, p))
                if prior_e and (not accepted or prior_e["accepted"] != corrected):
                    raise ValueError("Previously accepted official target changed")
                members.append(
                    dict(
                        game=g,
                        team=t,
                        gsis=p,
                        role=role,
                        stat115=rds,
                        official=corrected,
                        espn=peer,
                        first_report_dispute=bool(prior_e),
                        play_attribution=None,
                    )
                )
            group_ok = verified_members and not open_roles
            if group_ok and sum(by_role.values()) != ets[2]:
                raise ValueError("Role totals fail team conservation")
            sides.append(
                dict(
                    game=g,
                    team=t,
                    old_team_targets=old["rec_tgt"],
                    official_table_sum=official_totals[2],
                    espn_reported_team_targets=ets[2],
                    espn_target_sum=espn_totals[2],
                    qualified_game_targets=ets[2] if matched else None,
                    regulation_targets=ets[2] if matched and phase else None,
                    exact_per_target_receiving_yards=round(ets[1] / ets[2], 6)
                    if matched and ets[2]
                    else None,
                    source_members_complete=verified_members,
                    source_positive_bindings=len(positive),
                    nfl_positive_unbound=unbound["nfl_positive_target"],
                    espn_positive_unbound=unbound["espn_positive_target"],
                    old_positive_missing_from_both=len(prior_credited - positive),
                    unresolved_historical_roles=len(open_roles),
                    corrected_role_totals_qualified=group_ok,
                    quarter_or_half_target_attribution=False,
                )
            )
            for role in ("QB", "RB", "WR", "TE", "FB", "Other"):
                groups.append(
                    dict(
                        game=g,
                        team=t,
                        position=role,
                        qualified_targets=by_role[role] if group_ok else None,
                        regulation_targets=by_role[role] if group_ok and phase else None,
                    )
                )
    return sides, groups, members


def read_phase(ledger, g):
    value = ledger.games[g].get("overtime")
    return str(value) in ("0", "0.0", "False", "FALSE")


def run(previous, source, private, report_dir, out):
    official = read(source / "target-boxes.json")
    if (
        digest(source / "target-boxes.json")
        != read(src.ROOT / "reports/audit4/integrity-sources.json")["projection_sha256"]["target-boxes.json"]
    ):
        raise ValueError("Unknown NFL Game Center projection")
    if (
        digest(out / "espn-team-targets.json")
        != read(src.ROOT / "reports/audit4/integrity-team-input.json")["espn_projection_sha256"]
    ):
        raise ValueError("Unqualified ESPN group-total projection")
    sides, groups, members = reconcile(previous, official, read(out / "espn-team-targets.json"), private)
    src.put(out / "team-target-members.json", members)
    src.put(out / "team-target-roles.json", groups)
    result = dict(
        edition="official-final-team-target-census-v1",
        teams_compared=len(sides),
        team_games_qualified=sum(r["qualified_game_targets"] is not None for r in sides),
        team_totals_differ_from_stat115=sum(
            r["qualified_game_targets"] is not None and r["qualified_game_targets"] != r["old_team_targets"]
            for r in sides
        ),
        matched_individual_bodies=sum(r["source_members_complete"] for r in sides),
        role_group_games_fully_qualified=sum(r["corrected_role_totals_qualified"] for r in sides),
        full_regulation_target_pairs=sum(r["regulation_targets"] is not None for r in sides),
        certified_role_game_totals=sum(r["qualified_targets"] is not None for r in groups),
        target_ids_with_revised_counts=sum(
            r["official"] is not None and r["official"] != r["stat115"] for r in members
        ),
        incremental_revisions_outside_15=sum(
            r["official"] is not None and r["official"] != r["stat115"] and not r["first_report_dispute"]
            for r in members
        ),
        individual_play_revisions=0,
        sides=sides,
        roles=groups,
        private_member_sha256=digest(out / "team-target-members.json"),
        scope="Full-game NFL final receiving tables matched to ESPN's explicit team totals. Quarter, half and tactical target attribution require separate play evidence. Publishers may share the underlying official scorer.",
    )
    src.put(report_dir / "integrity-team-targets.json", result)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for n in ("previous", "source", "private", "report-dir", "out"):
        cli.add_argument("--" + n, type=Path, required=True)
    cli.add_argument("--collect-from", type=Path, nargs="+")
    a = cli.parse_args()
    if a.collect_from:
        collect(
            a.previous, read(a.source / "target-boxes.json"), a.collect_from, a.out / "espn-team-targets.json"
        )
    else:
        result = run(a.previous, a.source, a.private, a.report_dir, a.out)
        print({k: v for k, v in result.items() if k not in ("sides", "roles")})
