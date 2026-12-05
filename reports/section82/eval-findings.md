# Exact-line forecast comparisons

## September weekly decisions

Player history improved the numerical forecasts in all four categories on the registered DraftKings board. It also reduced historical Brier against position-level league history. It still scored worse than neutral 0.50 and the matched bookmaker reference, and it produced fewer correct ordinary directions. These two development weeks add no witnessed prospective slates. [Registration](registration.json) · [Probability results](eval-probability.json) · [Selection results](eval-selection.json)

At the separate Week 2 and Week 3 Sunday 12:30 Eastern cutoffs, 480 full-game offers had a recent matching observed line on both sides. They represented 207 athletes in 29 games. Of those offers, 464 were decisive, 10 had confirmed statistical nonappearances and six remained unresolved. The source records opening and closing phase observations. Continuous availability until the cutoff remains unverified. Both predictors used the preceding complete 2025 positive-offense season as fixed donors. The player method shrank earlier same-role personal history toward league history with eight league pseudo-observations. Of 480 forecasts, 417 had sufficient personal history and 63 used the league fallback. The model used zero new fits. [Coverage and numerical errors](eval-coverage.json) · [Source qualification](propline-outcomes.json)

| September DraftKings result | League history | Player with shrinkage | Neutral |
|---|---:|---:|---:|
| Binary Brier on 464 decisions | 0.267320 | 0.258961 | 0.250000 |
| Natural-log loss | 0.747541 | 0.716630 | 0.693147 |
| AUC for Over | 0.536361 | 0.531293 | 0.500000 |
| Mean predicted Over | 33.19% | 40.73% | 50.00% |
| Observed Over | 43.75% | 43.75% | 43.75% |
| Correct ordinary directions | 263 of 464 | 251 of 464 | Abstains on equality |

The three primary comparisons used paired whole-game and whole-week bootstraps with 10,000 draws, seed 81051 and a two-sided Bonferroni family of three. The player-minus-league Brier difference was −0.008359. Adjusted intervals were [−0.032458, 0.016240] by game and [−0.021158, 0.007953] by week. The improvement in average probability error coexisted with a slight decrease in discrimination.

| First-six comparison, 12 requested slots per method and side | League record | Player record | Player minus league wins per slot |
|---|---|---|---:|
| Fixed Over pool, ordering only | 7W, 3L, 1 DNP, 1 unknown | 3W, 8L, 1 unknown | −4/12 |
| Fixed Under pool, ordering only | 7W, 4L, 1 DNP | 8W, 4L | +1/12 |
| Complete Over policy, primary | 7W, 3L, 1 DNP, 1 unknown | 4W, 8L | −3/12 |
| Complete Under policy, primary | 7W, 4L, 1 DNP | 8W, 4L | +1/12 |

Every requested slot was filled. No first-six list in this table hit all six. On the complete-policy comparisons, each method saw the same board and chose its own side and order. The methods shared two Over selections and three Under selections across the two weeks. The adjusted per-slot game interval was [−0.7500, 0.2500] for Overs and [−0.4167, 0.5833] for Unders. Corresponding week intervals were [−0.3333, −0.1667] and [0, 0.1667]. Two observed weeks substantially limit week-level inference.

| September numerical target | Graded athlete-game statistics | League MAE | Player MAE | League RMSE | Player RMSE |
|---|---:|---:|---:|---:|---:|
| Passing yards | 29 | 60.890 | 54.860 | 80.842 | 69.305 |
| Receptions | 184 | 1.765 | 1.556 | 2.390 | 2.044 |
| Receiving yards | 166 | 20.562 | 19.225 | 27.580 | 24.483 |
| Rushing yards | 85 | 19.133 | 17.715 | 26.783 | 23.271 |

