# Saved law and exact-offer audit

The 837 source-reported W13 Website offers overlap A’s registered categories and positions on 837 offers, B’s on 837 and C’s on 787. The 50 unmatched C cases are running-back receptions outside the current M3 WR/TE mean product. C’s 20:26 UTC owner reconciliation recorded zero W13 A, B and C original packets. The number of available calibrated exact-offer probabilities remains zero. The 110 offers on the first Thursday game belong to the December 2 Website board vintage. Thursday’s independent T−30/T−15 origin requires its own actual collection and issuance. [Offer compatibility](../site/data/laws/law_eligibility.json) · [Owner readiness receipt](https://github.com/NickNicky19/NFL-forecasting-NGS-C/blob/07afdb8db45b99516ad19744671663015822ae7b/reports/abc-championship/weekly-forecast-20261201/owner-binding-v2/W13_READINESS_20261202.json)

C’s reconciled December 1 v3 packet contained 1,495 numerical rows. The later December 2 board has four more numerical records. The December 1 packet’s 197 touchdown projections also had a separate binary event output on the served Website. The Lab verified all 197 December 2 event estimates from the producer’s count-to-event formula. The 432 remaining target rows have missing estimates. Offer-level qualification additionally requires a contemporaneous book, line and settlement contract. [C comparison scope](https://github.com/NickNicky19/NFL-forecasting-NGS-C/blob/07afdb8db45b99516ad19744671663015822ae7b/reports/abc-championship/weekly-forecast-20261201/owner-binding-v2/README.md) · [December 2 event records](../site/data/research/td_events/2026-w13.json)

## Independent numerical replay

C’s W10 WAS–NYG receipt binds 25 reception Poisson-law records to a server check before kickoff. The Lab rehashed the exact forecast and run, joined each grade by forecast, event, player and category, and recomputed squared error and negative log probability of the observed count for each played/graded subject. Eighteen known outcomes produced mean-forecast MAE 1.432155, RMSE 1.731226 and signed bias −0.252339 receptions. Mean count NLL was 1.781091. Seven outcomes remain unknown. The source saved zero qualified offers or threshold probabilities. One game supplies one clustered observation for comparing these aggregate scores. [Replay results](../site/data/laws/law_validation.json)

## Historical calibration

A’s independently reviewed rushing-or-receiving TD experiment compared four fixed monotone calibrators for each of two fixed bases. Of 14,282 eligible rows, 10,157 had supported binary outcomes in 2023–24. The source reported 4,101 unknown participation records and 24 played records without labels. The Lab recomputed all eight pooled Brier differences from the public metric tables. Every fitted calibrator increased Brier relative to its own unchanged base. The 16 historical horizon-specific fits belong to A. The Lab performed zero new fits. [Paired differences and week-block intervals](../site/data/laws/calibration_comparison.json) · [Independent acceptance](https://github.com/NickNicky19/NFL-forecasting/blob/cae6121e2d4dd0fc5a6c7d2217a93cd242533de7/reports/anytime-calibration-v1/INDEPENDENT_ACCEPTANCE.md)

B’s W5–7 development-exposed H-MULTI table retains 30 category/model combinations. Its C02 Leaf scored Brier 0.236405 for passing touchdowns across 80 of 84 outer offers, compared with 0.250000 neutral and 0.254341 earlier-prevalence. For passing attempts on the corresponding counts, C02 scored 0.264041, compared with 0.250000 and 0.252687. The Lab bound the probability table’s exact record IDs to the frozen reliability data and verified each regional bin sum against the evaluation denominator. The explorer includes 300 Over, Under and push bin cells across ten categories, including empty bins and the 90–100% range. These are descriptive appearance-conditioned calibration diagnostics at the original horizons. [Matched scores](../site/data/laws/probability_baselines.json) · [Reliability bins](../site/data/laws/reliability.json)

C’s November 1 offer-admission receipt reports 5,066 candidate historical line views and zero historical qualified offers. This is a distinct legal, timing and source-admission scope. The Lab issues no probability or whole-ticket estimate from that panel. Independent scientific admission to any current owner’s live procedure is outstanding. [C offer-source gate](https://github.com/NickNicky19/NFL-forecasting-NGS-C/blob/07afdb8db45b99516ad19744671663015822ae7b/reports/actual-offers-v5/SOURCE_GATE_RESULTS.json)

## Reproduction

The machine registry pins each admitted aggregate, frozen forecast, official grade and server receipt by exact commit, source path, Git blob, SHA-256 and byte length. The role check reads C’s pinned literal contracting table as data. Raw packets, code snapshots and individual evaluation grades stay in the private cache. The current comparison is intentionally pinned to the specific W13 owner receipt and board under study. [Input registry](../registry/law-inputs.json)

```sh
python -m lab.sources --cache /tmp/nfl-lab-inputs --revision 6894e30222fd6523c31a4bcc726deadd91375fb3
python -m lab.law_evidence --fetch --cache /tmp/nfl-law-inputs --board-cache /tmp/nfl-lab-inputs --out /tmp/nfl-law-public
diff -qr /tmp/nfl-law-public site/data/laws
python -m unittest discover -s tests -p test_law_evidence.py -v
```

A repeat build used the local verified inputs without network access and produced identical bytes. The five focused compatibility tests passed. Manifest SHA-256 is `34e357641e5a62f63346ffa18fecd25caaada4c91fb53d8fdb25f869e8e02a1e`. The export has 375 evidence rows across five datasets.
