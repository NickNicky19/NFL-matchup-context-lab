# Does prior player history help on recovered PrizePicks lines?

On 173 jointly graded half-point lines from the 2026 Week 2–3 Sunday boards, adding the player’s 2025 history to a same-position league distribution lowered binary Brier from **0.270244 to 0.251736**. A constant 0.50 scored **0.250000**. Both models won five of 12 requested first-six Over slots. The player model won eight Under slots to the league model’s six. Two historical weeks, with no independently witnessed Lab issue at these origins, cannot support prospective adoption.

## Source and forecasts

The CC BY 4.0 PropLine release contained 20,202 NFL rows explicitly naming PrizePicks. Identical NFL file bytes were recovered from the Kaggle and Hugging Face publications. The dated archive contains repeated opening/closing versions, variant and direction records; its publication followed the games. Original PrizePicks projection identifiers and independent platform settlements are unavailable. The independent source check resolved 20,876 dated side/value observations. Of those, 1,140 standard two-sided terms matched at the same observed time, covering 711 player-game-category identities. These earlier source-specific denominators differ from the study’s board. [Licensed source, row classifications and original clocks](licensed-archive.json)

The primary board used **Sunday 12:30 p.m. America/New_York**, before the scheduled kickoffs of the included games. For each athlete, game, category, standard tier and side, the study retained the most recent opening or closing observation in the preceding 24 hours. Both sides had to show the same numeric line. A tie in the latest recorded times with different lines, an absent side or an elapsed game excluded the case. A recently observed price establishes a recovered term. Its availability at every instant until the hypothetical decision remains unverified. The separate K−30 analysis used each game’s own clock. It supplies no league-wide weekly order. [Pregrade registration and readback](recovered-readback.json)

The league control uses all 2025 positive-offensive-appearance values for the identical position and category; at least 20 observations in four games are required. The player model adds the player’s own observations at that position to eight league pseudo-observations, or falls back to league when fewer than four player games qualify. Both preserve signed yardage and verified zeros. Neither uses 2026 games as features. The role and statistical sources are later-retained editions. Prices, target-week workloads and outcomes did not enter the forecasts. Frozen exact probabilities and orders were persisted before the scorer read the positive-use finals. Sufficient original H1 Website/provider or A/B/C forecasts at the same PrizePicks decisions were unavailable. C’s contemporaneous native September studies used Pinnacle terms. [Sources, methods and contracts](recovered-registration.json)

## Common weekly board

| Week | Eligible player/game/category terms | Statistical More | Less | Tie | Unqualified or unknown |
|---|---:|---:|---:|---:|---:|
| 2 | 84 | 35 | 44 | 1 | 4 |
| 3 | 105 | 42 | 53 | 0 | 10 |
| **Total** | **189** | **77** | **97** | **1** | **14** |

The 189 terms represented 129 athletes, 160 distinct athlete-games and 28 games. All 14 unknowns lacked qualified offensive appearance; none was assigned a DNP, zero, Reboot or platform loss. Two terms had integer lines. The binary subset had 173 graded noninteger terms from 120 athletes and 28 NFL games. The full three-class and numerical endpoints include 175 known statistics and preserve the actual tie. Original selections against draft or source-defined player thresholds remain in their separate study editions. [Grade and selection tables](recovered-results.json)

| Research method | Binary Brier, 173 | Log loss, same 173 | AUC, same 173 | Class-sum Brier, 175 | Mean P(More), 175 |
|---|---:|---:|---:|---:|---:|
| 2025 league, same position | 0.270244 | 0.75315 | 0.516910 | 0.541748 | 0.393505 |
| 2025 player with league shrinkage | 0.251736 | 0.70005 | 0.572105 | 0.503957 | 0.425508 |
| Neutral, noninteger lines | 0.250000 | 0.69315 | 0.500000 | — | — |

The observed More rate on all 175 known outcomes was 0.440000. The player-minus-league paired Brier difference was **−0.018508**, with Bonferroni-adjusted 98.33% game-block interval [−0.040802, −0.000604] and week-block interval [−0.018827, −0.018129]. Only two weeks contribute to the latter interval. The study registered one-look retrospective intervals across Brier, complete first-six Overs and complete first-six Unders. Each interval used 10,000 paired resamples and preserved shared outcomes. These intervals describe this exposed comparison; the neutral reference remained stronger in aggregate.

Among 152 terms with four or more qualifying personal games, 140 noninteger terms were graded. League Brier was 0.27948 and player Brier was 0.25661. The other 37 terms used identical league probabilities in both methods; 33 were graded, scoring 0.23105. Thus the observed improvement over league came from changing the probabilities on the player-supported terms with the same opportunities and clocks. [Entire policy and support strata](recovered-support.json)

