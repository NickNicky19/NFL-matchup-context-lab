# Do prior defensive tendencies improve first-five and longest-reception forecasts?

Adding a defense-specific adjustment increased binary Brier loss in all four preregistered comparisons for a player to qualify and gain at least 20 yards. Thirteen of 16 separate tests of earlier defensive long-reception frequencies favored the adjustment, but all 16 familywise intervals included zero. The strongest favorable result came from using an original provider receptions forecast to estimate opportunity. Its advantage against estimated historical opportunity was small, retrospective and sensitive to the comparison baseline. These findings support prospective testing of the existing frozen methods. They do not establish a new numerical, probability or Top Picks winner. [Historical series](extremes-results.json) · [Long-reception frequency series](extremes-tail-results.json)

## What was measured

A first-five observation is the signed sum of a running back’s first five official carries. Negative and zero-yard attempts count. A longest-reception observation is the largest single officially credited reception by an RB, WR or TE, including a negative or zero longest gain. A player with verified offensive participation and fewer than five carries or no catch contributes a known nonqualification. A player without verified offensive participation stays unresolved. The joint probabilities below apply to offensive appearances and include the risk of nonqualification. The conditional numerical errors use only qualifying players with a defined forecast. [Statistical contracts and eligibility](extremes-registration.json)

Historical cases required three earlier same-season, same-team, same-role offensive appearances, with the latest within four weeks. The models drew on up to eight such player-games. Every history input came from an earlier week. The schedule supplied each opponent. The 2025 evaluation covered weeks 6–18 and 2026 covered weeks 6–12. These periods were development-exposed. Original source row availability at the hypothetical historical forecast origins is unknown. All models used fixed rules with no fitted, selected or recalibrated coefficients. [Historical registration](extremes-registration.json)

| Season | Target / role | Eligible | Known | Unknown | Qualifying yards | Known nonqualification | Zero yards given qualification | Players / games / weeks |
|---|---|---|---|---|---|---|---|---|
| 2025 | RB first five / RB | 1,065 | 896 | 169 | 572 | 324 | 3 | 112 / 194 / 13 |
| 2025 | Longest reception / ALL | 4,424 | 3,588 | 836 | 2,493 | 1,095 | 24 | 453 / 194 / 13 |
| 2025 | Longest reception / RB | 1,065 | 896 | 169 | 607 | 289 | 12 | 112 / 194 / 13 |
| 2025 | Longest reception / TE | 1,278 | 1,059 | 219 | 695 | 364 | 8 | 127 / 194 / 13 |
| 2025 | Longest reception / WR | 2,081 | 1,633 | 448 | 1,191 | 442 | 4 | 214 / 194 / 13 |
| 2026 | RB first five / RB | 536 | 390 | 146 | 287 | 103 | 1 | 106 / 100 / 7 |
| 2026 | Longest reception / ALL | 2,265 | 1,808 | 457 | 1,236 | 572 | 11 | 426 / 100 / 7 |
| 2026 | Longest reception / RB | 536 | 390 | 146 | 278 | 112 | 7 | 106 / 100 / 7 |
| 2026 | Longest reception / TE | 702 | 606 | 96 | 367 | 239 | 1 | 127 / 100 / 7 |
| 2026 | Longest reception / WR | 1,027 | 812 | 215 | 591 | 221 | 3 | 193 / 100 / 7 |

The all-role reception rows already contain the RB, WR and TE rows. The two seasons contribute 8,290 distinct player-game-targets. The underlying Audit 4 source contains 10,559 linked player-games across 451 completed regular-season games. The eligible frame emphasizes returning offensive players and omits rookies, transfers and other players without the registered history. [Official input bindings](../audit4/expanded-inputs.json)

## Matched numerical and probability results

The four primary rows pair the opponent-residual method, named `opponent`, with the unchanged prior-opportunity method, named `opportunity`. In the published JSON, `primary[].candidate` and `primary[].baseline` contain numeric Brier scores. The corresponding model identities are explicit in `paired[]`. The endpoint is binary Brier for qualification **and** at least 20 yards. A positive difference means the opponent adjustment increased squared probability error. The intervals use 4,000 whole-game resamples and 98.75% Bonferroni coverage for four comparisons. [Model definitions](extremes-registration.json) · [Exact results](extremes-results.json)

