# Scientific leaderboard

On the same 195 graded passing-yard forecasts from 2026 Weeks 6–12, the unadjusted provider had the smallest MAE at **56.339 yards**. Full Classic had the smallest absolute bias at **1.330 yards**. In the separate W9–12 probability study, neutral 0.50 had a binary Brier score of **0.250000** on 2,242 decisive half-point offers. These results answer different forecast questions. Each row in the leaderboard identifies the question, source, evaluation window, grade edition, eligibility mask and sample. [Interactive leaderboard](https://nicknicky19.github.io/NFL-matchup-context-lab/#/leaderboard) · [Score and source index](leaderboard.json)

| Objective | Matched source evidence | Observed result |
|---|---|---|
| Point error | 195 known passing-yard cases, 100 games, revised statistical grades | No / half / full MAE was 56.339 / 57.961 / 60.331 yards. RMSE was 72.393 / 74.101 / 76.646. |
| Signed error | The same 195 passing-yard cases | No / half / full mean forecast minus actual was +1.908 / +1.602 / +1.330 yards. |
| Exact half-point probability | 2,242 decisive H1 outcomes, 56 games, W9–12 final statistical edition | Binary Brier was 0.250000 for neutral, 0.253826 for the same-issue centered contraction and 0.282961 for the original full-strength calibrated law. The direct classifier scored 564 cases and has its own matched neutral comparison. |
| Multi-class probability | QB regulation halves reaching 100 yards, 182 matched 2026 cases | Earlier-league shrinkage achieved finite log loss of 1.0362. The eight-game player law assigned zero probability to realized outcomes, giving infinite log loss. The scores retain the number of zero-mass cases. |
| Distribution accuracy | WR/TE longest reception given a catch, 654 known cases in 100 games in 2026 | The prior count-mixture model scored 7.197 CRPS. The whole-game own-volume block challenger scored 7.787. The registered 2025 and 2026 comparisons have separate panels. |
| Ordinary sides | Common frame of 2,303 H1 offers, original full-strength calibrated direction, final grades | Overs finished 722–800 and Unders 404–316. Straight probability contraction preserved both directions. Centering changed the selections to 532–606 Over and 598–506 Under. The dashboard also reports issued coverage, unavailable laws and ties. |
| Top 12 | Original Website orders on final W9–12 grades | Overs finished 24–21 with three statistical DNPs. Unders finished 37–9 with two statistical DNPs. Full C probability ranking on the same Website Under mask finished 30–18. |
| Ordered first six | First six members of each original Website order over four weeks | Overs finished 11–12 with one statistical DNP and zero all-hit weeks. Unders finished 19–5 with one all-hit week. Every weekly ticket retains its original capacity. |
| High-confidence accuracy | Full calibrated H1, chosen side ≥90%, W9–12 final grade | Seven of 21 calls hit. Issued coverage was 21/2,303 (0.91%). The average probability was 92.75% and the observed game-block interval was 13.04%–52.38%. |
| Venue settlement | Exact H1 frame, 2,303 offers | Zero independently verified action or settlement records. Joint payout probability remains unqualified. |

The point, probability, calibration and selected-list rows bind to independent reports with source-file hashes and exact row pointers. The expanded-target report supplies a matched baseline and challenger on each registered case intersection. Earlier and final H1 labels remain separately searchable. Cases with known nonappearance, unknown outcomes and zero probability remain explicit. [Provider grades](../audit4/integrity-summary.json) · [Audit 4 probabilities and orders](../audit4/probability-final-labels.json) · [Audit 5 probability comparison](probability.md) · [Expanded comparisons](expanded-report.md)

## Mixed-side capacity

C's registered v9 comparator used 2,624 common probability-ready case presentations across three books in W2–3. The Lab reopened all **810 weekly lists**, **9,238 ordered member uses** and **405 cumulative views**. For every weekly list, player uniqueness, original rank, book, week, side rules, individual statistical states and prefix identity matched. In the Pinnacle global mixed Top 6, P3 scored 10–2, P2 scored 7–5 and earlier role prevalence scored 6–6. P3 went 5–1 in each week. The source's last-recorded lines came from different event clocks. They cannot establish a simultaneous six-leg entry. The three books can include the same football outcome. [C registration](https://github.com/NickNicky19/NFL-forecasting-NGS-C/blob/d53108cebfe6af7fc4476c9026606e1dd055e6de/protocol/TOPK_REFERENCE_AUDIT_V9.json) · [Original v9 tables and membership](https://github.com/NickNicky19/NFL-forecasting-NGS-C/tree/d53108cebfe6af7fc4476c9026606e1dd055e6de/reports/topk-reference-v9)

The separate C reception lookback study retained 180 weekly selected-ID lists. On its WR/TE Pinnacle mixed Top 6/10/20 lists, the chosen four-appearance law hit **5/12, 5/19 and 16/37 decided**. E0 hit **6/12, 11/20 and 22/40**. The nominal two-week capacities were 12, 20 and 40. Unknown members remained inside their original lists. These cohorts have different categories, methods and masks from C v9. [C lookback study](https://github.com/NickNicky19/NFL-forecasting-NGS-C/tree/d53108cebfe6af7fc4476c9026606e1dd055e6de/reports/player-context-matchup-01/completion-decision-v1/lookback)

B's W7 study recorded 450 retrospective per-category lists across mixed, Over-only and Under-only scopes at K=6/10/20. The Lab verified the published aggregate table and the pregrade membership-file commitment. B's original passing-yards mixed Top 6 finished 4–2. Its 13-game retained snapshot lacks an authenticated T–90 quote vintage. A separate B case witness expressly limits its verification to reconstructed source membership and scoped grades. Neither receipt supplies exact venue settlement. [B frozen protocol and results](https://github.com/NickNicky19/NFL-forecasting-V2/tree/99f47afc5b8c6388a0de9d5df5a27b47eebbc56b/reports/championship-20261030f/offer-expansion/full-pool-v1) · [Separate B witness limits](https://github.com/NickNicky19/NFL-forecasting-V2/blob/99f47afc5b8c6388a0de9d5df5a27b47eebbc56b/reports/wave-closure-next-comparison-20261114/B/selector-review/RAW_ZERO_AND_MEMBERSHIP_SUPPLEMENT_V1.json)

## Interpreting ranks and coverage

The seven tables contain 8,640 rows in 1,214 comparison groups. Lower MAE, RMSE, absolute bias, Brier, log loss and CRPS rank first on the relevant matched population. Signed bias retains the direction of the error. Three-class Brier uses the sum across counts of zero, one or two qualifying halves. Whole-ticket ranks use all-hit weeks divided by scheduled weeks. Selected-leg ranks use wins per scheduled slot. Ordinary-direction ranks use wins per eligible case. The decided hit rate has its own denominator. The same observed hit percentage can therefore have materially different coverage and unfilled capacity. [Public table definitions and partitions](../../site/data/audit5_leader/index.json)

Fixed Website eligibility and direction permit direct comparisons of ordering. Own-policy comparisons at the same capacity include each method's own played and unresolved selections. Website and alpha-one produced identical member sequences across all eight historical side/week orders and appear under the Website name. Shared controls can appear in separate scientific comparisons. Rows across objectives, nested thresholds, categories, grade revisions or capacities overlap. The 495 high-confidence groups present accuracy and coverage together and carry no ordinal ranks. A single comparable method also receives no rank. Ties use competition ranking within numerical tolerance of 10⁻¹². [Rank definitions and original evidence hashes](leaderboard.json)

## Reproduction

The public build reads only frozen, hash-checked research reports. To repeat the separate membership and mixed-side audit from the linked B and C sources, use a private cache outside the repository. The offline owner package supplies the exact nine source files in the cache layout. Add `--fetch` only to populate a new cache from the pinned public sources. Complete source terms and membership rows stay in that private cache. [Nine immutable input locks](leaderboard-external-sources.json)

```sh
python -m lab.a5_leader_mixed --cache "$PRIVATE_LEADER_INPUTS" --out /tmp/leaderboard-mixed-sources.json
cmp /tmp/leaderboard-mixed-sources.json reports/audit5/leaderboard-mixed-sources.json
python -m lab.a5_leader --out /tmp/leaderboard-site --report /tmp/leaderboard-report
diff -qr /tmp/leaderboard-site site/data/audit5_leader
python -m unittest discover -s tests -p test_a5_leader.py -v
```
