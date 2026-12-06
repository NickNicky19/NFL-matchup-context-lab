# Canonical scheduled publication and independent verifier

The December 6 scheduled writer published Section 82, refreshed the expanded rankings and completed the corrected market-coverage step. The verifier independently reopened the writer and uploaded its audit. The writer's weekly issuance and pregame timestamp steps both skipped. A refreshed website gives no new pregame origin for those steps. [Writer run](https://github.com/NickNicky19/NFL-matchup-context-lab/actions/runs/47603286654) · [Verifier run](https://github.com/NickNicky19/NFL-matchup-context-lab/actions/runs/47603687796)

| Event | UTC on December 6 | America/Chicago on December 5 |
|---|---|---|
| Scheduled writer created | 03:26:48 | 9:26:48 p.m. CST |
| Writer job finished | 03:31:20 | 9:31:20 p.m. CST |
| Independent workflow-run verifier created | 03:31:22 | 9:31:22 p.m. CST |
| Hosted verification timestamp | 03:31:58.374559 | 9:31:58.374559 p.m. CST |
| Verifier job finished | 03:32:01 | 9:32:01 p.m. CST |

The canonical writer checked out `70bcdf488d8574da9885a496a28dffcab020caf0`, which descends from the Section 82 implementation. Its persisted revision was `cbca8df3c19a8bc556bf4ed64e27423b0cf875e1`. Pages published `1bc3509c4df9ba2ba5b9a510cbf31611abc8150e`, whose root tree matched the source site tree `baeea630b115cd5daf6aaa497b9d21d160fc69a1`. At 04:14 UTC the readback found the same Pages build before and after checking every path in the hosted verifier's 78-path manifest. All 9,309,197 served bytes matched their respective Git content hashes. The release ledger bound 105 immutable files. A later checkpoint publication has its own source, event and readback. [Published revision](https://github.com/NickNicky19/NFL-matchup-context-lab/commit/1bc3509c4df9ba2ba5b9a510cbf31611abc8150e)

Artifact `verified-refresh-47603286654-audit-attempt-1` contained one file. Its downloaded ZIP had 17,308 bytes and SHA-256 `a25c0fc0e67205fe8b786e673c82d4f6c989b2c85bc67ceb37dfd471757ee05d`, matching the GitHub artifact metadata and uploader log. The enclosed 77,198-byte JSON had SHA-256 `25d1210f6aa8918f40e0f3ee6057ef2e5a55969a40c6af5b341ea4800395ce3a` and matched the verifier's printed JSON byte-for-byte. [Artifact 15968297314](https://github.com/NickNicky19/NFL-matchup-context-lab/actions/runs/47603687796/artifacts/15968297314)

The latest frozen point origin held 1,487 points at producer revision `439e9157295b83347adbb26d9427aa8ad5bdd9b2`. Its persisted issue SHA-256 was `26e693e371b2a5c7dab32156b439cbc4658e7c401fe301619a47888bf0683b3f`. The verifier bound all six point origins and the existing 34-list selection packet. Its independent outcome head was also `439e9157295b83347adbb26d9427aa8ad5bdd9b2`. The outcome ledger retained its earlier W13 producer-file absence, originally observed December 3 on `f6238136ac4ea4c9d5c0e94d8244eba7e4ddbb0f`. The checkpoint's separate source inspection governs current outcome availability. Nine registered issue and confirmation files had identical hashes before and after this refresh. [Receipt with source and selection bindings](operations.json)

The previous scheduled writer succeeded. Its verifier failed in step 3 at 22:06:09 UTC on December 5 (4:06:09 p.m. CST) when the GitHub metadata request returned HTTP 502. Upload skipped and that verifier had zero audit artifacts. The successful December 6 verifier has its own writer, checkout and release identity. [Previous writer](https://github.com/NickNicky19/NFL-matchup-context-lab/actions/runs/47574247662) · [Failed verifier](https://github.com/NickNicky19/NFL-matchup-context-lab/actions/runs/47574884168)

The offline evidence directory contains the downloaded ZIP and `safe-observations.json`. From the delivered repository, run the command below with the extracted evidence directory and an existing writable output directory, then compare the two emitted files with the reports in this folder. This reproduces the archive validation, recorded source and served-content checks, fit-gate dispositions and previously reconstructed control readback. Live network retrieval has its own observation time.

```sh
python -m lab.s83_ops "$EVIDENCE" "$OUTPUT/operations.json" "$OUTPUT/fit-gates.json"
```
