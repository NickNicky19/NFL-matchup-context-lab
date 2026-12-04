# Do early rushing, long receptions and quarter-specific defensive tendencies improve forecasts?

The Lab registered fixed comparisons and used only strictly earlier weeks to predict each target. The 2025 and 2026 historical weeks had already been exposed. Opponent information failed to establish an incremental advantage over the stronger available controls. The new Week 13 forecasts were issued before kickoff. Each independent final-source revision grades the original membership and order.

## What the descriptive rankings measure

The site covers 272 completed regular-season games in 2025 and 179 through Week 12 of 2026. The public tables contain 100,280 sequence and receiving records and 105,144 player and team period records. Both sides use the same underlying official credits. League rankings expose signed totals, per-game means, qualified positive opportunity denominators, sample counts, role evidence and missingness. The player records use GSIS identity across teams. A zero-yard gain counts as a play. A player with no catches has no longest reception. [Browse the rankings](https://nicknicky19.github.io/NFL-matchup-context-lab/#/rankings) · [Definitions, original credit checks and coverage](rankings.md)

| 2026 W1–12 question | Observed result |
|---|---|
| Which back gained the most on his personal first five carries in each game? | Bijan Robinson gained 385 yards in 11 offensive appearances. He reached five carries in all 11. Justice Hill gained 322, reaching five in five of 12 offensive appearances, including 11 appearances with a carry. |
| Which defense allowed the most yards on those personal sequences, combined per NFL game? | Dallas allowed 54.08 per game across 12 known games. Detroit allowed 31.82 across 11. |
| Which defense allowed the most yards per completed opposing RB sequence? | Cleveland allowed 30.64 on complete individual five-carry sequences. Role evidence qualified ten of eleven games. Detroit allowed 14.47. |
| What if only the first five official carries by the entire offense count? | Cleveland allowed 30.00 and Green Bay 15.00 per game, each across eleven games. |
| Which defenses allowed the longest WR receptions? | The average opposing team-game WR maximum was 45.30 yards against Houston in ten qualified games and 23.55 against Seattle in eleven. Giving each opposing catcher-game equal weight gives 26.83 over 36 and 14.21 over 39 respectively. |

Houston’s and Cleveland’s examples use only qualified position-group games. The frequency views expose distinct catches, receivers and games at each of the 20-, 30-, 40- and 50-yard thresholds. The rushing reach-five share describes verified offensive appearances. Pregame reach-five forecasts and their proper-score evaluation are separate.

## Historical prediction tests

The individual sequence experiment preserved outcome nonqualification separately from signed yardage. In the four prespecified matched comparisons, adding the opponent residual to the earlier player-opportunity probability increased binary Brier loss for the joint event of qualifying and gaining at least 20 yards. Positive differences favor the unchanged model. [Registered models, samples and game-block inference](extremes-registration.json)

| Target | 2025 matched cases / games | 2025 Brier difference | 2026 matched cases / games | 2026 Brier difference |
|---|---:|---:|---:|---:|
| RB first five | 813 / 178 | +0.001444 | 316 / 85 | +0.004434 |
| Longest reception, RB/WR/TE | 3,258 / 179 | +0.000133 | 1,494 / 86 | +0.000035 |

All four multiplicity-adjusted 98.75% paired game-cluster intervals included zero. The complete comparison retained 8,290 eligible case-targets, including unsupported forecasts and missing outcomes. The offered-line population has its own original source and outcome contracts.

The period and team-opening-five experiment evaluated 25,536 case-targets, with 58 season/target/period panels. In 2026 Weeks 6–12, the opponent and opportunity mixture increased regulation MAE for QBs to 67.71 from 64.44 and for RBs to 24.66 from 23.24 against own history. It reduced whole-team passing MAE to 57.28 from 58.11 and rushing MAE to 37.38 from 38.09. All eight primary 99.375% intervals included zero for 2026 regulation forecasts. The eight comparisons cover MAE and binary Brier for four targets. The 2025 panels are separate development evidence. Team opening-five MAE improved from 9.580 to 9.088 across 200 team-games, with a game-cluster 95% interval of −0.823 to −0.166 for the difference. League history still achieved 9.078. On exactly matching full-game subjects, unchanged raw provider MAE was 55.212 for 167 passing-yard forecasts and 22.803 for 385 rushing-yard forecasts, beating own-history controls in both comparisons. [Complete period results, uncertainty and coverage](period-eval.md)

A second registered experiment compared official 20+, 30+, 40+ and 50+ catch frequencies at two distinct levels. It retained 29,108 case-thresholds. The opponent correction reduced observed Brier in 13 of 16 prespecified season, target and threshold comparisons. All 16 familywise 99.6875% intervals included zero. In 2026, the 50-yard threshold occurred in 49 of 1,808 individual cases versus 47 of 199 opponent team-game cases. The respective Brier differences were −0.000026 and −0.000690. [Original registration](extremes-tail-registration.json) · [Every threshold result](extremes-tail-results.json)

There was one encouraging secondary result. On 1,758 common 2026 player decisions, using an authenticated earlier provider reception-volume forecast to select the opportunity group reduced Brier for a longest reception of at least 20 yards from 0.149049 to 0.147848. The paired marginal 95% interval for the change was −0.002239 to −0.000139. This exposed comparison had multiple exploratory companions. The prospectively frozen provider-volume arm is the independent follow-up. [Source binding](extremes-provider-bindings.json) · [Scores and matched intervals](extremes-results.json) · [All quarter and half defensive leaders](period-rank-results.md)

## Prospective test

The Lab persisted 419 player-targets across 336 players for first-five rushing or longest reception, plus 1,274 distinct team and player period or opening-five cases. Within the original longest-reception market packet, 107 of 110 groups matched the preexisting prospective law. A separate unpriced period-threshold study froze 1,569 predictions and 78 abstentions on 1,647 observed thresholds from 52 players in 13 games. It filled eight of twelve Over slots and all twelve Under slots. Both ordered first-six lists were complete. No independently qualified venue settlement or two-sided price was available for the period selector. In the first grading edition, zero Week 13 finals had qualified. [Player issue](extremes-w13-issue.json) · [Reception offer receipt](extremes-w13-offers-issue.json) · [Period issue](period-eval-w13-issue.json) · [Observed-line order and abstentions](period-eval-market-w13-issue.json)

These prospective populations overlap and must be reported separately. The owner audit contains the restricted, exact quote and membership records. Private original source bytes stay under their existing access terms. The threshold capture binds 1,832 qualified source groups across 14 games. Historical occurrence, source visibility and actual venue action have independent clocks and evidence requirements. [Threshold source and exclusions](market-w13-source-issue.json) · [Historical line investigation](market-history.json)

## Reproduction and operation

The existing GitHub Actions release writer checks original NFL schedule, play, participation and credit inputs, reconciles both team sides and retains both source editions and the last qualified rankings on a regression. The new source-specific season manifests bind eight original assets apiece. The 2026 live recheck on December 3 at 6:10 p.m. Central detected a revised schedule, preserved the earlier edition and still qualified 179 finals. The live site displays per-season observation time and qualification status. Individual-market settlement fields remain unqualified. [2026 source revision](../../releases/sequence-rankings/2026/208cd9769bd91bf69dd063825508ae34f0186fccfb8d8549e2d9b99408b70100/source.json) · [Current operational status](../../site/data/ranking_updates/current.json) · [Requirement dispositions](requirements.json)

Six specialists worked on official ranks and the interface, independent period reconstruction, player sequence experiments, period and selection experiments, external-source qualification, and cold replay. The Lab integration writer controlled registrations, issue witnesses, grading, publication and final verification. No new fitted model was needed to test these fixed controls. The separate bounded fit proposal and earlier scientific results remain in Audit 5. [Audit 5 scientific checkpoint](../audit5/README.md) · [Bounded authorization proposal](../audit5/advanced-fit-request.json)

The independent auditor subsequently repeated the supplement’s cold replay and reconstructed its 48 statistical selection orders. The next hosted intake updated the board and preserved all original supplemental issues. [Independent acceptance and operational follow-up](operational-followup.md)
