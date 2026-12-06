# Two authorized fits at the original frozen historical targets

The single receiving-yard residual ridge reduced exposed replication MAE from **19.906121 to 19.885135 yards** on 544 jointly supported cases. Its gain was 0.020986 yards and both paired intervals included zero. RMSE changed from 27.499926 to 27.498905 yards. The magnitude falls below the original prospective 0.25-yard practical criterion.

The single reception calibration reduced binary Brier from fixed contraction **0.244620 to 0.243675** on 823 decisions, and natural-log loss from 0.682391 to 0.680613. The Brier gain was 0.000945, below the original prospective 0.002 criterion against the strongest control. Its adjusted game interval included zero. It also scored below earlier prevalence and neutral in replication. The W9 diagnostic lost to both those controls. Neither experiment established prospective improvement.

## Exact experiments and historical boundaries

Both original solver artifacts are scored without retraining. C's independently supplied private clearances, actual consumption, resource receipts, pinned protocols and their exact inputs have separate bindings. The receiving-yard fit used 413 W6–8 cases, followed by 168 W9 diagnostic cases and 544 W10–12 exposed replication cases. Reception calibration used 708 W6–8 decisions within the registered W5–8 frame, then 271 W9 and 823 W10–12. Training estimates, diagnostics and replication are separately exposed in the numerical appendix. The historical provider and quote availability clocks retain their earlier qualification limits. [Pinned ridge protocol](../audit5/advanced-fit-request.json) · [Pinned reception protocol](../section79/fit-request.json) · [Complete outputs and hashes](fit-results.json)

The point fit uses signed tactical-minus-provider and equal-game-peer-minus-provider features. Training-only RMS scaling, penalty one and no intercept remain fixed. Both fitted coefficients were negative. The point correction is small and reverses the old feature contributions where supported. The calibrated probability uses the frozen local residual law's logit, one constrained penalized solve and normalized athlete/game training weights. Its positive slope preserves within-category, fixed-side ranking. The intercept changes the point at which the selected side crosses one-half. Full-precision coefficients and predictions remain in owner-private storage.

## Receiving-yard numerical comparison

| Method | Numeric cases | MAE yards | RMSE yards | Forecast minus actual |
|---|---|---|---|---|
| authorized-fit | 544 | 19.885135 | 27.498905 | -0.317831 |
| none | 544 | 19.906121 | 27.499926 | -0.309246 |
| half | 544 | 20.151783 | 27.853583 | -0.467224 |
| full | 544 | 20.480496 | 28.371357 | -0.625901 |
| tactical | 544 | 19.945937 | 27.544199 | -0.115827 |
| equal_game | 544 | 20.139504 | 27.707510 | -0.292371 |
| median | 544 | 19.968254 | 27.552875 | -0.262849 |

These 544 cases cover 227 athletes and 43 games across three weeks. The entire replication frame contained 1,042 literal opportunities. Of those, 579 supported both residual features. Among the supported opportunities, 31 were statistical DNPs and four remained unknown. The full policy retains raw provider on 463 opportunities without both features. It produced 943 numerical grades, 75 DNPs and 24 unknowns. Full-policy MAE was 14.413535 against raw 14.425642. It is a different denominator from the 544-case supported comparison.

| Paired MAE, fit minus raw | 95% game interval | 95% week interval |
|---|---|---|
| -0.020986 | [-0.061546, +0.019362] | [-0.062297, +0.007594] |

The ridge protocol uses 10,000 paired whole-game resamples and whole-week resamples, seed 20261203, with one numerical primary comparison. The other numerical controls and fallback masks are retained as descriptive comparisons. No probability distribution was produced for this point model.

## Reception probability quality

The primary score convention gives one unit to each original offer, as in the original saved-law control reports. A separate athlete/game-weighted score averages repeated presentations within that event. The latter is also the original training-weight convention. Neither presentation creates extra independent NFL games. Binary Brier is the squared Over probability error; the two-class sum convention equals twice that value. Natural-log loss, AUC, mean probability, observed frequency, reliability bins and fixed confidence groups are retained.

| Period | Method | Decisions | Binary Brier | Natural-log loss |
|---|---|---|---|---|
| train | authorized-fit | 708 | 0.243125 | 0.679388 |
| train | s79-local-residual-v1 | 708 | 0.244261 | 0.682331 |
| train | s79-local-residual-half-v1 | 708 | 0.243607 | 0.680314 |
| train | earlier-category-prevalence | 708 | 0.250433 | 0.694013 |
| train | neutral-050 | 708 | 0.250000 | 0.693147 |
| diagnostic | authorized-fit | 271 | 0.250101 | 0.693270 |
| diagnostic | s79-local-residual-v1 | 271 | 0.257105 | 0.708107 |
| diagnostic | s79-local-residual-half-v1 | 271 | 0.250173 | 0.693456 |
| diagnostic | earlier-category-prevalence | 271 | 0.248650 | 0.690447 |
| diagnostic | neutral-050 | 271 | 0.250000 | 0.693147 |
| historical_replication | authorized-fit | 823 | 0.243675 | 0.680613 |
| historical_replication | s79-local-residual-v1 | 823 | 0.246544 | 0.687980 |
| historical_replication | s79-local-residual-half-v1 | 823 | 0.244620 | 0.682391 |
| historical_replication | earlier-category-prevalence | 823 | 0.246396 | 0.685931 |
| historical_replication | neutral-050 | 823 | 0.250000 | 0.693147 |

