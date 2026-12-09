"""Offline aggregate replay from private, derived, appearance-qualified Section 85 cases."""
import argparse
import json
from pathlib import Path

from .s85_webprops import CATEGORIES, EXTERNAL, grade, point_summary, read, require, sha, site_rows, summary, write


def replay(case_file, report_file, site_file, destination=None):
    report=read(report_file)
    require(sha(case_file.read_bytes())==report["private_grade_sha256"],"Wrong private case bytes")
    cases=read(case_file)
    selected=cases["lists"]
    for r in selected:
        require(grade(r["state"],r["actual"],r["line"],r["direction"])==r["grade"],"Statistical decision changed")
    for row in report["statistics"]:
        members=[r for r in selected if r["edition"]==row["edition"] and r["direction"]==row["side"] and r["rank"]<=row["capacity"]]
        require([r["rank"] for r in members]==list(range(1,len(members)+1)),"Broken original prefix")
        derived=summary(members,row["capacity"])
        require(all(row[k]==v for k,v in derived.items()),"Original-list summary mismatch")
        for cat in CATEGORIES:
            require(row["by_category"][cat]==summary([r for r in members if r["key"]==cat]),"Category composition mismatch")
    for r in report["numerical"]:
        rows=[p for p in cases["points"] if p["method"]==r["method"] and r["category"] in ("all",p["key"])]
        derived=point_summary(rows)
        require(all(r[k]==v for k,v in derived.items()),"Point metrics mismatch")
    for r in report["exact_line_directions"]:
        pool=[p for p in cases["points"] if p["method"]==r["method"] and r["category"] in ("all",p["key"])
              and p["line_from"] in EXTERNAL and p["line"] is not None]
        rows=[dict(p, grade=grade(p["state"],p["actual"],p["line"],r["side"])) for p in pool
              if p["point"] is not None and p["point"]!=p["line"] and (p["point"]>p["line"])==(r["side"]=="over")]
        require(r["external_terms"]==len(pool) and all(r[k]==v for k,v in summary(rows).items()),"Strict direction mismatch")
    for r in report["original_ordinary_leans"]:
        pool=[p for p in cases["ordinary"] if p["method"]==r["edition"] and r["category"] in ("all",p["key"])]
        rows=[p for p in pool if p["direction"]==r["side"]]
        require(r["external_terms"]==len(pool) and all(r[k]==v for k,v in summary(rows).items()),"Original lean mismatch")
    # Compute expected site bytes independently of its on-disk serialization.
    data=site_rows(report)
    raw=(json.dumps(data,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()
    require(raw==site_file.read_bytes(),"Site aggregate projection mismatch")
    receipt=dict(source=report["source_revision"],point_rows=len(cases["points"]),original_lean_rows=len(cases["ordinary"]),
        frozen_list_members=len(selected),ranked_summaries=len(report["statistics"]),site_rows=len(data),
        verified_site_sha256=sha(raw),private_case_sha256=sha(case_file.read_bytes()),
        scope="Derived private-case replay of point errors, strict and ordinary directions, ordered mixed-board prefixes and category compositions. Source reauthentication, upstream PDFs and venue settlement are separate.")
    if destination:
        write(destination,receipt)
    return receipt


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("cases","report","site","receipt"):p.add_argument(key,type=Path)
    a=p.parse_args()
    replay(a.cases,a.report,a.site,a.receipt)
