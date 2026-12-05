"""Independent readback of normalized observations against their actual licensed source versions."""
from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from functools import lru_cache
import gzip
import hashlib
import json
import re
from zoneinfo import ZoneInfo


RAW = "e6694d240553b221806c6f9c8cd655997699017a3b4a8c0b3a91f07ea77396c2"
MARKETS = {"player_receptions": ("rec", "Receptions"), "player_rush_yds": ("rush_yd", "Rushing Yards"),
           "player_pass_yds": ("pass_yd", "Passing Yards"), "player_reception_yds": ("rec_yd", "Receiving Yards")}
BOOKS = frozenset("betmgm betonlineag betrivers betway bovada draftkings fanatics fanduel hardrock lowvig pinnacle".split())
TEAMS = dict(zip("Cardinals Falcons Ravens Bills Panthers Bears Bengals Browns Cowboys Broncos Lions Packers Texans Colts Jaguars Chiefs Raiders Chargers Rams Dolphins Vikings Patriots Saints Giants Jets Eagles Steelers 49ers Seahawks Buccaneers Titans Commanders".split(),
                 "ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LV LAC LA MIA MIN NE NO NYG NYJ PHI PIT SF SEA TB TEN WAS".split(), strict=True))
NY = ZoneInfo("America/New_York")


def require(condition, what):
    if not condition:
        raise ValueError(what)


def load(path):
    with gzip.open(path, "rt") as file:
        return json.load(file)


def records(path):
    with gzip.open(path, "rt") as file:
        yield from map(json.loads, file)


@lru_cache(maxsize=65536)
def instant(text):
    t = datetime.fromisoformat(text)
    require(t.utcoffset() is not None, "Unqualified time zone")
    return t.astimezone(timezone.utc)


def side_line(name, market, point):
    if name in ("Under", "Over"):
        return None if not point else (name.lower(), Fraction(point))
    matched = re.fullmatch(r"(\d+)\+ " + re.escape(MARKETS[market][1]), name)
    if matched:
        n = int(matched[1])
        if not point or Fraction(point) == n:
            return "at_least", Fraction(n)
    return None


def price(raw):
    try:
        n = Fraction(raw)
    except (ValueError, ZeroDivisionError, TypeError):
        return None
    return n.numerator if n.denominator == 1 and abs(n) >= 100 else None


def team(name):
    return {"LAR": "LA", "JAC": "JAX", "WSH": "WAS", "NOR":"NO"}.get(name, name)


def name_key(text):
    return re.sub("[^a-z]", "", re.sub(r" (?:jr\.?|sr\.?|ii|iii|iv|v)$", "", text.lower()))


def accepted_price(book, phase_prices):
    return next(iter(phase_prices)) if book in BOOKS and len(phase_prices) == 1 else None