| Season | Target | Matched / games / players / weeks | Opponent Brier | Opportunity Brier | Paired difference | 98.75% interval |
|---|---|---|---|---|---|---|
| 2025 | RB first five | 813 / 178 / 103 / 12 | 0.203697 | 0.202253 | +0.001444 | [-0.001986, +0.005071] |
| 2025 | Longest reception | 3,258 / 179 / 420 / 12 | 0.149389 | 0.149256 | +0.000133 | [-0.000889, +0.001182] |
| 2026 | RB first five | 316 / 85 / 87 / 6 | 0.233176 | 0.228743 | +0.004434 | [-0.000834, +0.010088] |
| 2026 | Longest reception | 1,494 / 86 / 375 / 6 | 0.152468 | 0.152433 | +0.000035 | [-0.001545, +0.001637] |

The opponent adjustment averaged past observed-minus-expected outcomes **within each defense game** before shrinkage. It required three such games. This requirement reduced matched coverage. In 2026 it worsened first-five qualification Brier by 0.000869 and conditional CRPS by 0.022539 yards, although mean absolute error fell by 0.037255 yards. It worsened reception qualification Brier by 0.001786, conditional CRPS by 0.007652 yards and conditional mean absolute error by 0.018457 yards. These metrics answer different forecasting questions. [All paired metrics](extremes-results.json)

The following control combines the individual’s earlier history with three league pseudo-appearances. Yard errors apply when five carries or a catch occurred. Positive bias means the mean forecast exceeded observed yardage. Qualification Brier includes nonqualifying appearances. The joint threshold log loss uses the natural logarithm. Raw unsmoothed player histories can assign zero mass to an observed event. The machine report counts infinite losses and leaves that aggregate null. [Complete six-model panels and calibration bins](extremes-results.json)

| Season | Target | Scored / qualifying | Qualification Brier | MAE | RMSE | Bias | CRPS | 20-yard log loss |
|---|---|---|---|---|---|---|---|---|
| 2025 | RB first five | 896 / 572 | 0.1314 | 9.5006 | 12.6024 | -0.0174 | 7.0529 | 0.5834 |
| 2025 | Longest reception | 3,588 / 2,493 | 0.1629 | 8.7148 | 11.7031 | 0.0564 | 6.3353 | 0.4726 |
| 2026 | RB first five | 390 / 287 | 0.1364 | 10.0709 | 14.4415 | -0.7771 | 7.5175 | 0.6603 |
| 2026 | Longest reception | 1,808 / 1,236 | 0.1612 | 9.2079 | 12.4239 | -0.3532 | 6.6829 | 0.4625 |

## What the original provider evidence adds

A prior tactical extract lacked GSIS/team bindings for all 2,992 saved provider reception and rush-attempt records. The supplement reread seven original Website boards at verified Git blobs. On original points, issue clocks, game identity and independently retained player identity, 2,971 qualified. Twenty had missing or ambiguous stable IDs and one apparent zero lacked a corresponding saved original raw forecast. The provider feature selects a prespecified carry or reception-volume stratum. It is an original projection of volume, not an original maximum-reception or first-five prediction. The provider was issued later within the week than the retrospective earlier-week features. No 2025 source joined to this arm. [Source correction](extremes-provider-bindings.json) · [Board revisions and eligibility](extremes-results.json)

| 2026 target / role | Eligible / available / scored | Provider volume Brier | Prior volume Brier | Paired difference | Marginal 95% game interval |
|---|---|---|---|---|---|
| RB first five / RB | 536 / 457 / 385 | 0.231129 | 0.232169 | -0.001040 | [-0.002791, +0.000663] |
| Longest reception / ALL | 2,265 / 1,962 / 1,758 | 0.147848 | 0.149049 | -0.001201 | [-0.002239, -0.000139] |
| Longest reception / RB | 536 / 457 / 385 | 0.087681 | 0.087793 | -0.000111 | [-0.000556, +0.000343] |
| Longest reception / TE | 702 / 624 / 577 | 0.118330 | 0.119133 | -0.000803 | [-0.002145, +0.000475] |
| Longest reception / WR | 1,027 / 881 / 796 | 0.198347 | 0.200362 | -0.002016 | [-0.004135, +0.000113] |

