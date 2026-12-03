# Final-game statistical reconciliation

Revision `statistical-completion-v3` reconstructs the Section 62 outcome and rank populations from Lab commit `820ea95885c53cb35ffe8e3cce0bc2a408a37976`. The historical evidence covers 2026 regular-season weeks 1–12. We collected the additional final-game sources on December 3. These facts can revise an outcome or descriptive rank. Their collection clocks exclude them from earlier pregame inputs. [Pinned inputs](integrity-inputs.json) · [Public source receipts](integrity-sources.json)

## Which cases closed

| Population | Previously qualified | New qualified evidence | Still open |
|---|---:|---:|---:|
| Recorded native appearances × categories | 15,459 of 15,587 numeric | 111 verified zeros and one positive | 16 in four player-games |
| Literal provider point and line pairs | 7,159 numeric, 20 statistical DNPs | 727 verified zeros, 588 explicit statistical DNPs | 170 in 49 player-games |
| Position/category team-game totals | 5,520 of 5,728 exact | 135 exact | 73 |
| Published matching discrepancies involving individual targets | 15 disputed, covering 11 games | 15 full-game counts | 15 individual play attributions |
| Previously disputed native opportunity exposures | 40 | 40 connected to corrected full-game target totals | 0 within those 40 |

The 727 new provider zeros include 563 cases with positive offensive snaps, 159 with positive special-teams or defensive snaps only, and five with native appearance evidence confirmed by a valid final event-roster entry. The 112 defensive repairs divide into 84, 14 and 14 on the same criteria. Each exact statistic requires a reconciled team credit census, no unattributed credit for that statistic and agreement with the individual weekly value when present. Combined yards requires both signed component certificates. A positive nonoffensive appearance establishes a participant who can have zero offensive production. It provides no evidence of an offensive snap, a full workload or venue action. The 588 new DNPs span 180 player-games. [Outcome and source coverage](integrity-summary.json)

All 7,159 earlier numeric provider grades retain the same value. The 20 earlier statistical DNPs also have explicit final-roster DNP entries. For 6,790 of 7,159 known labels, the selectively acquired final event rosters included the bound player and team. None of the 6,790 had a contradictory explicit DNP. The remaining 369 lack this particular corroboration. The full 8,664 positions cover 509 players in 100 games and seven weeks. V3 scores 7,886 positions from 491 players. A further 608 have a statistical DNP. Of the remaining 170, 122 have no bound final-roster entry and 48 have an invalid entry with no explicit DNP. All 170 have a stable GSIS identity. They comprise 49 receptions, 49 receiving yards, 30 combined yards, 21 rushing attempts and 21 rushing yards. All recorded shortened appearances retain their actual production. Duration and venue action are separately unknown. [Scoring detail](integrity-summary.json)

The 16 native cases still open involve four player-games. Chicago’s Nikola Kalinic in W7, Dallas’s Kyle Trask in W9, San Francisco’s Brandon Aiyuk in W10 and the Rams’ Dean Connors in W10 lack qualifying participation or explicit final DNP evidence for the source game. Thirteen have no bound roster entry. Three have an invalid entry without an explicit DNP. Official player season-log pages added no unambiguous final appearance or inactive assertion for those games. A blank row, inactive-looking roster field or absent box entry cannot verify a zero. [Source coverage](integrity-summary.json)

Two earlier Tyler Conklin cases carried native GSIS and ESPN assertions for a different player. The original identifiers remain in the private cases. His native player key, exact name and birth date, multiple distinct matching identifier namespaces, verified team/week and positive snaps establish the alternative binding. Every new identity correction requires stronger evidence than a name. [Reconstruction](../../lab/statistical_completion.py)

## Historical role and rank changes

PFR’s event snap position and ESPN's valid final event roster independently expose the finer fullback designation in 21 player-games involving six players. Weekly rosters had called them RB. The group contract retains FB as its own role. Independently reaggregating official, signed credits makes 135 previously withheld group totals exact. The remaining 73 cells involve Travis Hunter across eight games. A WR roster or snap position and a CB weekly box describe a two-way participant with both offensive and defensive snaps. The position actually played on a credited offensive play remains unknown. A separately labelled sensitivity assigning his nominal offensive WR role in six games gives 5,712 eligible game totals. The other two games leave 16 open even under that convention. Existing rank numbers remain available in their original editions. [All 512 comparisons](integrity-ranks.json) · [Earlier completeness and uncertainty](../audit3/rank-support.md)

Among the 512 W13 ranks, 150 per-appearance ranks, 65 per-positive-opportunity ranks and 194 complete position-group-per-game ranks changed from the preceding corrected edition. The largest moves were New Orleans RB receptions per appearance, 18th to 11th, New Orleans RB attempts per offensive snap, 27th to 23rd, and Houston WR receptions per complete NFL game, ninth to 19th. All three measures rank within position and category. Competition ties remain intact and interceptions reverse direction for pressure. These are retrospective measurements with distinct denominators. [Defense comparisons](integrity-ranks.json)

