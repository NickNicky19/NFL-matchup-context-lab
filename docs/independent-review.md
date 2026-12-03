# Independent research audit handoff

Start from a pinned commit of this repository. Each independent reviewer can run the following in an isolated checkout without executing another program's production workflow. The downloadable handoff is a source archive of this Lab with its versioned public evidence, tests and report manifests. Use the supplied private workbook handoff separately when authorized to inspect workbook source records.

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m lab.publication
python -m pip install playwright==1.62.0
python tests/browser_ui.py --chromium /path/to/chromium
```

To reconstruct the point board and private Website ledger, choose a fresh directory outside the checkout.

```sh
lab_cache=/path/to/private/cache
board_rev=6894e30222fd6523c31a4bcc726deadd91375fb3
python -m lab.sources --cache "$lab_cache" --revision "$board_rev"
python -m lab.export --cache "$lab_cache" --revision "$board_rev" --out "$lab_cache/rebuilt-public"
python -m lab.store --cache-revision "$lab_cache/$board_rev" --database "$lab_cache/ledger.sqlite3"
```

For the matching checkout, add the verified study and monitoring partitions to the private ledger with `python -m lab.derived_store --database "$lab_cache/ledger.sqlite3" --data site/data`. The final 2026 checkpoint includes 13,649 archived points, 6,656 raw team summaries, 6,656 per-opportunity summaries and 28 scoped temperature/precipitation forecast values in this materialization.

Compare the regenerated public pack to the checkpoint copy at the applicable Git commit. Later releases have different origins. The initial board git blob is `58414b695b8937d78ff6dcf582da21b23889bb3f`; the exact issue time is `2026-12-02T12:24:12.954391+00:00`. Commit, tree, path, SHA-256 and lengths for all 26 source files accompany the frozen release. [Origin receipts](../releases/2026/w13/6894e30222fd6523c31a4bcc726deadd91375fb3)

- Workbook reconciliation uses three owner-supplied XLSX files. Independent cell readback, original workbook bytes, executable reconstruction and all 46 tab inventories are documented in the migration report. [Migration instructions](../reports/migration.md)
- Source admission and Classic factor reconstruction reopen the original source graph in an isolated read-only Git object store. The report contains the exact fetch and replay commands, probe outcomes and repair status. [Handoff audit](../reports/handoff-review.md)
- Opportunity and selection research uses 35 locked source files and the reviewed provider artifact. Reproduce the published aggregates, original v0 input execution, OAR diagnostic, exposed pilot and historical display defect using the replay entry point. [Reproduction report](../reports/reproduction.md)
- For the multiseason environmental study, run `python -m lab.environment --cache "$lab_cache/environment" --website-cache "$lab_cache/$board_rev" --out "$lab_cache/environment-site" --receipt "$lab_cache/environment-receipt.json" --fetch` with the pinned Website inputs already collected. Compare counts, registered effects, NWS packet hashes and timetable. A third-party release that has changed must pass its original content check. [Environmental source registry](../registry/environment-sources.json)
- Query across the three stores with the read-only catalog. Rerun forward grading only on the original captured point cohort and versioned outcome receipt. Match tested law, period, threshold, price time, presence/action and venue before scoring any exact-offer probabilities. [Architecture and contracts](architecture.md)

Report discrepancies with row identity, source hash, versioned procedure, event and cutoff, and observed versus expected value. Preserve unresolved cases. This handoff does not grant authority to issue a production forecast or change the upstream W14–18 study.

## Later operational verification

The December 2 sensitivity registration was pushed before executing the comparison of four exposed W9–12 weeks. From the original v0 replay, pass its unchanged `native_diagnostic_cases.csv` to `python -m lab.stability /path/to/native_diagnostic_cases.csv --site /tmp/weekly-stability`. Compare stdout with the JSON report and the two resulting public files with `site/data/stability`. The owner package includes this input and pinned method. [Registered protocol](registrations/weekly-stability-v1.json) · [Results](../reports/weekly-stability.md)

Run `python -m lab.check_operations` for read-only evidence of scheduled, manual and push runs, the actual Pages source commit and the producer’s artifact. Run `python tests/browser_deployment.py --ref <matching-source-commit>` to verify every public asset over HTTPS. Full live interface tests use `python tests/browser_ui.py --url https://nicknicky19.github.io/NFL-matchup-context-lab/`. Pass `--system-ca` when Chromium uses a different trust store from the host. The host then authenticates the live HTTPS responses before handing their actual bytes to the renderer. [Cutover report](../reports/cutover.md) · [Deployment receipt](../reports/deployment-readback.json)

A single owner-only replay command verifies each package member, runs the Lab tests, reopens both Classic audits, checks all four original admission defects, validates peer identities, reconstructs the law and stability tables, rebuilds both workbook and multiseason databases, and reopens the exposed point and Top Picks studies. It uses a private temporary directory and the included source. Install the pinned workbook reader and use Python 3.12, SQLite and Git. The full run also compares the three-store catalog.

```sh
python docs/verify_owner_handoff.py /private/path/nfl-lab-owner-offline-audit-20261202.zip
```

The public source ZIP covers the released aggregates and software. The owner ZIP includes restricted inputs for authorized reviewers.

The reviewed Session C and PR 29 Website release can be rebuilt from the complete owner supplement using the command in the delivery report. The public HTTPS verifier opens every review partition and compares its score, identity, availability and reliability fields to the original H1 handoff and selected bins. Supply the pinned Lab commit to `python docs/verify_reviewed_deployment.py --ref <commit>`. [Reviewed delivery report](../reports/reviewed-deliveries-35.md)
