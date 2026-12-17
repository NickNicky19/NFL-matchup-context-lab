"""Attest a completed Lab refresh, its exact Git publication and independently reopened ledgers."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import tempfile
from time import sleep
from urllib.parse import quote, urlencode

from . import origin_audit as origin, sources
from .evaluate import instant
from .pages import API, PUBLIC, REPO
from .release import append_status, validate_pack
from .verify_audit1 import audit, github_get as get

RAW = f'https://raw.githubusercontent.com/{REPO}/'
STEPS = (
    'Refresh from the verified producer and preserve the first capture',
    'Check each dataset, Pages subpath, mobile widths and browser interactions',
    'Verify publication and persist only research outputs',
    'Publish the site-only branch and verify GitHub Pages',
)
HEALTH_STEP = 'Surface degraded upstream health after publishing retained research'
ROOT = Path(__file__).resolve().parents[1]
require = origin.require


def require_run(run, *, inspect_failure=False):
    conclusions = ('success', 'failure') if inspect_failure else ('success',)
    if (run['repository']['full_name'] != REPO or run['head_branch'] != 'main'
            or run['path'] != '.github/workflows/research.yml'
            or run['event'] not in ('schedule', 'workflow_dispatch')
            or run['status'] != 'completed' or run['conclusion'] not in conclusions):
        raise ValueError('The selected run is not an eligible completed main-branch Lab refresh')


def writer_step_index(job):
    rows = job["steps"]
    indexed = {step["number"]: step for step in rows}
    require(
        len(indexed) == len(rows) and all(type(n) is int and n > 0 for n in indexed),
        "Duplicate or invalid writer step identity",
    )
    for name in STEPS:
        matches = [s for s in rows if s["name"] == name]
        require(len(matches) <= 1, "Duplicate required writer step")
        if matches:
            step = matches[0]
            require(
                step.get("conclusion") in (None, "success"),
                "A required writer step ended unsuccessfully: " + name,
            )
            if (
                step.get("status") == "completed"
                and step.get("conclusion") == "success"
            ):
                require(
                    step.get("started_at")
                    and step.get("completed_at")
                    and instant(job["started_at"])
                    <= instant(step["started_at"])
                    <= instant(step["completed_at"])
                    <= instant(job["completed_at"]),
                    "Required writer step falls outside the completed job",
                )
    return indexed


def verified_writer_job(job, run, *, fetch=None, pause=sleep):
    """The attempt index can finish before all job-step conclusions become available."""
    fetch = fetch or get
    rid, attempt, jid = run["id"], run["run_attempt"], job["id"]
    conclusion = run.get("conclusion", "success")
    require(conclusion in ("success", "failure"), "Unexpected refresh conclusion")
    expected = dict(
        id=jid,
        run_id=rid,
        run_attempt=attempt,
        head_sha=run["head_sha"],
        head_branch="main",
        name="build",
        status="completed",
        conclusion=conclusion,
        html_url=f"https://github.com/{REPO}/actions/runs/{rid}/job/{jid}",
        check_run_url=f"{API}/check-runs/{jid}",
    )
    require(
        type(jid) is int
        and jid > 0
        and all(job.get(k) == v for k, v in expected.items()),
        "Build job identity, workflow attempt or conclusion differs",
    )
    require(
        instant(run["run_started_at"])
        <= instant(job["started_at"])
        <= instant(job["completed_at"])
        <= instant(run["updated_at"]),
        "Completed build job falls outside its run",
    )
    expected.update(started_at=job["started_at"], completed_at=job["completed_at"])
    steps = writer_step_index(job)
    for readback in range(4):
        completed = {
            s["name"]
            for s in steps.values()
            if (s.get("status"), s.get("conclusion")) == ("completed", "success")
        }
        required = set(STEPS)
        if conclusion == "failure":
            required.add("Offline contracts")
        if required <= completed:
            if conclusion == "failure":
                require_health_only_failure(steps, job)
            return job
        if readback == 3:
            break
        if readback:
            pause((5, 15)[readback - 1])
        # A distinct read avoids reusing an incomplete cached attempt projection.
        query = urlencode(
            dict(audit_run=rid, audit_attempt=attempt, readback=readback + 1)
        )
        newer = fetch(f"{API}/actions/jobs/{jid}?{query}")
        require(
            all(newer.get(k) == v for k, v in expected.items()),
            "Canonical writer job disagrees with the verified run, attempt, identity or clocks",
        )
        new_steps = writer_step_index(newer)
        for n, step in steps.items():
            updated = new_steps.get(n)
            require(
                updated
                and updated["name"] == step["name"]
                and all(
                    updated.get(k) == step[k]
                    for k in ("started_at", "completed_at", "conclusion")
                    if step.get(k) is not None
                )
                and (
                    step.get("status") != "completed"
                    or updated.get("status") == "completed"
                ),
                "Canonical writer job changed an already observed step identity, conclusion or clock",
            )
        steps, job = new_steps, newer
    raise ValueError(
        "Source, test, persistence or deployment evidence is missing after bounded job readback"
    )


def require_health_only_failure(steps, job):
    """Prove a completed publication before accepting a failed writer for readback."""
    rows = list(steps.values())
    gates = [s for s in rows if s["name"] == HEALTH_STEP]
    failures = [s for s in rows if s.get("conclusion") not in ("success", "skipped")]
    require(len(gates) == 1 and failures == gates and gates[0]["conclusion"] == "failure"
            and all(s.get("status") == "completed" for s in rows),
            "Failure outside the final upstream health check")
    gate = gates[0]
    pages = next(s for s in rows if s["name"] == STEPS[-1])
    require(gate["number"] > pages["number"] and gate.get("started_at") and gate.get("completed_at")
            and instant(pages["completed_at"]) <= instant(gate["started_at"])
            <= instant(gate["completed_at"]) <= instant(job["completed_at"]),
            "Health check failure does not follow successful publication")


def git(root, *args):
    return origin.git(root,*args).decode().strip()


@contextmanager
def checkout(revision, base):
    """Verify the persisted revision on a clean detached copy, including first Git records."""
    revision = sources.immutable_revision(revision)
    base = Path(base)
    local = (subprocess.run(['git','-C',str(base),'cat-file','-e',revision+'^{commit}'],
                            capture_output=True).returncode == 0 and git(base,'rev-parse','--is-shallow-repository') == 'false')
    with tempfile.TemporaryDirectory(prefix='lab-run-evidence-') as temp:
        root = Path(temp)/'checkout'
        remote = ['--shared',str(base)] if local else ['--single-branch','--branch','main',f'https://github.com/{REPO}.git']
        subprocess.run(['git','clone','--quiet','--no-checkout',*remote,str(root)],check=True)
        git(root,'checkout','--quiet','--detach',revision)
        require(git(root,'rev-parse','HEAD') == revision and git(root,'rev-parse','--is-shallow-repository') == 'false',
                'Incomplete run-bound Git checkout')
        yield root


def page_list(url, field=None):
    for page in range(1,10001):
        suffix = '&' if '?' in url else '?'
        body = get(url+suffix+urlencode(dict(per_page=100,page=page)))
        batch = body if field is None else body[field]
        yield from batch
        if len(batch) < 100:
            return
    raise ValueError('GitHub pagination did not finish')


def run_window(run, branch, path=None):
    query = {'sha':branch,'since':run['run_started_at'],'until':run['updated_at']}
    if path:
        query['path'] = path
    return page_list(API+'/commits?'+urlencode(query))


def retained_publication(root, revision, run, status, job):
    """Reattach a failed source refresh to its last verified board, never a new issue."""
    if status["state"] != "Degraded":
        return None
    require(run["conclusion"] == "failure", "Degraded source on a successful writer")
    require_health_only_failure(writer_step_index(job), job)
    # These steps only run when the Website refresh actually succeeded.
    for name in ("Capture upcoming venue weather at its own observation time",
                 "Prepare the first qualified successor week using the verified producer"):
        matches = [s for s in job["steps"] if s["name"] == name]
        require(len(matches) == 1 and matches[0]["conclusion"] == "skipped",
                "Missing evidence of skipped source-dependent work")
    require(status.get("lab_run_url") == run["html_url"] and status.get("lab_trigger") == run["event"]
            and status.get("lab_checkout_sha") and status.get("lab_run_attempt") == run["run_attempt"]
            and (run["event"] == "schedule") == bool(status.get("lab_schedule")),
            "Retained board lacks run binding")
    observations = {"checked_at", "state", "detail", "lab_run_url", "lab_trigger",
                    "lab_checkout_sha", "lab_schedule", "lab_run_attempt"}
    cursor = status
    path = "site/data/status.json"
    for anchor in git(root, "log", "--first-parent", "--format=%H", revision + "^", "--", path).splitlines():
        previous = origin.parse(origin.git(root, "show", anchor + ":" + path))
        retained = {k: v for k, v in previous.items() if k != "history"}
        retained.update({k: cursor[k] for k in observations})
        require(instant(previous["checked_at"]) < instant(cursor["checked_at"])
                and origin.encode(cursor) == origin.encode(append_status(previous, retained)),
                "Retained source or status history changed")
        if previous["state"] == "Degraded":
            cursor = previous
            continue
        require(previous["state"] in ("Current", "Stale"), "Unqualified retained board")
        # Independent ranking and external-feed updates can still run.
        paths = ("site/data/research", "site/data/monitoring", "site/data/selections",
                 "releases/[0-9]*", "releases/grades", "releases/point-witness",
                 "releases/outcomes", "releases/selections")
        require(not git(root, "log", "--first-parent", "--format=%H", anchor+".."+revision, "--", *paths),
                "Retained producer data changed")
        return {"commit": anchor, "source_checked_at": previous["checked_at"],
                "source_state": previous["state"], "source_run": previous["lab_run_url"]}
    raise ValueError("No qualified status precedes this degraded refresh")


def producer_artifact_check(claims, artifacts, retained):
    """A retained tree can outlive its producer's artifact listing."""
    missing = []
    for claim in claims:
        matching = [a for a in artifacts if a["id"] == claim["id"]]
        if not matching and retained is not None:
            require(not any(a["name"] == claim["name"] for a in artifacts),
                    "Conflicting producer artifact ID")
            missing.append(claim["id"])
            continue
        require(len(matching) == 1 and all(matching[0].get(k) == claim.get(k)
                for k in ("name", "digest", "created_at")), "Producer artifact identity mismatch")
    return {"index_unverified_ids": missing,
            "scope": "RETAINED_CLAIM_ONLY" if missing else "INDEX_MATCH" if claims else "NO_CLAIMS"}


