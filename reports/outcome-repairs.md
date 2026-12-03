# Historical outcomes, identities and their effect on matchup research

The December 3 source review establishes statistical outcomes for 7,159 of the 8,664 literal provider opportunities in the exposed 2026 Weeks 6–12 panel. Twenty more have documented nonappearances and 1,485 remain unresolved. The frozen review had 4,925 known numbers. These counts refer to player-category opportunities. The same player, play or game can contribute to multiple rows.

## Source decisions

- **Six disputed player-games.** The primary workbook withheld 12 actuals without sufficient participation evidence. The secondary workbook reported 12 native statistics. The exact final ESPN athlete/game boxes, NFL individual-play credits and positive PFR offensive snap counts corroborate all 12 numbers. The six observations had 25, 40, 33, 19, 3 and 11 offensive snaps. The private database retains both workbook assertions and an independently queryable later determination. Source updates and retrieval clocks are stored when known. A December retrieval cannot establish availability at an earlier pregame origin. [Source locks](../registry/repair-inputs.json)
- **Historical peers.** All 7,385 recorded category values agree with a later exact player/game box. In the original peer evidence, 6,254 had explicit events and 1,131 needed a unique later schedule match. Fourteen previously unresolved or conflicting athlete-category identities were resolved across two players. One mapping used a common RotoWire ID and birth date. The other used agreement between the roster and DynastyProcess despite a conflicting older ESPN alias. Nine source-position disagreements remain. This changes identity coverage while preserving the original event and role assertions. [Original crosswalk](peer-event-crosswalk.json)
- **Blank NFL player IDs.** For each of 170 regular-season weekly rows spanning 2017–26, the original individual-play data contain multiple games with a null athlete ID. All 170 weekly penalty counts and penalty-yard totals reproduce exactly from those unassigned credits. In 169 rows, even the penalty credits alone came from multiple games. The upstream statistic groups by season, week and player ID and reports the first game and team for the group. Four rows contain a short display string, and none has a nonzero required offensive statistic. The lab attributed zero of these aggregate rows to an athlete. [Upstream calculation](https://github.com/nflverse/nflfastR/blob/60b484b27a0cd956737fb933593e4e898b7ae352/R/calculate_stats.R)
- **Missing components and changing definitions.** The positive-offense revision fills 12,701 absent components with verified statistical zeros and adds 20 positive snap counts. Its gates require the exact athlete, event, team and opponent, positive offensive snaps and agreement between a literal weekly box field and NFL credited plays. The weekly box and credits share an upstream lineage. For the 14 existing receiving-target values that differ from GSIS targets, all 14 independent ESPN player lines agree with the original count. The post-exposure target-definition sensitivity consequently replaced zero existing numbers. Receptions after laterals, passing completions, and combined rushing/receiving yards use their distinct credit and component conventions. [Registered study and amendments](../registry/repair-study-v1.json)
- **Injury-shortened play and DNP.** The retained official Week 2 Giants–Rams gamebook has the same bytes as the reopened source. The documented early exit has seven offensive snaps, three completions on five attempts, and 20 passing yards. A separate original Tee Higgins DNP has a named final recap, with the original publication, revision and grading observation clocks preserved. Four additional exact nonappearances account for 17 literal panel opportunities. Three were listed inactive. One was active before the game and subsequently documented as having played no snaps. Each has a matching final-game recap, team statement and identity check. The statistical grading data keep venue action and void states unknown. [Official sources and final boxes](../registry/repair-ticket-inputs.json)
- **Scoring contracts.** Both rushing and receiving TD components are now known on 3,797 of 4,646 retained player-games, up from 22. The 729 games with affirmative evidence of a rushing or receiving TD remain present. Exact anytime-TD venue eligibility, ticket action and nonoffensive TD rules still require their own contract. None of the 4,646 games has a literal value for every component of the inherited chart-PPR formula. [Exact inherited weights and coverage](outcome-repairs.json)

## Statistical grading coverage

| Same W6–12 panel | Numeric | Documented DNP | Unknown | What changed |
|---|---:|---:|---:|---|
| Original reviewed evidence | 4,925 | 3 | 3,736 | 8,664 literal pairs from a 10,517-opportunity frame |
| Verified positive offensive participation | 6,817 | 3 | 1,844 | 1,892 additional outcomes, including 1,241 zeros |
| Additional appearance and DNP evidence | 7,159 | 20 | 1,485 | 338 nonoffensive-only outcomes, four verified offensive-play outcomes and 17 DNP observations |

The 342 additional numeric outcomes in the last row include 341 zeros. A special-teams or defensive-only appearance needs explicit positive snaps in that phase, a literal zero on offensive snaps, and agreement between box and credited plays for the target statistic. The four offensive-play grades require a final, identified player's positive offensive opportunity corroborated by play credits. No snap count was imputed. This last grading pass did not change factor training. Among the 1,485 still unknown, 1,417 lack an exact external player-game box, 54 lack unambiguous source event/roster evidence, 12 lack a stable player/event link and two still lack corroborated participation. The complete before/after controls cover raw, half and full points, per-category MAE, RMSE, bias, side results and cohort size. [Machine-readable results](outcome-repairs.json)

## Effects on fixed targets

On the same 1,499 Week 13 targets the exploratory rate method supported 656 originally, 657 after adjudicating only the six contested games and 1,046 after the component revision. OAR-DIAG-v1 supported 919, 921 and 1,046 respectively. The two methods retain their own thresholds, input contracts and numerical scope. The OAR numerical challenger covers passing yards alone. Historical learning used prior weeks. The published Week 13 board and the registered prospective study keep their original inputs.

The following comparisons use identical Weeks 6–12 literal player/event/category/line pairs within each method and common observed outcomes. A positive change means the repaired-history forecast had higher mean absolute error. The intervals are game-cluster bootstrap percentiles with 1,000 draws. They describe this exposed sample, with no adjustment for testing across many categories. Strict reversals count all matched saved lines on which the statistical choice changed from Over to Under or vice versa, including offers without known grades.

| Method | Category | Matched outcomes | Games | Change in MAE | 95% interval | Strict reversals |
|---|---|---:|---:|---:|---:|---:|
| Exploratory v0 | Passing attempts | 195 | 100 | +0.0054 | −0.0146 to +0.0273 | 0 |
| Exploratory v0 | Completions | 195 | 100 | −0.0070 | −0.0219 to +0.0042 | 1 |
| Exploratory v0 | Interceptions | 195 | 100 | +0.0167 | +0.0061 to +0.0275 | 12 |
| Exploratory v0 | Passing touchdowns | 195 | 100 | −0.0089 | −0.0265 to +0.0087 | 14 |
| Exploratory v0 | Passing yards | 195 | 100 | +0.0521 | −0.2774 to +0.4432 | 2 |
| OAR passing-yard pilot | Passing yards | 167 | 98 | −0.0057 | −0.1666 to +0.1717 | 2 |
| Exploratory v0 | Receptions | 1,762 | 100 | +0.0005 | −0.0020 to +0.0033 | 42 |
| Exploratory v0 | Receiving yards | 1,762 | 100 | +0.0320 | −0.0418 to +0.1065 | 90 |
| Exploratory v0 | Rushing attempts | 477 | 100 | +0.0032 | −0.0074 to +0.0140 | 15 |
| Exploratory v0 | Rushing + receiving yards | 1,169 | 100 | +0.1232 | −0.0546 to +0.3025 | 197 |
| Exploratory v0 | Rushing yards | 672 | 100 | −0.0025 | −0.0326 to +0.0294 | 3 |

## Frozen Weeks 9–12 Top Picks

All 24 lists retain their original 12 members, ordering, lines, sides, origin and model arm. Of 288 leg appearances, 18 originally unresolved appearances gained 11 numeric outcomes and seven documented nonappearances. Repeated selections across methods share outcomes. The four weeks supply four independent weekly observations at most. DNPs are reported separately, and no sportsbook payoff or ticket probability was inferred.

| Side | Adjustment | Original W–L–DNP–unknown | Later W–L–DNP–unknown | First-six all-hit weeks, original / later |
|---|---|---:|---:|---:|
| Over | None | 27–20–1–0 | 27–20–1–0 | 0 / 0 |
| Over | Half | 23–20–1–4 | 23–23–2–0 | 0 / 0 |
| Over | Full | 24–18–1–5 | 24–21–3–0 | 0 / 0 |
| Under | None | 31–14–0–3 | 33–14–1–0 | 1 / 1 |
| Under | Half | 34–11–0–3 | 36–11–1–0 | 1 / 1 |
| Under | Full | 36–9–0–3 | 37–9–2–0 | 1 / 1 |

## Reproduction and publication

The public research site exposes 44 outcome and coverage measures, 33 matched factor comparisons and 72 weekly ticket comparisons. The first two tables are under Coverage and data quality. The ticket table is under Top Picks performance. Only aggregate results and content digests are published. [Research site](https://nicknicky19.github.io/NFL-matchup-context-lab/#/coverage) · [Ticket comparisons](https://nicknicky19.github.io/NFL-matchup-context-lab/#/picks)

The private migration database supplies the original side-by-side assertions. The locked reproduction input store, previous peer-crosswalk output, reviewed Top Picks ZIP, schedule and weekly stats, and both repair-source caches reproduce the adjudication. The repair-source caches include 48 immutable source files. The command verifies each source digest before deriving corrected views and rejects attempts to overwrite a differing private artifact. The installed reader for GSIS R data is pyreadr 0.5.4 with pandas 2.2.3. [Independent audit handoff](../docs/independent-audit1.md) · [Offline replay receipt](outcome-repairs-receipt.json)

```sh
python -m lab.outcome_repairs \
  --inputs "$pinned_weekly" --environment "$nflverse_cache" \
  --identity "$identity_cache" --peer-rows "$peer_crosswalk" \
  --cache "$repair_cache" --workbooks "$migration_database" \
  --tickets "$reviewed_top_picks" --private "$private_outputs" \
  --report "$report" --site "$site_outputs"
python -m unittest discover -s tests -p 'test_outcome_repairs.py' -v
```

The current evidence supports broader historical coverage and explains several source discrepancies. The exposed comparisons show small changes in both directions. Prospective registered evaluation and independent review remain necessary before this history can support a forecasting policy change.
