# Why the 90% mixture missed

**The original 75% player / 25% defense law won 50 of 84 graded selections (59.52%) for which it assigned an average confidence of 93.03%.** It issued 89 such offers out of 6,401 supported offers (1.39%). Five outcomes were unknown. The 84 grades cover 30 players, 28 games, seven weeks and only 51 distinct player/game/category/threshold combinations. The 33.51 percentage-point shortfall has a game-block 95% interval of 20.12–46.89 points and a week-block interval of 19.14–47.87 points. The seven weeks were already exposed historical observations.

## What made the probabilities extreme

* **Saturated player history.** On 83 of the 84 graded offers, the individual player's previous outcomes were entirely on one side of the current line. The player component carried 75% of the mass. Median personal support was five earlier games in this tail, compared with seven across the 6,101 graded original directions. Combining both donor pools gave a median game-weight effective size of 7.50 in the tail and 10.77 overall. An effective size measures concentration of weights. Repeated players and shared offensive conditions can further reduce the independent information.
* **Agreement was insufficient.** Both components favored the same side on all 84 grades. The player mean indicated the same side in all 84. Neither a mean-versus-median reversal nor direct reuse of games was necessary for the misses. Among the 78 offers with no common NFL game between the donor pools, 48 hit. Four offers reused the same athlete/game credit in both donor pools and all four lost. These groups are too small and correlated for causal attribution.
* **The Under and Over groups differed.** The Unders hit 38 of 55 (69.09%) at 92.95% mean confidence. The Overs hit 12 of 29 (41.38%) at 93.18%. Receptions and passing touchdowns each went 15 of 19. Receiving yards went 2 of 8, rushing attempts 2 of 8 and combined yards 2 of 7. These are descriptive strata with repeated football outcomes.
* **Pregame snap histories do not isolate a cause.** Stable prior snaps yielded 20 of 29 hits, falling snaps 6 of 11, rising snaps 6 of 13 and insufficient prior snap history 18 of 31. The rule compares the mean of the two most recent positive-use same-team/role appearances to the preceding three with a ten-snap cutoff. On 37 graded offers, an earlier same-player/category literal-provider error did not exist. All 84 graded observations retained the credited full-game result. A causal injury, workload, role or market explanation would require stronger source clocks and independent evidence.
* **Recovered zeros changed who could be graded.** The native predecessor had 72 qualified common tail outcomes, including 40 hits. The current edition added 12 outcomes, including ten verified zeros, and added ten hits. All 72 matched values and directions agreed. Across the full common mask, 5,539 unchanged predecessor grades plus 743 additional positives gave 6,282 graded observations. Those 743 included 669 recovered zero credits and 74 nonzero credits. The observed Over frequency was 53.37% in the native-complete subset and 47.50% in the larger corrected population.

## What shrinkage changed

The registered hypothesis was that reducing extreme probabilities according to the effective number of earlier source games would improve Brier on the same offers. Player contributions received three quarters of the total weight, distributed equally across the player's qualified earlier games. Comparable opposing players shared one quarter of the weight, divided equally over distinct earlier defensive games and then over known peers within each game. Duplicate source-game weights were combined across both donor components. With effective size equal to the reciprocal of the sum of squared game weights, the challenger used four neutral pseudo-games. No parameters were estimated.

All pooled methods below used the same 6,282 positive-use graded offers across 282 players and 98 games in W6–12. These comprise 3,249 distinct player/game/category credits and 4,224 distinct player/game/category/threshold combinations. Of the 7,653 original W5–12 offers, 6,401 had sufficient player, opponent and unchanged literal-provider support. Of those, 32 were statistical DNPs and 87 remained unknown. Scores use binary Over Brier and natural-log loss. A directionless tie still receives a proper score.