All pooled provider comparisons covered 100 games across seven weeks. For conditional yards, replacing prior volume with the provider volume increased first-five MAE by 0.0064 yards and CRPS by 0.0106. It lowered longest-reception MAE by 0.0116 yards and CRPS by 0.0064. The pooled longest-reception probability result used a secondary, unadjusted comparison. Each role-specific interval included zero. The role-shrunk player-only control scored 0.147301 on its own larger 2026 reception population. Ranking its aggregate against the provider’s narrower population would mix different cases. No eligible 90–100% forecasts occurred in the registered 20-yard bins for the opportunity or opponent controls. Evidence for high-confidence selection or six-leg ticket improvement remains absent. [Scoring and risk-bin populations](extremes-results.json)

## Does a defense’s 20-, 30-, 40- or 50-yard frequency predict a future long reception?

An individual outcome asks whether that player made a reception of at least the threshold. A team outcome asks whether **any** player on that offense did so, including players outside RB/WR/TE. Their denominators differ. Each primary contrast adds a matching defensive tendency to its own historical control. The individual control shrinks player history toward the league. The team control shrinks up to eight prior complete offensive games toward the earlier team-game league rate. The challenger uses half the difference in defense-versus-league log odds. Entire observed games preserve dependence among catches and teammates. [Preregistered definitions](extremes-tail-registration.json)

| Season | Population | Yards | Matched / games | Hits | Paired Brier difference | 99.6875% family interval |
|---|---|---|---|---|---|---|
| 2025 | individual | 20 | 3,588 / 194 | 800 | -0.000451 | [-0.001168, +0.000243] |
| 2025 | individual | 30 | 3,588 / 194 | 352 | -0.000191 | [-0.000639, +0.000206] |
| 2025 | individual | 40 | 3,588 / 194 | 143 | -0.000106 | [-0.000357, +0.000139] |
| 2025 | individual | 50 | 3,588 / 194 | 58 | -0.000056 | [-0.000205, +0.000102] |
| 2025 | team | 20 | 388 / 194 | 358 | +0.000078 | [-0.002086, +0.002440] |
| 2025 | team | 30 | 388 / 194 | 251 | -0.003041 | [-0.008195, +0.001235] |
| 2025 | team | 40 | 388 / 194 | 130 | -0.001059 | [-0.006042, +0.003483] |
| 2025 | team | 50 | 388 / 194 | 57 | -0.000908 | [-0.004231, +0.002166] |
| 2026 | individual | 20 | 1,808 / 100 | 410 | +0.000253 | [-0.000636, +0.001170] |
| 2026 | individual | 30 | 1,808 / 100 | 206 | -0.000221 | [-0.000834, +0.000403] |
| 2026 | individual | 40 | 1,808 / 100 | 96 | -0.000108 | [-0.000504, +0.000257] |
| 2026 | individual | 50 | 1,808 / 100 | 49 | -0.000026 | [-0.000271, +0.000223] |
| 2026 | team | 20 | 199 / 100 | 185 | -0.000648 | [-0.003617, +0.002052] |
| 2026 | team | 30 | 199 / 100 | 142 | +0.000087 | [-0.005653, +0.005924] |
| 2026 | team | 40 | 199 / 100 | 84 | -0.000507 | [-0.006586, +0.005608] |
| 2026 | team | 50 | 199 / 100 | 47 | -0.000690 | [-0.005194, +0.003982] |

Across both seasons the game-credit reconcilers retained 901 of 902 offensive team-sides. The 2026 week 8 Tampa Bay team-side against Atlanta lacked a full-game credited reception count. Its zero retained recorded catches could not certify a complete zero. The separate per-catch challenger also changed direction across subgroups. For team 50-yard events its Brier difference was −0.001421 in 2025 and +0.002009 in 2026. Only 49 qualifying individual player-games reached 50 yards in the 2026 panel. The new tail registration followed exposure to the earlier 20-yard residual results. No tactical rate or threshold from this historical series qualified for promotion. [All 104 model panels and 88 matched comparisons](extremes-tail-results.json)

## What was genuinely issued before Week 13 kickoff

