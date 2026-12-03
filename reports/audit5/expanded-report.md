# Quarterback half-count probabilities and receiver-game maxima

The player-shrunken QB distribution did not reliably beat the earlier league distribution. A receiver's recent catch volume and the upcoming defense's earlier catch volume also failed to improve the strongest existing WR/TE longest-reception distribution. Preserving whole earlier games produced worse distributional scores in both seasons. None of the new methods qualifies for predictive admission. [Matched scores, coverage and calibration](expanded-results.json)

## Populations and controls

The Lab registered four fixed contrasts at `5c8184e9433c3d94ea077dad84b397916251fcaa` before evaluating them. All 5,875 source cases come from the previous locked study. The two seasons were scored separately. Each 2025 W6–18 and 2026 W6–12 target used only earlier games in that season. The historical inputs were recovered later. Historical grades condition on positive offensive participation, and longest reception additionally requires an officially credited catch. The experiment had no fits, training-selection search, calibration fit, retrospective lineup substitution or changes to the Website forecast. The League, position, team, player and opponent identities represent their respective role-specific populations. [Registration](expanded-registration.json) · [Original source locks](../audit4/expanded-inputs.json)

For a receiver, the opportunity estimate was the average catch count in his three most recent games with a catch. Each available earlier same-team, same-role game contributed its **actual maximum reception**, weighted by how closely its credited catch count matched that expectation. A separate version conditioned expected catches on the upcoming defense's prior role-specific catches per positive receiving appearance, shrunk toward the season-to-date league rate. The blend gave equal probability mass to this whole-game distribution and the original model, which mixes the maximum of independent draws over earlier opportunity counts. All methods retained identical positive-game support rules. The reception law concerns WRs and TEs. It does not cover backs, yards per route, sportsbook settlement, first-six selection or ticket dependence. [Model and scoring implementation](../../lab/a5_expanded.py)

| Population | Eligible | Forecast available | Known outcomes | Matched and scored | Scored players | Scored games |
|---|---:|---:|---:|---:|---:|---:|
| QB regulation halves, 2025 W6–18 | 544 | 544 | 384 | 384 | 61 | 194 |
| QB regulation halves, 2026 W6–12 | 243 | 243 | 182 | 182 | 43 | 99 |
| WR/TE longest reception, 2025 W6–18 | 3,359 | 1,751 | 1,886 | 1,330 | 178 | 194 |
| WR/TE longest reception, 2026 W6–12 | 1,729 | 818 | 958 | 654 | 152 | 100 |

The 1,608 and 911 longest-reception support abstentions stay in the 2025 and 2026 denominators. A known eventual maximum does not establish a qualified pregame forecast. Unobserved appearances and games with no qualifying reception remain distinct outcome states in the case stream. Coverage is identical here for the three whole-game/block methods and the unchanged opportunity-count baseline. [All arm-specific denominators](expanded-results.json)

## Matched results

The entries are candidate minus baseline on the same observations. A positive number is worse. Intervals use 3,200 NFL-game cluster bootstrap draws, with 95% familywise Bonferroni coverage across the four prespecified contrasts in both seasons. Half-count uses the sum-of-classes Brier for outcomes 0, 1 and 2. Receiver maxima use discrete CRPS in yards. All leave-one-week-out differences, absolute scores and role/volume sensitivity groups remain available. [Complete results](expanded-results.json)

| Registered contrast | 2025 difference [interval] | 2026 difference [interval] |
|---|---:|---:|
| QB player shrinkage minus earlier league | +0.00382 [−0.03747, +0.04954] | −0.00933 [−0.07202, +0.05019] |
| Own-volume game blocks minus original count mixture | +0.4166 [+0.2703, +0.5535] | +0.5901 [+0.3831, +0.8144] |
| Added opponent volume minus own-volume game blocks | +0.0003 [−0.0346, +0.0372] | −0.0155 [−0.0985, +0.0636] |
| Half blend minus original count mixture | +0.1142 [+0.0394, +0.1819] | +0.1873 [+0.0950, +0.2888] |

On 2025 halftime probabilities, the player-shrunken law scored 0.65992 Brier and 1.09015 natural-log loss against 0.65610 and 1.08399 for the league. In 2026 the corresponding values were 0.62509 and 1.03621 against 0.63443 and 1.05597. Removing one week at a time changed the direction in each season. Earlier improvement over the unsmoothed player law remains attributable to that specific baseline. [Probability and class calibration tables](expanded-results.json)

