PRAGMA foreign_keys = ON;
PRAGMA recursive_triggers = ON;
CREATE TABLE IF NOT EXISTS schema_version(version INTEGER PRIMARY KEY CHECK(version=1));
INSERT OR IGNORE INTO schema_version VALUES (1);
-- A revision identifies immutable bytes. NULL clocks always mean unknown.
CREATE TABLE IF NOT EXISTS source_file(
    id INTEGER PRIMARY KEY, repository TEXT NOT NULL, revision TEXT NOT NULL, path TEXT NOT NULL,
    blob TEXT NOT NULL, sha256 TEXT NOT NULL, bytes INTEGER NOT NULL,
    UNIQUE(repository,revision,path));
CREATE TABLE IF NOT EXISTS evidence_clock(
    id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL REFERENCES source_file, locator TEXT NOT NULL,
    scope TEXT NOT NULL, event_time TEXT, observed_at TEXT, source_updated_at TEXT, available_at TEXT,
    collected_at TEXT, cutoff TEXT, issued_at TEXT, persisted_at TEXT,
    UNIQUE(source_id,locator,scope));
CREATE TABLE IF NOT EXISTS team(team_id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS franchise_map(provider TEXT, code TEXT, season INTEGER, team_id TEXT NOT NULL REFERENCES team,
    PRIMARY KEY(provider,code,season));
CREATE TABLE IF NOT EXISTS player(player_id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS player_identity(provider TEXT, provider_id TEXT, player_id TEXT NOT NULL REFERENCES player,
    evidence_id INTEGER NOT NULL REFERENCES evidence_clock, PRIMARY KEY(provider,provider_id,evidence_id));
CREATE TABLE IF NOT EXISTS event(event_id TEXT PRIMARY KEY, provider TEXT NOT NULL, provider_event_id TEXT NOT NULL,
    UNIQUE(provider,provider_event_id));
CREATE TABLE IF NOT EXISTS stadium(stadium_id TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS schedule(
    event_id TEXT NOT NULL REFERENCES event, season INTEGER NOT NULL, week INTEGER NOT NULL,
    home TEXT NOT NULL REFERENCES team, away TEXT NOT NULL REFERENCES team, kickoff TEXT, stadium_id TEXT REFERENCES stadium,
    home_score REAL, away_score REAL, state TEXT, evidence_id INTEGER PRIMARY KEY REFERENCES evidence_clock, CHECK(home<>away));
CREATE TABLE IF NOT EXISTS membership(
    event_id TEXT NOT NULL REFERENCES event, player_id TEXT NOT NULL REFERENCES player,
    team TEXT NOT NULL REFERENCES team, opponent TEXT NOT NULL REFERENCES team, position TEXT, display_name TEXT,
    evidence_id INTEGER PRIMARY KEY REFERENCES evidence_clock, CHECK(team<>opponent));
CREATE TABLE IF NOT EXISTS category(category_id TEXT PRIMARY KEY, label TEXT NOT NULL, kind TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS model(model_id TEXT PRIMARY KEY, owner TEXT NOT NULL, product TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS experiment(experiment_id TEXT PRIMARY KEY, specification TEXT NOT NULL, state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS participation(
    subject INTEGER PRIMARY KEY REFERENCES membership(evidence_id), state TEXT NOT NULL,
    offensive_snaps REAL, team_snaps REAL, routes REAL, carries REAL, targets REAL, pass_attempts REAL,
    exit_state TEXT NOT NULL DEFAULT 'UNKNOWN');
CREATE TABLE IF NOT EXISTS actual(
    subject INTEGER NOT NULL REFERENCES membership(evidence_id), category_id TEXT NOT NULL REFERENCES category,
    value REAL, state TEXT NOT NULL, PRIMARY KEY(subject,category_id),
    CHECK((state='NATIVE_KNOWN')=(value IS NOT NULL)));
CREATE TABLE IF NOT EXISTS forecast(
    subject INTEGER NOT NULL REFERENCES membership(evidence_id), category_id TEXT NOT NULL REFERENCES category,
    model_id TEXT NOT NULL REFERENCES model, base_type TEXT, base REAL, point REAL NOT NULL,
    source_factor REAL, factor_binding TEXT, origin TEXT NOT NULL, PRIMARY KEY(subject,category_id,model_id));
CREATE TABLE IF NOT EXISTS player_factor(
    subject INTEGER NOT NULL REFERENCES membership(evidence_id), category_id TEXT NOT NULL REFERENCES category,
    model_id TEXT NOT NULL REFERENCES model, value REAL, peer_rows INTEGER, binding TEXT,
    qualification TEXT NOT NULL, PRIMARY KEY(subject,category_id,model_id));
CREATE TABLE IF NOT EXISTS retrospective(
    evidence_id INTEGER REFERENCES evidence_clock, subject INTEGER REFERENCES membership(evidence_id),
    category_id TEXT REFERENCES category, model_id TEXT REFERENCES model, calculation TEXT, value REAL,
    PRIMARY KEY(evidence_id,subject,category_id,model_id,calculation));
CREATE TABLE IF NOT EXISTS offer(
    offer_id INTEGER PRIMARY KEY, subject INTEGER NOT NULL REFERENCES membership(evidence_id), category_id TEXT NOT NULL REFERENCES category,
    book TEXT NOT NULL, line TEXT NOT NULL, period TEXT NOT NULL, settlement TEXT NOT NULL,
    price_over REAL, price_under REAL, price_format TEXT, quote_time TEXT,
    UNIQUE(subject,category_id,book,line,period,settlement));
CREATE TABLE IF NOT EXISTS offer_observation(
    offer_id INTEGER NOT NULL REFERENCES offer, source_locator TEXT NOT NULL,
    PRIMARY KEY(offer_id,source_locator));
CREATE TABLE IF NOT EXISTS offer_probability(
    offer_id INTEGER REFERENCES offer, model_id TEXT REFERENCES model, calibration TEXT NOT NULL,
    p_over REAL, p_under REAL, p_push REAL, p_action REAL, appearance REAL, uncertainty TEXT,
    evidence_id INTEGER REFERENCES evidence_clock, PRIMARY KEY(offer_id,model_id,evidence_id),
    CHECK(p_action IS NULL OR p_action BETWEEN 0 AND 1), CHECK(appearance IS NULL OR appearance BETWEEN 0 AND 1),
    CHECK((p_over IS NULL AND p_under IS NULL AND p_push IS NULL) OR
        (p_over IS NOT NULL AND p_under IS NOT NULL AND p_push IS NOT NULL AND p_over BETWEEN 0 AND 1
         AND p_under BETWEEN 0 AND 1 AND p_push BETWEEN 0 AND 1 AND abs(p_over+p_under+p_push-1)<1e-9)));
CREATE TABLE IF NOT EXISTS settlement(
    offer_id INTEGER REFERENCES offer, evidence_id INTEGER REFERENCES evidence_clock,
    disposition TEXT NOT NULL CHECK(disposition IN ('OVER','UNDER','PUSH','VOID','DNP','UNKNOWN')),
    rules_version TEXT NOT NULL, PRIMARY KEY(offer_id,evidence_id,rules_version));
CREATE TABLE IF NOT EXISTS injury(
    subject INTEGER NOT NULL REFERENCES membership(evidence_id), report_time TEXT, reported_status TEXT,
    board_flag TEXT, practice TEXT, role_relationship TEXT, PRIMARY KEY(subject));
CREATE TABLE IF NOT EXISTS personnel(
    event_id TEXT REFERENCES event, team_id TEXT REFERENCES team, unit TEXT, alignment TEXT, measure TEXT,
    value REAL, evidence_id INTEGER REFERENCES evidence_clock, PRIMARY KEY(event_id,team_id,unit,alignment,measure,evidence_id));
CREATE TABLE IF NOT EXISTS stadium_conditions(
    stadium_id TEXT REFERENCES stadium, event_id TEXT REFERENCES event, latitude REAL, longitude REAL, surface TEXT,
    design TEXT, roof_state TEXT, field_exposure TEXT, evidence_id INTEGER PRIMARY KEY REFERENCES evidence_clock);
CREATE TABLE IF NOT EXISTS weather(
    event_id TEXT REFERENCES event, kind TEXT CHECK(kind IN ('FORECAST','OBSERVATION')), valid_from TEXT, valid_to TEXT,
    variable TEXT, value REAL, units TEXT, evidence_id INTEGER REFERENCES evidence_clock, PRIMARY KEY(event_id,kind,valid_from,variable,evidence_id));
CREATE TABLE IF NOT EXISTS feature(
    subject INTEGER REFERENCES membership(evidence_id), name TEXT, value REAL, unit TEXT, status TEXT,
    model_id TEXT REFERENCES model, evidence_id INTEGER REFERENCES evidence_clock, PRIMARY KEY(subject,name,model_id,evidence_id));
CREATE TABLE IF NOT EXISTS team_stat(
    team_id TEXT REFERENCES team, season INTEGER, week INTEGER, category_id TEXT REFERENCES category,
    position TEXT, basis TEXT CHECK(basis IN ('RAW_TOTAL','PER_OPPORTUNITY','SCHEDULE_ADJUSTED','CONTEXT_ADJUSTED')),
    numerator REAL, denominator REAL, estimate REAL, evidence_id INTEGER REFERENCES evidence_clock,
    PRIMARY KEY(team_id,season,week,category_id,position,basis,evidence_id));
CREATE TABLE IF NOT EXISTS raw_team_production(
    evidence_id INTEGER PRIMARY KEY REFERENCES evidence_clock, team_id TEXT REFERENCES team,
    season INTEGER NOT NULL, week INTEGER NOT NULL, category_id TEXT REFERENCES category,
    position TEXT NOT NULL, appearances INTEGER NOT NULL, known_outcomes INTEGER NOT NULL, allowed_mean REAL);
CREATE TABLE IF NOT EXISTS quality_finding(
    source_id INTEGER REFERENCES source_file, locator TEXT, reason TEXT, PRIMARY KEY(source_id,locator,reason));
CREATE INDEX IF NOT EXISTS schedule_week ON schedule(season,week,event_id);
CREATE INDEX IF NOT EXISTS player_history ON membership(player_id,event_id);
CREATE INDEX IF NOT EXISTS team_history ON membership(team,event_id);
