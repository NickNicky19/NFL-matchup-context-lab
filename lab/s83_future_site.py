"""Render the prospective source/grade tables exclusively from public aggregate inputs."""
import argparse
from pathlib import Path
from . import s83_future as f


def table(u,g,s81,w):
    rows=[]
    for result,grade in zip(u["lists"],g["summary"]["lists"],strict=True):
        f.require(all(result[k]==grade[k] for k in ("mode","method","side","comparator")),"Grade and issue comparison differ")
        rows.append(dict(study="S83 complete-policy first six" if result["mode"]=="complete" else "S83 fixed-side first six",
            venue="Sleeper Player Picks",status="Witnessed; awaiting statistical finals" if grade["unknown"]==grade["filled"] else "Witnessed statistical grade",
            season=u["season"],week=u["week"],issued_at=u["issued_at"],observation_utc=u["observed"],method=result["method"],side=result["side"],
            reference="Classic",challenger=result["comparator"],eligible=result["common"],supported=result["side_eligible"],requested=6,filled=grade["filled"],
            unfilled=grade["unfilled"],graded=grade["decided"],wins=grade["wins"],losses=grade["losses"],unknown=grade["unknown"],dnp=grade["dnp"],
            push=grade["push"],completely_graded=grade["completely_graded"],all_hit=grade["all_hit"],games=u["games"],athletes=u["athletes"],
            observed_terms=u["coverage"]["eligible"],confirmation_weeks=0,primary=result["mode"]=="complete" and result["comparator"]=="contracted",
            evidence=f"Shared pregame board; {u['athletes']} athletes and {u['games']} games across all rows. Each source-term and side must retain its own eligible membership and original order."))
    rows.append(dict(study="Priority venue capture",venue="PrizePicks",season=s81["season"],week=s81["week"],observation_utc=s81["inspected_at"],
        status="Awaiting original term-specific active side and observation",eligible=s81["qualified_prizepicks_offers"],observed_terms=s81["qualified_prizepicks_offers"],issued=0,
        evidence=f"{s81['observed_statistical_offers']} current Website terms inspected. No PrizePicks primary label. Market-wide completeness unknown."))
    rows.append(dict(study="Original Sections 79 and 80",venue="Registered source",season=w["requested_season"],week=w["requested_week"],
        source_week=w["observed_week"],observation_utc=w["observed_at"],status="Requested Week 14; source supplied Week 13",
        issued=0,evidence="Unavailable board, no alternate venue issued under the original protocols."))
    return {"forward":rows}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("reports",type=Path);parser.add_argument("output",type=Path)
    a=parser.parse_args();f.save(a.output,table(*(f.load(a.reports/n) for n in ("future-issue.json","future-grade.json","future-prizepicks-producer-scan.json","future-week14-source.json"))))
