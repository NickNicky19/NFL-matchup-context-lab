# Did comparable offenses change their playcalling against this defense?

The fixed opponent-conditioned forecast changed reception probabilities and first-six memberships, but it failed to establish better neutral playcalling or better first-six selections on either side. Two previously examined seasons supplied 646 offensive team-game forecasts across 323 games and 22 season-weeks. No prospective forecast or new fit was issued in this study. [Registration](tactical-registration.json) · [Independent Git readback](tactical-readback.json) · [Machine-readable results](tactical-results.json)

## Team playcalling

The experiment compares an offense with itself. Before each earlier opponent faced the defense, we calculated that opponent’s typical dropback share and its own earlier baseline for each statistic. Every eligible prior opponent contributed its subsequent departure, including games with negative departures and poor offensive results. The weight decreases continuously with the difference between the two offenses’ earlier dropback shares. A fixed four-game weight at zero shrinks the expected change. The resulting forecast uses no target-game plays, scoreboard or workload. This tests observed tendencies. The source records do not identify coaching intent.

| Team target, mean absolute error | League history | Offense history | Existing offense/defense mixture | New analog departure |
|---|---:|---:|---:|---:|
| Neutral dropback share, percentage points | 8.384 | 8.663 | 8.355 | 8.647 |
| Ordinary dropback share, percentage points | 8.387 | 8.663 | 8.113 | 8.404 |
| Official pass attempts | 6.265 | 6.552 | 6.147 | 6.450 |
| Credited targets | 6.017 | 6.327 | 5.886 | 6.184 |
| Recorded designed-run proxy | 5.565 | 5.802 | 5.469 | 5.760 |
| Scrambles | 1.343 | 1.234 | 1.265 | 1.259 |
| Sacks | 1.485 | 1.450 | 1.441 | 1.488 |

The primary neutral-share MAE difference was −0.015 percentage points on 645 team-games. The paired whole-game 95% interval was −0.212 to +0.182 percentage points. The whole-season-week interval was −0.218 to +0.184. The observed change was favorable in 2025 and unfavorable in 2026. Arizona had no qualified neutral snaps in its 2025 Week 15 game at Houston, leaving that share undefined. The other team outcomes cover all 646 forecasts. Secondary comparisons are descriptive. [All four methods, seasons, denominators, bias and RMSE](tactical-results.json)

The source archive spans 451 completed games. The neutral period is quarters one through three with preplay score difference within seven. The ordinary tactical dropback numerator counts qualified passes, sacks and scrambles. In 2025 there were 19,734 ordinary dropbacks and 17,439 official pass attempts across 272 games. In 2026 there were 13,161 ordinary dropbacks and 11,707 official pass attempts across 179 games. An official spike may carry an attempt credit while being outside the ordinary tactical population. Official attempts and target counts were independently reconciled with the weekly source credits in the earlier ranking supplement. The current source audit retains 54,713 nonconversion, nondeleted pass/run rows with down, distance, field position, clock, score, EPA and source pass-over-expectation. The public output includes 178 descriptive situation strata. Target-game values were withheld from forecasts. Pass/run EPA measures effectiveness; pass share measures frequency. [Input locks](tactical-inputs.json) · [Original team and positional evidence](../ranking-supplement/README.md)

## Where the team signal went

Each player's share of the offense's earlier credited targets was held fixed. For 201 team/offer groups, named-player shares plus the remainder conserved the available team target budget. The primary player branch used positive offensive appearances, separately identified earlier player/team target share and catch rate, and the unchanged raw provider point. An unsupported branch retained the original player forecast. Grades were read after sealing the forecasts. Two offers on one underlying outcome were retained separately for exact-line scoring and reduced to a single player-game for numerical comparisons when their points agreed. One conflicting provider-point group was withheld from that comparison.

| Historical reception measure | Unchanged | With opponent departure | Evaluation population |
|---|---:|---:|---|
| Individual target MAE | 2.155345 | 2.149881 | 947 qualifying player-games, 257 athletes, 104 games |
| Raw reception projection MAE | 1.556795 | 1.557206 | 958 player-games, 256 athletes, 104 games |
| Binary Brier | 0.245057 | 0.244658 | 1,802 positive-use decisions, 256 athletes, 98 games |
| Natural-log loss | 0.683239 | 0.682422 | Same 1,802 |
| Tied-score AUC | 0.5761 | 0.5846 | Same 1,802 |

The unchanged probability law is the saved Section 79 half-contracted local provider-error law. Both arms use exactly the same earlier residuals, donor weighting, provider forecast and original external threshold. Only the incremental reception shift moves the threshold within that distribution. Neutral Brier was 0.250000 and earlier prevalence scored 0.248321. The paired Brier change was −0.000398. Game-block and week-block 95% intervals were [−0.002314, +0.001495] and [−0.001923, +0.001095]. Unchanged-provider MAE moved in the unfavorable direction. These indicators answer different questions.

There were 1,951 original reception offers and 1,000 distinct athlete-games. Each term was an individual player's actual archived Sleeper or DraftKings line. All had team-context support, 1,910 passed the additional player gate, and 1,874 had an unchanged probability law available. Of all 1,951 statistical terms, 858 finished Over, 1,040 Under, eight were statistical DNPs and 45 remained unknown. Proper scoring required demonstrated positive offensive use and an available law. The Section 80 broad historical intersection had 637 source terms and 580 proper-score decisions. Its Brier moved from 0.244029 to 0.243000. The strict two-sided intersection had 19 source terms and 11 proper-score decisions. Its Brier moved from 0.235089 to 0.233328. The original books, clocks and counts supply no full-board PrizePicks ranking, qualified PrizePicks action or settlement. [Masks and full-fallback/supported analyses](tactical-results.json)

## First six

Eight historical slates requested 48 slots per side. Each arm filled 42. Week 5 lacked the necessary original provider-error donor bank, and the remaining seven weeks supplied the scores. Fixed-side rankings held the Website side fixed and changed only the order. The complete policy allowed the law to choose each offer's side. Exact ordering and one-athlete-per-list rules applied throughout.

| Mode | Side | Unchanged W–L–unknown | With opponent departure W–L–unknown |
|---|---|---:|---:|
| Fixed Website side | Over | 25–16–1 | 24–18–0 |
| Fixed Website side | Under | 27–14–1 | 25–16–1 |
| Fixed Website side | Mixed | 23–18–1 | 23–18–1 |
| Complete policy | Over | 25–16–1 | 24–18–0 |
| Complete policy | Under | 26–15–1 | 25–16–1 |
| Complete policy | Mixed | 22–19–1 | 24–17–1 |

The challenger changed 1,691 probabilities and 212 preferred directions among 1,874 supported historical offers. Both complete side-specific lists lost one confirmed win; the mixed list gained two. The challenger produced one all-hit Over list against zero for the unchanged law, with overlapping fixed and complete studies. These are observed lists. No six-leg probability or financial outcome follows. The existing Website, scheduled studies, and previously frozen forecasts retain their original policies and identities.

The producer's second calculation reopened all 646 team forecast records, checked all 4,502 donor memberships and 4,522 forecasts, and reconstructed every one of 576 ordered lists. Its separate scope also covers 201 conserved budgets, 1,910 personal propagation calculations, 49 distinct adjacent threshold comparisons, and independent fixed-rule tests. All four focused regression tests passed. Source clocks limit both historical seasons to exposed development. The registered primary result and the two side-specific first-six comparisons do not support a new prospective candidate. [Reference receipt](tactical-reference.json) · [Source and output hashes](tactical-results.json)
