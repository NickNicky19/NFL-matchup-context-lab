# Bounds and support of the published Classic factor

At the December 3 Website issue, 92 of 1,498 point forecasts used the upper factor bound and six used the lower bound. Of 34 neutral factors, 26 had zero qualifying peers. Eight had evidence and rounded to 1.000. All 98 boundary values reached the bounds before three-decimal rounding. The independent factor replay reproduced every issued factor, source peer membership, comparison average and adjusted point. The original production policy continues under Website ownership. [Pinned source board](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/c218236cc3a5ddeeb449828f11ea382caa35db1e/output/data/week.json) · [Machine-readable aggregates and input hashes](factor-support.json)

## Week 13 production scope

The input cutoff was 2026-12-03 16:28:42.955367 UTC. The 1,498 original bindings reference 1,426 unique traces. The parent and case-level evidence use those trace and binding hashes. The following coverage refers to the ten ordinary numerical categories. Anytime TD has a separate event law. The exact chart-PPR contract has insufficient evidence.

| Original Week 13 target | Points | Upper | Lower | No peers | Upper after corroborated fills | Lower after corroborated fills |
|---|---:|---:|---:|---:|---:|---:|
| Passing yards | 48 | 0 | 0 | 1 | 0 | 0 |
| Passing TDs | 41 | 2 | 0 | 0 | 3 | 2 |
| Completions | 48 | 0 | 0 | 1 | 0 | 0 |
| Passing attempts | 49 | 0 | 0 | 3 | 0 | 0 |
| Interceptions | 39 | 2 | 1 | 0 | 6 | 4 |
| Rushing yards | 161 | 13 | 3 | 7 | 15 | 5 |
| Rushing attempts | 113 | 5 | 0 | 0 | 4 | 0 |
| Receptions | 395 | 16 | 0 | 0 | 39 | 10 |
| Receiving yards | 395 | 43 | 2 | 7 | 61 | 14 |
| Rushing plus receiving yards | 209 | 11 | 0 | 7 | 19 | 2 |
| Anytime TD | — | — | — | — | — | — |
| Exact chart-PPR | — | — | — | — | — | — |

RBs accounted for 40 upper-bound and one lower-bound points, WRs for 28 and two, TEs for 15 and zero, and QBs for nine and three. Receiving yards represented 43 of the 92 upper-bound points. An interpolation from factor to selection probability has no support in this analysis.

## Missingness, similarity and shrinkage

On the original board the median factor used 12 comparable player-games in nine distinct games. There were 1,074 targets with more player-game observations than games. Of 19,118 peer uses across all target bindings, 42 contained a literal zero. These counts include reuse of the same peer in multiple target forecasts. The original source lacked an exact event ID on a participating peer in 1,193 targets. All included peer uses could be linked independently to a scheduled NFL event by the unique season, week and two-team match. The owner ledger retains original and independently linked event fields, source role, original observation reference, known offensive snap share, player ID, source input digest, and the audited numerator and comparison mean.

The 92 upper-bound rows had a median of eight player-games and seven distinct NFL games. Fifteen rested on just one or two games. Every upper-bound row involved at least one peer whose comparison history included an unknown outcome. Eighty involved a peer below 50% offensive snaps, and 37 involved a peer whose comparison history had a single known game. No upper-bound included peer had an independently adjudicated injury-shortened appearance in this audit. A low snap share alone does not establish an injury. On a leave-one-game diagnostic, only 20 of 92 upper-bound and two of six lower-bound factors retained their bound whichever matched game was omitted. This deletion removes included peers from that game and holds other comparison means, eligibility and the target band fixed. It is an influence check conditional on the saved graph.

Within the original role-admitted history, 9,430 of 16,275 position-appropriate player-game-category measurements were already known. The separate statistical audit supplied 2,838 missing zeros and 1,378 missing nonzero measurements that matched the independent player statistics and event, player, role and team identities. Of the remaining 2,629, 2,526 lacked corroborated values, 97 lacked a stable GSIS link and six had a source conflict. Original values, participants, clocks and the published factors are preserved. This audit cannot recover the effect of participants missing from the original graph or authenticate later repairs as available at the original decision cutoff.

| One change to original unless specified | Targets with changed factor | Upper | Lower |
|---|---:|---:|---:|
| Original | 0 | 92 | 6 |
| Corroborated missing zeros, reevaluate target and peer histories | 1,283 | 139 | 35 |
| All corroborated missing values, reevaluate target and peer histories | 1,348 | 147 | 37 |
| All corroborated missing values in peer histories, hold original target band | 1,350 | 85 | 29 |
| Use distinct games solely in the shrinkage weight | 990 | 80 | 3 |
| Omit target similarity gate, keep original peer outcome evidence | 1,305 | 30 | 8 |
| Omit included peers with known offensive snap share below 50% | 1,186 | 114 | 2 |

The qualified zeros affected both inputs to the ratio. A zero in a peer's other games can lower the baseline, while a zero against the defense can lower the numerator. Changing targeted players' own averages can also move the similarity band. Holding the original target bands gave 85 upper bounds after all confirmed additions. Rebuilding those bands from the same verified values gave 147. Removing the original similarity gate left 30 upper bounds. These interventions overlap and their effects cannot be summed into attributable percentages. They demonstrate sensitivity to incomplete history, eligibility and role composition. They do not identify what fraction of the asymmetry is causal defensive strength.

