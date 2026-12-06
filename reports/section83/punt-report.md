# Team punts, opposing defense and simple shrinkage
The opponent-specific mean improved on fixed league shrinkage by **0.0497 punts per team-game in 2025** and **0.0364 in 2026**. Both adjusted intervals favored the opponent in 2025. The 2026 intervals included zero and neither point improvement reached the prespecified 0.05-punt threshold. These results support continued observation of the existing fixed mixture. They give insufficient evidence for an additional fitted model or a change to production.

Strong defenses against weak offenses did face more official punts than the existing mixture predicted. The excess averaged **0.85 punts across 19 games** in 2025 and **0.60 across nine games** in 2026. Both estimates had game-block intervals spanning zero. After accounting for the corresponding middle-rank groups, neither season established a distinct matchup interaction.

## Design and common support

The three original point forecasts for each case came from expanded-fixed-controls-v1. This study added one fixed comparator on the same earlier-week history. It averaged the offense's mean with the earlier league mean at equal weights. The original matchup mixture applies those weights to the offense mean and the mean number of official opponent punts previously forced by the upcoming defense. The other two controls use the league and offense means alone. All known earlier regular-season games in the same season contribute, with at least three qualified prior counts for each relevant offense and defense. There were no fits, fallback forecasts or within-week updates. The study recovered all 588 original case identities, actuals and three sets of original point forecasts exactly. [Original comparison](../audit4/expanded-report.md) · [Protocol before the new scores](https://github.com/NickNicky19/NFL-matchup-context-lab/blob/c136f487888b03343f680256a87814179455bb3c/reports/section83/punt-registration.json)

The 2025 frame comprised 544 team-games across all 272 regular-season games. Its initial five weeks supplied 156 earlier team-games and W6–18 supplied 388 target team-games across 194 games. In 2026 the frame comprised 358 team-games and 179 games through W12. The first five weeks supplied 158 earlier team-games and W6–12 supplied 200 targets across 100 games. All scheduled target team-games had common support, a qualified official statistical outcome and a complete rank grouping. Weeks, guards and cohorts are separately reported for each season. The source observations were retained retrospectively. [Source vintages, audit counts and rank eligibility](punt-results.json)

| Season | Point method | Team-games | MAE | RMSE | Bias, forecast minus actual |
|---|---|---:|---:|---:|---:|
| 2025 | League | 388 | 1.4480 | 1.7714 | +0.0894 |
| 2025 | Offense | 388 | 1.4442 | 1.7907 | +0.0891 |
| 2025 | ½ offense + ½ opponent | 388 | 1.3789 | 1.7063 | +0.0872 |
| 2025 | ½ offense + ½ league | 388 | 1.4285 | 1.7442 | +0.0893 |
| 2026 | League | 200 | 1.3734 | 1.6846 | -0.0278 |
| 2026 | Offense | 200 | 1.4107 | 1.7237 | -0.0483 |
| 2026 | ½ offense + ½ opponent | 200 | 1.3285 | 1.6235 | -0.0440 |
| 2026 | ½ offense + ½ league | 200 | 1.3649 | 1.6595 | -0.0380 |

## Three registered questions per season

Intervals use 10,000 deterministic paired whole-game or whole-week bootstrap samples within season, with two-sided Bonferroni adjustment across all six primary endpoints. The resulting individual intervals have 99.1667% nominal coverage. Both team observations stay together when their game is sampled. The group contrast is the bottom-minus-middle offense difference in residuals against top defenses, less the corresponding difference against middle defenses. Positive residuals mean more actual punts than predicted. A small number of weeks, recurring franchises and overlapping earlier histories limit inference about future seasons. [Scores, all paired differences, valid draws and full cell intervals](punt-site.json)

| Season | Primary endpoint | Estimate | Game interval | Week interval |
|---|---|---:|---:|---:|
| 2025 | Opponent mixture minus league shrink, MAE | -0.0497 | [-0.0958, -0.0052] | [-0.0814, -0.0053] |
| 2025 | Bottom offense/top defense, excess punts | +0.8504 | [-0.1749, +1.8329] | [+0.3188, +1.4638] |
| 2025 | Residual rank interaction | +0.2729 | [-1.1282, +1.6841] | [-0.4046, +0.9793] |
| 2026 | Opponent mixture minus league shrink, MAE | -0.0364 | [-0.0942, +0.0213] | [-0.0848, +0.0095] |
| 2026 | Bottom offense/top defense, excess punts | +0.6035 | [-1.5411, +2.6948] | [-1.9750, +2.0875] |
| 2026 | Residual rank interaction | +0.4260 | [-2.1561, +2.7957] | [-2.5549, +2.4292] |

## All nine pregame matchup groups in each season

The efficiency definition is the existing tactical play table's pooled EPA on eligible non-kneel, non-spike scrimmage plays. The offense with the greatest earlier EPA ranks first. The defense with the lowest earlier EPA allowed ranks first. Ranking uses the published five-decimal statistic, competition ties and a three-prior-game minimum. Every target week had 32 qualified ranks on both sides and fixed groups of eight, sixteen and eight. No boundary-straddling tie required withholding a group. A final W13 readback matched the six fields EPA, rank, known EPA plays, tactical plays, distinct games and represented drives in all 64 original 2026 offense/defense rows. The historical rankings used only earlier weeks.

