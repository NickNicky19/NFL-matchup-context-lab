"""Descriptive counts, matched game histories and uncertainty for external-v1."""
from collections import defaultdict, Counter
import random
from statistics import mean


def source_coverage(db, files):
    groups=defaultdict(dict)
    for r in db.execute("SELECT * FROM coverage ORDER BY revision,season,scope"):
        groups[r["revision"],r["season"]][r["scope"]]=r["n"]
    result=[]
    for (name,year),d in sorted(groups.items()):
        weeks=[int(k.split("_")[1]) for k in d if k.startswith("week_")]
        missing=sum(v for k,v in d.items() if not k.startswith("week_") and k not in {
            "source_rows","outside_scope","verified_inventory_only","ingested"})
        retained=d.get("ingested",0)
        scope="Retrospective" if retained else "Source inventory"
        result.append(dict(source=files[name]["family"],asset=name,season=year or None,
                           first_week=min(weeks,default=None),last_week=max(weeks,default=None),
                           source_rows=d["source_rows"],retained=retained,
                           outside_scope=d.get("outside_scope",0),inventory_only=d.get("verified_inventory_only",0),
                           unresolved=missing,release_updated=files[name]["source_updated_at"],
                           collected=files[name]["observed_at"],status=scope))
    result.append(dict(source="pbp_participation",asset=None,season=2026,source_rows=None,retained=0,
                       unresolved=None,status="No 2026 release; FTN full-season delivery"))
    return result


def workload_rows(db):
    # Roster can have multiple position listings. Count as unknown on conflicts.
    q="""WITH roles AS (SELECT season,week,team,gsis,
            CASE WHEN COUNT(DISTINCT position)=1 THEN MAX(position) END pos
            FROM roster WHERE gsis IS NOT NULL GROUP BY season,week,team,gsis)
        SELECT e.season,f.team,r.pos AS position,f.kind,
            COUNT(*) AS records, COUNT(DISTINCT f.gsis) AS players,COUNT(DISTINCT e.id) AS games,
            SUM(CASE WHEN f.binding='Later ID crosswalk plus team-week GSIS' THEN 1 ELSE 0 END) AS late_id_bridge
        FROM player_fact f JOIN event e ON e.id=f.event
        LEFT JOIN roles r ON r.season=e.season AND r.week=e.week AND r.team=f.team AND r.gsis=f.gsis
        GROUP BY e.season,f.team,r.pos,f.kind ORDER BY e.season,f.team,r.pos,f.kind"""
    return [dict(r,status="Descriptive evidence") for r in db.execute(q)]


def depth_rows(db):
    q="""SELECT season,team,COUNT(*) AS source_slots,COUNT(DISTINCT gsis) AS identified_players,
            SUM(CASE WHEN gsis IS NULL THEN 1 ELSE 0 END) AS unidentified_slots,
            COUNT(DISTINCT dt) AS timestamped_snapshots, MIN(dt) AS first_timestamp, MAX(dt) AS last_timestamp,
            COUNT(DISTINCT week) AS weeks_labeled
         FROM depth GROUP BY season,team ORDER BY season,team"""
    return [dict(r,status="Source-updated; original availability unknown") for r in db.execute(q)]


def environment_pairs(hist):
    metrics=(("QB","Passing yards","passing_yards","attempts"),
             ("RB","Rushing yards","rushing_yards","carries"),
             ("WR","Receiving yards","receiving_yards","targets"))
    rows=[]
    for role,category,y,v in metrics:
        q=f"""SELECT g.season,p.gsis_id,p.player_label,g.game_id,w.wind_mph,p.{y} AS yards,p.{v} AS volume
            FROM player_game p JOIN games g USING(game_id) JOIN schedule_weather w USING(game_id)
            WHERE p.position=? AND g.season BETWEEN 2017 AND 2025 AND g.home_points IS NOT NULL
            AND g.away_points IS NOT NULL AND g.schedule_roof IN('open','outdoors') AND p.{v}>0
            AND p.{y} IS NOT NULL AND (w.wind_mph>=15 OR w.wind_mph BETWEEN 0 AND 7)
            ORDER BY g.season,p.gsis_id,g.game_id"""
        groups=defaultdict(lambda: [[],[]])
        for r in hist.execute(q,(role,)):
            groups[r["season"],r["gsis_id"]][0 if r["wind_mph"]>=15 else 1].append(r)
        for (year,player),(wind,calm) in sorted(groups.items()):
            if min(len(wind),len(calm))<2:continue
            if len({r['game_id'] for r in wind+calm})!=len(wind)+len(calm):
                raise ValueError("Duplicate environmental player-game identity")
            wind_n=sum(r["volume"] for r in wind);calm_n=sum(r["volume"] for r in calm)
            a=sum(r["yards"] for r in wind)/wind_n;b=sum(r["yards"] for r in calm)/calm_n
            rows.append(dict(season=year,player=wind[-1]["player_label"],gsis_id=player,position=role,
                             category=category,denominator=v,wind_games=len(wind),calm_games=len(calm),
                             wind_opportunities=wind_n,calm_opportunities=calm_n,high_wind_rate=round(a,4),
                             calm_rate=round(b,4),difference=round(a-b,4),status="Retrospective"))
    summaries=[]
    for role,category,_,v in metrics:
        pairs=[r for r in rows if r["position"]==role]
        if not pairs:continue
        blocks=defaultdict(list)
        for r in pairs:blocks[r["season"]].append(r["difference"])
        sums={y:(sum(vals),len(vals)) for y,vals in blocks.items()}
        rng=random.Random(20261203);draws=[];years=sorted(blocks)
        for _ in range(10000):
            sample=rng.choices(years,k=len(years));draws.append(sum(sums[y][0] for y in sample)/sum(sums[y][1] for y in sample))
        draws.sort()
        summaries.append(dict(position=role,category=category,denominator=v,player_seasons=len(pairs),
                              players=len({r["gsis_id"] for r in pairs}),season_blocks=len(years),
                              difference=round(mean(r["difference"] for r in pairs),4),lower_95=round(draws[250],4),
                              upper_95=round(draws[9749],4),status="Descriptive only"))
    return rows,summaries


def chart_coverage(db):
    q="""SELECT e.season,e.week,c.kind,COUNT(*) AS source_plays,COUNT(DISTINCT c.event) AS games,
             SUM(json_extract(c.metrics,'$.n_defense_box') IS NOT NULL) AS known_box,
             SUM(json_extract(c.metrics,'$.n_pass_rushers') IS NOT NULL) AS known_rushers,
             SUM(json_extract(c.metrics,'$.is_motion') IS NOT NULL) AS known_motion,
             SUM(json_extract(c.metrics,'$.route') IS NOT NULL) AS known_route,
             SUM(json_extract(c.metrics,'$.defense_coverage_type') IS NOT NULL) AS known_coverage
          FROM chart c JOIN event e ON c.event=e.id GROUP BY e.season,e.week,c.kind ORDER BY e.season,e.week,c.kind"""
    return [dict(r,status="Retrospective",source="FTN Data via nflverse") for r in db.execute(q)]
