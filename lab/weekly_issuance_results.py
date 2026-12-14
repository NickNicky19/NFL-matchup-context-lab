"""Eligibility, numerical and proper-score monitoring of the original and subsequent weekly issues."""

from collections import defaultdict
import json
from math import log, sqrt
from pathlib import Path
from statistics import mean

from . import chart_amendment, opportunity_allocation, play_distribution, play_grade
from . import weekly_issuance_evidence as ev
from .environment_refresh import view
from .evaluate import instant
from .period_stats import GROUPS
from .release import validate_pack

COLUMNS = {
    "weekly_play_issue_status": (
        "Weekly play forecast origins",
        "season week model origin status source_url origin_url origin_sha256 checked_at cutoff issued_at first_kickoff source_revision latest_board_revision team_sides supported_players eligible_players official_final_targets observed_eligible_targets outcome_revision grade_observed_at",
    ),
    "weekly_play_evaluation": (
        "Forecast coverage and scores by target and period",
        "season week model origin scope position category period eligible issued support_abstentions unknown_outcomes known_outcomes known_with_forecast known_without_forecast unknown_with_forecast unknown_without_forecast outcome_observation_scope forecast_coverage distinct_eligible_games distinct_issued_games coverage distinct_games dnp_verified dnp_status mae rmse signed_bias binary_brier multiclass_sum_brier natural_log_loss infinite_log_loss_cases bounded_cases interval_coverage empirical_crps crps_cases source_revision outcome_revision grade_observed_at",
    ),
    "weekly_play_targets": (
        "Frozen weekly play and opportunity targets",
        "season week model origin scope team opponent position player player_id event category period cutoff issued_at point p10 p90 probability_vector actual error status source_revision outcome_revision",
    ),
}
ORIGINAL_MASSES_SHA = "13166665e2d71aae7c4a199440ca48deae3b0ba0f9e4c1c4be7a8807f993503d"
URL = "https://github.com/NickNicky19/NFL-matchup-context-lab/tree/main/releases"


def categories(pos):
    cats = [c + "." + q for c in GROUPS[pos] for q in play_distribution.PERIOD_TARGETS]
    specialty = {
        "QB": ["halves_100_joint", "h1_ge100", "h2_ge100", "both_ge100", "expected_passer_rating"],
        "RB": ["first_five_mean_given_five", "p_five_given_appearance"],
    }
    return [*cats, *specialty.get(pos, []), "longest_given_qualifying_play"]


def emit_cases(doc, grades, season, week, abstention_outcomes=None):
    t, c, a = doc["team_player"], doc["chart"], doc["allocation"]
    lookup = {
        (r["model"], r["event"], r["team"], r.get("player_id", ""), r["category"]): r
        for r in grades
        if r.get("graded")
    }
    cases = []

    def add(source, r, scope, name, v, pid="", label=None, pos=None):
        vector = v if isinstance(v, list) else None
        coords = v if isinstance(v, dict) else {}
        point = coords.get("point") if coords else v if not vector else None
        supported = bool(vector) or point is not None
        base = (source["version"], r["event"], r["team"], pid)
        actual = None
        rev = None
        if vector:
            rows = [lookup.get((*base, f"{name}.{i}")) for i in range(3)]
            if all(rows) and len({g["stat_revision"] for g in rows}) == 1:
                labels = [g["actual"] for g in rows]
                if sum(labels) != 1:
                    raise ValueError("Conflicting prospective half-count outcomes")
                actual = labels.index(1)
                rev = rows[0]["stat_revision"]
        else:
            grade = lookup.get((*base, name))
            if grade:
                actual = grade["actual"]
                rev = grade["stat_revision"]
        if not supported and abstention_outcomes:
            actual, rev = abstention_outcomes.get(
                (r["event"], r["team"], pid, name, source["version"]), (None, None)
            )
        parts = name.split(".")
        period = parts[-1] if len(parts) > 1 else "FULL"
        category = ".".join(parts[:-1]) if len(parts) > 1 else name
        if len(parts) == 3 and pos is None:
            pos = parts[0]
            category = parts[1]
        return dict(
            season=season,
            week=week,
            model=source["version"],
            origin=source["issued_utc"],
            scope=scope,
            team=r["team"],
            opponent=r["opponent"],
            position=pos,
            player=label,
            player_id=pid,
            event=r["event"],
            category=category,
            period=period,
            cutoff=source["cutoff_utc"],
            issued_at=source["issued_utc"],
            point=point,
            p10=coords.get("p10"),
            p90=coords.get("p90"),
            probability_vector=vector,
            actual=actual,
            error=point - actual if actual is not None and point is not None else None,
            status="Known outcome for forecast abstention"
            if actual is not None and not supported
            else "Known final"
            if actual is not None
            else "Awaiting final or qualified component"
            if supported
            else "Support abstention",
            source_revision=t["source_board"],
            outcome_revision=rev,
            _supported=supported,
            _law=coords.get("empirical_mass"),
        )

    for s in (t, c):
        for r in s["team_forecasts"]:
            if s is t and r["category"] in chart_amendment.FLAGS:
                continue
            cases.append(add(s, r, "Team", r["category"], r))
    for r in t["player_forecasts"]:
        for k in categories(r["position"]):
            cases.append(
                add(
                    t,
                    r,
                    "Player conditional",
                    k,
                    r["forecasts"].get(k),
                    r["player_id"],
                    r["player"],
                    r["position"],
                )
            )
    for g in a["groups"]:
        cases.append(add(a, g, "Allocation budget", g["category"], g["budget"]))
        for r in g["members"]:
            cases.append(
                add(a, g, "Allocation member", g["category"], r, r["player_id"], r["player"], r["position"])
            )
    for r in a["abstentions"]:
        for k in opportunity_allocation.CATEGORIES:
            item = {
                **r,
                "opponent": next(
                    q["opponent"]
                    for q in a["groups"]
                    if q["event"] == r["event"] and q["team"] == r["team"]
                ),
            }
            cases.append(add(a, item, "Allocation member", k, None, r["player_id"], pos=r["position"]))
    return cases


