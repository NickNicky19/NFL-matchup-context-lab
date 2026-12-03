"""Seek explicit gameday inactivity for previously unresolved statistical grades."""

import argparse
from collections import Counter
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import unicodedata

TEAMS = dict(
    zip(
        "cardinals falcons ravens bills panthers bears bengals browns cowboys broncos lions packers texans colts jaguars chiefs raiders chargers rams dolphins vikings patriots saints giants jets eagles steelers 49ers seahawks buccaneers titans commanders".split(),
        "ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LV LAC LAR MIA MIN NE NO NYG NYJ PHI PIT SF SEA TB TEN WAS".split(),
        strict=True,
    )
)
GAME_LINK = re.compile(
    r"(?:https://www.nfl.com)?/games/([a-z0-9]+)-at-([a-z0-9]+)-2026-reg-(\d+)(?:$|[?#])"
)
POSITION = re.compile(r"^(QB|RB|FB|HB|WR|TE)\s+(.+?)\s*$", re.I)


def key(text):
    return "".join(
        c.lower()
        for c in unicodedata.normalize("NFKD", text)
        if c.isascii() and c.isalnum()
    )


class Article(HTMLParser):
    def __init__(self, week):
        super().__init__()
        self.week = week
        self.game = self.team = self.tag = None
        self.parts = []
        self.rows = []
        self.covered = set()

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            match = GAME_LINK.fullmatch(dict(attrs).get("href") or "")
            if match and int(match[3]) == self.week:
                self.game = (TEAMS[match[1]], TEAMS[match[2]])
                self.team = None
        if tag in ("h3", "li"):
            self.tag, self.parts = tag, []
        if tag == "h3":
            self.team = None

    def handle_data(self, data):
        if self.tag:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "ul":
            self.team = None
        if self.tag != tag:
            return
        value = " ".join("".join(self.parts).split())
        if tag == "h3":
            team = TEAMS.get(value.lower())
            if team and self.game and team in self.game:
                self.team = team
        elif tag == "li" and self.team:
            self.covered.add((self.game, self.team))
            m = POSITION.match(value)
            if m:
                name, _, note = m[2].partition("(")
                self.rows.append(
                    (self.game, self.team, m[1].upper(), key(name), note.strip())
                )
        self.tag = None


