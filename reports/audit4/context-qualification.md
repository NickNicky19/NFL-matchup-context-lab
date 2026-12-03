# Player-specific source qualification and lineup continuity

Exact player, team and game joins recovered 361 weekly NFL Next Gen Stats passing-time measurements, 1,380 matched rusher-games with the same positive carry count in both sources, and 1,486 defender-games shared by named QB-hit credits and PFR pressure statistics. The registered study found smaller raw passing-yard errors in its high-turnover offensive-line group. The comparison covers 16 high-turnover cases and 178 low-turnover cases on seven previously exposed weeks. The Lab has issued no forecast using these findings. [Results](context-qualification.json) · [Frozen registration](context-qualification-registration.json)

## Individual source fields

The completed 2026 W1–12 database contains 179 games and 4,209 independently reconciled offensive skill player-games. The audit keys comparisons by regular-season event, GSIS player and the franchise at that event. It also checks the opposing franchise and the exact provider source row. A provider’s eligibility filter can omit players. A defender with a named hit absent from a separate weekly file stays unresolved. The machine receipt records the union, left-only, right-only, known numeric, reported zero, positive and negative counts for each field. It includes all three PFR source classes and the published release clocks. [Input hashes](context-qualification-inputs.json) · [Source release clocks and fields](../../registry/external-inputs.json)

| Field or contract | Reference population | Exact in reference | Additional source identities | What is measured |
| --- | ---: | ---: | ---: | --- |
| Weekly NGS average time to throw | 412 positive passing-attempt player-games | 361 | 0 | Provider-eligible passer’s game mean in seconds. All 361 attempt counts agree, across 179 games. No same-game pregame observation exists. |
| PFR rushing yards before and after contact | 1,386 positive-carry skill player-games | 1,380 | 52 | Both totals are known with 1,380 identical positive carry denominators. The retained source has 376 explicit after-contact yardage zeroes among 1,432 bound rows. Two additional raw records lacked an exact ID. |
| Individual PFR defender pressures, hits, hurries and blitzes | 6,975 defender-games with positive defensive snaps | 4,978 | 39 | 5,017 bound PFR rows in 178 games. Of 7,014 union identities, 3,027 have an explicit zero pressure count and 1,997 lack a numeric PFR pressure count. |
| PFR passer times pressured | 412 positive passing-attempt player-games | 410 | 6 | 416 observed source records in 178 games. PFR’s denominator and its attribution of hits and hurries remain provider-specific. |

