# Expanded NFL targets and fixed controls

Two fixed controls improved on their registered player-history baselines across both retrospective seasons. Shrinking the three-class QB halftime law toward the earlier league distribution reduced Brier loss. Mixing empirical play-yard maxima over earlier opportunity counts reduced WR/TE longest-reception MAE. The simple league halftime distribution had lower loss than the player challenger in 2025. No current experiment establishes incremental accuracy against a compatible original Website or A/B/C forecast on these expanded targets. None has prospective results yet. [Matched scores and uncertainty](expanded-common-scores.json) · [All models and calibration bins](expanded-results.json)

## Cohorts and scoring

The research registration was public on main at `b1373d42a825bf26a9ca481caced4f8585501fac` before the new comparisons were executed. Each forecast replay knew the schedule and used strictly earlier weeks in the same season, with at least three eligible earlier appearances on the same team and in the same role, latest within four weeks, and at most eight player games. Maxima require three positive prior games and ten opportunities. Player participation in the eventual target game was unknown at forecast time. The scoring population conditions on a subsequently observed offensive appearance and each target's separate eligibility. An absent player line remains unresolved. Original historical forecast-time source availability is unknown for these retrospectively retained inputs. [Protocol](../../docs/registrations/expanded-fixed-controls-v1.json)

The 2025 source covered 272 regular-season games, 46,452 play rows and 6,350 positive-offense QB, RB, WR or TE appearances. All 9,248 checked team-field and 96,237 numeric weekly player-field comparisons agreed. The player-history construction excluded 3,749 nonstudy or unbound role appearances and retained 29 snap rows with missing identity. The 2026 source covered 179 games and 4,209 eligible player appearances through Week 12. Exact official credit reconstruction checked 19,050 maxima and 6,350 first-five outcomes in 2025, and 12,627 maxima and 4,209 first-five outcomes in 2026. NFL GSIS credits and nflverse products sharing those underlying credits are related sources. [Input versions and complete byte identities](expanded-inputs.json) · [Earlier season position and team checks](../audit3/period-checks.json)

The two evaluation periods were 2025 W6–18 and 2026 W6–12. Frozen rules used earlier games as empirical reference samples. There was no model fit, tuning, calibration fit, model selection or test-week optimization. The 169,444 target/period rows include repeated players, games, periods and arms. They are not independent trials. Paired differences used 1,600 deterministic NFL-game bootstrap draws and 99.375% intervals for the eight primary comparisons within each season. Signed bias is forecast minus statistic. Halftime Brier sums squared error over classes 0, 1 and 2. Five-carry reach uses binary Brier. Log loss uses natural logs. An observed class with zero mass has infinite loss, recorded as a count with the aggregate finite numeric field empty. Ordered play maxima additionally use discrete CRPS, mean prediction and central empirical interval coverage. [Source-bound cases, population counts, calibration and all secondary scores](expanded-results.json)

## All eight primary comparisons

Each cell reports the candidate-minus-baseline change on identical scored observations, its simultaneous interval, and the number of matched observations and NFL games. Half-count uses Brier. The other seven comparisons use MAE. Negative values favor the candidate. [Exact paired baseline and challenger scores](expanded-common-scores.json)

| Statistical target and comparison | 2025 change [interval], observations / games | 2026 change [interval], observations / games |
|---|---|---|
| QB count of regulation halves reaching 100 passing yards. Three league pseudo-games vs earlier player law | −0.0576 [−0.0849, −0.0331], 384 / 194 | −0.0571 [−0.0982, −0.0201], 182 / 99 |
| QB passer rating. Mean of empirical same-game joint outcomes vs rating of pooled components | −0.343 [−0.954, +0.226], 361 / 193 | −0.185 [−0.898, +0.427], 172 / 99 |
| RB first-five yards given five. Historical first-five mean vs five times pooled carry rate | +0.260 [−0.234, +0.740], 507 / 191 | +0.897 [+0.042, +1.654], 248 / 100 |
| Longest completion given a completion. Count-conditioned maximum vs mean previous game maximum | −0.221 [−0.584, +0.159], 351 / 193 | −0.239 [−0.753, +0.236], 167 / 99 |
| WR/TE longest reception given a catch, same comparison | −0.224 [−0.354, −0.090], 1,330 / 194 | −0.286 [−0.460, −0.088], 654 / 100 |
| RB longest rush given a carry, same comparison | −0.035 [−0.157, +0.103], 730 / 194 | −0.248 [−0.449, −0.064], 332 / 100 |
| Team official punts. Equal weight on offense and upcoming defense vs earlier offense | −0.065 [−0.130, +0.001], 388 / 194 | −0.082 [−0.179, +0.002], 200 / 100 |
| QB sacks. Prior attempts-plus-sacks volume times sack rate vs earlier average sacks | +0.016 [−0.033, +0.063], 383 / 194 | −0.011 [−0.065, +0.038], 180 / 99 |

