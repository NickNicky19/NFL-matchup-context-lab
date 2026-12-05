"""Pre-outcome binding of saved H1 laws, structural boards, controls and deterministic selections."""
from collections import Counter, defaultdict
from fractions import Fraction
import json
from pathlib import Path

from .evaluate import c_action_law
from .peer_identity import team
from .s77_windows import C_ARMS, CATS, H1_SHA, ROOT, digest, gz_records, put, stable_key
from .s80_policy import Value, decimal, load, locked, own, ranking

REG = ROOT / "reports/section81"
PROTOCOL = {"saved-registration.json": "50d055b5198a5205eb551d37f4ad6ceaffa979f0aab302ec1b07575a882f80c4",
            "saved-direct-registration.json": "a57c8bb064f37441a3bd3ca39070cc5a814eb27b57093d8059ae239b213f5598"}
H1_PATH = "section77/package-work/stage/materials/audit3/result/h1_cases_private.json"
C_NAMES = (*C_ARMS, "0_smooth", "0.5_smooth", "1_smooth", "direct")
C_METHODS = tuple("C-" + name for name in C_NAMES)
PRIMARY = "C-0_cal"
REF = "contracted-residual"
REC_ONLY = ("C-direct", "receptions-current", "receptions-prior")
POINTS = ("website", "raw-provider", "half-classic")
LAWS = (*C_METHODS, "local-residual", REF, "earlier-prevalence", "neutral", "player50", "player-only", *REC_ONLY[1:])
METHODS = (*POINTS, *LAWS)
WEEKS = tuple(range(9,13))
CATEGORIES = ("all", *CATS)
SIDES = ("over","under","mixed")
CAPS = (1,3,6,12)
COMMON = (*("C-"+m for m in C_ARMS), REF, "local-residual", "earlier-prevalence", *POINTS)


def validate_contract():
    for p,h in PROTOCOL.items():
        if digest(REG/p) != h:
            raise ValueError("Changed Section 81 preregistration")


def checked_law(v):
    law = c_action_law(v)
    if law is None:
        return None
    if law.push != 0 or abs(law.under + law.over - 1) > 1e-8:
        raise ValueError("Nonbinary H1 forecast")
    return decimal(law.over)


def matches(c, offer):
    if c["feature_week"] >= c["week"] or c.get("last_feature_week", c["feature_week"]) >= c["week"]:
        raise ValueError("Future or same-week H1 feature")
    if c["origin"].split("/")[1:4:2] != ["COMMON","ORIGINAL_INPUT"]:
        raise ValueError("Foreign H1 origin")
    return bool(offer["gsis"] and c["pos"] == offer["role"]
                and (team(c["team"]),team(c["opp"])) == (offer["team"],offer["opponent"])
                and (not c.get("gsis") or c["gsis"] == offer["gsis"]))


def coherence(records):
    """Only compare thresholds for one unchanged player-game law and underlying point source."""
    out = Counter()
    groups = defaultdict(lambda: defaultdict(set))
    for group, line, p in records:
        groups[group][line].add(p)
        out["available_terms"] += 1
    for lines in groups.values():
        out["groups"] += 1
        out["single_threshold_groups"] += len(lines) == 1
        out["repeated_threshold_conflicts"] += sum(len(prob)>1 for prob in lines.values())
        for lo, hi in zip(sorted(lines),sorted(lines)[1:]):
            out["adjacent_distinct_threshold_pairs"] += 1
            out["monotonicity_violations"] += max(lines[hi]) > min(lines[lo])
    return {k:out[k] for k in ("available_terms","groups","single_threshold_groups",
                  "adjacent_distinct_threshold_pairs","repeated_threshold_conflicts","monotonicity_violations")}