The PFR passing, rushing and defensive files lack W12 Carolina at Tampa Bay. PBP separately identifies 2,015 qualifying QB-hit plays and at least one named defender on each. There are 1,519 distinct defender-game identities and 380 named passer-games on hit plays. Of the defender-games, 1,486 link to a known PFR pressure count, including 1,478 with a positive count. Exact PBP named-hit counts equal PFR’s individual hit count on only 667 of those 1,486. Their common football origin does not make the definitions interchangeable. None of the inspected fields assigns each pressure to a specific offensive blocker. No raw tracking or PFR player responses are redistributed here. [PFR releases](https://github.com/nflverse/nflverse-data/releases/tag/pfr_advstats) · [NGS releases](https://github.com/nflverse/nflverse-data/releases/tag/nextgen_stats)

## Offensive line, injury and availability clocks

The latest source-loaded depth snapshot for each team before the DST-safe Wednesday 08:30 Central cutoff supplies first-rank line slots in the source’s `3WR 1TE` offensive formation. Rank belongs to a specific slot and provider snapshot. Current-vintage reconstruction finds 1,790 identified first-rank lineman-game entries in W1–12. Later game evidence gives 1,645 positive offensive snap counts, 25 explicit zero offensive snap counts and 120 with no snap record. The injury feed reports 415 of those first-rank lineman-games, including 91 later-listed Out. Its 2025 and 2026 weekly files lack row-level update times, and neither season has authenticated first-public timestamps in the retained file. All 5,954 legacy 2024 reports have source-update times. The original as-of availability count from that historical file is also zero. [B’s existing depth-snapshot qualification](https://github.com/NickNicky19/NFL-forecasting-V2/tree/1319f60e62a23e97c3ffb9737f0a5dcd18b82ea2/reports/next-generation-information-research-01/B/source-qualification)

For 326 team-games with a previous game, the prior top-five snap groups contribute 1,630 lineman-game records. In the next game, 1,527 have positive offensive snaps, 34 show a confirmed offensive-snap zero and 69 have no snap row. Of those 69, 49 have a later weekly injury/practice report and 39 are explicitly designated Out. Thirty-four offensive-snap zeroes cannot establish 34 DNPs, and the 69 absent records cannot establish 69 injuries. The Week 13 source-loaded snapshot covers 140 first-rank lineman-games for 28 teams. Its final target-game snaps and original pregame injury clocks are unavailable at this checkpoint. No numerical injury adjustment is admitted.

## Participation and receiver routes

A 2025 regular-season PBP-to-FTN join finds all 19,734 eligible dropbacks in 272 games. The scope requires a credited QB dropback and a run/pass play type, and excludes two-point plays. Of 16,609 named receiver targets, 16,590 receivers appear on the recorded offensive lineup, and 16,483 also have one charted play route. 17,291 plays have a named on-field passer and a numerical play-level time to throw. There are 6,074 man and 13,643 zone labels. The remaining 17 qualifying dropbacks lack either label. Play-level target route and a list of participants cannot determine everyone’s routes run, slot versus outside alignment or defender assignment. Qualified individual yards-per-route-run denominators remain zero. FTN Data via nflverse is credited under CC BY-SA 4.0. [FTN participation contract](https://nflreadr.nflverse.com/reference/load_participation.html)

The equivalent completed 2026 PBP scope contains 13,161 dropbacks and 11,173 named receiver targets. The inspected release catalog supplied no full 2026 participation product. Its in-season FTN chart and NFL NGS weekly averages remain available under different contracts. There are zero directly joined 2026 man/zone, player routes, all-route YPRR or assigned-coverage observations from that unreleased participation product. [Release readback](../audit3/source-readback.json)

## Roof-state evidence at three origins

The targeted venue comparison covers every November Colts game played in a retractable venue through W12. All four NFL game summaries identify a game-specific physical roof state. The December 1 historical article revision independently reproduces those four states. The registered Wednesday article revisions and the last publicly dated article revision before each scheduled kickoff contain zero explicit roof-state reports for these four games. Two separately recovered local press reports attributed a planned roof position to the club and list publication times on the Saturday before kickoff. Both are later than Wednesday. Historical Lab possession and independent preservation of the exact press HTML before game start remain unestablished. The receipt includes the original public URLs, revision IDs, collection clocks and checksums. The article bodies and NFL gamebooks are excluded from public redistribution. [Roof source and clock receipts](context-qualification-roof-sources.json) · [Wikipedia revision and attribution](https://en.wikipedia.org/w/index.php?title=2026_Indianapolis_Colts_season&oldid=1389080599)

| Game | Game-specific roof | Separately dated pregame plan |
| --- | --- | --- |
| W9 Dallas at Indianapolis | Open | Open, publisher timestamp November 7 at 23:08 UTC. [Game summary](https://static.www.nfl.com/gamecenter/ab38123a-4feb-11f1-abca-2c54536568a9.pdf) · [Pregame report](https://sports.yahoo.com/articles/lucas-oil-stadium-roof-open-230809922.html) |
| W10 Miami at Indianapolis | Closed | Closed, publisher timestamp November 14 at 17:23 UTC. [Game summary](https://static.www.nfl.com/image/upload/v1794829723/gamecenter/ab789365-4feb-11f1-abca-2c54536568a9.pdf) · [Pregame report](https://www.aol.com/articles/lucas-oil-stadium-roof-open-172335000.html) |
| W11 Indianapolis at Houston | Open | No qualifying accessible original press record retained. [Game summary](https://static.www.nfl.com/image/upload/v1795147937/gamecenter/ab997d97-4feb-11f1-abca-2c54536568a9.pdf) |
| W12 New York Giants at Indianapolis | Closed | No qualifying original announcement retained. [Game summary](https://static.www.nfl.com/image/upload/v1796039330/gamecenter/abdfccbb-4feb-11f1-abca-2c54536568a9.pdf) |

These observations describe the reported game-day roof position. No source in this comparison measures on-field wind, confirms an unchanging position throughout the game or authenticates a Wednesday NFL forecast feature. No change was made to a frozen forecast or its original weather input.

## Registered QB error comparison

The predictor-free analysis uses exactly the team’s two most recent games before its Wednesday cutoff. Each earlier game contributes the five identified offensive linemen with the most positive offensive snaps. Ties at the fifth position, incomplete identification and conflicting snap/position rows cause abstention. All 358 completed team-game lineups pass. The high group requires at least two changes to the five-player set. Actual target-game playing time is used only in the separate descriptive follow-up above. The W6–12 provider cohort contains 201 passing-yard rows, including three without a qualified player/role/game match and four with missing numerical inputs or outcomes. All three point methods are graded on the same 194 target cases. [Preregistered commit](https://github.com/NickNicky19/NFL-matchup-context-lab/commit/a14bc175c6e857930fc14ed02fd772e8f9881c3d)

| Prior lineup change | Cases / target games | Raw MAE | Half MAE | Full MAE | Raw RMSE | Raw signed bias |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 0–1 lineman | 178 / 99 | 57.710 | 59.461 | 61.960 | 74.301 | +1.234 |
| At least 2 linemen | 16 / 16 | 41.902 | 41.782 | 42.479 | 48.342 | +6.828 |

The high-minus-low raw MAE difference is −15.808 passing yards, with a 95% whole-week bootstrap sensitivity interval of [−27.448, −4.743] across seven weeks and 10,000 informative draws. Both groups contain all seven weeks. The small high-turnover group comprises only ten quarterbacks. The metric compares different groups of cases, with recurring teams and players. It supplies no causal benefit of turnover and no new point estimate, probability or validated selection rule. The paired full-minus-raw MAE differences were +0.577 in the high group and +4.251 in the low group. The existing production policy remains outside this research test. [All arm scores, coverage and case digest](context-qualification.json)

## Independent replay

The 5,066,752-byte private SQLite projection retains only the selected source rows, identifiers, measurements and as-of line slots needed by this analysis. The full parent database and the compact projection each have an expected SHA-256. The offline path needs the five named sports sources, 2025 PBP, two previously derived private result tables, nine licensed article snapshots and the sealed environment database. It uses Python and SQLite with no network traffic or model fitting. The two press metadata receipts and manual factual gamebook references are explicit secondary evidence outside the cold sports calculation. [Source inputs](context-qualification-inputs.json) · [Projection builder](../../lab/context_source_scope_projection.py)

```bash
python -m lab.context_source_scope \
  --external /private/external \
  --history-db /private/environment/context-history-4d0684c374d2b6e1.sqlite \
  --audit3 /private/audit3 --cache /private/audit4/sources \
  --scope-db /private/audit4/sources/context-scope.sqlite \
  --receipt /private/replay/context-qualification.json
python -m unittest discover -s tests -p test_context_source_scope.py -v
```

To reconstruct the projection from the independently rebuilt full source database, pass `--materialize` with `registered-v1.sqlite` in the private external directory. The tool verifies both hashes, refuses an unequal existing projection, checks every source and preserves the private 194-row case ledger. Original sources remain with their upstream owners. The public report contains research aggregates and four cited game-condition observations.
