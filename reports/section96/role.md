# Availability of role information • December 25, 2026 UTC

## What changed since Section 95

At 20:55:07 UTC, the [nflverse depth chart](https://github.com/nflverse/nflverse-data/releases/tag/depth_charts) reflected a new snapshot at 17:01:07 UTC. Release asset 941721465 had SHA-256 `19d147a4e53d656eec200cce61be75abf953349b277855587691e616f828e268`. The prior retained chart was from December 24 at 17:01:17 UTC. We compared only teams with scheduled kickoff after retrieval on the original Section 78 board. The full new file was verified in memory. Only the latest relevant snapshot and source receipts were retained privately.

* 519 terms covered 171 players in 14 scheduled future games. All 171 had a same-team GSIS entry in both charts. None changed listed formation, position abbreviation, slot or rank.
* Across their 28 teams, 46 other listed player-team IDs changed assignments, five appeared and one disappeared. These 52 changes spanned 11 teams. Five IDs had changes involving a rank-one assignment across three teams, one offensive backfield and two defensive fronts. No QB, WR or TE assignment changed. Chart rank does not verify starting status, routes, participation, alignment or expected carries.
* The [injury file](https://github.com/nflverse/nflverse-data/releases/tag/injuries) had a later release time of 17:01:24 UTC but identical SHA-256 to Section 95, `28f0c8d292ba89b962b6cf9df55741f2474310abd0238e08a75a6c1927de3197`. Among the 171, practice records covered 34, game status covered two (one Out, one Questionable), 169 had no populated game status. A missing designation cannot establish health. There were no 2026 assets in the [participation catalog](https://github.com/nflverse/nflverse-data/releases/tag/pbp_participation) of 35 items. These later observations do not alter the frozen issue.

## Can prior workload be linked before the next game?

A coverage check reopened the [Week 13](../section78/forward-issue.json) and [subsequent weekly](../../releases/section78/forward/2026) commitments. For each distinct same-team athlete in a week, require an unambiguous team-week roster PFR-to-GSIS mapping, one offensive snap row with positive snap count and numerical offensive snap share, and one same-game, same-team and opponent statistical row with an explicit target count, including zero. Compare the immediately preceding regular season calendar week and the two consecutive earlier weeks. No substitution around byes, unlinked names, team changes or absences. No current game results were used.

| Section 78 issue | Players | Prior week linked | Two linked weeks | Reception players | Prior week linked | Two linked weeks |
|---|---:|---:|---:|---:|---:|---:|
| W13 | 151 | 142 | 109 | 120 | 114 | 90 |
| W14 | 161 | 136 | 122 | 125 | 105 | 95 |
| W15, timing caveat | 213 | 192 | 150 | 168 | 150 | 118 |
| W16 unstarted at check only | 171 | 167 | 146 | 132 | 131 | 114 |

[Weekly roster](https://github.com/nflverse/nflverse-data/releases/tag/weekly_rosters), [snap](https://github.com/nflverse/nflverse-data/releases/tag/snap_counts) and [player-stat](https://github.com/nflverse/nflverse-data/releases/tag/stats_player) assets were bound to retained edition hashes. The source as-of clock predates the native offer observation on W13, W14 and W16. In W15, the source as-of was 23:23:20 UTC on December 17, after the 23:22:09 quote and before 23:26:09 issuance. The supplier updates predated the quote, but the checked local source record cannot witness W15 availability at that earlier quote clock. These are coverage observations, with no change to any original issue's admission.

In W13 and W14, 219 of 245 reception player-weeks had the prior-week inputs. Of those, 185 had both weeks and 162 had some change in targets. A change of one counts and is not evidence of a meaningful role shift. In the still-future W16 subset, 114 of 132 had both weeks, with target counts changing for 98. Recent workload is feasible to collect. Its incremental value over a contemporaneous provider remains unknown. The next useful input would be a specific pregame event with a verified clock and evidence of whether the provider updated in response. No forecasts, feature weights or fit were changed.