For WR/TE longest reception the 2026 frame had 1,729 eligible keys, 818 available forecasts and 654 scored values for 152 players in 100 games. Absolute MAE was 9.868 yards against 10.153. CRPS was 7.197 against 7.549. The 2025 MAEs were 9.432 against 9.656 and CRPS was 6.928 against 7.187. RB longest receptions and QB longest rushes remain outside these registered predictive cohorts. The count-conditioned law assumes exchangeable individual signed play yards given the earlier empirical opportunity count distribution. It has no exact-offer admission. [Coverage and predictive distributions](expanded-results.json)

QB halftime shrinkage resolved all 19 zero-mass actuals in the separate exact original 183-game-player diagnostic over 99 games. Raw Brier was 0.679665 and aggregate log loss was infinite. Dirichlet-one produced 0.630881 and 1.043695. Earlier-league shrinkage produced 0.623967 and 1.034382. The earlier league alone produced 0.634830 and 1.056356. The new pre-enumerated evaluation includes 182 matched 2026 cases. In 2025 the same league-only law beat the shrunken player law on Brier (0.6561 vs 0.6599) and log loss (1.0840 vs 1.0901). The exact 183-case inspection and the 182-case pre-enumerated replay have different membership rules. [Population-specific cases and scores](expanded-results.json)

Earlier pooled positive-offense QB league ratings beat the two player rating controls in 2025, but trailed them in 2026. The simple same-role league first-five conditional mean beat the two tested player first-five yard forecasts in each season. For the separate event of reaching five carries among observed offensive appearances, the player's Beta(1,1) and three-league-pseudogame shrinkage had Brier 0.1300 and 0.1314 in 2025, then 0.1403 and 0.1364 in 2026. Distributional qualification for participation and venue action remain open. The published case tables retain all conditioning failures. [All controls](expanded-results.json)

Quarter redistribution by prior league role share improved 44 secondary matched quarter/half MAE contrasts and worsened ten in each season. The nine regulation totals tied within floating-point tolerance per season by construction. For QB passing yards, first-half MAE moved +0.708 in 2025 and −1.572 in 2026. Second-half MAE moved −2.014 and −0.908. The 54 quarter/half contrasts overlap statistically, share the same player regulation point and are exploratory. Full-game and actual overtime are separate. An unplayed overtime contributes no statistical OT observation. [Period, model, sample and error tables](expanded-results.json)

## Passer-rating source disagreement

The declared Lab target clips all four components, then rounds once to one decimal with mathematical half-up ties. The original decimal implementation rounded certain repeating intermediate divisions before that last step. Independent exact-rational recomputation of 1,104 QB-game rows identified five 0.1 differences. NFL.com season logs and ESPN were independently opened for the same five player-game identities. Both publishers agreed on every credited component and all five displayed rates. All five displays are consistent with nearest-even for these exact ties. These five records alone do not establish a publisher-wide or venue rounding contract. [Player identities, credited components, source URLs, clocks, hashes and scores](expanded-rating-audit.json)

| Player, game | Retained analytical v1 | Exact analytical half-up v2 | NFL.com and ESPN displayed RATE |
|---|---:|---:|---:|
| Tua Tagovailoa, MIA at BUF, 2025 W3 | 81.2 | 81.3 | 81.2 |
| Tyler Shough, NO at LAR, 2025 W9 | 81.2 | 81.3 | 81.2 |
| Teddy Bridgewater, TB at LAR, 2025 W12 | 63.7 | 63.8 | 63.8 |
| Caleb Williams, MIN at CHI, 2026 W2 | 56.2 | 56.3 | 56.2 |
| Deshaun Watson, CAR at CLE, 2026 W3 | 88.7 | 88.8 | 88.8 |

None of the five had a scored original forecast in the current retrospective comparison. Regrading with fixed forecasts therefore changed its matched MAE by zero. Original player-history features and published forecasts remain reproducible using v1. `nfl-passer-rating-rational-half-up-v2` is a separately named analytical label derived exactly from official components. Publisher display is retained separately where read back. [Both executable rating versions](../../lab/period_stats.py) · [Independent fraction-based sensitivity](../../lab/expanded_controls_rating.py)

## Week 13 prospective commitments and grading

