"""Replay saved Website prop issues against identity-bound Week 13 final credits."""
import argparse
import csv
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean
from zipfile import ZipFile

from . import a5_inactives
from .evaluate import instant
from .peer_identity import team

HEAD = "29e0de9c470d3f67188943ef326a6a2e8296d568"
ARCHIVE = "output/data/archive/2026_w13.json"
SIDES = ("over", "under")
EXTERNAL = {"dk", "sleeper"}
CATEGORIES = ("pass_yd", "pass_td", "pass_cmp", "pass_att", "pass_int", "rush_yd",
              "rush_att", "rec", "rec_yd", "rush_rec_yd", "anytime_td", "fpts")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(value, message):
    if not value:
        raise ValueError(message)


def read(path):
    body = path.read_bytes()
    return json.loads(gzip.decompress(body) if body.startswith(b"\x1f\x8b") else body)


def write(path, data):
    body = (json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
    path.write_bytes(gzip.compress(body, mtime=0) if path.suffix == ".gz" else body)


class Bundle:
    def __init__(self, root):
        self.root = root
        self.lock = read(root / "source-lock.json")

    def get(self, path_fragment, rev=HEAD):
        row, = [r for r in self.lock if path_fragment in r["path"] and r["revision"].startswith(rev)]
        file = self.root / "sources" / row["blob"]
        body = file.read_bytes()
        git = hashlib.sha1(f"blob {len(body)}\0".encode() + body).hexdigest()
        require(git == row["blob"] and len(body) == row["size"] and sha(body) == row["sha256"],
                "Website bytes differ from source lock")
        return read(file)


def club_pair(away, home):
    return team(away), team(home)


class Outcomes:
    def __init__(self, sources, website_final, identity_board=None):
        d = read(sources / "prepared.json.gz")
        self.source = read(sources / "full-week-source.json")
        self.events = {str(e["espn"]): e for e in d["events"].values() if int(e["week"]) == 13}
        require(len(self.events) == 14 and not d["source_quality"]["exceptions"] and not d["unfinished_targets"],
                "Incomplete final-game or player credits")
        self.teams = {(r["event"], team(r["team"])): r for r in d["period_team_games"] if r["week"] == 13}
        self.players = {(r["event"], team(r["team"]), r["gsis_id"]): r for r in d["period_player_games"]
                        if r["week"] == 13}
        self.personnel = {(g, team(t), pid): (role, status) for g, t, pid, role, status in d["sequence_personnel"]
                          if g.startswith("2026_13_")}
        self.roster = defaultdict(list)
        self.espn_roster = defaultdict(list)
        self.espn_identity = {(p["game_id"],p["id"],team(p["team"])):p for p in (identity_board or {}).get("players",[])}
        asset = self.source["assets"]["roster_weekly_2026.csv.gz"]
        path = sources / "asset-cache" / asset["sha256"] / "roster_weekly_2026.csv.gz"
        require(sha(path.read_bytes()) == asset["sha256"], "Changed roster")
        with gzip.open(path, "rt") as handle:
            for r in csv.DictReader(handle):
                if r["week"] == "13" and r["season"] == "2026" and r["game_type"] == "REG":
                    self.roster[team(r["team"]), r["sleeper_id"]].append(r)
                    if r["espn_id"]:
                        self.espn_roster[team(r["team"]),r["espn_id"]].append(r)
        self.native = {(r["game_id"],r["id"]):r for r in website_final["players"]}
        stat_file = "stats_player_week_2026.csv.gz"
        stat_hash = self.source["assets"][stat_file]["sha256"]
        stat_path = sources / "asset-cache" / stat_hash / stat_file
        require(sha(stat_path.read_bytes()) == stat_hash, "Changed weekly official credit")
        with gzip.open(stat_path, "rt") as handle:
            weekly = [r for r in csv.DictReader(handle) if r["season"] == "2026" and r["season_type"] == "REG" and r["week"] == "13"]
        self.weekly = {(r["game_id"], team(r["team"]), r["player_id"]):r for r in weekly}
        require(len(weekly) == len(self.weekly), "Duplicate weekly statistical credit")
        self.inactive = set()
        proof = read(sources / "inactive/w13-receipt.json")
        raw = (sources / "inactive/w13.html").read_bytes()
        require(proof["sha256"] == sha(raw) and proof["status"] == 200 and proof["week"] == 13 and
                proof["final_url"] == "https://www.nfl.com/news/nfl-week-13-inactives-players-ruled-out-sunday-2026-season",
                "Invalid official inactivity article")
        parser = a5_inactives.Article(13)
        parser.feed(raw.decode())
        parser.close()
        for game, club, role, name, _note in parser.rows:
            roster = [r for (t, _), rows in self.roster.items() if t == team(club) for r in rows
                      if r["position"] == role and a5_inactives.key(r["full_name"]) == name]
            if len(roster) == 1:
                self.inactive.add((club_pair(*game), team(club), roster[0]["gsis_id"]))
        from .s85_web_roster import explicit_gamebook_status
        self.explicit = explicit_gamebook_status(sources, self.roster)

    def lookup(self, p, category):
        e = self.events[p["game_id"]]
        game = e["game_id"]
        t, opp = team(p["team"]), team(p["opp"])
        pair = club_pair(e["away_team"], e["home_team"])
        require({t, opp} == set(pair), "Incorrect Website team/opponent pairing")
        if category in ("anytime_td", "fpts"):
            return "unsupported contract", None
        m = self.roster[t, p["id"]]
        if not m:
            cross = self.espn_identity.get((p["game_id"],p["id"],t),{})
            alternate=self.espn_roster.get((t,str(cross.get("espn_id",""))),[])
            if len(alternate)==1 and (not alternate[0]["sleeper_id"] or alternate[0]["sleeper_id"]==p["id"]) and cross["name"]==p["name"] and a5_inactives.key(p["name"])==a5_inactives.key(alternate[0]["full_name"]):
                m=alternate
        identities = {(r["gsis_id"], r["position"]) for r in m if r["gsis_id"]}
        if len(identities) != 1:
            return "unresolved identity", None
        pid, role = identities.pop()
        if role != p["pos"] and {role, p["pos"]} - {"FB", "HB", "RB"}:
            return "unresolved role", None
        key = game, t, pid
        native = self.players.get(key)
        if (pair, t, pid) in self.inactive or key in self.explicit:
            require(native is None, "Inactivity conflicts with explicit offensive participation")
            return ("did not play" if self.explicit.get(key) == "did not play" else "statistical DNP"), None
        # A team-level unresolved period allocation can coexist with an exact final weekly credit.
        # Only use the separate statistical readback when the native weekly source confirms participation.
        # Empty statistic cells have no numerical interpretation.
        final = self.weekly.get(key)
        appearance = self.native.get((p["game_id"],p["id"]))
        if appearance and final and appearance["st"].get("off_snp", 0)>0:
            require(team(appearance["team"]) == t and team(appearance["opp"]) == team(final["opponent_team"]) == opp,
                    "Incorrect supplemental weekly player/team")
            rawfields = {"pass_att":"attempts", "pass_cmp":"completions", "pass_yd":"passing_yards",
                         "pass_td":"passing_tds", "pass_int":"passing_interceptions", "rush_yd":"rushing_yards",
                         "rush_att":"carries", "rec":"receptions", "rec_yd":"receiving_yards"}
            names = ("rush_yd","rec_yd") if category == "rush_rec_yd" else (category,)
            if all(final[rawfields[k]] not in ("", "NA") for k in names):
                nums=[int(final[rawfields[k]]) for k in names]
                require(not any(k in appearance["st"] and appearance["st"][k] != v for k,v in zip(names,nums)),
                        "Weekly sources conflict on explicit statistical credit")
                if native:
                    full=native["periods"]["FULL"]
                    require(not any(self.teams[game,t]["qualified"].get(k) is True and k in full and full[k]!=v for k,v in zip(names,nums)),
                            "Qualified period credit conflicts with weekly table")
                return "known", sum(nums)
        if native is None:
            if self.personnel.get(key, (None, None))[1] == "observed_zero_offense":
                return "zero offensive snaps", None
            return "unknown participation/credit", None
        require(native["appearance"] == "Positive offensive participation" and team(native["opponent"]) == opp,
                "Misassigned final credit or unsupported appearance")
        fields = ("rush_yd", "rec_yd") if category == "rush_rec_yd" else (category,)
        full = native["periods"]["FULL"]
        if all(self.teams[game, t]["qualified"].get(k) is True and type(full.get(k)) is int for k in fields):
            return "known", sum(full[k] for k in fields)
        return "unknown participation/credit", None


def grade(state, actual, line, side):
    if state != "known":
        return state
    if actual == line:
        return "push"
    return "win" if (actual > line) == (side == "over") else "loss"


def identity(x):
    return tuple(x[k] for k in ("game_id", "player_id", "key", "line_from", "line", "direction"))


def summary(rows, requested=None):
    counts = Counter(r["grade"] for r in rows)
    n = len(rows)
    requested = n if requested is None else requested
    decided = counts["win"] + counts["loss"]
    return dict(requested=requested, filled=n, wins=counts["win"], losses=counts["loss"], pushes=counts["push"],
                statistical_dnp=counts["statistical DNP"]+counts["did not play"], inactive=counts["statistical DNP"], explicit_did_not_play=counts["did not play"], no_offensive_participation=counts["zero offensive snaps"],
                unknown=sum(counts[x] for x in ("unresolved identity","unresolved role","unknown participation/credit","unproved late member")),
                pending=0, verified_zero=sum(r["actual"] == 0 for r in rows), unfilled=requested-n,
                decided=decided, decided_accuracy=counts["win"]/decided if decided else None,
                wins_per_requested=counts["win"]/requested if requested else None,
                all_hit=bool(requested and counts["win"] == requested),
                unique_athletes=len({r["player_id"] for r in rows}),games=len({r["game_id"] for r in rows}),
                athlete_game_stats=len({(r["game_id"], r["player_id"], r["key"]) for r in rows}))


def point_summary(rows):
    errors = [r["point"] - r["actual"] for r in rows if r["point"] is not None and r["actual"] is not None]
    return dict(eligible=len(rows),issued=sum(r["point"] is not None for r in rows),known=len(errors),
                states=dict(Counter(r["state"] for r in rows)), athletes=len({r["player_id"] for r in rows if r["actual"] is not None and r["point"] is not None}),
                games=len({r["game_id"] for r in rows if r["actual"] is not None and r["point"] is not None}),
                mae=fmean(map(abs,errors)) if errors else None,rmse=math.sqrt(fmean(e*e for e in errors)) if errors else None,
                bias=fmean(errors) if errors else None)


def source_witnesses(bundle):
    published = {}
    for file in sorted(bundle.root.glob("run-*.zip")):
        with ZipFile(file) as z:
            for name in z.namelist():
                if not name.startswith("0_"):
                    continue
                for line in z.read(name).decode(errors="replace").splitlines():
                    if '"state": "PUBLISHED_SOURCE_AND_ASSETS_BOUND"' not in line:
                        continue
                    at, body = line.split(" ", 1)
                    proof = json.loads(body)
                    commit = proof["published_head_sha"]
                    published[commit] = dict(run=int(file.name.split("-")[1].split(".")[0]),commit=commit,
                                             observed=at,manifest=proof["manifest_sha256"],log_sha256=sha(z.read(name)))
                    break
    return published


def native_history(bundle, s77):
    current = bundle.get("output/data/track_record.json")
    history = []
    for w in current["weeks"]:
        week = w["week"]
        if week > 13:
            continue
        for side in SIDES:
            picks = w["top_"+side]["picks"]
            archived = bundle.get(f"output/data/archive/2026_w{week:02}.json")["picks"][side]
            # Some original memberships lack resolved outcomes; never compact their prefix.
            require(list(map(identity,picks)) == list(map(identity,archived)), "Regraded track-record membership differs")
            for cap in (6,12):
                counts=Counter(r["result"] for r in picks[:cap])
                history.append(dict(week=week,side=side,cap=cap,filled=min(cap,len(picks)),unfilled=max(0,cap-len(picks)),
                                    states=dict(counts),all_hit=counts["hit"]==cap and len(picks)>=cap))
    original=[r for r in read(s77)["weekly"] if r["edition"]=="section77_statistical_outcomes" and r["method"]=="original_preslate"]
    return dict(current_archive_regrades=history,original_preslate=original,
                scope="W4 partial later archive, W5–12 separate original and later editions, W13 editions enumerated; W1–3 lacked archived pregame lists in the previously audited scope.")


def run(root, final_sources, report):
    inputs = Bundle(root)
    witnesses = source_witnesses(inputs)
    official_week = inputs.get("weeks/2026_w13")
    outcomes = Outcomes(final_sources,official_week,inputs.get("/BOARD-"))
    require(all(g["state"]=="post" and g["completed"] for g in official_week["games"]), "Partial Website final file")
    native_values={(r["game_id"],r["id"]):r for r in official_week["players"]}
    editions = sorted((r for r in inputs.lock if r["path"] == ARCHIVE and r["revision"] != HEAD),
                      key=lambda r:witnesses[r["revision"]]["observed"])
    current = inputs.get(ARCHIVE,editions[0]["revision"])
    kicks = {r["id"]: r["kickoff"] for r in current["games"]}
    all_lists = []
    list_stats = []
    source_editions = []
    lookups = {}
    prior = {}
    def lists(method, project, board, picks, clock, carried=False):
        players={(p["id"],p["game_id"]):p for p in board["players"]}
        rows = []
        for side in SIDES:
            output=[]
            for rank, pick in enumerate(picks[side],1):
                require(side==pick["direction"] and pick["line_from"] in EXTERNAL, "Unbound original side or line")
                p = players[pick["player_id"],pick["game_id"]]
                key = identity(pick) + (pick["adj"],)
                state, actual = outcomes.lookup(p,pick["key"])
                new = instant(clock) < instant(kicks[p["game_id"]])
                if not new and not (carried and key in prior):
                    state, actual = "unproved late member", None
                if new and carried:
                    prior.setdefault(key,clock)
                output.append(dict(edition=method,project=project,rank=rank,**{k:pick[k] for k in
                    ("game_id","player_id","line","line_from","direction","key","adj")}, clock=clock,game_unstarted=new,
                    first_witness=prior.get(key,clock) if carried else clock,
                    actual=actual,state=state,grade=grade(state,actual,pick["line"],side)))
            for cap in (6,12):
                chosen=output[:cap]
                score=dict(edition=method,side=side,capacity=cap,**summary(chosen,cap))
                score["newly_eligible_at_edition"] = summary([r for r in chosen if r["game_unstarted"]])
                score["by_category"]={k:summary([r for r in chosen if r["key"]==k]) for k in CATEGORIES}
                list_stats.append(score)
            rows+=output
        all_lists.extend(rows)
        return rows
    for r in editions:
        b=inputs.get(ARCHIVE,r["revision"])
        proof=witnesses[r["revision"]]
        require(instant(b["saved_at"]) <= instant(proof["observed"]), "Invalid publication clock")
        label="archive-"+r["revision"][:7]
        source_editions.append(dict(edition=label,saved=b["saved_at"],external_witness=proof,
             source_sha256=r["sha256"],future_events=sum(instant(proof["observed"])<instant(k) for k in kicks.values())))
        lists(label,"Website published",b,b["picks"],proof["observed"],carried=True)
    strength=inputs.get("/strength-shadow/"); board=inputs.get("/BOARD-")
    strength_blob=next(r for r in inputs.lock if "/strength-shadow/" in r["path"] and r["revision"]==HEAD)
    require(strength_blob["sha256"] in strength_blob["path"],"Strength packet address mismatch")
    original_board=next(r for r in inputs.lock if "/w13/BOARD-" in r["path"])
    require(original_board["sha256"]==strength["shared_board"]["sha256"],"Wrong strength board")
    # The issued packet and its board existed at the witnessed preslate revision.
    require(strength["primary_origin_eligible"] is False and not strength["outcome_join_performed"], "Wrong strength origin")
    proof=witnesses[next(r["revision"] for r in editions if r["revision"].startswith("f623813"))]
    # These immutable blobs were already in the externally fenced, published revision.
    for fragment in ("/strength-shadow/", "/w13/BOARD-", "w13-companions/selections","w13-capture/qb-shadow"):
        require(inputs.get(fragment, proof["commit"])==inputs.get(fragment),"Forecast differs from pre-kickoff published bytes")
    players={(p["id"],p["game_id"]):p for p in board["players"]}
    info={(p["id"],p["game_id"],v["key"]):v for p in board["players"] for v in p["props"]}
    points=[]
    ordinary=[]
    for arm in strength["arms"]:
        method=f"strength-{arm['alpha']}"
        for q in arm["points"]:
            k=q["player_id"],q["game_id"],q["category"]
            p=players[k[:2]]; prop=info[k]
            point=q["point"]
            state,y=outcomes.lookup(p,k[2])
            points.append(dict(method=method,player_id=k[0],game_id=k[1],key=k[2],point=point,base=q["exact_base"],
                 base_source=q["base_source"],factor=q["control_factor"],peer_n=prop.get("mf_n"),line=prop["line"],
                 line_from=prop.get("line_from"),actual=y,state=state))
        lists(method,"Website strength shadow",board,arm["ranking"]["picks"],proof["observed"])
    qb=inputs.get("w13-capture/qb-shadow")
    comp=inputs.get("w13-companions/selections")
    binds=inputs.get("REMOTE_FREEZE_READBACK")
    qb_hash=next(r["sha256"] for r in inputs.lock if "qb-shadow.json" in r["path"])
    require(qb_hash==binds[0]["sha256"]==comp["point_packet_sha256"] and qb["track"]==comp["scope"]=="LATE_SHADOW","O1 binding")
    # Companion was also in the later authenticated pre-kickoff Website tree.
    source_board=inputs.get(ARCHIVE,"6894")
    identity_board={(p["id"],p["game_id"]):p for p in source_board["players"]}
    for arm,pointfield in (("O0","control"),("O1","point")):
        for q in qb["points"]:
            p=identity_board[q["p"],q["g"]]
            require((q["name"],q["team"],q["opp"])==(p["name"],p["team"],p["opp"]), "O1 player identity")
            state,y=outcomes.lookup(p,"pass_yd")
            attrs=next((v for v in p["props"] if v["key"]=="pass_yd"),{})
            points.append(dict(method=arm,player_id=p["id"],game_id=q["g"],key="pass_yd",point=q.get(pointfield),
                 line=attrs.get("line"),line_from=attrs.get("line_from"),base=q.get("base"),base_source=q.get("base_source"),
                 actual=y,state=state))
        require(comp["arms"][arm]["first_six_under"]==comp["arms"][arm]["picks"]["under"][:6], "O1 prefix changed")
        lists(arm,"Website opportunity shadow",source_board,comp["arms"][arm]["picks"],proof["observed"])
    # Archive snapshots also contain issued points and ordinary provider-site leans.
    # After kickoff only the independently witnessed earlier edition supplies a forecast.
    for edition in source_editions:
        snapshot=inputs.get(ARCHIVE,edition["external_witness"]["commit"])
        clock=edition["external_witness"]["observed"]
        for p in snapshot["players"]:
            if p.get("late") or instant(clock)>=instant(kicks[p["game_id"]]):
                continue
            for v in p["props"]:
                cat=v["key"]
                if v.get("adj") is None or cat not in CATEGORIES[:-2]:
                    continue
                state,y=outcomes.lookup(p,cat)
                r=dict(method=edition["edition"],player_id=p["id"],game_id=p["game_id"],key=cat,
                       point=v["adj"],base=v.get("proj"),base_source=v.get("source"),line=v.get("line"),
                       line_from=v.get("line_from"),actual=y,state=state)
                points.append(r)
                if r["line_from"] in EXTERNAL and r["line"] is not None:
                    side=v["lean"] if v.get("lean") in SIDES else "abstain"
                    ordinary.append(dict(r,direction=side,grade=grade(state,y,r["line"],side) if side in SIDES else "abstain"))
    methods=list(dict.fromkeys(r["method"] for r in points))
    point_stats=[]; direction=[]
    for method in methods:
        cases=[r for r in points if r["method"]==method]
        for cat in ("all",*CATEGORIES):
            sample=[r for r in cases if cat=="all" or r["key"]==cat]
            point_stats.append(dict(method=method,category=cat,**point_summary(sample)))
            offered=[r for r in sample if r["line_from"] in EXTERNAL and r["line"] is not None]
            for side in SIDES:
                selected=[]
                for r in offered:
                    if r["point"] is None or r["line"]==r["point"] or (r["point"]>r["line"])!=(side=="over"):
                        continue
                    selected.append(dict(r,grade=grade(r["state"],r["actual"],r["line"],side)))
                direction.append(dict(method=method,category=cat,side=side,external_terms=len(offered),
                  abstentions=sum(r["point"] is None or r["line"]==r["point"] for r in offered),**summary(selected)))
    def point_id(r):
        return r["player_id"],r["game_id"],r["key"]
    controls={point_id(r):r for r in points if r["method"]=="strength-0"}
    full=[r for r in points if r["method"]=="strength-1"]
    attribution=[]
    for r in full:
        c=controls[point_id(r)];y=r["actual"]
        size=abs(r["factor"]-1)
        pool={"all":"all","category":r["key"],"base":r["base_source"],
              "adjustment":"up" if r["point"]>c["point"] else "down" if r["point"]<c["point"] else "unchanged",
              "factor_distance":"neutral" if size==0 else "at clamp" if size==.25 else "interior",
              "peer_support":"none" if r["peer_n"]==0 else "positive" if r["peer_n"] is not None else "missing"}
        if r["line_from"] in EXTERNAL and r["line"] is not None:
            pool["adjusted_side"]="over" if r["point"]>r["line"] else "under" if r["point"]<r["line"] else "equal"
        for dim,level in pool.items():
            attribution.append((dim,level,c,r))
    grouped=[]
    for dim,level in sorted({(x[0],x[1]) for x in attribution}):
        rows=[(c,r) for d,l,c,r in attribution if (d,l)==(dim,level)]
        errors=[]; oldwin=newwin=flipped=flipped_correct=flipped_incorrect=equal=common=0
        for c,r in rows:
            y=r["actual"]
            if y is None:
                continue
            errors.append(abs(r["point"]-y)-abs(c["point"]-y))
            line=r["line"]
            if r["line_from"] not in EXTERNAL or line is None or y==line:
                continue
            if c["point"]==line or r["point"]==line:
                equal+=1
                continue
            common+=1
            own=(r["point"]>line)==(y>line)
            old=(c["point"]>line)==(y>line)
            newwin+=own; oldwin+=old
            if own!=old:
                flipped+=1;flipped_correct+=own;flipped_incorrect+=old
        grouped.append(dict(dimension=dim,level=level,eligible=len(rows),known=len(errors),adjusted_closer=sum(e<0 for e in errors),
                      raw_closer=sum(e>0 for e in errors),equal_error=sum(e==0 for e in errors),mae_delta=fmean(errors) if errors else None,
                      common_decisive=common,raw_wins_common_decisive=oldwin,adjusted_wins_common_decisive=newwin,side_flips=flipped,
                      flips_to_win=flipped_correct,flips_to_loss=flipped_incorrect,point_line_equality_excluded=equal))
    private=dict(lists=all_lists,points=points,ordinary=ordinary)
    write(root/"graded-cases.json.gz",private)
    hist=native_history(inputs,Path(__file__).resolve().parents[1]/"reports/section77/originals-website.json")
    compare=[]
    for a,b in (("strength-0","strength-0.5"),("strength-0","strength-1"),("O0","O1")):
        for cap in (6,12):
            for side in SIDES:
                aa=[r for r in all_lists if r["edition"]==a and r["rank"]<=cap and r["direction"]==side]
                bb=[r for r in all_lists if r["edition"]==b and r["rank"]<=cap and r["direction"]==side]
                ak={identity(r) for r in aa};bk={identity(r) for r in bb}
                compare.append(dict(reference=a,challenger=b,side=side,capacity=cap,shared=len(ak&bk),common_identical_slots=sum(
                    identity(x)==identity(y) for x,y in zip(aa,bb)),reference_only=summary([r for r in aa if identity(r) not in bk]),
                    challenger_only=summary([r for r in bb if identity(r) not in ak])))
    recon=[]
    for prefix,date in (("6894e30","dec2"),("439e915","dec5")):
        recipient=read(final_sources/f"sunday/grades/original_website_{date}.json")
        rows=[r for r in all_lists if r["edition"]=="archive-"+prefix]
        for r,old in zip(rows,recipient["private_rows"],strict=True):
            require((r["player_id"],r["key"],r["line"],r["line_from"],r["direction"],r["rank"])==
                    (old["player_id"],old["category"],old["line"],old["book"],old["side"],old["rank"]), "Recipient frozen term mismatch")
        counts=Counter((old["statistical_grade"],r["grade"]) for r,old in zip(rows,recipient["private_rows"],strict=True))
        recon.append(dict(edition=prefix,comparisons=[dict(recipient_state=x,current_state=y,count=n) for (x,y),n in sorted(counts.items())]))
    native_leans=[]
    for edition in source_editions:
        allrows=[r for r in ordinary if r["method"]==edition["edition"]]
        for cat in ("all",*CATEGORIES):
            pool=[r for r in allrows if cat=="all" or r["key"]==cat]
            for side in SIDES:
                native_leans.append(dict(edition=edition["edition"],category=cat,side=side,external_terms=len(pool),
                    abstentions=sum(r["direction"]=="abstain" for r in pool),
                    **summary([r for r in pool if r["direction"]==side])))
    payload=dict(schema="section85-website-prop-replay/1",website_head=HEAD,source_revision=outcomes.source["revision"],
        source_observed=outcomes.source["observed"],editions=source_editions,statistics=list_stats,numerical=point_stats,
        exact_line_directions=direction,original_ordinary_leans=native_leans,paired_adjustment=grouped,membership_comparisons=compare,perfect_week_audit=hist,
        sunday_reconciliation=recon,private_grade_sha256=sha((root/"graded-cases.json.gz").read_bytes()),
        shadow=dict(strength_packet_sha256=strength_blob["sha256"],strength_witness=proof,primary_origin_eligible=False,
                    qb_point_sha256=qb_hash,qb_readback=binds[0]["reopened_at"],qb_issued=qb["issued_at"],
                    companion_issued=comp["issued_at"],companion_sha256=inputs.get('w13-companions/RECEIPT')["files"]["selections.json.gz"]),
        scope="Actual Website points and memberships. Side tally is a strict point-versus-external-line diagnostic. Archived sportsbook mirror offers do not establish executable prices or venue action. Later snapshots report carried members separately. No W13 fitted forecasts.")
    write(report,payload)
    write(report.with_name("web-site.json"),site_rows(payload))
    return payload


def site_rows(report):
    rows=[]
    def add(stage, method, scope, cat, side, cap, x):
        def rename(native):
            return x.get(native)
        rows.append(dict(stage=stage,method=method,edition=scope,category=cat,side=side,capacity=cap,
            requested=rename("requested"),filled=rename("filled"),wins=rename("wins"),losses=rename("losses"),
            push=rename("pushes"),dnp=rename("statistical_dnp"),unknown=rename("unknown"),decided=rename("decided"),
            zero_snaps=rename("no_offensive_participation"),abstentions=rename("abstentions"),unfilled=rename("unfilled"),
            coverage_offers=rename("external_terms"),point_eligible=rename("eligible"),point_issued=rename("issued"),
            point_known=rename("known"),mae=rename("mae"),rmse=rename("rmse"),bias=rename("bias"),
            wins_per_requested=rename("wins_per_requested"),decided_accuracy=rename("decided_accuracy"),
            games=rename("games"),athletes=x.get("unique_athletes",x.get("athletes"))))
    for r in report["statistics"]:
        for cat,x in [("all",r),*((cat,r["by_category"][cat]) for cat in CATEGORIES)]:
            add("Ranked list" if cat=="all" else "Category composition of ranked list",
                r["edition"],r["edition"],cat,r["side"],r["capacity"],x)
    for r in report["original_ordinary_leans"]:
        add("Saved ordinary lean",r["edition"],r["edition"],r["category"],r["side"],None,r)
    for r in report["exact_line_directions"]:
        add("Strict point direction",r["method"],r["method"],r["category"],r["side"],None,r)
    for r in report["numerical"]:
        add("Point errors",r["method"],r["method"],r["category"],"all",None,r)
    return rows


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle",type=Path)
    parser.add_argument("sources",type=Path)
    parser.add_argument("report",type=Path)
    args=parser.parse_args()
    run(args.bundle,args.sources,args.report)