| Owner example | Production allowed, v2 → v3 | Efficiency, v2 → v3 | Per complete game, v2 → v3 |
|---|---:|---:|---:|
| CLE RB receptions | 3 → 3 | 9 → 9 | 6 → 6 |
| JAX QB passing TD | 4 → 4 | 5 → 5 | 5 → 5 |
| JAX RB rushing attempts | 5 → 5 | 2 → 3 | 1 → 1 |
| JAX TE receiving yards | 1 → 1 | 1 → 1 | 1 → 1 |
| KC QB passing TD | 2 → 2 | 1 → 1 | 1 → 1 |
| LAR RB rushing yards | 2 → 3 | 2 → 2 | 3 → 3 |
| LAR RB combined yards | 8 → 9 | 10 → 10 | 4 → 5 |
| MIA QB rushing yards | 1 → 1 | 1 → 1 | 1 → 1 |
| MIN QB passing attempts | 1 → 1 | 7 → 7 | 2 → 2 |
| MIN QB completions | 1 → 1 | 6 → 6 | 1 → 1 |
| MIN QB passing yards | 1 → 1 | 14 → 14 | 2 → 2 |

## What propagates into downstream views

Every one of the 15 source disagreements has an exact game, team and GSIS receiver, with week-specific binding and matching receiving yards and receptions. The official NFL Game Center and ESPN agree on the revised full-game targets. Twelve increase by one, three decrease by one. These publishers may share an underlying official scorer. None of the 15 has an independently located target-play correction. No additional specifically flagged PBP receiver without a corresponding stat-115 target was present under these 15 identities. Preserve the disagreement against stat 115 independently of the accepted total and keep the credited play list for each case. [Source receipts](integrity-sources.json) · [Coverage and affected cells](integrity-propagation.json)

| Derived view | Scope and result |
|---|---|
| Player histories and full-game exposures | All 15 revised target totals and 42 affected native denominator rows. Forty previously carried explicit exposure disagreement. |
| Individual periods and yards per target | All 15 player-games appear in the retained period profiles. The 15 full-game and 15 regulation totals can be used because these games ended in regulation. All 90 quarter or half target corrections and their individual per-target rates remain withheld. |
| Team target totals and tactical distributions | Eleven affected offenses across 88 team-period profiles. The initial record retained its stat-115 attribution. The separately identified team-target supplement below recovers qualified full/regulation team and role totals. Each affected quarter, half, direction and depth still lacks an adjudicated target play. |
| Position groups and opposing defenses | Signed official credits, 45 newly or previously verified role decisions and 322 bound participant-play identities. Of 63,580 position-period rows, 3,293 change. Production gains 2,453 qualified cells and withholds 112. Exposure gains 2,195, revises 64 and withholds 776. |
| Saved factors and retrospective scores | The same saved point estimates for raw, half, full, pilot, v0, weighted-peer and equal-game-peer methods are regraded separately by category. No original factor, forecast, peer pool, cutoff or selection is rewritten. Revised historical final-source values have no admissible pregame timestamp for the original issues. |
| Original selection membership and venue | All 24 historical side/strength/week lists, 288 ordered slots, remain matched to original identity, book, line and issuance. Changes to v3 labels did not move any of those slots between outcome states. Venue action, refunds and multi-leg settlement require separate evidence. |

[Period and team propagation](integrity-propagation.json) · [Regraded saved factor estimates](integrity-factor-sensitivity.json) · [Frozen selections](integrity-summary.json)

### Full-game team target supplement

The first owner archive preserved a field omitted by the earlier reduced ESPN export. Its final receiving box explicitly reports each team’s target total. In 11 games, all 22 reported team totals agree with the NFL Game Center sum of every displayed receiving row and the sum of corresponding ESPN player values. Every player with a positive official target or positive earlier stat-115 target was considered. All 172 positive player-game identities match across sources; no player discrepancies beyond the 15 were found. Eight team totals change: Atlanta W1 rises from 19 to 21 and seven others gain one. All 22 full/regulation pairs qualify. Across six role groups per side, 126 of 132 complete game totals qualify. Jacksonville W11 retains a two-way performer with unresolved play-specific role. A threshold total cannot identify where an uncredited target occurred inside a half, quarter, direction or depth bucket. This separately versioned supplement supersedes the original full-game target hold while preserving the first output and its receipt. [Team and role values](integrity-team-targets.json) · [Original source hashes](integrity-team-input.json)

## Historical scientific results

This calculation regrades unchanged provider means and Classic strengths on the identical available forecasts and revised statistical outcomes in exposed W6–12. It fits no model and uses no new selection or calibration period. New zeros change the composition of the scored population. Across the 7,159 outcomes common to both grade editions no signed error changed. The table gives MAE in category units. The machine-readable report includes original and revised MAE, RMSE, signed bias, ordinary side directions, missingness and matched observation counts. [Scores and paired differences](integrity-summary.json)

