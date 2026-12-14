# Frozen Week 14 play, chart and allocation grades

At 2026-12-14 18:23:27 UTC, 14 games supported official credits. Pittsburgh at Jacksonville was still scheduled for 19:15 Central on December 14. The three published studies moved from zero known forecast targets to **17,405 of 24,224**. These targets overlap across periods, roles and models within one NFL week. There were no previous weekly grades to carry forward or correct.

| Original product | Eligible targets | Issued | Newly graded | Awaiting Monday | Other unresolved issued | Observed despite abstention |
|---|---:|---:|---:|---:|---:|---:|
| Team and position periods | 4,230 | 4,230 | 3,900 | 282 | 48 | 0 |
| Player conditional | 29,194 | 18,353 | 12,075 | 1,172 | 5,106 | 809 |
| Ordinary FTN flags | 120 | 120 | 8 | 8 | 104 | 0 |
| Allocation budgets | 90 | 90 | 84 | 6 | 0 | 0 |
| Allocation members and residual buckets | 2,271 | 1,431 | 1,338 | 93 | 0 | 63 |

The original 30 team sides and 447 supported of 727 eligible player records are unchanged. At least one conditional outcome qualified for 301 supported player-games. Of the 6,819 ungraded supported targets, 1,561 await Monday. Other exclusions comprise 5,029 without a qualified player record showing offensive use, 59 without the qualifying play required for a maximum, 18 without five official carries, 48 with unallocated position credit and 104 without ordinary-play chart flags. Only Minnesota and New England had all four chart flags for every eligible snap. See [denominators](weekly-grade-summary.json) and [remaining reasons including abstentions](unresolved.json).

The 872 observations against abstentions contribute to outcome coverage only. Each of 29 graded joint half-count forecasts has three outcome indicators in the receipt, so 17,463 stored rows represent 17,405 scored targets. The unconditional allocation includes 418 named player-games and 28 team residual buckets, each graded for attempts, carries and targets. A reconciled zero allocation measures credited opportunities only. Participation, DNP and venue decisions require separate evidence. An appearance-conditioned forecast requires positive offensive use.

## Descriptive results

Each row below covers 28 of 30 forecast team sides. Bias is forecast minus actual. Coverage is the fraction inside the frozen 10th to 90th percentile interval. The first three outcomes are primary team counts. The last row concerns team punt attempts only.

| Outcome | MAE | RMSE | Bias | Empirical CRPS | Interval coverage |
|---|---:|---:|---:|---:|---:|
| Scrimmage plays | 7.294643 | 8.938577 | −1.138393 | 5.342355 | 64.29% |
| Passing attempts | 5.667411 | 7.703987 | −1.716518 | 4.403320 | 82.14% |
| Rushing attempts | 5.901786 | 7.636463 | 0.455357 | 4.412946 | 75.00% |
| Team punts | 1.450893 | 1.774148 | 0.593750 | 0.986607 | 85.71% |

First-half individual QB passing yards had MAE 48.825284 on 29 of 50 forecasts. First-half 100-yard probability had binary Brier 0.260884 and two zero-probability contradictions. The joint 0/1/2 half-count distribution had multiclass-sum Brier 0.622668 with two contradictions. The RB five-carry probability conditional on appearance had Brier 0.120478 on 65 of 100 and three contradictions. Including second-half and both-halves indicators, ten overlapping probability targets across five groups incurred infinite log loss. A null finite log loss accompanied by a positive infinite count must be read as infinite. See [350 score cells](weekly-grade-evaluation.json).

Only the issued laws are scored. The packet contains no separate paired offense-history issue for a prospective primary comparison. No advantage, admission, player-prop selection, operator settlement or return follows from these outcomes.

## Sources and correction path

- [Original manifest](../../releases/weekly-play-issues/2026/w14/manifest.json) was issued 2026-12-09 13:35:41.191943 UTC on Website revision `29e0de9c470d3f67188943ef326a6a2e8296d568`. GitHub [scheduled run 48313566676](https://github.com/NickNicky19/NFL-matchup-context-lab/actions/runs/48313566676) created [artifact 16290208374](../../releases/weekly-play-issues/2026/w14/witness.json) at 13:35:43 UTC. The frozen origin, committed subsequent archive attestation and GitHub metadata recheck matched.
- [Native weekly absence](../../releases/outcomes/2026/w14/f8cabf03453cd97a32969883a6d8f75a2cf20f0abc7f21b838db7f7482341e17.json) remains in place. [The separate event receipt](../../releases/weekly-play-finals/2026/w14/4746007d651dd804ce757f7dd14957ccd866d36af01e9e553051d5397b03e048.json) reopens Website revision `c7708345b171184cc67788d40654d5c0f97aef48`, committed 04:58:10 UTC and captured 07:03:44 UTC on December 14. It supplies event state only. The season, week, event, away and home teams and kickoff must match. Final status requires an explicit completion, final detail and numeric scores. Future native weekly revisions follow this event history without rewriting it.
- [First grade receipt](../../releases/weekly-play-grades/2026/w14/6503401ce53e0741b4a4fdd659546c40fb4e0648c361c9741d7e4e47cad030d7.json) binds all nine statistical assets by URL, revision time, size, ID and SHA-256. The earliest required credit clock must follow the independent final. Detailed outcomes require all regulation quarters, a game end, reconciled play IDs, credited totals and matching identities. Chart outcomes additionally require all ordinary snaps to be charted. Subsequent revisions use the original append-only correction path.
- [Unchanged Week 13 comparison](historical-unchanged.json) used the same statistical assets on both paths. The earlier board admitted 13 final games and withheld Dallas at Seattle. All 16,308 overlapping reconciled credit rows matched the weekly-file calculation. The native weekly result included 17,429 rows across 14 games. This diagnostic did not change any Week 13 grade.

## Producer replay

[Offline receipt](weekly-offline.json) and [script](replay_weekly.py) cover the grade receipt and 350-cell aggregate score file. Run from this revision in a full Git checkout with Python 3.11 or later and the workflow reader dependencies. Use `PYTHONPATH=. python reports/section86/replay_weekly.py /path/to/private/cache`. The cache must provide the retained GitHub artifact metadata in `weekly-artifact.json`, nine immutable source files at `<asset SHA-256>/<name>`, and the verified Website revision folder containing `commit.json`, `tree-<Git tree>.json` and `output/data/week.json`. Private input bytes are excluded from publication. Replay uses the original observation time, disables Python socket operations and compares exact regenerated bytes. Its scope excludes independent recipient review, upstream reauthentication, later corrections and native settlement.
