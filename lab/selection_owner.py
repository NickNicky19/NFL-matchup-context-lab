"""Create or reopen a self-contained private owner ZIP with exact selection evidence."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from . import sources
from .selection_freeze import REG_PATH, REG_SHA, guarded_private, identity, load
from .selection_policy import build_packet, digest, encoded

MODULES=('__init__','selection_owner','selection_policy','selection_freeze','selection_grades',
         'evaluate','export','export_history','export_personnel','sources','reproduce_evaluation','reproduce_inputs','reproduce_rates')


def verify(path):
    with ZipFile(path) as bundle:
        names=bundle.namelist()
        manifest=json.loads(bundle.read('MANIFEST.json'))
        if len(names)!=len(set(names)) or set(names)!=set(manifest)|{'MANIFEST.json'} or bundle.testzip() is not None:
            raise ValueError('Invalid owner ZIP completeness or integrity')
        for key,lock in manifest.items():
            data=bundle.read(key)
            if [len(data),hashlib.sha256(data).hexdigest()]!=lock:
                raise ValueError(f'Owner ZIP member mismatch: {key}')
        seal=json.loads(bundle.read('receipts/freeze.json'))
        reg=bundle.read('receipts/registration.json')
        raw=bundle.read('private/board.json')
        if hashlib.sha256(reg).hexdigest()!=REG_SHA or sources.git_blob(raw)!=seal['board_blob'] or hashlib.sha256(raw).hexdigest()!=seal['board_sha256']:
            raise ValueError('Owner source locks failed')
        packet=build_packet(json.loads(raw),seal['source_revision'],json.loads(reg))
        if encoded(packet)!=bundle.read('private/memberships.json') or digest(packet)!=seal['private_packet_sha256'] or identity(packet)!=seal['memberships']:
            raise ValueError('Rebuilt exact membership or order differs from the pregame seal')
        for key in names:
            if key.startswith('receipts/grades/'):
                grade=json.loads(bundle.read(key))
                data=json.loads(bundle.read('private/grades/'+Path(key).name))
                if digest(data['case_outcomes'])!=grade['case_outcome_sha256']:
                    raise ValueError('Private grade evidence differs from the sealed public grade')
        return {'season':seal['season'],'week':seal['week'],'source_revision':seal['source_revision'],
                'private_packet_sha256':digest(packet),'exact_offers':seal['exact_real_offers'],
                'lists':len(packet['lists']),'verified_members':len(manifest)}


def pack(root,private_root,season,week,outdir):
    root=Path(root).resolve()
    outdir=guarded_private(root,outdir)
    private_root=guarded_private(root,private_root)
    folder=root/'releases/selections'/str(season)/f'w{week:02}'
    seal=load(folder/'freeze.json')
    owner=private_root/str(season)/f'w{week:02}'/seal['source_revision']
    files={'__main__.py':b'from lab.selection_owner import verify\nimport json, sys\nprint(json.dumps(verify(sys.argv[0]),indent=2))\n',
           'receipts/registration.json':(root/REG_PATH).read_bytes(),
           'receipts/freeze.json':(folder/'freeze.json').read_bytes(),
           'receipts/first_git.json':(folder/'first_git.json').read_bytes(),
           'private/board.json':(owner/'board.json').read_bytes(),
           'private/memberships.json':(owner/'memberships.json').read_bytes()}
    for module in MODULES:
        name='lab/'+module+'.py'
        files[name]=(root/name).read_bytes()
    for grade in sorted((folder/'grades').glob('*.json')):
        files['receipts/grades/'+grade.name]=grade.read_bytes()
        files['private/grades/'+grade.name]=(owner/'grades'/grade.name).read_bytes()
    files['README.txt']=('Private owner selection evidence. Contains source offers and exact terms. Keep this archive private.\n'
                         'Run python OWNER.zip using Python 3.12 for checksum verification and a complete offline membership replay.\n'
                         'The public first-Git receipt identifies the independent GitHub witness for this pregame seal.\n').encode()
    files['MANIFEST.json']=encoded({k:[len(v),hashlib.sha256(v).hexdigest()] for k,v in sorted(files.items())})
    import io
    stream=io.BytesIO()
    with ZipFile(stream,'w') as z:
        for name,body in sorted(files.items()):
            info=ZipInfo(name,date_time=(1980,1,1,0,0,0))
            info.external_attr=0o600<<16
            z.writestr(info,body,compress_type=ZIP_DEFLATED,compresslevel=9)
    body=stream.getvalue()
    sha=hashlib.sha256(body).hexdigest()
    path=outdir/f'private-selection-freeze-{season}-w{week:02}-{sha[:12]}.zip'
    sources.immutable_write(path,body)
    return path,sha,verify(path)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--private',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--season',type=int,required=True)
    parser.add_argument('--week',type=int,required=True)
    a=parser.parse_args()
    print(pack(a.root,a.private,a.season,a.week,a.out))
