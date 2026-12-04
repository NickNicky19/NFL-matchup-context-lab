"""Fixed earlier-week literal provider residual laws. All ranking-critical math is exact."""
import argparse
import json
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from fractions import Fraction as F
from pathlib import Path
from statistics import median, pstdev

from .s77_portfolios import parse_offer
from .s77_windows import digest, encode, gz_records, put

CATEGORY = 's79-category-residual-v1'
LOCAL = 's79-local-residual-v1'
PRIMARY = 's79-local-residual-half-v1'
PERSON = 's79-person-residual-v1'
ROBUST = 's79-robust-residual-v1'
BLEND = 's79-residual-history-blend-v1'
PREV = 'earlier-category-prevalence'
NEUTRAL = 'neutral-050'
ARMS = (CATEGORY, LOCAL, PRIMARY, PERSON, ROBUST, BLEND)
CONTROL = ('saved-website', 'saved-raw', 'saved-half', 'saved-full', 'all-p100', 'all-p075', 'all-p050', 'all-p000', 'saved-c-0_raw', 'saved-c-0_cal')
REGISTRATION = Path(__file__).resolve().parents[1] / 'reports/section79/residual-registration.json'


def frac(x):
    return None if x is None else F(str(x))


def packed(x):
    return [x.numerator, x.denominator]


@dataclass(frozen=True)
class Donor:
    season: int
    week: int
    game: str
    person: str
    category: str
    role: str
    team: str
    raw: F
    actual: F
    snaps: F | None
    prevalence: F

    @property
    def error(self):
        return self.actual - self.raw


def read_donors(path):
    for row in gz_records(path):
        for key in ('raw', 'actual', 'snaps', 'prevalence'):
            row[key] = None if row[key] is None else F(*row[key])
        yield Donor(**row)


def donor_record(row):
    return {k: packed(v) if isinstance(v, F) else v for k, v in asdict(row).items()}


def earlier_hits(errors, gap):
    lo = bisect_left(errors, gap)
    hi = bisect_right(errors, gap)
    return F(len(errors)-hi) + F(hi-lo, 2)


class ResidualBank:
    """A single category, single-season earlier-only collection, usable at new origins."""
    def __init__(self, donors):
        self.donors = tuple(donors)
        keys = {(d.game, d.person) for d in self.donors}
        if len(keys) != len(self.donors) or len({(d.category, d.season) for d in self.donors}) > 1:
            raise ValueError('duplicate player-game or incompatible category/season')
        self.games = len({d.game for d in self.donors})
        self.errors = sorted(d.error for d in self.donors)
        self.season = self.donors[0].season if self.donors else None
        self.last_week = max((d.week for d in self.donors), default=0)
        self.by_role = defaultdict(list)
        self.by_person = defaultdict(list)
        self.prefix = [F(0)]
        for x in self.errors:
            self.prefix.append(self.prefix[-1] + x)
        for d in self.donors:
            self.by_role[d.role].append(d)
            self.by_person[d.person].append(d)
        if self.errors:
            self.mean = self.prefix[-1] / len(self.errors)
            self.median = median(self.errors)
            self.band = max(F(1, 2), median(abs(e-self.median) for e in self.errors)/2)
            self.prevalence = (sum(d.prevalence for d in self.donors)+1)/(len(self.donors)+2)

    def forecast(self, *, season, week, person, role, raw, line, snaps, p075=None):
        if self.donors and (self.season != season or self.last_week >= week):
            raise ValueError('same/future-week donor or different season')
        n = len(self.donors)
        support = dict(donors=n, games=self.games, local_n=0, local_games=0, personal_n=0)
        if raw is None or n < 20 or self.games < 4:
            return {}, support
        if not isinstance(raw,F) or not isinstance(line,F) or line.denominator != 2:
            raise ValueError('exact raw projection and eligible half-point line required')
        gap = line - raw
        cat = (earlier_hits(self.errors, gap)+1)/(n+2)
        target_mag = max(abs(raw),1)
        local = [d for d in self.by_role.get(role, ()) if snaps is not None and d.snaps is not None
                 and abs(d.snaps-snaps) <= 15 and target_mag <= 2*max(abs(d.raw),1) <= 4*target_mag]
        personal = self.by_person.get(person, ())
        support.update(local_n=len(local), local_games=len({d.game for d in local}), personal_n=len(personal))
        def pool(rows, prior, coef, prior_mean):
            errors = sorted(d.error for d in rows)
            return ((earlier_hits(errors,gap)+coef*prior)/(len(rows)+coef),
                    (sum(errors)+coef*prior_mean)/(len(rows)+coef))
        loc, local_mean = pool(local,cat,16,self.mean)
        per, per_mean = pool(personal,loc,8,local_mean)
        contracted = F(1,4) + loc/2
        lo = bisect_right(self.errors, gap - self.band)
        hi = bisect_left(self.errors, gap + self.band)
        interior = (self.prefix[hi]-self.prefix[lo]+(hi-lo)*(self.band-gap))/(2*self.band)
        smooth = (1+n-hi+interior)/(n+2)
        laws = {CATEGORY:(cat,raw+self.mean), LOCAL:(loc,raw+local_mean),
                PRIMARY:(contracted,raw+local_mean), PERSON:(per,raw+per_mean),
                ROBUST:(smooth,raw+self.median), PREV:(self.prevalence,None)}
        if p075 is not None:
            if not isinstance(p075,F) or not 0 <= p075 <= 1:
                raise ValueError('invalid exact S78 probability')
            laws[BLEND] = ((3*contracted+p075)/4, raw+local_mean)
        return laws, support


