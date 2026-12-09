"""Resolve explicit inactive and did-not-play rows from final NFL gamebook lineups."""
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
import subprocess

from . import a5_inactives
from .peer_identity import team


def name_forms(r):
    first = r['first_name']; last = r['last_name']
    if not first or not last:
        return set()
    return {a5_inactives.key(first[0]+last), a5_inactives.key(r['full_name'].split()[0][0]+last)}


def explicit_gamebook_status(sources, roster):
    result = {}
    for folder in sorted((sources/'gamebooks').glob('2026_13_*')):
        receipt=json.loads((folder/'receipt.json').read_bytes())
        pdf=folder/'gamebook.pdf'
        if receipt['event'] != folder.name or hashlib.sha256(pdf.read_bytes()).hexdigest()!=receipt['pdf']['sha256']:
            raise ValueError('Unbound official gamebook')
        teams=tuple(team(receipt[s]) for s in ('away','home'))
        # Extract directly from the bound PDF; compare with retained layout text.
        page = subprocess.check_output(['pdftotext','-layout','-f','1','-l','1',str(pdf),'-']).decode()
        require = all(k in page for k in ('Game Summary','Did Not Play','Not Active','Field Goals (made'))
        if not require:
            raise ValueError('Unexpected final gamebook layout')
        start=page.index('Did Not Play');end=page.index('Field Goals (made',start)
        groups=defaultdict(list)
        state=None
        for line in page[start:end].splitlines():
            if 'Did Not Play' in line: state='did not play';continue
            if 'Not Active' in line: state='inactive';continue
            if not line.strip():
                continue
            lpad=len(line)-len(line.lstrip())
            if lpad>40:
                groups[state,teams[1]].append(line.strip())
            else:
                parts=re.split(r' {3,}',line.strip(),maxsplit=1)
                for t,part in zip(teams,parts):
                    groups[state,t].append(part)
        for (state,t),parts in groups.items():
            for item in ' '.join(parts).split(','):
                match=re.fullmatch(r'([A-Z/]+)\s+(\d+)\s+(.+)',item.strip())
                if not match:
                    continue
                pos,number,name=match.groups()
                name=a5_inactives.key(name.strip())
                eligible=[r for (club,_sid),rows in roster.items() if club==t for r in rows
                    if r['gsis_id'] and r['jersey_number']==number and
                    (r['position']==pos or {r['position'],pos}<={'RB','FB','HB'}) and name in name_forms(r)]
                if len(eligible)==1:
                    key=(folder.name,t,eligible[0]['gsis_id'])
                    if key in result:raise ValueError('Repeated official gamebook DNP identity')
                    result[key]=state
    return result
