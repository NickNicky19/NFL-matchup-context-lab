# Quarter, half and opening-five statistical forecasts

The later-season panel scores 2026 Weeks 6–12 using only strictly earlier weeks in each forecast. The 2025 Weeks 6–18 panel is a separate development comparison. Both historical populations were previously exposed. Each team row covers the entire offense. Player errors condition on an independently observed positive offensive appearance and period credits.

| 2026 target and period | Issued / known | Own-history MAE | Mix MAE | Paired difference (game-cluster interval) | Own / mix Brier |
|---|---:|---:|---:|---:|---:|
| qb_pass · REG | 243 / 182 | 64.442 | 67.709 | +3.267 [-4.152, +10.806] | 0.2326 / 0.2393 |
| rb_rush · REG | 536 / 390 | 23.239 | 24.658 | +1.419 [-0.629, +3.336] | 0.1545 / 0.1650 |
| team_first_five · FIRST5 | 200 / 200 | 9.580 | 9.088 | -0.491 [-0.823, -0.166] | 0.2783 / 0.2610 |
| team_pass · REG | 200 / 200 | 58.114 | 57.279 | -0.835 [-5.404, +3.625] | 0.2346 / 0.2330 |
| team_rush · REG | 200 / 200 | 38.090 | 37.378 | -0.712 [-4.210, +2.656] | 0.2653 / 0.2464 |

The regulation results use 99.375% intervals for eight primary paired differences. The opening-five comparison uses a descriptive 95% interval. Game resampling keeps related players and both team sides together. Week resampling and leave-one-week-out ranges in the JSON expose sensitivity to the seven evaluation weeks.

All eight 2026 primary regulation game-cluster intervals include zero. Adding the opponent and expected opportunities increased both MAE and Brier for individual QB passing and RB rushing compared with the player’s own recent games. Aggregate team point errors decreased slightly. Seven evaluation weeks provide little independent evidence about their persistence.

For the offense’s first five official rushes, the mixture lowered later-season MAE by 0.491 against the team’s own recent history. The league-only control reached 9.078 MAE across the same 200 sides, slightly below the mixture’s 9.088. The mixture’s 0.2610 Brier exceeded both league history (0.2504) and constant 0.50 (0.2500). The 2025 development panel also favored league MAE (9.336) over the mixture (9.505) and own history (10.031) across 388 team sides. These comparisons leave the incremental value of the opponent unresolved against the stronger league reference.

The five numerical controls are recent own history, league history, the opponent’s recent allowance, opportunity-rescaled own history and an equal mixture of the last two. Opening five has a fixed opportunity count and uses four controls. A 0.50 reference is included for statistical thresholds. Donor games retain their joint quarter outcomes. Gross team passing includes all positions and excludes sack yardage.

The original player issue comparison matched 16,716 earlier baseline points and 16,716 period outcomes. Team opening five counts the offense’s earliest official rushes across ballcarriers and includes signed lateral rushing credits on those plays. Incomplete sequences and unverified team boxes stay ungraded.

The historical provider archive covers full games including overtime. The following comparison uses only exactly matched FULL subjects and authenticated final statistical outcomes. The provider supplied no matching historical quarter, half, regulation-only or team-opening-five forecast.

| Full-game target | Matches / provider rows | Raw provider MAE | Own-history MAE |
|---|---:|---:|---:|
| pass_yd | 167 / 201 | 55.212 | 61.895 |
| rush_yd | 385 / 645 | 22.803 | 23.385 |

All period-specific fixed methods remain research products. The JSON includes every quarter and half, errors and directions, natural-log loss, forecast coverage, verifiable zeros, nonappearance or missing period outcomes, and both dependence checks. Original team ranks and period profiles are separate descriptive products.

[Complete score panels and source hashes](period-eval.json) · [Method registration](period-registration.json) · [Week 13 separately issued forecast receipt](period-eval-w13-issue.json)
