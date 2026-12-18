"""Grade frozen Section 84 shadows using the original witnessed issue week. No forecast generation, optimization or decision look."""

from collections import Counter
from email.utils import parsedate_to_datetime
from .sources import git_blob
from math import fsum, log, sqrt
from . import s86_credit, s85_fit_shadow as shadow, s79_residual
from .s86_grades import (
    original,
    public,
    persist,
    export,
    mix,
    residual,
    ledger,
    read,
    intake,
    require,
    save,
    align,
    digest,
    encoded,
    instant,
    g,
    sanitized,
)


def issue_week(packet, pub):
    week = packet["week"]
    require(
        type(week) is int and 14 <= week <= 18
        and packet["season"] == pub["season"] == 2026
        and week == pub["week"] and packet["cases"]
        and all((r["season"], r["week"]) == (2026, week) for r in packet["cases"]),
        "Mixed, mismatched or unsupported fitted issue",
    )
    return week


def verify(owner, packet, pub, w):
    week = issue_week(packet, pub)
    def location(n):
        return g.ROOT / f"releases/section{n}/forward/2026/w{week:02d}"
    base = location(84)
    require(
        w["path"] == (base / "issue.json").relative_to(g.ROOT).as_posix(),
        "Incorrect witness path",
    )
    body, _ = intake.get_file(w["path"], w["commit"], intake.fetch)
    proof, _ = intake.get_file(
        (base / "witness.json").relative_to(g.ROOT).as_posix(),
        residual.main_head(),
        intake.fetch,
    )
    require(
        body == encoded(pub)
        and proof == encoded(w)
        and digest(pub) == w["sha256"]
        and w["git_blob"] == git_blob(body)
        and w["registration_sha256"] == shadow.REG
        and all(instant(pub["issued_at"]) <= parsedate_to_datetime(w[k])
                < instant(pub["cohort_first_kickoff"])
                for k in ("github_contents_date","github_raw_date"))
        and pub == shadow.public(packet)
        and w["private_packet_sha256"] == digest(packet)
        and instant(pub["issued_at"])
        <= instant(w["observed_at"])
        < instant(pub["cohort_first_kickoff"])
        and shadow.rankings(packet["cases"]) == packet["lists"],
        "Changed fitted issue, order or clock",
    )
    for n in [78, 79]:
        for kind in ("public", "witness"):
            file = location(n) / ("issue.json" if kind == "public" else "witness.json")
            require(
                pub["source"][f"parent{n}_{kind}_sha256"] == shadow.sha(file),
                "Unmatched parent",
            )
    ridge, cal = shadow.load_models(owner)
    for r in packet["cases"]:
        if r["category"] == "rec_yd":
            p = shadow.ridge_point(
                r["literal_provider"], r["tactical"], r["equal_game"], ridge
            )
            require(p == r["ridge"], "Changed frozen ridge point")
        if r["category"] == "rec":
            q, p = shadow.calibrate(r["probability"][s79_residual.PRIMARY], cal)
            require(
                (q, p, None if p is None else 1 - p)
                == (r["local"], r["calibration_over"], r["calibration_under"]),
                "Changed frozen probability",
            )


def mean(xs):
    return fsum(xs) / len(xs) if xs else None


def tally(pairs, finals):
    c = Counter(
        "pending" if s == "unresolved" and r["game"] not in finals else s
        for r, (s, y) in pairs
    )
    return dict(
        eligible=len(pairs),
        above=c["over"],
        below=c["under"],
        push=c["push"],
        dnp=c["dnp"],
        pending=c["pending"],
        unknown=c["unresolved"],
        verified_zeros=sum(y == 0 for r, (s, y) in pairs),
        athletes=len({r["gsis"] for r, u in pairs}),
        games=len({r["game"] for r, u in pairs}),
        decided=c["over"] + c["under"],
    )


def list_grade(group, by_id, finals, method, requested, ids):
    pairs = [by_id[i] for i in ids]
    require(
        len(set(r["gsis"] for r, u in pairs)) == len(ids) <= requested,
        "Repeated athlete or overflow",
    )
    counts = tally(pairs, finals)
    side = group["side"]
    wins = sum(
        (r["methods"][method]["side"] if side == "mixed" else side) == s
        for r, (s, y) in pairs
        if s in ("under", "over")
    )
    return dict(
        **counts,
        method=method,
        mode=group.get("mode", "original"),
        side=side,
        comparator=group.get("comparator"),
        common=group.get("common"),
        side_eligible=group.get("side_eligible"),
        opposite_or_abstain=group.get("opposite_or_abstain"),
        requested=requested,
        filled=len(ids),
        unfilled=requested - len(ids),
        wins=wins,
        losses=counts["decided"] - wins,
        wins_per_slot=wins / requested,
        accuracy=wins / counts["decided"] if counts["decided"] else None,
        all_hit=wins == requested,
        completely_graded=counts["decided"] == requested,
        ordered_membership_sha256=digest(ids),
    )


