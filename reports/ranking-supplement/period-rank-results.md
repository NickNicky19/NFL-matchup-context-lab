# Quarter and half rankings from credited NFL plays

The release covers 272 final regular-season games in 2025 and 179 in 2026 through Week 12. Six tables contain 105,144 weekly and season ranking rows. Four tables compare the 32 defenses and 32 offenses. Two tables compare quarterbacks and running backs by GSIS identity across team changes. The latest source check completed at 00:10:32 UTC on December 4, 2026. [Published data catalog](../../site/data/period_rankings/index.json)

## 2026 defenses allowing the least and most

Each value is the mean position group's credited yards per known completed game. Parentheses give known games divided by eligible games. These are observed leaders under the stated denominator. An incomplete game can change either end of the ordering.

| Period | Least QB passing | Most QB passing | Least RB rushing | Most RB rushing |
|---|---:|---:|---:|---:|
| Q1 | BUF 25.55 (11/11) | ATL 67.00 (11/11) | JAX 15.73 (11/11) | CLE 46.40 (10/11) |
| Q2 | SEA 40.91 (11/11) | TEN 99.73 (11/11) | JAX 14.09 (11/11) | LV 39.92 (12/12) |
| Q3 | CAR 31.27 (11/11) | LV 73.58 (12/12) | SEA 5.91 (11/11) | MIN 39.73 (11/11) |
| Q4 | MIN 39.45 (11/11) | DEN 90.27 (11/11) | SF 12.09 (11/11) | PHI 39.82 (11/11) |
| H1 | SEA 79.00 (11/11) | TEN 164.18 (11/11) | JAX 29.82 (11/11) | LV 64.83 (12/12) |
| H2 | LAR 86.45 (11/11) | DAL 142.92 (12/12) | SEA 27.45 (11/11) | NYJ 65.92 (12/12) |

Cleveland’s first-quarter running back figure uses 464 rushing yards in ten known games and 72 official carries. One eligible game has unresolved position production. The downloadable comparison includes numerators, paired attempts, confirmed zero-yard periods and source revisions for every listed extreme. [Independent calculation and source receipts](period-rank-verification.json)

## Population and credit contracts

| Season | Qualified role or team | Game-period yardage at full game | Known official-attempt pairs |
|---|---|---:|---:|
| 2025 | QB passing | 542/544 | 539/544 |
| 2025 | RB rushing | 500/544 | 500/544 |
| 2025 | All-position team passing | 544/544 | 544/544 |
| 2025 | All-position team rushing | 544/544 | 544/544 |
| 2026 | QB passing | 358/358 | 358/358 |
| 2026 | RB rushing | 353/358 | 353/358 |
| 2026 | All-position team passing | 358/358 | 358/358 |
| 2026 | All-position team rushing | 358/358 | 358/358 |

Quarter, half and regulation totals use official play-period attribution. Overtime has a separate population of 14 games in 2025 and 13 in 2026. All-position passing uses gross credited yards. All-position rushing retains quarterback, signed and lateral awards. Position profiles use evidence for the individual’s role in that game. Full game totals require every included game-period, while means and rates disclose their own qualifying subsets. Season summaries cover recorded finals. Week-specific rows show only that week. Competition ties share rank.

Positive player-game participation qualifies an individual for each observed team period. A player can have zero credited yards or attempts in such a period without evidence of an individual snap in that quarter. Per-appearance averages include those verified zero outcomes. A zero-attempt observation has no standalone yards-per-attempt rate. An unplayed overtime, a bye and an unresolved outcome each have explicit support states.

The 2026 review covered ten identified players. It supplied 24 RB and 21 FB appearances belonging to nine of them, and withheld eight contested Jacksonville WR/CB player-games from strict position attribution. The replay bound 40 affected team-games to their original official play credits and reapplied 660 reviewed position-period outcomes. Earlier seasons retain their own source roles. [Event-level role and source commitments](period-rank-role-bindings.json)

An independent cross-check found three New Orleans 2025 game sides in which the yardage outcome admitted a numeric exposure even though separately reviewed QB attempts remained unknown. The final rate builder requires both qualifications. It retains the known yards for Weeks 9, 10 and 12 in the production calculation and excludes those games from QB rate comparisons. This correction also propagates to the eligible historical opponent-rate sample.

## Independent reconstruction

An independent implementation summed official credited plays by person and quarter, checked them against qualified full-game position totals and constructed the schedule from both offensive and defensive perspectives. It calculated opponent residuals using at least three earlier same-season games for that period. It then independently compared values to every other eligible team or player in the same period, week and role. [Reference calculation](../../lab/rs_period_ranks_reference.py)

The comparison covered all 73,728 team rows and 31,416 player rows. All 1,916,928 team and 565,488 player field and rank checks passed. Across 2025 there were 2,095 eligible positive QB/RB player-games and 222 distinct people. Across 2026 there were 1,352 and 213, respectively. Two single-season manifests bind all 192 public partitions to their precise evidence editions. All 42,650 2026 row bodies reproduce the prior source edition hash after replacing the sole changed field, the source revision. Comparison of both schedule CSVs found ten changed rows and zero changes to the 179 included finals.

## Predictive results for the registered companion comparison

The independent replay examined 25,536 original evaluation cases from the earlier-week fixed methods. It reproduced 346 binary Brier scores, 346 natural-log losses and 288 each of MAE, RMSE and signed bias, plus 53,460 forecast and 9,084 outcome quarter/half addition checks. In exposed 2026 Weeks 6–12, the opportunity/opponent mixture had higher regulation MAE and Brier than the unchanged own-history control for both individual targets. Team estimates improved descriptively, with week-cluster intervals spanning zero for both metrics. The findings use statistical thresholds and grant no admission to the production selector. [Registered scientific scores, uncertainty and matched coverage](period-eval.json)

| 2026 regulation target | Known paired cases | Games | MAE difference | Binary Brier difference |
|---|---:|---:|---:|---:|
| qb_pass | 182 | 99 | +3.267 | +0.006654 |
| rb_rush | 390 | 100 | +1.419 | +0.010487 |
| team_pass | 200 | 100 | -0.835 | -0.001563 |
| team_rush | 200 | 100 | -0.712 | -0.018840 |

Differences are mixture minus own-history. The standing study used its original player qualification. The new historical position corrections are a separate descriptive edition.

## Offline verification

The owner archive supplies the original two qualified frames, saved scientific cases, input bindings and both revised schedule bodies. From the repository root, set `EVIDENCE` to the extracted supplement evidence directory and run the following commands. Each season check writes the independent cell ledger and a summary in the private evidence tree.

```sh
for season in 2025 2026; do
  python -m lab.rs_period_ranks_reference --input "$EVIDENCE/$season/inputs.json.gz" --season "$season" --pack site/data/period_rankings --output "$EVIDENCE/period-ranks"
done
python -m lab.rs_period_ranks_audit --evidence "$EVIDENCE" --output "$EVIDENCE/period-rank-verification.json"
python -m unittest discover -s tests -p test_rs_period_ranks.py -v
```

The verified machine-readable result has SHA-256 `d4eb0662f7e0981c48cb0ec84ac0c31ada48a57a51754e51adfbf100b2ce02f8`. The twelve scoped regressions exercised missing official attempts, zero and incomplete periods, source-bound roles, lateral and non-QB credits, trades, future-input mutation, ties, wrong-source rejection, idempotent merging and altered partitions.
