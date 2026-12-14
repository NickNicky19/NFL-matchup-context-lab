"""Owner-local, immutable Section 86 delta. No acquisition, forecasting or publication.

Run python -m lab.s86_exchange /absolute/owner/evidence. All input paths in the
manifest are relative to the owner's evidence root unless prefixed by repo/.
Only the aggregate receipt is suitable for public review.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import timedelta
from fractions import Fraction as F
from pathlib import Path
from tempfile import TemporaryDirectory

from .s77_forward import offered
from .s82_eval import MARKET, SUBJECT, implied, paired_probability, stamp
from .s82_sources import MARKETS, source_rows
from .s82_sources_prior import BOOKS, SAMPLE, real_table
from .selection_policy import digest, encoded

REPO = Path(__file__).resolve().parents[1]
W14 = "section78/forward/weekly/2026/w14"
PORTABLE = "section85/grades/portable"
ARCHIVE = "e6694d240553b221806c6f9c8cd655997699017a3b4a8c0b3a91f07ea77396c2"
S83 = "9ca9ee6a4d8b24a10b288b3a28a6d7c7009c6c79c285735b950a789048f6ef0f"
ACCESS = {
    "scope": "Owner-local research only. No public case rows or outbound delivery.",
    "licensed": "PropLine (prop-line.com) via andyt338 and Hugging Face under CC BY 4.0. See credit.json. Adjustments include time, identity and price normalization and independent statistical grades.",
    "restricted": "EndzoneAPI and The Odds Gap. Keep originals, prices, terms and linked cases in place, no redistributed feed. Local source and row bindings only.",
    "owner": "Owner-restricted. Local quotes, observations, source multipliers, forecasts and grades remain subject to original terms. No licensed third-party originals or protected model parameters.",
    "clock": "Quote observations can predate a cutoff. Never infer that terms remained open, or that the two sides were available together if clocks differ. Board, commit and issue times do not substitute for a venue quote time.",
    "value": "conditional_net_per_unit assumes participation, a standalone executable quote, no costs and refund on equality. Pre-cost sensitivity only. Absent a qualified price or law the scenario is null. No net-after-cost finding, settlement, accepted entry or return. Source multipliers are never standalone prices.",
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path, unpack=False):
    h = hashlib.sha256()
    with (gzip.open if unpack else open)(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def value(law, side, american):
    """Evaluate a signed conditional sensitivity only, in exact arithmetic."""
    odds = implied(american)
    if odds is None or law is None:
        return None
    low, tie, high = map(F, law)
    check(min(low, tie, high) >= 0 and low + tie + high == 1, "invalid law")
    check(side in ("over", "under", "at_least"), "unsupported side")
    if side == "at_least":
        check(tie == 0, "milestone requires shifted half-step law")
    win, lose = (low, high) if side == "under" else (high, low)
    return win * (1 / odds - 1) - lose


def sign(x):
    return "unavailable" if x is None else "positive" if x > 0 else "negative" if x < 0 else "zero"


def key(row, side, when):
    return (tuple(row[k] for k in SUBJECT), F(row["line"]), side, stamp(when),
            stamp(row.get("kickoff") or row["scheduled_kickoff"]))


def validate_quote(r, side, obs, index):
    when = obs.get("at") or obs["quote_at"]
    tick, cutoff = stamp(when), stamp(r["cutoff"])
    k = key(r, side, when)
    check(cutoff - timedelta(days=1) <= tick <= cutoff < k[-1], "stale, late or elapsed")
    rows = index[k]
    check(rows and sorted({i for t in rows for i in t["ids"]}) == sorted(obs["ids"]),
          "quote evidence mismatch")
    prices = {t.get("price_american") for t in rows}
    price = next(iter(prices)) if len(prices) == 1 else None
    check(price == obs.get("price_american"), "ambiguous or changed price")


def validate_market(r):
    quotes = r["observations"]
    line = F(r["line"])
    check(set(quotes) == set(r["sides"]), "inconsistent offered directions")
    check(F(r["law_threshold"]) == line - (F(1, 2) if r["variant"] == "milestone" else 0),
          "wrong threshold")
    paired = paired_probability(r["book"], line, quotes)
    check((list(map(str, paired)) if paired else None) == r["laws"].get(MARKET),
          "unmatched same-instant paired price")
    return paired is not None


def align(ids, grade):
    check(len(ids) == len(set(ids)) and digest(ids) == grade["case_identity_sha256"],
          "wrong outcome cohort or order")
    return dict(zip(ids, grade["units"], strict=True))


class Exchange:
    def __init__(self, root, out):
        self.root, self.out = root, out
        self.inputs, self.totals = {}, {}

    def path(self, name):
        p = REPO / name[5:] if name.startswith("repo/") else self.root / name
        if name not in self.inputs:
            self.inputs[name] = {"bytes": p.stat().st_size, "sha256": sha(p)}
        return p

    def data(self, name):
        p = self.path(name)
        with (gzip.open if p.suffix == ".gz" else open)(p, "rb") as f:
            return json.load(f)

    def rows(self, name):
        with gzip.open(self.path(name), "rb") as f:
            for line in f:
                yield json.loads(line)

    def save(self, name, rows):
        path = self.out / (name + ".ndjson.gz")
        counter = 0
        with path.open("xb") as dst, gzip.GzipFile(filename="", mode="wb", fileobj=dst,
                                                  mtime=0, compresslevel=4) as f:
            for row in rows:
                f.write(encoded(row))
                counter += 1
        self.totals[name] = counter

    def licensed(self):
        lock = self.data("section82/prop/source-lock.json")
        path = self.path("section82/prop/nfl-v1.csv.gz")
        check(sha(path, True) == ARCHIVE and sha(path) == lock["private_inputs"][path.name],
              "changed PropLine source")
        credit = {k: lock[k] for k in ("catalog", "publisher", "license", "release")}
        credit["changes"] = ACCESS["licensed"]
        (self.out / "credit.json").write_bytes(encoded(credit))
        # Preserve all original fields, including undated multipliers, failed joins
        # and supplier assertions, outside the normalized and verified populations.
        with gzip.open(path, "rt", newline="") as f:
            count = Counter()

            def assertions():
                for i, r in enumerate(csv.DictReader(f), 2):
                    if r["payout_multiplier"]:
                        count[r["bookmaker"]] += 1
                    yield dict(r, source_row=i, multiplier_at=None, qualified=False)

            self.save("licensed_assertions", assertions())
        self.totals["untimed_multipliers"] = count
        pp = self.data("section81a/archive-check/qualified-terms.json.gz")
        self.save("licensed_pp", pp)
        by_key = defaultdict(list)
        for r in pp:
            by_key[key(dict(r, book="prizepicks"), r["side"], r["quote_at"])].append(r)
        labels = {r["case"]: r for r in self.rows("section81a/recovered/labels.ndjson.gz")}

        def pp_join():
            for r in self.rows("section81a/recovered/amended-predictions.ndjson.gz"):
                for side, obs in r["quotes"].items():
                    validate_quote(dict(r, book="prizepicks"), side, obs, by_key)
                yield dict(r, book="prizepicks", statistical=labels.pop(r["case"]),
                           conditional_net_per_unit=None, financial_ev=None, settlement=None)

        self.save("pp_history", pp_join())
        check(not labels, "orphan PP outcomes")
        del pp
        by_key.clear()
        # Keep just the observation keys needed by the frozen forecasts in RAM.
        predictions = list(self.rows("section82/evaluation/predictions.ndjson.gz"))
        targets = {key(r, side, obs["quote_at"]) for r in predictions
                   for side, obs in r["observations"].items()}
        prices = Counter()
        # Count simultaneous ordinary pairs over the observed population, even
        # when no forecast survives the original latest-side selection.
        pairs = defaultdict(dict)

        def normalized():
            for r in self.rows("section82/prop/observations.ndjson.gz"):
                k = key(r, r["side"], r["quote_at"])
                check(k[-2] < k[-1], "late observed term")
                if k in targets:
                    by_key[k].append(r)
                prices[r["price_status"]] += 1
                if r["variant"] == "over-under" and r["price_american"] is not None:
                    group = pairs[k[:2] + k[3:]]
                    side = r["side"]
                    if side in group:
                        check(r["price_american"] == group[side]["price_american"],
                              "conflicting simultaneous side prices")
                    group[side] = {x: r[x] for x in ("quote_at", "price_american", "ids")}
                yield r

        self.save("licensed_observations", normalized())
        self.totals["price_status"] = prices

        def market():
            for (identity, line, tick, kickoff), quotes in pairs.items():
                p = paired_probability(identity[0], line, quotes)
                if p:
                    yield dict(zip(SUBJECT, identity)) | dict(
                        line=str(line), observed=tick.isoformat(), kickoff=kickoff.isoformat(),
                        observations=quotes, less_equal_more=list(map(str, p)))

        self.save("observed_half_line_pairs", market())
        pairs.clear()
        labels = {r["case"]: r for r in self.rows("section82/evaluation/labels-v2.ndjson.gz")}
        signs, matched = defaultdict(Counter), Counter()
        graded = defaultdict(list)

        def forecast_join():
            for r in predictions:
                if validate_market(r):
                    matched[r["frame"]] += 1
                    state = labels[r["case"]]["state"]
                    if r["frame"] == "weekly-standard" and state in ("over", "under"):
                        event = r["category"], r["event"], r["athlete"]
                        graded[event].append([(F(r["laws"][model][2]) - int(state == "over")) ** 2
                                              for model in ("player-shrink8", MARKET)])
                scenarios = {}
                for side, obs in r["observations"].items():
                    validate_quote(r, side, obs, by_key)
                    scenarios[side] = {}
                    for model, law in r["laws"].items():
                        x = value(law, side, obs["price_american"])
                        signs[model][sign(x)] += 1
                        scenarios[side][model] = None if x is None else str(x)
                yield dict(r, statistical=labels.pop(r["case"]),
                           conditional_net_per_unit=scenarios, financial_ev=None, settlement=None)

        self.save("september_history", forecast_join())
        check(not labels, "orphan S82 outcomes")
        self.totals.update(conditional_sensitivity=signs, paired_forecasts=matched)
        monthly = {}
        for cat in sorted({"all", *(key[0] for key in graded)}):
            sub = [v for k, v in graded.items() if cat in ("all", k[0])]
            results = [round(sum(sum(float(row[i]) for row in v) / len(v)
                                 for v in sub) / len(sub), 8) for i in (0, 1)]
            monthly[cat] = dict(terms=sum(map(len, sub)), events=len(sub),
                                player_brier=results[0], market_brier=results[1])
        self.totals["weekly_decided_pairs"] = monthly
        for source in ("outcomes", "outcomes-v2", "participation-amendments",
                       "supplier-amendments", "timed-amendments"):
            self.save(source, self.rows("section82/prop/" + source + ".ndjson.gz"))

    def restricted(self):
        # Validate in place only. Never republish publisher rows, lines or prices.
        folder = "section82/sources/"
        endzone = {(SAMPLE, i): r for i, r in enumerate(source_rows(
            self.path(folder + "endzone-sample.body.gz"), SAMPLE), 2)}
        endzone.update({(BOOKS, i): r for i, r in enumerate(real_table(
            self.path(folder + "endzone-books.body.gz")), 1)})
        scores = {r["case"]: r for r in self.rows(folder + "prior-case-metrics.ndjson.gz")}

        prior_sensitivity, october_sensitivity = defaultdict(Counter), defaultdict(Counter)

        def prior():
            for r in self.rows(folder + "prior-predictions.ndjson.gz"):
                raw = endzone[r["source"], r["source_row"]]
                check((raw["game_id"], raw["gsis_id"], MARKETS[raw["market"]], raw["bookmaker"],
                       F(str(raw["line"])), stamp(raw["captured_at"])) ==
                      (r["event"], r["athlete"], r["category"], r["book"], F(r["line"]),
                       stamp(r["quote_at"])) and stamp(r["quote_at"]) < stamp(r["kickoff"]),
                      "Endzone quote mismatch")
                a, b = (implied(int(raw[k])) for k in ("over_odds", "under_odds"))
                check(a / (a + b) == F(r["more"]["book-paired-price"]), "Endzone odds mismatch")
                for label, over in r["more"].items():
                    law = [1 - F(over), 0, F(over)]
                    for side in ("over", "under"):
                        x = value(law, side, int(raw[side + "_odds"]))
                        prior_sensitivity[label][sign(x)] += 1
                yield dict(case=r["case"], edition=r["source"], ordinal=r["source_row"],
                           prediction=digest(r), statistical=digest(scores.pop(r["case"])),
                           paired=True, financial_ev=None)

        self.save("prior_in_place", prior())
        check(not scores, "unmatched 2025 grades")
        oct_terms = defaultdict(list)
        for r in self.rows(folder + "odds-gap-terms.ndjson.gz"):
            oct_terms[key(r, r["side"], r["quote_at"])].append(r)
        self.totals["october_observations"] = sum(map(len, oct_terms.values()))
        labels = {r["case"]: r for r in self.rows("section82/evaluation/october-labels.ndjson.gz")}

        def october():
            for r in self.rows("section82/evaluation/october-predictions.ndjson.gz"):
                check(r["sides"] == ["over"], "unregistered opposite side")
                validate_market(r)
                obs = r["observations"]["over"]
                real = oct_terms[key(r, "over", obs["quote_at"])]
                check(real and sorted({i for t in real for i in t["ids"]}) == sorted(obs["ids"]),
                      "October evidence mismatch")
                check(stamp(r["cutoff"]) - timedelta(days=1) <= stamp(obs["quote_at"])
                      <= stamp(r["cutoff"]) < stamp(r["scheduled_kickoff"]), "October clock")
                prices = {t["price_american"] for t in real if not t["exchange"]}
                price = next(iter(prices)) if len(prices) == 1 and all(not t["exchange"] for t in real) else None
                for label, law in r["laws"].items():
                    october_sensitivity[label][sign(value(law, "over", price))] += 1
                yield dict(case=r["case"], evidence=list(map(digest, real)), prediction=digest(r),
                           statistical=digest(labels.pop(r["case"])), paired=False,
                           financial_ev=None)

        self.save("october_in_place", october())
        check(not labels, "orphan October outcomes")
        self.totals.update(prior_conditional=prior_sensitivity, october_conditional=october_sensitivity)

    def sleeper(self, name, source_dir, issues, grid=None):
        receipt = self.data(source_dir + "/native-regular.receipt.json")
        source = source_dir + "/native-regular.json.gz"
        check(sha(self.path(source), True) == receipt["sha256"], "changed native bytes")
        observed = receipt["observed"]
        packets = {k: self.data(v) for k, v in issues.items()}
        first = next(iter(packets.values()))
        ids = [c["offer_id"] for c in first["cases"]]
        check(len(ids) == len(set(ids)), "duplicate native term in one origin")
        indexed = {k: {r["offer_id"]: r for r in v["cases"]} for k, v in packets.items()}
        for k, packet in packets.items():
            check(set(indexed[k]) == set(ids) and len(packet["cases"]) == len(ids),
                  "wrong shared scope")
        if grid:
            packet = self.data(grid + "/packet.json.gz")
            check(packet["ordered_offer_ids"] == ids and
                  packet["features_sha256"] == sha(self.path(grid + "/features.npz")),
                  "grid parent mismatch")
            packets["grid"] = packet
        if name == "dec04":
            labels = self.data("section86/grades/reviewed-earlier-labels.json.gz")
            retained = {t["offer_id"]: [t["state"], t["actual"]] for t in labels}
            check(len(labels) == len(ids) and set(retained) == set(ids), "earlier labels")
            adjustments = self.data("section86/credit/against-new-private.json")
            withheld = set(tuple(r[:3]) for r in adjustments["supplement_adjustments"])
            native = {t["offer_id"]: (["unresolved", None] if
                      (t["game"], t["team"], t["gsis"]) in withheld else retained[t["offer_id"]])
                      for t in first["cases"]}
            summary = self.data("section86/credit/against-new.json")["earlier"]
            check(digest(labels) == summary["prior_label_commitment"]
                  and Counter(v[0] for v in native.values()) == summary["native_counts"],
                  "earlier native grade mismatch")
            grades = {"supplemental": retained, "native": native}
        elif name == "dec06":
            check(sha(self.path(issues["s83"]), True) == S83, "changed S83 bytes")
            grades = {}
            for scope in ("sleeper", "reconciled"):
                edition = self.data(PORTABLE + "/grade-" + scope + ".json.gz")
                check(edition["issue_sha256"] == S83 and set(edition["units"]) == set(ids),
                      "wrong S83 grade scope")
                grades[scope] = edition["units"]
        else:
            grades = {k: align(ids, self.data("section86/credit/" + k + ".json"))
                      for k in ("native", "supplemental")}
        # Rejoin by option IDs against original source bytes. Reuse original player
        # and game mappings. This is not a second independent roster adjudication.
        by_option = {}
        for i, group in enumerate(self.data(source)):
            if group.get("sport") == "nfl":
                for option in group.get("options") or []:
                    token = str(option.get("line_id"))
                    check(token not in by_option, "duplicate option ID")
                    by_option[token] = (i, group)
        candidates = defaultdict(list)
        for rowno, group in by_option.values():
            if len(group.get("options") or []) != 2:
                continue
            pair = {o.get("outcome"): {"id": str(o.get("line_id")),
                                      "source_multiplier": float(o.get("payout_multiplier") or 0)}
                    for o in group["options"]}
            if set(pair) == {"over", "under"}:
                for token in (digest(pair), digest([pair[s]["id"] for s in ("over", "under")])):
                    if rowno not in candidates[token]:
                        candidates[token].append(rowno)
        groups = self.data(source)
        self.totals[name + "_grades"] = {k: Counter(x[0] for x in v.values())
                                         for k, v in grades.items()}
        bindings = {k: dict(issued_at=v["issued_at"], issue_sha256=sha(self.path(
            issues[k] if k != "grid" else grid + "/packet.json.gz"), True))
                    for k, v in packets.items()}
        self.totals[name + "_bindings"] = bindings

        def terms():
            for r in first["cases"]:
                oid = r["offer_id"]
                token = r.get("option_commitment") or digest(r["options"])
                check(len(candidates[token]) == 1, "missing or ambiguous original group")
                rowno, = candidates[token]
                group = groups[rowno]
                gid = str(group["game_id"])
                games = {gid: dict(sleeper_game=gid, home=r["team"], away=r["opponent"],
                                   game=r["game"], event=r["event"], kickoff=r["kickoff"])}
                # Use the actual away/home order encoded in the game key.
                games[gid]["away"], games[gid]["home"] = r["game"].split("_")[-2:]
                roster = {(r["player"], r["team"], r["role"]): {r["gsis"]}}
                native, reason = offered(group, games, roster, observed, week=r["week"])
                check(native and native["offer_id"] == oid, reason or "native identity")
                option_ids = {s: v["id"] for s, v in native["options"].items()}
                for packet in packets.values():
                    check(stamp(observed) <= stamp(packet["issued_at"]) < stamp(r["kickoff"]),
                          "source or kickoff clock mismatch")
                forecasts = {}
                for k, cases in indexed.items():
                    case = cases[oid]
                    expected = dict(native, option_ids=option_ids,
                                    option_commitment=digest(native["options"])
                                    if k == "s83" else digest([option_ids["over"], option_ids["under"]]))
                    check(all(case[key] == expected[key] for key in case.keys() & expected.keys()),
                          "changed source or issue terms " + k)
                    forecasts[k] = {key: val for key, val in case.items() if key not in expected}
                yield dict(native, scope=name, origin=receipt["sha256"], group_index=rowno,
                           native_game=gid, forecasts=forecasts, statistical={
                               k: v[oid] for k, v in grades.items()},
                           conditional_net_per_unit=None, financial_ev=None, settlement=None)

        self.save(name, terms())
        self.save(name + "_packets", (dict(key=k, **bindings[k], metadata={
            a: b for a, b in v.items() if a != "cases"}) for k, v in packets.items()))

    def issues(self):
        self.sleeper("dec04", "section77/forward/current-intake",
                     {"s77": "section77/forward/issued.json.gz",
                      "s78": "section78/forward/issued.json.gz",
                      "transport": "section78/forward/transport-issued.json.gz",
                      "carryover": "section78/carryover/forward-issued.json.gz"},
                     "section78/forward/grid")
        self.sleeper("dec06", "section83/future/origin",
                     {"s83": "section83/future/issue.json.gz"})
        self.sleeper("dec09", W14 + "/sources/2026-12-09T21-47-08.063863+00-00",
                     {f"s{i}": f"section{i}/forward/weekly/2026/w14/issued.json.gz"
                      for i in (78, 79, 80, 84)}, W14 + "/grid")

    def history(self):
        source = self.path("section86/common/evidence/NFL_observations.sqlite")
        uri = source.resolve().as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("pragma trusted_schema=off")
            db.execute("pragma query_only=on")
            check(db.execute("pragma integrity_check").fetchone()[0] == "ok", "audit database")
            self.save("observed_boards", (dict(r) for r in db.execute("select * from board order by sha")))
            self.totals["observations_by_venue"] = [dict(r) for r in db.execute("""
                select venue, count(*) as observations,
                sum(pre_by_board_clock) as early_by_board_only,
                count(venue_timestamp_utc) as venue_clock,
                count(over_multiplier) as over_multiplier,
                count(under_multiplier) as under_multiplier, count(price_ev) as ev
                from review group by 1 order by 1""")]
            # Read-only index. Bind the entire original row by commitment.
            # Do not attach a later Website point to a different board revision.
            self.totals["sleeper_multiplier_changes_by_board_clock"] = db.execute("""
                select count(*) from (select 1 from review
                where venue='Sleeper' and pre_by_board_clock=1
                group by game_id,player_id,metric,threshold
                having count(distinct quote(over_multiplier)||'/'||quote(under_multiplier)) > 1)
            """).fetchone()[0]
            self.save("observed_index", (
                dict({k: r[k] for k in ("sha", "venue", "game_id", "player_id", "metric",
                                         "season", "week", "board_created", "git_commit_utc",
                                         "team", "opponent", "kickoff", "state", "kind", "threshold",
                                         "provider_point", "website_point", "primary_venue", "primary_line",
                                         "primary_lean", "dk_open", "eligibility",
                                         "pre_by_board_clock", "over_multiplier", "under_multiplier",
                                         "venue_timestamp_utc", "mismatched_threshold")},
                     row_sha256=digest(dict(r)), financial_ev=None)
                for r in db.execute("select * from review order by sha, game_id, player_id, metric, venue")))
        labels = {r["offer_id"]: r for r in self.rows("section77/intake/labels.ndjson.gz")}
        indices = {r["offer_id"]: r for r in self.rows("section77/windows/offer-index.ndjson.gz")}
        editions, scopes, identifiers = Counter(), Counter(), set()

        def previous():
            for row in self.rows("section77/intake/offers.ndjson.gz"):
                k = row["offer_id"]
                idx = indices.pop(k)
                check(all(idx[field] == row[field] for field in
                          ("edition", "game", "book", "gsis", "category", "line", "period")),
                      "changed historical case")
                identifiers.add(idx["case_id"])
                editions[row["edition"]] += 1
                yield dict(row, case_id=idx["case_id"], statistical=labels.pop(k),
                           conditional_net_per_unit=None, financial_ev=None)

        self.save("website_historical", previous())
        check(not labels and not indices, "unmatched Website records")
        self.totals["website_editions"] = editions
        for file, name, pk in (
            ("section78/mixtures/forecasts", "mix", 0),
            ("section78/mixtures/exact-scores", "mix_exact", 0),
            ("section79/residual/residual-forecasts", "residual", "case_id"),
        ):
            def historical():
                for r in self.rows(file + ".ndjson.gz"):
                    check(r[pk] in identifiers, "historical offer key mismatch")
                    yield r
            self.save(name, historical())

        def census():
            for i, row in enumerate(self.rows("section81a/market/projections/native-terms.ndjson.gz"), 1):
                scope = row["source_scope"]
                scopes[scope] += 1
                # C private forecasts, external feeds and descriptive thresholds
                # must never leave their original owner scope.
                yield dict(source_scope=scope, ordinal=i, row_sha256=digest(row))

        self.save("term_index", census())
        self.totals["term_scopes"] = scopes
        games = self.data("section85/games/game-inputs.json")
        self.path("section85/games/independent-check.json")
        self.save("game_editions", (dict(r, venue_timestamp=None, financial_ev=None,
                                         executable_same_book_confirmed=False)
                                    for r in games["games"]))
        self.save("w13_editions", self.data("section85/webprops/graded-cases.json.gz")["ordinary"])

    def references(self):
        for name in (
            "section77/windows-exact/window-predictions.ndjson.gz",
            "section78/carryover/offers.ndjson.gz", "section78/carryover/forecasts.ndjson.gz",
            "section78/carryover/labels.ndjson.gz", "section78/mixtures/grade-join.ndjson.gz",
            "section79/selection/native-inputs.ndjson.gz", "section79/selection/native-orders.ndjson.gz",
            "section80/policy/universe.ndjson.gz", "section80/policy/orders.ndjson.gz",
            "section80/policy/statistical/universe.ndjson.gz", "section80/policy/statistical/orders.ndjson.gz",
            "section81/saved/saved-native-values.ndjson.gz", "section81/saved/saved-labels.ndjson.gz",
            "section81a/recovered/amended-orders.ndjson.gz",
            "section82/evaluation/labels.ndjson.gz", "section82/evaluation/orders.ndjson.gz",
            "section82/evaluation/october-labels-edition-1.ndjson.gz", "section82/evaluation/october-orders.ndjson.gz",
            "section82/sources/odds-gap-labels.ndjson.gz", "section82/sources/gap-terms.body.gz",
            "section82/sources/endzone-rights.body.gz", "section82/sources/supplemental-scorer-yes-observations.ndjson.gz",
            "section82/sources/publisher-display-audit.ndjson.gz", "section82/capture/publisher-issue.json",
            "section82/editorial-shadow/issue.json", "section83/max/frozen-forecasts.ndjson.gz",
            "section83/max/qualified-grades.ndjson.gz", "section84/evaluation/evaluation.json",
            "section85/webprops/source-lock.json", "section85/punts/named-card-grade.csv",
            "section85/punts/team-grade.csv", "section86/common/evidence/wr_results.json",
            "section86/grades/w13.json", "section86/credit/against-old.json",
        ):
            self.path(name)
        for p in sorted((self.root / PORTABLE / "chain-delta").rglob("*.json")):
            self.path(p.relative_to(self.root).as_posix())
        contracts = {}
        for folder in ("77", "78", "79", "80", "81", "81a", "82", "83", "84", "85"):
            for p in sorted((REPO / "reports" / ("section" + folder)).glob("*.json")):
                if p.stem.endswith(("registration", "contract", "contracts", "protocol")):
                    name = "repo/" + p.relative_to(REPO).as_posix()
                    contracts[name] = self.data(name)
        check("repo/reports/section82/market-contracts.json" in contracts, "missing market contracts")
        (self.out / "contract_book.json").write_bytes(encoded(contracts))

    def finish(self):
        files = {p.name: dict(bytes=p.stat().st_size, sha256=sha(p)) for p in sorted(self.out.iterdir())}
        manifest = dict(schema="lab-to-multisport/86.2", access=ACCESS, inputs=self.inputs,
                        outputs=files, counts=self.totals, transmitted=False, settled=0)
        m = self.out / "private_manifest.json"
        m.write_bytes(encoded(manifest))
        receipt = dict(schema=manifest["schema"], manifest_sha256=sha(m),
                       files=len(files), bytes=sum(i["bytes"] for i in files.values()),
                       inputs=len(self.inputs), transmitted=False, verified_settlements=0,
                       counts={k: v for k, v in self.totals.items() if not k.endswith("_bindings")})
        (self.out / "aggregate.json").write_bytes(encoded(receipt))
        return receipt


def verify(folder, expected):
    """Physical output readback. Upstream verification requires the owner store."""
    manifest = folder / "private_manifest.json"
    check(sha(manifest) == expected, "unexpected manifest")
    data = json.loads(manifest.read_bytes())
    for name, row in data["outputs"].items():
        path = folder / name
        check(path.parent == folder and not path.is_symlink() and
              row == dict(bytes=path.stat().st_size, sha256=sha(path)), "payload mismatch")
        if name.endswith(".ndjson.gz"):
            with gzip.open(path, "rb") as f:
                check(sum(1 for _ in f) == data["counts"][name[:-10]], "payload count mismatch")


def build(root):
    root = root.resolve()
    check(not root.is_relative_to(REPO), "private root inside repository")
    base = root / "section86" / "exchange"
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(dir=base) as staging:
        out = Path(staging)
        x = Exchange(root, out)
        x.references()
        x.issues()
        x.restricted()
        x.history()
        x.licensed()
        receipt = x.finish()
        key = receipt["manifest_sha256"]
        verify(out, key)
        destination = base / key
        if not destination.exists():
            out.rename(destination)
        verify(destination, key)
        check((destination / "aggregate.json").read_bytes() == encoded(receipt), "changed receipt")
        return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    print(encoded(build(parser.parse_args().evidence)).decode(), end="")
