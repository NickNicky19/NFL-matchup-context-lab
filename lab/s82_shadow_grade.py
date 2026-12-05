"""Grade the one-game publisher-threshold statistical issue in the established owner-local lane."""
import argparse
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from . import a5_inactives, rs_extremes, rs_extremes_grade, rs_source, s77_grade
from . import s77_owner_refresh as github
from .evaluate import instant
from .rs_period_ranks_roles import correct_roles
from .s78_forward import private
from .selection_policy import digest, encoded
from .sources import git_blob, immutable_write

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports/section82"
COMMIT = "b6057719dc56c1d2e2325681f84177a2cb72e2cd"
COMMITMENT = "a2e28a3c12256d95decc0a9ff081aa574878b5a653d2f92a3991e0a066bceda1"
REGISTRATION = "4148b83cf84b219427a3798129ce0db65335edf9e65df4fd569e826012d883ee"
WITNESS = "540213b0f5bd73877f2fee1c34f02d12f512730cb6ab19bb8b5e9fb6275307e6"
CATEGORIES = {"rush_yd", "rec_yd", "receiver_longest"}
KNOWN = {"known", "no catch", "statistical DNP"}


def read(path):
    return json.loads(path.read_bytes())


def require(test, message):
    if not test:
        raise ValueError(message)


def frozen(packet_path):
    packet_bytes = private(packet_path).read_bytes()
    body = (REPORT / "publisher-issue-commitment.json").read_bytes()
    public = json.loads(body)
    witness_bytes = (REPORT / "publisher-issue-readback.json").read_bytes()
    require(sha256(witness_bytes).hexdigest() == WITNESS, "Changed independent pregame readback")
    witness = json.loads(witness_bytes)
    record, = witness["files"]
    require(witness["commit"] == COMMIT and record["path"] == "reports/section82/publisher-issue-commitment.json" and
            record["git_blob"] == git_blob(body) and record["sha256"] == sha256(body).hexdigest() == COMMITMENT and
            sha256((REPORT / "publisher-shadow-registration.json").read_bytes()).hexdigest() == REGISTRATION and
            sha256(packet_bytes).hexdigest() == public["private_issue_sha256"], "Changed original issue or witness")
    packet = json.loads(packet_bytes)
    require(instant(packet["issued_utc"]) <= instant(witness["readback_utc"]) < instant(public["first_kickoff"]) and
            public["issued_utc"] == packet["issued_utc"] and packet["registration_sha256"] == REGISTRATION and
            len(packet["cases"]) == public["statistical_targets"] == 3 and
            {r["category"] for r in packet["cases"]} == CATEGORIES and
            sum(len(r["forecasts"]) for r in packet["cases"]) == public["model_target_forecasts"] == 10,
            "Original clock, category or scope changed")
    return packet, public, witness


def intake(directory, observed=None):
    body = (directory / "source.json").read_bytes()
    trace = observed if observed is not None else read(directory / "readback.json")
    pointer_bytes = (directory / "pointer.json").read_bytes()
    pointer = json.loads(pointer_bytes)
    src = github.validate_source(pointer, body)
    head, ptr, doc = trace["requests"]
    rev = trace["main_commit"]
    base = github.API + "/contents/" + github.BASE
    require(head["url"] == github.API + "/git/ref/heads/main" and
            ptr["url"] == f"{base}/current.json?ref={rev}" and
            ptr["document_sha256"] == sha256(pointer_bytes).hexdigest() and ptr["git_blob"] == git_blob(pointer_bytes) and
            doc["url"] == f"{base}/{src['revision']}/source.json?ref={rev}" and
            all(t["http_status"] == 200 and instant(t["read_started"]) <= instant(t["read_completed"]) for t in trace["requests"]) and
            instant(head["read_completed"]) <= instant(ptr["read_started"]) <= instant(ptr["read_completed"]) <= instant(doc["read_started"]) and
            doc["git_blob"] == git_blob(body) and doc["document_sha256"] == sha256(body).hexdigest() and
            src["revision"] == directory.name, "Unbound official source readback")
    at = doc["read_completed"]
    require(all(instant(a["updated_at"]) <= instant(at) for a in src["assets"].values()), "Future revision in source")
    return src, at


