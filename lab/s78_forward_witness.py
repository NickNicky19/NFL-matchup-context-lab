"""Read an immutable public issue via independent GitHub Contents and raw HTTPS responses."""

import argparse
from email.utils import parsedate_to_datetime
import json
from pathlib import Path

from . import s77_owner_refresh as github
from .evaluate import instant
from .s78_forward import ROOT, now
from .s77_grade import hashed
from .selection_policy import encoded
from .sources import git_blob, immutable_revision, immutable_write


def observe(commit, path, out):
    commit = immutable_revision(commit)
    raw = path.read_bytes()
    pub = json.loads(raw)
    if pub.get("schema") in (
        "s78-public-issue/1",
        "s90-category-orders/1",
        "s78-blinded-aggregate-commitment/1",
    ):
        kickoff, order, count = (
            pub["cohort_first_kickoff"],
            pub["ordered_membership_sha256"],
            pub["case_count"],
        )
    elif pub.get("schema") == "s78-exploratory-grid-issue/1":
        kickoff, order, count = pub["cohort_first_kickoff"], None, pub["case_count"]
    elif pub.get("id") == "s78-exact-historical-mixture-transport-v1":
        kickoff, order, count = (
            pub["earliest_kickoff"],
            pub["membership_sha256"],
            pub["eligible"],
        )
    else:
        raise ValueError("Unregistered forecast issue schema")
    relative = path.resolve().relative_to(ROOT)
    body, contents = github.get_file(relative.as_posix(), commit, github.fetch)
    plain, trace = github.fetch(
        f"https://raw.githubusercontent.com/NickNicky19/NFL-matchup-context-lab/{commit}/{relative.as_posix()}",
        maximum=2_000_000,
        accept="application/json",
    )
    if raw != body or raw != plain:
        raise ValueError("Independent issue readback differs")
    at = now()
    for clock in (
        parsedate_to_datetime(trace["http_date"]),
        parsedate_to_datetime(contents["http_date"]),
        instant(at),
    ):
        if not instant(pub["issued_at"]) <= clock < instant(kickoff):
            raise ValueError(
                "First authenticated service receipt is outside the prospective window"
            )
    result = dict(
        schema="s78-github-pregame-witness/1",
        commit=commit,
        path=relative.as_posix(),
        blob=git_blob(raw),
        public_sha256=hashed(raw),
        case_identity_sha256=pub["case_identity_sha256"],
        ordered_membership_sha256=order,
        private_packet_sha256=pub["private_packet_sha256"],
        issued_at=pub["issued_at"],
        first_kickoff=kickoff,
        observed_at=at,
        github_raw_date=trace["http_date"],
        github_contents_date=contents["http_date"],
        github_raw_url=trace["url"],
        github_contents_url=contents["url"],
        case_count=count,
        source="HTTPS GET for exact raw response bytes and pinned Git blob from GitHub Contents",
    )
    if pub.get("schema") == "s78-exploratory-grid-issue/1":
        result.pop("ordered_membership_sha256")
        result["feature_array_sha256"] = pub["features_sha256"]
        result["ordered_case_sha256"] = pub["case_identity_sha256"]
    immutable_write(out, encoded(result))
    if pub.get("schema")=="s78-public-issue/1" and path.name=="issue.json":
        from .s90_forward import eligible, ISSUE, PROOF
        if eligible(pub) and path.with_name(ISSUE).is_file() and not out.with_name(PROOF).exists():
            observe(commit,path.with_name(ISSUE),out.with_name(PROOF))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("commit")
    parser.add_argument("issue", type=Path)
    parser.add_argument("out", type=Path)
    a = parser.parse_args()
    r = observe(a.commit, a.issue, a.out)
    print(r["public_sha256"], r["observed_at"])