The replication population has 207 athletes and 41 games. Its 857 qualified probabilities yielded 823 positive-use decisions. The 34 other observations retain their own participation and outcome states. Mean predicted Over exceeded observed Over by 0.049643 for calibration, compared with 0.060992 for contraction. The AUC for local residual, contraction and calibration was identically 0.577533. The fixed monotone transformation improved these observed probability errors while preserving discrimination. With equal athlete/game score weights, calibration Brier was 0.243749 and contraction was 0.244663.

| Primary reference | Paired Brier difference | 98.333% game interval | 98.333% week interval |
|---|---|---|---|
| s79-local-residual-half-v1 | -0.000945 | [-0.002618, +0.000846] | [-0.001640, -0.000485] |
| earlier-category-prevalence | -0.002722 | [-0.010075, +0.005582] | [-0.008001, +0.003109] |
| neutral-050 | -0.006325 | [-0.013674, +0.001886] | [-0.012242, -0.000470] |

The three fixed primary probability references share a Bonferroni family. Each interval uses 10,000 paired whole-game or whole-week samples, seed 20261203. Only three replication weeks contribute. All gain decisions remain developmental.

The source-qualified original C H1 controls have a smaller registered intersection. On 255 matched replication decisions, calibration Brier was 0.240666 versus 0.261138 for C's no-adjustment calibrated H1 law. The difference was −0.020473, with descriptive game interval [−0.036200, −0.005046] and week interval [−0.033303, −0.005133]. C H1 raw and direct controls, current-season and prior-season reception controls, and original player mixtures are available on their own exact intersections. Their individual absolute scores in the appendix must be paired with the same-case differences. The authenticated Section 81 source/horizon contracts remain controlling. These comparisons do not consume or reproduce C's private v2 model and do not establish future superiority over C. [Section 81 saved source verification](../section81/saved-source-verification.json)

## Exact-line directions and first six

The historical selection consequence is a reconstruction on the existing Section 80 board. It uses the unchanged eligibility, scales, one-athlete rule, native Website ranking, exact rational comparison and declared tie machinery. The strict two-sided frame is separate from the broader statistical board. Both are retained for W9 diagnostic and W10–12 replication. The original published Website selections retain their original audit identity.

Each replication policy is asked for six selections in each of W10, W11 and W12, even if a category and method cannot fill them. The table below is the broader statistical comparison on the same candidate board, 267 reception offers and 245 receiving-yard offers. Side choice is fixed to the Website side pool in the ranking comparison. Complete policies select their own sides. All ties, DNPs, unknowns and unfilled slots remain in the appendix.

