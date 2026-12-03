"""Recover retrospective identity and component evidence at exact source revisions."""
from collections import Counter, defaultdict
import json
import math
from .environment_io import obtain, REGISTRY, rows
from .peer_identity import IDENTITIES, STATS, present, team
from .reproduce_inputs import ROOT

LOCK = ROOT / 'registry/repair-inputs.json'
FIELDS = {k:v[0] for k,v in STATS.items() if len(v)==1}
FIELDS.update(rec_tgt='targets', rec_td='receiving_tds', rush_td='rushing_tds')
# GSIS individual-play credit IDs defined in the locked nflfastR calculation.
CREDIT_CODES = {
    'pass_att':(14,15,16,19),'pass_cmp':(15,16),'pass_yd':(15,16),'pass_td':(16,),
    'pass_int':(19,),'rush_att':(10,11),'rush_yd':(10,11,12,13),'rush_td':(11,13),
    'rec':(21,22),'rec_yd':(21,22,23,24),'rec_td':(22,24),'rec_tgt':(115,),
}
YARD_FIELDS = {'rec_yd','pass_yd','rush_yd'}
def unique(values):
    ids = {str(v) for v in values if present(v)}
    return next(iter(ids)) if len(ids)==1 else None


def to_int(value):
    if value is None or str(value) in ('','NA','nan'):
        return None
    n = float(value)
    return int(n) if math.isfinite(n) and n == int(n) else None


def gsis_binding(sleeper, live, rosters, dynasty, roth, board_espn, nfl_players):
    """Prefer agreement of explicit native-provider IDs and keep conflicting secondary paths."""
    direct = {r['gsis_id'] for r in rosters.get(sleeper,[]) if present(r['gsis_id'])}
    dp = {r['gsis_id'] for r in dynasty.get(sleeper,[]) if present(r['gsis_id'])}
    bio = live.get(sleeper,{})
    if not direct and present(bio.get('rotowire_id')):
        # RotoWire linkage needs a corroborating DOB; current team is never used as historical identity.
        direct = {r['gsis_id'] for r in roth.get(str(bio['rotowire_id']),[]) if present(r['gsis_id'])
                  and present(bio.get('birth_date')) and r.get('birth_date')==bio['birth_date']}
        source = 'Sleeper/RotoWire plus roster DOB'
    else:
        source = 'Season roster/Sleeper'
    rid = unique(direct)
    via_board = nfl_players.get(str(board_espn.get(sleeper)),set())
    if len(direct|dp)>1 or (len(via_board)>1 and not (rid and dp=={rid})):
        return None,'Conflicting direct IDs'
    native = unique(direct|dp)
    if native and via_board and native not in via_board:
        if rid and dp=={rid}:
            return rid,'Roster and dynasty agree, historical ESPN alias contradicted'
        return None,'Contradictory board ESPN ID'
    if native and rid:
        return native,source
    if native:
        return native,'DynastyProcess/Sleeper'
    return unique(via_board),'Board ESPN to GSIS' if unique(via_board) else 'Unresolved'


