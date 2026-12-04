# First-five rushes, longest receptions and explosive catches

The completed-game release covers all 272 regular-season games in 2025 and the 179 finals through 2026 Week 12. Seven tables contain 100,280 player, team and coverage rows. Week 0 pools the available season. Each other week describes games played during that week. The source index retains a separate revision and observation time for each season. [Explore rankings](https://nicknicky19.github.io/NFL-matchup-context-lab/#/rankings) · [Source and parity receipt](rank-source-checks.json)

| Completed regular-season frame | 2025 | 2026 W1–12 |
| --- | ---: | ---: |
| Verified RB offensive appearances with qualified rushing observations | 1,421 | 922 |
| Reached five personal carries | 856 | 594 |
| One through four carries | 385 | 229 |
| Verified offensive appearance, zero carries | 180 | 99 |
| All-position credited receptions | 11,217 | 7,468 |
| Individual catches of at least 20 yards | 1,551 | 1,058 |
| At least 30 yards | 563 | 426 |
| At least 40 yards | 227 | 202 |
| At least 50 yards | 96 | 85 |

## Rushes

Each back’s first five uses official carry order, preserves signed yards and starts again in each game. A five-carry result requires all five attempts. The partial column contains yards from one through four carries. Each denominator is visible, including the number of eligible appearances for the observed share reaching five, carries in the prefix and distinct completed games. The defense view credits the opponent’s production as allowance.

The entire offense has one sequence per team-game across all ball carriers. It includes official quarterback kneels and scrambles and all team rushing yards on the play. For Arizona in Week 1 of 2026 the signed opening five were 2, 11, 4, 2 and 0 yards, totaling 19. Individual running backs in that game had two separate complete first-five sequences. The weekly evidence dialog contains the ordered official play IDs. [Arizona team sequence](https://nicknicky19.github.io/NFL-matchup-context-lab/#/rankings?dataset=rush_five_teams&season=2026&week=1&side=offense&team=ARI&position=ALL)

## Receptions

The longest individual catch uses yards credited to the player receiving an official reception on that play. A catch can end with a loss. A maximum requires at least one catch. The export keeps every play ID tied for the game maximum. The player-group mean gives each catcher-game one vote. The team-game mean gives one vote to each game in which that group caught a pass.

The 20, 30, 40 and 50-yard thresholds are inclusive. A 50-yard catch qualifies for all four. The per-catch fraction uses every credited reception. The player-appearance fraction includes positive offensive appearances with zero catches when the role and the appearance frame qualify. The catcher-game fraction uses only appearances with at least one reception. The team-game fraction counts games with at least one qualifying catch. In 2026 Week 1, Buffalo’s wide receivers had one catch of at least 40 yards on 11 receptions. Their team-game indicator was one and the per-catch fraction was 9.09%. [Buffalo threshold evidence](https://nicknicky19.github.io/NFL-matchup-context-lab/#/rankings?dataset=reception_threshold_teams&season=2026&week=1&side=offense&position=WR&team=BUF&threshold=40)

## Coverage and ranking directions

Each weekly team slice includes 32 clubs. Unplayed weeks have missing production. A complete team-game with zero qualifying receptions has a measured zero. Its per-catch frequency requires a positive denominator. Competition ranks share ties and skip the corresponding places. Ranks start with the highest offensive or individual production and the lowest defensive allowance. Comparing a conditional mean requires checking the displayed game and opportunity counts. These observed ranks have no minimum sample threshold.

The retained positive-participation records contained 121 unresolved offensive roles in 2025 and 24 in 2026. Across the two seasons respectively, 408 and five carries, and 143 and 12 catches, had unresolved positions. The all-position team tables include these official credits. Position-specific tables retain unknown measurements where the role binding cannot support a complete count. There were 13 unbound positive offensive snap records in each season. A roster appearance without a bound offensive snap observation, an observed zero offensive snap count and an authenticated DNP have different meanings. The last state requires independent confirmation. [Coverage table](https://nicknicky19.github.io/NFL-matchup-context-lab/#/rankings?dataset=sequence_coverage&week=0)

In 2026 the original source listed 18 lateral receiving credit rows for 191 yards. The derived ledger had 17 player-play rows with lateral yardage and no catch credit. These rows cannot create another reception. The 2025 source had 20 lateral receiving rows for 178 yards.

## Independent reproduction

The public exports contain derived statistics. The owner replay uses retained source vintages. The source-and-credit checks independently read original RDS statistic codes, match the official game/play order and reconcile the public weekly offense and mirrored defensive rows. Across both seasons, the checks compared 1,804 opening sequences with their signed play IDs, 1,804 individual-catch team maxima and 7,216 threshold counts. All 10,824 team comparisons agreed. The same independent credit replay matched all 55,192 published individual weekly and season rows on their reported source-participation cohorts. A separate calculation checked all 100,248 rank-bearing rows in 1,920 season, week, side, position and threshold groups. It reproduced 339,877 numeric ranks and 42,409 unavailable rank values, including every tie. The receipt binds the exact play-by-play and official credit hashes. [Machine-readable results](rank-source-checks.json)

Run the registered source builder with its recorded asset receipt to regenerate the private input mapping. Use the matching season and evidence arguments for each export. Both output locations must be fresh directories.

```sh
python -m lab.rs_ranks --inputs inputs.json.gz --evidence edition.json --season 2026 --destination ranks-2026
python -m lab.rs_ranks --merge ranks-2025 ranks-2026 --destination combined
python -m lab.rs_ranks_audit --source source-cache --edition edition.json --public combined
```

The weekly pipeline owns the public edition and retains an earlier qualified pack on a source regression. Forecast evaluations and prospective statistical issues have separate controls and clocks. [Period and opening-five forecast study](period-eval.md) · [Individual extreme-statistics study](extremes-report.md) · [Statistical source coverage](market-w13-source-issue.json)
