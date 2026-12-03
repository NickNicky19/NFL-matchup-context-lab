"""Reproduce aggregate within-week differences from two verified, private source boards."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lab.export import DENOMINATORS, SKILL_POSITIONS, exact_offers
from lab.sources import BOARD_PATH, git_blob, immutable_revision


def observed_board(root, cache, revision):
    revision = immutable_revision(revision)
    data = (cache / revision / BOARD_PATH).read_bytes()
    board = json.loads(data)
    season, week = board['season'], board['week']
    directory = root / 'releases' / str(season) / f'w{week:02}' / revision
    origin = json.loads((directory / 'origin.json').read_bytes())
    manifest = json.loads((directory / 'sources.json').read_bytes())
    entry, = [r for r in manifest['files'] if r['path'] == BOARD_PATH]
    digest = hashlib.sha256(data).hexdigest()
    if (revision != origin['revision'] or revision != manifest['revision']
            or git_blob(data) != entry['git_blob'] or git_blob(data) != origin['board_blob']
            or digest != entry['sha256'] or len(data) != entry['bytes']):
        raise ValueError('Original source binding failed')
    games = {str(r['id']): r['kickoff'] for r in board['games']}
    rows, offers = {}, set()
    for player in board['players']:
        if player['pos'] not in SKILL_POSITIONS:
            continue
        for prop in player['props']:
            key = str(player['game_id']), str(player['id']), prop['key']
            offers.update((*key, book, line) for book, line in exact_offers(prop))
            if prop.get('adj') is None or prop['key'] not in DENOMINATORS:
                continue
            if key in rows:
                raise ValueError('Duplicate numerical case')
            rows[key] = dict(point=prop['adj'], base=prop['forecast_base'],
                             factor=prop['mf'], peer_count=prop.get('mf_n'),
                             base_source=prop['forecast_base_source'], position=player['pos'],
                             team=player['team'], opponent=player['opp'], kickoff=games[key[0]])
    frozen = {tuple(str(v) for v in row[:3]): (row[3], row[4]) for row in origin['points']}
    if len(frozen) != len(origin['points']) or frozen != {k: (v['point'], v['kickoff']) for k, v in rows.items()}:
        raise ValueError('Board cases disagree with the frozen original')
    picks = {side: [(str(p['game_id']), str(p['player_id']), p['key'], p['line_from'], p['line'])
                    for p in board['picks'][side]] for side in ('over', 'under')}
    if any(len(v) != len(set(v)) for v in picks.values()):
        raise ValueError('Duplicate selection')
    source = {k: origin[k] for k in ('season', 'week', 'revision', 'model', 'issued_at', 'first_captured_at', 'board_blob')}
    source.update(sha256=digest, cutoff=board['history_admission']['forecast_cutoff_utc'],
                  events=len(games), point_cases=len(rows), distinct_exact_offers=len(offers))
    return source, rows, offers, picks


def compare(root, cache, first, second):
    old, before, a_offers, a_picks = observed_board(root, cache, first)
    new, after, b_offers, b_picks = observed_board(root, cache, second)
    from lab.evaluate import instant
    if (old['season'], old['week']) != (new['season'], new['week']) or instant(new['issued_at']) <= instant(old['issued_at']):
        raise ValueError('Select two distinct, chronologically ordered issuances from the same week')
    def summarize(left, right):
        common = left.keys() & right.keys()
        changes = Counter()
        for key in common:
            for name, value in left[key].items():
                changes[name] += value != right[key][name]
        return {'previous': len(left), 'reissue': len(right), 'matched': len(common),
                'absent_from_reissue': len(left.keys() - common), 'new_in_reissue': len(right.keys() - common),
                'changed_on_matched': dict(sorted(changes.items()))}
    memberships = {}
    for side in a_picks:
        memberships[side] = {}
        for capacity in (6, 12):
            a, b = a_picks[side][:capacity], b_picks[side][:capacity]
            memberships[side][str(capacity)] = {
                'previous': len(a), 'reissue': len(b), 'same_player_event_category': len({x[:3] for x in a} & {x[:3] for x in b}),
                'same_exact_offer': len(set(a) & set(b)), 'same_exact_offer_and_rank': sum(x == y for x, y in zip(a, b)),
            }
    return {'scope': 'Source revision audit. Later selection lists do not replace the original frozen cohort.',
            'issues': [old, new], 'numerical': summarize(before, after),
            'categories': {c: summarize({k: v for k, v in before.items() if k[2] == c},
                                        {k: v for k, v in after.items() if k[2] == c}) for c in sorted(DENOMINATORS)},
            'exact_offer_identity': 'Same NFL event, source player, category, full-game book and threshold.',
            'common_exact_offers': len(a_offers & b_offers),
            'exact_offers_left': len(a_offers - b_offers), 'exact_offers_entered': len(b_offers - a_offers),
            'source_list_comparison': memberships}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('first')
    parser.add_argument('second')
    parser.add_argument('--cache', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(ROOT, args.cache, args.first, args.second), indent=2, allow_nan=False))
