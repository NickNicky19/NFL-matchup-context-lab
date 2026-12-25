# Section 94 · What can free data establish?

**Keep the incumbent and frozen comparisons unchanged.** The strongest historical probability benchmark here is the paired market. The apparent player-history advantage on selected Unders deserves prospective measurement. Its Over results were substantially worse. We found no validated profitability, closing-line or ticket result.

[Interactive scorecard](https://nicknicky19.github.io/NFL-matchup-context-lab/market-review.html) · [Design](design.md) · [Source review](sources.md) · [Grade rules](method.md) · [Cumulative dispositions](requirements.json)

## Match the price to the forecast

Reused Section 82 September PropLine data via andyt338, CC BY 4.0, under the [original source contract](../section82/README.md). Rehashed the forecast, order and second-label files. Reconstructed and checked 1,980 paired-price orders. Among 3,569 same-time, same-line two-sided weekly presentations, 3,490 were decided. The 911 distinct athlete-game-stat outcomes across 270 athletes and 30 games get equal weight, splitting that weight across books. No new forecast or fit. Exposed W2–3 only.

| Category | Outcomes | Player history Brier | No-vig Brier |
|---|---:|---:|---:|
| Passing yards |57|0.27448|0.25051|
| Receptions |336|0.25245|0.24552|
| Receiving yards |343|0.26288|0.24740|
| Rushing yards |175|0.25240|0.24871|
| All |911|0.25775|0.24715|

Neutral scored 0.25000 and league 0.28056. Natural log loss was 0.71264 for player history and 0.68589 for the paired control. Player minus market binary Brier was +0.01059, with a descriptive whole-game interval of −0.00152 to +0.02339. Both weekly differences favored the market. Two week blocks cannot establish stability. [All categories, reliability bins, bias, uncertainty and lists](market.json).

| Mixed-category first six | Mode | Over wins / 132 | Under wins / 132 |
|---|---|---:|---:|
| League | Both |55|66|
| Player | Fixed league side |35|94|
| Market | Fixed league side |51|80|
| Player | Own side |39|96|
| Market | Own side |62|75|

Each arm has 22 book-week lists. Player-history own-side Overs recorded 39 wins, 71 losses, two DNPs, two unknown and 18 empty. Unders recorded 96 wins, 34 losses and two DNPs. Those 132 Under positions represent **67** unique outcomes. The improvement is visible with direction held fixed, but repeating selections across books can magnify a few results. Four Under lists hit all six for player history versus two for the market. No joint probability is implied.

At the archived standalone prices the arithmetic mean implied break-even rates were 52.31% Over and 54.14% Under before normalization. The mean excess sum was 6.46 percentage points. These are quote summaries. They cannot be applied to Website hit rates or PrizePicks. Matched to the separate K−30 frame, 108 lacked a pair, 3,386 lacked a strictly later observation and just 75 had an updated pair. Nine thresholds increased, twelve decreased and 54 held. Of the 54, 44 changed fair probability. Mean absolute change across 54 was 2.27 points. There is no execution or final closing-price proof.

## Review the selectors

[Rechecked totals](summary.json) · [Weekly side, category, capacity and paired results](tables.json). Historical Website archive W5–15. First-six Overs were 35–30 with one open position, or 35/66 confirmed. Unders were 42–24. Top 12 was 69–61 with one inactive and one open Over, and 80–52 Under. Across all 4,889 directions the revised statistical totals were 1,508–1,505 Over and 1,043–789 Under. This is an additional edition. Keep the published grade history, pregame witness studies and new sensitivity distinct.

On 4,840 matched, already selected decisions the adjustment won 2,547 versus 2,537 raw, gaining 186 and losing 176. The +0.21 percentage point difference had descriptive intervals of −0.60 to +0.98 by week and −0.66 to +1.09 by game. MAE rose for all ten numerical categories. Passing-attempt and reception Unders contributed 12–3 and 9–2 in the mixed first six over nine contributing weeks each. These are post hoc subsets. Neither supplies an independent decision rule. Preserve both sides and measure empty capacity under the registered controls.

## Sources and operations

* [Source coverage](coverage.json) uses exact same-team and player ID. Eleven new release hashes relative to local prior assets. NFL Next Gen Stats via nflverse matched 30/32 passing-yard players and 114/155 reception players with at least one earlier row. Pro Football Reference via nflverse matched 155/155 reception players. Other position rows can include incidental credits. FTN charting covered 37,857 plays through W15. Weekly ffverse opportunity estimates from actual plays matched 197/199. Depth records on December 24 matched 198/199 and W16 injury reports 38/199. Absence from the latter cannot establish health. Data are acquired after freeze. Feature availability, nonmissing values and original clocks need separate checks. The participation catalog had no 2026 release. No complete route or tracking-path feed was authenticated.
* [Mirror editions](editions.json) document the clocks and exclusions. [Producer check](board.json) found 659 DraftKings, 17 Sleeper, 1,102 house and 721 fixed terms. Zero explicit PrizePicks. The site release can retain an earlier core revision. Separate origin clocks control. Keep payout terms and settlement unavailable until documented.
* Owner command from the checkout for a fresh unshared directory is `python -m lab.s94_context NEW_PRIVATE_DIRECTORY`. Keep each edition separate. Replay this checkpoint with `python -m lab.s94_coverage ../evidence NEW_PRIVATE_OUTPUT` and `python -m lab.s94_market ../evidence/section82/evaluation ANOTHER_PRIVATE_OUTPUT`. Compare output bytes to coverage.json and market.json respectively. No private bodies are required for browsing aggregates. Do not use updated editions to replace old inputs.
* Role review restored the 224th game to the W15 ranking export. Sequence rows moved from 45,741 to 46,165 and period rows from 48,179 to 48,308 with no lost row identities. Source c76542bd915b96f994c265f787fbf340a34d3c1b980c13639a2ae0ac6d625438. Three Cincinnati halfbacks qualify under the reviewed event evidence. The Jacksonville dual-role observation is excluded from RB rushing only. No change to previously issued grade contracts.
* Separate checks by rank94 (four role exceptions and regression), grades94 (archived grade chain and matched directions) and markets94 (mirror, ESPN and timestamp gaps). Integration independently checked the issue and outcome keys, all 4,889 prior cases, 1,188 summary rows, ranking population continuity and ordered market controls. These are producer checks. Recipient review and prospective validation remain independent.
* Continue recording both directions against contemporaneous comparable prices. Require the native side, ID, period, line, clock and entry terms before an economic claim. Keep a prospective workload comparison conditional on original snapshots and a demonstrable gap versus raw and market controls. No new model, solver call, status override, wager, purchase, recurring job or interim look at held-out W16–18 results.

## Source continuity and field-level checks

[Measured field availability](field-coverage.json). The injury release had practice-status entries for 38 of 199 matched players and a report-status entry for just one at the observation. Do not infer a full availability forecast. Among 155 reception players, 114 had a separation measurement somewhere in Weeks 1–15, only 64 in Week 15. Among 66 rushing-yard players, 38 had an earlier rushing-yards-over-expectation rate and 27 had one in Week 15. Among 32 passing-yard players, time to throw covered 30 earlier and 28 in Week 15. Missing weeks include byes and reporting thresholds. Availability can depend on workload. A future comparison must retain missing cases and compare against the same-clock baseline on all eligible terms.

[Scheduled run 51688378149](https://github.com/NickNicky19/NFL-matchup-context-lab/actions/runs/51688378149) stopped during the frozen team grading step on an immutable size or digest mismatch. The log narrows this to seven remaining assets without identifying the individual filename. All seven matched the newly observed catalog in a separate Dec 25 00:19 UTC check. That cannot authenticate the failed download. On future filename mismatches the grader requests the same pinned GitHub release asset ID and validates the same byte count and digest. Failure of both paths stops the update. An existing invalid cache also stops the update. No permission to substitute another edition. Push releases skip scheduled grade intake.

The dashboard distinguishes the retained Lab snapshot, a dated separate Website lookup, ranking refresh, latest witnessed Section 78 issue and most recent grade observation. A grade observation may include unresolved records.
