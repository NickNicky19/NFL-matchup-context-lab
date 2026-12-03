# H1 final statistical outcomes and the original forecast orders

The original W9–12 frame contains 2,303 half-point offers over 56 games and 284 players. The previous edition decided 2,198 cases. The final-roster and official-credit evidence decides 2,242, documents 55 statistical DNPs, and leaves 6 outcomes unresolved. These are 2026 historical statistical grades. No case has a verified bookmaker settlement.

Of 83 changed labels, 44 supplied numeric outcomes and 44 of those were zero. The other changes supplied explicit DNP evidence. All 198 previously known category/arm scores reproduced exactly. Each new numeric observation had positive offensive snaps and fell below its original line. These new labels came from 20 players across 18 games. The two extra source-fallback offers remained outside the 8,664-case provider panel and both were recorded as statistical DNPs.

## Probability on the frozen offer population

| Saved arm | Earlier Brier | Final Brier | Final natural-log loss | Final matched forecasts |
|---|---:|---:|---:|---:|
| neutral | 0.250000 | 0.250000 | 0.693147 | 2242 |
| prior_w6_7_category | 0.254258 | 0.254810 | 0.702858 | 2242 |
| 0_raw | 0.279412 | 0.282803 | 0.770343 | 2242 |
| 0_cal | 0.271657 | 0.273648 | 0.747860 | 2242 |
| 0.5_raw | 0.281306 | 0.285007 | 0.778102 | 2242 |
| 0.5_cal | 0.274600 | 0.277070 | 0.757905 | 2242 |
| 1_raw | 0.285378 | 0.289312 | 0.793191 | 2242 |
| 1_cal | 0.280070 | 0.282961 | 0.775897 | 2242 |
| direct | 0.274259 | 0.279411 | 0.762642 | 564 |
| tactical | 0.279949 | 0.283268 | 0.772367 | 2242 |

On the same 2,242 final labels, full-strength calibration lowered Brier by 0.006351 relative to its own raw law. The game-block interval for the calibrated-minus-raw difference was [-0.008595, -0.003860]. Against neutral, calibrated Brier was 0.032961 higher [0.022188, 0.044055]. Full-strength calibration improved binary Brier for receptions and receiving yards and worsened it for rushing yards. The other seven available categories retained the registered fallback. Anytime TD and exact chart-PPR had no compatible H1 offer in this issue.

Full-strength calibrated sides at or above 90% had 7/21 hits on the earlier labels and 7/21 on the final edition. The model issued 21 directions in this range across 15 games and 17 players. The average submitted probability among graded sides was 92.745%, versus 33.333% observed. The game-block interval for the observed rate was 13.0%–52.4%.

## Frozen Top Under selections

| Method | Earlier wins–losses | Final wins–losses | DNP / unknown | All-hit first-six weeks |
|---|---:|---:|---:|---:|
| website | 37–9 | 37–9 | 2 / 0 | 1 / 4 |
| alpha_0 | 33–14 | 33–14 | 1 / 0 | 1 / 4 |
| alpha_0.5 | 36–11 | 36–11 | 1 / 0 | 1 / 4 |
| 0 | 30–18 | 30–18 | 0 / 0 | 1 / 4 |
| 0.5 | 34–14 | 34–14 | 0 / 0 | 1 / 4 |
| 1 | 31–17 | 31–17 | 0 / 0 | 0 / 4 |
| 1_rank_only | 30–18 | 30–18 | 0 / 0 | 0 / 4 |
| tactical_website_mask | 33–14 | 33–14 | 1 / 0 | 1 / 4 |

Every Top Under and first-six result held across all 12 methods. The only list change was a previously unknown tactical Top Over that became a statistical DNP in both tactical masks. The Website row is the original full-strength scaled-gap order. Alpha rows change point strength under scaled-gap selection. The C strength rows rank frozen probabilities under their own eligible populations. Rank-only rows reorder the original Website-side candidate pool. A statistical all-hit ticket requires every selected leg to win; a statistical DNP does not establish a book’s void policy.

The original 96 orders and all 2,303 identities, forecasts and eligibility masks were retained. Training, W8 calibration and all thresholds were held fixed. Four previously exposed weeks cannot establish a prospective benefit or a calibrated six-leg ticket probability.

[Preregistration](https://github.com/NickNicky19/NFL-matchup-context-lab/blob/7924ece6fa5d7e1798c756adfcb8d4136d554241/docs/registrations/audit4-grade-sensitivity-v1.json) · [All scores, game-block intervals, confidence bins and ordered capacities](probability-final-labels.json) · [Earlier label edition](probability-diagnosis.json)