| Year | Offense | Defense | Team-games | Games | Weeks | Official punts/game | Mixture | Excess |
|---|---|---|---:|---:|---:|---:|---:|---:|
| 2025 | top | top | 27 | 27 | 12 | 3.704 | 3.558 | +0.145 |
| 2025 | top | middle | 47 | 43 | 13 | 2.532 | 3.225 | -0.693 |
| 2025 | top | bottom | 23 | 23 | 12 | 2.609 | 3.200 | -0.592 |
| 2025 | middle | top | 49 | 44 | 13 | 4.122 | 3.875 | +0.247 |
| 2025 | middle | middle | 99 | 89 | 13 | 3.343 | 3.536 | -0.193 |
| 2025 | middle | bottom | 46 | 43 | 12 | 3.326 | 3.489 | -0.163 |
| 2025 | bottom | top | 19 | 19 | 11 | 5.000 | 4.150 | +0.850 |
| 2025 | bottom | middle | 53 | 52 | 13 | 3.868 | 3.730 | +0.138 |
| 2025 | bottom | bottom | 25 | 23 | 12 | 3.720 | 3.743 | -0.023 |
| 2026 | top | top | 14 | 14 | 7 | 3.071 | 3.678 | -0.607 |
| 2026 | top | middle | 23 | 23 | 7 | 3.739 | 3.471 | +0.268 |
| 2026 | top | bottom | 14 | 14 | 7 | 2.214 | 3.148 | -0.934 |
| 2026 | middle | top | 25 | 25 | 7 | 3.840 | 3.930 | -0.090 |
| 2026 | middle | middle | 53 | 43 | 7 | 3.962 | 3.902 | +0.060 |
| 2026 | middle | bottom | 22 | 22 | 7 | 3.909 | 3.635 | +0.274 |
| 2026 | bottom | top | 9 | 9 | 4 | 4.556 | 3.952 | +0.603 |
| 2026 | bottom | middle | 27 | 26 | 7 | 4.370 | 4.043 | +0.328 |
| 2026 | bottom | bottom | 13 | 13 | 7 | 4.077 | 3.847 | +0.230 |

The focal cell needed 20 distinct games and four weeks in each season. It contained 19 games across 11 weeks in 2025 and nine across four weeks in 2026. The other three contrast cells exceeded their ten-game minimum in both seasons. The positive focal means and interactions did not meet the registered uncertainty or support gates. All cells and their observed and baseline means remain in the report. The numeric appendix includes the mean from each of the four controls, distinct clubs and conditional sample sizes.

## Earlier possessions and punt-ending rates

The source counts a represented offensive drive once per game, offense and fixed drive ID or fallback drive ID when it contains an eligible tactical scrimmage play. A fixed drive result qualifies if a unique nonblank outcome is reported for that fixed ID. Earlier history is pooled separately for each offense and for opponents previously faced by each defense. Each historical observation can recur across later matchups. The values below describe the information preceding the focal matchups.

| Year | Earlier history | Team-game presentations | Represented drives/game | Drives with known ending | Punt endings | Punt-ending rate |
|---|---|---:|---:|---:|---:|---:|
| 2025 | Offense | 191 | 10.372 | 1981 | 769 | 38.82% |
| 2025 | Opponents faced by defense | 192 | 10.651 | 2045 | 827 | 40.44% |
| 2026 | Offense | 68 | 10.632 | 723 | 274 | 37.90% |
| 2026 | Opponents faced by defense | 64 | 10.297 | 659 | 245 | 37.18% |

Across the complete source frames, 1,915 represented drives ended in a publisher-classified punt in 2025 and 1,363 in 2026. There were zero unknown endings on represented drives and zero literal “Blocked Punt” endings. Official credits gave 1,924 and 1,364 team punts respectively, alongside nine and three separate blocked-punt credits. All official punt credits matched a play-level punter identity, including one other-role punt in each season. A team may substitute punters. Blocked, aborted and administrative events require their own official statistical credits; a represented drive ending and an official individual attempt have different definitions. Target-game possession, game script, injury and fourth-down decisions did not enter any forecast. [Statistical-credit reconciliation](../section81a/expanded-results.json) · [Punt and drive source coverage](punt-results.json)

## What would make an actual-line comparison possible?

The historical samples support point forecasts for official team counts. They supplied zero original entries for evaluating these four forecasts at a matched punt line and decision time. A future test needs an observed source-specific team or punter term before kickoff, the side actually available, exact number, period, game and participant identity, and the contemporaneous official credit and entry-action rules for blocks, aborted attempts and substitutions. A named-punter term needs an independently qualified participant forecast. Freeze both compatible controls and any selection ordering at the same origin. Obtain the final official credit after the game and native settlement separately if available. No punt prop hit rate, calibrated probability, first-six performance or financial return is estimated here.

## Replay

The private archive contains the team-game source projection, its source digests, both complete case populations, the earlier point forecasts and their support, inferred ranks, and actual statistical grades. Run `python -m lab.s83_punt score --inputs <punt-inputs.json.gz> --out <empty-directory>` from the exact source revision. Compare the two public JSON products and the private case gzip with their recorded hashes. With separate access to the pinned source bodies, the `prepare` subcommand regenerates the minimized projection. Seven focused regression tests cover mutation of target and later weeks, source order, bypassed weeks, missing and zero outcomes, duplicate/wrong event joins, tie support, drive/ending and play exclusions, block support, original commitments and public totals. The independent audit path for existing Section 80 and Section 82 remains separate from this producer calculation.
