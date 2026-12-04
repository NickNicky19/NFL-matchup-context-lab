# Does opponent history improve forecasts at the original offered threshold?

Adding a same-position, workload-matched opponent distribution improved the eight-week player-history model’s reception probabilities on 975 matched offers in 56 games. Its binary Brier was 0.25304. A constant 50% forecast scored 0.25000. The raw provider also had lower reception MAE. This study supports a narrower finding about which historical inputs helped an empirical model. It establishes no forecasting or selection policy for production. [Registration](windows-registration.json) · [Full results](windows-results.json)

## What was compared

The player-only model gives each qualifying earlier appearance equal weight. The opponent component uses earlier opponents of the same historical position whose earlier estimated offensive snaps were between half and twice the target’s earlier estimate. Each contributing defense game gets equal total weight. The combined model gives the player and opponent distributions equal weight. It predicts a mean and evaluates the distribution at the exact external threshold. A separate rank filter uses the opponent’s position- and category-specific mean, including ties. A high interception rank indicates more interception pressure. [Registered definitions and admission thresholds](windows-registration.json)

The test holds the two components’ eight-week windows fixed for its primary contrasts. Audit records also cover 2–12 calendar weeks, all earlier current-season games, 3–12 player appearances, 4–12 defense games, nine fixed interactions, alternative donor weighting, earlier estimated and realized donor workload, league shrinkage, exponential recency, agreement and rank. The target week’s realized snaps never enter a prediction. The personal-history minimum for an evaluation cohort counts known earlier games in the same role and on the same team. The empirical personal distribution may use earlier observations at the same position for a previous team. Missing donors, ties and unavailable comparisons retain separate flags. [Case and support summaries](windows-results.json)

The 160 controls comprise 150 fixed historical methods and 10 saved point or distribution methods. These are development-exposed 2026 cohorts. No new model was fitted, selected or calibrated. Historical player credits and corrections were retained later, so their precise first-publication times at the original cutoff remain uncertain. The receipt binds each original board’s revision, issuance, cutoff, organized game and source byte hash. The companion later weekly archive has a separate edition and origin status. [Source revisions](windows-results.json) · [Earlier-source intake](../../lab/s77_intake.py)

| Source edition | Evaluation | Original records in scope | Passed same-team history gate | Known statistical results in gate | Positive participation and scoreable | Statistical DNP | Unresolved |
|---|---|---:|---:|---:|---:|---:|---:|
| Pre-slate | W5–12, four prior | 7,653 | 6,857 | 6,723 | 6,721 | 32 | 102 |
| Pre-slate | W6–12, five prior | 7,353 | 6,194 | 6,068 | 6,066 | 32 | 94 |
| Later weekly archive | W5–12, four prior | 5,420 | 4,661 | 4,633 | 4,626 | 4 | 24 |
| Later weekly archive | W6–12, five prior | 4,738 | 3,820 | 3,796 | 3,789 | 4 | 20 |

The two time ranges overlap. Some player/game/category combinations have several original offers or revisions. Each paired comparison requires matching the complete offer key and original issue. No bookmaker action or settlement was verified for these panels. A documented DNP or numerical zero has its own statistical meaning. [Original populations, editions and qualifications](windows-results.json)

## All twelve categories

These primary comparisons use the original pre-slate W6–12 population with five prior qualifying appearances. Eight full earlier calendar weeks leave target weeks 9–12. “Combined” denotes the fixed player/opponent mixture. Mean absolute error has the category’s native units. Brier is the sum of squared errors for Over, Under and push. Every scored original threshold here is a half point. The neutral probability benchmark therefore scores 0.5000 on this sum scale. Lower is better for both measures. [Paired estimates, intervals and player counts](windows-results.json)

| Category | Matched offers | Games | Combined MAE | Raw provider MAE | Combined Brier | Player-only Brier |
|---|---:|---:|---:|---:|---:|---:|
| Passing yards | 168 | 53 | 58.048 | 53.795 | 0.5763 | 0.5790 |
| Passing TDs | 168 | 53 | 0.974 | 0.938 | 0.4958 | 0.5110 |
| Completions | 167 | 53 | 4.344 | 4.175 | 0.5616 | 0.6302 |
| Passing attempts | 166 | 53 | 6.370 | 6.493 | 0.5160 | 0.5615 |
| Interceptions | 153 | 49 | 0.717 | 0.707 | 0.5279 | 0.5653 |
| Rushing yards | 399 | 55 | 22.162 | 21.254 | 0.5499 | 0.5507 |
| Rushing attempts | 233 | 53 | 4.477 | 3.945 | 0.5758 | 0.6086 |
| Receptions | 975 | 56 | 1.582 | 1.522 | 0.5061 | 0.5552 |
| Receiving yards | 956 | 56 | 22.929 | 21.897 | 0.5325 | 0.5672 |
| Rushing + receiving yards | 195 | 49 | 37.719 | 34.948 | 0.5523 | 0.6061 |
| Anytime TD | 0 | 0 | — | — | — | — |
| Inherited chart-PPR | 0 | 0 | — | — | — | — |

