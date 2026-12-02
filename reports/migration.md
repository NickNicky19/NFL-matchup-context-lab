# December 2 workbook migration

The two research exports and the separate four-tab audit workbook supplied 112,413 nonempty rows. The private database preserves all three original XLSX byte streams, 46 queryable sheet views, 59 formula expressions with their cached results, and row-level lineage for 126,513 comparison assertions. A second implementation using openpyxl checked 1,754,379 values and formula cells against the database. [Tab inventory and SHA-256 hashes](migration.json) · [Independent cell audit](migration-cell-audit.json)

| Source | Tabs | Nonempty rows, including headers | Values or formula cells | Formulas |
| --- | ---: | ---: | ---: | ---: |
| Operational rankings research | 20 | 53,271 | 789,753 | 0 |
| Historical research and reviewed evidence | 22 | 57,571 | 931,348 | 0 |
| Context audit | 4 | 1,571 | 33,278 | 59 |

The two research exports carry materialized values and written methodology. Formula text absent from an export cannot be recovered by reverse engineering its values. The audit workbook contains the formulas in its Overview and Dart case tabs. The private archive retains formatting, formulas, caches, hyperlinks, relationships, and source metadata in the original XLSX members. The inventory records a worksheet XML digest and a digest of row-numbered content for every tab. An original empty cell and a zero remain distinguishable.

## Matching and provenance

Comparisons bind the applicable season, week, event ID, provider player ID, category, model, source version and origin. A descriptive split uses its condition definition and as-of week. A reviewed experiment uses the cited review revision and cohort. Offer comparisons use exact decimal thresholds and prices, book, period, board issuance and forecast cutoff. The upstream quote time and venue rule revision are unknown on every offer. Event and player IDs retain their provider namespace. A name or display rank has no role in matching.

The private database keeps both assertions for every compared identity. The disposition applies only to the named fields. Unmatched rows stay in their source views, unknown keys stay outside pair matching, and distinct research products retain separate model identities. Ten repeated rows in secondary Model Validation are identical W8 B-reviewed category summaries and retain both source locations. The tab-level inventory includes the unique documentation, source notes, registry, coverage, schedule receipts and evidence tables even when no scientific comparison joins them.

## Findings from the paired records

| Evidence | Reconciliation |
| --- | --- |
| Published Classic board | Both workbooks contain all 1,499 issued player-category targets. Primary exactly matches the pinned forecast base, factor, point and peer count. Secondary matches every issued point and factor. Its 85 history-average bases differ from the source in decimal serialization, with maximum absolute difference below 6.54 × 10⁻¹³. Use the original board for precision. |
| Experimental support | Among the same 1,499 targets, 542 have both factors, 114 primary only, 377 secondary only and 466 neither. Of the 542 shared targets, 235 have the same three-decimal factor. The primary emits 656 experimental point forecasts. The secondary emits 919 diagnostic factors and 45 passing-yard challenger points. |
| Rate methods | Both use earlier-game player rates, same-position comparisons, a 0.5–2× band, at least three peer games, shrinkage by distinct games divided by distinct games plus eight, clipping to 0.75–1.25 and rounding to three decimals. The primary imposes at least 80% known/eligible coverage. OAR-DIAG-v1 imposes cumulative opportunity floors of 30 passing attempts, 60 QB snaps, 40 RB snaps or 10 relevant carries, targets or combined opportunities under its specified denominator. Coverage for the two products answers different questions. |
| Player history | The secondary retains 4,646 W1–12 event-player histories. All matched the pinned event, player, team, opponent, position, week and weekly revision. All 21,976 present native numeric cells and 43,068 absent cells matched for 14 workload and production fields. Positive participation is recorded in 4,456 rows and participation is unknown in 190. |
| Historical outcomes | Of 16,280 bound weekly player-category keys, 16,268 agree across the compared fields. The remaining 12 outcomes span six player-games. The literal stats exist in their exact weekly sources and the player's offensive snap count is missing. The primary leaves these outcomes blank under its participation qualification. The secondary preserves the literal stats. Another 6,258 primary archive-union rows lack a weekly witness. These cannot establish a weekly outcome. |
| Saved factors | All 13,649 W4–12 saved-factor records match the secondary archive blob, event, player, category, timestamp, factor, line, line source, adjusted point and retained source projection. The primary gives the same points, bases and factors at the matched archive timestamps. Exact bases are present on 10,931 rows. A per-row original issue/freeze cannot be certified from the archive timestamp. W1–3 original saved factors remain missing. |
| Additional archive scope | The pinned W4–12 sources also carry 2,193 `fpts` factor records outside the two saved-factor views' ordinary-stat scope. Their presence establishes an archived source product. Exact chart-PPR scoring and venue settlement still require qualification. The secondary preserves provider PPR values separately on 1,540 player-games. |
| Prior defense and team rankings | Both diagnostic methods report 6,656 team-category-position-week rows. Primary qualifies 2,273. Secondary supports 3,218. Their denominator or peer eligibility can produce different rankings on the same matchup. All 416 scoring-team/week keys align. The 64 rows for W2 and W3 rank earlier in the secondary, while the primary waits for at least three games. These scoring ratios use prior points. |
| Splits and environment | All 193 event IDs match with time, week and both teams in the primary. Of 179 completed games, 45 have source temperature and wind. All 96 common W13 home, away and neutral team splits agree on games, scoring and ranks. The retained split inventories also include 2,400 primary-only and 256 secondary-only condition/week keys. Four shared environmental effect summaries agree on estimates and intervals. Other group definitions and timing remain separately attributed. |
| Injuries and offers | The 680 player injury-report rows agree on comparable facts after preserving and aligning blank and explicit unavailable status. Exactly 341 have a source-reported status and timestamp. All 837 board offers match the pinned source, including the 410 Sleeper price pairs. The 427 DK primary offers lack source prices. Every calibrated percentage remains absent. |
| Independent reviews | All 1,499 primary trace bindings match the audit by target and input-manifest digest, player ID and category. All nine linked Top Picks win/decided summaries agree. In the W9–12 strict-v2 review, the 112 known passing-yard provider pairs yield exactly 54.8275 raw MAE. Primary and the B report print 54.828, secondary prints 54.827. The two printed records are preserved. |

