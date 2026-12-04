# Which expanded targets had an original line?

The Lab captured 1,832 Week 13 thresholds that matched an exact NFL event, stable player, requested role and statistical target before kickoff. Of those, 1,647 covered QB passing yards or RB rushing yards in the first quarter or first half. The other 185 covered individual longest reception. The frozen public receipt binds every private threshold and its source rows. It first appeared on GitHub at 00:04:18 UTC on December 4, before the first game at 01:15 UTC. [Original mask and source digests](https://github.com/NickNicky19/NFL-matchup-context-lab/blob/088fa634e1164acddb5619ada687f092c4216f37/reports/ranking-supplement/market-w13-source-issue.json) · [Independent HTTPS readback](market-w13-witness.json)

## Current coverage at the captured origin

| Statistical target | Source | Ordinary thresholds | Separate inclusive milestones |
|---|---|---:|---:|
| QB passing yards, Q1 | ESPN's DraftKings pregame feed | 11 | 458 |
| QB passing yards, H1 | ESPN's DraftKings pregame feed | 9 | 570 |
| RB rushing yards, Q1 | ESPN's DraftKings pregame feed | 25 | 241 |
| RB rushing yards, H1 | ESPN's DraftKings pregame feed | 19 | 314 |
| WR longest reception, full game | ESPN / Sleeper | 38 / 61 | 0 |
| TE longest reception, full game | ESPN / Sleeper | 18 / 28 | 0 |
| RB longest reception, full game | ESPN / Sleeper | 20 / 20 | 0 |

A milestone represents “at least” the published integer, so an exact tie is a statistical hit. Ordinary integer thresholds have a separate equality state. The ESPN rows expose a threshold without directional prices. Identical ESPN rows were collapsed by player, event, scope and exact threshold while retaining both source references. Sleeper supplied both options on all 110 longest-reception markets and source-reported payout multipliers. These payout figures describe the pick product. Independent evidence for a standalone two-sided bookmaker price and the applicable action, push or void terms is absent. [Qualification rules](market-registration.json) · [Threshold coverage](market-w13-source-issue.json)

The current intake examined 26 ESPN pages, 17,024 source rows and all 1,158 NFL groups in the Sleeper response. The HTTP responses arrived at 23:54 UTC. Twelve second ESPN pages and the native Sleeper regular-season calendar were separately witnessed before the mask was frozen. Two ESPN event counts changed between pagination calls. Their retained rows remain individually dated, and the market census for those two events may be incomplete. Matching used the provider event or athlete ID, the 2026 W13 team roster, exact team and role, and the games’ home, away, date and kickoff evidence. The Sleeper calendar contains all 272 NFL regular-season games. [Source receipts](market-w13-source-issue.json)

Of 2,426 requested candidate rows, 1,972 passed the source and identity rules, leaving 1,832 unique thresholds after deduplication. Among the 454 excluded rows, 356 reported an update after the Lab's actual observation, 130 belonged to a different position and one lacked a stable roster identity. Reasons overlap. The unmatched Sleeper WR option belongs to an identifiable native subject, and the separate original-offer experiment retained its abstention. The 110 offered Sleeper groups therefore include 109 with a stable matched player and 107 with an original forecast law. No absent player became a zero. [Quote-matched longest-reception issue](extremes-w13-offers-issue.json) · [Original caller readback](extremes-w13-offers-readback.json)

The first-five-carry player and team contracts, other quarters, second-half player yardage and complete offensive-team period passing/rushing totals had zero original matching quotes in the observed sources. A quarter game-points total cannot settle team passing yards. A quarter touchdown-scorer proposition cannot settle a yardage total. The period research issue preserved 1,569 supported thresholds and 78 abstentions among 1,647, with statistical selections separately ordered at the new observed origin. Outcomes and venue settlement were pending at issuance. [Period offer issue](period-eval-market-w13-issue.json)

## What historical evidence can establish

| Retained evidence | Threshold or method rows | Recorded original memberships inspected | Requested expanded matches |
|---|---:|---:|---:|
| 12 Website weekly stat files, 2026 W1–12 | 8,574 numerically reported thresholds | 0 | 0 |
| Nine saved Website W4–12 archives | 20,555 numeric board lines, including internal lines | 204 | 0 |
| W13 saved Website archive | 2,128 board lines | 24 | 0 |
| Three separately witnessed W13 Website issues | 6,385 board lines | 72 | 0 |
| Seven original Website H1 references | 3,830 external player-game offers | 168 | 0 |
| Three C native actual-offer editions | 11,946 overlapping forecast-method rows, each edition with 362 reception-count offer IDs | Method directions are not an original expanded shortlist | 0 |

These source populations overlap. An internal numerical threshold, repeated forecast method and later-edition outcome are each identified separately. The original Website collector explicitly retained ten full-game yardage/count categories. The older C structural trace separately reviewed 5,066 historical line views in 107 games and admitted zero historical offers under its origin and contract requirements. B's recorded full-provider replay and Session A's original target registration were inspected. The source registries bind all four current owner trees. The two C evidence files containing “FIRST5” refer to earlier evaluation subsets over ordinary statistical categories. They contain no five-carry production records. [Source-by-source counts, native artifact hashes and restrictions](market-history.json)

We also queried the first scheduled game of each completed week from W1 to W12. Every sampled provider response fit in one page. The 12 after-game reads contained 8,535 lines, including 743 target-market rows. Of these, 122 carry a source-reported update before kickoff. No contemporaneous receipt ties those 122 returned rows to a pregame observation. They remain a later reconstruction source and supply zero authenticated original historical selections. This sample makes no claim about coverage of all sportsbooks or all 179 completed games. [Game-by-game receipts](market-history.json)

The Odds API public catalogue lists longest reception and first-quarter passing yards. Its historical player-prop service advertises five-minute snapshots from May 3, 2023 on paid usage plans. The Lab read the catalogue without opening a paid historical endpoint or using another owner's credits. A catalogue entry alone supplies no game, line, price or clock. [Market definitions](https://the-odds-api.com/sports-odds-data/betting-markets.html) · [Historical service scope](https://the-odds-api.com/historical-odds-data/)

An independent SQLite calculation matched all 1,832 keys and their source-row multiplicities. Seven regression tests cover period and event substitution, altered quote clocks, repeated thresholds, unknown venues, milestone equality and player identity. The owner replay retains the target fields, role, source clocks and digests. Complete third-party responses stay in restricted storage. [Independent SQL result](market-reference.json) · [Qualification code](../../lab/rs_market.py) · [Historical replay](../../lab/rs_market_history.py) · [Regression cases](../../tests/test_rs_market.py)