def bind(evidence):
    validate_contract()
    path = evidence/H1_PATH
    if digest(path) != H1_SHA:
        raise ValueError("Changed C H1 case archive")
    source = json.loads(path.read_bytes())
    keyed = {stable_key(c,True):c for c in source}
    if len(keyed) != len(source):
        raise ValueError("Ambiguous C H1 key")
    offers = {r["case_id"]:r for r in gz_records(locked(evidence,"offers"))
              if r["edition"] == "original_preslate" and r["week"] in WEEKS}
    all_keys = {stable_key(o):i for i,o in offers.items()}
    if len(all_keys) != len(offers):
        raise ValueError("Ambiguous H1 offer universe")
    frame,values = load(evidence,statistical_sensitivity=True)
    rows = [dict(r,strict=offers[r["case_id"]]["price_type"]=="Source multiplier",
                 revision=offers[r["case_id"]]["source_revision"],team=offers[r["case_id"]]["team"],
                 opponent=offers[r["case_id"]]["opponent"]) for w in WEEKS for r in frame[w]]
    rejoined = Counter()
    coherence_rows = defaultdict(list)
    for key,c in keyed.items():
        i = all_keys.get(key)
        if i is None:
            rejoined["no_exact_source_key"] += 1
            continue
        o = offers[i]
        if not matches(c,o):
            rejoined["identity_excluded"] += 1
            continue
        rejoined["matched_key_role_teams"] += 1
        for native in C_NAMES:
            m = "C-"+native
            p = checked_law(c["probs"].get(native))
            if p is None:
                continue
            if i in values[m]:
                raise ValueError("Duplicate C method for one offer")
            v = Value(probability=p)
            values[m][i] = v
            base = c["points"].get(native.split("_")[0], c["points"].get("1"))
            group = (o["source_revision"],o["game"],o["gsis"],o["team"],o["opponent"],o["category"],o["period"],base)
            coherence_rows[m].append((group,decimal(o["line"]),p))
            old = {"0_cal":"session-C-raw-calibrated","1_cal":"session-C-full-calibrated"}.get(native)
            if old and i in values[old] and p != values[old][i].probability:
                raise ValueError("C saved body disagrees with retained S80 law")
    for r in rows:
        values["neutral"][r["case_id"]] = Value(probability=Fraction(1,2))
    return rows, values, {"source_rows":len(source),"join":dict(rejoined),
        "coherence_by_method":{m:coherence(coherence_rows[m]) for m in C_METHODS}}


def model_value(r, method, values, policy):
    cid=r["case_id"]
    if method in REC_ONLY and r["category"] != "rec":
        return None,None
    if cid in values[method]:
        return values[method][cid],method
    if method in LAWS and policy == "full-fallback":
        for fallback in (REF,"earlier-prevalence","neutral"):
            if cid in values[fallback]:
                return values[fallback][cid],fallback
    return None,None


def context(rows, values, frame, policy):
    board=[r for r in rows if frame!="strict" or r["strict"]]
    if policy!="full-fallback":
        board=[r for r in board if all(r["case_id"] in values[m] for m in COMMON)]
    if policy in ("direct-supported","prior-supported"):
        also=("C-direct",) if policy=="direct-supported" else REC_ONLY[1:]
        board=[r for r in board if r["category"]=="rec" and all(r["case_id"] in values[m] for m in also)]
    return board


def methods_for(policy):
    if policy in ("direct-supported","prior-supported"):
        return (*POINTS,PRIMARY,REF,"earlier-prevalence","neutral",*(("C-direct",) if policy=="direct-supported" else REC_ONLY[1:]))
    return tuple(m for m in METHODS if m not in REC_ONLY) if policy=="common-supported" else METHODS


def freeze_order(rows, method, vals, native, scope):
    groups=defaultdict(list)
    abstain=Counter()
    for r in rows:
        i=r["case_id"]
        v=vals.get(i)
        side=own(method,v,r) if v else None
        if side is None:
            abstain[r["category"]] += 1
        reference=own("website",native[i],r)
        fixed=reference if scope=="ranking-only" else side
        if fixed is None or v is None:
            continue
        for cat in ("all",r["category"]):
            groups[cat,fixed].append((r,fixed))
            groups[cat,"mixed"].append((r,fixed))
    result={}
    for k,pool in groups.items():
        result[k]=[(r["case_id"],s) for r,s in ranking(method,pool,vals,scope)[:max(CAPS)]]
    return result,abstain


def packed(vals):
    return {m:dict(p=[v.probability.numerator,v.probability.denominator] if v.probability is not None else None,
                   point=[v.point.numerator,v.point.denominator] if v.point is not None else None)
            for m,v in vals.items()}


def write_frozen(private,rows,values):
    put(private/"saved-native-values.ndjson.gz",[
        dict(case_id=r["case_id"],event=r["event"],week=r["week"],game=r["game"],athlete=r["athlete"],
             category=r["category"],strict=r["strict"],line=r["line"],book=r["book"],revision=r["revision"],
             team=r["team"],opponent=r["opponent"],position=r["position"],scale=r["scale"],
             values=packed({m:values[m][r["case_id"]] for m in METHODS if r["case_id"] in values[m]}))
        for r in rows],immutable=True)
