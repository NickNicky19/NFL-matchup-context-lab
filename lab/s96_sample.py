"""Offline field audit of one owner-authorized SharpAPI page. No forecast or admission."""
from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import argparse
import json
import re

from .s82_eval import implied
from .s95 import ROOT, required
from .selection_policy import encoded
from .sources import immutable_write

# Preserve provider precision beyond Python datetime's six decimal places.
def clock(s):
    from datetime import datetime
    match = re.fullmatch(r'(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d{1,9})?Z', s)
    required(match is not None)
    return int(datetime.fromisoformat(match[1]+'+00:00').timestamp()) + Fraction(match[2] or '0')


def audit(body, meta):
    required(meta['research_rights_checked'] is True and meta['sha256']==sha256(body).hexdigest())
    start,end=clock(meta['started']),clock(meta['received'])
    required(start<=end and meta['period']=='full_game' and meta['season_type']=='regular')
    book, event, market=meta['book'],meta['event_id'],meta['market_type']
    required(book in ('draftkings','fanduel') and event and market.startswith('player_'))
    page=json.loads(body,parse_float=Decimal)
    rows=page['data']
    required(isinstance(rows,list) and len(rows)<=200)
    groups=defaultdict(list)
    counts=Counter()
    seen=set()
    for r in rows:
        required(r.get('id') and r['id'] not in seen)
        seen.add(r['id'])
        if (r.get('league'),r.get('event_id'),r.get('market_type'),r.get('sportsbook'))!=('nfl',event,market,book):
            counts['wrong_identity']+=1
            continue
        if (r.get('is_live') is not False or r.get('is_main_line') is not True or
            r.get('is_alternate_line') is not False or r.get('market_segment') not in (None,'full_game')):
            counts['variant_or_period']+=1
            continue
        if not all(r.get(k) for k in ('player_id','player_name','home_team','away_team')):
            counts['identity_incomplete']+=1
            continue
        if not all(r.get(k) for k in ('timestamp','price_updated_at','event_start_time')):
            counts['clock_missing']+=1
            continue
        moved,feed,kick=[clock(r[k]) for k in ('price_updated_at','timestamp','event_start_time')]
        if not moved<=feed<=end<kick:
            counts['order_or_kickoff']+=1
            continue
        side=r.get('selection_type')
        if (side not in ('over','under') or r.get('selection')!=side.title() or
            implied(r.get('odds_american')) is None or r.get('line') is None or
            Fraction(r['line']).denominator!=2):
            counts['invalid_terms']+=1
            continue
        # Keep all candidate rows for the main line. Multiple versions are unresolved.
        groups[r['player_id']].append((side,feed,kick,r['player_name'],r['home_team'],r['away_team'],Fraction(r['line'])))
    pairs=Counter()
    for values in groups.values():
        if len(values)!=2 or {v[0] for v in values}!={'over','under'}:
            pairs['one_sided_or_conflicting']+=1
        elif values[0][2:]!=values[1][2:]:
            pairs['terms_do_not_match']+=1
        elif values[0][1]!=values[1][1]:
            pairs['feed_time_differs']+=1
        else:
            pairs['structural_match']+=1
    required(len(rows)==sum(counts.values())+sum(map(len,groups.values())))
    return dict(source_sha256=meta['sha256'],rows=len(rows),excluded=dict(counts),
                page_incomplete=page.get('pagination',{}).get('has_more') is not False,
                candidate_groups=dict(pairs),admitted=0,
                scope='Schema check only. No proof of completeness, player mapping, action, execution or settlement.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ('response','receipt','output'):
        parser.add_argument(k,type=Path)
    a=parser.parse_args()
    required(all(not p.resolve().is_relative_to(ROOT) for p in vars(a).values()))
    immutable_write(a.output,encoded(audit(a.response.read_bytes(),json.loads(a.receipt.read_bytes()))))