def evaluate(rows, observed):
    keys = (
        "season",
        "week",
        "model",
        "origin",
        "scope",
        "position",
        "category",
        "period",
        "source_revision",
    )
    groups = defaultdict(list)
    for r in rows:
        groups[tuple(r[k] for k in keys)].append(r)
    out = []
    for group, pool in groups.items():
        known = [r for r in pool if r["actual"] is not None and r["_supported"]]
        observed_all = [r for r in pool if r["actual"] is not None]
        issued = sum(r["_supported"] for r in pool)
        errors = [r["error"] for r in known if r["error"] is not None]
        binary = [
            r
            for r in known
            if r["category"] in {"h1_ge100", "h2_ge100", "both_ge100", "p_five_given_appearance"}
        ]
        multi = [r for r in known if r["probability_vector"]]
        prob = [(r["point"] if r["actual"] else 1 - r["point"]) for r in binary] + [
            r["probability_vector"][r["actual"]] for r in multi
        ]
        bounded = [r for r in known if None not in (r["p10"], r["p90"])]
        crps = [play_distribution.summarize(r["_law"], r["actual"])["crps"] for r in known if r["_law"]]
        revisions = sorted({r["outcome_revision"] for r in observed_all})
        out.append(
            dict(
                zip(keys, group),
                eligible=len(pool),
                issued=issued,
                support_abstentions=len(pool) - issued,
                unknown_outcomes=len(pool) - len(observed_all),
                known_outcomes=len(observed_all),
                known_with_forecast=len(known),
                known_without_forecast=len(observed_all) - len(known),
                unknown_with_forecast=issued - len(known),
                unknown_without_forecast=len(pool) - issued - (len(observed_all) - len(known)),
                outcome_observation_scope="Supported grades plus separately observed eligible abstentions with verified positive offensive use and player identity",
                forecast_coverage=issued / len(pool),
                distinct_eligible_games=len({r["event"] for r in pool}),
                distinct_issued_games=len({r["event"] for r in pool if r["_supported"]}),
                coverage=len(known) / len(pool),
                distinct_games=len({r["event"] for r in known}),
                dnp_verified=None,
                dnp_status="Independent statistical DNP evidence unavailable in this product",
                mae=mean(map(abs, errors)) if errors and not (binary or multi) else None,
                rmse=sqrt(mean(x * x for x in errors)) if errors and not (binary or multi) else None,
                signed_bias=mean(errors) if errors else None,
                binary_brier=mean(r["error"] ** 2 for r in binary) if binary else None,
                multiclass_sum_brier=mean(
                    sum((p - (i == r["actual"])) ** 2 for i, p in enumerate(r["probability_vector"]))
                    for r in multi
                )
                if multi
                else None,
                natural_log_loss=mean(-log(p) for p in prob) if prob and all(prob) else None,
                infinite_log_loss_cases=prob.count(0),
                bounded_cases=len(bounded),
                interval_coverage=mean(r["p10"] <= r["actual"] <= r["p90"] for r in bounded)
                if bounded
                else None,
                empirical_crps=mean(crps) if crps else None,
                crps_cases=len(crps),
                outcome_revision=", ".join(revisions) or None,
                grade_observed_at=max((observed[v] for v in revisions if v in observed), default=None),
            )
        )
    return out