| Category | Offered / graded | Noninteger graded | League → player binary Brier | League → player MAE |
|---|---:|---:|---:|---:|
| Passing yards | 5 / 4 | 4 | 0.239683 → 0.178746 | 73.673 → 65.936 yards |
| Receptions | 18 / 17 | 15 | 0.328750 → 0.311372 | 1.821 → 1.659 receptions |
| Receiving yards | 124 / 117 | 117 | 0.266405 → 0.246006 | 18.498 → 17.642 yards |
| Rushing yards | 42 / 37 | 37 | 0.261966 → 0.253568 | 21.996 → 18.842 yards |

The receiving-yard cohort supplies most of the matched evidence. Four graded passing-yard terms are too few to infer a durable category advantage. MAE, RMSE and bias belong to each category’s own units. Aggregate numerical error across yards and counts has no decision interpretation. The other inherited categories and expanded markets lacked contemporaneous qualified terms in this specific licensed release. [Numerical, reliability and missingness breakdown](recovered-results.json)

## Ranking, directions and selection

Each side requested six slots per week and filled all twelve over the two weeks. A single athlete could occupy at most one slot per list. Fixed-side comparisons use league’s preferred direction to construct both pools; complete policies choose their own direction on the same 189 terms. Exact probabilities determine preference and rank, then stable athlete, game, category and numeric threshold break ties.

| Comparison | Over: league / player wins | Under: league / player wins | Mixed: league / player wins |
|---|---:|---:|---:|
| Ranking only | 5 / 4 | 6 / 8 | 5 / 8 |
| Each model chooses its own side | 5 / 5 | 6 / 8 | 5 / 8 |

Website-native production orders were unavailable at these hypothetical PrizePicks origins. Complete Over and Under each shared five of twelve selections across the two models. The league Over list recorded five wins, four losses and three unknowns; the player Over list recorded five wins and seven losses. Complete Over difference was 0.000 wins per requested slot, game interval [−0.417, +0.417], week interval [0, 0]. If all three unresolved league Overs won, the player-minus-league difference would be −3 wins. The league Under list went 6–6 and the player list 8–4. The +0.167 difference per requested slot had game interval [−0.417, +0.667] and week interval [+0.167, +0.167]. The equal week-level differences reflect only two observed weeks. No all-category six-pick list across the two weeks and two methods hit all six. Probability multiplied across six selections would have no independently qualified joint interpretation.

Over the entire common board rather than selected slots, the league’s chosen directions had 96 wins and 78 losses; the player model had 94 wins and 80 losses. Each also had one tie and 14 unknowns. Better player-history probabilities versus league coexisted with two fewer correct ordinary directions. The new results establish neither general selection superiority nor venue payment. [Original weekly and cumulative memberships and grades](recovered-results.json)

## Per-game snapshots and the integer sensitivity

| Variant at scheduled kickoff minus 30 minutes | Unique terms | Graded noninteger | League / player binary Brier | More-only / Less-only / both observed |
|---|---:|---:|---:|---:|
| Standard | 300 | 280 | 0.28355 / 0.26262 | 28 / 1 / 271 |
| Goblin | 310 | 306 | 0.27562 / 0.24725 | 97 / 52 / 161 |
| Demon | 489 | 477 | 0.15463 / 0.14632 | 256 / 121 / 112 |

Side and variant labels in this table are the supplier’s historical records. The Demon More event occurred on 103 of 477 graded terms. Low Brier on such a distribution cannot establish a high-accuracy selectable Under; many displayed terms evidenced only the opposite side. The player policy abstained on 270 of 489 Demon, 66 of 310 Goblin and 25 of 300 standard terms because its preferred direction was absent or tied. Shared players, games, variants and thresholds make these populations dependent. [Per-variant probabilities and actually observed directions](recovered-results.json)

At each original term, the class probabilities summed to one. A pregrade challenge found two adjacent-line reversals across 1,118 comparisons of the Over survival curve. They came from the same K−30 reception threshold pair, once per method. The original smoothing used a different total pseudocount for two possible outcomes at a half point and three at an integer. A separate sensitivity was registered **after original outcomes were opened**. For integer threshold *k* it computes More from the unchanged survival at *k* + ½, Less from one minus survival at *k* − ½, and tie from the difference. All observed adjacent threshold pairs then satisfied monotonicity. The two weekly and seven supplemental integer terms changed per method. Every noninteger forecast and all 120 ordered lists remained byte-identical. No observed tie received zero mass and no log loss was infinite. On the 175 weekly grades, player class-sum Brier changed from 0.50395657 to 0.50395728 and log loss from 0.70177240 to 0.70177340. This correction improves mathematical coherence; it does not establish higher predictive accuracy. [Original mathematical diagnosis](recovered-coherence-note.json) · [Separate registered sensitivity and checks](recovered-coherence-sensitivity.json)

**Disposition.** The player-history block improved historical point error in all four observed categories and probability quality against the role-league law. Neutral remained stronger on pooled standard-line Brier. Fixed Over ranking worsened by one confirmed pick, complete Over tied, and the two extra Under picks had a game-block interval spanning zero. There is no evidence here to replace the incumbent. A future test requires permitted original pregame terms, independently frozen forecasts at a common origin, positive-use final credits and sufficient distinct witnessed weeks. Actual platform action and a six-leg settlement each require their own evidence.