def eligible_offers(path):
    seen = set()
    for i,row in enumerate(gz_records(path)):
        if row['edition'] != 'original_preslate':
            continue
        offer,reason = parse_offer(i,row)
        if reason or len(offer.athletes) != 1 or row['case_id'] != row['offer_id'] or row['case_id'] in seen:
            raise ValueError('unqualified or duplicate original offer')
        if row['period'] != 'player_game' or frac(row['line']).denominator != 2:
            raise ValueError('unqualified half-point full-game term')
        seen.add(row['case_id'])
        yield dict(row,person=offer.athletes[0])


def read_controls(folder, case_ids):
    exact = {}
    for cid,model,n,d in gz_records(folder/'exact-scores.ndjson.gz'):
        if cid in case_ids and model in CONTROL:
            if (cid,model) in exact or not d:
                raise ValueError('duplicate or undefined S78 exact score')
            exact[cid,model] = F(n,d)
    out = defaultdict(dict)
    for cid,model,point,p_over,p_under,p_push,side,_ in gz_records(folder/'forecasts.ndjson.gz'):
        if cid not in case_ids or model not in CONTROL:
            continue
        if model in out[cid]:
            raise ValueError('duplicate saved forecast')
        p = frac(p_over)
        if model.startswith('all-p') and p is not None:
            if side == 'abstain':
                check = F(1,2)
            else:
                chosen = exact[cid,model]
                check = chosen if side=='over' else 1-chosen
            if abs(float(check)-float(p)) > 1e-9:
                raise ValueError('Section 78 exact and emitted probabilities disagree')
            p = check
        if p is not None and (not 0 <= p <= 1 or p_push not in (0,None) or abs(float(p)+p_under-1)>1e-8):
            raise ValueError('invalid decisive probability classes')
        if point is not None or p is not None:
            out[cid][model] = (p,frac(point))
    return out


def grade_eligible(row):
    return row['actual'] is not None and row['offensive_appearance'] is True and row['source_state']=='qualified offensive appearance'


def resolve_donors(offers, grades):
    groups = defaultdict(list)
    for r in offers:
        groups[(r['season'],r['week'],r['game'],r['person'],r['category'])].append(r)
    reasons = Counter()
    known = []
    for (season,week,game,person,category),rows in sorted(groups.items()):
        state = {grade_eligible(grades[r['case_id']]) for r in rows}
        if state == {False}:
            reasons['outside_known_offensive_population'] += 1
            continue
        signatures = set()
        thresholds = set()
        for r in rows:
            g = grades[r['case_id']]
            signatures.add((frac(r['literal_provider']),frac(g['actual']),r['team'],r['role'],frac(r['target_expected_snaps'])))
            thresholds.add(frac(r['line']))
        if len(signatures)!=1 or len(state)!=1 or len({r['opponent'] for r in rows})!=1:
            reasons['conflicting_group'] += 1
            continue
        raw,actual,team,role,snaps = signatures.pop()
        if raw is None or not team or not role:
            reasons['missing_donor_evidence'] += 1
            continue
        if any(t==actual for t in thresholds):
            raise ValueError('unexpected half-point push')
        prev = F(sum(actual>t for t in thresholds),len(thresholds))
        known.append(Donor(season,week,game,person,category,role,team,raw,actual,snaps,prev))
        reasons['accepted'] += 1
    return known,reasons