The additional W13 operational contract was first hosted at `a39a90da93430bea987ac3d0dbfddd2ba02809f8`. The Lab issued all applicable positive and adverse methods at 21:39:29.986268 UTC on December 3. The first GitHub commitment was `1b8420dd866bfae31c7074750bcac47586604273` at 21:40:38 UTC. The first kickoff was 01:15 UTC on December 4. Across 14 games, 28 team sides and 375 unique players, 7,839 of 8,489 target/period cases had at least one estimate. There were 650 complete abstentions and 14,740 available arm predictions. Each of the 8,489 keys remained ungraded at the verified pregame readback. The ordered uncompressed forecast body has SHA-256 `bd1fcc8ed98b892f9e9a50571b4299ee98c06aecb9e3f007992e3b0205204f62`. [Original commitment](expanded-w13-issue.json) · [First GitHub readback](expanded-w13-github.json) · [Independent case, period and probability verification](qa-expanded-origin.json)

Two independent source paths reproduce all 8,489 original issued keys and forecast bytes. The owner-side path reopens the full sixteen-input retention bundle. The hosted path uses the exact public earlier period partitions, 245/263/166 prior-season QB half-count outcomes and signed yard-frequency summaries pooled across earlier games. The new historical derivative covers 495 team/role/player groups independent of the upcoming schedule. Of these, 298 qualified for a multi-game signed-yard frequency and 72 for a multi-game RB carry-rate summary. It includes no target-game labels, forecasts, quote bodies or individual historical play sequences. The public hosted grader reconstructs the original in memory and verifies the entire immutable SHA before observing any final. [Historical controls and source attribution](expanded-earlier-controls.json) · [Real public upstream asset readback](expanded-hosted-readback.json)

The canonical research writer uses official final markers, separate final-event evidence, all four completed regulation quarters, reconciled player-play credits, positive offensive participation and both team boxes. It writes revision-bound aggregate scores and known-slot masks for qualified final games. A partial source regression retains the last qualified game summary. Corrections preserve earlier receipts and may update later scores. The owner can audit every individual label and forecast privately. A genuine after-final operational execution remains pending. [Hosted grader](../../lab/expanded_controls_hosted_grades.py) · [Owner case grader](../../lab/expanded_controls_grade.py)

The target matrix reports all ten stages separately for each of the 53 registered targets. The original board, late statistical issues, earlier controls, partial-role coverage, provider event estimates, registered expanded forecasts and missing products retain their distinct scopes. The official current route denominator, WR alignment and current man/zone shell remain unavailable. No expanded model has been independently admitted to production or demonstrated a reliable whole-ticket probability. The research measures statistical NFL targets. It has no venue action, exact-offer, selection-order or matched Website Top Picks qualification for these expanded targets. [53-target acceptance matrix](expanded-target-matrix.json)

## Replay

From the audited repository, the public path requires only Python and the pinned local public partitions.

```sh
python -m lab.expanded_controls_hosted
python -m unittest discover -s tests -p test_expanded_controls.py -v
```

For the complete owner replay, set `EXPANDED` to the package's expanded evidence directory, `REPLAY` to a new output directory and `OFFICIAL_RDS` to the pinned 2026 GSIS RDS from the predecessor archive (SHA-256 `6985d265e6e67d546c24d4f5ce8c135a07aceae5795080a1f149e911ee10c5b0`). Use the package's pinned pyreadr environment.

```sh
python -m lab.expanded_controls --inputs "$EXPANDED/inputs" --out "$REPLAY"
python -m lab.expanded_controls_issue --inputs "$EXPANDED/inputs" --private-file "$EXPANDED/w13-case-forecasts.ndjson.gz"
python -m lab.expanded_controls_matrix --inputs "$EXPANDED/inputs" --out "$REPLAY/matrix.json"
python -m lab.expanded_controls_pairs --cases "$REPLAY/case-forecasts.ndjson.gz" --out "$REPLAY/common.json"
python -m lab.expanded_controls_rating --inputs "$EXPANDED/inputs" --cases "$REPLAY/case-forecasts.ndjson.gz" --boxes "$EXPANDED/rating-boxes" --out "$REPLAY/rating.json"
python -m lab.expanded_controls_hosted --from-rds "$OFFICIAL_RDS" --owner-inputs "$EXPANDED/inputs" --out "$REPLAY/earlier-controls.json"
```

A second historical replay reproduced all four private output files byte-for-byte, including the 169,444-case stream SHA-256 `b7d450a40b63e9abd30501d2ad86236dd136f9f102f5f2c08621cac7a16a7339`. The dedicated ten-test suite covers strict chronology, no fabricated OT, conditional denominators, signed maxima, proper scoring, true zeros, all five external rating ties, genuine issue reconstruction, public field limits, partial final regressions, and all 530 target-stage entries. [Dedicated tests](../../tests/test_expanded_controls.py)
