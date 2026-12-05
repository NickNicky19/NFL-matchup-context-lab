# Cross-sport offer and outcome coverage

**MLB batter hits is the one recommended source-qualification pilot.** The two shards of PropLine’s September 2026 release yielded timestamped, individual-player props. The MLB owner already maintains hit forecasts and stadium, lineup and player identity bindings. A future comparison still requires the owner’s cooperation and a permitted continuing source with comparable clocks. The inventory produced no new cross-sport forecasts, native settlements, financial returns or evidence that a sport is easier to predict. [Sport and period matrix, source hashes and pilot specification](sports-inventory.json) · [Publisher release and attribution, CC BY 4.0](https://huggingface.co/datasets/propline/graded-player-props-sample/tree/f37857bfdc67ac4e3ecb2851eb274aee7601057d)

| MLB measure | Count |
|---|---:|
| Source side/version rows | 398,497 |
| Distinct source events / native players | 176 / 638 |
| Raw rows missing a native player ID | 3,353 |
| Distinct dated pregame side observations, all 24 venues | 566,664 |
| PrizePicks raw rows | 45,820 |
| PrizePicks raw batter hits / batter total bases / pitcher strikeouts | 19,541 / 21,563 / 4,716 |
| Distinct dated pregame PrizePicks side observations | 45,626 |
| PrizePicks player IDs / events with pregame observations | 631 / 175 |
| PrizePicks standard pairs with both sides at the identical observed instant | 2,196 |
| PrizePicks rows bearing a supplier payout multiplier / original entry receipts | 0 / 0 |

First pitches span 13 UTC dates from September 15 through 27. At each opening or closing phase the count requires the supplier’s event and player IDs, both team names, market, venue, finite threshold, explicit side and a quote observation preceding first pitch. Identical side, event, athlete, market, venue, tier, line and timestamp count once across phases. The two-sided count also requires the same standard tier. These observations cannot establish continued availability until a later cutoff. The project does not know the total size of the historical board. The licensed Kaggle and Hugging Face releases are mirrors. [Source identity and phase counts](sports-inventory.json)

The provider’s timestamped hits row for one batter matched an official MLB game, both clubs, scheduled first pitch, MLBAM player ID and official hits. This was a single official identity and outcome check. The edition’s 3,353 rows without player IDs remain outside the phase counts. Native settlement and entry-specific eligibility, including lineup changes and suspended games, require separate evidence. [Official game box](https://statsapi.mlb.com/api/v1/game/824466/boxscore) · [Existing MLB owner’s product rules](https://github.com/NickNicky19/baseball-predictor/blob/c0afd68b48baa583d4595f2801d6abcdc41f7c7d/config/hits_execution_product_contracts.json)

**NBA remains a data-qualification opportunity.** The multi-sport project’s existing 2025–26 NBA research contained 26,645 normalized player-games, including 338 player appearances in the 16-game DEV002 sample. The opened branch forecast for one of those games explicitly records a reconstructed origin, with issuance after the game. Historical venue summaries counted 675 Sleeper records and 1,350 options. The dated inventory reported zero complete player contracts for the inspected sources. A December 4 NBA final had 444 play records spanning all four quarters. Player first-quarter and first-half outcome reconstruction and period-specific offers still require separate checks. [NBA research cohort](https://github.com/NickNicky19/Nicks-multisport-lab-project/blob/6609cea5bb55b2f85a0b4c2df2bf504ca7440c94/evidence/research/dev002-inventory.json) · [Historical venue qualification](https://github.com/NickNicky19/Nicks-multisport-lab-project/blob/6609cea5bb55b2f85a0b4c2df2bf504ca7440c94/evidence/offers/2026-10-21-keyless-retained-inventory.json)

A separate Owls Insight sample recovered **1,000 NBA sportsbook snapshots** from December 3. Nine of ten composite source events matched exact home and away team names across three ESPN scoreboards. Of the 918 rows in matched games, 691 preceded start and 227 were at or after start. Of the 691, 446 also had clear quality flags and both prices, and 433 of those matched one player ID in the event’s box. Those 433 rows cover 58 players, five games and ten market families, including 56 rebound rows. The snapshot omits native athlete IDs and explicit game-period labels. A separate 1,000-row closing sample contained 807 rows with both prices, but every row flagged an unknown capture clock or a capture after start. Raw Owls data are restricted; the package contains aggregate counts, hashes and scoreboard/box receipts only. [Snapshot sample](https://owlsinsight.com/api/historical-data/sample/props_snapshots?format=csv) · [Coverage and source receipts](sports-inventory.json)

The shared Odds Gap response returned 20,115 NBA, 955 WNBA, 7,684 college-football, 14,367 NHL and 2,279 MLB Over-anchor rows, as identified by source player-ID prefixes. These include **1,431 NBA first-quarter points rows** across 159 source slugs. Of those, 1,414 reported a best book and Over price. All 1,431 lacked a game ID. The NBA results-crosswalk request returned HTTP 403. These are authentic single-side source observations, with period-specific game attribution still open. The samples supplied no NBA first-half market. [Aggregate market evidence](sports-inventory.json)

The inventory covers 15 sports and 19 sport/period scopes, including separate NFL and NBA Q1 and H1 rows. It records the bounded review of 14 public owner repositories, 108 listed multi-sport branches and 83 listed MLB branches. For every sport it records what was inspected, which identities and clocks were available, the action/settlement questions, the permitted-use boundary and the next missing piece of evidence. These are inventories of observed holdings. They do not measure the completeness of the underlying markets. [Complete matrix](sports-inventory.json)

| Sport | Statistical evidence opened | Evidence still required for a player-line comparison |
|---|---|---|
| College football / WNBA | Final player box groups for both; 386 plays in a sampled WNBA game | Event binding, source clock, compatible directions and action for observed Over anchors |
| NHL / soccer | 273 plays and 40 roster spots in a sampled NHL game; 3,388 StatsBomb events in a World Cup match | Starts, substitution/OT contract, original offers and venue clocks |
| Dota 2 / Call of Duty | Dota match, series, patch and 10 participants; four CoD maps and 32 player-map rows in a community series | Player identity, roster/patch/series contract, rights and offer clock |
| League of Legends / Counter-Strike / Valorant | Notebook citing a 2020 source CSV; CS2 demo header only; 104 regional Valorant team/map records | Authenticated player results and same-scope lines; these samples cannot certify those inputs |
| UFC / PGA | 14 distinct bouts and 28 competitor IDs; 144 golf round-line entries, including 79 players with four rounds | Native result/action definitions, withdrawals or stoppages, original terms |
| Cricket | 44 match files in the inspected Cricsheet archive, including a complete two-innings ODI | Format, toss, lineup, innings contract and authentic offers |

The proposed MLB pilot first checks eight pregame slates for at least 40 batter-games across 12 games. The subsequent proposed confirmation requires a separately frozen protocol and 12 future regular-season weeks, 200 batter-games and 60 games. The proposed primary comparison uses paired Brier against a compatible, unchanged MLB owner forecast. Fixed-side More and Less first-six lists are secondary. If the owner probability or future capture cannot qualify, the protocol allows only source validation or a clearly identified developmental comparison. Budget is $0 with zero fits. No other sport advances in this checkpoint. [Full gates and controls](sports-inventory.json)

## Offline verification

Run these commands from the sealed source root, replacing the evidence directory with the directory containing the two original MLB shards and the compact sports source receipt.

```sh
python -m lab.s82_sports /path/to/sports /tmp/sports-inventory.json
cmp /tmp/sports-inventory.json reports/section82/sports-inventory.json
python -m lab.s82_sports_check /path/to/sports reports/section82/sports-inventory.json
```

The first command recomputes the MLB funnel from both original files and attaches the archived aggregate source observations. A separate SQL calculation verified all 398,497 raw rows, 45,820 raw PrizePicks rows, 45,626 pregame PrizePicks observations, 631 players, 175 games and 2,196 exact-instant standard pairs. The checks also found all 15 sports and 19 sport/period identities. A replay materializes the original evidence observations. Reauthentication of live upstream sources, settlement and future predictive performance require different evidence.
