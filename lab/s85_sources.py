"""Reconcile the W13 canonical statistical edition with final NFL gamebooks and the Sunday audit."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from zipfile import ZipFile

from . import rs_source, rs_refresh, s77_owner_refresh
from .peer_identity import team as club
from .selection_policy import encoded

RECIPIENT = "7a5c28b698328566b82c84773a11d8f3395d1a144f00a93904d0fb36726990e3"
# Sequence and column indexes are from the two named Final Individual Statistics tables on each page.
GROUPS = {
    "RUSHING": (5, {"rush_att": 0, "rush_yd": 1}),
    "PASSING": (8, {"pass_att": 0, "pass_cmp": 1, "pass_yd": 2, "pass_td": 4, "pass_int": 6}),
    "PASS RECEIVING": (6, {"rec": 1, "rec_yd": 2}),
}


WEEKLY_FIELDS = dict(rush_att="carries", rush_yd="rushing_yards", pass_att="attempts",
                     pass_cmp="completions", pass_yd="passing_yards", pass_td="passing_tds",
                     pass_int="passing_interceptions", rec="receptions", rec_yd="receiving_yards")


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def read(path):
    return json.loads(path.read_bytes())


def digest(blob):
    return sha256(blob).hexdigest()


def recipient(path):
    require(path.stat().st_size == 254148 and digest(path.read_bytes()) == RECIPIENT, "Incorrect Sunday ZIP")
    with ZipFile(path) as archive:
        files = archive.namelist()
        require(len(files) == len(set(files)) and archive.testzip() is None, "Duplicate or corrupt ZIP member")
        require(all(not Path(n).is_absolute() and ".." not in Path(n).parts for n in files), "Unsafe file name")
        manifest = json.loads(archive.read("MANIFEST.json"))
        listed = {r["path"] for r in manifest["files"]}
        require(len(listed) == len(manifest["files"]) and listed == set(files) - {"MANIFEST.json", "SHA256SUMS.txt"},
                "Missing manifest member")
        for row in manifest["files"]:
            blob = archive.read(row["path"])
            require((len(blob), digest(blob)) == (row["bytes"], row["sha256"]), "Changed manifest member")
        hashes = [line.split("  ", 1) for line in archive.read("SHA256SUMS.txt").decode().splitlines()]
        require(len(hashes) == len(files) - 1 and {n for _, n in hashes} == set(files) - {"SHA256SUMS.txt"},
                "Missing detached checksum")
        require(all(digest(archive.read(n)) == h for h, n in hashes), "Changed detached checksum")
        prior = json.loads(archive.read("sources/gamebook_acquisition.json"))
        metrics = dict(bytes=path.stat().st_size, sha256=RECIPIENT, manifest_files=len(listed),
                       checksum_entries=len(hashes), observed=prior["observed_at"])
    return prior["gamebooks"], metrics


def gamebook(path):
    body = subprocess.check_output(["pdftotext", "-layout", str(path), "-"]).decode()
    scores = []
    for direction in ("VISITOR", "HOME"):
        lines = re.findall(r"^\s*" + direction + r":\s*(.+?)\s*$", body, flags=re.MULTILINE)
        require(len(lines) == 1, "Missing or duplicate gamebook score header")
        columns = lines[0].split()
        scores.append(int(columns[-1]))
        require(scores[-1] == sum(map(int, columns[-6:-1])), "Gamebook score contradicts quarter totals")
    require("Final Individual Statistics" in body and "Final Team Statistics" in body, "Missing final tables")
    return body, scores


def final_rows(body):
    """Read two fixed-layout columns using the printed positions of the paired headings."""
    section = body.split("Final Individual Statistics", 1)[1].split("Final Team Statistics", 1)[0]
    out = []
    active = None
    for line in section.splitlines():
        heading = next((x for x in GROUPS if line.strip().startswith(x + " ") and line.count(x) == 2), None)
        if heading is not None:
            active, split = heading, line.rindex(heading)
            continue
        if active is None or not line.strip():
            continue
        parts = (line[:split], line[split:])
        width, indexes = GROUPS[active]
        for side, part in enumerate(parts):
            if not part.strip():
                continue
            terms = part.split()
            require(len(terms) > width, "Malformed final row: " + active)
            name = " ".join(terms[:-width])
            vals = {k: int(terms[-width + i]) for k, i in indexes.items()}
            out.append((side, active, name, vals))
        if any(p.strip().startswith("Total ") for p in parts):
            require(all(p.strip().startswith("Total ") for p in parts), "Missing opposite-side total")
            active = None
    require(len([r for r in out if r[2] == "Total"]) == 6, "Incomplete final table")
    return out


def audit(root):
    root = Path(root)
    old, rec = recipient(root / "NFL_SUNDAY_PRIVATE_GRADE_REVIEW_20261207.zip")
    initial = {r["url"].split("/")[-1]: r for r in old}
    full = read(root / "full-week-source.json")
    asset = rs_source.load_assets(2026, root / "asset-cache", full["assets"], root / "asset-cache")
    require(full["revision"] == rs_source.digest([rs_refresh.VERSION, 2026, rs_source.edition(asset, 2026)]), "Bad source revision")
    history = next((root / "intakes").iterdir())
    (ptr, _, earlier, remote), checked = s77_owner_refresh.reopen_observation(history)
    data = json.loads(gzip.decompress((root / "prepared.json.gz").read_bytes()))
    require(not data["source_quality"]["exceptions"] and not data["unfinished_targets"]
            and set(data["events"]) == set(full["events"]), "Incomplete or mismatched derived edition")
    full_games = {n: r for n, r in data["events"].items() if n.startswith("2026_13_")}
    team = {(r["event"], club(r["team"])): r for r in data["period_team_games"] if r["event"] in full_games}
    people = {(r["event"], club(r["team"]), r["gsis_id"]): r for r in data["period_player_games"] if r["event"] in full_games}
    names = defaultdict(set)
    with gzip.open(asset[rs_source.src.PLAYER][1], "rt") as f:
        for row in csv.DictReader(f):
            if row["game_id"] in full_games and row["player_id"]:
                names[row["game_id"], club(row["team"]), row["player_name"]].add(row["player_id"])
    with gzip.open(asset[rs_source.src.TEAM][1], "rt") as f:
        raw_sides = {(r["game_id"], club(r["team"])): r for r in csv.DictReader(f) if r["game_id"] in full_games}
    require(len(raw_sides) == 28, "Missing weekly team final")
    books = read(root / "gamebooks" / "receipts.json")
    require(len(books) == len(full_games) == 14 and {r["event"] for r in books} == full_games.keys(),
            "Gamebook/official season-week coverage mismatch")
    out, person_compare, unresolved, team_diff = [], [], [], []
    scoped_names = {}
    corroborated_sparse_zeros = 0
    for b in books:
        event = b["event"]
        fn = root / "gamebooks" / event / "gamebook.pdf"
        pr = b["pdf"]
        sides = [b["away"], b["home"]]
        require(digest(fn.read_bytes()) == pr["sha256"] and fn.stat().st_size == pr["bytes"], "Changed gamebook")
        require(b["espn"] == full_games[event]["espn"] and sides == [full_games[event]["away_team"], full_games[event]["home_team"]],
                "Game/team identity conflict")
        body, scores = gamebook(fn)
        require(scores == list(map(int, b["score"])), "Different gamebook/schedule scores")
        parsed = final_rows(body)
        for side, group, name, vals in parsed:
            side_team = club(sides[side])
            if name == "Total":
                team_game = team[event, side_team]
                fs = team_game["periods"]["FULL"]
                weekly = raw_sides[event, side_team]
                for field, official in vals.items():
                    box_value = int(weekly[WEEKLY_FIELDS[field]])
                    if field not in fs and team_game["qualified"].get(field) is True and box_value == official == 0:
                        corroborated_sparse_zeros += 1
                    elif box_value != official or fs.get(field) != official:
                        team_diff.append(dict(game=event, team=side_team, stat=field, official=official,
                                              ledger=fs.get(field), weekly=box_value))
                continue
            gsis = names.get((event, side_team, name), set())
            athlete = people.get((event, side_team, next(iter(gsis)))) if len(gsis) == 1 else None
            if not athlete:
                unresolved.append(dict(event=event, team=side_team, row=name, group=group,
                                       reason="No single weekly abbreviation with a qualified offensive ledger row"))
                continue
            for stat, official in vals.items():
                person_compare.append(dict(game=event, team=side_team, gsis=athlete["gsis_id"], stat=stat,
                                           official=official, ledger=athlete["periods"]["FULL"].get(stat)))
        prior = initial.get(pr["url"].split("/")[-1])
        out.append(dict(game=event, espn=b["espn"], from_page=b["page"]["url"], pdf_url=pr["url"],
                        sha256=pr["sha256"], bytes=pr["bytes"], observed=pr["end"], final_score=scores,
                        sunday_review_hash=prior["sha256"] if prior else None,
                        same_bytes_as_recipient=prior["sha256"] == pr["sha256"] if prior else None))
        if event in {"2026_13_BUF_NE", "2026_13_CIN_CLE", "2026_13_PHI_ARI", "2026_13_WAS_TEN"}:
            scoped_names[event] = body
    evidence = scoped_names["2026_13_PHI_ARI"]
    moore = people["2026_13_PHI_ARI", "PHI", "00-0036980"]
    require(re.search(r"^E\.Moore\s+WR\s+6\s+11%", evidence, re.MULTILINE)
            and moore["offense_snaps"] == 6 and moore["periods"]["FULL"]["rec"] == 0
            and team["2026_13_PHI_ARI", "PHI"]["qualified"]["rec"], "Unresolved Moore appearance or credit")
    require(re.search(r"^J\.Daniels\s+4\s+0\s+0\s+1/8",scoped_names["2026_13_WAS_TEN"],re.MULTILINE),
            "Missing explicit Daniels final passing row")
    for event, abbr in (("2026_13_BUF_NE","K.Coleman"),("2026_13_CIN_CLE","T.Higgins")):
        unavailable = scoped_names[event].split("Not Active",1)[1].split("Field Goals",1)[0]
        require(abbr in unavailable, "Missing authenticated inactive")
    counts = Counter(r["stat"] for r in person_compare)
    differences = [r for r in person_compare if r["official"] != r["ledger"]]
    private = dict(unmatched_rows=unresolved, comparisons=person_compare, team_disagreements=team_diff)
    public = dict(schema="section85-final-source-reconciliation/1", recipient=rec, games=out,
                  canonical_at_check=dict(sha256=ptr["receipt_sha256"], revision=earlier["revision"], observed=checked,
                                          main=remote["main_commit"], w13=sum(g.startswith("2026_13_") for g in earlier["events"])),
                  source=dict(revision=full["revision"], observed=full["observed"], season_finals=len(full["events"]),
                              week_finals=len(books), assets=full["assets"]),
                  checks=dict(schedule_vs_gamebook_scores=28, team_category_totals=252, team_differences=len(team_diff),
                              sparse_ledger_team_zeros_explicit_in_both_weekly_and_gamebook=corroborated_sparse_zeros,
                              unique_exact_alias_player_cells=len(person_compare), unique_players=len({r["gsis"] for r in person_compare}),
                              player_cells_by_stat=dict(counts), player_differences=len(differences), unjoined_printed_rows=len(unresolved),
                              positive_offense_player_games=len(people), explicit_inactive_audits=2,
                              confirmed_zero_yard_four_attempt_audits=1,revised_six_offensive_snap_zero_catch_audits=1),
                  scope="Final gamebooks compared with signed full-game play and weekly credits. Individual comparisons require an exact unique same-team weekly abbreviation and a qualified player-game. Unjoined rows were retained outside that comparison. Native action and settlement require separate evidence.")
    return public, private


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("sources",type=Path)
    parser.add_argument("public",type=Path)
    parser.add_argument("private",type=Path)
    args = parser.parse_args()
    for path,result in zip((args.public,args.private),audit(args.sources),strict=True):
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(encoded(result))