Price-based probabilities require two authenticated American price observations on the same book, time, side-pair, variant, full-game period and half-point line. On 463 such DraftKings decisions the proportional no-vig Brier was 0.249946 versus the player's 0.259306. Holding the same priced board available to each policy, its six-Over record was 6–6 and six-Under record was 5–6 with one unknown across the two weeks. Across eleven sportsbooks, 3,490 scored price pairs represented 911 distinct athlete-game statistics, 270 athletes and 30 games. Giving each statistic equal weight after averaging its book-specific losses produced market Brier 0.247153 and player Brier 0.257747. Player minus market was +0.010594, with secondary game interval [−0.001520, 0.023389] and week interval [0.009376, 0.011846]. Financial return and native settlement lack the required observations. [Paired pricing results](eval-probability.json)

The full release evaluates 3,680 recent two-sided weekly terms, 13,373 game-specific ordinary terms and 2,354 separate game-specific inclusive milestones. These frames overlap. A milestone at N requires at least N and permits only the documented affirmative side. Alternative venue types, exact cutoffs, game-specific and weekly terms, numerical outcomes, funding and settlement each retain their own scope. The September second grade edition preserved the forecast and order hashes. Confirmed player/game roles and play credits qualified twelve additional underlying numerical values and authenticated terminal rosters established 37 DNPs. Twenty-seven underlying statistics remain unresolved. The first edition and every affected classification remain in the owner evidence. [Source amendments](propline-amendment-impact.json)

## October Over-only decisions

A separate publisher supplied Over-only best-price anchors in Weeks 6–7. Official identity reconciliation and the registered K−30 cutoff yielded 1,100 sportsbook terms covering 178 athletes and 13 games. Their final grades were 533 above and 539 below the quoted thresholds. Two terms had an undefined player maximum and 26 lacked qualified positive-use evidence. An observed value below the threshold is a losing Over. No corresponding selectable Less side is inferred. The price-selection characteristics and unknown historical market size limit generalization to other books, slates and sides. [October registration](eval-october-registration.json) · [October results](eval-october.json)

Equal weighting of the 651 underlying athlete-game targets represented by 1,072 graded book terms gave league Brier 0.277420 and player Brier 0.259745. The secondary game interval on their difference was [−0.034404, −0.000818]. Neutral scored 0.250000. On DraftKings, across 13 separate per-game boards, player ordering of the fixed Over pools yielded 38 wins versus 34 in 78 requested slots, one unknown each. The own-policy player method delivered 32 wins in 64 filled slots against league's 25 in 55 filled slots. Both requested 78 slots and had one unknown. All-hit lists numbered zero. The extra nine filled slots contribute to the own-policy difference. These are asynchronous per-game boards.

| Actual-line October maximum, distinct statistical target denominator | Targets | Prior league Brier | Player Brier |
|---|---:|---:|---:|
| Longest QB completion | 26 | 0.297265 | 0.321451 |
| Longest WR reception | 66 | 0.24287 | 0.23374 |
| Longest RB reception | 23 | 0.26863 | 0.27447 |
| Longest TE reception | 34 | 0.26425 | 0.23107 |
| Longest RB rush | 39 | 0.28743 | 0.28007 |
| Longest QB rush | 20 | 0.21593 | 0.23611 |

The aggregate longest-reception game interval included zero. Position and target comparisons are exploratory. Each maximum is conditional on an eligible credited play. Both original and revised grade editions retain the same forecasts. Correct reconciliation of the LA/LAR team abbreviations recovered 81 term labels. The owner-scoring capsule reproduces the October aggregate from anonymized derived probabilities, outcomes and ordered list statistics. Source requalification requires retrieving the original publisher edition and restricted evidence. [Grade edition comparison](eval-october-amendment.json)

Continue the frozen prospective policies and retain the same-clock market and neutral controls. These historical results support neither a new production ranking nor a claim of reliable six-pick or financial success. The literal original Website and A/B/C forecast bodies have no qualified same-book, same-horizon matches in these reconstructed comparisons.