class Evidence:
    def __init__(self, env, peer, cache, board, fetch=False):
        self.env = env
        self.cache = cache
        self.specs = json.loads(LOCK.read_bytes())['inputs']
        other = json.loads((ROOT/'registry/repair-ticket-inputs.json').read_bytes())['inputs']
        if self.specs.keys() & other.keys():
            raise ValueError('Duplicate source names across repair locks')
        self.specs.update(other)
        for name, spec in self.specs.items():
            obtain(cache/name,spec,fetch)
        self.env_lock = json.loads(REGISTRY.read_bytes())
        self.live = json.loads((cache/'sleeper-players.json').read_bytes())
        roster = list(rows((cache/'roster_2026.csv.gz').read_bytes(),True))
        self.by_roster, self.by_gsis, self.roth, self.dp = (defaultdict(list) for _ in range(4))
        for row in roster:
            self.by_roster[row['sleeper_id']].append(row)
            self.by_gsis[row['gsis_id']].append(row)
            self.roth[row['rotowire_id']].append(row)
        for row in rows(obtain(peer/'playerids.csv',IDENTITIES['playerids.csv'],False)):
            self.dp[row['sleeper_id']].append(row)
        self.nfl_players = defaultdict(set)
        for row in rows(obtain(peer/'players.csv.gz',IDENTITIES['players.csv.gz'],False),True):
            if present(row['espn_id']) and present(row['gsis_id']):
                self.nfl_players[row['espn_id']].add(row['gsis_id'])
        self.board_espn = {str(p['id']):p.get('espn_id') for p in board['players']}
        self.bindings = {}
        self.snaps = defaultdict(list)
        for r in rows((cache/'snap_counts_2026.csv.gz').read_bytes(),True):
            if r['game_type']=='REG':
                self.snaps[(r['game_id'],r['pfr_player_id'],team(r['team']),team(r['opponent']))].append(r)
        self.schedule = defaultdict(list)
        sched = self.env_lock['schedule_blobs']['checkpoint']
        for r in rows(obtain(env/(sched['git_blob']+'.csv'),sched,False)):
            if r['season']=='2026' and r['game_type']=='REG':
                self.schedule[(int(r['week']),str(r['espn']))].append(r)
        self.box = {}
        for r in self.stat_rows(2026):
            if r['season_type']=='REG' and present(r['player_id']):
                key = (r['game_id'],r['player_id'],team(r['team']),team(r['opponent_team']))
                if key in self.box:
                    raise ValueError('Ambiguous player-game box')
                self.box[key] = r

    def stat_rows(self,year):
        name = f'stats_player_week_{year}.csv.gz'
        return rows(obtain(self.env/name,self.env_lock['releases'][name],False),True)

    def binding(self,sleeper):
        if sleeper not in self.bindings:
            self.bindings[sleeper] = gsis_binding(sleeper,self.live,self.by_roster,self.dp,self.roth,
                                                  self.board_espn,self.nfl_players)
        return self.bindings[sleeper]

    def event(self,obs):
        sr = self.schedule[(obs.week,obs.event)]
        if len(sr)!=1 or {team(obs.team),team(obs.opponent)} != {team(sr[0]['home_team']),team(sr[0]['away_team'])}:
            return None
        return sr[0]

    def player_snap(self,game,gsis,own,opponent):
        pfr = unique(r['pfr_id'] for r in self.by_gsis[gsis])
        cand = self.snaps.get((game,pfr,team(own),team(opponent)),[])
        return to_int(cand[0]['offense_snaps']) if len(cand)==1 else None


def credits_for_position(group):
    """Use explicit GSIS yard/occurrence credit codes, not fantasy output."""
    counted = Counter()
    for code,yards in group:
        for field,codes in CREDIT_CODES.items():
            if code in codes:
                counted[field] += yards if field in YARD_FIELDS else 1
    return counted


def rds_file(path):
    try:
        import pyreadr
    except ImportError as exc:
        raise RuntimeError('Direct GSIS play-credit replay requires pyreadr==0.5.4 with pandas') from exc
    return pyreadr.read_r(str(path))[None]


def play_evidence(evidence):
    """Verify the null-ID weekly aggregates and derive event-bound 2026 person credits."""
    pbp = list(rows((evidence.cache/'play_by_play_2026.csv.gz').read_bytes(),True))
    plays = {(r['game_id'],to_int(r['play_id'])) for r in pbp if r['season_type']=='REG' and to_int(r['play_id']) is not None}
    person_credits = defaultdict(list)
    contexts = []
    for season in range(2017,2027):
        d = rds_file(evidence.cache/f'play_stats_{season}.rds')
        nulls = d[d.gsis_player_id.isna()]
        named_weekly = [r for r in evidence.stat_rows(season) if r['season_type']=='REG' and not r['player_id']]
        for row in named_weekly:
            week = int(row['week'])
            n = nulls[nulls.week==week]
            penalties = n[n.stat_id==93]
            # Releases can contain postseason week numbers distinct from regular weeks.
            games = {g for g in n.game_id.unique() if isinstance(g,str)}
            if season==2026:
                n = n[[ (r.game_id,int(r.play_id)) in plays for r in n.itertuples(index=False)]]
                penalties = n[n.stat_id==93]
                games = set(n.game_id.unique())
            contexts.append(dict(season=season,week=week,source_game_label=row['game_id'],
                has_display_name=bool(row['player_display_name']),has_short_name=bool(row['player_name']),
                named_id=row['player_id'] or None,distinct_source_games=len(games),
                penalty_credit_games=penalties.game_id.nunique(),penalty_credits=len(penalties),
                penalty_count_matches=int(row['penalties'])==len(penalties),
                penalty_yards_match=int(row['penalty_yards'])==int(penalties.yards.sum()),
                target_category_nonzero=any(to_int(row[field]) not in (None,0) for field in FIELDS.values())))
        if season==2026:
            for r in d[d.gsis_player_id.notna()].itertuples(index=False):
                if (r.game_id,int(r.play_id)) in plays and present(r.team_abbr):
                    person_credits[(r.game_id,r.gsis_player_id,team(r.team_abbr))].append((r.stat_id,r.yards))
    return {k:credits_for_position(v) for k,v in person_credits.items()}, contexts