The original longest-reception law recorded CRPS 6.9281 and 7.1970, with MAE 9.4318 and 9.8678 yards. The own-volume blocks recorded CRPS 7.3447 and 7.7872, with MAE 9.7169 and 10.3238 yards. Opponent-conditioned blocks recorded CRPS 7.3450 and 7.7717. All three alternatives had worse 2026 binary Brier than the original law at both prespecified statistical thresholds, maximum at least 20 and at least 30 yards. The original scored 0.23492 and 0.16036. The corresponding opponent-block scores were 0.25985 and 0.17402. [Complete proper scores, bias and distributional coverage](expanded-results.json)

The whole-game distribution often placed little or no mass outside its small set of previous game maxima. In 2026, opponent blocks assigned zero probability to the observed side of the 20-yard threshold in 21 scored cases, against ten for the original law. At 30 yards those counts were 19 and 18. Aggregate log loss is infinite when any true event has zero mass. Even the original model's nominal 10th–90th percentile interval covered only 75.99% in 2026. These failures limit confidence in both methods. Thresholds here are statistical NFL outcomes without an authenticated market offer. [Tail scores and reliability bins](expanded-results.json)

The inherited Website board contained 1,498 published points. The admitted cross-project inventories contained twelve categorical eligibility records apiece for A, B and C, 30 historical B benchmark rows and 505 C probability panels. None contained the exact two statistical targets with compatible original case-level forecasts. A total receiving-yard or receptions law alone cannot reconstruct the maximum of an individual receiver's joint play outcomes. External models beyond the inspected holdings retain their own access and qualification requirements. [Exact inputs, hashes and external search scope](expanded-external-baselines.json)

## Prospective issue and independent checks

The original Week 13 issue retains the QB league and player-shrunken distributions on 39 keys. The new WR/TE issue retained all 253 original eligible receivers and their order. All five laws were supported for 132 keys and abstained for 121. It comprises 660 case/model distributions. Its actual issue time was December 3 at 23:24:44.329758 UTC. GitHub first persisted its commitment at 23:25:05 UTC and the issuer independently reopened it at 23:25:47.966399 UTC. The first of 14 scheduled games starts December 4 at 01:15 UTC. No prospective outcomes had qualified at readback. [Original WR/TE commitment](expanded-w13-issue.json) · [First-host readback](expanded-w13-first-git.json) · [Original QB issue](../audit4/expanded-w13-issue.json)

The canonical grading command preserves both origin hashes. It admits only independently authenticated final games with complete reconciled regulation credits, retains earlier qualified scores when a later source loses a known case, and persists aggregate event scores and cumulative paired comparisons under separate outcome revision identities. Individual forecast bodies and grading diagnostics stay in the restricted audit package. [Prospective grader](../../lab/a5_expanded_grades.py)

Seven dedicated regression tests cover earlier-only features, row-order invariance, separate defensive support, signed game-block distributions, strict unclipped log loss, explicit unknowns, unchanged original Week 13 identities and partial final-source regressions. The independent audit team separately rebuilt all 253 Week 13 identities, 132 supported cases, 660 distributions and 6,715 support atoms from earlier game credits. These are implementation and issue checks. Prospective forecasting performance awaits qualified final outcomes. [Tests](../../tests/test_a5_expanded.py)

## Replay

The owner package holds the audit-four source directory and original case stream. From the audited source, run the following in the pinned pyreadr environment. The owner case outputs go into a writable directory outside the repository.

```sh
python -m lab.a5_expanded --inputs "$AUDIT4_EXPANDED/inputs" --prior-cases "$AUDIT4_EXPANDED/results/case-forecasts.ndjson.gz" --out "$AUDIT5_REPLAY"
python -m lab.a5_expanded_issue --private "$AUDIT5_EXPANDED/w13-case-forecasts.ndjson.gz"
python -m lab.a5_expanded_external --out "$AUDIT5_REPLAY/external.json"
python -m unittest discover -s tests -p test_a5_expanded.py -v
```

The original 5,875 historical case/forecast records have canonical SHA-256 `54dcd4b27191db36e50f42bf9cf11d29e7163dbe69af3da40a94dc3c494f2028`. The 253 original Week 13 case records have canonical SHA-256 `0fa9b988a6d8951f50d831ca26ac97590a086b24b7d7e94c70e9c5f22ff4e0cf`. The current Week 13 laws also reconstruct entirely from previously published earlier derived control data. [Historical report](expanded-results.json) · [Prospective source readback](expanded-w13-first-git.json)
