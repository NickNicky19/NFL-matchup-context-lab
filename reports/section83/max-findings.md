# Does the count-conditioned maximum distribution predict sportsbook Overs?

The unchanged maximum distribution did **not** improve WR/TE longest-reception probabilities over the strongest eligible control at authentic October lines. The mean binary Brier score was **0.296155**, versus **0.234653** for Section 82 player history with league shrinkage and **0.250000** for neutral. Its fixed-side first six produced the same 70 wins as the other methods. Its own Over policy produced five fewer wins than the player control. These are development results from two exposed weeks. The registered conditions for a separate future shadow issue failed. [Registration](max-registration.json) · [Immutable pre-score readback](max-registration-readback.json)

## What entered the comparison

The sportsbook archive evidenced Overs at full-game half-point lines. Section 82 retained the unique latest observation per offer within 24 hours ending 30 minutes before kickoff. A game-specific observation does not establish continued availability or a simultaneous weekly board. All 308 in-scope offers were reopened with their original identities. The sample contains 197 longest-reception offers for WR/TEs, 42 longest completions for QBs and 69 longest rushes for RBs. The authenticated sources do not establish a selectable Under, a matched two-sided price, native settlement or a PrizePicks entry. The original law covered neither RB longest receptions nor QB longest rushes.

The previously registered model uses at most eight earlier same-team, same-role appearances under its incumbent eligibility rule. With at least three games containing a relevant opportunity and ten total plays, it averages the conditional chance of exceeding the line over the observed positive play counts. Each count uses the empirical distribution of earlier signed play yards. For the 72 supported WR/TE player-games, 22 included negative-yard plays and 14 included zero-yard plays. The probability is conditional on a qualifying play. It does not estimate that a player will record a completion, catch or rush.

The native law covered **251 of 308 offers**. The other 57 comprised 29 below the ten-play minimum, eight below three games with a qualifying play and 20 without the original incumbent eligibility. Every supported distribution and its mean matched its archived Section 67 forecast. Repeated book observations shared one unit of weight per player-game-target for probability and yardage metrics. A separate join against the archived period census agreed with all 305 known credited maxima, player roles, teams and opponents, including the documented LA/LAR alias. Three RB offer rows lacked qualified positive-use outcomes in both editions. All original joins, clocks and source digests are bound in the [registration](max-registration.json).

## Probability and numerical results

The table shows Brier scores on the same native-support population within each row. Lower scores are better. The WR and TE rows are components of the first row.

| Target | Supported / offered | Supported player-games | Count-conditioned | Earlier game maxima | Player + league shrinkage | League | Neutral |
|---|---:|---:|---:|---:|---:|---:|---:|
| WR/TE longest reception | 151/197 | 72 | 0.296155 | 0.309573 | **0.234653** | 0.260674 | 0.250000 |
| WR longest reception | 98/129 | 46 | 0.263394 | 0.290980 | **0.233382** | 0.257482 | 0.250000 |
| TE longest reception | 53/68 | 26 | 0.354117 | 0.342468 | **0.236900** | 0.266322 | 0.250000 |
| QB longest completion | 40/42 | 25 | 0.354350 | 0.367122 | 0.318941 | 0.298349 | **0.250000** |
| RB longest rush | 60/69 | 35 | **0.227247** | 0.263476 | 0.286615 | 0.299275 | 0.250000 |

The primary population comprised 71 athletes in 13 distinct games across Weeks 6 and 7. Each interval below comes from 10,000 paired whole-block bootstrap resamples with a Bonferroni adjustment across the four primary comparisons. A positive difference means greater error for the count-conditioned law. Two week blocks provide little information about future-week uncertainty.

| Reference | Difference in Brier | Adjusted 98.75% game interval | Adjusted 98.75% week interval |
|---|---:|---:|---:|
| Earlier game maxima | −0.013418 | [−0.042799, 0.019070] | [−0.024346, −0.012602] |
| Player + league shrinkage | +0.061503 | [0.008621, 0.110721] | [−0.122248, 0.075215] |
| League | +0.035481 | [−0.022937, 0.089634] | [−0.176983, 0.051337] |
| Neutral | +0.046155 | [0.006727, 0.082074] | [−0.043846, 0.052872] |

The count-conditioned law assigned 51.83% mean Over probability against 44.21% observed, with AUC 0.4741. One TE outcome received zero predicted probability, yielding infinite natural-log loss. The player control assigned 46.54%, with AUC 0.6175 and log loss 0.661362. WR/TE point MAE was 11.034 yards for the count-conditioned law and 9.523 yards for the player control. A separate QB case also gave the count-conditioned law infinite log loss. On all 197 WR/TE offers, falling back to the player control whenever the native law lacked support yielded Brier 0.277113 against 0.232831 for using the player control throughout.

RB longest rush had the most favorable secondary result. Its Brier improvement over neutral was 0.022753. The descriptive 95% interval for count minus neutral was [−0.081010, 0.044438] under game resampling and [−0.149141, −0.010904] under week resampling. The game interval includes adverse outcomes. Selecting RB after comparison would require a separate future hypothesis. [All scores, numerical errors, reliability bins, uncertainty and coverage](max-results.json)

## First-six Over selections

Each sampled book and game had six requested slots, one athlete per list, with exact-rational score ordering and frozen tie rules. Across the 57 scoped book-game lists there were 342 requested WR/TE slots. These lists overlap across books.

| WR/TE policy | Method | Wins | Losses | Unfilled | Confirmed wins per requested slot |
|---|---|---:|---:|---:|---:|
| Fixed-side ranking on common support | Count-conditioned or player control | 70 | 81 | 191 | 20.47% |
| Own policy, Over probability above 0.50 on common support | Count-conditioned | 30 | 46 | 266 | 8.77% |
| Same own-policy rule | Player control | 35 | 25 | 282 | 10.23% |
| Own policy with registered fallback on whole board | Count-conditioned | 58 | 55 | 229 | 16.96% |
| Whole-board own policy | Player control | 63 | 34 | 245 | 18.42% |

On common support there were zero DNPs, pushes or unknowns in the primary selections. The count-conditioned and player methods changed the fixed-side order of 31 lists and changed membership in zero. Only two fixed-side lists filled all six, and neither hit all six. Under the complete policy, 41 lists changed membership. Relative to the player control the count-conditioned law filled 16 more slots and won five fewer. Its paired difference in wins per requested slot was −0.01462, with descriptive 95% intervals [−0.06667, 0.03509] over games and [−0.01923, 0.03333] over weeks. On DraftKings alone the fixed-side methods scored 14 wins in 38 filled of 78 requested, and the complete policies scored seven in 19 filled for the count-conditioned law and six in 16 for the player control. Individual-book results, whole-board sensitivities, coverage, known-loss counts and all-six states are in the [full results](max-results.json).

## Decision and replay scope

Retain the original maximum distributions and their existing obligations. The primary comparison failed the registered 0.005 Brier advantage against all four controls, the game- and week-adjusted interval criteria, and the finite-log-loss requirement. This evaluation supplies no separately witnessed future issue, selectable Under or fitted model. The archive can reproduce 50 probability/point summaries, 250 reliability bins, 200 paired effects and 680 selection summaries from the permitted anonymous sufficient records, including the 4,540 private order commitments. Reconstructing the original term and credited-play joins additionally requires the restricted Section 82 publisher inputs and the Section 67 play archive. [Public aggregates for the research view](max-site.json) · [Frozen protocol and source bindings](max-registration.json)
