# Historical H1 probability calibration and Under selection

The constant 0.50 reference had lower binary Brier than all six earlier-frequency controls on the **2,198 corrected statistical outcomes**. Full-strength calibrated odds gave the chosen side an average 92.75% probability on its 21 highest-confidence offers. Seven hit. The corrected Week 9–12 data provide evidence against treating those outputs as reliable 90% probabilities. [Registration, committed before scoring](https://github.com/NickNicky19/NFL-matchup-context-lab/blob/b1373d42a825bf26a9ca481caced4f8585501fac/docs/registrations/h1-diagnostics-audit4.json) · [Scores and paired uncertainty](probability-diagnosis.json) · [Reliability rows](probability-reliability.json)

## Which populations entered

All cases belong to the original 2026 H1 v1 external half-point frame. It covers 2,303 offers, 284 players and 56 games in W9–12. Original results covered 1,960 decisions. The full retrospective grade version covered 2,198 decisions across 271 players in the same 56 games, plus 89 unknowns and 16 statistical DNPs. The two unissued source-fallback residual probabilities both had unknown outcomes. C trained the saved residuals on W6–7 and used W8 for the three eligible calibration categories. The tactical product reused those frozen residuals. Every score here concerns a statistical football outcome. There were zero verified venue settlement or unconditional exact-offer probabilities. The original v1 grades and the separately held W12 v2 products retain their own identities. [Original and later grade commitments](../audit3/selection-sensitivity.md) · [C source registry](../../registry/probability-audit-inputs.json)

The first fixed control counted original known Overs against the exact saved external thresholds from W6–7. Of 1,021 training offers, 897 contributed a decisive grade across 202 players and 28 games, 122 lacked a numeric grade and two were outside the literal provider panel. The W6–8 sensitivity used 1,330 decisive offers among 1,527, across 231 players and 42 games. Both sets used the original later-retained reports and skipped every W9–12 outcome. Their source hashes and historical origins are in the machine report. They support a historical experiment. The prior outcome collection clocks do not establish an authenticated live probability issue at the earlier dates.

| Historical baseline | Brier on original labels | Brier on corrected labels | Corrected natural-log loss |
| --- | ---: | ---: | ---: |
| Neutral 0.50 | 0.250000 | 0.250000 | 0.693147 |
| W6–7 pooled rate | 0.249519 | 0.252259 | 0.697670 |
| W6–7 category rate | 0.248965 | 0.254258 | 0.701753 |
| W6–7 category plus exact threshold | 0.248256 | 0.256746 | 0.707235 |
| W6–8 pooled rate | 0.249609 | 0.252928 | 0.699013 |
| W6–8 category rate | 0.249263 | 0.256285 | 0.705913 |
| W6–8 category plus exact threshold | 0.247696 | 0.258437 | 0.710897 |

On the corrected labels the W6–7 category rate exceeded neutral Brier by **0.004258**, with a paired game-block 95% interval of +0.001316 to +0.007128. The exact-threshold version exceeded neutral by 0.006746, interval +0.002167 to +0.011204. Adding exact threshold to the earlier category rate changed Brier by +0.002489, interval −0.000116 to +0.005186. The specific historical label population changed the apparent direction of the comparison against neutral.

## Forecast probabilities and discrimination

| Frozen product | Corrected Brier | Log loss | Mean predicted Over | Actual Over | Linear reliability slope | AUC |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Neutral | 0.250000 | 0.693147 | 0.5000 | 0.4722 | Unidentified | 0.5000 |
| W6–7 category | 0.254258 | 0.701753 | 0.5289 | 0.4722 | 0.1693 | 0.5052 |
| C raw, no adjustment | 0.279412 | 0.762871 | 0.6108 | 0.4722 | 0.2173 | 0.5302 |
| C calibrated, no adjustment | 0.271657 | 0.743628 | 0.5693 | 0.4722 | 0.1964 | 0.5313 |
| C calibrated, full strength | 0.280070 | 0.769649 | 0.5759 | 0.4722 | 0.1232 | 0.5224 |
| Tactical, no-adjustment residual bank | 0.279949 | 0.765044 | 0.6111 | 0.4722 | 0.2238 | 0.5329 |

The full calibrated law assigned 10.37 percentage points too much probability to Over on average. Within the registered probability bins its squared reliability error was 0.030321 and its resolution was 0.000940. Its descriptive linear intercept and slope were 0.4013 and 0.1232. A payout model cannot use that retrospective slope as a fitted calibration. The machine report provides signed bias, fixed-bin probability error, separation, the exact grouped Brier decomposition including the within-bin remainder, paired scores and endpoint contradictions. No probability was modified.

The corrected game-block interval for full calibrated minus W6–7 category Brier was +0.016171 to +0.035659, around +0.025812. Full-minus-neutral was +0.030070, interval +0.019425 to +0.041263. Comparisons retain both forecast and outcome availability in each category; the direct reception law has 543 graded outcomes and no estimates in other categories. [Statistical calculation](../../lab/probability_diagnosis_stats.py)

### The twelve inherited categories

| Statistical target | H1 offers | Corrected decisive | W6–7 category Brier | C full calibrated Brier |
| --- | ---: | ---: | ---: | ---: |
| Passing yards | 112 | 110 | 0.25397 | 0.29205 |
| Passing touchdowns | 112 | 110 | 0.26976 | 0.31806 |
| Completions | 111 | 109 | 0.26129 | 0.28715 |
| Passing attempts | 111 | 109 | 0.24816 | 0.27487 |
| Interceptions | 101 | 100 | 0.24919 | 0.26271 |
| Rushing yards | 290 | 281 | 0.25536 | 0.29078 |
| Rushing attempts | 162 | 158 | 0.25342 | 0.28192 |
| Receptions | 583 | 543 | 0.25502 | 0.27399 |
| Receiving yards | 587 | 545 | 0.25131 | 0.27368 |
| Rushing plus receiving yards | 134 | 133 | 0.25236 | 0.27645 |
| Anytime touchdown | 0 | 0 | Unavailable | Unavailable |
| Exact chart-PPR | 0 | 0 | Unavailable | Unavailable |

Neutral scored 0.25 in each of the ten scored categories. Passing attempts and interceptions had slightly lower observed loss under the category-frequency control. The remaining eight had higher loss. Source scope supplies neither an anytime-score contract nor a fully observed exact chart-PPR target on these offers. No category winner passed an independent future test.

## High-confidence outcomes

Each cutoff uses the higher of its paired Over and Under probabilities. A probability of exactly 0.50 abstains. Counts include all eligible offers that received that confidence, including unknown outcomes and statistical DNPs. These are nested cutoffs on the same four weeks.

| Full calibrated chosen side | Issued / graded | Players / games graded | Mean probability on graded | Hits / graded | Game-block 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| At least 80% | 234 / 222 | 120 / 53 | 84.57% | 111 / 222 | 41.28%–58.87% |
| At least 85% | 92 / 88 | 56 / 42 | 88.37% | 43 / 88 | 36.14%–62.32% |
| At least 90% | 21 / 21 | 17 / 15 | 92.75% | 7 / 21 | 13.04%–52.38% |

Nineteen of the 21 full-strength calls above 90% were Overs, and five hit. Both of the two Unders hit. For tactical probabilities the corresponding chosen-side records at 80/85/90% were 110/214, 43/73 and 5/8. All three W6–7 frequency controls issued zero predictions at or above 80%. One-event cells have an unavailable game-block interval. The 10,692 downloadable rows include ordinary Over, ordinary Under and chosen-side populations for both grading versions, fixed bin widths, issued and scored demographics, unknowns, DNPs and uncertainty. [All reliability rows](probability-reliability.json)

## The Under selector, holding different parts fixed

Four Website Top 12 Under lists used 48 of 371 eligible Under slots, which contained 222 later statistical wins. The original scaled-gap order captured 37 wins and nine losses with two DNPs. On exactly the same eligible side and capacity, C full-strength probability ranking captured 30 wins and 18 losses. Replacing the mask with the C full probability procedure’s own eligibility expanded the pool to 464 opportunities and 275 wins, yet its selected list achieved only 31 wins and 17 losses. Tactical ranking on the fixed Website side captured 33 wins out of those 222. All calculations use the original order for each list.

The full Website and C own-probability lists shared 29 slots. Among 19 Website-only members, 14 were quarterbacks and their grades were 10–3 with one DNP. C’s 19 exclusive members included 16 running backs, 6–10. Seventeen of C’s exclusive members appeared in none of the three original no/half/full scaled-gap lists and went 6–11. All 19 C-exclusive actuals were known and nonzero; none of those losses came from a newly imputed zero. In the two exclusive groups, the mean minimum Under-oriented margin across the three historical point strengths was 0.751 category-scale units for Website and 0.270 for C. Under the fixed Website side the C-exclusive members still went 6–12. This traces losses to changes of ordering and membership under the observed masks. It cannot establish that stronger margins or particular positions cause future success.

The no/full comparison gives a different margin result. Full-only versus no-adjustment-only members had mean minimum margins of 0.541 and 0.848, although the full-only members went 18–4 with one DNP and no-only went 14–9. Broad agreement or a larger minimum margin did not explain every observed improvement. These scores neither construct nor retrospectively issue the Website owner’s prospective agreement or worst-margin selector. The 64 existing weekly mask/capacity/ticket records and 523 decompositions preserve first-six order, losses, and uncertainty about venue action and joint-ticket probability. [Membership comparison](probability-diagnosis.json) · [Original ordered evaluations](../audit3/selection-sensitivity.md)

## Reproduction and qualification

The comparison uses the existing Lab’s fixed-method authority, the independently preserved C H1 pregrade issue and two grade revisions. The six empirical probabilities count earlier events under a specified rule. No probability-model fit, recalibration or new selection issuance was executed. Evaluation weeks, category means and prior selection outcomes were development-exposed. Dependence-aware intervals use 2,000 whole-game draws in original case order and paired scores retain leave-one-week-out bounds. Comparisons across categories and confidence levels are descriptive. Prospective qualification and joint-ticket or venue probabilities remain open.

The owner replay command reads original H1 rows, exact frozen orders, repaired grade lineage, the original source panel and the earlier Website offer reference. Case joins and score inputs remain in the owner evidence directory. The public results contain aggregated outcomes and commitments. Tests include nonzero endpoint loss, tied ranks, future-input mutation, permutation, incomplete training rows, identical book/line/period, DNP, support and confidence thresholds. [Source](../../lab/probability_diagnosis.py) · [Regression tests](../../tests/test_probability_diagnosis.py)

A separate standard-library reader reopened C’s original frozen probabilities and grades, the actual Website reference, and the literal provider panel. It reproduced all 374 applicable probability-score panels and 102 chosen-side confidence panels. Maximum binary Brier difference was zero. It counted 897 and 1,330 earlier decisive observations independently. The tactical probability reuses a separate Lab calculation and was excluded from this C-source check. [Independent result](probability-reference-check.json) · [Independent calculation](../../lab/probability_diagnosis_reference.py)