This audit varies just the shrinkage size on an unchanged Classic peer pool. The already registered weighted player-game versus equal-game workload-and-efficiency estimator remains a distinct comparison. Its matched provider comparison and ten-category results are in the main research report. [Role-peer registration](../../docs/registrations/role-peer-control-v1.json) · [Research results](README.md)

## Are extreme adjustments associated with smaller historical error?

The frozen W6–12 literal-provider panel supplied exact saved factors and none, half and full forecast values for 8,664 opportunities in 2026. Each case matched its original event, player, category, source line, book and three issue values by exact archived identity. Later independently qualified grades cover 7,159 outcomes across 470 players and 100 games. There were 20 statistical DNPs and 1,485 unresolved observations. Book settlement remains unqualified. The historical study uses the W6–7 unknown-tag build, W8 identity v1 and W9–12 presence-strict v2. It has no prospective Week 13 v3 outcomes and involved no fits or tuning. [Pinned historical point panel](https://github.com/NickNicky19/nicks-expert-nfl-picks/tree/84e165b1ee2ccb422a53f3a0354c12850376ccaa/reports/matchup-strength-2026-w1-w12-v1/provider-check) · [Repair input registry](../../registry/repair-inputs.json)

| Saved factor | Eligible | Known | Games | Full closer | Raw closer | Equal | Unknown | DNP | Net closer share, percentage points (game-cluster 95% interval) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.750 | 147 | 117 | 46 | 66 | 50 | 1 | 30 | 0 | +13.68 (-2.29 to +28.71) |
| Above 0.750, below 0.900 | 1,555 | 1,279 | 100 | 667 | 603 | 9 | 274 | 2 | +5.00 (-1.90 to +11.82) |
| 0.900 to below 1.000 | 2,656 | 2,267 | 100 | 1,129 | 1,030 | 108 | 382 | 7 | +4.37 (-0.77 to +9.48) |
| 1.000 | 268 | 221 | 78 | 0 | 0 | 221 | 46 | 1 | +0.00 (+0.00 to +0.00) |
| Above 1.000 through 1.100 | 2,094 | 1,736 | 100 | 733 | 914 | 89 | 350 | 8 | -10.43 (-16.54 to -4.50) |
| Above 1.100, below 1.250 | 1,216 | 983 | 100 | 350 | 616 | 17 | 231 | 2 | -27.06 (-34.92 to -19.98) |
| 1.250 | 728 | 556 | 98 | 210 | 345 | 1 | 172 | 0 | -24.28 (-33.39 to -15.10) |
| All factors | 8,664 | 7,159 | 100 | 3,155 | 3,558 | 446 | 1,485 | 20 | -5.63 (-8.45 to -2.75) |

The net closer share is the number of full forecasts with lower absolute error minus the number of raw forecasts with lower absolute error, divided by all known outcomes in each band. This unit-free statistic accommodates different category scales. The JSON also reports MAE, RMSE, signed bias, paired error differences, games, weeks, coverage and uncertainty separately for each category and band. Every interval uses 2,000 paired game-cluster bootstrap replicates, seed 20261203, conditional on observed outcomes. Intervals are pointwise and these seven weeks were development-exposed. Repeated players, dependence across games and selective missingness limit interpretation. There was no hypothesis-selection or multiple-testing decision.

A separate SQLite aggregation joined the seven original point files to the original grade panel and the two later numerical grade ledgers. The upper-bound disadvantage also appears within each retained issue version. In W6–7 the full forecast was closer 90 times and the raw forecast 121 times among 211 known of 262 issued upper-bound points. In W8 the counts were 41 and 65 among 106 known of 151. In W9–12 they were 79 and 159 with one equal error among 239 known of 315 across 56 games. For lower-bound points the full/raw/equal counts were 29/30/1, 18/9/0 and 19/11/0 in the same three periods. These periods contain different players, opponents and forecast versions.

At the upper bound the full forecast had larger mean absolute error than the raw forecast in every category with a graded upper-bound case. Receiving yards worsened by 0.564 yards on 231 outcomes, with a pointwise game-cluster interval of 0.159 to 0.944. Rushing yards worsened by 1.709 on 68 outcomes, interval 0.331 to 3.119. Three passing categories had no historical upper-bound observations. The advantage in all-direction numerical error and the separate four-week Top Under ordering concern different estimands. Neither the upper-bound cohort nor the six current lower-bound rows establishes a new reliable selector, calibrated probability, or prospective advantage.

## Reproduction

The owner package contains four restricted case-level ledgers bound by SHA-256 in the public aggregate JSON. The privately retained source bytes and exact historical grades stay with their authorized users. The executable uses Python's standard library and existing Lab contracts. From the source checkout with the audit inputs laid out as in the owner package, run:

```sh
python -m lab.factor_support --website private/website --classic calculated/classic \
  --native-cases calculated/result/native_cases.json --science private/science \
  --original private/original --private-out calculated/factor-support \
  --report calculated/factor-support.json
python -m unittest discover -s tests -p test_factor_support.py -v
```
