# Section 95 · Can we trust the strongest calls?

December 25, 2026 · [Interactive scorecards](https://nicknicky19.github.io/NFL-matchup-context-lab/confidence.html) · [Original issues](witnessed.md) · [Independent code check](recheck.md) · [New source checks](sources.md)

**Decision. Keep the provider as a benchmark. Keep testing the contracted law at its registered clock. Do not promote the player-history rankings or use their confidence as ticket odds.** No method passed a new admission gate. No new fit, publication of restricted records, wager, paid account or production change. No held-out Section 88/90 results used.

## Actual pregame first six

Wins per requested slot, with losses and nondecisions shown separately. Each method chose its own sides. Reopened five witnessed packets and 56 original list commitments across complete and fixed-side comparisons. This is a descriptive review of disclosed grades. Games and players overlap.

| Study and method | Over | Under |
|---|---|---|
| Weekly W13–15 raw | 10/18 · 6 losses, 2 unknown | 12/18 · 6 losses |
| Weekly player history | 7/18 · 9 losses, 2 unknown | 7/18 · 11 losses |
| Sleeper W13 and W15 Classic on contracted intersection | 6/12 · 6 losses | 9/12 · 3 losses |
| Sleeper contracted | 8/12 · 3 losses, 1 statistical DNP | 10/12 · 2 losses |

Weekly player-history confidence averaged 76.1% on decided Overs and 80.4% on decided Unders. Observed hit rates were 43.8% and 38.9%. In a separate [retrospective sensitivity](transfer-design.md) on all 1,537 supported decisions, shrinking these probabilities halfway toward 50% improved binary Brier from 0.262465 to 0.252618. It still trailed 0.250000 in every week. AUC was 0.5145. All 54 player list orders stayed identical. This is a problem of weak separation as well as overconfidence. No new predictions were issued. [Scores](transfer.json)

The Sunday contracted law beat Classic on total first-six wins but its Over comparison reversed between weeks. Its board Brier was 0.249003 on 1,120 supported decisions. W14 was missed. Keep the existing minimums of four weekly and eight Sunday weeks and all other original safeguards. Do not pool studies. With only three regular-season weeks after W15, the latter study cannot reach eight this season. [Lists](lists.json) · [Direction](ordinary.json) · [Matched boards](matched.json) · [Reliability](calibration.json) · [Bindings](bindings.json)

## Can a two-sided book price improve the forecast?

[Fixed design](design.md) on previously examined September W2–3 full-game half points, 11 books. Recovered historical quotes from the Section 82 archive. Attribution and terms follow the original Section 82 source locks. An independent producer script checked 8,994 phase records and reproduced all 3,569 pairs and 1,980 control orders. There were 3,490 decisions, 54 statistical DNPs and 25 unknowns. Split one vote per athlete-game-stat across decided books, yielding 911 distinct outcomes, 270 players and 30 games. Lower scores are better.

| Probability rule | Binary Brier | Natural log loss | Over wins / 132 | Under wins / 132 |
|---|---:|---:|---:|---:|
| Earlier league | .280560 | .785991 | 55 | 66 |
| Player with league shrinkage | .257747 | .712641 | 39 | 96 |
| Proportional no-vig market | .247153 | .685893 | 62 | 75 |
| Half player, half 50% | .246397 | .685668 | 39 | 96 |
| Half player, half market | .245879 | .683263 | 49 | 98 |
| Neutral | .250000 | .693147 | no direction | no direction |

The market blend minus market Brier difference was −0.001274. The paired game interval ran from −0.007462 to +0.005280. The two-week block interval ran from −0.001614 to −0.000925, with only two distinct weeks to resample. Against the neutral midpoint, the market midpoint improved just 0.000518. Against market alone the blend helped receptions and rushing yards and hurt passing and receiving yards. This is exposed development evidence. [All categories, intervals, coverage, list states and overlaps](market.json)

Each side has 22 overlapping book-week lists. The blend's 49 Over wins came with 64 losses, two DNPs, one unknown and 16 empty slots. Its 98 Under wins came with 31 losses and three DNPs. Under gains against player alone were +5 then −3. On the same league-assigned side pools, blend versus player was 36 versus 35 Over and 96 versus 94 Under. The full Over change of ten wins cannot be attributed to better ordering alone. Changing the pool mattered. No blend Over list swept, and four Under lists swept. Repeated book exposure and common games preclude treating these as independent tickets. Even when the market direction agreed, selected player Overs went 12–22 with four nondecisions.

## Next evidence

Most archived pairs (2,471 of 3,569) were over an hour old at cutoff. The new free-source review found 53 shared thresholds but zero newly authenticated price pairs for the original board. Sixteen players had injury updates affecting 43 still-future terms. Retain those clocks without changing selections. Pursue a permitted two-sided sample before any new study. Require separate line, price and observation time for each side, same book, player, game, period, action rule and research permission. Then measure prospective coverage before registration. Continue to report no qualified financial edge. Native payouts, actual acceptance, injury rules and settlement remain separate.

## Reproducibility and delivery

* Integrator locked the two descriptive designs at 19b72df575e8bd09d07c621684deb100b249d02c and bc41e67f8c4abcfc12ff1bdb751adde9f3e5ecfa before their respective calculations. These are local sequence records on exposed data. The first scoring run omitted the interval helper's family size. Reopened the same sealed orders with one primary descriptive contrast. No alternate formula. [Calculation](../../lab/s95.py) · [Transfer](../../lab/s95_transfer.py)
* Separate producer checks covered the September evidence and membership reconstruction, five original issue and grade chains, and the public injury and price sources. Accepted the replicated figures and source exclusions. No independent recipient or universal upstream verification is implied.
* Scheduled writer [51770513293](https://github.com/NickNicky19/NFL-matchup-context-lab/actions/runs/51770513293) persisted 12de9c8d41b0c86e1cc4f16b2b5ef20a22b0e7dd and published d41f629c08e31d7b6108dbdfcf334eb526ecc2c5. [Hosted follow-on 51771667199](https://github.com/NickNicky19/NFL-matchup-context-lab/actions/runs/51771667199) failed because the W16 category supplement was counted as another slate. The verifier now requires its authenticated parent and first commit and rejects orphans. A local full verification passed using the pinned GitHub Contents and blob identity when the raw W14 URL returned HTTP 404. That check does not change the hosted failure. The next natural schedule must verify separately.
