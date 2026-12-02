"""Export a research-only, source-bound Classic factor feed for Website, A, B or C."""
import argparse
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from .release import ROOT, encoded, validate_pack


def records(manifest_path, consumer):
    if consumer not in ('Website','A','B','C'):
        raise ValueError('unrecognized consumer')
    manifest = validate_pack(manifest_path)
    players = next(d for d in manifest['datasets'] if d['id']=='players')
    for part in players['partitions']:
        for r in json.loads((manifest_path.parent/part['path']).read_bytes()):
            yield {'contract':'nfl-context-research-v1','status':'RESEARCH','consumer':consumer,
                   'source_revision':manifest['revision'],'origin':{'cutoff':manifest['summary']['forecast_cutoff_utc'],
                       'issued_at':manifest['as_of'],'availability':'LATER_RETAINED'},
                   'identity':{k:r[k] for k in ('season','week','event','category')} |
                              {'player':r['player_id'],'provider_namespace':'ESPN event / Sleeper player'},
                   'product':{'model_id':r['model'],'version':'source-board-v1','kind':'factor'},
                   'value':r['factor'],'uncertainty':None,
                   'provenance':{'sha256':part['sha256'],'source_url':part['source_url'],
                                 'denominator':'source Classic peer player-games','sample_size':r.get('peer_games')},
                   'qualification':'Published Website point companion; no independently admitted contextual change'}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--consumer',choices=['Website','A','B','C'],required=True)
    p.add_argument('--manifest',type=Path,default=ROOT/'site/data/research/manifest.json')
    p.add_argument('--out',type=Path,required=True)
    args=p.parse_args()
    with NamedTemporaryFile(dir=args.out.parent,delete=False) as stream:
        tmp=Path(stream.name)
        try:
            for row in records(args.manifest,args.consumer):
                stream.write(encoded(row))
            stream.flush()
            os.replace(tmp,args.out)
        finally:
            tmp.unlink(missing_ok=True)


if __name__=='__main__':
    main()
