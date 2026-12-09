"""Record scoped grade and original-edition progression after all fourteen final games."""

import argparse
from collections import Counter
from pathlib import Path

from . import s82_editorial_grade, s85_grades as g
from .selection_policy import digest


def editorial(source, stage):
    src, at, assets, data = g.observed(source)
    data, evidence = g.reviewed_rb_credits(data, assets, source / "gamebooks")
    at = max(at, evidence["read_at"])
    path = stage / "section82/editorial-shadow"
    pkt, seal, w = s82_editorial_grade.frozen(path)
    units, final, inactive = s82_editorial_grade.graded_units(
        pkt["predictions"],
        src,
        at,
        source / "asset-cache",
        source / "inactive",
        {(src["revision"], at): (assets, data)},
    )
    result = s82_editorial_grade.assemble(
        pkt,
        s82_editorial_grade.COMMITMENT,
        seal["private_issue_sha256"],
        src,
        at,
        units,
        final,
        inactive,
    )
    previous = g.read(path / "grades/editions/current.json")["grade"]
    return dict(
        original_forecast_sha256=seal["private_issue_sha256"],
        predecessor=previous,
        candidate_case_commitment=digest(result),
        source_observed=at,
        gamebook_sha=evidence["pdf_sha256"],
        eligible=len(units),
        issued=seal["forecast_terms"],
        states=dict(Counter(v[0] for v in units)),
        known=result["known"],
        original_lists=result["statistical_lists"],
        status="Separate statistical reconciliation of the original 23 first-party editorial statements",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sources", type=Path)
    p.add_argument("staging", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    g.save(a.output, editorial(a.sources, a.staging))