def freeze(offer_path, mixtures, out):
    registration = json.loads(REGISTRATION.read_text())
    for name,path in zip(('retained/windows/offer-index.ndjson.gz','mixtures/forecasts.ndjson.gz','mixtures/exact-scores.ndjson.gz','mixtures/grade-join.ndjson.gz'),
                         (offer_path,*(mixtures/n for n in ('forecasts.ndjson.gz','exact-scores.ndjson.gz','grade-join.ndjson.gz')))):
        if digest(path) != registration['inputs'][name]:
            raise ValueError('unregistered input '+name)
    offers = list(eligible_offers(offer_path))
    ids = {r['case_id'] for r in offers}
    controls = read_controls(mixtures,ids)
    grades = {}
    for row in gz_records(mixtures/'grade-join.ndjson.gz'):
        if row['case_id'] in grades:
            raise ValueError('duplicate grade')
        grades[row['case_id']] = row
    if ids != set(grades):
        raise ValueError('grade and offer identities differ')
    history = defaultdict(list)
    blocks = defaultdict(list)
    for row in offers:
        blocks[row['season'],row['week']].append(row)
    records, donors, diagnostics, stats = [], [], [], []
    for (season,week),rows in sorted(blocks.items()):
        banks = {c:ResidualBank(history[season,c]) for c in sorted({r['category'] for r in rows})}
        for cat,bank in banks.items():
            if bank.errors:
                errors = bank.errors
                diagnostics.append(dict(season=season,week=week,category=cat,player_games=len(errors),games=bank.games,
                                        error_mean=float(bank.mean),error_median=float(bank.median),error_sd=pstdev(map(float,errors)),
                                        error_q10=float(errors[(len(errors)-1)//10]),error_q90=float(errors[(len(errors)-1)*9//10])))
        for row in sorted(rows,key=lambda r:r['case_id']):
            cid = row['case_id']
            old = controls[cid]
            raw = frac(row['literal_provider'])
            line = frac(row['line'])
            if raw is not None and 'saved-raw' in old and raw != old['saved-raw'][1]:
                raise ValueError('literal provider mismatch')
            laws,support = banks[row['category']].forecast(season=season,week=week,person=row['person'],role=row['role'],
                  raw=raw,line=line,snaps=frac(row['target_expected_snaps']),p075=old.get('all-p075',(None,None))[0])
            laws[NEUTRAL] = (F(1,2),None)
            laws.update(old)
            encoded_laws = {
                m: [p.numerator if p is not None else None, p.denominator if p is not None else None,
                    packed(v) if v is not None else None]
                for m, (p, v) in laws.items()
            }
            records.append(dict(
                case_id=cid, season=season, week=week, category=row['category'], role=row['role'],
                game=row['game'], person=row['person'], line=row['line'], scaled_gap=row['scaled_gap'],
                source_revision=row['source_revision'],
                common78=all(m in old for m in ('all-p100', 'all-p000', 'saved-raw')),
                laws=encoded_laws, **support,
            ))
        # Every issue for this NFL week is complete before the first grade enters history.
        current,reasons = resolve_donors(rows,grades)
        stats.append(dict(season=season,week=week,counts=dict(reasons)))
        for donor in current:
            history[season,donor.category].append(donor)
        donors.extend(current)
    put(out/'residual-forecasts.ndjson.gz',records,immutable=True)
    put(out/'residual-donors.ndjson.gz',map(donor_record,donors),immutable=True)
    metadata = dict(registration_sha256=digest(REGISTRATION),source_hashes=registration['inputs'],inputs=len(offers),donors=len(donors),weeks=stats,error_distributions=diagnostics)
    (out/'residual-freeze.json').write_bytes(encode(metadata))
    return metadata


if __name__ == '__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('operation',choices=['freeze'])
    ap.add_argument('--offers',type=Path,required=True)
    ap.add_argument('--mixtures',type=Path,required=True)
    ap.add_argument('--out',type=Path,required=True)
    args=ap.parse_args()
    r=freeze(args.offers,args.mixtures,args.out)
    print(json.dumps({k:r[k] for k in ('inputs','donors','weeks')},sort_keys=True))