| Category | Comparison | Side | Method | Requested | Filled | Wins | Losses | DNP | Unknown | Unfilled |
|---|---|---|---|---|---|---|---|---|---|---|
| rec | ranking-only | over | authorized-fit | 18 | 18 | 8 | 9 | 1 | 0 | 0 |
| rec | ranking-only | under | authorized-fit | 18 | 18 | 12 | 6 | 0 | 0 | 0 |
| rec | ranking-only | over | website | 18 | 18 | 8 | 10 | 0 | 0 | 0 |
| rec | ranking-only | under | website | 18 | 18 | 12 | 5 | 0 | 1 | 0 |
| rec | ranking-only | over | raw-provider | 18 | 18 | 6 | 10 | 1 | 1 | 0 |
| rec | ranking-only | under | raw-provider | 18 | 18 | 12 | 5 | 0 | 1 | 0 |
| rec | ranking-only | over | contracted-residual | 18 | 18 | 8 | 9 | 1 | 0 | 0 |
| rec | ranking-only | under | contracted-residual | 18 | 18 | 12 | 6 | 0 | 0 | 0 |
| rec | complete-policy | over | authorized-fit | 18 | 18 | 10 | 7 | 1 | 0 | 0 |
| rec | complete-policy | under | authorized-fit | 18 | 18 | 12 | 6 | 0 | 0 | 0 |
| rec | complete-policy | over | website | 18 | 18 | 8 | 10 | 0 | 0 | 0 |
| rec | complete-policy | under | website | 18 | 18 | 12 | 5 | 0 | 1 | 0 |
| rec | complete-policy | over | raw-provider | 18 | 18 | 10 | 6 | 1 | 1 | 0 |
| rec | complete-policy | under | raw-provider | 18 | 18 | 12 | 5 | 0 | 1 | 0 |
| rec | complete-policy | over | contracted-residual | 18 | 18 | 10 | 7 | 1 | 0 | 0 |
| rec | complete-policy | under | contracted-residual | 18 | 18 | 12 | 6 | 0 | 0 | 0 |
| rec_yd | ranking-only | over | authorized-fit | 18 | 18 | 11 | 7 | 0 | 0 | 0 |
| rec_yd | ranking-only | under | authorized-fit | 18 | 18 | 12 | 4 | 0 | 2 | 0 |
| rec_yd | ranking-only | over | website | 18 | 18 | 7 | 9 | 2 | 0 | 0 |
| rec_yd | ranking-only | under | website | 18 | 18 | 12 | 5 | 0 | 1 | 0 |
| rec_yd | ranking-only | over | raw-provider | 18 | 18 | 10 | 7 | 1 | 0 | 0 |
| rec_yd | ranking-only | under | raw-provider | 18 | 18 | 12 | 4 | 0 | 2 | 0 |
| rec_yd | ranking-only | over | contracted-residual | 18 | 18 | 11 | 7 | 0 | 0 | 0 |
| rec_yd | ranking-only | under | contracted-residual | 18 | 18 | 9 | 7 | 0 | 2 | 0 |
| rec_yd | complete-policy | over | authorized-fit | 18 | 18 | 12 | 6 | 0 | 0 | 0 |
| rec_yd | complete-policy | under | authorized-fit | 18 | 13 | 8 | 4 | 0 | 1 | 5 |
| rec_yd | complete-policy | over | website | 18 | 18 | 7 | 9 | 2 | 0 | 0 |
| rec_yd | complete-policy | under | website | 18 | 18 | 12 | 5 | 0 | 1 | 0 |
| rec_yd | complete-policy | over | raw-provider | 18 | 18 | 10 | 7 | 1 | 0 | 0 |
| rec_yd | complete-policy | under | raw-provider | 18 | 15 | 9 | 5 | 0 | 1 | 3 |
| rec_yd | complete-policy | over | contracted-residual | 18 | 18 | 10 | 8 | 0 | 0 | 0 |
| rec_yd | complete-policy | under | contracted-residual | 18 | 18 | 12 | 4 | 0 | 2 | 0 |

Calibration changed preferred direction on 53 of 857 replication offers, compared with the original local residual law. In the qualifying comparison pool its More first-six wins were 8/18 when only ordering changed and 10/18 under the complete policy. Less wins were 12/18 in each mode. These matched the fixed-contraction first-six totals. Every separate More and Less list had the same full order as the uncalibrated local residual law when its side pool was fixed. The mixed order can change because the intercept shifts relative confidence between sides. The expanded case record retains all full orders and membership commitments.

The ridge's broad replication More comparison earned 11/18 under fixed-side ordering, against raw 10/18, and 12/18 under the complete policy against raw 10/18. Its complete Less policy filled 13/18 slots and won eight, compared with raw 15/18 filled and nine wins. The Website policy won 7/18 More and 12/18 Less in this reconstructed category-specific population. All first-six advantages are secondary, with overlapping selections and nominal uncertainty. The primary numerical improvement was too small and inconclusive. Category-specific six-pick lists cannot be summed into a mixed-board portfolio.

The strict two-sided replication reception frame had five offers; its fixed-side More list filled zero of 18 slots and Less filled two. Receiving yards had eight offers; fixed-side More filled five slots and Less one. These capacities do not support a strong venue-selection conclusion. The broader retained numbers are statistical-threshold research and retain the historical quote-clock limitations. No no-vig comparator was fabricated from missing prices. Native settlement, entry eligibility, returns and a six-leg success probability need their own evidence.

## Disposition and replay

Both allowances are consumed once. Preserve the fitted artifacts and their complete original comparisons, and allow only their already registered future shadow tests. The original practical and uncertainty gates have not been satisfied. No incumbent replacement is qualified. No third fit, search, changed weighting or outcome-selected threshold was used.

Run the following from the audited implementation with the permitted private evidence root, an output report directory, and a separate private output directory.

```bash
python -m lab.s84_evaluate EVIDENCE_ROOT REPORT_DIRECTORY PRIVATE_OUTPUT
```

The command verifies the original four input locks, saved control binding, original case counts, each canonical fit consumption record and output hash. It rescales and scores the saved predictions, produces paired intervals and reconstructs selections. It calls no fitted-model solver. The exact original quote and source bodies remain under their authorized access contracts. Independent cold replay and upstream authentication have separate scopes.
