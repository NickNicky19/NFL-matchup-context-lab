# Can the saved H1 probabilities beat neutral after correcting excessive confidence?

Both fixed controls reduced loss against the original full-strength calibrated C law on 2,242 common W9–12 results. Centering each probability on the same category's probabilities in other games of its original slate, then halving its deviation, reduced binary Brier from 0.282961 to **0.253826**. The reduction was consistent across leave-one-week-out analyses. Neutral 0.50 still scored 0.250000. The centered control's paired difference versus neutral was +0.003826, with a family-adjusted game interval of [-0.001216, +0.009151]. Neither candidate earned the registered criterion for a prospective recommendation.

The research frame contains 2,303 saved full-game, half-point offers across 284 players and 56 NFL games in one season. C constructed the residual banks on W6–7 and calibrated eligible categories on W8. This study held those probabilities fixed. The 2,301 emitted C residual laws remain distinct from two historical source fallbacks without a law. All 2,242 definitive final grades have all four primary probability estimates. Another 55 were statistical DNPs and six remained unknown. Exact historical paired market prices, action qualification and venue settlement were unavailable. All three grade editions and source horizons were preserved. [Study registration](probability-registration.json) · [Source revisions and clocks](probability-results.json)

## Fixed candidates and matched results

The first candidate moves each saved full-strength P(Over) halfway toward 0.50. It has the same direction and ordering as its input. The second uses half the difference between the submitted probability and the mean of the other games' probabilities in the same category and original issue, added to 0.50. It qualified a same-category anchor for all 2,301 source laws. Neither rule had access to any target outcome, later issue, target-game anchoring probability or price. No coefficients were fit. The historical H1 scores and distribution defects were known before this protocol was committed.

| Probability arm | Original Brier, 1,960 | First correction, 2,198 | Final Brier, 2,242 | Final natural-log loss | Final mean Over | Final AUC |
|---|---:|---:|---:|---:|---:|---:|
| C full calibrated | 0.267758 | 0.280070 | 0.282961 | 0.775897 | 57.73% | 0.5174 |
| C no-adjustment calibrated | 0.261676 | 0.271657 | 0.273648 | 0.747860 | 56.99% | 0.5287 |
| Half deviation from 0.50 | 0.250806 | 0.256928 | 0.258369 | 0.710669 | 53.86% | 0.5174 |
| Other-game category centering and half deviation | 0.252042 | 0.253262 | 0.253826 | 0.701059 | 49.99% | 0.5132 |
| W6–7 prior category rate | 0.248965 | 0.254258 | 0.254810 | 0.702858 | 52.89% | 0.5056 |
| Neutral 0.50 | 0.250000 | 0.250000 | 0.250000 | 0.693147 | 50.00% | 0.5000 |

| Prespecified paired comparison | Difference in Brier | 99% game interval | Natural-log difference |
|---|---:|---:|---:|
| Half deviation from 0.50 minus C full calibrated | -0.024592 | [-0.032025, -0.017362] | -0.065228 |
| Other-game category centering and half deviation minus C full calibrated | -0.029134 | [-0.039880, -0.018409] | -0.074838 |
| Half deviation from 0.50 minus Neutral 0.50 | +0.008369 | [+0.001604, +0.015136] | +0.017521 |
| Other-game category centering and half deviation minus Neutral 0.50 | +0.003826 | [-0.001216, +0.009151] | +0.007912 |
| Other-game category centering and half deviation minus Half deviation from 0.50 | -0.004543 | [-0.008979, +0.000094] | -0.009610 |

The original mean P(Over) was 57.73% against 46.30% observed. The centered estimate averaged 49.99%. On the original full-strength law, mean squared distance from neutral was 0.032446 and twice the mean alignment with outcomes was -0.000515. Their difference is the original 0.032961 Brier disadvantage against neutral. Centering and halving reduced the squared displacement to 0.005859, but its outcome alignment was only 0.002033. It reduced the cost of excessive confidence while scarcely discriminating the actual Overs from Unders.

The five primary intervals use 4,000 whole-game resamples with a 99% interval per contrast. Correlation within each NFL game is retained. The four evaluation weeks share players and teams. All other category, confidence and peer strata are descriptive. The reported calibration slope and intercept describe the linear reliability relationship on the probability scale. Neither was fed back into a forecast. [All model, category, edition, coverage and calibration scores](probability-results.json)