def publish(root, cache, *, asset_cache=None):
    from .play_grade_extended import load_amendment

    for spec, path in (asset_cache or {}).values():
        ev.src.check(path.read_bytes(), spec)
    t, w = play_grade.load_packet(root)
    c = load_amendment(root, w["sha256"])
    a = opportunity_allocation.load(root)
    status = json.loads((root / "site/data/status.json").read_bytes())
    lookup = {k: [] for k in COLUMNS}

    def add(doc, scope, grades, hfolder, successor):
        t = doc["team_player"]
        season = t["season"]
        week = t["week"]
        observed = {
            v["revision"]: v["observed_at"]
            for file in hfolder.glob("*.json")
            for v in [json.loads(file.read_bytes())]
        }
        from .weekly_issuance_labels import read_active

        final_sides = {(r["event"], r["team"]) for r in grades if r.get("graded")}
        cases = emit_cases(doc, grades, season, week, read_active(hfolder, final_sides))
        budget_laws = {(g["event"], g["team"], g["category"]): g for g in doc["allocation"]["groups"]}
        if (season, week) == (2026, 13):
            source = root / "reports/audit4/weekly-w13-laws.json"
            laws = json.loads(source.read_bytes())
            if (
                laws["original_sha256"] != ev.digest(ev.encode(t))
                or laws["ftn_sha256"] != ev.digest(ev.encode(doc["chart"]))
                or laws["earlier_feature_sha256"] != t["feature_source_sha256"]
                or ev.digest(source.read_bytes()) != ORIGINAL_MASSES_SHA
            ):
                raise ValueError("Reconstructed W13 empirical laws lost their original binding")
            for r in cases:
                if r["scope"] == "Team":
                    prefix = r["position"] + "." if r["position"] else ""
                    name = prefix + r["category"]
                    if r["category"] == "score_points" and r["period"] != "FULL" or r["position"]:
                        name += "." + r["period"]
                    r["_law"] = laws["model_laws"][r["model"]]["/".join((r["event"], r["team"], name))]
                elif r["scope"] == "Allocation budget":
                    g = budget_laws[(r["event"], r["team"], r["category"])]
                    r["_law"] = [(o["budget"], o["weight"]) for o in g["scenarios"]]

        lookup["weekly_play_evaluation"].extend(evaluate(cases, observed))
        if successor:
            lookup["weekly_play_targets"].extend(
                [{k: v for k, v in r.items() if not k.startswith("_")} for r in cases]
            )
        else:
            lookup["weekly_play_targets"].extend(
                [
                    {k: v for k, v in r.items() if not k.startswith("_")}
                    for r in cases
                    if r["scope"] == "Team" and r["category"] in play_distribution.PRIMARY
                ]
            )
        for key in ev.FILES:
            item = doc[key]
            model = item["version"]
            rows = [r for r in cases if r["model"] == model and r["actual"] is not None]
            revs = sorted({r["outcome_revision"] for r in rows})
            raw_path = (
                (ev.folder(season, week) / ev.FILES[key])
                if successor
                else {
                    "team_player": play_grade.ORIGIN,
                    "chart": chart_amendment.REL,
                    "allocation": opportunity_allocation.REL,
                }[key]
            )
            proof = ev.selection_git.verified_history(root, raw_path)
            url = f"https://github.com/{ev.REPO}/blob/{proof['commit']}/{raw_path}" if proof else None
            lookup["weekly_play_issue_status"].append(
                dict(
                    season=season,
                    week=week,
                    model=model,
                    origin=item["issued_utc"],
                    status=scope,
                    source_url=f"https://github.com/{ev.src.sources.REPO}/blob/{t['source_board']}/{ev.src.sources.BOARD_PATH}",
                    origin_url=url,
                    origin_sha256=ev.digest(ev.encode(item)),
                    checked_at=status["checked_at"],
                    cutoff=item["cutoff_utc"],
                    issued_at=item["issued_utc"],
                    first_kickoff=min((r["kickoff"] for r in t["team_forecasts"]), key=instant),
                    source_revision=t["source_board"],
                    latest_board_revision=status["source_revision"],
                    team_sides=len(t["sampling_support"]),
                    supported_players=sum(bool(r["forecasts"]) for r in t["player_forecasts"]),
                    eligible_players=len(t["player_forecasts"]),
                    official_final_targets=sum(r["_supported"] for r in rows),
                    observed_eligible_targets=len(rows),
                    outcome_revision=", ".join(revs) or None,
                    grade_observed_at=max((observed[r] for r in revs if r in observed), default=None),
                )
            )

    from . import play_grade_integrity as integrity
    import tempfile

    native = json.loads((root / "site/data/play_grades/grades.json").read_bytes())
    add(
        dict(team_player=t, chart=c, allocation=a),
        "Original pregame Git witnesses",
        [r for r in native if r.get("graded")],
        root / integrity.FOLDER,
        False,
    )
    for rel in ev.all_issues(root):
        issue = ev.local_issue(root, rel)
        state = ev.admitted(root, rel, issue)
        gr = []
        if state == "VERIFIED_PREGAME":
            grade_state = play_grade.run(root, cache, issue=issue, asset_cache=asset_cache)
            if grade_state in {"EXTERNAL_ARCHIVE_UNAVAILABLE", "PENDING_OR_LATE_GIT"}:
                state = grade_state
            gr = json.loads(
                (
                    cache / "weekly-grade-view" / ev.digest(ev.encode(issue["meta"])) / "grades.json"
                ).read_bytes()
            )
        add(
            issue,
            state,
            [r for r in gr if r.get("graded")],
            root
            / "releases/weekly-play-grades"
            / str(issue["meta"]["season"])
            / f"w{issue['meta']['week']:02}",
            True,
        )
    intake = cache / "weekly-intake.json"
    check = (
        json.loads(intake.read_bytes())
        if intake.exists()
        else dict(status="Source release", detail="Active verified board", checked_at=status["checked_at"])
    )
    lookup["weekly_play_issue_status"].append(
        dict(
            season=status["season"],
            week=status["week"],
            model="Weekly research intake",
            origin=None,
            status=check["status"] + " · " + check["detail"],
            source_revision=status["source_revision"],
            latest_board_revision=status["source_revision"],
            checked_at=check["checked_at"],
            official_final_targets=None,
        )
    )
    pack = root / "site/data/weekly_play_research"
    pack.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=pack.parent) as tmp:
        directory = Path(tmp) / "publication"
        directory.mkdir()
        meta = []
        for k, rows in lookup.items():
            title, labels = COLUMNS[k]
            parts = []
            for n in range(0, len(rows), 1000):
                name = f"{k}-{n // 1000 + 1:03}.json"
                spec, raw = view(
                    k,
                    title,
                    "A statistical research origin retains its own eligibility, points, uncertainty, and independent final source. Week 13 target details remain in the existing period and allocation tables.",
                    URL,
                    labels.split(),
                    rows[n : n + 1000],
                    name,
                )
                (directory / name).write_bytes(raw)
                parts.extend(spec["partitions"])
            spec.update(
                partitions=parts,
                row_count=len(rows),
                denominator="Original eligible target/event at its recorded model, period and cutoff",
                status="Prospective research",
            )
            meta.append(spec)
        # The private post-game grade can be newer than the frozen board's last refresh.
        as_of = max(
            [status["checked_at"], check["checked_at"]]
            + [r["grade_observed_at"] for r in lookup["weekly_play_issue_status"] if r.get("grade_observed_at")],
            key=instant,
        )
        (directory / "index.json").write_bytes(
            ev.encode(dict(schema_version=1, as_of=as_of, datasets=meta))
        )
        validate_pack(directory / "index.json")
        old = Path(tmp) / "old"
        if pack.exists():
            pack.rename(old)
        try:
            directory.rename(pack)
        except OSError:
            if old.exists():
                old.rename(pack)
            raise
    return {k: len(v) for k, v in lookup.items()}
