# Authorized fits and remaining C review

The owner authorized both original one-fit proposals on December 5, 2026. The Lab recorded first observation at 11:25:00 UTC. Both original input populations reconciled. The Lab has spent **zero fits** on these data. Its renewed request at 11:31:23 UTC identifies both proposals and asks C to check its private model inventory. Each can proceed separately as soon as its original gates pass. [Owner authorization](owner-authorization.json) · [Immutable source bindings and gate states](fit-authority.json) · [Request to Session C](https://github.com/NickNicky19/NFL-matchup-context-lab/issues/1#issuecomment-7437243279)

## Receiving-yard numerical correction

| 2026 population | Original provider opportunities | Both features available | Known numeric across all cases | Known with both features | Statistical DNP | Unresolved |
|---|---:|---:|---:|---:|---:|---:|
| W6–8 training | 963 | 436 | 874 | 413 | 77 | 12 |
| W9 fixed diagnostic | 345 | 179 | 305 | 168 | 27 | 13 |
| W10–12 exposed replication | 1,042 | 579 | 943 | 544 | 75 | 24 |

The 544 matched replication cases cover 227 athletes and 43 games. On those cases raw provider MAE was 19.9061 yards, compared with 19.9459 for tactical, 20.1395 for equal-game peer, 20.1518 for half Classic, 20.4805 for full Classic and 19.9683 for the saved median. Across 943 numeric outcomes, substituting raw whenever a method lacked its own inputs gave MAEs of 14.4256 for raw, 14.4528 for tactical and 14.5594 for equal-game peer (rounded). This tests the saved controls. The authorized ridge coefficients and their prospective effects have yet to be observed.

The 413 jointly known training rows have full rank under the pinned two-input, no-intercept, training-RMS-only scaling. The canonical hashes of the separate 8,664-row predictor and label files matched their original proposals. All qualified joint-feature rows had earlier-week cutoffs. No receiving-yard row in this source supplies authenticated original point issuance time. Prospective issue still needs a clock-matched comparator and pregame witness. [Exact ridge protocol](../audit5/advanced-fit-request.json) · [Full fold metrics, fallback and support counts](fit-preflight.json)

## Reception probability calibration

| 2026 population | Original offers | Available local probability | Positive-use decisive | Unique athlete-games | Games |
|---|---:|---:|---:|---:|---:|
| W5–8 training frame | 810 | 735 | 708 | 360 | 42 |
| W9 diagnostic | 284 | 282 | 271 | 141 | 15 |
| W10–12 exposed replication | 857 | 857 | 823 | 417 | 41 |

W5 has no earlier qualifying local law. The 708 training decisions therefore come from W6–8. Each athlete-game contributes exactly one unit of training weight, shared across its qualified offers. The comparison below uses the 823 jointly available positive-use decisive original offers in the replication period. The native scoring convention weights each forecast opportunity once. AUC retains half credit for ties. The no-push two-class sum Brier is twice the binary Over Brier.

| Saved control | Binary Brier | Natural-log loss | Over AUC | Mean P(Over) minus observed Over |
|---|---:|---:|---:|---:|
| Neutral 0.50 | 0.250000 | 0.693147 | 0.5000 | +0.07351 |
| Earlier category prevalence | 0.246396 | 0.685931 | 0.4951 | +0.04081 |
| Local provider-error law | 0.246544 | 0.687980 | 0.5775 | +0.04847 |
| Fixed half contraction | 0.244620 | 0.682391 | 0.5775 | +0.06099 |

Contraction reduced Brier but increased the average Over bias relative to the local law. At W9 the contracted Brier of 0.250173 was worse than neutral. The same-sign local and contracted odds preserve their order. Across all 1,874 supported reception offers, 958 athlete/game/origin/provider groups could be checked for internal consistency, and 49 groups supplied more than one threshold. Their saved Over probabilities decreased weakly as thresholds rose. A half-point Under probability uses the exact complement on the same positive-use condition. No archived statistic in this comparison establishes market action, venue settlement or joint-list probabilities. [Original calibration contract](../section79/fit-request.json) · [Prior overlap review](../section80/fit-review.json)

## Execution and cold replay

The offline readiness check runs without fitting. Its four positional inputs are the original predictor, outcome, local forecast and grade archives. The fifth argument is a new output file for comparison to this release.

```sh
python -m lab.s81_fits "$PREDICTORS" "$OUTCOMES" "$LOCAL_FORECASTS" "$GRADE_JOIN" "$NEW_OUTPUT"
```

The owner-local runner selects the original proposal by name. The integration writer must authenticate a concrete C disposition, bind its body SHA-256 and proposal SHA-256 into the accepted gate, and supply those original bytes. The current gate value for each is null. A saved equivalent triggers reuse review. No manual flag substitutes for a reviewed C receipt.

```sh
python -m lab.s81_fits_run ridge "$OWNER_EVIDENCE_ROOT" --c-receipt "$C_RIDGE_RECEIPT"
python -m lab.s81_fits_run calibration "$OWNER_EVIDENCE_ROOT" --c-receipt "$C_CALIBRATION_RECEIPT"
```

Execution uses one offline process and one CPU thread under the original 60 CPU-second, 256 MiB RAM and 32 MiB output ceilings. The calibration also has a 120-second wall limit. A persistent, exclusively created consumption record precedes the solve. An interrupted charged run retains that record. A completed run verifies the saved canonical outputs on retry. Independent high-precision stationary-condition checks certify the solution to each convex objective. Signed ridge coefficients remain unrestricted. For the calibration, the intercept is the log-odds offset, the contraction slope is bounded to [0,1], and both receive the original fixed penalty toward (0,0.5). A zero slope produces exact ties. Affine contraction can change preferred side and calibration without changing fixed-side rank at a positive slope. All actual feature matrices, coefficients and predictions stay in owner-private storage.

The pending C question is whether it has an authenticated equivalent for either specific target, feature, decision origin, qualification mask and original recipe. If so, identify its durable revision, grade contract, row availability and permitted reuse. Otherwise attest to clearance for that exact single Lab fit. The broad historical overlap with C’s H1 residual, H2 law and direct-threshold work has been documented. The owner’s original approval remains effective for both unchanged specifications.
