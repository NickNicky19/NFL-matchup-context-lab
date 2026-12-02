# Reproduction of the December 2 matchup studies

The exact pinned Week 13 board contains 1,499 numerical targets. The supplied exploratory rate program produced 656 supported factors. A separate reconstruction of OAR-DIAG-v1 produced 919 supported diagnostics and 45 passing-yard research points. Both used 4,646 retained player-game records from 179 games. The models share 542 supported current targets. The primary method supports another 114, and OAR supports another 377. An independently written implementation matched the original Python handoff on all 17,779 current and historical target identities, factors, ranks, peer counts and prior-game counts. [Machine receipt](reproduction.json) · [Input locks](../registry/factors-inputs.json) · [Model registry](../registry/factors-experiments.json)

## Historical workbook discrepancy

The primary historical player table contains a same-game information leak. Scoring each player against a pool frozen at the end of the previous week gives 3,318 supported rows. The workbook saved 3,471. In Week 5 it displays 174 supported results, while the forecast-time ordering supports zero. Of 16,280 matched W1–12 targets, 2,830 have different peer counts, 1,675 have different factors or support, and 2,615 have different ranks or rank availability. The largest difference between two numerical factors is 0.331.

A forensic replay tested the input order directly. After inspecting each player in the retained weekly file, it added that player’s completed game to the peer pool before inspecting the next player. That ordering recovered every saved factor, peer count, prior count and rank on all 16,280 rows. The private migration preserves the original table. The public player history and future calculation use the strictly prior-week implementation. [Forensic check](../lab/reproduce_parity.py)

The primary Week 13 factor, rank and support fields match in all 1,499 rows. A single displayed candidate point differs by one cent between the Python handoff and workbook. The W9–12 native-only scoring panel was computed separately. All 320 weekly MAE and RMSE cells agree within their four-decimal display precision. Three of the 80 pooled metric cells differ at the last decimal because the workbook pooled displayed losses. For example, passing attempts half-strength MAE recomputed from individual cases is 6.596518, compared with 6.596 printed in the workbook. Both 6,656-row defensive tables match their respective reconstructed factor, rank and sample fields.

## Two rate models

Both estimators compare same-position peers’ production with expectations from their earlier rates and observed opportunities. Each peer needs two prior usable games and a positive prior rate. Player estimates restrict the prior-rate band to 0.5–2 times the target’s own rate. A factor requires three distinct usable opponent games. The estimate shrinks the ratio toward one by the distinct-game weight n/(n+8), caps it at 0.75–1.25, and rounds it to three decimal places.

Exploratory v0 requires at least 80% usable encounters among prior-rate-eligible peers. Known-count numerators must be within the relevant positive opportunity denominator. Week 13 alone incorporates the board-bound subset of 48 verified interception zeros. Using native history alone yields 648 current factors. Historical weeks and the native outcome diagnostic retain the native input view. Unsupported rows in the retrospective point comparison fall back to the literal provider point.

OAR applies minimum cumulative prior exposure of 30 attempts for passing rates, 60 offensive snaps for QB attempts, 40 snaps for RB carries, and 10 carries, targets or combined opportunities for the remaining rates. Its peer sample is built from known outcome/opportunity pairs with positive participation evidence. Eligible rows in the OAR table pass these screens. Missing potential peers affect source coverage even when the retained cohort has complete cases. All 17,779 reconstructed player-factor fields and ranks match the secondary historical/current table on the compared values in the machine receipt. A numerical OAR forecast exists for supported passing yards. The other category factors are descriptive.

Among the 377 OAR-only targets, 375 fail v0’s 80% known-peer gate and two have too few usable v0 peer games. Of the 114 v0-only targets, 105 fail OAR’s target-rate history or exposure gate and nine lack three usable OAR peer games. The models produce different numerical factors for 307 of the 542 jointly supported targets. These are differences in eligible evidence and estimand.

The site includes 11,406 target-to-peer uses for supported current OAR factors. Each identifies the earlier game, player, exposure and observed and expected production. The player table includes a leave-one-game-out sensitivity range when every deletion preserves support. The range conditions on the fixed cohort and prior rates. Prediction intervals, an expected-appearance model and qualified injury, weather and scheme coefficients remain research questions.

## Matched point evaluations

The 10,517 W6–12 common-origin opportunities include 8,664 literal provider/factor pairs. Every none, half and full point matched the saved arithmetic. The calculation clips the scaled departure from one at 0.75 and 1.25, applies binary64 rounding to three decimals, multiplies by the exact base, then rounds the point to two decimals. Week 13 also reproduces every full-strength point from its exact labelled base, including supported fallbacks. Historical W6–7 uses an unknown model tag bound to its build blob, W8 uses the identity-v1 model, and W9–12 uses presence-strict-v2. Week 13 uses verified-history-v3.

The adjudicated panel has 4,925 known observations, three DNP views and 3,736 unresolved literal pairs. The native-only sensitivity has 4,893 known outcomes. The additional adjudications are the previously reviewed, key-bound 31 interception zeros and one passing-TD zero. The 1,853 opportunities without literal pairs stay in the full frame.