## Why did the residual laws miss?

| Full-strength target | Bank cases | W9–12 known | W6–7 residual SD | W9–12 residual SD | Observed central 80% coverage |
|---|---:|---:|---:|---:|---:|
| pass_yd | 55 | 110 | 67.090 | 74.677 | 74.5% |
| pass_td | 44 | 110 | 1.019 | 1.208 | 71.8% |
| pass_cmp | 55 | 109 | 5.382 | 5.776 | 74.3% |
| pass_att | 55 | 109 | 8.503 | 8.271 | 70.6% |
| pass_int | 45 | 100 | 0.719 | 0.900 | 77.0% |
| rush_yd | 167 | 282 | 26.377 | 28.563 | 81.2% |
| rush_att | 119 | 158 | 5.221 | 5.107 | 83.5% |
| rec | 375 | 564 | 1.703 | 1.972 | 71.1% |
| rec_yd | 371 | 567 | 25.770 | 29.803 | 72.7% |
| rush_rec_yd | 107 | 133 | 33.639 | 45.666 | 66.9% |

Observed residual dispersion was larger in 8 of ten categories. The largest SD ratio was 1.36 for combined rushing and receiving yards. Some categories also changed location. For passing yards, the signed residual mean moved from 12.72 yards in the earlier bank to -3.92 yards. These comparisons involve later-vintage historical cases with missing outcomes and differing workloads. They do not distinguish a distributional miss from a changing sample on their own.

Label availability was directional. The original law's Brier was 0.267758 on the 1,960 originally decisive cases, 0.381462 on 238 first-repair additions, and 0.427374 on the 44 final verified zeros. Statistical DNPs remained outside all these proper scores. The tactical snapshot supplied earlier player-game counts on 872 of the 2,303 cases. The other 1,431 have an explicit missing support stratum. Those partial records cannot identify an independent effect of original Classic peer support, workload or player role.

The saved bank, scoring direction, rounding and W8 intercept reproduced 6,903 triples of raw, smoothed and calibrated probabilities over the three strengths. Of these, 4,374 used a W8 intercept and 2,529 used the registered raw fallback. Full-strength calibration had 105 known W8 cases apiece for receptions and receiving yards, and 55 for rushing yards, each over 14 games. The conversion check found a maximum numerical discrepancy of 2.22e-16. Only cases with the exact original bank, category, source and half-point contract entered the residual check. The ten categories, earlier sample dispersion, zero rates and missing role/usage evidence are reported separately. [All residual, calibration and support diagnostics](probability-results.json)

## Confidence and original selection order

| Chosen side minimum | Full C issued / known | Hits and observed rate | 95% game interval | Half-deviation issued | Centered issued |
|---|---:|---:|---:|---:|---:|
| 80% | 234 / 226 | 111 (49.12%) | 40.4%–57.9% | 0 | 0 |
| 85% | 92 / 89 | 43 (48.31%) | 35.7%–62.0% | 0 | 0 |
| 90% | 21 / 21 | 7 (33.33%) | 13.0%–52.4% | 0 | 0 |

Both candidates issued zero chosen directions at or above 80% on these four weeks. Their high-confidence accuracy is therefore undefined. The direct half-deviation preserves all 16 original full-strength C own-policy and Website-side rank-only lists, including all 192 Top 12 slots. It changes the probability assigned to each side but cannot rescue a losing original order. The centered rule received no new official pick list. Historical ticket results, statistical DNP handling and six-leg probability qualification remain as recorded in the earlier audit. [All probability bins, named-side coverage and uncertainty](probability-confidence.json) · [Original ordered ticket outcomes](../audit4/probability-final-labels.md)

Anytime TD and exact chart-PPR had zero compatible H1 outcomes or frozen laws. The absence of a paired market benchmark prevents a comparison to no-vig odds. These four development-exposed weeks supply no prospective or settlement evidence for a high-confidence betting policy.

## Reproduction

The owner command reads the original C probability and residual-bank cache, the third-audit case metadata and complete crosswalk, and the fourth-audit final-grade delta. All source checks must match before a score is written. The case-level output stays in the owner directory. The public files contain aggregates and hashes.

```sh
python -m lab.a5_probability --probability "$H1_CACHE" --audit3 "$AUDIT3" --audit4 "$AUDIT4" --out "$PUBLIC_RESULTS" --private "$OWNER_CASES"
```