The secondary provider panel contains 10,517 opportunities, including 8,664 literal pairs. For the passing-yard pilot, the denominator narrows from 298 panel opportunities to 201 literal pairs, 193 known literal outcomes and 165 supported, matched cases across 98 games. Regrading the saved W6–12 forecasts gives mean absolute errors of 54.869939 for raw, 56.578970 for half, 58.912545 for full and 57.292606 for the pilot. The pilot increases error by 2.422667 yards versus raw on this exposed subset. Week-by-week availability, a common decision clock and prospective performance remain separate review gates. [Pinned source parity and coverage](migration-verification.json)

## Chronology exclusion

The primary Research player history sheet contains 16,280 retrospective displays. Reproduction found same-week peer outcomes became available as players were processed in list order. Restricting peers to completed earlier weeks changes 1,675 factors, 2,830 peer counts and 2,615 ranks. The private factor view flags the affected workbook revision with `SAME_WEEK_PEER_OUTCOMES_EXCLUDE_FROM_EVALUATION`. Those rows belong only in the observed evidence archive. The separately run native W9–12 scored diagnostic and frozen W13 Classic board have their own inputs and identities. A board issuance timestamp stored alongside a retrospective challenger describes the reference board. Challenger issuance remains unknown.

## Reproduction

Python's standard library builds the private SQLite database. An optional second pass uses openpyxl 3.1.5. Use a private directory outside every Git repository for the database. The input arguments point to the two exported research workbooks and the separate audit XLSX.

```sh
python -m lab.migrate --primary "$primary_xlsx" --secondary "$secondary_xlsx" \
  --audit "$audit_xlsx" --database "$private_dir/workbooks.sqlite3" \
  --report "$private_dir/inventory.json"

python -m lab.migrate_audit --database "$private_dir/workbooks.sqlite3" \
  --report "$private_dir/cell-audit.json"

python -m lab.migrate_verify --database "$private_dir/workbooks.sqlite3" \
  --source-dir "$pinned_source_dir" --tree "$recursive_git_tree_json" \
  --report "$private_dir/verification.json"

python -m unittest discover -s tests -p 'test_migrate.py' -v
```

Use Website commit `6894e30222fd6523c31a4bcc726deadd91375fb3` for the source directory and its complete recursive Git tree from the GitHub API. The verification reader authenticates file bodies against Git blob IDs and checks the board against the independently pinned blob. The database writer builds and validates a temporary file and installs it by atomic no-clobber link. An identical rerun succeeds. Any changed vintage needs a new filename. Logical tab hashes verify row-level content across SQLite versions.

Each `wb_primary_*`, `wb_secondary_*` and `wb_audit_*` view carries the original column labels and row addresses. `checkpoint_forecast`, `checkpoint_native_stat`, `checkpoint_offer`, `checkpoint_player_game` and `checkpoint_player_factor` expose typed research fields and lineage. Textual source decimals retain their original spelling where supplied. The exact-price comparison parses decimals before joining. `canonical_checkpoint_forecast` represents cross-mirror field unanimity and contains 1,414 records. The auditable board corpus contains all 1,499.

The evidence owner retains the private database and source files. The public release contains aggregate migration counts, source and worksheet digests, executable code, and the parity results. Private spreadsheet identifiers, original XLSX files, raw workbook cells, private runner receipts and unrestricted database dumps are excluded from the release. The importer works offline and the public update pipeline has no Google Sheets dependency.
