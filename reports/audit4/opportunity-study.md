# Does player workload–efficiency dependence improve provider forecasts?

Adding a player’s earlier workload–efficiency covariance increased mean absolute error in all three yardage categories on the matched W6–12 literal-provider panel. Receiving yards worsened by 0.308 yards per case, with a simultaneous game-cluster interval of +0.102 to +0.488. The passing and rushing intervals include zero. This fixed residual does not qualify for promotion.

| Category | Eligible | Issued | Matched | Games | Players | Raw MAE | Half MAE | Full MAE | Residual MAE | Difference and 98.33% interval |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Passing yards | 201 | 168 | 164 | 97 | 35 | 55.331 | 57.180 | 59.775 | 55.457 | +0.126 [-0.581, +0.903] |
| Rushing yards | 843 | 601 | 542 | 100 | 123 | 19.744 | 19.924 | 20.194 | 19.910 | +0.166 [-0.098, +0.443] |
| Receiving yards | 2350 | 1612 | 1385 | 100 | 312 | 18.273 | 18.397 | 18.597 | 18.581 | +0.308 [+0.102, +0.488] |

Each historical test week used strictly earlier same-season weeks. The player’s own rates were paired with their opportunity shares in the original coherent team-volume scenarios. The candidate added the difference between the joint and independent expected yards to the original raw point. A player needed at least three earlier games with positive opportunities. A separate implementation used a closed-form expectation across earlier games and reproduced all 2,381 available adjustments to within 0.000000000001 yards. All three baselines used identical scored cases. No coefficients were fitted. The intervals use 1,000 whole-game resamples with a three-comparison adjustment. [Registration](../../docs/registrations/opportunity-efficiency-dependence-v1.json) · [Independent calculation](opportunity-reference.json)

## Direct opportunity forecasts

On 164 matched pass-attempt forecasts the opponent-conditioned opportunity mean had MAE 7.973 attempts and the provider had 6.762. On 366 matched rushing-attempt forecasts the figures were 4.508 and 3.934 carries. The opponent mixture beat the same player’s prior-eight distribution on CRPS for passing attempts (5.676 vs. 6.231), rushing attempts (2.749 vs. 2.855) and receiving targets (1.307 vs. 1.351). The league-position passing-attempt law had still lower CRPS, 5.239. Receiving targets have no same-contract literal provider forecast. The full distribution results and the direct provider subset carry separate denominators.

The retained play-credit clocks support a strict prior-week retrospective calculation. They do not authenticate historical forecast-time availability of every feature. This study does not qualify a joint-ticket probability, an exact-offer distribution or a change to the Website. [All scores, matched populations, abstentions, sides and uncertainty](opportunity-dependence.json)