The combined Brier was lower than the player-only Brier in all ten scorable categories. Only receptions cleared the registered familywise interval in this cohort. Its paired sum-Brier change was −0.04912, with a 95% game-bootstrap interval of [−0.07484, −0.02482], a Bonferroni 48-comparison interval of [−0.09495, −0.01480], and a leave-one-week-out range of [−0.05675, −0.03787]. The 975 results represent 196 players. The combined model issued 1,004 of 1,663 eligible reception forecasts. It recorded 530 correct and 422 incorrect statistical decisions and used all 975 scored laws, including direction ties. Its reception RMSE was 1.988, signed bias +0.033, and mean natural-log loss 0.70218. The neutral log loss was 0.69315. Only the passing-attempt mixture had lower observed MAE than the raw provider, by 0.1233 attempts with a game-bootstrap 95% interval of [−0.6570, +0.4365]. [Category metrics](windows-panels.ndjson.gz) · [Differences](windows-matched.ndjson.gz)

On a separate exact offer/clock intersection with Session C’s saved calibrated full-strength law, the reception mixture scored 0.50882 sum Brier versus 0.56092 for C on 494 known offers across 56 games. Its secondary paired difference was −0.05210 [−0.09340, −0.01325] before multiplicity correction. Both scored worse than neutral. Reopening all 583 original reception keys reconciled this comparison with C’s independently reviewed 485-case result. The two populations share 435 offers, with identical statistical credits on all 435. Of the original 485, 39 lacked the new five-game history gate and 11 more lacked the required eight-week law. The corrected-label comparison added 59 previously unresolved cases. The other 39 offers qualified for neither comparison. [Original Session C evaluation](../probability-first-replay.md) · [Matched saved-law comparisons](windows-matched.ndjson.gz)

All 2,303 saved C input identities were matched to their native original issue. Compatible Session A or B laws were unavailable at this original offer horizon. A prior support-aware candidate could be reconstructed on 1,573 of 3,826 exactly joined historical offers, all of which reproduced their original raw point. The other 2,253 had insufficient prior support metadata. [Independent method and source attribution](windows-results.json)

Each reported uncertainty interval resamples whole NFL games. The primary analysis used 2,000 deterministic draws and 48 registered category/cohort/objective comparisons. Familywise extreme quantiles rely on very few resamples near each tail. The four actual evaluation weeks share players and season conditions. Prospective confirmation remains necessary. Original exact offers were unavailable for the binary anytime-TD event and the exact inherited fantasy scoring contract. [Registration and inference](windows-registration.json)

## Coverage, recency and confidence

These are the combined model’s **own** outcomes in the original W6–12 cohort. Every forecast uses its entire registered window. A changing set of players, games and weeks can change aggregate performance. [Full counts and matched-window comparisons](windows-panels.ndjson.gz)

| Earlier calendar weeks | Forecasts | Scored | Games | Weeks evaluated | Sum Brier | Observed events given zero probability |
|---|---:|---:|---:|---:|---:|---:|
| 2 | 0 | 0 | 0 | 0 | — | 0 |
| 3 | 2,365 | 2,328 | 47 | 7 | 0.5586 | 23 |
| 4 | 5,075 | 4,982 | 96 | 7 | 0.5577 | 26 |
| 5 | 5,569 | 5,468 | 96 | 7 | 0.5489 | 12 |
| 6 | 5,143 | 5,039 | 84 | 6 | 0.5464 | 4 |
| 7 | 4,422 | 4,325 | 70 | 5 | 0.5362 | 0 |
| 8 | 3,659 | 3,580 | 56 | 4 | 0.5319 | 0 |
| 9 | 2,773 | 2,712 | 41 | 3 | 0.5307 | 0 |
| 10 | 1,841 | 1,803 | 27 | 2 | 0.5286 | 0 |
| 11 | 1,004 | 970 | 14 | 1 | 0.5125 | 0 |
| 12 | 0 | 0 | 0 | 0 | — | 0 |
| All earlier | 5,821 | 5,710 | 96 | 7 | 0.5281 | 2 |