| Development cohort | Known / eligible | No adjustment MAE | Half MAE | Full MAE | Candidate MAE |
| --- | ---: | ---: | ---: | ---: | ---: |
| OAR passing yards W6–12, supported only | 165 / 167 | 54.870 | 56.579 | 58.913 | 57.293 |
| v0 passing yards W9–12, native and provider fallback | 112 / 116 | 54.8275 | 56.578 | 59.359 | 56.974 |
| v0 passing attempts W9–12, native and provider fallback | 112 / 116 | 6.665 | 6.597 | 6.585 | 6.455 |
| v0 receptions W9–12, native and provider fallback | 786 / 1,387 | 1.337 | 1.343 | 1.356 | 1.333 |

OAR had 201 literal passing-yard opportunities among 298 full-frame opportunities. It supported 167. Two supported cases lacked a known native outcome. The 165 matched target-games span 98 NFL games. Each of the 201 literal rows matched the saved factor, pilot point, three controls and native outcome, including missingness. The pilot increased MAE by 2.423 yards over raw. Its RMSE was 70.892 and signed bias was +0.123 yard. A descriptive 95% percentile interval for the paired MAE increase was +0.778 to +4.103 yards, using 1,000 game-cluster draws with seed 20261202 and resampling numerator and case count together. The secondary workbook reports +0.819 to +4.131 with its own bootstrap. This release retains both intervals. The pilot remains shadow.

All ten v0 numerical categories together produced 5,019 literal W9–12 cases with 2,849 known native outcomes and 2,170 unknown. Results include MAE, RMSE, signed bias and case coverage for each category, arm and historical family. The repeated looks, correlated cases, mixed historical families and development exposure limit forecasting inference.

## Side and ticket comparisons

The ordinary side replay reconstructed all 600 published direction-count dictionaries, covering weekly and within-family pooled views, ten categories, three strengths, and strict or category-margin decisions. Each table has separate Over and Under counts and includes missing external lines, unavailable points, abstentions, DNP and unresolved outcomes. These are statistical grades on saved lines. Venue settlement remains unverified.

For Top Picks, the runner opened the original 5,239,984-byte Website workflow ZIP, checked its SHA-256 and all 15 member hashes against Session B, then joined frozen list membership in original order to the exact graded game/player/category/book/line. All 288 W9–12 leg views on the 24 common original-input lists matched when regraded. The exports contain derived summaries and the B review’s ordered membership digest. Full original membership, issuance fields, points and line identities remain in the hash-bound private copy of the workflow artifact.

| Strength | Top 12 Over W–L | Over unresolved / DNP | Top 12 Under W–L | Under unresolved | First-six Under all hit | First-six Over all hit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| None | 27–20 | 0 / 1 | 31–14 | 3 | 1 / 4 | 0 / 4 |
| Half | 23–20 | 4 / 1 | 34–11 | 3 | 1 / 4 | 0 / 4 |
| Full | 24–18 | 5 / 1 | 36–9 | 3 | 1 / 4 | 0 / 4 |

Each arm selected 48 per side. W12 was the shared winning first-six Under week. Appearance, action, push and void contracts remain distinct for any future exact-offer study. The four-week ticket outcomes carry no calibrated whole-ticket probability.

## Reopen the studies

Python 3.12 and its standard library suffice for the public calculation. Store raw materials outside the checkout. The registry pins 35 public files from three Git revisions with their Git blobs, SHA-256 and byte sizes. The attachments are needed only for the optional workbook and original-program comparisons.

~~~sh
python -m lab.reproduce_inputs /tmp/nfl-study-inputs
python -m lab.reproduce --cache /tmp/nfl-study-inputs --private-out /tmp/nfl-study-replay
python -m unittest discover -s tests -p test_reproduce.py
~~~

For the exact released public bundle, obtain Website run 46937095569, artifact 15638770626, through the existing authorized GitHub connection. Its SHA-256 is dfbb533920cf8c1974dae65b59f30a4da98ea95d93840a15194f0949b208729f. The runner without the ZIP reads the independent review summaries and labels their provenance. Providing the ZIP also computes first-six Over results directly. The two optional comparison arguments read the migrated SQLite workbook and the original handoff script from private paths.

~~~sh
python -m lab.reproduce --cache /tmp/nfl-study-inputs \
    --artifact /tmp/strength-run.zip \
    --handoff-script /tmp/handoff/rate_candidate_v0.py \
    --workbook-db /tmp/workbooks.sqlite3 \
    --private-out /tmp/nfl-study-replay \
    --site /tmp/nfl-study-release
~~~

Two complete offline runs produced byte-identical partitions and manifest. The 16 Lab reproduction tests passed along with all eight original handoff tests. The public index SHA-256 is in the machine receipt. Future revisions use the current_factors entry point with the verified source revision and a native-only label unless the new board-bound feature manifest is supplied. Historical features come from later-retained files. Prospective admission requires frozen cutoffs, source availability, immutable issuance, later outcomes and independent review. [Website study](https://github.com/NickNicky19/nicks-expert-nfl-picks/tree/84e165b1ee2ccb422a53f3a0354c12850376ccaa/reports/matchup-strength-2026-w1-w12-v1/provider-check) · [Session B review](https://github.com/NickNicky19/NFL-forecasting-V2/tree/0cca3ab3b330489fba671c765f330d7e541c4738/reports/website-w1w12-strength-review-20261202/B/provider-v1)