def inactive_evidence(directory, roster, first, at, *, role="RB"):
    """Only consume a retained, bound official inactive list plus an unambiguous weekly roster match."""
    receipt_path = directory / "w13-receipt.json"
    if not receipt_path.is_file():
        return None
    trace = read(receipt_path)
    url = "https://www.nfl.com/news/nfl-week-13-inactives-players-ruled-out-sunday-2026-season"
    raw = (directory / "w13.html").read_bytes()
    require(trace["status"] == 200 and trace["week"] == 13 and trace["final_url"] == trace["url"] == url and len(raw) == trace["bytes"] and
            sha256(raw).hexdigest() == trace["sha256"] and instant(trace["collected_at"]) <= instant(at),
            "Unqualified official inactive source")
    game = first["game"]
    id_rows = {(r["gsis_id"], r["full_name"], r["position"]) for r in roster
               if r["season"] == "2026" and r["week"] == "13" and r["team"] == game["team"]}
    named = [(pid, name, pos) for pid,name,pos in id_rows if pid == first["player"]]
    if len(named) != 1:
        return None
    pid, name, pos = named[0]
    aliases = [i for i,n,p in id_rows if a5_inactives.key(n) == a5_inactives.key(name) and p == pos]
    if pos != role or len(aliases) != 1 or aliases[0] != pid:
        return None
    parser = a5_inactives.Article(13)
    parser.feed(raw.decode()); parser.close()
    sides = (game["opponent"], game["team"]) if game["home"] else (game["team"], game["opponent"])
    matches = [r for r in parser.rows if r[:4] == (sides, game["team"], pos, a5_inactives.key(name))]
    return trace["sha256"] if len(matches) == 1 else None


def official_snapshot(source, at, cache, prepared=None):
    """Share the verified period reconstruction when distinct frozen issues see the same final edition."""
    key = (source["revision"], at) if prepared is not None else None
    if prepared is not None and key in prepared:
        return prepared[key]
    assets = rs_source.load_assets(2026, cache, captured=source["assets"], directory=cache)
    with TemporaryDirectory() as stage:
        data = correct_roles(rs_source.prepare(assets, 2026, at, Path(stage)), season=2026)
    require(set(data["events"]) == set(source["events"]), "Official final population changed")
    if prepared is not None:
        prepared[key] = (assets, data)
    return assets, data


def labels(cases, source, at, cache, inactive_dir, prepared=None):
    first = cases[0]
    game = first["game"]
    if game["event"] not in source["events"]:
        return [("awaiting final", None)] * len(cases), [], None
    require(instant(game["kickoff"]) < instant(at), "Terminal event before kickoff")
    # Canonical release intake owns acquisition. Here each retained asset must verify by size and exact hash.
    assets, data = official_snapshot(source,at,cache,prepared)
    def rows(name):
        with rs_source.records(assets[name][1], rs_source.src.LOCK[name]) as values:
            yield from values
    schedule = [r for r in rows(rs_source.src.SCHEDULE) if r["game_id"] == game["event"]]
    require(len(schedule) == 1, "Missing or ambiguous official game")
    scheduled = schedule[0]
    correct_side = (scheduled["home_team"] if game["home"] else scheduled["away_team"])
    expected = dict(game=game["event"], event=str(scheduled["espn"]), kickoff=game["kickoff"], team=game["team"],
                    opponent=game["opponent"], gsis=first["player"], role="RB")
    require(correct_side == game["team"] and all(r["game"] == game and r["player"] == first["player"] for r in cases),
            "Athlete or home/away mismatch")
    controls = [dict(expected, category=("rec" if r["category"] == "receiver_longest" else r["category"]),
                     line=float(Fraction(r["threshold"]))) for r in cases]
    units, finals, withheld = s77_grade.outcome_units(data, {game["event"]:scheduled}, controls, at)
    if withheld or not finals:
        return [("unresolved final identity", None)] * len(cases), [], None
    people = [r for r in data["period_player_games"] if
              (r["event"],r["team"],r["gsis_id"]) == (game["event"],game["team"],first["player"])]
    require(len(people) <= 1, "Duplicate credited player")
    inactive = inactive_evidence(inactive_dir,rows(rs_source.src.ROLE),first,at)
    if inactive:
        require(not people, "Explicit inactive conflicts with positive offensive use")
        return [("statistical DNP", None)] * len(cases), finals, inactive
    if not people or people[0]["position"] != "RB":
        return [("unknown participation or role", None)] * len(cases), finals, None
    max_label = rs_extremes_grade.classify(people[0], rs_extremes.LONG)
    team_box, = (r for r in data["period_team_games"] if r["event"] == game["event"] and r["team"] == game["team"])
    result = []
    for case, (_,value) in zip(cases,units,strict=True):
        if case["category"] == "receiver_longest":
            if value is None or value != max_label["count"]:
                result.append(("unresolved credit",None))
            elif value == 0 and max_label["actual"] == rs_extremes.NO_QUAL:
                result.append(("no catch",None))
            elif team_box["qualified"].get("rec_yd") is True:
                value = max_label["actual"]
                result.append(("known",value) if type(value) is int else ("unresolved credit",None))
            else:
                result.append(("unresolved credit",None))
        else:
            result.append(("known",value) if type(value) is int else ("unresolved credit",None))
    return result, finals, None