def evaluate(pairs, finals):
    tables = []
    for cat in ["rec_yd", "rec"]:
        subset = [(r, u) for r, u in pairs if r["category"] == cat]
        point = cat == "rec_yd"
        for mask in (
            ["all issued", "joint features"] if point else ["paired half points"]
        ):
            group = [
                (r, u)
                for r, u in subset
                if (
                    not point
                    and r["line"] % 1 == 0.5
                    and r["calibration_over"] is not None
                    and all(
                        r["probability"][k]
                        for k in (
                            "neutral",
                            "earlier-category-prevalence",
                            s79_residual.PRIMARY,
                        )
                    )
                )
                or (
                    point
                    and r["ridge"] is not None
                    and (mask == "all issued" or not r["ridge_fallback"])
                )
            ]
            methods = (
                [
                    "ridge",
                    "literal_provider",
                    "tactical",
                    "equal_game",
                    "median_point",
                    "classic-half",
                    "classic-full",
                ]
                if point
                else [
                    "calibration_over",
                    "neutral",
                    "earlier-category-prevalence",
                    s79_residual.PRIMARY,
                    "local",
                    "rec-shrink4-last-season",
                ]
            )
            for method in methods:
                use = []
                pred = []
                errors = []
                obs = []
                logs = []
                miss = 0
                for r, u in group:
                    x = (
                        (r["classic"] or {}).get(method[8:])
                        if method.startswith("classic-")
                        else r[method]
                        if method in r
                        else r["probability"][method]
                    )
                    if x is None:
                        continue
                    use.append((r, u))
                    state, y = u
                    if y is None or (not point and state == "push"):
                        continue
                    if point:
                        errors.append(x - y)
                        continue
                    p = x[0] / x[1] if isinstance(x, list) else x
                    require(0 <= p <= 1, "Invalid probability")
                    z = int(state == "over")
                    mass = p if z else 1 - p
                    if mass:
                        logs.append(-log(mass))
                    else:
                        miss += 1
                    pred.append(p)
                    obs.append(z)
                    errors.append(p - z)
                row = dict(
                    category=cat,
                    mask=mask,
                    method=method,
                    mask_size=len(group),
                    missing=len(group) - len(use),
                    **tally(use, finals),
                    known=len(errors),
                    scored_games=len({r["game"] for r, (s, y) in use if y is not None}),
                    bias=mean(errors),
                )
                mse = mean([e * e for e in errors])
                if point:
                    row.update(
                        mae=mean([abs(x) for x in errors]),
                        rmse=sqrt(mse) if mse is not None else None,
                    )
                else:
                    bins = []
                    for i in range(10):
                        q = [
                            (p, z)
                            for p, z in zip(pred, obs)
                            if min(9, int(10 * p)) == i
                        ]
                        if q:
                            bins.append(
                                dict(
                                    decile=i,
                                    n=len(q),
                                    predicted=mean([p for p, z in q]),
                                    observed=mean([z for p, z in q]),
                                )
                            )
                    row.update(
                        binary_brier=mse,
                        mean_probability=mean(pred),
                        observed_rate=mean(obs),
                        log_loss=mean(logs) if not miss else None,
                        zero_mass_errors=miss,
                        reliability=bins,
                    )
                tables.append(row)
    return tables


def score(packet, pub, units, src, finals, at):
    week = issue_week(packet, pub)
    cases = packet["cases"]
    pairs = list(zip(cases, units, strict=True))
    by_id = {r["offer_id"]: (r, u) for r, u in pairs}
    require(len(by_id) == len(pairs), "Duplicate original term")
    labels = []
    marks = []
    for r, (state, y) in pairs:
        if state in g.NUMERIC:
            require(
                type(y) is int
                and state
                == ("over" if y > r["line"] else "under" if y < r["line"] else "push"),
                "Credit does not match original threshold",
            )
        else:
            require(
                state in ("dnp", "unresolved") and y is None,
                "Missingness has no credit",
            )
        if state != "unresolved":
            require(
                r["game"] in finals and instant(at) > instant(r["kickoff"]),
                "Unfinished game",
            )
            marks.append(digest([r["offer_id"], r["option_commitment"]]))
        labels.append(dict(offer_id=r["offer_id"], state=state, actual=y))
    lists = [
        list_grade(a, by_id, finals, a["method"], 6, a["first6"])
        for a in packet["lists"]
    ]
    ordinary = []
    categories = []
    for cat in sorted(set(r["category"] for r, u in pairs)):
        pool = [(r, u) for r, u in pairs if r["category"] == cat]
        categories.append(dict(category=cat, **tally(pool, finals)))
        for method in sorted(pool[0][0]["directions"]):
            d = Counter(r["directions"][method] for r, u in pool)
            for side in ("over", "under"):
                group = [(r, u) for r, u in pool if r["directions"][method] == side]
                c = tally(group, finals)
                wins = c["above" if side == "over" else "below"]
                ordinary.append(
                    dict(
                        category=cat,
                        method=method,
                        side=side,
                        opportunities=len(pool),
                        abstentions=d["abstain"],
                        wins=wins,
                        losses=c["decided"] - wins,
                        **c,
                    )
                )
    return dict(
        schema="s84-shadow-statistical-grade/1",
        season=2026,
        week=week,
        observed_at=at,
        forecast_issue_sha256=digest(pub),
        grade_input_sha256=pub["private_packet_sha256"],
        source_revision=src["revision"],
        source_assets=src["assets"],
        qualified_final_games=sorted(finals),
        labels_sha256=digest(labels),
        known_case_commitments=sorted(marks),
        known=len(marks),
        eligible=len(cases),
        categories=categories,
        lists=lists,
        ordinary=ordinary,
        scores=evaluate(pairs, finals),
        order_sha256=pub["ordered_membership_sha256"],
        venue_settlements_verified=0,
        decision="Interim, no decision look. Neither registered minimum met.",
    ), labels


