# Prior workload, defensive allowances and statistical thresholds

Two publicly registered, fixed comparisons ran on the locked NFL archive. The first used prior player production, role opportunities, defensive allowances and empirical threshold frequencies. The supplement used linked offensive snaps. Both withheld a full league week while generating its estimates. All rows are retrospective. Original availability of the historical source revisions remains unknown. [Core registration](https://github.com/NickNicky19/NFL-matchup-context-lab/blob/89f593087592f93b7d79c4a935042b68b5b71900/docs/registrations/workload-defense-threshold-v1.json) · [Snap registration](https://github.com/NickNicky19/NFL-matchup-context-lab/blob/5fd8ab5ca1f001caf0595fee2b11957788d8c516/docs/registrations/workload-snap-supplement-v1.json)

## Cohorts and missingness

The source contained 169,811 linked player-game stat rows through 2026 Week 12, including 55,171 for QBs, RBs, WRs and TEs. Positive offensive-use evidence qualified 49,588 of these skill-player records. The independent forecast frame came from players observed on a team in the four preceding league weeks and that team’s schedule. Changes to the target game’s player or result file could not add a player to this frame. The rule missed 7,009 subsequent positive-use player-games, including newcomers and returns after longer absences. All earlier records remained available in the same-season, same-team, same-position history at the next eligible origin.

The generated frame contained 60,671 player-games and 257,243 category or rate targets. Of these, 187,575 had at least three prior usable offensive appearances, with further objective-specific requirements. There were 178,916 known labels, including 12,999 verified category zeros, 64,792 missing exact player-game joins, 12,184 unconfirmed offensive appearances and 1,351 missing components or positive rate denominators. Appearance and bookmaker action cannot be inferred from an unlisted game. The study conditions grading on verified offensive use and never replaces a shortened performance. Coverage tables show each week, role and category. [Core receipt](workload-study-v1.json)

## Workload and efficiency

The primary later retrospective block covers 2023–2025. Every comparison below uses the same outcomes for both arms. Positive MAE differences mean additional error. Intervals use 1,000 resamples of whole season-week blocks. The downloadable comparisons also give a separate game-cluster interval, RMSE, signed bias, abstention counts and sample sizes. Repeated players, teams, many contrasts, and development exposure limit inference.

| Objective | Matched player-games | Earlier player mean MAE | Expected volume × pooled prior rate MAE | Paired difference | Week-cluster 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| QB passing yards | 1,264 | 67.368 | 68.012 | +0.644 | −0.540 to +1.897 |
| RB rushing yards | 2,806 | 22.279 | 22.964 | +0.685 | +0.316 to +1.079 |
| WR receiving yards | 4,473 | 24.236 | 24.860 | +0.624 | +0.345 to +0.898 |
| TE receiving yards | 2,236 | 17.226 | 17.892 | +0.665 | +0.406 to +0.888 |

Separately scoring receiver efficiency explains one limitation of a product forecast. For 4,423 WR appearances with a known positive target denominator, pooling prior yards and targets gave 4.730 yards-per-target MAE, compared with 4.816 for the mean of prior game rates. For 4,508 WR target counts, using only the previous three volumes gave 2.153 targets MAE, compared with 2.078 for the longer player history. A better estimate of one component did not ensure a better total.

A reduced-role proxy used the latest earlier volume below half the mean of the preceding three volumes. On 604 WR receiving-yard outcomes following that proxy, the paired volume-times-rate difference was −0.117 yard. On 3,382 other known-prior-volume cases it was +0.846 yard. The remaining cases lack a full four-game proxy. Verified diagnoses, current practice limitations, injury-attributable exits and authenticated availability probabilities require separate linked evidence.

## Defensive performance

The defense arms estimate raw production allowed, production per matched opportunity, actual relative to a player’s earlier expected production, and a recent workload-matched peer ratio. Every defensive factor shrinks toward one using distinct earlier games and has the prespecified [0.75, 1.25] bounds. Position and objective are fixed throughout each comparison. For raw and opponent-adjusted residual arms the method can separately estimate changes in role volume. A per-opportunity production arm uses only positive historical opportunity pairs.

| Common four-arm cohort | Cases | Raw allowance MAE change | Per-opportunity change | Opponent-residual change | Recent peer change |
| --- | ---: | ---: | ---: | ---: | ---: |
| QB passing yards | 838 | −0.018 | +0.041 | −0.870 | −0.428 |
| RB rushing yards | 1,661 | −0.108 | −0.196 | −0.156 | −0.132 |
| WR receiving yards | 3,226 | +0.013 | −0.001 | −0.023 | −0.020 |
| TE receiving yards | 1,175 | +0.108 | +0.109 | +0.281 | +0.227 |

These changes use the unadjusted player mean on the exact same cases. The effects vary by role and are usually small. The pairwise cohort often has more support than the four-arm intersection, so its effect size can differ. Adjusted personnel, coverage assignment, routes, and slot/X/Z roles require independent historical inputs. The source position groups here are the observed QB, RB, WR and TE roles.

## Prior offensive snaps

The external archive bound 235,559 PFR snap rows to a game, team and GSIS identity. It resolved 156,262 through the direct team-week PFR/GSIS roster and 79,297 through a later ID crosswalk plus the same team-week GSIS roster. Of 66,216 bound skill-role rows, 61,800 had qualified positive offensive snaps, 4,033 had explicit zero snaps, and 383 had conflicting roster/stat positions. There were 11,192 exact snap rows without a corresponding skill-stat record. Their snaps provide workload evidence. Their missing player statistics remain unknown. Twenty objective-specific role counts exceeded snaps and were excluded from the affected ratio. The public receipt breaks down every eligible year and every masked target. [Snap receipt](workload-snap-study-v1.json)

The snap estimator multiplies the previous three positive snap totals’ mean by the prior pooled usage rate. On 1,302 matched QB attempt outcomes from 2023–2025, it gave 7.885 attempts MAE against 8.027 for historical mean volume. Its week-cluster MAE difference interval was −0.317 to +0.025 attempts. On 5,049 WR target outcomes it gave 1.991 against 2.002, with interval −0.028 to +0.007. Predicting snap count itself from the latest three positive earlier snap totals reduced WR snap MAE from 10.060 to 9.863 over 5,791 cases. The week-cluster difference interval was −0.333 to −0.058 snaps. These predictive conditions describe previously observed players and exclude the verified zero-offensive-snap rows from the positive-appearance grading estimand. All exact zero-snap cases remain recorded.

## Statistical threshold probabilities

Ten half-integer thresholds were specified in the first registration. The baseline uses earlier same-role Over frequency with one added Over and one Under. The player estimate adds eight role-frequency pseudo-games to its earlier personal outcomes. Evaluation uses binary Brier, natural-log loss, and ten reliability bins from zero through 100%. Every probability was produced before exposing the current league week. No calibrator or new model was fitted. These labels describe crossing a fixed statistical threshold on a retained offensive appearance. Appearance probability, void handling, contemporaneous quotes, moneyline prices and whole-ticket outcomes have different contracts.

| 2023–2025 objective | Match count | Role Brier | Player Brier | Role log loss | Player log loss | Week-cluster Brier change interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| QB passing yards > 224.5 | 1,297 | 0.257671 | 0.238662 | 0.709103 | 0.669892 | −0.024662 to −0.012634 |
| RB rushing yards > 49.5 | 2,880 | 0.223831 | 0.178541 | 0.640518 | 0.534106 | −0.050595 to −0.039820 |
| WR receiving yards > 39.5 | 4,508 | 0.242576 | 0.203612 | 0.678301 | 0.595153 | −0.042732 to −0.035193 |
| TE receiving yards > 29.5 | 2,242 | 0.243454 | 0.204181 | 0.681204 | 0.593394 | −0.043650 to −0.035007 |

Player shrinkage reduced observed Brier against unconditional role prevalence at all ten registered thresholds in this block. The prior-role baseline omits a player’s typical workload, which helps explain why it is a limited benchmark. Historical odds, offers and owner distributions unavailable at the same authenticated origin cannot be substituted into that benchmark.

## Separate Website comparison

The native W6–12 provider frame retains 10,517 opportunities and 8,664 literal provider/factor pairs. Joining the independent earlier-roster rule and registered numerical positions/categories found 4,388 exact literal targets. The remaining 4,276 literal pairs fell outside that frame or lacked a supported role/objective. The provider comparison requires the same exact source player/event/category and explicit native outcome.

| Native comparison | Known matched targets | Unchanged provider MAE | Historical challenger MAE |
| --- | ---: | ---: | ---: |
| QB yards, prior volume × prior rate | 163 | 53.150 | 63.689 |
| RB yards, prior volume × prior rate | 347 | 24.084 | 24.548 |
| WR yards, prior volume × prior rate | 517 | 24.650 | 26.730 |
| TE yards, prior volume × prior rate | 309 | 17.305 | 18.656 |
| QB attempts, prior snaps × usage | 162 | 6.788 | 7.780 |
| RB carries, prior snaps × usage | 352 | 3.946 | 4.189 |
| WR receptions, prior snaps × usage | 522 | 1.480 | 1.554 |
| TE receptions, prior snaps × usage | 316 | 1.406 | 1.450 |

Each native result also includes the half/full original Classic arm on its precise intersection. These weekly retained histories were collected later. The Website controls use their original pre-slate vintages. The study cannot transfer predictive credit across those origins. Compatible A/B/C products remain subject to their own source, function, horizon and action/settlement contracts.

## Chronology and replay

Real-data perturbations permuted player/game ordering, altered all same-week and subsequent labels, and added previously unseen players to later observations. In 2024 W10 the full 1,578 target records, 6,240 point values and 1,592 probability values retained the same digest. Feeding an altered W10 into the following week changed its digest. Separate real probes checked the two earlier player-rate and defensive-factor algorithms, plus prior-snap feature construction. All forecasts in these tests have weekly origins. Registered later intraweek origins may consume earlier completed games only with qualifying source, finality and persistence clocks. The cutoff tests also reject target-event postgame values, late revisions, conflicting revision clocks and overlapping calibration boundaries. [Chronology receipt](workload-chronology.json)

Run the following commands from the Lab checkout with the private source databases and pinned Website cache. The first writes numerical and threshold results and a private gzip case ledger. The second adds the independently registered snap tables to that output. The third reruns the chronology checks. All three use Python’s standard library.

~~~sh
python -m lab.workload_study_run --database "$base_db" --provider-cache "$website_cache" \
    --public "$output/workload_audit" --private "$private_dir/workload" --report "$output/base.json"
python -m lab.workload_study_snaps --database "$base_db" --extension "$context_extension_db" \
    --provider-cache "$website_cache" --public "$output/workload_audit" --report "$output/snaps.json"
python -m lab.chronology_audit --database "$base_db" --extension "$context_extension_db" \
    --cache "$website_cache" --receipt "$output/chronology.json"
python -m unittest discover -s tests -p 'test_workload*.py'
~~~

The primary data identity is the environment database with SHA-256 3ec0229bf6edfd21ed3e8f7465671fd05f16b8d8f3197da8b6929d5074e82139. The linked snap extension database has SHA-256 b1d1a60d9786c3837f760e6a3ea243ba60f35d83c4d58f8bd55c0ba76b8bc333. The final index commits every published partition and serves only aggregates. [Download manifest](../site/data/workload_audit/index.json)

A second offline run reproduced all 502 public JSON files, both numerical receipts, and the private compressed case ledger byte for byte. The ten datasets contain 18,792 aggregate records. The case ledger’s compressed SHA-256 is `3fb7c2e7175bf1778e045ce8b1584a842cf878e99af9f993340af946500918b0`. All 13 workload, snap, cutoff and calibration-boundary tests passed.
