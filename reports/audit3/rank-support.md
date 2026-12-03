# Defensive ranking completeness, Week 13 of 2026

The original Website record contained 9,370 known outcomes in 15,587 positive recorded player-category appearances. Every known value was nonzero. The reviewed historical overlay recovered 4,242 outcomes on this same cohort. Comparing stable player and game identities against reconciled NFL play credits and participation increased the known count again, from 13,612 to **15,459 of 15,587 (99.18%)**. A total of 128 remain unresolved. This is a retrospective correction to measured allowance. Its effect on the accuracy of genuinely pregame predictions remains an open question. [All 512 rows](https://nicknicky19.github.io/NFL-matchup-context-lab/#/defense?dataset=defensive_rank_support) · [Machine-readable findings](rank-support.json)

## What the original source was missing

All 512 raw and rate rank pairs matched the auditor’s source partition. Of the 512 rows, 365 had less than 80% known and 179 had less than 60%. Eleven of 17 first-ranked rows were below 80% and five were below 60%. Native known player-games per team/position/category represented between one and twelve NFL games. The original frame contains 603 distinct native players and 4,456 distinct native player-games across 179 games in Weeks 1–12. Each outcome count here is a player-category observation. [Pinned original partition](https://github.com/NickNicky19/NFL-matchup-context-lab/blob/0994032d88b28239fbb3a0685f994d7548a7e31d/site/data/research/defense/2026-w13.json)

* Of 6,217 missing original outcomes, 4,703 were verified zeros and 1,386 were verified nonzero. Further source credit resolved 1,839 zeros and eight nonzeros beyond the earlier overlay. Of the recovered zeros, 4,137 had positive offensive snaps, 556 had only defensive or special-teams participation and ten had separate offensive credit with missing snap linkage. The table also reports a separately qualified offensive-appearance mean.
* Independent credits agree with 9,368 of the 9,370 original values. Two original nonzero values on one player-game lacked independent identity confirmation. They retain their native evidence label. Of the 128 unresolved outcomes, 98 lacked a bound player and 30 lacked positive independent participation. Eight of the latter carried a zero assertion without such participation. None was imputed. Another 693 candidate rows fell outside the positive native appearance frame.
* Zero omission was systematic in these data. All 4,703 independently supported zeros had been missing. Of 10,754 independently supported nonzeros, 9,368 had been present. Adding just the verified zeros changes 460 of 512 original production ranks. Adding the remaining verified nonzero production changes 63 ranks again. The endpoint differs from the original for 457 production ranks and 361 efficiency ranks. Ten of the original 17 first-place entries remain first per known appearance.
* WR combined rushing and receiving yards rose from 142 through 1,551 to **1,745/1,753** known. Both components are required. The gains from the original include 513 zeros and 1,090 nonzeros, so filling every absent entry with zero would sharply understate production. QB interceptions rose from 200 through 421 to **430/431**. All 230 newly reconciled values in that category were verified zeros.

| Position and category | Positive appearances | Original known | Earlier overlay | Reconciled | Still unknown |
| --- | ---: | ---: | ---: | ---: | ---: |
| QB pass_att | 431 | 402 | 421 | 430 | 1 |
| QB pass_cmp | 431 | 391 | 421 | 430 | 1 |
| QB pass_int | 431 | 200 | 421 | 430 | 1 |
| QB pass_td | 431 | 285 | 421 | 430 | 1 |
| QB pass_yd | 431 | 389 | 421 | 430 | 1 |
| QB rush_yd | 431 | 363 | 421 | 430 | 1 |
| RB rec | 1,066 | 624 | 929 | 1,050 | 16 |
| RB rec_yd | 1,066 | 611 | 929 | 1,050 | 16 |
| RB rush_att | 1,066 | 827 | 932 | 1,051 | 15 |
| RB rush_rec_yd | 1,066 | 564 | 929 | 1,050 | 16 |
| RB rush_yd | 1,066 | 814 | 932 | 1,051 | 15 |
| TE rec | 1,206 | 674 | 885 | 1,196 | 10 |
| TE rec_yd | 1,206 | 672 | 885 | 1,196 | 10 |
| WR rec | 1,753 | 1,208 | 1,557 | 1,745 | 8 |
| WR rec_yd | 1,753 | 1,204 | 1,557 | 1,745 | 8 |
| WR rush_rec_yd | 1,753 | 142 | 1,551 | 1,745 | 8 |

## The owner’s eleven examples

Rank 1 denotes the least allowed, except for interceptions where it denotes the greatest interception pressure. Tied values use competition ranks. Original and reconciled player-game ranks preserve the original native position and appearance population. Their opportunity ranks pool outcomes with known, positive category-specific denominators. Group ranks use the mean position-group total over strictly qualified whole NFL games. The last column removes an entire NFL game from the league at a time, including both defenses and every player. It gives the observed range of reconciled production ranks.

| Defense and category | Original → overlay → reconciled known / appearances | Original production / rate rank | Reconciled production / rate rank | Complete-group rank (games) | Leave-one-game production rank |
| --- | --- | --- | --- | --- | --- |
| CLE RB rec | 21 → 28 → 34 / 35 | 1 / 8 | 3 / 9 | 6 (10/11) | 1–8 |
| JAX QB pass_td | 9 → 14 → 14 / 14 | 1 / 1 | 4 / 5 | 5 (11/11) | 2–7 |
| JAX RB rush_att | 25 → 25 → 30 / 30 | 1 / 1 | 5 / 2 | 1 (11/11) | 3–7 |
| JAX TE rec_yd | 21 → 27 → 39 / 39 | 1 / 1 | 1 / 1 | 1 (11/11) | 1–1 |
| KC QB pass_td | 6 → 11 → 11 / 11 | 1 / 2 | 2 / 1 | 1 (11/11) | 2–4 |
| LAR RB rush_yd | 27 → 30 → 32 / 32 | 1 / 2 | 2 / 2 | 3 (11/11) | 1–7 |
| LAR RB rush_rec_yd | 20 → 30 → 32 / 32 | 1 / 9 | 8 / 10 | 4 (11/11) | 2–12 |
| MIA QB rush_yd | 11 → 13 → 13 / 13 | 1 / 1 | 1 / 1 | 1 (11/11) | 1–3 |
| MIN QB pass_att | 15 → 16 → 16 / 16 | 1 / 6 | 1 / 7 | 2 (11/11) | 1–1 |
| MIN QB pass_cmp | 14 → 16 → 16 / 16 | 1 / 7 | 1 / 6 | 1 (11/11) | 1–1 |
| MIN QB pass_yd | 14 → 16 → 16 / 16 | 1 / 15 | 1 / 14 | 2 (11/11) | 1–1 |

Cleveland’s RB receptions gain 13 verified zeros and retain one unknown. Its per-player rank becomes third and its pooled reception rate ranks ninth. Jacksonville and Kansas City each gain five QB passing-TD zeros, preserving their original source tie while yielding distinct corrected ranks. Jacksonville gains five verified zero RB-carry observations and 18 zero TE-yardage observations. The TE result stays first in all three descriptive rankings, and the complete team-game count rises to 11. The Rams gain five RB rushing-yard observations and twelve combined-yardage observations. Miami’s QB rushing-yardage rank stays first. Minnesota’s passing-yards rate becomes 14th per attempt while its position-group total ranks second per whole game. [Original and earlier corrected comparison](README.md#defensive-ranks-and-source-reconciliation)

The largest original-to-reconciled player-game shifts include Buffalo QB passing TD, 31st to seventh, Philadelphia TE receptions, 27th to fourth, and Buffalo WR combined yards, 31st to ninth. These are ranks within separate position-category groups. The machine table exposes the measurements, paired opportunities, denominators and schedules behind them.

## Position-group games and historical roles

The earlier independent source reconciled 5,399 of 5,728 position-category-game observations. All 329 holds involved an uncertain historical player role. The independent weekly-stat, PFR snap and weekly roster identities revealed 53 credited player-games with differing labels. In 24 the weekly box and roster both called the player an RB while the snap source specified HB. The revised historical broad-position contract assigns those three-source matches to RB. Fullbacks remain a separate category. The other cases comprised 21 RB/FB disagreements and eight cases pairing CB and WR, including a two-way player. Their offensive role remains unresolved.

Strict complete totals increase by 121 to **5,520/5,728**. An unresolved nonzero role credit withholds that group-game. A player’s zero net contribution leaves the numeric total invariant under role assignment. The original 5,399 complete totals matched exactly. A separate range allocates each still-disputed player’s signed credit among source-described roles. This range collapses to a single total in 5,650/5,728 cases. The remaining 78 have a nonzero role range even under this narrower assumption. Completeness under the source-role assumption does not authenticate on-field alignment. The original withholding decisions, the strict revision and conditional per-game bounds are preserved separately. Full-schedule rank bounds aggregate all team-games before comparing defenses, including signed rushing and receiving credits. [Source revision bindings](../../registry/tactical-revisions-v1.json)

## Stability, source clocks and predictive scope

Among the 147 original rows with at least 80% coverage, **144** can change rank when just one NFL game is removed from the league. After correcting outcomes, all 512 rows pass the 80% coverage diagnostic. **501/512** reconciled production ranks can still change on removal of one game. The public rows contain league-wide leave-one-game and leave-one-week ranges, the numbers of distinct known games, and earlier-opponent efficiency residuals. These are finite-sample sensitivity checks. They supply no confidence level and do not establish stable future defensive strength. The uncertainty contributed by genuinely unresolved player-game yards has no assumed finite bound.

The native ranks use the Week 13 Website source revision `c218236cc3a5ddeeb449828f11ea382caa35db1e`. The original partition SHA-256 is `7fe8e177f76feb1b46bae2cc6a772439bd96b9835274a5d724cfc03883c87789`. The audit’s corrected NFL source revisions were observed on December 3 after the board’s 16:28:42.955367 UTC cutoff. They support historical outcome measurement. Their availability at the cutoff of each historical forecast has not been authenticated. The repair applies to the native appearance population. The separate 8,664 literal provider opportunities and their 7,159 known corrected outcomes have a different denominator.

Numerator and opportunity disputes retain both source descriptions in owner evidence. Forty eligible records contain a source exposure dispute. The reconciled rate uses the qualified NFL-source exposure for a bound appearance. Source-reported targets have additional cross-publisher disagreement documented in the play audit. This analysis fits no model and issues no probabilities or selections. The future predictive value of repaired defensive measures requires an appropriately frozen incremental comparison.

## Reproduction and independent checks

The public source reads the retained case ledger, earlier group-game results, original reference partition and SHA-bound weekly roster, snaps, statistics, schedule and play-credit files. SQL independently re-qualifies case values, groups the denominators and computes native, zero-only, earlier-overlay, reconciled and group ranks. It checks nine value/rank pairs for each of 512 rows. A preliminary SQLite comparison exposed a real tie-rounding difference. The final reference implements nearest-even five-decimal rounding using exact decimal conversion of the binary quotient. The original `0.765625` case becomes `0.76562` under the published contract. All 4,608 pairs match. The nine automated tests include zero and DNP qualification, incomplete role binding, signed role bounds, exhaustive rank-bound enumeration, whole-event removal, duplicate and future-input rejection, an altered-rank fixture, and the original native-frame digest. The owner pack includes the full replay, evidence bindings and private case and role ledgers. [Implementation](../../lab/rank_support.py) · [Tests](../../tests/test_rank_support.py) · [Source and summary hashes](rank-support.json)