def git_binding(root, revision, run, status, *, retained=None):
    parents = git(root,'show','-s','--format=%P',revision).split()
    require(len(parents)==1, 'Refresh persistence must be a single-parent commit')
    parent = parents[0]
    git(root,'merge-base','--is-ancestor',sources.immutable_revision(run['head_sha']),parent)
    delta = git(root,'diff','--name-only',parent,revision).splitlines()
    require('site/data/status.json' in delta and all(p.startswith(('site/data/','releases/','evidence-public/weather/live/'))
            for p in delta), 'Persistence commit includes unexpected files')
    require(git(root,'show','-s','--format=%an',revision) == 'github-actions[bot]' and
            git(root,'show','-s','--format=%cn',revision) == 'github-actions[bot]', 'Commit lacks workflow writer identity')
    require(instant(run['run_started_at']) <= instant(git(root,'show','-s','--format=%cI',revision)) <= instant(run['updated_at']),
            'Persistence commit falls outside the completed run')
    require(origin.parse((root/'site/data/status.json').read_bytes()) == status
            and (status['state'] in ('Current','Stale') or
                 (status['state'] == 'Degraded' and run.get('conclusion') == 'failure' and retained)),
            'Checked-out release status conflicts with this completed run')
    if 'lab_checkout_sha' in status or 'lab_run_attempt' in status or (root/'lab/point_witness.py').is_file():
        require(status.get('lab_checkout_sha') == parent and status.get('lab_run_attempt') == run['run_attempt'],
                'Recorded runner checkout or Actions attempt differs from Git and GitHub')
    previous = origin.parse(origin.git(root,'show',parent+':site/data/status.json'))
    require(previous.get('lab_run_url') != run['html_url'] or previous.get('checked_at') != status['checked_at'],
            'Run reused an earlier status without a new observation')
    if status.get('lab_schedule'):
        trigger_workflow = git(root,'show',run['head_sha']+':.github/workflows/research.yml')
        require(run['event']=='schedule' and any(line.strip().removeprefix('- cron:').strip().strip("'\"") ==
                status['lab_schedule'] for line in trigger_workflow.splitlines() if line.strip().startswith('- cron:')),
                'Recorded cron is absent from the actual workflow')
    return parent


