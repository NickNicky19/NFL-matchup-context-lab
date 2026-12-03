"""Open two immutable reviewed deliveries, validate their inputs and publish derived research tables."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from . import review35_context, review35_probability
from .environment_io import sha
from .environment_refresh import view
from .law_evidence import Evidence, ROOT
from .probability_audit import LOCK, analysis
from .release import encoded, validate_pack
from .sources import git_blob, immutable_write, read_url

REGISTRY=ROOT/'registry/reviewed-deliveries-35.json'
TITLES={
    'reviewed_h1_panels':('Reviewed H1 score panels','Played, decisive half-points in four exposed weeks. Original C product, directional selection, intentional ties, technical availability and three explicitly named Brier scales.'),
    'reviewed_h1_reliability':('Reviewed H1 reliability bins','Ten intervals per published model, category and week. Empty bins retain their denominators. Mean forecasts on graded cases and on all available forecasts are separate.'),
    'reviewed_selected_reliability':('Reviewed Top 12 reliability','Exact ordered selections in four exposed weeks. Each method and side has 48 slots. Statistical DNP is separate from venue settlement.'),
    'reviewed_h2_scales':('Native H2 horizons and scoring','Native three-state half-sum, conditional-decisive binary and a derived sum for the identical settled cases. Both B completion products have zero qualified Website pre-slate overlap.'),
    'website_capture_venues':('Website venue cross-check','Website weather status at the original late capture. Lab FAA coordinates and exact event keys support a future owner review. Actual roof and field exposure remain unknown.'),
    'website_capture_sources':('Website context source receipts','Original source collection clocks, byte counts and SHA-256. The artifact contains the NWS bodies. The secondary coordinates were independently recovered.'),
    'website_context_origins':('Separate captured weather origins','Window counts for individual immutable Website and Lab vintages. Each row retains its own forecast inputs and clocks.'),
    'website_capture_personnel':('Website restriction coverage','Board-reported restriction observations. The 51 quarterback relationship records contain 312 facts. Availability changes and numerical workload effects were unestablished.'),
    'website_capture_members':('Website artifact contents','Original ZIP member names, bytes and SHA-256. Research metadata only.'),
    'reviewed_delivery_inputs':('Reviewed delivery source index','Pinned source files, exact digests and original locations for the historical and capture-only evidence.')
}


def inputs(cache, locks, fetch=False):
    if cache.resolve().is_relative_to(ROOT):
        raise ValueError('Keep reviewed source bytes outside the public checkout')
    cache.mkdir(parents=True,exist_ok=True)
    for name,src in locks.items():
        if Path(name).name!=name:
            raise ValueError('Invalid reviewed source filename')
        p=cache/name
        if not p.exists() and fetch:
            if name=='website-artifact-metadata.json':
                raise ValueError('Use the original retained artifact metadata for offline time evidence')
            data=read_url(src['url'])
            if len(data)!=src['bytes'] or sha(data)!=src['sha256']:
                raise ValueError('Download differs from the reviewed source '+name)
            immutable_write(p,data)
        data=p.read_bytes()
        if len(data)!=src['bytes'] or sha(data)!=src['sha256'] or (src.get('git_blob') and git_blob(data)!=src['git_blob']):
            raise ValueError('Original reviewed source changed: '+name)


def publish(cache, website, probability, out, *, fetch=False):
    lock=json.loads(REGISTRY.read_bytes())
    inputs(cache,lock['files'],fetch)
    e=Evidence(probability,fetch,LOCK)
    for name in e.records:
        e.read(name)
    # Reopen the entire matched B/Website/C replay, including the last four weeks' ordered lists,
    # the calibration fallback, 340 strata and 137 paired contrasts, before admitting the new panels.
    _,prior=analysis(e)
    c,cr=review35_probability.analyze(cache,e)
    w,wr=review35_context.analyze(cache,website)
    tables={**c,**w,'reviewed_delivery_inputs':[dict(file=name,**r) for name,r in lock['files'].items()]}
    out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()):
        raise ValueError('Use an empty output staging directory')
    datasets=[]
    for key,rows in tables.items():
        partitions=defaultdict(list)
        for row in rows:
            group=row['category'] if key in ('reviewed_h1_panels','reviewed_h1_reliability') else 'all'
            partitions[group].append(row)
        source_file='PR29_RELEASE_RECEIPT.json' if key.startswith('website_') else 'LAB_HANDOFF.json'
        owner,repo,revision,path=lock['files'][source_file]['url'].removeprefix('https://raw.githubusercontent.com/').split('/',3)
        source=f'https://github.com/{owner}/{repo}/blob/{revision}/{path}'
        parts=[]
        for group,subset in sorted(partitions.items()):
            name=key+('-'+group if group!='all' else '')+'.json'
            keys=list(dict.fromkeys(k for r in rows for k in r))
            meta,data=view(key,*TITLES[key],source,keys,subset,name,season=2026)
            part=meta['partitions'][0]
            if group!='all':part['category']=group
            parts.append(part)
            (out/name).write_bytes(data)
        for column in meta['columns']:
            if column['key']=='eligible':
                column['label']='Eligible opportunities'
        datasets.append(dict(meta,row_count=len(rows),partitions=parts,status='Reviewed historical evidence'))
    receipt=dict(schema='NFL-reviewed-deliveries-35-v1',source_commits=lock['source_refs'],input_files=len(lock['files']),
                 input_lock_sha256=sha(REGISTRY.read_bytes()),website=wr,session_c=cr,
                 source_replay=dict(ordered_slots=prior['reproduced_memberships'],original_probabilities_sha256=prior['probability_rows_sha256']),
                 current_exact_offer_probabilities_from_import=0)
    (out/'index.json').write_bytes(encoded(dict(schema_version=1,as_of=lock['received_at'],revision=lock['source_refs']['C_integration'],
                                              scope='Retained historical H1/H2 and separately timed Website capture',datasets=datasets)))
    validate_pack(out/'index.json')
    receipt.update(derived_manifest_sha256=sha((out/'index.json').read_bytes()),
                   published_table_rows={d['id']:d['row_count'] for d in datasets})
    return receipt


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('cache','website','probability','out','receipt'):
        p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--fetch',action='store_true')
    a=p.parse_args()
    receipt=publish(a.cache,a.website,a.probability,a.out,fetch=a.fetch)
    immutable_write(a.receipt,encoded(receipt))
    print(json.dumps(receipt['published_table_rows'],indent=2))