def run(owner, inputs, stage):
    src, at, assets, data = inputs
    p = {n: read(original(owner, n) / "issued.json.gz") for n in (78, 79, 84)}
    b = {n: read(public(n) / "issue.json") for n in p}
    align(p[78], [p[79], p[84]])
    verify(owner, p[84], b[84], read(public(84) / "witness.json"))
    schedule = g.schedule_for(assets)
    c = owner / "section86/credit"
    raw = ledger.outcome_units(data, schedule, p[78]["cases"], at, week=14)
    extended = read(c / "supplemental.json")
    adjusted, inactive, proof = s86_credit.reconcile(
        c, observed_at=extended["observed_at"]
    )
    require(proof == extended["proof"], "Amendment evidence mismatch")
    extra = s86_credit.supplement(p[78]["cases"], adjusted, inactive, proof, schedule)
    require(
        all(
            u == v or u == ("unresolved", None)
            for u, v in zip(raw[0], extra[0], strict=True)
        ),
        "Conflicting final grade",
    )
    for edition, source, (units, finals, held) in [
        ("native", read(c / "native.json"), raw),
        ("supplemental", extended, extra),
    ]:
        time = source["observed_at"]
        require(
            source["case_identity_sha256"] == b[78]["case_identity_sha256"]
            and source["revision"] == src["revision"]
            and encoded(units) == encoded(source["units"])
            and instant(time) >= instant(at),
            "Secondary labels or clocks differ",
        )
        a78, labels78 = mix.score(p[78], b[78], units, finals, held, src, time)
        a79, labels79 = residual.scored(p[79], b[79], units, src, finals, held, time)
        a84, labels84 = score(p[84], b[84], units, src, finals, time)
        require(labels78 == labels79 == labels84, "Cross-arm labels differ")
        if edition == "native":
            for n, x in [(78, a78), (79, a79)]:
                current = read(public(n) / "grades/current.json")
                require(
                    all(
                        current[k] == v
                        for k, v in sanitized(x).items()
                        if k != "private_grade_sha256"
                    ),
                    "Fresh grade differs",
                )
            a84 = persist(original(owner, 84) / "ledger", b[84], a84, labels78, src)
            export(84, a84)
        else:
            g.compressed(stage / "w14-supplemental-labels.json.gz", labels78)
        by_id = {r["offer_id"]: (r, u) for r, u in zip(p[78]["cases"], units)}
        order = [
            list_grade(a, by_id, finals, a["model"], a["capacity"], a["ordered"])
            for a in p[78]["lists"]
        ]
        for row, orig in zip(order, a78["lists"], strict=True):
            require(
                (row["wins"], row["losses"], row["ordered_membership_sha256"])
                == (orig["win"], orig["loss"], orig["ordered_membership_sha256"]),
                "List arithmetic disagreement",
            )
        result = dict(
            edition=edition,
            observed_at=time,
            source_sha256=digest(source),
            source_revision=src["revision"],
            labels_sha256=digest(labels78),
            summary=tally(list(by_id.values()), finals),
            s78_lists=order,
            s78=a78["primary"],
            s78_ordinary=a78["ordinary"],
            s79=a79["binary"],
            s79_ordinary=a79["ordinary"],
            s84=a84["scores"],
            categories=a84["categories"],
            s84_lists=a84["lists"],
            ordinary=a84["ordinary"],
        )
        save(stage / (edition + ".json"), result)
        print(edition, result["summary"], result["s79"], digest(result))
