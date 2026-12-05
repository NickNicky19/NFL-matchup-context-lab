"""Compare original and no-personal-history policies on identical immutable support strata."""
import argparse
from fractions import Fraction as F
from pathlib import Path
from .s77_windows import digest,encode,gz_records,ROOT
from .s81a_recovered_score import FRAMES,MODELS,metrics,series
from .s81a_recovered_coherence import ORIGINAL


def run(private,public):
    for name,h in ORIGINAL.items():
        if digest(private/name)!=h:raise ValueError("Archived case identity changed")
    forecasts=list(gz_records(private/"predictions.ndjson.gz"))
    labels={r["case"]:r for r in gz_records(private/"labels.ndjson.gz")}
    report=dict(scope="Section 81 requested common support and full-policy sensitivity. Descriptive breakdown of the frozen original, no additional method selection or probability fitting.",
                sources=ORIGINAL,panels=[])
    for key,rows in series(forecasts):
        if key["side"] not in ("both","any observed"):continue
        for support,subset in (("returning player with at least four earlier games",[r for r in rows if not r["personal_fallback"]]),
                               ("registered role fallback",[r for r in rows if r["personal_fallback"]]),
                               ("full policy",rows)):
            for m in (*MODELS,"neutral"):
                p,n,_=metrics(subset,m,labels)
                odds=[r for r in subset if F(r["line"]).denominator!=1]
                pbin,_,_=metrics(odds,m,labels)
                result=dict(**key,support=support,method=m,**p,matched_noninteger_log_loss=pbin["log_loss"],
                            matched_noninteger_log_state=pbin["log_loss_state"])
                if key["category"]!="all" and m in MODELS:
                    result.update({k:n[k] for k in ("mae","rmse","bias")})
                report["panels"].append(result)
    path=public/"recovered-support.json";path.write_bytes(encode(report))
    return path


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for n in ("private","public"):parser.add_argument("--"+n,type=Path,required=True)
    a=parser.parse_args()
    path=run(a.private,a.public);print(path,digest(path))
