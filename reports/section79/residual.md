# Earlier provider errors and exact half-point offers

The registered primary law transported observed provider errors to each exact line, weighted same-role donors with similar provider projections and earlier expected snaps, and moved the resulting probability halfway to 0.50. It scored 0.248945 binary Over Brier across 6,051 qualified offensive appearances. Its advantage over neutral was 0.001055, with a 95% game-block interval for challenger minus neutral of [−0.003782, +0.001669] and a week-block interval of [−0.004985, +0.002656]. Both intervals include zero.

## Population and qualification

The source contains 7,653 archived original-board offer identities from Weeks 5–12 of 2026. Of these, 6,975 had a supported residual forecast. The registered common pool intersected the 6,401 Section 78 common offers with the residual support rule, leaving 6,169. It covered 282 players and 98 NFL games over seven forecast weeks for the proper-score population. All 32 statistical DNPs and 86 unresolved outcomes on this mask remain in the availability and lists tables. Twenty available primary forecasts were exactly neutral and abstained from issuing a direction. Week 5 had no earlier donor week. Each capacity summary counts its empty Week 5 slots.

Donors were deduplicated across books and alternative lines. The archive supplied 3,847 qualified player-game-category observations, including verified zeros. Each weekly issue preceded intake of that week’s grades. Historical revision and collection clocks limit these claims to retrospective development. The prospective confirmation module uses separately persisted evidence. The original twelve categories remain in the outputs. Anytime touchdown and chart-PPR supplied no qualified exact half-point cases here. Exact venue action, prices and payout remain unavailable on this population.

## Forecasts, uncertainty and adverse results

| Method | Binary Over Brier | Natural-log loss | ROC AUC |
|---|---:|---:|---:|
| neutral-050 | 0.250000 | 0.693147 | 0.500000 |
| earlier-category-prevalence | 0.249501 | 0.692159 | 0.522759 |
| s79-category-residual-v1 | 0.255603 | 0.706444 | 0.542300 |
| s79-local-residual-v1 | 0.254533 | 0.704105 | 0.544008 |
| s79-local-residual-half-v1 | 0.248945 | 0.691078 | 0.544008 |
| s79-person-residual-v1 | 0.258197 | 0.711639 | 0.529274 |
| s79-robust-residual-v1 | 0.255204 | 0.705328 | 0.541666 |
| s79-residual-history-blend-v1 | 0.249190 | 0.691566 | 0.542120 |
| all-p050 | 0.264228 | Infinite | 0.528592 |
| all-p075 | 0.266593 | Infinite | 0.520315 |

The two local laws have identical ranking and discrimination. The contraction improved proper scores and restricted chosen-side confidence to at most 75% by construction. No 90% outcome is claimed. Mean contracted P(Over) was 0.497914 against an observed Over fraction of 0.472649. Adding individual residuals worsened the full-population Brier score. The fixed player/defense blend also scored slightly worse than the contracted local law. The saved equal mixture assigned zero probability to two observed outcomes.

On the 2,010-case intersection with both saved Session C H1 probabilities, the contracted local challenger scored 0.248297, C raw no-adjustment scored 0.279245, and C calibrated no-adjustment scored 0.269712. The challenger’s difference against calibrated C was −0.021415, with exploratory 95% intervals of [−0.029048, −0.013803] by game and [−0.027437, −0.013351] by week. These four exposed weeks use the saved, aligned C v1 probabilities. Private v2 and incompatible A/B horizons supplied no independent comparison here.

The confirmatory historical family reserved 24 tests across 12 categories and two baselines. Both game- and week-block Bonferroni-adjusted intervals favored the contracted local law over the 50/50 player/defense mixture for passing yards, rushing attempts and receiving yards. No category established superiority over neutral by both block analyses. Seven weeks give limited independent support. A pooled 95% comparison against earlier prevalence also included zero on both axes.

| Category | Confirmed cases | Contracted Brier | Local point MAE | Literal provider MAE |
|---|---:|---:|---:|---:|
| pass_yd | 285 | 0.249068 | 56.706174 | 56.606351 |
| pass_td | 287 | 0.242378 | 0.934231 | 0.929512 |
| pass_cmp | 284 | 0.249218 | 4.681949 | 4.604085 |
| pass_att | 284 | 0.253310 | 6.998820 | 6.618768 |
| pass_int | 261 | 0.242460 | 0.663089 | 0.665402 |
| rush_yd | 687 | 0.254419 | 20.869415 | 20.867569 |
| rush_att | 342 | 0.251835 | 4.204628 | 4.143684 |
| rec | 1681 | 0.245054 | 1.573848 | 1.558703 |
| rec_yd | 1649 | 0.250663 | 22.686048 | 22.409157 |
| rush_rec_yd | 291 | 0.253007 | 32.766596 | 32.183849 |
| anytime_td | 0 | Unavailable | Unavailable | Unavailable |
| fpts | 0 | Unavailable | Unavailable | Unavailable |

The raw numerical forecast had lower observed MAE in nine of ten supported categories. The small exception was interceptions. Errors in different statistical units are reported separately.

## Selections

On the common residual-supported pool, the primary first-six Under selections were 23–19 and had no all-six-hit weeks. Website selections on those same candidate cases were 29–12 with one unresolved entry and one all-six-hit week. Across Top 12 Unders, the primary was 51–32 with one unresolved. The Website ranked 55–25 with two statistical DNPs and two unresolved. The re-ranked Website first six Overs were 17–24 with one DNP, compared with 21–21 for the primary. These comparisons preserve eligible cases and requested capacity. The seven usable forecast weeks each had six filled Under slots. Statistical results do not establish joint probabilities or venue settlement.

The stricter common mask differs from the previously published Section 78 common-all cohort. All 18 methods, both masks, nine capacities, both sides, mixed selections and category-specific outcomes are provided in the [rank table](residual-ranks.json). The owner-private ranked maximum-capacity lists preserve exact case membership and order. Smaller lists are fixed prefixes. All eligibility, denominator, calibration and paired proper-score data are available in the [score tables](residual-results.json).

## Reproduction

The frozen [protocol](residual-registration.json) pins each private input SHA-256. From the audited repository with the owner’s previously delivered Section 78 inputs, replay using the following commands. Set INPUT77 to the private directory containing retained/windows/ and INPUT78 to the directory containing mixtures/. Choose new output directories for replay.

```sh
python -m lab.s79_residual freeze --offers "$INPUT77/retained/windows/offer-index.ndjson.gz" --mixtures "$INPUT78/mixtures" --out "$OUT/private"
python -m lab.s79_residual_scores --private "$OUT/private" --mixtures "$INPUT78/mixtures" --public "$OUT/public"
python -m unittest discover -s tests -p test_s79_residual.py -v
```

Private forecast SHA-256 is `229282e73b2a7452bf310da055ae2a28d4d9b3975857975088674079b17ca42e`. The deduplicated donor ledger is `5b77e437eaf6034a2dbc9fa3974440d330ef606cf608e6b2d802696006ee63e3`. The original ordered maximum-capacity list ledger is `87e1f85076fafed7e5d2a378c29dc174d9596a52426913a74de94535ba61c35e`.

No new fit was executed. The evidence supports continued frozen prospective evaluation of the contracted law. No production policy change is supported.