def verify_observations(folder):
    raw_path = folder / "nfl-v1.csv.gz"
    with gzip.open(raw_path, "rb") as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == RAW, "Different licensed CSV")
    ids = load(folder / "identities.json.gz")
    calendar = {}
    for event, game in ids["games"].items():
        home, away = team(game["home_team"]), team(game["away_team"])
        kickoff = datetime.fromisoformat(game["gameday"] + "T" + game["gametime"]).replace(tzinfo=NY).astimezone(timezone.utc)
        calendar[game["gameday"], home, away] = (event, int(game["week"]), kickoff)
    roster = defaultdict(set)
    for row in ids["roles"]:
        roster[int(row["week"]), team(row["team"]), row["espn_id"]].add(
            (row["gsis_id"], row["position"], frozenset(name_key(n) for n in [row["full_name"], *row["authenticated_names"]])) )
    # Positive projections are indexed by each native ID. No producer normalization helper is imported.
    by_id = defaultdict(list)
    seen = set()
    prices = defaultdict(set)
    count = Counter()
    for row in records(folder / "observations.ndjson.gz"):
        require(not ({"resolution","actual","actual_value","resolved_at","grade"} & row.keys()), "Postgame field in blind input")
        stamp, kick = instant(row["quote_at"]), instant(row["scheduled_kickoff"])
        line = Fraction(row["line"])
        key = (row["book"], row["event"], row["athlete"], row["category"], row["period"], row["variant"], row["side"], line, stamp)
        require(key not in seen and row["ids"] and len(set(row["ids"])) == len(row["ids"]), "Duplicated quote or native source ID")
        require(stamp < kick and row["period"] == "full-game statistical", "Invalid quote period or cutoff")
        require(row["book"] != "prizepicks", "Previously evaluated PrizePicks edition duplicated")
        seen.add(key)
        count["normalized_observations"] += 1
        for oid in row["ids"]:
            by_id[str(oid)].append((key, row))
    emitted_ids = len(by_id)
    @lru_cache(maxsize=65536)
    def native_subject(raw_home, raw_away, start, player_id, native_name):
        home,away=TEAMS[raw_home.split()[-1]],TEAMS[raw_away.split()[-1]]
        game=calendar.get((instant(start).astimezone(NY).date().isoformat(),home,away))
        player=re.fullmatch(r"espn:(\d+)",player_id)
        if not game or not player:
            return None
        event,week,kick=game
        if abs(instant(start)-kick)>timedelta(minutes=30):
            return None
        found=[(side,gsis,position,names) for side in (away,home) for gsis,position,names in roster[week,side,player[1]]]
        if len(found)!=1:
            return None
        subject,gsis,pos,names=found[0]
        affix=re.fullmatch(r"(.+) \(([A-Z0-9]{2,4})\)",native_name)
        if affix and team(affix[2])!=subject:
            return None
        if name_key(affix[1] if affix else native_name) not in names:
            return None
        return event,gsis,kick

    with gzip.open(raw_path, "rt") as source:
        for raw in csv.DictReader(source):
            count["raw_source_rows"] += 1
            if raw["bookmaker"] == "prizepicks":
                count["existing_prizepicks_rows"] += 1
                continue
            count["raw_other_platform_rows"] += 1
            links = by_id.pop(raw["outcome_id"], [])
            # Examine both accepted and excluded sources; re-create every eligible dated side/line per native row.
            subject=native_subject(raw["home_team"],raw["away_team"],raw["commence_time"],raw["player_id"],raw["player_name"])
            eligible=set()
            reversed_clock=raw["opening_at"] and raw["closing_at"] and instant(raw["opening_at"])>instant(raw["closing_at"])
            if subject and not raw["dfs_odds_type"] and not reversed_clock:
                event,gsis,kick=subject
                for phase in ("opening","closing"):
                    ts=raw[phase+"_at"]
                    value=side_line(raw["outcome_name"],raw["market"],raw[phase+"_point"])
                    if ts and value and instant(ts)<kick:
                        side,x=value
                        variant="milestone" if side=="at_least" else "over-under"
                        eligible.add((raw["bookmaker"],event,gsis,MARKETS[raw["market"]][0],"full-game statistical",variant,side,x,instant(ts)))
            require(eligible=={k for k,_ in links}, "Raw-to-normalized inclusion or exclusion differs")
            if not links:
                count["independently_excluded_native_rows"]+=1
                continue
            require(raw["sport_key"] == "football_nfl" and raw["market"] in MARKETS, "Incorrect sport or native statistic")
            start = instant(raw["commence_time"])
            home, away = (TEAMS[raw[k].split()[-1]] for k in ("home_team", "away_team"))
            event, week, kick = calendar[start.astimezone(NY).date().isoformat(), home, away]
            require(abs(start - kick) <= timedelta(minutes=30), "Kickoff disagreement")
            player = re.fullmatch(r"espn:(\d+)", raw["player_id"])
            require(player is not None, "Unqualified player namespace")
            opening, closing = raw["opening_at"], raw["closing_at"]
            require(not (opening and closing) or instant(opening) <= instant(closing), "Reversed raw phase clocks")
            for key, row in links:
                require(row["book"] == raw["bookmaker"] and row["event"] == event and row["week"] == week
                        and row["category"] == MARKETS[raw["market"]][0], "Wrong book, game, week or statistic")
                require(instant(row["scheduled_kickoff"]) == kick and {team(row["team"]),team(row["opponent"])} == {home,away},
                        "Wrong kickoff or teams")
                require(str(row["espn_player"]).removeprefix("espn:") == player[1], "Different native athlete")
                candidates = roster[week, home, player[1]] | roster[week, away, player[1]]
                native_name = raw["player_name"]
                affix = re.fullmatch(r"(.+) \(([A-Z0-9]{2,4})\)", native_name)
                if affix:
                    require(team(affix[2]) == row["team"], "Conflicting publisher team suffix")
                    native_name = affix[1]
                require(len(candidates) == 1 and any(gsis==row["athlete"] and pos==row["position"] and name_key(native_name) in names
                        for gsis,pos,names in roster[week,team(row["team"]),player[1]]), "Wrong historical athlete, team, name or position")
                require(row["source_event"]==raw["event_id"] and not raw["dfs_odds_type"], "Incorrect native fixture or tier")
                require((row["side"] == "at_least") == (row["variant"] == "milestone"), "Wrong native threshold contract")
                matched = []
                versions = []
                for phase in ("opening", "closing"):
                    t = raw[phase + "_at"]
                    if t and instant(t) == key[-1] and side_line(raw["outcome_name"],raw["market"],raw[phase+"_point"]) == (key[-3],key[-2]):
                        versions.append([phase,raw["outcome_id"],raw[phase+"_price"]])
                        matched.append(price(raw[phase+"_price"]))
                require(matched and sorted(versions)==sorted(v for v in row["versions"] if v[1]==raw["outcome_id"]),
                        "Missing exact native edition/price clock/side/threshold")
                prices[key].update(matched)
                count["native_ids_resolved_at_exact_quote"] += 1
    require(not by_id, "Native quote IDs missing from original file")
    for row in records(folder / "observations.ndjson.gz"):
        key = (row["book"],row["event"],row["athlete"],row["category"],row["period"],row["variant"],row["side"],
               Fraction(row["line"]),instant(row["quote_at"]))
        require(accepted_price(row["book"], prices[key]) == row["price_american"], "Price assigned to wrong edition or market")
        if row["price_american"] is not None:
            count["observation_prices_independently_rebuilt"] += 1
    count["represented_native_ids"] = emitted_ids
    return dict(sorted(count.items()))
