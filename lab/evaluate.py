"""Scoring and chronology contracts for independently qualified research records."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, time, timezone
from math import fsum, isclose, isfinite, log, prod, sqrt
from random import Random
from statistics import mean
from zoneinfo import ZoneInfo

OUTCOMES = ('OVER', 'UNDER', 'PUSH')
BINS = (0, .1, .2, .3, .4, .5, .6, .7, .8, .9, 1)


def instant(s):
    if not s:
        raise ValueError('missing instant')
    dt = datetime.fromisoformat(s.replace('Z', '+00:00'))
    if dt.tzinfo is None:
        raise ValueError('clock has no offset')
    return dt.astimezone(timezone.utc)


def study_origin(wednesday):
    if wednesday.weekday() != 2:
        raise ValueError('registered Wednesday required')
    central = ZoneInfo('America/Chicago')
    return tuple(datetime.combine(wednesday, time(h, m), central).astimezone(timezone.utc)
                 for h, m in ((8, 30), (10, 0)))


def available_at_origin(*, observed_at, source_updated_at, available_at, first_capture, cutoff, issued, kickoff):
    """Evidence must be independently bound before use. Unknown clocks fail closed."""
    try:
        obs, updated, avail, capture, end, issue, event = map(
            instant, (observed_at, source_updated_at, available_at, first_capture, cutoff, issued, kickoff))
    except (TypeError, ValueError):
        return False
    return max(obs, updated) <= avail <= capture <= end <= issue < event


def valid_probability(p):
    return isinstance(p, (int, float)) and not isinstance(p, bool) and isfinite(p) and 0 <= p <= 1


@dataclass(frozen=True)
class ActionLaw:
    over: float
    under: float
    push: float

    def __post_init__(self):
        if not all(map(valid_probability, self.vector)) or not isclose(fsum(self.vector), 1, rel_tol=0, abs_tol=1e-9):
            raise ValueError('invalid conditional settlement distribution')

    @property
    def vector(self):
        return (self.over, self.under, self.push)

    def unconditional(self, action, nonaction_disposition):
        if not valid_probability(action) or nonaction_disposition != 'ALL_NONACTION_VOID':
            raise ValueError('verified action probability and void contract required')
        return dict(zip(OUTCOMES, (v * action for v in self.vector)), VOID=1-action)


def no_vig_decimal(over_price, under_price, *, common_quote, two_way_no_push):
    if not common_quote or not two_way_no_push:
        raise ValueError('require matched contemporaneous two-sided no-push quote')
    if not all(isinstance(p, (int, float)) and isfinite(p) and p > 1 for p in (over_price, under_price)):
        raise ValueError('two valid decimal prices required')
    over, under = 1/over_price, 1/under_price
    return ActionLaw(over/(over+under), under/(over+under), 0)


def probability_scores(records):
    """One row per already matched exact offer. Missing laws and ungraded records count in coverage."""
    counts, briers, losses = Counter(), [], []
    bins = {side: [[0, 0, 0.] for _ in range(10)] for side in OUTCOMES}
    seen = set()
    for key, disposition, law in records:
        if key in seen:
            raise ValueError('duplicate exact offer')
        seen.add(key)
        if disposition not in (*OUTCOMES, 'UNKNOWN', 'VOID', 'DNP'):
            raise ValueError('unknown settlement disposition')
        counts[disposition] += 1
        if law is None:
            counts['ABSTENTION'] += 1
        if law is None or disposition not in OUTCOMES:
            continue
        d = OUTCOMES.index(disposition)
        briers.append(fsum((p - int(i == d))**2 for i, p in enumerate(law.vector)))
        p = law.vector[d]
        losses.append(-log(p) if p else float('inf'))
        for i, prob in enumerate(law.vector):
            bucket = min(int(prob * 10), 9)
            row = bins[OUTCOMES[i]][bucket]
            row[0] += 1
            row[1] += int(i == d)
            row[2] += prob
    return {
        'eligible': len(seen), 'graded': len(briers), 'dispositions': dict(counts),
        'coverage': len(briers)/len(seen) if seen else None,
        'brier_multiclass_sum': mean(briers) if briers else None,
        'log_loss': mean(losses) if losses else None,
        'reliability': {side: [
            {'lower': BINS[i], 'upper': BINS[i+1], 'n': n, 'mean_prediction': total/n if n else None,
             'observed_frequency': hits/n if n else None} for i, (n, hits, total) in enumerate(rows)]
            for side, rows in bins.items()}
    }


def numerical_scores(pairs):
    errors = [p-y for p,y in pairs if p is not None and y is not None]
    if not all(map(isfinite, errors)):
        raise ValueError('nonfinite matched point')
    return {'n': len(errors), 'mae': mean(map(abs, errors)) if errors else None,
            'rmse': sqrt(mean(e*e for e in errors)) if errors else None,
            'signed_bias': mean(errors) if errors else None}


def block_mae_difference(records, draws=2000, seed=20261202):
    """Matched point MAE difference weighted by case, with entire week or game blocks redrawn."""
    groups, seen = defaultdict(list), set()
    for key, block, a, b, y in records:
        if key in seen or not block:
            raise ValueError('duplicate case or absent block')
        seen.add(key)
        if any(x is None for x in (a, b, y)):
            continue
        if not all(map(isfinite, (a,b,y))):
            raise ValueError('nonfinite matched comparison')
        groups[block].append(abs(a-y)-abs(b-y))
    grouped = [(fsum(v),len(v)) for _,v in sorted(groups.items())]
    n = sum(size for _,size in grouped)
    point = fsum(v for v,_ in grouped)/n if n else None
    lo = hi = None
    if len(grouped) >= 2:
        if draws < 100:
            raise ValueError('at least 100 resamples required')
        rng = Random(seed)
        distrib = []
        for _ in range(draws):
            sample = rng.choices(grouped, k=len(grouped))
            distrib.append(fsum(x for x,_ in sample)/sum(k for _,k in sample))
        distrib.sort()
        lo, hi = distrib[int((draws-1)*.025)], distrib[int((draws-1)*.975)]
    return {'eligible':len(seen),'matched':n,'blocks':len(grouped),'mae_difference':point,'interval':[lo,hi]}


def ticket_status(members, *, size=6):
    """Evaluate an ordered, frozen all-hit ticket. Push/void treatment requires its contract."""
    if len(members) != size or len({key for key, _ in members}) != size:
        raise ValueError('ticket requires its distinct original legs')
    states = {s for _,s in members}
    if not states <= {'WIN','LOSS','PUSH','VOID','DNP','UNKNOWN'}:
        raise ValueError('unrecognized leg grade')
    if 'LOSS' in states:
        return 'HAS_LOSS'
    if states == {'WIN'}:
        return 'ALL_HIT'
    if 'UNKNOWN' in states or 'DNP' in states:
        return 'UNRESOLVED'
    return 'PUSH_OR_VOID_CONTRACT_REQUIRED'


def independence_benchmark(probabilities):
    if not probabilities or not all(map(valid_probability, probabilities)):
        raise ValueError('invalid marginal probabilities')
    return {'method':'INDEPENDENCE_BENCHMARK_ONLY', 'probability':prod(probabilities)}
