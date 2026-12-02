"""Read-only cutover evidence from GitHub and the deployed Pages site."""
import json
from datetime import datetime,timezone
from pathlib import Path
from urllib.request import Request,urlopen

from .pages import API, PUBLIC


def get(url):
    with urlopen(Request(url,headers={'User-Agent':'NFL-context-lab audit'}),timeout=30) as response:
        return json.load(response)


def snapshot():
    pages=get(API+'/pages')
    deployed=get(API+'/pages/builds/latest')
    main=get(API+'/git/ref/heads/main')['object']['sha']
    root=get(API+'/git/trees/'+main)
    tree=next(x['sha'] for x in root['tree'] if x['path']=='site')
    served=get(API+'/git/commits/'+deployed['commit'])['tree']['sha']
    heads={'main':main,'main_site_tree':tree,'pages_commit':deployed['commit'],'pages_tree':served}
    now=datetime.now(timezone.utc)
    ts=str(int(now.timestamp()))
    status=get(PUBLIC+'data/status.json?check='+ts)
    history={}
    for kind in ('schedule','workflow_dispatch','push'):
        result=get(API+'/actions/workflows/research.yml/runs?event='+kind+'&per_page=20')
        runs=result['workflow_runs']
        success=next((r for r in runs if r['status']=='completed' and r['conclusion']=='success'),None)
        def summarize(r):
            return {k:r[k] for k in ('id','event','head_sha','status','conclusion','run_started_at','updated_at','html_url')}
        history[kind]={'total_runs_reported':result['total_count'],'latest':summarize(runs[0]) if runs else None,
                       'successful_in_window':summarize(success) if success else None}
    return {'checked_at':now.isoformat(),'repository':'NickNicky19/NFL-matchup-context-lab','heads':heads,
            'pages':{'url':pages['html_url'],'build_type':pages['build_type'],'source':pages['source'],
                     'status':deployed['status'],'matches_main_site':served==tree and deployed['status']=='built'},
            'upstream':{k:status.get(k) for k in ('state','checked_at','lab_trigger','lab_schedule','lab_run_url','source_revision','issued_at','upstream_run_url',
                       'upstream_run_at','upstream_artifacts')},'github_workflow_evidence':history}


if __name__=='__main__':
    print(json.dumps(snapshot(),indent=2))
