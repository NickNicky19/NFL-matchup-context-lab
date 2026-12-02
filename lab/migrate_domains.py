"""Private relational projections. Null clocks stay null until independently evidenced."""


DOMAIN_SQL = """
CREATE VIEW checkpoint_forecast AS
SELECT json_extract(a.key_json,'$[0]') season,json_extract(a.key_json,'$[1]') week,
       json_extract(a.key_json,'$[2]') event_id,json_extract(a.key_json,'$[3]') player_id,
       json_extract(a.key_json,'$[4]') category,a.model model_id,a.source_revision board_blob,
       a.origin issue_utc,json_extract(a.values_json,'$.base') point_base,
       json_extract(a.values_json,'$.factor') classic_factor,json_extract(a.values_json,'$.forecast') point_forecast,
       json_extract(a.values_json,'$.base_type') base_type,json_extract(a.values_json,'$.team') team,
       json_extract(a.values_json,'$.opponent') opponent,json_extract(a.values_json,'$.position') position,
       s.book mirror,a.sheet_id,a.row_number,r.disposition
FROM source_assertion a JOIN sheet s ON a.sheet_id=s.id LEFT JOIN reconciliation r USING(cohort,key_json)
WHERE a.cohort='current_classic';

CREATE VIEW checkpoint_player_factor AS
SELECT json_extract(a.key_json,'$[0]') season,json_extract(a.key_json,'$[1]') week,
       json_extract(a.key_json,'$[2]') event_id,json_extract(a.key_json,'$[3]') player_id,
       json_extract(a.key_json,'$[4]') category,a.model method_id,a.source_revision input_blob,
       CASE WHEN a.cohort='current_rate' THEN json_extract(a.key_json,'$[6]') END reference_board_issue_utc,
       a.origin factor_issue_utc,json_extract(a.values_json,'$.factor') factor,
       json_extract(a.values_json,'$.forecast') research_point,json_extract(a.values_json,'$.peer_games') peer_games,
       json_extract(a.values_json,'$.target_history') target_prior_games,
       CASE WHEN a.cohort='historical_rate' AND s.book='primary' AND w.sha256=
         'e598632477f258ab70066d93a80a8fe354f4209da033424cef69db9c620b60f8'
         THEN 'SAME_WEEK_PEER_OUTCOMES_EXCLUDE_FROM_EVALUATION'
         ELSE 'RESEARCH_ONLY_PREGAME_AVAILABILITY_UNAUTHENTICATED' END chronology_state,
       a.cohort,s.book mirror,a.sheet_id,a.row_number
FROM source_assertion a JOIN sheet s ON a.sheet_id=s.id JOIN workbook w ON w.role=s.book
WHERE a.cohort IN ('historical_rate','current_rate');

CREATE VIEW checkpoint_native_stat AS
SELECT json_extract(a.key_json,'$[0]') season,json_extract(a.key_json,'$[1]') week,
       json_extract(a.key_json,'$[2]') event_id,json_extract(a.key_json,'$[3]') player_id,
       json_extract(a.key_json,'$[4]') category,a.source_revision weekly_blob,
       json_extract(a.values_json,'$.actual') actual,s.book mirror,a.sheet_id,a.row_number,r.disposition
FROM source_assertion a JOIN sheet s ON a.sheet_id=s.id LEFT JOIN reconciliation r USING(cohort,key_json)
WHERE a.cohort='historical_native';

CREATE VIEW checkpoint_offer AS
SELECT "Season" season,"Week" week,"Game ID" event_id,"Player ID" player_id,"Category" category,
       "Book code" book,"Period" period,"Exact line" threshold,"Reported over price" over_price,
       "Reported under price" under_price,"Board time UTC" board_issue_utc,"Forecast cutoff UTC" forecast_cutoff_utc,
       NULL quote_time_utc,NULL venue_rules_revision,"Offer availability" offer_availability,
       "Reference model" reference_model,"Reference point" point,"P(over | action)" p_over_on_action,
       "P(under | action)" p_under_on_action,"P(push | action)" p_push_on_action,
       "P(action/available)" p_action,"Calibration status" calibration_status,"Probability model ID" probability_model,
       "Probability availability" probability_availability,_sheet_id sheet_id,_row row_number
FROM wb_primary_offer_probabilities;

CREATE VIEW checkpoint_player_game AS
SELECT "Week" week,CAST(CAST("Game ID" AS INTEGER) AS TEXT) event_id,
       CAST(CAST("Player ID" AS INTEGER) AS TEXT) player_id,
       "Position" position,"Team" team,"Opponent" opponent,"Participation state" participation_state,
       "Off snaps" offensive_snaps,"Team snaps" team_snaps,"Pass attempts" pass_attempts,
       "Rush attempts" carries,"Targets" targets,"Receptions" receptions,"Weekly source blob" weekly_blob,
       "Identity state" identity_state,_sheet_id sheet_id,_row row_number
FROM wb_secondary_player_game_history;
"""


def summarize(db):
    db.executescript(DOMAIN_SQL)
    def records(sql):
        return [dict(row) for row in db.execute(sql)]
    return dict(
        player_games=records('SELECT participation_state,identity_state,COUNT(*) records '
                             'FROM checkpoint_player_game GROUP BY 1,2 ORDER BY 1,2'),
        provider_panel=records('SELECT "Literal-pair state" state,COUNT(*) records '
                               'FROM wb_secondary_reviewed_provider GROUP BY 1 ORDER BY 1'),
        offers=records('SELECT book,COUNT(*) offers,COUNT(over_price) with_over_price,COUNT(under_price) with_under_price,'
                       'COUNT(p_over_on_action) with_over_probability,COUNT(p_push_on_action) with_push_probability,'
                       'COUNT(p_action) with_action_probability FROM checkpoint_offer GROUP BY 1 ORDER BY 1'),
        repeated_offer_identities=records('SELECT COUNT(*) groups_count,COALESCE(SUM(n-1),0) excess_rows FROM ('
            'SELECT COUNT(*) n FROM checkpoint_offer GROUP BY season,week,event_id,player_id,category,book,period,'
            'threshold,board_issue_utc,forecast_cutoff_utc HAVING n>1)')[0],
        archive_by_week=records('SELECT CAST("Week" AS INTEGER) week,COUNT(*) records,'
                                'COUNT("Exact base (where retained)") with_base FROM wb_secondary_saved_factors '
                                'GROUP BY 1 ORDER BY 1'),
        injury_report_states=records('SELECT COUNT(*) records,COUNT("Source report status") reported_status,'
                                     'COUNT("Board injury status") board_flag,COUNT("Source report timestamp") '
                                     'report_time FROM wb_primary_injury_feed')[0],
        matched_game_coverage=records('SELECT "Exact event linkage" linkage,COUNT(*) records,'
                                      'COUNT("Away points") with_away_score,COUNT("Kickoff UTC (Website)") with_kickoff_utc,'
                                      'COUNT(CASE WHEN "Observed temperature F" IS NOT NULL AND "Observed wind mph" '
                                      'IS NOT NULL THEN 1 END) with_temperature_and_wind FROM wb_primary_game_context '
                                      'GROUP BY 1 ORDER BY 1'),
        formula_cache_type=records('SELECT value_type,cache_present,COUNT(*) cells FROM formula_cell GROUP BY 1,2 ORDER BY 1,2')
    )
