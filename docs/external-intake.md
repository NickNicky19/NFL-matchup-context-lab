# Daily nflverse release coverage

The active Lab board supplies the NFL season. The collector examines four named public releases on each America/Chicago calendar date. It stores UTC observation times, asset release times, source SHA-256 values, counts by week, unresolved identities, and the first time the Lab verified those bytes. The date of a later roster or snap download cannot establish its availability at an earlier forecast cutoff. [Source registry](../registry/external-sources.json)

| Release | Regular-season coverage unit |
| --- | --- |
| Season roster | A team, roster listing week and source GSIS ID in the latest season roster |
| Weekly rosters | A team, week and source GSIS ID in the weekly roster archive |
| PFR snap counts | A game, team and source PFR player ID. Positive, explicit zero and missing offensive counts have separate totals. |
| Play participation | A source game and play ID when the season has a supported CSV. A complete release inventory establishes which seasons were published. |

The checks enumerate 100 assets per API page through the terminal page. Each receipt binds the exact response-body hash, a stable asset-identity hash, page counts, the release ID, observed seasons and matching current-year asset metadata. The collector recognizes unsupported formats and ambiguous season filenames. It verifies downloaded length, upstream SHA-256, the reference CSV header, source season and regular-season keys. Weekly aggregates use all source regular-season rows. Identity-qualified counts exclude rows with missing keys and count a repeated identity once. Snap coverage uses native PFR IDs. A source roster entry or an offensive snap count alone cannot establish action under a sportsbook settlement contract. [Locked header definitions and upstream releases](../registry/external-inputs.json)

Run `python -m lab.external_monitor --cache "$private_cache"` from the checkout. Raw data and release catalog response bodies belong in the private cache outside the public tree, such as the runner’s temporary directory. The workflow can call the monitor repeatedly. After a successful family check it makes no further upstream request for that family on the same Chicago date. Unchanged source digests reuse the previously parsed counts across days. The default permits one further attempt for a failed family after four hours. An operator can use `--retry-degraded` after a transport recovery, within the same two-attempt limit. Missing participation after a successful complete listing records observed absence. A transport, schema, integrity or major coverage failure retains the last qualified data and records degradation. The monitor rejects a revision when a previously represented regular-season week disappears or the regular-season record count falls below half the previous count. These checks apply to the rolling monitor. The locked historical source and study versions have their own replay commands. [Historical workload study](../reports/workload-study.md)

## First live verification

On the December 2 Chicago operating date, the first sandboxed check could not reach GitHub. The append-only receipt preserved that failure. A real network retry completed on December 3 at 00:26:35 UTC and verified 3,089 season roster rows, 31,543 weekly roster rows and 16,709 PFR snap rows from 179 games. The weekly roster reached Week 13 and the snap data reached Week 12. Source rows with missing GSIS identities accounted for one season roster entry and 13 weekly entries. The snap source contained 6,623 positive offensive counts and 10,086 explicit zeros. All 46 participation assets were checked. Its latest named asset season was 2025. Three changed CSV files required 1,321,206 bytes. A same-date repeat completed without network access. [Live source receipt](../releases/external-intake/2026/2026-12-02/20261203T002635.993583Z-5058ea10354847a01d4823fea922a5250f48f49ff093eed27236339c3aad0287.json)

A separately collected upstream release catalog with SHA-256 `7b2e8641ba39e761ccbd48e36af1bec596a10b630c2a142af5096a455e763674` independently reproduced all nine page identity hashes. It covered 433 season-roster, 104 weekly-roster, 77 snap and 46 participation assets. The release-by-tag API and the paginated asset API expose different orderings. The offline verifier orders the release’s assets by filename and compares every ID, filename, length, digest, state and update clock through the committed page hashes. Six automated tests checked pagination, source origins, unrecognized assets, hash and schema failure, retained counts, retry bounds, Chicago midnight, unchanged-byte reuse, game identity and participation appearance and withdrawal. [Monitor tests](../tests/test_external_monitor.py)

```sh
python -m lab.external_monitor --verify-catalog "$private_release_listing" --receipt "$public_receipt"
python -m unittest discover -s tests -p test_external_monitor.py -v
```
