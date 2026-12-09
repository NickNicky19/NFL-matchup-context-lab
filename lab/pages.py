"""Publish exactly the audited site tree to the existing Pages source branch, then verify HTTP bytes."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .publication import check_site
from .release import ROOT

REPO = 'NickNicky19/NFL-matchup-context-lab'
PUBLIC = 'https://nicknicky19.github.io/NFL-matchup-context-lab/'
API = 'https://api.github.com/repos/'+REPO


def git(*args):
    return subprocess.check_output(['git',*args],cwd=ROOT,text=True).strip()


def api(path,method='GET'):
    request = Request(API+path,method=method,headers={'Authorization':'Bearer '+os.environ['GITHUB_TOKEN'],
                                                      'Accept':'application/vnd.github+json'})
    with urlopen(request,timeout=25) as res:
        return json.load(res)


def verify(site, stamp):
    targets = ['index.html','style.css','app.js','data/status.json']
    for folder in sorted((site/'data').iterdir()):
        if folder.is_dir():
            p = next(p for p in (folder/'index.json',folder/'manifest.json') if p.exists())
            targets.append(p.relative_to(site).as_posix())
            first = next((q for d in json.loads(p.read_bytes())['datasets'] for q in d['partitions']), None)
            if first:
                targets.append((folder/first['path']).relative_to(site).as_posix())
    for path in targets:
        expected = hashlib.sha256((site/path).read_bytes()).digest()
        with urlopen(Request(PUBLIC+path+'?release='+stamp,headers={'Cache-Control':'no-cache'}),timeout=20) as res:
            if hashlib.sha256(res.read()).digest()!=expected:
                raise ValueError(f'Readback mismatch at {path}')
    return len(targets)


def main():
    check_site(ROOT/'site')
    pages = api('/pages')
    if pages['html_url']!=PUBLIC or pages['source']!={'branch':'gh-pages','path':'/'}:
        raise ValueError('Changed Pages source configuration. Review before publishing.')
    git('fetch','origin','+refs/heads/gh-pages:refs/remotes/origin/gh-pages','+refs/heads/main:refs/remotes/origin/main')
    current = git('rev-parse','HEAD')
    if current!=git('rev-parse','origin/main'):
        raise RuntimeError('Source checkout was superseded')
    parent = git('rev-parse','origin/gh-pages')
    tree = git('rev-parse','HEAD:site')
    deployment = parent
    if tree!=git('rev-parse','origin/gh-pages^{tree}'):
        deployment = git('commit-tree',tree,'-p',parent,'-m',f'Render research release {current}')
        git('push','origin',deployment+':refs/heads/gh-pages')
    # Some branch pushes launch a native build. Request one only if GitHub has
    # not already picked up this exact commit or its earlier build failed.
    for check in range(4):
        latest = api('/pages/builds/latest')
        if latest.get('commit') == deployment and latest.get('status') in ('queued','building','built'):
            break
        if check < 3:
            time.sleep(4)
    else:
        try:
            build = api('/pages/builds','POST')
            print('Requested Pages build',build.get('url',deployment),flush=True)
        except HTTPError as error:
            if error.code!=409:
                raise
    # The native build can take over five minutes for the complete ranking tree.
    # Read the HTTPS files after GitHub reports that this exact tree is served.
    deadline = time.monotonic() + 8 * 60
    while time.monotonic() < deadline:
        try:
            live=api('/pages/builds/latest')
            if live['commit']==deployment and live['status']=='built':
                count=verify(ROOT/'site',deployment)
                remote = {ref:sha for sha,ref in (line.split() for line in git('ls-remote','origin','refs/heads/main','refs/heads/gh-pages').splitlines())}
                if remote!={'refs/heads/main':current,'refs/heads/gh-pages':deployment}:
                    raise RuntimeError('Canonical source advanced during publication')
                print(f'Published {deployment} from {current}. Verified {count} live files at {PUBLIC}')
                return
            if live['commit']==deployment and live['status']=='errored':
                raise RuntimeError('Native GitHub Pages build failed')
        except (HTTPError,URLError,ValueError) as error:
            print('Waiting for Pages readback:',error,flush=True)
        time.sleep(8)
    raise RuntimeError('Pages failed to verify this revision')


if __name__=='__main__':
    main()
