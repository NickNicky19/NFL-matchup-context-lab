"""Preregistered, outcome-blind ranked lists and statistical portfolio replay."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import itertools
import json
import math
import random
import shutil
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from statistics import fmean

from .selection_policy import PICK_LIMITS

REGISTRATION = Path(__file__).resolve().parents[1] / 'reports/section77/portfolio-registration.json'
REG_SHA = 'f89d1c025ec04c0726b28dccd386f07bbe91bda1da7e533867359b2dd807ea14'
REG_COMMIT = '6de621ae249157e57ce86ad334e6e5689b91b590'
EXT_SHA = '737537ca3a18d9e8fd088dde0c61de03b179580ab32e1c4d462c9bd0736de0ab'
EXT_COMMIT = '9c09a53ebfbedd19939b8893729297edeec1170b'
SIDES = ('over', 'under', 'mixed')
STATES = ('wins', 'losses', 'push', 'dnp', 'unknown', 'void')
LIMITS = ('ordinary', 1, 3, 6, 12)
POLICIES = {
    'U': (), 'P3': ('P3',), 'S2': ('S2',), 'G1': ('G1',), 'G4': ('G4',),
    'C6': ('C6',), 'P3S2': ('P3', 'S2'), 'P3S2G1G4': ('P3', 'S2', 'G1', 'G4'),
    'P3S2G1G4C6': ('P3', 'S2', 'G1', 'G4', 'C6'),
}
NATIVE = 'original-website-selection'


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def canonical(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                       allow_nan=False) + '\n').encode()


def put(path, value):
    path.write_bytes(canonical(value))


def records(path):
    opener = gzip.open if str(path).endswith('.gz') else open
    with opener(path, 'rt', encoding='utf-8') as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


class Rows:
    """Header/order-free reproducible owner ledger, one canonical record per line."""
    def __init__(self, path):
        self.file = path.open('wb')
        self.stream = gzip.GzipFile(filename='', fileobj=self.file, mode='wb', mtime=0, compresslevel=5)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.stream.close()
        self.file.close()

    def write(self, value):
        self.stream.write(canonical(value))


def protocol():
    ext = REGISTRATION.with_name('portfolio-qualified-laws-registration.json')
    if sha(REGISTRATION) != REG_SHA or sha(ext) != EXT_SHA:
        raise ValueError('portfolio registration content changed')
    reg = json.loads(REGISTRATION.read_bytes())
    reg['portfolio_arms'] += json.loads(ext.read_bytes())['qualified_probability_controls']
    return reg


def number(value):
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def timestamp(text):
    if text is None:
        return None
    date = datetime.fromisoformat(str(text).replace('Z', '+00:00'))
    if date.utcoffset() is None:
        raise ValueError('source clock lacks an offset')
    return date


@dataclass(frozen=True, slots=True)
class Offer:
    i: int
    cid: str
    week: int
    family: str
    origin: str
    game: str
    athletes: tuple
    category: str
    period: str
    line: Decimal
    book: str
    # The underlying target does not change across books, strikes or membership in another model.
    @property
    def underlying(self):
        return self.game, self.athletes, self.category, self.period


@dataclass(frozen=True, slots=True)
class Leg:
    offer: Offer
    side: str
    score: float
    original_rank: int | None = None
    priority: tuple = ()

    @property
    def outcome_key(self):
        return self.offer.underlying, self.offer.line, self.side


def ordered(legs, native=False):
    if len({leg.offer.i for leg in legs}) != len(legs):
        raise ValueError('duplicate offer prediction within rank frame')
    if native:
        if any(leg.original_rank is None or not 1 <= leg.original_rank <= 12 for leg in legs):
            raise ValueError('invalid original twelve-slot rank')
        keys = {(leg.side, leg.original_rank) for leg in legs}
        if len(keys) != len(legs):
            raise ValueError('duplicate original ordered pick identity')
        return sorted(legs, key=lambda leg: (leg.side, leg.original_rank, leg.offer.cid))
    return sorted(legs, key=lambda leg: (leg.priority or (-leg.score,), leg.offer.cid))


def build_tickets(pool, sizes, policy):
    """One rank scan per ticket; a partial entry reserves the original selected slots."""
    gates = POLICIES[policy]
    used_athletes, follow_athletes, used_games, used_categories = (Counter() for _ in range(4))
    chosen_side, previous, tickets = {}, set(), []
    for entry, size in enumerate(sizes):
        members, entry_players, entry_games, economic = [], set(), set(), set()
        for leg in pool:
            o = leg.offer
            if any(a in entry_players for a in o.athletes):
                continue
            if chosen_side.get(o.underlying, leg.side) != leg.side:
                continue
            if 'P3' in gates and any(used_athletes[a] >= 3 for a in o.athletes):
                continue
            if 'S2' in gates and entry >= 3 and any(follow_athletes[a] >= 2 for a in o.athletes):
                continue
            if 'G1' in gates and o.game in entry_games:
                continue
            if 'G4' in gates and used_games[o.game] >= 4:
                continue
            if 'C6' in gates and used_categories[o.category] >= 6:
                continue
            key = leg.outcome_key
            if len(members) == size - 1 and frozenset(economic | {key}) in previous:
                continue
            members.append(o.i)
            entry_players.update(o.athletes)
            used_athletes.update(o.athletes)
            if entry >= 3:
                follow_athletes.update(o.athletes)
            entry_games.add(o.game)
            used_games[o.game] += 1
            used_categories[o.category] += 1
            chosen_side[o.underlying] = leg.side
            economic.add(key)
            if len(members) == size:
                previous.add(frozenset(economic))
                break
        tickets.append(members)
    return tickets


def leg_grade(label, offer, side):
    state, actual = label
    if state in ('dnp', 'unknown', 'void'):
        return state
    if state in ('over', 'under', 'push'):
        return 'push' if state == 'push' else ('wins' if state == side else 'losses')
    if state != 'number' or actual is None:
        raise ValueError('invalid statistical grade')
    if actual == offer.line:
        return 'push'
    return 'wins' if (actual > offer.line) == (side == 'over') else 'losses'


def ticket_grade(states, size):
    counts = Counter(states)
    if len(states) > size or set(counts).difference(STATES):
        raise ValueError('invalid ticket grade or size')
    filled = len(states) == size
    all_decisive = filled and counts['wins'] + counts['losses'] == size
    if not filled:
        status = 'unfilled_entries'
    elif counts['losses']:
        status = 'guaranteed_loss'
    elif counts['wins'] == size:
        status = 'all_hit'
    else:
        status = 'unresolved'
    result = Counter(counts)
    result['entries'] = 1
    result['slots'] = size
    result['selected'] = len(states)
    result['unfilled'] = size - len(states)
    result['full'] = int(filled)
    result['full_decisive'] = int(all_decisive)
    result['full_all_numeric'] = int(filled and counts['wins'] + counts['losses'] + counts['push'] == size)
    result['loss_with_other_unresolved'] = int(filled and counts['losses'] > 0 and not all_decisive)
    result['incomplete_with_known_loss'] = int(not filled and counts['losses'] > 0)
    result[status] = 1
    return result


COUNT_FIELDS = ('entries','slots','selected','unfilled','full','full_decisive','full_all_numeric',
                'all_hit','guaranteed_loss','unresolved','unfilled_entries','loss_with_other_unresolved',
                'incomplete_with_known_loss', *STATES)


def hhi(counts):
    n = sum(counts.values())
    return sum(v * v for v in counts.values()) / (n * n) if n else None


def concentration(members, legs, states):
    groups = {kind: Counter() for kind in ('leg','underlying','player','game','category','side')}
    sets, positive, player_wins, game_wins = [], 0, Counter(), Counter()
    for ids, outcome in zip(members, states, strict=True):
        selected = [legs[i] for i in ids]
        sets.append({leg.outcome_key for leg in selected})
        players, games = set(), set()
        for leg in selected:
            o = leg.offer
            groups['leg'][leg.outcome_key] += 1
            groups['underlying'][o.underlying] += 1
            groups['player'].update(o.athletes)
            groups['game'][o.game] += 1
            groups['category'][o.category] += 1
            groups['side'][leg.side] += 1
            players.update(o.athletes)
            games.add(o.game)
        if outcome.get('all_hit'):
            positive += 1
            player_wins.update(players)
            game_wins.update(games)
    vals = {}
    for kind, counts in groups.items():
        vals['distinct_' + kind] = len(counts)
        vals['max_' + kind] = max(counts.values(), default=0)
        vals['hhi_' + kind] = hhi(counts)
    jaccard = [len(a & b) / len(a | b) for a, b in itertools.combinations(sets, 2) if a | b]
    vals['mean_pair_jaccard'] = fmean(jaccard) if jaccard else None
    vals['max_pair_jaccard'] = max(jaccard, default=None)
    for kind, counts in (('player', player_wins), ('game', game_wins)):
        worst = max(counts.values(), default=0)
        vals['most_all_hit_lost_one_' + kind] = worst
        vals['fewest_all_hit_surviving_one_' + kind] = positive - worst
    return vals


@lru_cache(maxsize=None)
def block_draws(n):
    rng = random.Random(77077)
    return tuple(tuple(rng.randrange(n) for _ in range(n)) for _ in range(2000))


@lru_cache(maxsize=16384)
def paired_differences(values):
    if not values:
        return None
    result = {'weeks': len(values), 'mean': round(fmean(values), 6), 'ci95': None}
    if len(values) >= 3:
        # A block is an entire represented week; all tickets from that week move together.
        n = len(values)
        draws = sorted(sum(values[i] for i in row) / n for row in block_draws(n))
        result['ci95'] = [round(draws[49], 6), round(draws[1949], 6)]
    return result


def panel_counts(ids, grades, request, full_eligible, original_slot=None):
    if request == 'ordinary':
        selected, holes = ids, 0
    elif original_slot is None:
        selected, holes = ids[:request], max(0, request-len(ids))
    else:
        selected = [i for i in ids if original_slot[i] <= request]
        holes = request - len(selected)
    c = Counter(grades[i] for i in selected)
    return {**{k: c[k] for k in STATES}, 'eligible': full_eligible, 'selected': len(selected),
            'unfilled': holes}


def first(row, *keys):
    return next((row[k] for k in keys if row.get(k) is not None), None)


def parse_offer(index, row):
    if any(row.get(k) is not None for k in ('actual','verdict','outcome','outcome_state')):
        raise ValueError('observed grade on the forecast-only input')
    cid = first(row, 'offer_id', 'case_id')
    family = first(row, 'edition', 'source_family', 'cohort_family') or 'website_weekly_board'
    origin = first(row, 'origin_id', 'origin', 'source_revision', 'board_commit', 'source_commit')
    cutoff = first(row, 'cutoff', 'cutoff_utc')
    issue = first(row, 'issued_at', 'issued_at_utc', 'issuance')
    kickoff = first(row, 'kickoff', 'kickoff_utc')
    game = first(row, 'game', 'game_id', 'event')
    athletes = row.get('athlete_ids')
    if athletes is None:
        p = first(row, 'gsis', 'gsis_id')
        if p:
            athletes = ['gsis:' + str(p)]
        else:
            p = first(row, 'player_id', 'player', 'sleeper_id', 'native_player')
            athletes = ['source:' + str(p)] if p else []
    if not isinstance(athletes, (list, tuple)) or not athletes or any(not a for a in athletes):
        return None, 'unqualified_athlete_identity'
    if len(set(athletes)) != len(athletes):
        raise ValueError('repeated component athlete in source offer')
    if row.get('components_complete') is False:
        return None, 'unqualified_component_identity'
    if not cid or not origin or not game or not row.get('category') or not row.get('period'):
        return None, 'unqualified_source_identity'
    if not row.get('book') or not number(row.get('line')):
        return None, 'unqualified_terms'
    if row.get('identity_status') == 'no stable IDs':
        return None, 'unqualified_athlete_identity'
    if row.get('slate_clock_qualified') is False:
        return None, 'archive_without_original_slate_clock'
    if not cutoff or not kickoff or not issue:
        return None, 'missing_forecast_or_game_clock'
    # The producer board's published cutoff is the latest allowed time for that slate.
    if timestamp(issue) > timestamp(cutoff) or timestamp(issue) >= timestamp(kickoff) or row.get('source_late'):
        return None, 'after_cutoff_or_kickoff'
    captured = row.get('source_commit_at')
    if family == 'original_preslate' and not captured:
        return None, 'unqualified_original_persistence'
    if captured and not timestamp(issue) <= timestamp(captured) <= timestamp(cutoff):
        return None, 'unqualified_original_persistence'
    if captured and timestamp(captured) >= timestamp(kickoff):
        return None, 'unqualified_original_persistence'
    return Offer(index, str(cid), int(row['week']), str(family), str(origin), str(game),
                 tuple(sorted(map(str, athletes))), str(row['category']), str(row['period']),
                 Decimal(str(row['line'])), str(row['book'])), None


def make_pred(offer, row):
    if any(row.get(k) is not None for k in ('actual','verdict','outcome','outcome_state')):
        raise ValueError('observed outcome present in the prediction file')
    if row.get('eligible') is False:
        return None
    arm = first(row, 'arm_id', 'arm', 'model', 'method')
    if not arm:
        raise ValueError('missing method in source predictions')
    if arm == NATIVE:
        side = str(row.get('side','')).lower()
        rank = row.get('rank')
        if side not in ('over', 'under') or not isinstance(rank, int):
            return None
        return Leg(offer,side, -float(rank),rank)
    if arm.startswith('saved-') and not arm.startswith('saved-c-'):
        gap = first(row,'scaled_gap','rank_gap','gap_score')
        if gap is None and offer.category in PICK_LIMITS and number(row.get('point')):
            gap = (row['point']-float(offer.line))/PICK_LIMITS[offer.category][0]
        if not number(gap) or gap == 0:
            return None
        return verified_direction(offer,row,'over' if gap > 0 else 'under',abs(gap))
    po, pu, pp = row.get('p_over'), row.get('p_under'), row.get('p_push')
    if po is None and pu is None and pp is None:
        return None
    if not all(number(x) and 0 <= x <= 1 for x in (po,pu,pp)) or abs(po+pu+pp-1) > 1e-7:
        raise ValueError('invalid underlying statistical probability law')
    if abs(po-pu)<1e-12:
        if row.get('direction') not in (None,'abstain'):
            raise ValueError('source direction contradicts its numerical tolerance')
        return None
    return verified_direction(offer,row,'over' if po > pu else 'under',max(po,pu))


def verified_direction(offer,row,side,score):
    if 'direction' in row:
        if row['direction']=='abstain':
            return None
        if row['direction']!=side or not number(row.get('rank_score')) or not math.isclose(row['rank_score'],score,abs_tol=1e-10):
            raise ValueError('source direction or original selection score changed')
        score=row['rank_score']
    return Leg(offer,side,score)


def native_predictions(row, offer):
    if row.get('website_rank') is not None:
        yield NATIVE, {'arm':NATIVE, 'side':row.get('website_side'), 'rank':row['website_rank']}
    point = first(row,'source_point','point','published_point','full')
    if number(row.get('scaled_gap')) or number(point):
        yield 'saved-website', {'arm':'saved-website','point':point, 'scaled_gap':row.get('scaled_gap')}
    # These controls require a real literal provider value. A history fallback is another estimand.
    if number(row.get('literal_provider')):
        for arm,field in (('saved-raw','literal_provider'),('saved-half','half'),('saved-full','full')):
            if number(row.get(field)):
                yield arm, {'arm':arm, 'point':row[field]}


def load_sources(path, predictions):
    raw = list(records(path))
    ordered_raw = sorted(raw, key=lambda row: str(first(row,'offer_id','case_id')))
    ids, by_i, seen, rejected = {}, {}, set(), Counter()
    ordinary, source_arms = defaultdict(dict), defaultdict(set)
    origins, terms = {}, set()
    for j,row in enumerate(ordered_raw):
        cid = first(row,'offer_id','case_id')
        if not cid or cid in seen:
            raise ValueError('missing or duplicate exact offer ID')
        seen.add(cid)
        offer, reason = parse_offer(j, row)
        if offer is None:
            rejected[reason] += 1
            continue
        i = offer.i
        if not 5 <= offer.week <= 12:
            rejected['outside_registered_week'] += 1
            continue
        ids[offer.cid] = offer
        by_i[i] = offer
        k = (offer.week, offer.family, offer.origin)
        origins.setdefault(k, {'cutoffs': set(), 'issuances':set(), 'revisions':set(), 'eligible':0})
        for field, value in [('cutoffs',first(row,'cutoff','cutoff_utc')),('issuances',first(row,'issued_at','issued_at_utc','issuance')),
                             ('revisions',first(row,'source_revision','board_commit','source_commit','origin'))]:
            if value is not None:
                origins[k][field].add(str(value))
        origins[k]['eligible'] += 1
        term_key = (k, offer.underlying, offer.book, offer.line)
        if term_key in terms:
            raise ValueError('duplicate exact source terms within one decision origin')
        terms.add(term_key)
        for arm, pred in native_predictions(row,offer):
            source_arms[k].add(arm)
            leg = make_pred(offer,pred)
            if leg:
                ordinary[k,arm][i] = leg
    supplied = defaultdict(dict)
    if predictions:
        pred_keys = set()
        for row in records(predictions):
            cid, arm = first(row,'case_id','offer_id'),first(row,'arm_id','arm','model','method')
            if (cid,arm) in pred_keys or not arm or cid not in seen:
                raise ValueError('duplicate prediction or missing exact source binding')
            pred_keys.add((cid, arm))
            o = ids.get(cid)
            if not o:
                continue
            if arm.startswith('saved-c-') and o.week < 9:
                continue
            k = o.week,o.family,o.origin
            source_arms[k].add(arm)
            source = supplied[k,arm]
            leg = make_pred(o,row)
            if leg:
                source[o.i] = leg
        # The same registered point method may be present in its native offer and prediction packet.
        for key, source in supplied.items():
            if key in ordinary:
                overlap = set(source).intersection(ordinary[key])
                if any(source[i].side != ordinary[key][i].side or not math.isclose(source[i].score, ordinary[key][i].score, abs_tol=1e-6) for i in overlap):
                    raise ValueError('saved source and supplied rank predictions disagree')
        ordinary.update(supplied)
    return ordered_raw, by_i, origins, ordinary, source_arms, rejected


def pilot_method(method):
    return method.startswith('pilot-')


def pool_for(pool, side, category='all', unique_athletes=False):
    eligible = []
    seen = set()
    for leg in pool:
        if (side != 'mixed' and leg.side != side) or (category != 'all' and leg.offer.category != category):
            continue
        if unique_athletes and seen.intersection(leg.offer.athletes):
            continue
        eligible.append(leg)
        seen.update(leg.offer.athletes)
    return eligible


def write_plan(writer, plan, pool, method, reg):
    for side in SIDES:
        if method == NATIVE and side == 'mixed':
            continue
        eligible = pool_for(pool,side,unique_athletes=pilot_method(method))
        for schedule,sizes in reg['schedules'].items():
            # Identical bodies across policies appear once in this source record.
            bodies, refs = [], []
            for policy in POLICIES:
                tickets = build_tickets(eligible,sizes,policy)
                if tickets not in bodies:
                    bodies.append(tickets)
                refs.append(bodies.index(tickets))
            writer.write([plan,side,schedule,refs,bodies])


def read_gate_index(path, offers):
    if not path:
        return {}
    gates = {}
    for row in records(path):
        cid = first(row,'case_id','offer_id')
        o = offers.get(cid)
        if o is None:
            continue
        if cid in gates or any(row.get(k) is not None for k in ('actual','outcome','verdict','outcome_state')):
            raise ValueError('unqualified or duplicate cutoff-bound pilot gate')
        total, n = row['prior_appearances'],row['same_team_group_known']
        four, five = row['gate_4'],row['gate_5']
        if (type(total) is not int or type(n) is not int or not 0 <= n <= total or
                type(four) is not bool or type(five) is not bool or (four,five)!=(n>=4,n>=5)):
            raise ValueError('inconsistent four/five earlier appearance gates')
        if str(row['game']) != o.game or str(row['book']) != o.book or Decimal(str(row['line'])) != o.line:
            raise ValueError('gate applies to a different event or threshold')
        gates[cid] = n
    if gates.keys() != offers.keys():
        raise ValueError('gate-index and observed-issue source identities differ')
    return {o.i:gates[cid] for cid,o in offers.items()}


def add_pilot(path, offers, methods, arms):
    if not path:
        return
    pairs = set()
    for r in records(path):
        if r['edition'] != 'original_preslate':
            continue
        o = offers.get(r['offer_id'])
        if not o:
            raise ValueError('pilot pick lacks original qualifying source binding')
        method = 'pilot-w%02d-%s' % (r['first_week'], r['peer_basis'])
        op = (method,o.i)
        if op in pairs or r['side'] not in ('over','under'):
            raise ValueError('duplicate or unsupported pilot selector input')
        pairs.add(op)
        k = o.week,o.family,o.origin
        arms[k].add(method)
        methods[k,method][o.i] = Leg(o,r['side'],r['rank_score'],priority=tuple(r['sort_key']))
    for method,_ in pairs:
        start = int(method[7:9])
        for k in arms:
            if k[0] >= start:
                arms[k].add(method)


def scored_family(method):
    if method.startswith('window-'):
        return 'registered-windows'
    if method.startswith('saved-c-'):
        return 'same-origin-frozen-C'
    if method.startswith('saved-'):
        return 'same-origin-saved-points'
    return None


def panels_for(emitted, reg):
    groups = defaultdict(list)
    for m in emitted:
        group = scored_family(m)
        if group:
            groups[group].append(m)
    for m,by_i in emitted.items():
        yield m,'own',set(by_i)
    for members in groups.values():
        if len(members) < 2:
            continue
        common = set.intersection(*(set(emitted[m]) for m in members))
        for m in members:
            yield m,'common',common
    baseline = 'saved-website'
    if baseline in emitted:
        for m in reg['portfolio_arms']:
            if m in (baseline,NATIVE) or m not in emitted:
                continue
            matched = set(emitted[m]).intersection(emitted[baseline])
            mask = 'paired:' + m
            yield m,mask,matched
            yield baseline,mask,matched


def freeze(path, predictions, private, *, gate_index=None, pilot=None):
    reg = protocol()
    if private.resolve().is_relative_to(REGISTRATION.parents[2]):
        raise ValueError('private membership ledger must reside outside the public repository')
    private.mkdir(parents=True,exist_ok=True)
    raw, offers, origins, methods, arms, rejected = load_sources(path,predictions)
    by_id = {o.cid:o for o in offers.values()}
    gates = read_gate_index(gate_index,by_id)
    add_pilot(pilot,by_id,methods,arms)
    inputs = {key:sha(val) for key,val in
              (('offers',path),('predictions',predictions),('gate_index',gate_index),('pilot',pilot)) if val}
    frames, census, rank_bodies, plan_bodies = [], [], {}, {}
    all_gates = {'all':lambda _:True,'min4':lambda i:gates[i]>=4,'min5':lambda i:gates[i]>=5}
    with Rows(private/'offers.ndjson.gz') as source:
        for i,row in enumerate(raw):
            if i in offers:
                source.write([i,row,gates.get(i)])
    with Rows(private/'ranks.ndjson.gz') as ranks, Rows(private/'tickets.ndjson.gz') as tickets:
        for k in sorted(origins):
            week,family,origin = k
            meta = origins[k]
            emitted = {m:methods.get((k,m),{}) for m in sorted(arms[k])}
            census.append({'week':week,'family':family,'origin':origin,'offers':meta['eligible'],
                           'source_cutoffs':sorted(meta['cutoffs']),'issuances':sorted(meta['issuances']),
                           'source_revisions':sorted(meta['revisions'])})
            for method,mask,selected in panels_for(emitted,reg):
                own = emitted[method]
                ungated = ordered([own[i] for i in selected],method==NATIVE)
                for gate,admit in all_gates.items():
                    if gate!='all' and (not gates or method==NATIVE or pilot_method(method) or (gate=='min5' and week<6)):
                        continue
                    pool = [leg for leg in ungated if admit(leg.offer.i)]
                    body = [[leg.offer.i,leg.side,leg.score,leg.original_rank] for leg in pool]
                    digest = hashlib.sha256(canonical(body)).hexdigest()
                    if digest not in rank_bodies:
                        rank_bodies[digest] = len(rank_bodies)
                        ranks.write([rank_bodies[digest],body])
                    rank_id = rank_bodies[digest]
                    plan_id = None
                    if method in reg['portfolio_arms'] or pilot_method(method):
                        compact = [[leg.offer.i,leg.side] for leg in pool]
                        key = hashlib.sha256(canonical([method==NATIVE,pilot_method(method),compact])).digest()
                        if key not in plan_bodies:
                            plan_bodies[key] = len(plan_bodies)
                            write_plan(tickets,plan_bodies[key],pool,method,reg)
                        plan_id = plan_bodies[key]
                    frames.append({'week':week,'family':family,'origin':origin,'method':method,'mask':mask,
                                   'gate':gate,'order':rank_id,'plan':plan_id,'opportunities':meta['eligible'],
                                   'own_available':len(own),'eligible':len(pool)})
    files = {f:sha(private/f) for f in ('offers.ndjson.gz','ranks.ndjson.gz','tickets.ndjson.gz')}
    receipt = {'schema':'s77-portfolio-before-labels-v1','registration':REG_SHA,
               'registration_commit':REG_COMMIT,'qualified_law_registration':EXT_SHA,
               'qualified_law_commit':EXT_COMMIT,'inputs':inputs,'files':files,'frames':frames,
               'source_origins':census,'source_rejections':dict(rejected),
               'distinct_rank_orders':len(rank_bodies),'allocated_portfolio_rank_orders':len(plan_bodies)}
    put(private/'freeze.json',receipt)
    return receipt


def read_labels(path, offers):
    ids = {o.cid:i for i,o in offers.items()}
    labels = {}
    for r in records(path):
        cid = first(r,'offer_id','case_id')
        if cid not in ids:
            continue
        i = ids[cid]
        if i in labels:
            raise ValueError('duplicate outcome for an exact offer')
        actual, state = r.get('actual'), str(r.get('state','')).lower()
        if 'dnp' in state or 'nonappearance' in state:
            if actual is not None:
                raise ValueError('both a DNP and a numeric outcome on a case')
            labels[i] = ('dnp',None)
        elif number(actual):
            labels[i] = ('number',Decimal(str(actual)))
        elif state in ('unknown','unresolved','unbound identity',''):
            labels[i] = ('unknown',None)
        elif state == 'verified venue void' and r.get('verified_venue_action') is True:
            labels[i] = ('void',None)
        elif actual is None:
            labels[i] = ('unknown',None)
        else:
            raise ValueError('invalid official numeric label')
    return {i:labels.get(i,('unknown',None)) for i in offers}


class CompactTable:
    """Lossless encoding of public aggregate rows with shared strings and measurement tuples."""
    def __init__(self, dimensions, measures):
        self.dimensions = list(dimensions)
        self.measures = list(measures)
        self.levels = [dict() for _ in self.dimensions]
        self.values = {}
        self.rows = []

    def add(self, keys, values):
        indices = []
        for level,key in zip(self.levels,keys,strict=True):
            indices.append(level.setdefault(key,len(level)))
        m = tuple(values.get(k) for k in self.measures)
        indices.append(self.values.setdefault(m,len(self.values)))
        self.rows.append(indices)

    def export(self):
        return {'dimension_keys':self.dimensions,'dimension_values':[list(d) for d in self.levels],
                'metric_keys':self.measures,'metrics':list(self.values),'rows':self.rows}


def iter_aggregate(table):
    """Decode published aggregate rows without consulting private inputs."""
    dims,axes,keys,metrics = (table[k] for k in ('dimension_keys','dimension_values','metric_keys','metrics'))
    for row in table['rows']:
        yield {**{n:level[i] for n,level,i in zip(dims,axes,row[:-1],strict=True)},
               **dict(zip(keys,metrics[row[-1]],strict=True))}


def source_week_sets(reg, gate):
    result = {}
    for window,weeks in reg['windows'].items():
        if (gate=='min4' and window!='W05-12') or (gate=='min5' and window!='W06-12'):
            continue
        result[window] = tuple(weeks)
    return result


RANK_FIELDS = ('source_opportunities','eligible','selected','unfilled',*STATES,
               'fully_decisive_completed_lists','all_hit_completed_lists','guaranteed_loss_completed_lists',
               'unresolved_completed_lists','unfilled_lists','represented_weeks','unavailable_weeks')
RANK_DIMS = ('gate','window','method','mask','side','category','capacity')
PORT_DIMS = ('gate','window','method','mask','side','schedule','policy','size')
EXPOSURE_FIELDS = ('distinct_leg','distinct_underlying','distinct_player','distinct_game','distinct_category','distinct_side',
                   'max_leg','max_player','max_game','max_category','hhi_leg','hhi_player','hhi_game','hhi_category',
                   'mean_pair_jaccard','max_pair_jaccard','most_all_hit_lost_one_player',
                   'fewest_all_hit_surviving_one_player','most_all_hit_lost_one_game','fewest_all_hit_surviving_one_game')
WEEK_STATES = ('weeks_with_confirmed_hit','weeks_zero_confirmed','weeks_zero_possible','weeks_with_unresolved_possible_hit')
CI_FIELDS = tuple(f'{metric}_{component}' for metric in ('all_hit_diff','hit_week_diff') for component in ('mean','lo','hi'))
PORT_FIELDS = (*COUNT_FIELDS,*WEEK_STATES,'represented_weeks','unavailable_weeks',*EXPOSURE_FIELDS,*CI_FIELDS)


def score_rank_panels(table, private_weekly, by_week, gate, method, mask, reg):
    windows = source_week_sets(reg,gate)
    sums = {w:defaultdict(Counter) for w in windows}
    sets = defaultdict(set)
    for week,(pool,leg_states,offer_categories) in sorted(by_week.items()):
        sides = ('over','under') if method==NATIVE else SIDES
        counts = Counter(o.category for o in offer_categories)
        for category in ('all',*sorted(counts)):
            population = len(offer_categories) if category=='all' else counts[category]
            for side in sides:
                scoped = pool_for(pool,side,category,unique_athletes=pilot_method(method))
                ids = [leg.offer.i for leg in scoped]
                slots = {leg.offer.i:leg.original_rank for leg in scoped} if method==NATIVE and category=='all' else None
                for capacity in LIMITS:
                    metric = panel_counts(ids,leg_states,capacity,len(ids),slots)
                    metric['source_opportunities'] = population
                    metric['represented_weeks'] = 1
                    if capacity!='ordinary':
                        complete = not metric['unfilled']
                        fully_decisive = complete and metric['wins']+metric['losses']==capacity
                        metric.update(fully_decisive_completed_lists=int(fully_decisive),
                                      all_hit_completed_lists=int(complete and metric['wins']==capacity),
                                      guaranteed_loss_completed_lists=int(complete and metric['losses']>0),
                                      unresolved_completed_lists=int(complete and not metric['losses'] and metric['wins']<capacity),
                                      unfilled_lists=int(not complete))
                    key = (side,category,capacity)
                    private_weekly.write([week,gate,method,mask,*key,[metric.get(f,0) for f in RANK_FIELDS]])
                    for window,weeks in windows.items():
                        if week in weeks:
                            sums[window][key].update(metric)
                            sets[window,key].add(week)
    for window,groups in sums.items():
        for key,total in groups.items():
            total['unavailable_weeks'] = len(windows[window])-len(sets[window,key])
            table.add([gate,window,method,mask,*key],{k:total[k] for k in RANK_FIELDS})


def week_status(c):
    return dict(weeks_with_confirmed_hit=int(c['all_hit']>0),
                weeks_zero_confirmed=int(c['all_hit']==0),
                weeks_zero_possible=int(c['all_hit']+c['unresolved']==0),
                weeks_with_unresolved_possible_hit=int(c['all_hit']==0 and c['unresolved']>0))


def get_graded_plans(plan, plan_rows, reg, legs, grades):
    by_key = {}
    for side,schedule,refs,bodies in plan_rows[plan]:
        sizes = reg['schedules'][schedule]
        graded = []
        for members in bodies:
            scores = [ticket_grade([grades[i] for i in ids],n) for n,ids in zip(sizes,members,strict=True)]
            combined = Counter()
            by_size = defaultdict(Counter)
            for size,c in zip(sizes,scores,strict=True):
                combined.update(c)
                by_size[size].update(c)
            exposure = concentration(members,legs,scores)
            observed = {'all':(combined,exposure)}
            observed.update({size:(c,{}) for size,c in by_size.items()})
            graded.append(observed)
        for pol,ref in zip(POLICIES,refs,strict=True):
            for size,item in graded[ref].items():
                by_key[side,schedule,pol,size] = item
    return by_key


def score_portfolio_panels(table, private_weekly, group, gate, method, mask, reg):
    windows = source_week_sets(reg,gate)
    keys = sorted(set().union(*(v.keys() for v in group.values())),key=str)
    for key in keys:
        side,schedule,policy,size = key
        weekly = {}
        for week,values in sorted(group.items()):
            if key not in values:
                continue
            c,ex = values[key]
            weekly[week] = (c,ex)
            private_weekly.write([week,gate,method,mask,*key,
                                  [c[k] for k in COUNT_FIELDS],
                                  [round(ex[k],8) if ex.get(k) is not None else None for k in EXPOSURE_FIELDS]])
        for window,weeks in windows.items():
            included = [w for w in weekly if w in weeks]
            if not included:
                continue
            total, statuses = Counter(), Counter()
            for w in included:
                c,_ = weekly[w]
                total.update(c)
                statuses.update(week_status(c))
            vals = {**{k:total[k] for k in COUNT_FIELDS},**{k:statuses[k] for k in WEEK_STATES},
                    'represented_weeks':len(included),'unavailable_weeks':len(weeks)-len(included)}
            for name in EXPOSURE_FIELDS:
                observed = [weekly[w][1][name] for w in included if weekly[w][1].get(name) is not None]
                if observed:
                    vals[name] = round(fmean(observed),6)
            if size=='all':
                refkey = (side,schedule,'U',size)
                ref_hits = [group[w][refkey][0]['all_hit'] for w in included]
                hits = [weekly[w][0]['all_hit'] for w in included]
                for title,diffs in [('all_hit_diff',[a-b for a,b in zip(hits,ref_hits,strict=True)]),
                                    ('hit_week_diff',[int(a>0)-int(b>0) for a,b in zip(hits,ref_hits,strict=True)])]:
                    stat = paired_differences(tuple(diffs))
                    vals[title+'_mean'] = stat['mean']
                    if stat['ci95']:
                        vals[title+'_lo'],vals[title+'_hi'] = stat['ci95']
            table.add([gate,window,method,mask,*key],vals)


def grade(labels_path, private, public):
    reg = protocol()
    freeze_receipt = json.loads((private/'freeze.json').read_bytes())
    if (freeze_receipt['registration'],freeze_receipt['qualified_law_registration']) != (REG_SHA,EXT_SHA):
        raise ValueError('pregrade register binding changed')
    for name,digest in freeze_receipt['files'].items():
        if sha(private/name) != digest:
            raise ValueError('the locked pregrade membership ledger was altered')
    public.mkdir(parents=True,exist_ok=True)
    offers, gates, by_week = {}, {}, defaultdict(list)
    for i,row,gate in records(private/'offers.ndjson.gz'):
        o,reason = parse_offer(i,row)
        if reason:
            raise ValueError('locked source offer failed qualification')
        offers[i],gates[i] = o,gate
        by_week[o.week].append(o)
    labels = read_labels(labels_path,offers)
    with Rows(private/'grade-join.ndjson.gz') as file:
        for i,o in sorted(offers.items()):
            state,actual = labels[i]
            file.write([i,o.cid,state,str(actual) if actual is not None else None])
    orders = {i:[Leg(offers[n],s,score,native_rank) for n,s,score,native_rank in rows]
              for i,rows in records(private/'ranks.ndjson.gz')}
    plan_rows = defaultdict(list)
    for i,side,schedule,refs,bodies in records(private/'tickets.ndjson.gz'):
        plan_rows[i].append([side,schedule,refs,bodies])
    groups = defaultdict(dict)
    for f in freeze_receipt['frames']:
        key = f['gate'],f['method'],f['mask']
        if f['week'] in groups[key]:
            raise ValueError('two decision origins occupy the same weekly source frame')
        groups[key][f['week']] = f
    all_grades = {s:{i:leg_grade(y,offers[i],s) for i,y in labels.items()} for s in ('over','under')}
    ranks,port = CompactTable(RANK_DIMS,RANK_FIELDS),CompactTable(PORT_DIMS,PORT_FIELDS)
    cached = {}
    with Rows(private/'rank-weekly.ndjson.gz') as rfile, Rows(private/'portfolio-weekly.ndjson.gz') as pfile:
        for (gate,method,mask),frames in sorted(groups.items()):
            rc,pc = {},{}
            for w,f in sorted(frames.items()):
                pool = orders[f['order']]
                grades = {l.offer.i:all_grades[l.side][l.offer.i] for l in pool}
                source = [o for o in by_week[w] if gate=='all' or gates[o.i]>=(4 if gate=='min4' else 5)]
                rc[w] = pool,grades,source
                p = f['plan']
                if p is not None:
                    if p not in cached:
                        cached[p] = get_graded_plans(p,plan_rows,reg,{l.offer.i:l for l in pool},grades)
                    pc[w] = cached[p]
            score_rank_panels(ranks,rfile,rc,gate,method,mask,reg)
            if pc:
                score_portfolio_panels(port,pfile,pc,gate,method,mask,reg)
    owner_files = {n:sha(private/n) for n in ('freeze.json','grade-join.ndjson.gz','rank-weekly.ndjson.gz','portfolio-weekly.ndjson.gz')}
    metadata = {'registration':{'original':REG_COMMIT,'qualified_C_extension':EXT_COMMIT},
                'status':'historical development-exposed statistical research',
                'source_exactly_matched':freeze_receipt['source_origins'],
                'rejected_source_offers':freeze_receipt['source_rejections'],
                'source_sha256':{**freeze_receipt['inputs'],'labels':sha(labels_path)},
                'owner_files_sha256':owner_files,'pregrade_sha256':freeze_receipt['files'],
                'venue_settlement':None,'estimated_joint_ticket_probability':None,
                'encoding':'For each row, its first values index the corresponding dimension_values arrays. The last value indexes metrics, ordered by metric_keys. iter_aggregate() provides an executable decoder.'}
    put(public/'ranked-results.json',{**metadata,'schema':'s77-ranks-v1',**ranks.export()})
    put(public/'portfolio-results.json',{**metadata,'schema':'s77-portfolios-v1',
        'exposure_aggregation':'Unweighted average over represented weekly portfolios of each recorded concentration, maximum or stress test. All count fields are actual sums. Exact per-week and per-entry-size figures have a separately hashed owner ledger.',
        'guaranteed_loss':'At least one known losing leg on a filled ticket, independent of other unsettled legs.',
        **port.export()})
    for name in ('rank-weekly.ndjson.gz','portfolio-weekly.ndjson.gz'):
        if (public/name).resolve() != (private/name).resolve():
            shutil.copyfile(private/name,public/name)
    return {'rank_panels':len(ranks.rows),'portfolio_panels':len(port.rows),
            'rank_sha256':sha(public/'ranked-results.json'),'portfolio_sha256':sha(public/'portfolio-results.json'),
            'owner':owner_files}


def matched_comparisons(private, public):
    """Compare methods on identical eligible source terms, with whole-week paired resampling."""
    reg = protocol()
    hist = defaultdict(dict)
    for week,gate,method,mask,side,schedule,policy,size,values,_ in records(private/'portfolio-weekly.ndjson.gz'):
        if size!='all' or not mask.startswith('paired:'):
            continue
        candidate = mask[7:]
        if method not in (candidate,'saved-website'):
            raise ValueError('a different method entered the paired-mask comparison')
        hist[gate,candidate,side,schedule,policy].setdefault(week,{})[method] = dict(zip(COUNT_FIELDS,values,strict=True))
    measures = ('represented_weeks','unavailable_weeks','eligible_offer_weeks','candidate_selected','baseline_selected',
                'candidate_full','baseline_full','candidate_all_hit','baseline_all_hit','candidate_hit_weeks','baseline_hit_weeks',
                'candidate_unresolved','baseline_unresolved',*CI_FIELDS)
    table = CompactTable(('gate','window','candidate','side','schedule','policy'),measures)
    for (gate,candidate,side,schedule,policy),weeks in sorted(hist.items()):
        for window,target in source_week_sets(reg,gate).items():
            use = [w for w in target if w in weeks]
            if not use:
                continue
            if any(set(weeks[w])!={candidate,'saved-website'} for w in use):
                raise ValueError('paired-mask comparison lacks its original comparator')
            c = [weeks[w][candidate] for w in use]
            b = [weeks[w]['saved-website'] for w in use]
            vals = {'represented_weeks':len(use),'unavailable_weeks':len(target)-len(use),
                    'eligible_offer_weeks':sum(x['selected']>0 or y['selected']>0 for x,y in zip(c,b,strict=True))}
            for role,metrics in (('candidate',c),('baseline',b)):
                for f in ('selected','full','all_hit','unresolved'):
                    vals[role+'_'+f] = sum(z[f] for z in metrics)
                vals[role+'_hit_weeks'] = sum(z['all_hit']>0 for z in metrics)
            for label,diffs in (('all_hit_diff',[x['all_hit']-y['all_hit'] for x,y in zip(c,b,strict=True)]),
                                ('hit_week_diff',[int(x['all_hit']>0)-int(y['all_hit']>0) for x,y in zip(c,b,strict=True)])):
                d = paired_differences(tuple(diffs))
                vals[label+'_mean'] = d['mean']
                if d['ci95']:
                    vals[label+'_lo'],vals[label+'_hi'] = d['ci95']
            table.add([gate,window,candidate,side,schedule,policy],vals)
    out = public/'portfolio-paired.json'
    put(out,{'schema':'s77-same-origin-portfolio-model-comparison-v1','baseline':'saved-website',
             'preregistered_mask':EXT_COMMIT,'input_weekly_sha256':sha(private/'portfolio-weekly.ndjson.gz'),
             'estimand':'Candidate minus saved Website scaled-gap reconstructed selector on the outcome-blind identical exact eligible offer set; selected memberships may differ. The original issued shortlist is a distinct research product. All represented weeks remain, including weeks with unfilled tickets.',
             **table.export()})
    return {'pairs':len(table.rows),'sha256':sha(out)}


def compare_rights_limited(replayed, original):
    """Verify all science after removing source price fields from a lawful owner projection."""
    products = {}
    for name in ('ranked-results.json','portfolio-results.json'):
        a,b = (json.loads((d/name).read_bytes()) for d in (replayed,original))
        for field in ('schema','registration','dimension_keys','dimension_values','metric_keys','metrics','rows',
                      'source_exactly_matched','rejected_source_offers','venue_settlement','estimated_joint_ticket_probability'):
            if a[field] != b[field]:
                raise ValueError(f'rights-limited scientific replay differs in {name}/{field}')
        for key in ('ranks.ndjson.gz','tickets.ndjson.gz'):
            if a['pregrade_sha256'][key] != b['pregrade_sha256'][key]:
                raise ValueError('changed private pregrade ranks or ticket membership')
        for key in ('grade-join.ndjson.gz','rank-weekly.ndjson.gz','portfolio-weekly.ndjson.gz'):
            if a['owner_files_sha256'][key] != b['owner_files_sha256'][key]:
                raise ValueError('changed private grade or weekly aggregates')
        value = {key:a[key] for key in ('dimension_keys','dimension_values','metric_keys','metrics','rows')}
        products[name] = {'rows':len(a['rows']),'scientific_table_sha256':hashlib.sha256(canonical(value)).hexdigest(),
                          'original_report_sha256':sha(original/name),'owner_projection_report_sha256':sha(replayed/name)}
    for name in ('portfolio-paired.json','portfolio-repeat.json'):
        if not (original/name).is_file():
            continue
        if sha(replayed/name)!=sha(original/name):
            raise ValueError('changed strict whole-file comparison in '+name)
        products[name]={'rows':len(json.loads((original/name).read_bytes())['rows']),
                        'byte_exact_sha256':sha(original/name)}
    return {'scope':'Full scientific tables, pregrade orders, tickets, grade joins and weekly counts. Source SHA-256s that bind withheld price fields remain original-source witnesses.',
            'products':products,'pregrade_ranks_and_tickets':2,'grade_and_weekly_ledgers':3}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('stage',choices=['freeze','grade','all','compare','pairs'])
    for name in ('offers','predictions','gate-index','pilot','labels','private','public','original'):
        p.add_argument('--'+name,type=Path)
    a = p.parse_args()
    if a.stage=='compare':
        if not a.public or not a.original:
            p.error('comparison requires --public replayed data and --original authenticated reports')
        print(json.dumps(compare_rights_limited(a.public,a.original),sort_keys=True))
        return
    if not a.private:
        p.error('scientific execution requires an owner-private directory')
    if a.stage=='pairs':
        if not a.public:
            p.error('paired contrasts require --public')
        print(json.dumps(matched_comparisons(a.private,a.public),sort_keys=True))
        return
    if a.stage in ('freeze','all'):
        if a.offers is None:
            p.error('freezing requires --offers')
        if a.stage=='freeze' and a.labels:
            p.error('the forecast-only freeze does not accept labels')
        fr = freeze(a.offers,a.predictions,a.private,gate_index=a.gate_index,pilot=a.pilot)
        print(json.dumps({'frames':len(fr['frames']),'unique_orders':fr['distinct_rank_orders'],
                          'pregrade':fr['files']},sort_keys=True),flush=True)
    if a.stage in ('grade','all'):
        if not a.labels or not a.public:
            p.error('grading requires --labels and --public')
        print(json.dumps(grade(a.labels,a.private,a.public),sort_keys=True),flush=True)
        print(json.dumps(matched_comparisons(a.private,a.public),sort_keys=True),flush=True)


if __name__ == '__main__':
    main()