| Category | Matched numeric | Raw provider MAE | Half Classic MAE | Full Classic MAE |
|---|---:|---:|---:|---:|
| Passing yards | 195 | 56.338923 | 57.960513 | 60.330667 |
| Passing touchdowns | 195 | 0.916410 | 0.931282 | 0.954205 |
| Completions | 195 | 4.712564 | 4.697333 | 4.748462 |
| Passing attempts | 195 | 6.853436 | 6.798256 | 6.801538 |
| Interceptions | 195 | 0.681282 | 0.683692 | 0.687385 |
| Rushing yards | 764 | 16.635406 | 16.768455 | 16.968298 |
| Rushing attempts | 569 | 3.137206 | 3.147944 | 3.189402 |
| Receptions | 2,122 | 1.107366 | 1.114260 | 1.126748 |
| Receiving yards | 2,122 | 14.616659 | 14.712672 | 14.863360 |
| Rushing plus receiving yards | 1,334 | 21.425052 | 21.506387 | 21.656642 |

Half strength records the lowest observed error in completions and passing attempts. Its paired MAE differences against raw are −0.015231 and −0.055179. The marginal game-block 95% intervals are [−0.112784, 0.084508] and [−0.181786, 0.076717]. Across 20 paired comparisons with 4,000 deterministic resamples of whole NFL games, approximate Bonferroni-adjusted intervals exclude zero only for full strength's higher errors in passing TDs, passing yards, receptions and receiving yards. Games share teams and weeks. Only seven exposed weeks contribute, which limits generalization, and Monte Carlo tail precision is limited for multiplicity-adjusted intervals. No method earns new prospective or production admission. [Uncertainty and all 20 comparisons](integrity-summary.json)

| Unchanged statistical selector | Top 12 Overs, W–L–DNP | Top 12 Unders, W–L–DNP | First-six Overs, W–L–DNP | First-six Unders, W–L–DNP |
|---|---:|---:|---:|---:|
| No adjustment scaled gap | 27–20–1 | 33–14–1 | 12–12–0 | 18–6–0 |
| Half scaled gap | 23–23–2 | 36–11–1 | 12–11–1 | 19–5–0 |
| Full scaled gap | 24–21–3 | 37–9–2 | 11–12–1 | 19–5–0 |

Each first-six Under policy had one all-hit week of four. Each first-six Over policy had zero. These four exposed weeks provide no qualified ticket probability. Over all ordinary raw-provider non-abstaining selections, Overs went 1,848–2,177, with 271 DNP and 66 unknown, and Unders went 2,552–1,278, with 334 DNP and 103 unknown. Raw abstained on 35 slots. Exact probabilities are outside this point regrade. [Detailed original and revised selections](integrity-summary.json)

## Touchdown and scoring evidence

Across 179 completed games, all 912 six-point score increments have a named touchdown play with matching team and scorer identity. All 912 have a compatible positive weekly component for the same player. The 532 receiving and 350 rushing touchdowns also match an individually credited scorer on the same play. The published PBP class flags identify 27 return TDs and three other TDs. This broader statistical scorer census does not by itself establish which TDs qualify under the inherited venue contract. Across 12,433 bound weekly rows, 19 candidate scoring fields, including two-point conversions, fumbles and return/defensive components, are populated. Exact inherited chart-PPR weighting, bonuses, rounding and book action remain unresolved. No provider fantasy value or statistical DNP was substituted as venue settlement. [All component coverage](integrity-touchdown-fantasy.json)

## Evidence and replay

Twelve ESPN scoreboard responses establish all 179 finals against the pinned schedule. We collected 214 targeted event/side rosters with 12,201 memberships, the 21 encountered position codes and their index, and official NFL.com receiving tables from 11 games. The retained private 257-player identity projection uses a previously pinned Sleeper response. Individual source receipts include URL, SHA-256, retrieval and source modification clocks where supplied. Raw roster, game center, source odds and individual B/C model files remain outside the public tree. NFL Gamebook media-use terms precluded adding gamebook text to the redistributable evidence. [Acquisition code](../../lab/statistical_completion_sources.py) · [Observed source receipts](integrity-sources.json)

The owner replay takes the previous audited root, its revised public-source cache and the five source projections plus their manifest. The supplemental command also reads the separately pinned ESPN team-total file in its output directory; use a fresh directory containing a copy of that input when verifying independently. The exact per-file SHA-256 inputs are checked before calculating. The private outputs contain all cases, positive participation witnesses, club/individual component certificates, prior grades, play identities and original selection crosswalks. An independently written SQLite verifier checked 8,664 original opportunity/point/line identities, 240 score fields and 5,632 rank/denominator fields over the complete 512-row rank table. [Independent reference receipt](integrity-reference.json) · [Input hashes](integrity-inputs.json)

```sh
python -m lab.statistical_completion --previous "$AUDIT3" --external "$AUDIT3/revised" --sources "$INTEGRITY/sources" --report-dir "$REPLAY/public" --private "$REPLAY/private"
python -m lab.statistical_completion_reference --previous "$AUDIT3" --private "$REPLAY/private" --public "$REPLAY/public" --out "$REPLAY/public/integrity-reference.json"
python -m lab.statistical_completion_team_targets --previous "$AUDIT3" --source "$INTEGRITY/sources" --private "$REPLAY/private" --report-dir "$REPLAY/public" --out "$INTEGRITY/team"
python -m unittest discover -s tests -p 'test_statistical_completion*.py' -v
```
