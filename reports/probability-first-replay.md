# Probability-first historical replay

Across 485 known reception outcomes in 56 games, applying the saved W8 intercept to the full-strength probability reduced binary Brier from **0.268894 to 0.259951**. A constant probability of 0.5 scored **0.250000**. The matched game-cluster interval for the change was −0.013219 to −0.004277. Directional decisions improved from 266 to 267 correct out of 485. The evidence comes from development-exposed 2026 W9–12. [Case-derived score tables](../site/data/probability_audit/manifest.json) · [C’s frozen historical study](https://github.com/NickNicky19/NFL-forecasting-NGS-C/blob/b4bfa05674f0180f52ffdd655f980d6519095f7c/reports/abc-championship/weekly-forecast-20261201/probability-first-v1/historical/README.md)

## Source and chronology

The Lab independently fetched and compared the five pregrade bodies at C commit `121de616ada5c0298e387044fd49f40118c9bc4d` with the copies at `b4bfa05674f0180f52ffdd655f980d6519095f7c`. Selection replay used the saved probabilities, original Website eligibility and sort rules before opening the outcome file. All 2,303 rows joined uniquely by week, forecast origin, event, player, category, provider, exact line and period. All three strength-specific eligibility flags matched on every row. All 56 ordered lists, 672 published membership slots, 96 independent Website ordered slots and their statistical settlements reconciled. C froze these products in December after the historical games. The pregrade receipt establishes execution order within that experiment. [Versioned inputs and hashes](../registry/probability-audit-inputs.json) · [Website comparison receipt](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/26bc41c5fa47b143da47fb4964ff52662fc7455f/reports/probability-first-website-v1/C_CONSUMED_REFERENCE.json)

| Retained frame | Count |
| --- | ---: |
| Half-point offers W9–12 | 2,303 |
| DK / Sleeper | 2,201 / 102 |
| Represented player-games / games / weeks | 753 / 56 / 4 |
| Numerical point forecasts available per strength | 2,303 |
| Residual probability forecasts available per strength | 2,301 |
| Statistically decided Over / Under | 1,024 / 936 |
| Played with unresolved statistical outcome | 282 |
| Unresolved participation | 59 |
| Documented statistical DNP | 2 |
| Statistical pushes | 0 |
| Eligible historical price tiers with certified main/alternate status | 0 |
| Venue action and void counts | Unknown |
| Qualified unconditional settlement laws | 0 |

Two offers had point forecasts at every strength and no corresponding residual probability. One was for receptions and one for receiving yards. Both had unknown outcomes. Among the 2,301 available probabilities, the no-, half- and full-strength calibrated procedures intentionally abstained on direction 8, 3 and 0 times. The neutral control supplied all 2,303 probabilities and abstained on every direction. The missing probabilities and tied decisions have separate denominators. [Reviewed coverage by product](https://nicknicky19.github.io/NFL-matchup-context-lab/#/accuracy?dataset=reviewed_h1_panels)

The source labeled two statistical DNP category views for one player-game under its “void” branch. Venue voids require independent settlement evidence. The Lab replayed the saved forecasts and selectors, checked 505 C score panels, 340 stratified panels, 137 matched binary Brier differences, unknown-outcome bounds and the ordered selections. B’s independent review checked game-cluster resampling, per-week effects and native-source coverage. [B’s independent review](https://github.com/NickNicky19/NFL-forecasting-V2/blob/9bff986f6f2935050ec8f0a581cd8276dd34f09e/reports/probability-first-20261202/B/HISTORICAL_RESULT_REVIEW_V1.md)

## Scoring contract

| Named convention | Admissible grade | Brier calculation |
| --- | --- | --- |
| `binary_over_given_decisive` | Decided Over or Under | Let `q = over / (under + over)` when decisive mass is positive. Use `(q − I_over)²`. Zero decisive mass yields an unavailable conditional estimate. |
| `over_under_push_given_action_multiclass_sum` | Over, Under or push | Sum the three squared class errors. This preserves the original Lab default. |
| `over_under_push_void_unconditional_multiclass_sum` | A verified venue settlement | Sum four squared errors with a normalized unconditional law and explicit venue contract. A qualified action probability and an established nonaction disposition may compose this law. |

For a neutral half-point forecast and a decided Over, binary Brier is 0.25 and the three-state squared-error sum is 0.5. C’s H2 three-state Brier uses one-half of the three-state sum. Both scales appear in the H2 export. All log losses use natural logs and preserve infinite loss for zero mass on the realized class. Reports retain endpoint contradictions, available predictions, known outcomes, their intersection and separate coverage rates. [Scorer](../lab/evaluate.py) · [H2 comparison](../site/data/probability_audit/native_horizons.json)

## Category effects and confidence

W6–7 supplied the residual banks. W8 supported intercepts for receptions, receiving yards and rushing yards at all three strengths, nine intercepts in total. The other seven H1 numerical categories used raw fallback. The full reception intercept was −0.247299 on 105 W8 offers in 14 games. For full-strength receptions, raw → calibrated log loss was 0.744450 → 0.720247, compared with 0.693147 neutral. The direct threshold control had 0.265057 Brier. The 582 available reception forecasts included 485 known outcomes, 96 unresolved outcomes and one DNP. The one unavailable estimate makes 97 unresolved outcomes in the outer 583 offers. The matched known directional improvement of one case has a game-cluster interval spanning zero. [Calibration support](../site/data/probability_audit/h1_calibration.json) · [Matched contrasts](../site/data/probability_audit/h1_paired.json)

| Category | Known / eligible | No adjustment Brier, raw → complete | Half Brier, raw → complete | Full Brier, raw → complete |
| --- | ---: | ---: | ---: | ---: |
| Receptions | 485 / 583 | .267820 → .255701 | .267913 → .256886 | .268894 → .259951 |
| Receiving yards | 483 / 587 | .260665 → .254804 | .259759 → .254935 | .262614 → .259221 |
| Rushing yards | 262 / 290 | .276102 → .285469 | .279037 → .289455 | .282981 → .294124 |
| Interceptions | 67 / 101 | .169280 → .169280 | .170223 → .170223 | .174188 → .174188 |

The full interception arm had 58 correct in 67 decided offers. The 34 unresolved cases include 33 played appearances with unknown values and one unresolved appearance. Of the 67 known grades, 49 used native strict evidence and 18 used the verified interception supplement. Tails and missingness materially change interpretation of the 86.6% decided hit rate.

The confidence view includes below 50%, 50–60%, 60–70%, 70–80%, 80–90% and 90–100%. Each bin reports available and scored cases, distinct games and weeks, predicted and observed frequency, calibration gap and possible resolution of unknown outcomes. For complete-system full-strength Top Under selections, the 70–80% bin hit 13/23 (56.5%) at a 77.1% mean forecast. The 80–90% bin hit 15/22 (68.2%) at 83.7% predicted. Two observations in the 90–100% bin both hit. That bin cannot estimate reliability in a future high-confidence subgroup. Intervals for new diagnostics use 500 deterministic whole-game draws within week, conditional on represented games with known outcomes. Sparse or invariant samples that cannot estimate variation retain empty uncertainty bounds. [Confidence pack and source definitions](../site/data/probability_audit/manifest.json)

## Weekly selection mechanisms

| Frozen ranking product | Top 12 Overs W–L, unknown, DNP | Top 12 Unders W–L, unknown | All-hit first-six Under weeks |
| --- | --- | --- | ---: |
| Website full scaled gap | 24–18, 5, 1 | 36–9, 3 | 1 / 4 |
| No-adjustment probability | 27–15, 5, 1 | 30–18, 0 | 1 / 4 |
| Half-adjustment probability | 25–15, 7, 1 | 33–14, 1 | 1 / 4 |
| Full-adjustment probability | 24–17, 6, 1 | 30–17, 1 | 0 / 4 |
| Full probability, fixed Website eligibility and side | 24–17, 6, 1 | 29–18, 1 | 0 / 4 |

The prior alpha-only comparisons of **31–14–3, 34–11–3 and 36–9–3** belong to a different point-strength experiment. Here the 30–18–0, 33–14–1 and 30–17–1 controls use each arm’s estimated probabilities to select its own list.

The incumbent’s advantage arose in the **19 membership changes**. The full-strength probability list shared 29 Under slots with the Website. Their grades were identical at 23 wins, five losses and one unresolved. The Website-only 19 went 13–4 with two unresolved. The probability-only 19 went 7–12 with all cases decided. Seventeen of the latter were rushing-yard Unders, which went 6–11. The probability assigned to the selected side averaged 78.6% on those 19 cases, compared with a 36.8% observed hit rate. The absolute scaled gap averaged 0.785 on the probability-only cases and 1.462 on the Website-only cases. At equal capacity the full probability minus Website Under hit-rate difference was −16.17 percentage points. The source’s whole-week interval ran from −28.44 to −3.36 percentage points across only four weeks. [Case-mask decomposition](../site/data/probability_audit/selection_mechanisms.json) · [Whole-week intervals](../site/data/probability_audit/selection_differences.json)

A separate **post-score diagnostic** fixed the original Website-eligible side and one-player-per-list rule. The scaled gap selected ten rushing-yard Unders and went 8–2 on them. Ranking the same pool by full raw probability selected 18 and went 9–9. Using the complete full probability selected 24 and went 13–11. The overall fixed-pool Under records were 36–9–3, 30–16–2 and 29–18–1, respectively. This identifies category concentration and changes in order under a fixed pool. It cannot establish a stable effect on a new season. Mixed-category MAE would combine incompatible units, so the Lab reports point MAE only within category. For example, on the 262 known rushing-yard offers, no/half/full MAE was 20.136/20.382/20.745 yards. [Fixed-pool ranking diagnostics](../site/data/probability_audit/fixed_mask_ablation.json)

The pack reports Top 1/3/6/12 prefixes per week, side and method. The four-week Website / full-probability Under win–loss counts were 4–0 / 3–1 at K=1, 10–2 / 9–3 at K=3 and 19–5 / 16–8 at K=6. These prefixes reuse the same observations. The four weekly all-hit results describe that ordering and capacity. A joint ticket probability, nonappearance risk and venue settlement are unavailable. [Equal-capacity tables](../site/data/probability_audit/selection_capacity.json) · [First-six tickets](../site/data/probability_audit/ticket_results.json)

## Native laws and integration boundary

C’s reception Leaf returned 638 native distributions on 922 candidate rows and scored 578 at its W4–9 horizon. Its half-sum Brier was .248943. The direct HGB returned 495 and scored 442 on its different W4–7 horizon at .258256. On 332 jointly decisive cases the source reported a paired binary Brier difference of −.009987 with a game-cluster interval of −.016342 to −.004140. Private H2 case-level inputs remain with their owners. The Lab reopened the published aggregate receipts.

B’s two completion laws had 148 exact shared offers in the native weekly-kickoff extension, 146 known. R3 FTN Leaf had half-sum Brier .270290 and DIRECT GLM .324559. Each had 69 nominal H1 player/event/book/line overlaps, and **zero horizon-qualified H1 overlaps**. The Lab verified B’s weekly and aggregate scores against the independent Website receipt. Market/no-vig, price provenance and unconditional action remain unqualified. No policy change to Website/A/B/C follows from these retrospective products. [Website H2 review](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/26bc41c5fa47b143da47fb4964ff52662fc7455f/reports/probability-first-website-v1/B_H2_REVIEW.json)

## Reproduction

Use a private directory for the source cache. Only partitioned aggregate diagnostics and sanitized selection memberships enter the public tree. Each published membership names an ordinal that binds to the complete immutable offer in C’s retained historical case file. All 28 allowlisted inputs have exact owner, revision, source path, Git blob, length and SHA-256 in the registry. The three primary pins are C `b4bfa05674f0180f52ffdd655f980d6519095f7c`, B `9bff986f6f2935050ec8f0a581cd8276dd34f09e` and Website `26bc41c5fa47b143da47fb4964ff52662fc7455f`. [Machine-readable source lock](../registry/probability-audit-inputs.json)

```sh
python -m lab.probability_audit --fetch --cache /tmp/nfl-probability-inputs --out /tmp/nfl-probability-audit
diff -qr /tmp/nfl-probability-audit site/data/probability_audit
python -m unittest discover -s tests -p test_probability_audit.py -v
```

The independently rebuilt export contains 3,265 rows across 40 partitions and 12 datasets. All 40 partition files matched the original audit release byte for byte. Clarifying the point and probability denominators changed the manifest SHA-256 from `8f2a9548a6949ad31900bc13a21ad3fe58f4ad921f251b077123822bbadc18b8` to `671d196780c6605e5a25eaa0999a42a5574f06e568f1690764cc01a7d0d05528`. Prospective exact-offer evaluation still requires a common forecast origin, exact offer and action contracts, pregame issuance and earlier training and calibration inputs. Joint-ticket probabilities require separate review and admission.
