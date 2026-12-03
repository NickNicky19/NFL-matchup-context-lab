"""Independent SQLite reconciliation of published v3 case counts, scoring and defensive ranks."""

import argparse
import json
from pathlib import Path
import sqlite3
from decimal import Decimal, ROUND_HALF_EVEN


def read(path):
    return json.loads(path.read_bytes())


def verify(previous, private, public):
    s = sqlite3.connect(":memory:")

    # SQLite ROUND uses half-away at exact ties. The frozen ranking convention
    # rounds a binary64 quotient to nearest, ties even, at five decimals.
    def round_even(value, precision):
        if value is None:
            return None
        return float(
            Decimal.from_float(float(value)).quantize(Decimal(1).scaleb(-precision), rounding=ROUND_HALF_EVEN)
        )

    s.create_function("ROUND_EVEN", 2, round_even)
    s.executescript(
        """
        CREATE TABLE grades (week, event, player, category, old, actual, grade, raw, half, full, PRIMARY KEY(week,event,player,category));
        CREATE TABLE people (team, role, category, actual, opportunity, row_id, PRIMARY KEY(team,role,category,row_id)) WITHOUT ROWID;
    """
    )
    # Reopen one-to-one original offer, points and revision from owner-held identities.
    old = {
        (p["week"], p["event"], p["player_id"], p["category"]): p
        for p in read(previous / "result/provider_cases.json")
    }
    newer = read(private / "provider-grades.json")
    for r in newer:
        k = tuple(r["key"])
        p = old.pop(k)
        if (
            any(r[m] != p[m] for m in ("none", "half", "full", "line", "book"))
            or r["old_actual"] != p["actual"]
        ):
            raise ValueError("Original bound forecast/offer/outcome was altered")
        if r["old_actual"] is not None and r["old_actual"] != r["new_actual"]:
            raise ValueError("Earlier numerical outcome changed")
        s.execute(
            "INSERT INTO grades VALUES(?,?,?,?,?,?,?,?,?,?)",
            (*k, r["old_actual"], r["new_actual"], r["after"], r["none"], r["half"], r["full"]),
        )
    if old:
        raise ValueError("Dropped original opportunity")
    actuals = {r[0]: r[1] for r in s.execute("SELECT grade,count(*) FROM grades GROUP BY 1")}
    manifest = read(public / "integrity-summary.json")
    if actuals != manifest["revised_provider"]:
        raise ValueError("Grade closure differs")
    measures = 0
    for r in manifest["provider_point_scores_and_directions"]:
        column = {"none": "raw", "half": "half", "full": "full"}[r["model"]]
        value = "old" if r["edition"] == "previous" else "actual"
        count, mae, mse, bias = s.execute(
            f"SELECT count({value}),avg(abs({column}-{value})),avg(({column}-{value})*({column}-{value})),avg({column}-{value}) FROM grades WHERE category=?",
            (r["category"],),
        ).fetchone()
        if [count, round(mae, 6), round(mse**0.5, 6), round(bias, 6)] != [
            r["scored"],
            r["mae"],
            r["rmse"],
            r["bias"],
        ]:
            raise ValueError("Independent SQL forecast errors differ")
        measures += 4
    affected = {
        (r["event"], r["team"], r["player_id"], r["category"]): r
        for r in read(private / "affected-native-cases.json")
    }
    for i, r in enumerate(read(previous / "supplement-ranks/rank-support-cases.json")):
        key = (r["nflverse_game"], r["team"], r["player_id"], r["category"])
        update = affected.pop(key, None)
        value = update["new_value"] if update else r["qualified"]
        den = update["new_den"] if update else r["qualified_den"]
        s.execute(
            "INSERT INTO people VALUES (?,?,?,?,?,?)",
            (r["opponent"], r["position"], r["category"], value, den, i),
        )
    if affected:
        raise ValueError("Unmatched defensive correction")
    s.execute("CREATE TABLE groups (team,role,category,event,value,PRIMARY KEY(team,role,category,event))")
    for q in read(private / "position-game-v3.json"):
        s.execute(
            "INSERT INTO groups VALUES (?,?,?,?,?)",
            (q["opponent"], q["position"], q["category"], q["event"], q["strict"]),
        )
    query = """
        WITH raw AS (SELECT team,role,category,COUNT(*) AS appearances,COUNT(actual) AS known,
               ROUND_EVEN(AVG(actual),5) AS pr,
               SUM(CASE WHEN actual IS NOT NULL AND opportunity>0 THEN opportunity ELSE 0 END) AS opp,
               ROUND_EVEN(SUM(CASE WHEN opportunity>0 THEN actual END) * 1.0/
                     SUM(CASE WHEN actual IS NOT NULL AND opportunity>0 THEN opportunity END),5) AS eff
             FROM people GROUP BY 1,2,3),
        teams AS (SELECT team,role,category, COUNT(event) AS n,COUNT(value) AS complete,ROUND_EVEN(AVG(value),5) AS grp
                 FROM groups GROUP BY 1,2,3),
        both AS (SELECT raw.*,n,complete,grp FROM raw JOIN teams USING(team,role,category))
        SELECT team,role,category,appearances,known,opp,n,complete,pr,eff,grp,
          RANK() OVER(PARTITION BY role,category ORDER BY pr IS NULL,CASE WHEN category='pass_int' THEN -pr ELSE pr END),
          RANK() OVER(PARTITION BY role,category ORDER BY eff IS NULL,CASE WHEN category='pass_int' THEN -eff ELSE eff END),
          RANK() OVER(PARTITION BY role,category ORDER BY grp IS NULL,CASE WHEN category='pass_int' THEN -grp ELSE grp END)
        FROM both
    """
    ranks = {(r["team"], r["position"], r["category"]): r for r in read(public / "integrity-ranks.json")}
    checks = 0
    for team, role, cat, apps, known, opp, n, complete, pr, eff, grp, rp, re, rg in s.execute(query):
        z = ranks.pop((team, role, cat))
        if (apps, known, opp, n, complete) != (
            z["appearances"],
            z["known"],
            z["opportunities"],
            z["scheduled_games"],
            z["complete"],
        ):
            raise ValueError("Independent denominators differ")
        for value, rk, field in ((pr, rp, "production"), (eff, re, "efficiency"), (grp, rg, "group")):
            if z[field] != value or z[field + "_rank"] != (rk if value is not None else None):
                raise ValueError(
                    f"Independent {team}/{role}/{cat}/{field}: {value} ({rk}) versus {z[field]} ({z[field + '_rank']})"
                )
        checks += 11
    if ranks:
        raise ValueError("Incomplete independent defensive reconstruction")
    result = dict(
        original_opportunities_verified=len(newer),
        states=actuals,
        statistical_score_fields=measures,
        defensive_rank_fields=checks,
        rank_identity_count=checks // 11,
        convention="SQLite AVG and competition RANK with missing held outside competitors and interception pressure reversed",
        sqlite_version=sqlite3.sqlite_version,
    )
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("previous", "private", "public", "out"):
        p.add_argument("--" + key, type=Path, required=True)
    args = p.parse_args()
    result = verify(args.previous, args.private, args.public)
    args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result, sort_keys=True))