def scores(case, state, actual):
    if state not in {"known","no catch"}:
        return {}
    threshold = Fraction(case["threshold"])
    result = {}
    for model, law in case["forecasts"].items():
        if case["category"] == "receiver_longest":
            label = dict(actual=rs_extremes.NO_QUAL if state == "no catch" else actual)
            _, stats = rs_extremes_grade.assessment(law,label,threshold)
            # Existing scorer uses None only for zero mass on an observed outcome.
            result[model] = {k:("Infinity" if v is None and k.endswith("log_loss") else v) for k,v in stats.items()}
        else:
            require(state == "known" and type(actual) is int and threshold.denominator == 2, "Invalid yardage event")
            less, equal, more = map(Fraction,law["less_equal_more"])
            require(min(less,equal,more) >= 0 and equal == 0 and less+more == 1, "Invalid complementary mass")
            correct = actual > threshold
            prob = more if correct else less
            error = Fraction(law["point"]) - actual
            result[model] = dict(signed_error=float(error), absolute_error=float(abs(error)), binary_brier=float((more-int(correct))**2),
                                  natural_log_loss=-math.log(prob) if prob else "Infinity")
    return result


def assemble(packet, public, src, at, observations, finals, inactive, previous=None):
    units, carry = [], []
    evidence_id = digest([src["revision"], inactive])
    for i,(case,(state,actual)) in enumerate(zip(packet["cases"],observations,strict=True)):
        key = digest(case)
        row = dict(case_commitment=key, state=state, actual=actual, graded_at_source=evidence_id, scores=scores(case,state,actual))
        if previous:
            old=previous["private_cases"][i]
            require(old["case_commitment"] == key,"Original case order changed")
            if old["state"] in KNOWN and state not in KNOWN:
                row=old
                carry.append(key)
        units.append(row)
    known = sorted(r["case_commitment"] for r in units if r["state"] in KNOWN)
    return dict(forecast_issue_sha256=COMMITMENT, grade_input_sha256=public["private_issue_sha256"],
                source_revision=evidence_id, official_revision=src["revision"], source_assets=src["assets"],
                observed_at=at, eligible=len(units), known=len(known), known_case_commitments=known,
                qualified_final_games=finals, private_cases=units, retained_prior_known=carry, inactivity_source=inactive)


def public_grade(grade):
    counts = Counter(r["state"] for r in grade["private_cases"])
    return dict(schema="section82-private-shadow-grade/1",original_issue_sha256=grade["forecast_issue_sha256"],
                original_private_commitment=grade["grade_input_sha256"], grade_sha256=digest(grade), previous_grade_sha256=grade["previous_grade_sha256"],
                source_revision=grade["official_revision"], statistical_grade_revision=grade["source_revision"], source_observed_utc=grade["observed_at"],
                eligible_statistical_targets=grade["eligible"], outcome_states=dict(counts),
                decided_yardage_or_defined_maxima=counts["known"], qualified_final_games=len(grade["qualified_final_games"]),
                retained_known=len(grade["retained_prior_known"]), model_target_forecasts=10,
                private_model_target_scores=sum(len(r["scores"]) for r in grade["private_cases"]),
                venue_selections=0,venue_settlements=0,section79_or_80_weeks=0)


def grade(capture, directory, cache, observed=None, prepared=None):
    packet, public, witness = frozen(capture / "publisher-issue.json")
    src, at = intake(directory, observed)
    require(instant(witness["readback_utc"]) <= instant(at), "Outcome check predates issue witness")
    out = private(capture)/"shadow-grades"
    observations, finals, inactive = labels(packet["cases"],src,at,cache,out/"inactives",prepared)
    with s77_grade.locked_folder(out / "lock"):
        _,previous,_ = s77_grade.reopen(out/"editions",issue_sha=COMMITMENT,input_sha=public["private_issue_sha256"])
        result=assemble(packet,public,src,at,observations,finals,inactive,previous)
        saved=s77_grade.persist(out/"editions",result,issue_sha=COMMITMENT,input_sha=public["private_issue_sha256"])
        return public_grade(saved)


def persist_intake(grade_root, resolved):
    pointer,body,src,trace=resolved
    out=private(grade_root)/"intakes"/src["revision"]
    with s77_grade.locked_folder(out/"lock"):
        immutable_write(out/"pointer.json",encoded(pointer))
        immutable_write(out/"source.json",body)
        if not (out/"readback.json").exists():
            immutable_write(out/"readback.json",encoded(trace))
        immutable_write(out / "observations" / (digest(trace) + ".json"), encoded(trace))
    return out,trace


def observe(capture, cache, *, resolved=None, prepared=None):
    out,trace=persist_intake(capture/"shadow-grades",resolved or github.resolve(github.fetch))
    return grade(capture,out,cache,trace,prepared)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture",type=Path)
    parser.add_argument("cache",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--intake",type=Path,help="Replay an existing witnessed canonical source instead of a live check")
    args=parser.parse_args()
    result=grade(args.capture,args.intake,args.cache) if args.intake else observe(args.capture,args.cache)
    args.output.write_bytes(encoded(result))


if __name__=="__main__":
    main()
