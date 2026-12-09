# Website Week 13 issued player forecasts

The December 2 standing edition finished 1–5 on its first six Overs and 4–2 on its first six Unders. The December 5 pre-Sunday edition finished 4–2 and 3–3. Both editions went 8–4 on Top 12 Unders. The inactive player remained in each original Over list. All completed Week 13 lists contained a loss. Exact results use official full-game player credit and observed external thresholds. Venue settlement and payouts require other evidence.

| Edition | Future games at publication | First six Over | Top 12 Over | First six Under | Top 12 Under |
|---|---:|---|---|---|---|
| archive-6894e30 2026-12-02 12:24 | 14 | 1–5 | 4–7 + 1 DNP | 4–2 | 8–4 |
| archive-f623813 2026-12-02 23:47 | 14 | 2–4 | 4–7 + 1 DNP | 3–3 | 8–4 |
| archive-c218236 2026-12-03 16:28 | 14 | 2–4 | 5–6 + 1 DNP | 3–3 | 9–3 |
| archive-8534e47 2026-12-04 00:17 | 14 | 3–3 | 4–8 | 2–4 | 8–4 |
| archive-d4b0aa8 2026-12-04 21:56 | 13 | 3–3 | 5–6 + 1 DNP | 3–3 | 8–4 |
| archive-439e915 2026-12-05 21:51 | 13 | 4–2 | 6–5 + 1 DNP | 3–3 | 8–4 |
| archive-8f8a0ee 2026-12-06 21:45 | 2 | 4–2 | 6–5 + 1 DNP | 3–3 | 8–4 |
| archive-9dcdf0b 2026-12-08 03:28 | 0 | 4–2 | 6–5 + 1 DNP | 3–3 | 8–4 |
| strength-0 | 14 | 3–2 + 1 DNP | 4–7 + 1 DNP | 4–2 | 8–4 |
| strength-0.5 | 14 | 2–3 + 1 DNP | 5–6 + 1 DNP | 3–3 | 9–3 |
| strength-1 | 14 | 2–4 | 4–7 + 1 DNP | 3–3 | 8–4 |
| O0 | 14 | 1–5 | 4–7 + 1 DNP | 4–2 | 8–4 |
| O1 | 14 | 1–5 | 4–7 + 1 DNP | 4–2 | 8–4 |

Each Over and Under list filled its original six or twelve positions. The Sunday 21:45 UTC edition had two NFL games still to start. Its Top 12 lists included one still-future Over and four still-future Unders. The Tuesday snapshot was published after every kickoff and only carried earlier picks. Its row describes archive continuity. The machine-readable table records eligible-at-edition and complete archived counts separately. Category rows describe the composition of the selected list.

## How the adjustment changed the results

The three strength arms froze 1,498 points each and had 1,064 jointly graded numerical outcomes across all 14 games. On those outcomes, full adjustment moved closer 470 times and farther away 530 times, with 64 ties. It moved closer on 201 of 530 upward adjustments and 269 of 471 downward adjustments. On 450 commonly decisive same-line offers, 35 changes converted a miss to a hit, 39 converted a hit to a miss and 376 kept their direction. Raw got 233 correct and full got 229. The fixed historical fallback provided 35 of the numerical cases and zero cases on this matched direction mask.

| Target | Graded | None MAE | Half MAE | Full MAE |
|---|---:|---:|---:|---:|
| pass_yd | 31 | 76.773 | 78.480 | 80.418 |
| pass_td | 31 | 1.137 | 1.144 | 1.150 |
| pass_cmp | 31 | 5.515 | 5.758 | 6.003 |
| pass_att | 31 | 8.643 | 8.787 | 8.984 |
| pass_int | 29 | 0.737 | 0.740 | 0.750 |
| rush_yd | 104 | 18.089 | 17.957 | 17.864 |
| rush_att | 73 | 3.450 | 3.435 | 3.453 |
| rec | 289 | 1.110 | 1.127 | 1.149 |
| rec_yd | 289 | 16.219 | 16.300 | 16.428 |
| rush_rec_yd | 156 | 23.305 | 23.258 | 23.291 |

The O1 passing-yard opportunity correction increased MAE from 79.627 to 81.623 and RMSE from 102.528 to 103.895 yards. Signed forecast-minus-actual bias moved from +13.213 to +12.764. Thirty of 48 issued forecasts had known numerical outcomes across 14 games. A further three quarterback queries had no point. The 25 eligible external passing-yard terms gave both arms 5–10 on strict Overs and 3–7 on strict Unders. The first-six Over lists shared five selections and had one identical position, and their confirmed wins were the same. These results retain the issued Wednesday late-shadow status.

## Source and scope

All eight changing archived Week 13 forecast revisions were located in Website Git history and bound to their GitHub Actions publication times. The strength packet was present by the December 2 23:48 UTC publication. The O1 point packet had its own raw-byte receipt at 20:31 UTC, and the companion order existed in the later prekickoff published tree. All three strength arms and O0/O1 missed the registered Wednesday primary deadline.

The Sunday recipient and independent full-week grades agreed on all previously decided selections in the December 2 and 5 editions. Monday resolved three outstanding positions in the first edition and five in the second. The original native producer grade reported four wins, six losses and two unresolved on standing Overs. The independent full-game grade adds one statistical loss for the documented zero passing yards and one inactive DNP. Chase Brown’s 26 rushing yards also reconcile to the native box and official final player table.

The 2026 W12 November 25 preslate issue went 6–0 on first-six Unders and 11–0 with one DNP on Top 12. The earlier November 24 first-six edition had five wins and one DNP. The later rolling weekly archive has a different 6–0 membership. No preslate W5–12 Over first six or Top 12 was all-hit across the audited original editions. W1–3 lacked recovered preslate boards and the W4 recorded archive contained only seven Overs and five Unders.

The official weekly statistical readback uses event-bound NFL credits, positive offensive participation and exact weekly identity. It reopens distinct zero, inactive, confirmed did-not-play, zero offensive snap, unresolved identity and missing-credit states. Full gamebooks supplement the original weekly file for official participation. Repeated terms and editions share games. One Week 13 slate cannot support independent week-block uncertainty or a new production policy.

[Aggregate results and issue bindings](webprops.json) · [Website report](https://github.com/NickNicky19/nicks-expert-nfl-picks/blob/439e9157295b83347adbb26d9427aa8ad5bdd9b2/reports/context-opportunity-shadow-v1/README.md)