def write(path, data):
    path.write_text(json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n")


def extract(directory, path, integrity):
    bios = json.loads((integrity / "sources/sleeper-bios.json").read_bytes())
    previous = json.loads((integrity / "result/provider-residuals.json").read_bytes())
    previous += json.loads((integrity / "result/defense-residuals.json").read_bytes())
    target_names = {
        key(bios[r["player_id"]]["full_name"])
        for r in previous
        if r["state"] == "unknown" and r["player_id"] in bios
    }
    rows = []
    for receipt in json.loads((directory / "live.json").read_bytes()):
        week = receipt["week"]
        body = (directory / f"w{week}.html").read_bytes()
        url = f"https://www.nfl.com/news/nfl-week-{week}-inactives-players-ruled-out-sunday-2026-season"
        if (
            sha256(body).hexdigest() != receipt["sha256"]
            or receipt["final_url"] != url
            or receipt["status"] != 200
        ):
            raise ValueError("Inactive article source binding failed")
        parser = Article(week)
        parser.feed(body.decode())
        parser.close()
        if len(parser.covered) < 10:
            raise ValueError("Missing named club lists")
        rows.append(
            dict(
                receipt=receipt,
                teams=sorted(parser.covered),
                entries=sorted(r for r in parser.rows if r[3] in target_names),
            )
        )
    write(path, rows)


EXPECTED_PROJECTION = "0d761c7d22998ff25a229a67f6f9a2144e982513fd86758b6996e4b50adda02b"
EXPECTED_PARENT = {
    "result/defense-residuals.json": "a9f76b9987c4c42f9abb1be7b8b5e393623bd4f2d1c8bdc2607f41b5bdda12d4",
    "result/provider-residuals.json": "8edc1ca5e7121489d967ecdc5ce26db004f2e13b7fff7cbc9f19a1f37dea7eda",
    "sources/final-events.json": "d9d1718729b5ac22bd7f179ebd3a6273ef2ea34922844004c9f2c38df95a6307",
    "sources/sleeper-bios.json": "621692cd14f348409acaa95c7b2a6dd1c1f53a5a90c3ae48aaa1fa49be1ebfc9",
}

IDENTITY_RECEIPT = "2f38afa111efbb8ce1f7f740abf95cb9104f70158251e9296e01b90fa8e9082a"


def verified_binding(receipt, row, cohort, article, matched):
    """An independent final identity decision has effect only on its exact original scopes."""
    if not receipt:
        return False
    keys = {
        "player": "player_id",
        "gsis": "gsis",
        "original_espn": "espn_id",
        "event": "event",
        "game": "game",
        "team": "team",
        "opponent": "opponent",
        "season": "season",
        "week": "week",
    }
    return (
        all(receipt[k] == row[v] for k, v in keys.items())
        and receipt["espn"]
        and receipt["cohort"] == cohort
        and row["category"] in receipt["categories"]
        and receipt["position"] == matched[2]
        and key(receipt["match_name"]) == matched[3]
        and receipt["event_status"] == "STATUS_FINAL"
        and receipt["edition"] == "statistical_dnp"
        and receipt["statistic"] is None
        and receipt["venue_settlement"] is None
        and receipt["original_article_sha256"] == article["receipt"]["sha256"]
        and receipt["article_collected_utc"] == article["receipt"]["collected_at"]
    )


def reconcile(directory, projection, private, public, adjudication):
    body = adjudication.read_bytes()
    if sha256(body).hexdigest() != IDENTITY_RECEIPT:
        raise ValueError("Unrecognized official identity adjudication")
    verified_identity = json.loads(body)

    def load(name):
        blob = (directory / name).read_bytes()
        if sha256(blob).hexdigest() != EXPECTED_PARENT[name]:
            raise ValueError("Original statistical source edition changed: " + name)
        return json.loads(blob)

    bios = load("sources/sleeper-bios.json")
    finals = load("sources/final-events.json")
    previous = load("result/provider-residuals.json")
    articles = projection.read_bytes()
    if sha256(articles).hexdigest() != EXPECTED_PROJECTION:
        raise ValueError("Official inactive projection changed")
    data = {p["receipt"]["week"]: p for p in json.loads(articles)}
    if sorted(data) != list(range(6, 13)):
        raise ValueError("Missing registered weekly article")
    assertions = []
    defensive = load("result/defense-residuals.json")
    for cohort, r in [("provider", v) for v in previous] + [
        ("defense", v) for v in defensive
    ]:
        if r["state"] != "unknown":
            continue
        w, p, t = r["week"], r["player_id"], r["team"]
        event = finals[r["event"]]
        season, week, away, home = r["game"].split("_")
        if (season, int(week), event["game"], event["status"], set(event["teams"])) != (
            "2026",
            w,
            r["game"],
            "STATUS_FINAL",
            {t, r["opponent"]},
        ):
            raise ValueError("Final event binding failed")
        game = ["LAR" if team == "LA" else team for team in (away, home)]
        if set(game) != {t, r["opponent"]}:
            raise ValueError("Club disagreement between game id and final event")
        article = data[w]
        covered = [game, t] in article["teams"]
        bio = bios.get(p, {})
        name = key(bio.get("full_name", ""))
        matches = [e for e in article["entries"] if e[:2] == [game, t] and e[3] == name]
        reason = (
            "Game/team absent from Sunday article"
            if not covered
            else "No exact player entry on this club list"
        )
        independent = len(matches) == 1 and verified_binding(
            verified_identity, r, cohort, article, matches[0]
        )
        if matches:
            reason = "Corroborated final statistical DNP"
            if len(matches) != 1 or matches[0][4]:
                reason = "Multiple entries or restricted/emergency designation"
            elif not (
                r["gsis"] and (r["espn_id"] or independent) and bio["player_id"] == p
            ) or ("conflict" in r["binding"].lower() and not independent):
                reason = "Unqualified player identity"
            elif (
                r["previous_native_positive"]
                or r["official_credited_components"]
                or any(
                    (r[k] or 0) > 0
                    for k in (
                        "offensive_snaps",
                        "defensive_snaps",
                        "special_teams_snaps",
                    )
                )
                or r["roster_starter"]
            ):
                reason = "Contradictory final participation"
        assertions.append(
            dict(
                cohort=cohort,
                week=w,
                event=r["event"],
                game=r["game"],
                player=p,
                gsis=r["gsis"],
                original_espn=r["espn_id"],
                espn=verified_identity["espn"] if independent else r["espn_id"],
                team=t,
                category=r["category"],
                previous="unknown",
                reason=reason,
                edition="dnp"
                if reason == "Corroborated final statistical DNP"
                else "unknown",
                statistic=None,
                article_sha256=article["receipt"]["sha256"],
                adjudication_sha256=IDENTITY_RECEIPT if independent else None,
                collection_utc=article["receipt"]["collected_at"],
            )
        )
    if len(
        {(i["cohort"], i["event"], i["player"], i["category"]) for i in assertions}
    ) != len(assertions):
        raise ValueError("Duplicate previously unresolved opportunity")
    write(private, assertions)
    native = [a for a in assertions if a["cohort"] == "defense"]
    assertions = [a for a in assertions if a["cohort"] == "provider"]
    write(
        public,
        dict(
            adjudication_sha256=IDENTITY_RECEIPT,
            defense_remaining=len(native),
            defense_dispositions=Counter(a["reason"] for a in native),
            edition="official-inactive-witness-v1",
            parent="statistical-completion-v3",
            provider_opportunities=8664,
            previous_numeric=7886,
            previous_dnp=608,
            previous_unknown=len(assertions),
            player_games=len({(a["event"], a["player"]) for a in assertions}),
            dispositions=Counter(a["reason"] for a in assertions),
            editions=Counter(a["edition"] for a in assertions),
            evidence_sha256=sha256(private.read_bytes()).hexdigest(),
            projection_sha256=sha256(projection.read_bytes()).hexdigest(),
            source_receipts=[p["receipt"] for p in data.values()],
            input_sha256={
                n: sha256((directory / n).read_bytes()).hexdigest()
                for n in (
                    "sources/sleeper-bios.json",
                    "sources/final-events.json",
                    "result/provider-residuals.json",
                    "result/defense-residuals.json",
                )
            },
            scope="Later retrospective final statistical DNP checks against retained original identities and named club/game. Absence from a list supplies no grade. Venue action and settlement unknown.",
        ),
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--capture", type=Path)
    for arg in ("projection", "integrity", "private", "public", "adjudication"):
        ap.add_argument("--" + arg, type=Path, required=True)
    args = ap.parse_args()
    if args.capture:
        extract(args.capture, args.projection, args.integrity)
    reconcile(
        args.integrity, args.projection, args.private, args.public, args.adjudication
    )
