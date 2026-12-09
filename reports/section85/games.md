# Website game forecasts

The Website rolls player touchdown, conversion, kicking and defensive projections into team scores, scales to league scoring and converts the margin with a 13.5-point spread parameter. It issues projected team scores, win probabilities, model fair moneylines and selected spread/total leans. Its two selection thresholds are 2 spread points and 3 total points. The native record grades only spread and total leans. No issued moneyline wagering rule, account settlement or independent Lab game-selection product was identified. The reconstructed winner chooses home above 0.5, away below and abstains at 0.5.

## Retained archive and pregame editions

Each result uses one observation per event. Actual tied games are excluded from binary win scoring. A spread or total equality is a push. The number of leans is the issued capacity for that week. A blank capacity never becomes a successful slate. Requiring numeric scores, explicit completion and postgame state reproduces the dated recipient scope. Weeks 1–3 contain outcome files but the inspected Website archive and game-model history start in Week 4. Week 14 was open at the pinned readback.

| Week | Recorded winner | Recorded spread | Recorded total | Pregame winner | Pregame spread | Pregame total |
|---|---:|---:|---:|---:|---:|---:|
| 4 | 0–0 | 0–0 | 0–0 | 0–0 | 0–0 | 0–0 |
| 5 | 10–4 (1 tie) | 2–2 | 0–1 | 10–3 (1 tie) | 2–1 (1 push) | 0–1 |
| 6 | 8–6 | 1–3 | 2–1 | 8–6 | 1–4 | 2–2 |
| 7 | 10–4 | 2–0 | 0–1 | 10–4 | 2–0 | 0–1 |
| 8 | 10–4 | 1–1 | 1–0 | 10–4 | 1–1 | 1–0 |
| 9 | 14–1 | 3–0 | 0–0 | 14–1 | 3–0 | 0–0 |
| 10 | 9–5 | 1–0 | 1–0 | 9–5 | 1–0 | 1–0 |
| 11 | 9–4 | 0–2 | 0–1 | 9–4 | 0–2 | 0–1 |
| 12 | 11–5 | 1–3 | 4–3 | 11–5 | 1–3 | 4–3 |
| 13 | 9–5 | 2–3 | 2–5 | 9–5 | 2–3 | 2–5 |
| All | 90–38 (1 tie) | 13–14 | 10–12 | 90–37 (1 tie) | 13–14 (1 push) | 10–13 |

## Original-term and control qualification

GitHub independently timestamped 128 latest pre-kickoff archive editions at game level. 127 had identical saved game-model objects in the final archive. Each of the 128 editions also matched a dated GitHub main-push event. Every edition was selected by chronology before comparing with the result. The W5 opener lacked an independent pregame witness in the retained GitHub evidence. At W6 DAL–GB the end-of-week model object had different points and removed both a spread and a total lean from the last witnessed pregame edition. An authenticated W5 original spread graded as a push at its earlier threshold. These changes account for the differences between the recorded and witnessed scorecards. The source uses DraftKings pregame provider 100 through ESPN and can retain the previous odds if the feed is unavailable. A separate subset of 83 games has positive evidence of a new odds object against the builder's previous Week file. The latest hosted main snapshot before each kickoff contained the same source archive blob in all 128 checks. Archived quote pairs establish the Website's displayed contemporaneous market benchmark. Independent venue-side timestamps and executable-price receipts are unavailable. There is no basis for an account return. The Website has a user-entered My Picks tracker, which supplies no issued model moneyline wagers in this audit.

On 127 games where both directions selected a winner, the Website won 90 and choosing the displayed favorite won 88. In 2 disagreements, the Website won 2 and the favorite won 0. These observations supply a descriptive comparison.

The Website's home-win probability scored Brier 0.204865 and log loss 0.598711 against same-edition no-vig 0.200861 and 0.587688. The Brier difference was +0.004004 and both the game and week bootstrap intervals include zero. In Week 13, the two directions agreed on all 14 games and won nine. W13 Brier favored the displayed market, 0.225647 versus 0.232110. Between original pregame and final retained archives, 37 spreads and 41 totals changed among 128 games.

### Perfect subsets and exclusions

- retained_archive, winner — none.
- retained_archive, spread — W7 2/2, W9 3/3, W10 1/1.
- retained_archive, total — W8 1/1, W10 1/1.
- witnessed_pregame, winner — none.
- witnessed_pregame, spread — W7 2/2, W9 3/3, W10 1/1.
- witnessed_pregame, total — W8 1/1, W10 1/1.

For every perfect subset above, requested = filled = decided = wins, with zero losses, pushes, unknowns and DNPs. The subset size follows the native threshold. The binary winner tally covers only qualified games. W4 had 14 late flags and two score records lacking an explicit completion flag. Their source-clock and completion exclusions remain visible. The earliest returned hosted run/deployment/main-push event was October 9. All 145 final scores and event/team bindings agree with separately retrieved ESPN final scoreboards. Earlier nflverse schedule totals agree for all 131 W4–12 games. The two missing-flag W4 rows are outcomes in those sources, but the source-clock check also lacks a pregame server witness for them. The record makes no universal claim about unobserved editions.

Genuinely preslate Week 12 Under 6/6 was verified in the November 25 edition at 6815eaa3 (GitHub push 51893636168, 23:02:27 UTC). Its Top 12 returned 11 wins and one statistical DNP. The earlier November 24 edition returned five wins and one DNP for its first six, and nine wins, two losses and one DNP across twelve. The final rolling Week 12 tape also lists six wins. Its exact ordered six terms first appear together on November 28, after the first included kickoff. Only one position matches the Nov 25 six at identical rank and term. The two perfect lists share observations. No capacity-6 Over or capacity-12 list on either side in the retained W4–13 tape was all-hit.

The JSON ledger retains weekly aggregates, aggregate binary Brier and natural-log loss, probability bias, five-bin reliability, rank discrimination, team-score errors, disagreement counts, odds-revision counts and paired 95% game/week percentile intervals for Brier differences. Descriptive intervals use 5,000 draws at seed 850609. There is no interim decision test or production admission.

[Frozen Website code](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/29e0de9c470d3f67188943ef326a6a2e8296d568/pull/gamemodel.py) · [Builder](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/29e0de9c470d3f67188943ef326a6a2e8296d568/pull/build.py) · [Statistical record](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/29e0de9c470d3f67188943ef326a6a2e8296d568/output/data/track_record.json)