def site_evidence(site):
    import hashlib
    root_files = ['index.html','app.js','style.css','data/status.json']
    targets = list(root_files)
    packs = []
    for folder in sorted(p for p in (site/'data').iterdir() if p.is_dir()):
        manifest, = (p for p in (folder/'index.json',folder/'manifest.json') if p.is_file())
        pack = validate_pack(manifest)
        rel = manifest.relative_to(site).as_posix()
        targets.append(rel)
        partitions = [p for d in pack['datasets'] for p in d['partitions']]
        if partitions:
            targets.append((folder/partitions[0]['path']).relative_to(site).as_posix())
        packs.append({'path':rel,'sha256':origin.sha(manifest.read_bytes()),'datasets':len(pack['datasets']),
                      'partitions':len(partitions),'rows':sum(p['rows'] for p in partitions)})
    return {p:hashlib.sha256((site/p).read_bytes()).hexdigest() for p in targets},packs


def live_evidence(deployment, native, digests, *, fetch=sources.read_url, require_live=False):
    latest = get(API+'/pages/builds/latest')
    if latest['commit'] != deployment:
        successor = sources.immutable_revision(latest['commit'])
        comparison = get(f'{API}/compare/{deployment}...{successor}?per_page=1')
        require(comparison.get('merge_base_commit',{}).get('sha') == deployment and comparison['status']=='ahead',
                'Latest Pages build is unrelated to the selected historical deployment')
        require(not require_live, 'Selected native Pages build has been superseded')
        return {'state':'SUPERSEDED','latest_commit':successor,'latest_status':latest['status'],
                'verified_live_paths':{},'historical_build_url':native['url']}
    require(latest['status']=='built', 'Current native Pages build is incomplete')
    def checked(item):
        path,expected = item
        raw = fetch(PUBLIC+quote(path,safe='/')+'?audit='+deployment)
        require(origin.sha(raw)==expected, 'Live Pages readback differs from selected Git tree: '+path)
        return path,expected
    with ThreadPoolExecutor(max_workers=4) as workers:
        matched = dict(workers.map(checked,digests.items()))
    require(get(API+'/pages/builds/latest')['commit']==deployment, 'Pages publication changed during verification')
    return {'state':'LIVE_HTTP_VERIFIED','latest_commit':deployment,'latest_status':latest['status'],
            'verified_live_paths':matched,'historical_build_url':native['url']}