| Method | Binary Brier | Log loss | Over ROC AUC | Linear calibration slope |
|---|---:|---:|---:|---:|
| Original player/defense mixture | 0.267762 | Infinite (two zero-mass misses) | 0.517797 | 0.105284 |
| Four neutral pseudo-games at effective support | 0.257513 | 0.709460 | 0.518602 | 0.153718 |
| Halve deviation from 0.50 | 0.252961 | 0.699361 | 0.517797 | 0.210568 |
| Strictly earlier same-category offer prevalence | 0.249184 | 0.691517 | 0.523985 | 0.643953 |
| Constant 0.50 | 0.250000 | 0.693147 | 0.500000 | Undefined |

The original law's average Over probability of 47.96% was close to the observed 47.50%, despite its severe conditional miscalibration. The near-flat observed response to forecast probability, low AUC and opposing errors in the two tails distinguish the failure from a uniform bias. The component weighting did little to prevent a handful of same-sided earlier performances from generating unusually confident calls.

| Four-pseudo-game Brier minus reference | Difference | Familywise game-block 95% interval | Familywise week-block 95% interval |
|---|---:|---:|---:|
| Original mixture | −0.010249 | [−0.012971, −0.007569] | [−0.013090, −0.008183] |
| Constant 0.50 | +0.007513 | [+0.002005, +0.012908] | [+0.004842, +0.010354] |
| Strictly earlier category prevalence | +0.008329 | [+0.002706, +0.013880] | [+0.006034, +0.011140] |

The prespecified comparisons used 10,000 whole-cluster resamples and Bonferroni adjustment across the three primary Brier differences. Week-to-week and game-to-game uncertainty both favored shrinkage over the source law and both favored the simple controls over shrinkage. Halving the original deviation improved the pooled loss further without changing any original direction. On the fixed original 84-case tail, effective-support shrinkage brought mean confidence down to 77.89%, and half-amplitude to 71.51%. Both still called the same 50 correctly. Effective-support shrinkage issued 21 of 6,401 common offers at or above 80%, winning 12 of 19 graded, and none at 85% or above. No high-confidence policy qualifies for production.

## Coverage, clocks and interpretation

The outcome-free common-mask gate uses original pre-slate offer IDs, the unchanged provider and supported empirical components. Each target-week feature uses earlier weeks only. Same-week labels are excluded before lookup. The category-prevalence comparator averages distinct lines within an athlete/game, athletes within a game, then games within category. Four neutral pseudo-games prevent structural 0/1 assignments. Corrections retained after game completion improve statistical attribution but do not establish time of original publication. No authenticated exact-horizon no-vig comparator was available for this complete common population. Separate anytime-TD and chart-PPR panels retain zero eligible cases because matching exact action/scoring contracts and original binary laws did not qualify.

All 12 categories, seven supported weeks, the empty W5 common mask, named sides, confidence bands, three threshold cutoffs, input hashes, source edition sensitivity, and side-by-side original-tail control results appear in the aggregate output. Game and week intervals use complete blocks. Recurring athletes, multiple books and the same exposed development season limit inference. No Week 13 issue was added or altered by this study. [Registration](confidence-registration.json) · [Aggregate scored output](confidence-results.json)

The owner-private replay runs these commands from the audited source tree. The evidence root contains the private inputs specified in the registration and the original Section 77 grade binding identified in the aggregate output.

```sh
python -m lab.s79_confidence freeze --evidence input/evidence --private replay/confidence
python -m lab.s79_confidence score --evidence input/evidence --private replay/confidence --public replay/confidence-results.json
python -m unittest discover -s tests -p 'test_s79_confidence*.py' -v
```

The case forecast archive has SHA-256 `6ed79f0697e5d083ec88177f69661044e4f0ceb3122ec96d4a14d8f8114b0104`. The statistical grade archive has SHA-256 `57addf7fedc49a007e3d1b96040d10315e9a423646d910bd7e65d7fcf62797b9`. The scorer verifies the decompressed forecast commitment before opening target grades.
