# Section 96 · Can we skip weak picks?

[Review both sides](https://nicknicky19.github.io/NFL-matchup-context-lab/price-screen.html) · [Observed prospective results](../section95/witnessed.md) · [Design](design.md) · [All results](screen.json) · [Independent calculation](verification.md)

December 25, 2026 UTC. **Keep the provider and registered contracted comparison. Leave the new screen in development.** The screen raised decided accuracy against the one-hour comparison on both sides but lowered wins per requested slot. It also lost to the unchanged midpoint in decided accuracy on Unders. There is no basis for treating six ranked selections as six favorable prices. No production change, purchase, new account, fit or wager.

## Only the historical archive supported this experiment

Reused the CC BY 4.0 [September PropLine sample](https://huggingface.co/datasets/propline/graded-player-props-sample/tree/f37857bfdc67ac4e3ecb2851eb274aee7601057d), via andyt338. Eligibility, donors, clocks and corrections remain [Section 82's](../section82/propline.md). We previously reviewed these W2–3 outcomes. The new screen was specified at e27f7885feda2490b04d83c045ed6e1b99cfb163 before generating its orders and joining statistical labels. This is local development sequencing only. Each of 11 books gets a separate first six per week and direction. Preserve all 132 requested slots per arm and side, including books with zero picks.

The unchanged midpoint averages a player-history forecast with the same-book two-sided no-vig probability. The screen requires one-hour freshness, a market majority for the requested side, and midpoint probability above that side's implied price. Exact equality fails. There were 3,569 two-price presentations on the original 24-hour board. Only 1,098 were at most an hour old. After applying both checks there were 38 Over and 240 Under candidates before athlete and capacity limits.

| Rule | Side | Won | Lost | Unknown | DNP | Empty | Decided accuracy | Wins per 132 | All hit / 22 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Player | Over | 39 | 71 | 2 | 2 | 18 | 35.5% | 29.5% | 0 |
| Market | Over | 62 | 62 | 0 | 2 | 6 | 50.0% | 47.0% | 0 |
| Midpoint | Over | 49 | 64 | 1 | 2 | 16 | 43.4% | 37.1% | 0 |
| Fresh midpoint | Over | 30 | 50 | 3 | 1 | 48 | 37.5% | 22.7% | 0 |
| Screen | Over | 12 | 15 | 2 | 0 | 103 | 44.4% | 9.1% | 0 |
| Player | Under | 96 | 34 | 0 | 2 | 0 | 73.8% | 72.7% | 4 |
| Market | Under | 75 | 48 | 5 | 2 | 2 | 61.0% | 56.8% | 2 |
| Midpoint | Under | 98 | 31 | 0 | 3 | 0 | 76.0% | 74.2% | 4 |
| Fresh midpoint | Under | 67 | 39 | 1 | 0 | 25 | 63.2% | 50.8% | 2 |
| Screen | Under | 59 | 25 | 0 | 0 | 48 | 70.2% | 44.7% | 1 |

Screen minus unchanged midpoint lost 37 confirmed Over wins (unknown bounds −37 to −36) and 39 Under wins. The 97.5% descriptive whole-game intervals per slot were −47.0 to −12.1 percentage points for Over and −51.5 to −9.1 for Under. Week intervals were −37.9 to −18.2 and −33.3 to −25.8. Only two weeks, 30 games and repeated book exposures. These are fixed-capacity diagnostics, with no formal admission inference. The original studies keep their own masks, clocks, corrections and decision rules.

| Screen composition | Over W–L (unknown) | Distinct decided | Under W–L | Distinct decided |
|---|---:|---:|---:|---:|
| Passing yards | 0–0 | 0 | 0–1 | 1 |
| Receptions | 2–1 | 3 | 45–14 | 37 |
| Receiving yards | 6–7 (1) | 10 | 10–7 | 17 |
| Rushing yards | 4–7 (1) | 10 | 4–3 | 6 |

Receptions supplied 59 of 84 Under slots. Their 37 distinct decided outcomes occurred in only 15 games. The other 25 Under slots went 14–11. These are descriptive parts of mixed lists, not separate category policies. Passing TDs, completions, attempts, interceptions, rushing attempts, rushing plus receiving yards, anytime TD and chart-PPR lacked this eligible paired panel. Preserve their [separate coverage](../section95/ordinary.json).

Splitting one vote per decided athlete-game-stat across books, screened Overs hit 47.83% against an average implied 55.32%. Unders hit 67.21% against 57.86%. Screened Brier was worse than no-vig on Over (0.26018 versus 0.24633) and better on Under (0.21976 versus 0.23949). All 113 selected presentations lacked a strictly newer same-line pair at the later comparison. No quoted-price continuation, financial return, venue settlement or ticket probability follows. No retroactive bookmaker or eligibility change.

## Fresh evidence and gaps

* [Two free sportsbook archives](findings.md) and [coverage receipts](price-coverage.json) provide historical leads. No independently qualified same-clock market comparison with our weekly or Sunday issues. Do not add counts across archives.
* [December 25 PrizePicks mirror](https://github.com/enkday/prizepicks-data-mirror/tree/f87e17b84e01fd4e5650360716260267c2d6eb52) and [coverage](mirror.json). Its publisher clock was 12:04:28 UTC. Retrieval at 21:00:26 recovered the same Git blob via GitHub after raw HTTP 503. We checked the master hash and matched every NFL projection to the master. Of 1,260 rows, 114 were already past kickoff at retrieval. The other 1,146 quotations spanned 266 mirror player IDs and 14 games. Of 908 matching previous-edition keys, 103 lines rose and 99 fell. Another 238 lacked prior matching keys. 391 linked to the weekly board by participant, side of game, kickoff, role and ordinary category. Only 177 had the same threshold. The other 214 differed, 57 failed roster or role linkage and 698 were outside the comparison. The mirror gives no proof of available side, continued availability or payout. The 24 punting terms, 24 first-five rushing lines and 134 longest-reception quotes remain separate from statistical outcomes and grading.
* [Role and availability review](role.md) found no changed depth assignments among 171 board players in unstarted games. There were changes elsewhere on those teams. W15's retained source was later than the quote. Prior usage can be measured, but a dated change carrying new information beyond a same-time provider remains untested.
* The public dataset catalog showed the same licensed PropLine revision. [SmartStake](https://huggingface.co/datasets/SmartStake/nfl-odds-ticks-2026) is gated. Other inspected leads described game consensus lines, opening and closing game prices or prediction-market samples. They cannot replace standalone NFL player prices. [No-cost sample check](sample.md).

## Operations

The [scheduled writer](https://github.com/NickNicky19/NFL-matchup-context-lab/actions/runs/51832684615) encountered an upstream HTTP 503 at 18:58:39 UTC, preserved its last qualified source at 673236493441e7cc7a74bd74007734e2c7d53e1f and deployed 1548dc7a0ad83baae64134aeb0b3e2fd3c143a01. The final degraded-health step failed. The [follow-on verifier](https://github.com/NickNicky19/NFL-matchup-context-lab/actions/runs/51833524055) passed with the Section 95 repair. API metadata and upload log agree on verified-refresh-51832684615-audit-attempt-1, ID 17867153471, SHA-256 b4c776a25375b38e219f9dde59956b306e16392eccf61419089db61db377fc30. A direct artifact download returned HTTP 403. No independent ZIP byte authentication claimed.

[Week 16 Sunday preparation](preflight.json) later obtained the current Website W16 file at 4443f7184909b0176d468871f58153b229a89e3c, checked roster, schedule, rolling sources, parent and witness, and found ten games still future at the registered December 27 04:18 UTC slot if unchanged. Six will have started. The preflight is separate from the canonical intake. No quote attempt, prediction, witness or admission credit. The original one-shot and readback rules still apply. No early held-out outcome summary. The Sunday study has only two witnessed weeks to date and requires at least eight plus every other admission criterion.

Producer assignments covered price provenance, role-clock availability and a second implementation of the locked diagnostic. The integration writer checked the matched counts, accepted the timing exclusions, reconciled the numerical results and kept all source bodies private. No change to recipient or production status.