The statistical issue froze all 419 original player-targets in 14 games, including 83 RB first-five targets and 336 longest receptions across 83 RBs, 151 WRs and 102 TEs. The five native methods covered all 419 and the provider-volume method covered 362. This was a new forecast origin at 23:54:43 UTC on December 3. GitHub persisted it at 23:55:07 UTC and the remote readback completed at 23:55:37 UTC. The first kickoff was December 4 at 01:15 UTC. The later defensive 40- and 50-yard experiment is historical only. [Frozen original](extremes-w13-issue.json) · [Remote witness](extremes-w13-readback.json)

A second prespecified comparison used the actual longest-reception thresholds from 110 observed Sleeper groups with 220 options. The source was captured at 23:54:20 UTC on December 3, and its native game schedule was independently bound to the original games. All six methods could produce a distribution for 107 groups. Two were outside the original role-and-player cohort and one had no stable identity match. The overlay was issued at 00:00:26 UTC on December 4 and read back from GitHub at 00:02:01, before kickoff. It retains no catch, over, under and push given a confirmed offensive appearance, along with conditional-on-catch and decisive results. No venue settlement or no-vig price pair was qualified. The independent frozen dates prohibit retrospective replacement of an unavailable or losing member. [Offer registration](extremes-w13-offers-registration.json) · [Frozen offer membership and source hashes](extremes-w13-offers-issue.json) · [Remote witness](extremes-w13-offers-readback.json)

At the pre-kickoff grading check all 419 player targets and 107 supported offer groups awaited outcomes. The canonical writer consumes qualified final credits for the five native statistical methods. The owner-private evaluator also scores the complete signed laws, provider arm and actual offer comparisons. The public artifact supplies opaque commitments where licenses limit redistribution. Revalidating exact source lines requires authorized access to the retained source edition. No settled Top Picks, bookmaker ticket or first-six result follows from this issue. [Public grader](../../lab/rs_extremes_public_grade.py) · [Owner grader](../../lab/rs_extremes_grade.py)

## Independent readback and reproduction

A separate standard-library calculation read the retained case streams and the signed official player/period-credit projections. It verified 8,290 earlier-week case identities and labels, all 42,896 discrete laws and 2,199,522 signed-yard probability entries. It then reconstructed every official team-side label, 29,108 player/team threshold cases and all 4 primary sequence, 2 pooled provider and 16 primary reception-tail point contrasts to absolute tolerance 1e−10. This independent check reused the sealed official inputs. It did not independently re-download the raw publisher sources or repeat the bootstrap draws. The original evaluator supplies game-cluster uncertainty. The nine focused regression tests passed, including the checks for genuine zeros, incomplete counts, future outcomes, duplicate or late sources, within-game dependence, pre-kickoff identity and strict grade revisions. [Readback receipt](extremes-case-readback.json) · [Regression tests](../../tests/test_rs_extremes.py)

The scientific release is `5fdf9c84d27bd2da9af22e036c1a1e49f70cfab6`. The main case stream SHA-256 is `1cdc9bd7df6f16b36ba83f19f8414a717da7bc16a3dc9d610b6615bafbde99f3`. The tail case stream SHA-256 is `dbdf015a8b14676c49af0e7608b362b2b4b5bf29706e0f2c43a570f39d1fafb2`. The audit package contains rights-qualified derived case evidence and the minimized, hash-bound provider feature projection. Public results and source receipts retain individual input SHA-256 bindings. [Scientific revision](https://github.com/NickNicky19/NFL-matchup-context-lab/commit/5fdf9c84d27bd2da9af22e036c1a1e49f70cfab6) · [Scientific model registration](extremes-registration.json)

From that revision, set `EXPANDED` to the Audit 4 expanded inputs, `SEASONS` to the supplement root holding the 2025/2026 period inputs, `SEQUENCE` to its owner-approved extremes directory and `REPLAY` to an empty private output directory outside the public checkout.

```sh
python -m unittest discover -s tests -p test_rs_extremes.py -v
python -m lab.rs_extremes --private "$EXPANDED" --provider-bindings "$SEQUENCE/provider-binding.json" --out "$REPLAY/main"
python -m lab.rs_extremes_tails --seasons "$SEASONS" --expanded "$EXPANDED" --original "$REPLAY/main/case-laws.ndjson.gz" --out "$REPLAY/tails"
```