The two-week combination cannot meet the three-defense-game support requirement. The twelve-week calendar, twelve-appearance and twelve-game arms had zero eligible observations. The four/eight-week common mask retained 3,036 pregrade offers and 2,972 known positive outcomes. The four/eight/twelve intersection and all-window intersection were empty. The distinct eight-player-appearance/eight-defense-game model produced 2,435 forecasts and 2,375 scores. The all-earlier unweighted, three-appearance/game half-life and six-appearance/game half-life mixtures shared 5,710 scored offers. Their sum Briers were 0.52814, 0.53497 and 0.53023, respectively. Both recency choices increased loss on this cohort. All three assigned zero probability to two observed outcomes, producing infinite mean log loss. The JSON encodes infinity as a status, explicit occurrence count and null numerical value. [Equal eligibility, effective sample sizes and log scoring](windows-results.json)

Equal-game and equal-player weights gave the all-earlier generic defense 0.59666 and 0.60000 sum Brier on the same 6,066 graded offers. The same contrast for workload-matched peers gave 0.59530 and 0.59010 on 5,710. The ranking interpretation depends on which historical population each game represents. Applying the eight-week quartile rank filter admitted 1,078 forecasts, yielding 532 correct and 530 incorrect decisions. Requiring agreement with both literal raw and full-strength directions as well admitted 539 forecasts, with 302 correct and 231 incorrect decisions. Those different admissions preclude attributing the difference to an improvement in the underlying distributions. Ordered selections and complete tickets have their own membership and grading evidence. [Matched and own populations](windows-panels.ndjson.gz) · [Portfolio results](portfolios.md)

| Issued side probability | Forecasts | Known | Correct | Games | Forecast mean | Observed hit rate | Fraction of 6,194 eligible |
|---|---:|---:|---:|---:|---:|---:|---:|
| Below 50% | 0 | 0 | 0 | 0 | — | — | 0% |
| 50–60% | 1,569 | 1,527 | 781 | 56 | 55.10% | 51.15% | 25.33% |
| 60–70% | 1,225 | 1,202 | 625 | 56 | 64.26% | 52.00% | 19.78% |
| 70–80% | 616 | 610 | 318 | 55 | 73.61% | 52.13% | 9.95% |
| 80–90% | 137 | 133 | 82 | 35 | 83.91% | 61.65% | 2.21% |
| 90–100% | 12 | 10 | 5 | 6 | 91.99% | 50.00% | 0.19% |

All populated bins come from W9–12. Confidence is the declared winning side’s probability, so an exact tie abstains. The game-cluster interval for the 90–100% bin spans 4.45–95.55%. The high-confidence empirical forecasts were overconfident on these data. [Calibration gaps and game-cluster uncertainty](windows-reliability.ndjson.gz)

## Defense rank tie correction

The first evaluation compared floating-point representations of equal-game means. Teams with the same rational mean but different within-game player credits sometimes received different ranks. Independent review identified six changed admissions in the four- and eight-week rank arms. The successor computes each team’s exact equal-game mean from integer credits, preserves true ties, then applies the registered quartile boundaries. The original forecasts and their hash remain available in the owner replay. [Initial independent discrepancy](qa-adverse-rank-ties.json) · [Full two-edition comparison](windows-rank-tie-audit.json)

Comparison of all 2,091,680 original offer/method pairs found 1,750 changed displayed percentiles across 1,008 offers. Admissions increased in 27 rows and decreased in 11, affecting 33 distinct offers. Of these 38 changes, 26 occurred in the pre-slate edition and 12 in the later archive. Four abstention explanations changed while forecast availability stayed the same. Every shared forecast retained its exact point and probabilities. The independent reference verified all 14,899 available four/eight/twelve-week percentiles and gates and checked 404 offers across nine arms for points and tail probabilities. All corrected comparisons matched. [Independent reference and verified source hashes](qa-windows.json)

The owner package reconstructs both prediction editions from minimized private sources. The stable original offer index SHA-256 is `e4f0148617e76669be024f40c3b5fb5a6bbd2da9b741ba06f89b43ac04dc975c`. The initial forecasts have SHA-256 `65f7a1aca0a1b462c5d3b4fe7c2f5bd16e758cc0bcdb09e1dbd7178951f82d37`. The corrected forecasts have SHA-256 `d4936d9a4ac42265f69422f7e5aaf21d142b5593412274263273b53be7f153a4`. Exact thresholds and memberships remain owner-only. [Executable forecast replay](../../lab/s77_windows.py) · [Executable edition comparison](../../lab/s77_windows_ties.py)