def verify(run_id, *, root=ROOT, cache=None, require_live=False, require_audit1=False):
    run = get(f'{API}/actions/runs/{int(run_id)}')
    require_run(run, inspect_failure=True)
    require(run['id']==int(run_id) and run['html_url']==f'https://github.com/{REPO}/actions/runs/{int(run_id)}'
            and run['head_repository']['full_name']==REPO, 'Actions run identity differs')
    jobs = page_list(f"{API}/actions/runs/{run_id}/attempts/{run['run_attempt']}/jobs",field='jobs')
    job, = (j for j in jobs if j['name']=='build')
    job = verified_writer_job(job,run)
    bindings = []
    for entry in run_window(run,'main','site/data/status.json'):
        revision = sources.immutable_revision(entry['sha'])
        status = get(RAW+revision+'/site/data/status.json')
        if status.get('lab_run_url')==run['html_url'] and status.get('lab_trigger')==run['event']:
            if instant(job['started_at']) <= instant(status['checked_at']) <= instant(job['completed_at']):
                bindings.append((revision,status))
    require(len(bindings)==1,'No unique status commit bound to this run attempt')
    published,status = bindings[0]
    with checkout(published,root) as target, tempfile.TemporaryDirectory(prefix='lab-inputs-') as temporary:
        retained = retained_publication(target,published,run,status,job)
        parent = git_binding(target,published,run,status,retained=retained)
        site = git(target,'rev-parse','HEAD:site')
        pages = get(API+'/pages')
        require(pages['html_url']==PUBLIC and pages['source']=={'branch':'gh-pages','path':'/'}, 'Changed Pages source')
        deployments = [c for c in run_window(run,'gh-pages') if c['commit']['tree']['sha']==site]
        require(len(deployments)==1,'No unique gh-pages tree published within the run')
        deployment = sources.immutable_revision(deployments[0]['sha'])
        deployed = get(API+'/git/commits/'+deployment)
        require(deployed['sha']==deployment and deployed['tree']['sha']==site, 'Native site tree does not match Lab checkout')
        indexed = page_list(API+'/pages/builds')
        native = next((b for b in indexed if b['commit']==deployment and b['status']=='built'
                       and instant(job['started_at']) <= instant(b['created_at']) <= instant(b['updated_at']) <= instant(job['completed_at'])),None)
        require(native,'No matching completed native Pages build during the run')
        digests,packs = site_evidence(target/'site')
        http = live_evidence(deployment,native,digests,require_live=require_live)

        producer = sources.immutable_revision(status['source_revision'])
        producer_run = get(f"{sources.API_ROOT}/actions/runs/{int(status['upstream_run_id'])}")
        require((producer_run['repository']['full_name'],producer_run['html_url'],producer_run['head_sha'],
                 producer_run['status'],producer_run['conclusion']) ==
                (sources.REPO,status['upstream_run_url'],status['upstream_head_at_run'],'completed','success') and
                instant(producer_run['updated_at']) == instant(status['upstream_run_at']), 'Producer run evidence conflicts')
        artifacts = list(page_list(f"{sources.API_ROOT}/actions/runs/{producer_run['id']}/artifacts",field='artifacts'))
        artifact_check = producer_artifact_check(status['upstream_artifacts'], artifacts, retained)
        origin_path = f"releases/{status['season']}/w{status['week']:02}/{producer}/origin.json"
        raw = (target/origin_path).read_bytes()
        primary = origin.parse(raw)
        require((primary['revision'],primary['issued_at'])==(producer,status['issued_at']), 'Frozen origin disagrees with release')
        if retained is not None:
            frozen = origin.parse((target / origin_path).with_name("producer.json").read_bytes())
            require(all(status[k] == frozen[k] for k in ("source_revision", "upstream_run_id",
                    "upstream_run_url", "upstream_run_at", "upstream_head_at_run", "upstream_event",
                    "upstream_artifacts")), "Retained source differs from first producer proof")
        modern = bool({'outcome_receipts','point_origin_receipts','selection_manifest_sha256'} & set(status))
        if retained or require_audit1 or (target/'lab/outcome_feed.py').exists():
            require(modern, 'Run lacks audit1 outcome and selection evidence')
        ledger = audit(target,cache or temporary,fetch=True) if modern else None
        weather_path = target/'site/data/weather_live/status.json'
        return {'schema':'lab-retained-publication-v1' if retained else 'lab-run-attestation-v2','verified_at':datetime.now(timezone.utc).isoformat(),'repository':REPO,
                'retained_from':retained,'producer_artifact_check':artifact_check,
                'writer_conclusion':run['conclusion'],'writer_job':job['html_url'],
                'failed_step':HEALTH_STEP if run['conclusion']=='failure' else None,
                'published_weather':origin.parse(weather_path.read_bytes()) if weather_path.is_file() else None,
                'event':run['event'],'schedule':status.get('lab_schedule'),'run':run['html_url'],'attempt':run['run_attempt'],
                'started_at':run['run_started_at'],'finished_at':run['updated_at'],'trigger_commit':run['head_sha'],
                'checkout_parent':parent,'persisted_commit':published,'pages_commit':deployment,'site_tree':site,
                'native_build_url':native['url'],'website':PUBLIC,'source_checked_at':status['checked_at'],'source_state':status['state'],
                'producer_revision':producer,'producer_run':status['upstream_run_url'],'producer_artifacts':status['upstream_artifacts'],
                'season':primary['season'],'week':primary['week'],'original_points':len(primary['points']),
                'origin_first_captured_at':primary['first_captured_at'],'origin_sha256':origin.sha(raw),
                'release_ledgers':ledger,'release_evidence_scope':('RETAINED_ORIGIN_OUTCOME_SELECTION' if retained
                   else 'FULL_ORIGIN_OUTCOME_SELECTION' if modern else 'LEGACY_SINGLE_ORIGIN'),
                'public_packs':packs,'pages_readback':http}


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_id',type=int)
    parser.add_argument('--out',type=Path)
    parser.add_argument('--summary',type=Path)
    parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--cache',type=Path)
    parser.add_argument('--require-audit1',action='store_true')
    parser.add_argument('--require-live',action='store_true')
    args = parser.parse_args()
    evidence = verify(args.run_id,root=args.root,cache=args.cache,require_audit1=args.require_audit1,require_live=args.require_live)
    raw = json.dumps(evidence,indent=2)+'\n'
    if args.out:
        sources.immutable_write(args.out,raw.encode())
    if args.summary:
        label = ('Retained publication only • upstream refresh failed' if evidence['retained_from']
                 else 'Verified ' + evidence['event'] + ' publication')
        args.summary.write_text(f"### {label}\n\n"
                                f"Source state **{evidence['source_state']}**. "
                                f"Producer artifact check **{evidence['producer_artifact_check']['scope']}**. "
                                f"Writer conclusion **{evidence['writer_conclusion']}**. "
                                f"Failed step **{evidence['failed_step'] or 'none'}**. "
                                f"GitHub completed [this run]({evidence['run']}) at {evidence['finished_at']}. "
                                f"The exact Pages tree matches {evidence['persisted_commit']}. "
                                f"The selected board contains {evidence['original_points']:,} numerical points. "
                                f"HTTP readback state is {evidence['pages_readback']['state']}. "
                                f"The artifact records the source and grade checks in this scope.\n")
    print(raw,end='')
