# Section 91 · How much did the first-six ranking help?

**Keep both reception directions under prospective review.** The full Website method picked 37 winners per 60 requested slots on each side over 10 weeks. When the same players qualified for the same direction, replacing full ordering with raw ordering reduced Over wins from 37 to 33 and Under wins from 37 to 35. Half adjustment was close, with 36 and 35. Allowing each method its own side choices gave raw 34 and 35.

[Rules fixed before this calculation](https://github.com/NickNicky19/NFL-matchup-context-lab/commit/70d9bddd3867c685debc0f0ea322e005ff01b218) · [Results by week and method](attribution.json) · [Current issues](status.md) · [Cumulative dispositions](requirements.json) · [Release scope](verification.md)

## An equal hit count can hide different signals

Website primary lines, 2026 Weeks 5–14. These category lists were reconstructed from preserved pregame boards. Each row has 60 requested and filled. The last two columns show expected wins if the order within the same method’s weekly side pool were random, then the actual difference. Expectations can be fractional.

| Category | Side | Method | W–L | DNP | Unknown | Decided accuracy | Random order | Ranking gain |
|---|---|---|---:|---:|---:|---:|---:|---:|
| Receptions | Over | Full | 37–21 | 2 | 0 | 63.8% | 30.13 | +6.87 |
| Receptions | Under | Full | 37–21 | 0 | 2 | 63.8% | 32.92 | +4.08 |
| INT thrown | Over | Raw | 37–22 | 0 | 1 | 62.7% | 36.15 | +0.85 |

For interception Overs, simply sampling the entire category board on that side would already average 35.46 wins. Holding the raw direction pool fixed leaves less than one win of ranking advantage. Removing one week can reverse that advantage. This is a different method from player-history interception Overs.

For reception Overs, full ordering beat a random order in six weeks, trailed in three and tied once. For Unders it led in seven and trailed in three. Dropping any one week left +4.34 to +8.59 Over wins and +2.08 to +6.31 Under wins versus random. Dropping one game left +5.47 to +7.73 and +2.33 to +4.87. Even resolving all unknown terms adversely leaves +5.01 and +2.82 respectively at fixed DNP status. These are sensitivity ranges. They do not establish a future gain against a competitive provider.

The [original matched controls](../section89/README.md) were much closer. With each method choosing its own side, full beat raw by 5.0 percentage points per requested Over slot and 3.3 points per Under slot. Section 89’s paired 95% ranges for full minus raw were −6.7 to +16.7 and −6.7 to +11.7 points by week. By game they were −15.0 to +25.0 and −10.0 to +16.7. Both comparisons remain compatible with deterioration. The arms shared 34 of the 60 Over picks and 38 Under picks.

In just W13–14 full won 7 vs raw 6 for reception Overs and 8 vs 9 for Unders. No matched challenger cleared the prior 40-comparison check. Retain the original 36-week confirmation requirements with the first eligible capture in W16. No interim test or policy switch.

## All Website categories

Each cell is **actual wins / filled slots (gain in wins against random order)**. All methods had 60 requested positions per side. Compare within a row. Each method chooses its own direction. A small number of available candidates can make the ordering irrelevant.

| Category | Side | Raw | Half | Full |
|---|---|---:|---:|---:|
| Passing yards | Over | 34 / 60 (-0.49) | 33 / 60 (-0.15) | 34 / 59 (+0.32) |
| Passing yards | Under | 26 / 58 (-1.94) | 25 / 60 (-2.89) | 32 / 60 (+2.76) |
| Passing TDs | Over | 27 / 59 (-0.28) | 27 / 59 (-1.29) | 25 / 60 (-3.46) |
| Passing TDs | Under | 36 / 58 (+2.42) | 36 / 57 (+2.16) | 34 / 56 (+0.83) |
| Completions | Over | 27 / 55 (-0.07) | 33 / 57 (+3.82) | 30 / 57 (+2.47) |
| Completions | Under | 28 / 59 (-0.16) | 27 / 57 (-0.83) | 28 / 56 (+1.52) |
| Passing attempts | Over | 25 / 56 (-1.02) | 22 / 54 (-1.49) | 22 / 57 (-5.18) |
| Passing attempts | Under | 27 / 55 (-2.32) | 33 / 56 (+4.70) | 33 / 56 (+3.45) |
| Interceptions thrown | Over | 37 / 60 (+0.85) | 34 / 59 (-1.67) | 35 / 59 (-1.03) |
| Interceptions thrown | Under | 20 / 45 (+0.94) | 20 / 45 (-0.06) | 22 / 45 (+0.44) |
| Rushing yards | Over | 24 / 60 (-3.73) | 26 / 60 (-0.88) | 23 / 60 (-3.42) |
| Rushing yards | Under | 35 / 59 (+1.12) | 31 / 60 (+0.62) | 30 / 60 (+0.85) |
| Rushing attempts | Over | 22 / 58 (-4.97) | 24 / 58 (-1.72) | 22 / 58 (-1.98) |
| Rushing attempts | Under | 27 / 54 (-3.71) | 29 / 54 (-0.72) | 29 / 54 (+0.27) |
| Receptions | Over | 34 / 60 (+3.97) | 36 / 60 (+5.98) | 37 / 60 (+6.87) |
| Receptions | Under | 35 / 60 (+1.29) | 35 / 60 (+1.59) | 37 / 60 (+4.08) |
| Receiving yards | Over | 30 / 60 (+0.04) | 26 / 60 (-3.94) | 27 / 60 (-3.32) |
| Receiving yards | Under | 34 / 60 (+3.47) | 30 / 60 (-0.61) | 34 / 60 (+2.72) |
| Rush + receiving yards | Over | 20 / 58 (-6.39) | 19 / 58 (-7.39) | 20 / 57 (-6.01) |
| Rush + receiving yards | Under | 26 / 54 (-0.54) | 31 / 55 (+3.92) | 32 / 58 (+3.02) |

**Adverse results matter.** Rushing plus receiving Overs finished about six to seven wins below random ordering for all three point methods. Full adjustment won just 20 of 60 requested there. Full receiving-yard Unders tied raw at 34 and half passing TD Unders tied raw at 36. Ordering above random does not automatically beat raw. Anytime TD requires an authenticated event and action contract. Exact chart-PPR requires scoring and components matched to the original offer. Other markets retain [their own assessments](../section89/scope.md).

## The earlier rushing Under result changed direction

In W5–12 on the Section 78 common board, the equal player and defense mix confirmed 32 wins with ten losses in 42 filled slots. Week 5 supplied zero common cases and six empty slots. Of the 9.54 wins over blind Under selection from that board, 1.55 came from restricting to the model’s Under players, 0.27 from its choice of line where there was more than one, and 7.72 from ordering. Defense alone won 30. The mixture’s lead over defense disappears without Week 12.

In W13–14 on a separate Sleeper cohort, equal-mix Under ordering finished below random in both weeks. Its five wins were 1.58 below expectation while raw had eight wins, 1.32 above. On Overs the same mixture had nine wins, 2.43 above. Keep the original sides. Two inspected weeks on a different board cannot support a reversal. The S78 period, Website and Sleeper results reuse players and games. Do not add them together.

## How the comparison works

* Same original lines, offers, statistical outcomes, weeks, arm definitions, ties and one-athlete limit as [Section 89](../section89/registration.json) and [Section 90](../section90/registration.json). The 4,648 Website common rows, 6,401 earlier multibook terms, and 447 and 478 later Sleeper terms have different coverage. No new training, weights, or forecast issuance.
* Start with an unbiased draw of up to six athletes in the category each week, scoring the requested side. Each athlete gets equal weight. If an athlete has several lines, average over those terms. The reference is an exact average over possible draws, calculated after outcomes for evaluation only.
* Change the number drawn to actual fill, restrict to the method’s side candidates, keep its preferred term per athlete, then apply its actual order. The four changes sum to excess wins over the starting board. Effects depend on this sequence. They cannot establish causation.
* In the JSON, board, same_fill, pool, top_term and win are successive expected or actual counts. The difference between win and top_term isolates ordering. Weekly draws stay separate and count up to six positions each. Empty slots, ties, DNPs and unknowns earn zero confirmed wins. The analysis never removes a failure or fills a vacancy after kickoff.
* Shared offers cancel in signed contributions. Delete a whole game or week without replacing any players or recomputing weights. The JSON records these ranges and bounds when ungraded terms resolve favorably or unfavorably. Descriptive only. Prior exposure and multiple comparisons prevent using this screen to declare a winner. Statistical outcomes cannot establish venue action, payouts or joint probabilities.

### Recommendation

Continue reception Overs and Unders with raw, half and full together. Keep raw interception Overs as a base-rate control and player-history Overs separate. Retain the equal mixture and defense alone on both rushing sides with the original clocks. Preserve the adverse combination-yard results. Pause new formulas and new sports while collecting genuinely pregame orders and authenticated outcomes.
